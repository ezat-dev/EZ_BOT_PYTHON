"""
ai_model_engine.py — 추론모델 테스트 실행 (2026-12-21 사용자 요청: 알고리즘 반영 + 테스트 화면, 지표별 예상 결과)
  요청서(claude-code-prompt-ai-model-admin.md)는 계산을 2단계로 미뤘지만, 사용자가 이번에 "알고리즘 반영·테스트 화면"을 요청해 넣었다.
  ⚠️ 테스트 실행은 저장하지 않는다 — 버전도 만들지 않고 모델 상태도 바꾸지 않는다(화면에서 확인용).

  흐름
    ① 지표 만들기: 수집기 5분 이력(현재값 PV·설정값 SV, 옆 존 PV, 벨트 속도) + 챗봇 알람 이력 → 1시간 단위 지표
       DEV_MEAN 편차 평균 / DEV_STD 편차 변동폭 / DEV_SLOPE 편차 기울기(℃/시간) / ADJ_DIFF 옆 존과 차이 /
       ALARM_1H·ALARM_24H·ALARM_7D 직전 1시간·24시간·7일 그 설비 알람 수 / ALARM_DECAY 알람 감쇠 합 /
       SINCE_LAST_ALARM 마지막 알람 이후 경과 시간 / BELT_SPEED 벨트 속도 평균
       (v2 2026-12-22: 같은 알람 지표를 구간별로 여러 개 + 감쇠 합. 모두 그 시간 이전 기록만 — 미래 정보 금지)
       비교 상태(유지/승온/강온)는 그 시간 동안 설정값이 얼마나 바뀌었는지로 가른다(±2℃ 이내 = 유지).
    ② 학습 기간으로 모델을 만들고 테스트 기간 각 시간에 점수(격리) 또는 확률(랜덤·부스팅)을 매긴다.
       격리: 정상만 보고 "얼마나 쉽게 따로 떨어지는지" → 격리 점수(0~1, 클수록 이상)
       랜덤·부스팅: "앞으로 N시간 안에 PLC 알람이 났는지"를 정답으로 학습 → 고장 확률(%)
    ③ 알림 기준(주의·경고·심각)으로 단계를 정하고, 지표마다 최신값·정상 범위·영향·그 지표만으로 본 예상 단계를 낸다.
  ⚠️ 지금 수집기 값은 시뮬레이터 값이고 이력이 짧다(약 7일, 알람은 12-17까지) → 결과는 기능 확인용이다.
"""
from __future__ import annotations

import asyncio
import math
import time
from datetime import datetime, timedelta
from typing import Optional

from app.core import ai_model_store as store
from app.core import ai_pred_kinds as kinds   # ✅ 2026-12-28 예측 종류별 구현 — 정답·값의 의미·시험 지표는 종류가 정한다

FEATURE_NAMES = {"DEV_MEAN": "편차 평균", "DEV_STD": "편차 변동폭", "DEV_SLOPE": "편차 기울기",
                 "OUT_MEAN": "출력 평균(%)", "ADJ_DIFF": "인접 존 차이",
                 "ALARM_1H": "최근 1시간 알람 수", "ALARM_24H": "최근 24시간 알람 수", "ALARM_7D": "최근 7일 알람 수",
                 "ALARM_DECAY": "알람 감쇠 합", "SINCE_LAST_ALARM": "마지막 알람 이후 경과 시간",
                 "BELT_SPEED": "벨트 속도", "DOOR_CLOSED": "문 닫힘 상태"}
FEATURE_UNITS = {"DEV_MEAN": "℃", "DEV_STD": "℃", "DEV_SLOPE": "℃/h", "ADJ_DIFF": "℃",
                 "ALARM_1H": "건", "ALARM_24H": "건", "ALARM_7D": "건", "ALARM_DECAY": "", "SINCE_LAST_ALARM": "h",
                 "BELT_SPEED": "", "OUT_MEAN": "%", "DOOR_CLOSED": ""}
ALARM_DECAY_HALF_LIFE_H = 24  # 알람 감쇠 합 반감기 기본값 — 지표 마스터 decay_half_life_hr 가 있으면 그 값
ALARM_LOOKBACK_H = 7 * 24     # 알람은 앞 7일까지 읽는다 → 그 안에 알람이 없으면 경과 시간 = 168시간(상한)
STATE_DELTA = 2.0             # 한 시간 동안 설정값 변화가 이 안이면 '유지'
MIN_POINTS_PER_HOUR = 3       # 5분 값이 이보다 적은 시간은 버림
MIN_TRAIN_ROWS = 24
MAX_SPAN_DAYS = 31
LABEL_HOURS_DEFAULT = 1
# 정지(비가동) 판정 — 2026-12-21 사용자 요청: 벨트수리·버너교체처럼 작업 중 센서가 0으로 이어지면
#   격리 모델이 이상으로 보므로, 그 시간은 학습·판정에서 뺀다(0을 정상으로 배우면 진짜 고장을 놓친다).
#   그 시간의 5분 값 중 현재값·설정값·벨트 속도가 하나라도 0(±ZERO_EPS)이면 '정지' 시간.
#   재가동 뒤 RESTART_HOURS_DEFAULT 시간은 온도가 올라오는 중이라 함께 뺀다(테스트 화면에서 0~24 조정).
ZERO_EPS = 0.5
RESTART_HOURS_DEFAULT = 2
RESTART_HOURS_MAX = 24
EXAMPLE_TH = {"ISOLATION": [0.55, 0.59, 0.63], "RANDOM": [10, 25, 50], "BOOSTING": [10, 25, 50]}


class EngineError(store.AiModelError):
    pass


# =============================================
# ① 1시간 지표 (순수 함수 — 테스트 대상)
# =============================================
def _hour_key(ts: float) -> datetime:
    d = datetime.fromtimestamp(ts)
    return d.replace(minute=0, second=0, microsecond=0)


def _bucket(points) -> dict:
    out = {}
    for t, v in points or []:
        if v is None:
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isnan(f):
            continue
        out.setdefault(_hour_key(t), []).append((t, f))
    return out


def _slope(pairs) -> float:
    """[(epoch초, 값)] → 시간당 변화량(최소제곱)"""
    n = len(pairs)
    if n < 2:
        return 0.0
    xs = [(t - pairs[0][0]) / 3600.0 for t, _ in pairs]
    ys = [v for _, v in pairs]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def _std(vals) -> float:
    n = len(vals)
    if n < 2:
        return 0.0
    m = sum(vals) / n
    return math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))


def _has_zero(pairs) -> bool:
    return any(abs(v) <= ZERO_EPS for _, v in pairs or [])


def build_hourly(pv, sv, adj=None, speed=None, alarms=None, start: Optional[datetime] = None,
                 end: Optional[datetime] = None, decay_half_life_h: float = ALARM_DECAY_HALF_LIFE_H) -> list:
    """5분 이력 → 시간 행 [{hour, state, DEV_MEAN, DEV_STD, DEV_SLOPE, ADJ_DIFF, ALARM_7D, BELT_SPEED, alarmCount}]
       pv·sv·adj·speed = [(epoch초, 값)], alarms = [datetime] (그 설비 알람 발생 시각)
       정지 시간은 state='STOP', 지표 없이 alarmCount 만 둔다(학습·판정에서 빠짐)."""
    pvb, svb = _bucket(pv), _bucket(sv)
    adjb, spb = _bucket(adj), _bucket(speed)
    alarms = sorted(a for a in (alarms or []) if isinstance(a, datetime))
    rows = []
    for hour in sorted(pvb):
        if start and hour < start or end and hour >= end:
            continue
        p, s = pvb[hour], svb.get(hour) or []
        if len(p) < MIN_POINTS_PER_HOUR or not s:
            continue
        sp = spb.get(hour)
        if _has_zero(p) or _has_zero(s) or _has_zero(sp):
            rows.append({"hour": hour, "state": "STOP",
                         "stopBy": "현재값 0" if _has_zero(p) else ("설정값 0" if _has_zero(s) else "벨트 속도 0"),
                         "alarmCount": _count_between(alarms, hour, hour + timedelta(hours=1))})
            continue
        # 편차 = PV - (그 시각 직전의 SV). SV 는 바뀔 때만 기록될 수 있어 직전 값을 쓴다.
        s_sorted = sorted(s)
        devs, j, cur = [], 0, s_sorted[0][1]
        for t, v in sorted(p):
            while j < len(s_sorted) and s_sorted[j][0] <= t:
                cur = s_sorted[j][1]
                j += 1
            devs.append((t, v - cur))
        sv_vals = [v for _, v in s_sorted]
        delta = sv_vals[-1] - sv_vals[0]
        state = "HOLD" if abs(delta) <= STATE_DELTA else ("RISE" if delta > 0 else "FALL")
        dv = [d for _, d in devs]
        row = {"hour": hour, "state": state,
               "DEV_MEAN": sum(dv) / len(dv), "DEV_STD": _std(dv), "DEV_SLOPE": _slope(devs)}
        a = adjb.get(hour)
        row["ADJ_DIFF"] = (sum(v for _, v in p) / len(p) - sum(v for _, v in a) / len(a)) if a else None
        row["BELT_SPEED"] = (sum(v for _, v in sp) / len(sp)) if sp else None
        row.update(alarm_features(alarms, hour, decay_half_life_h))
        row["alarmCount"] = _count_between(alarms, hour, hour + timedelta(hours=1))
        rows.append(row)
    return rows


def alarm_features(sorted_alarms, hour: datetime, half_life_h: float = ALARM_DECAY_HALF_LIFE_H) -> dict:
    """그 시간(hour) 이전 알람만으로 — 구간별 건수, 감쇠 합(방금 1.0 · 반감기마다 절반), 마지막 알람 이후 경과 시간"""
    import bisect
    hi = bisect.bisect_left(sorted_alarms, hour)                  # hour 보다 앞선 알람 = [0, hi)
    lo7 = bisect.bisect_left(sorted_alarms, hour - timedelta(hours=ALARM_LOOKBACK_H))
    past = sorted_alarms[lo7:hi]
    hl = float(half_life_h or ALARM_DECAY_HALF_LIFE_H)
    decay = sum(0.5 ** ((hour - a).total_seconds() / 3600.0 / hl) for a in past)
    since = (hour - past[-1]).total_seconds() / 3600.0 if past else float(ALARM_LOOKBACK_H)
    return {"ALARM_1H": float(_count_between(sorted_alarms, hour - timedelta(hours=1), hour)),
            "ALARM_24H": float(_count_between(sorted_alarms, hour - timedelta(hours=24), hour)),
            "ALARM_7D": float(len(past)),
            "ALARM_DECAY": decay,
            "SINCE_LAST_ALARM": min(since, float(ALARM_LOOKBACK_H))}


def mark_restart(rows: list, hours: int) -> None:
    """정지 시간이 끝난 뒤 hours 시간 안의 행에 restart=True (재가동 직후 — 학습·판정에서 뺌)"""
    last_stop = None
    for r in sorted(rows, key=lambda x: x["hour"]):
        if r["state"] == "STOP":
            last_stop = r["hour"]
            r["restart"] = False
            continue
        r["restart"] = bool(hours and last_stop is not None and r["hour"] - last_stop <= timedelta(hours=hours))


def _count_between(sorted_dts, lo, hi) -> int:
    import bisect
    return bisect.bisect_left(sorted_dts, hi) - bisect.bisect_left(sorted_dts, lo)


def add_labels(rows: list, alarms, label_hours: int, min_alarms: int = 1) -> None:
    """정답 = 그 시간이 끝난 뒤 label_hours 시간 안에 알람이 min_alarms 건 이상 났는지(1/0)"""
    alarms = sorted(a for a in (alarms or []) if isinstance(a, datetime))
    for r in rows:
        lo = r["hour"] + timedelta(hours=1)
        r["label"] = 1 if _count_between(alarms, lo, lo + timedelta(hours=label_hours)) >= min_alarms else 0


def alarm_starts(alarms) -> list:
    """알람 시각 → 문제 기록 시작 시각(정시) 목록. 한 시간씩 이어서 난 알람은 1건(count_events 와 같은 묶음)."""
    hrs = sorted({a.replace(minute=0, second=0, microsecond=0) for a in (alarms or []) if isinstance(a, datetime)})
    out, prev = [], None
    for h in hrs:
        if prev is None or h - prev > timedelta(hours=1):
            out.append(h)
        prev = h
    return out


def add_start_labels(rows: list, alarms, horizon_h: int, known_until: Optional[datetime]) -> None:
    """정답(12-28 사용자 결정 B) = 그 시간이 끝난 뒤 horizon_h 시간 안에 '새 문제 기록'이 시작되면 1.
       이미 이어지고 있는 알람은 새 기록이 아니다. 판정 창 끝이 known_until(알람 기록을 아는 끝)을 넘으면
       미래를 아직 모르므로 labelUnknown=True → 학습·판정에서 뺀다(usable_rows)."""
    import bisect
    starts = alarm_starts(alarms)
    for r in rows:
        lo = r["hour"] + timedelta(hours=1)
        hi = lo + timedelta(hours=horizon_h)
        if known_until is not None and hi > known_until:
            r["labelUnknown"] = True
            r["label"] = 0
            continue
        r.pop("labelUnknown", None)
        r["label"] = 1 if bisect.bisect_left(starts, hi) - bisect.bisect_left(starts, lo) > 0 else 0


def count_events(rows: list) -> int:
    """서로 다른 문제 기록 수 — 알람이 난 시간(alarmCount > 0)이 한 시간 간격으로 이어지면 1건으로 센다.
       ✅ 학습 가능 점검(3단계)과 학습 실행의 최소 사건 수(4단계)가 같은 함수를 쓴다(요청서 B-3).
       rows 는 학습에 쓰는 시간 행만 넘긴다(정지·재가동 직후·다른 상태는 이미 빠진 것)."""
    n, prev = 0, None
    for r in sorted((x for x in rows if (x.get("alarmCount") or 0) > 0), key=lambda x: x["hour"]):
        if prev is None or r["hour"] - prev > timedelta(hours=1):
            n += 1
        prev = r["hour"]
    return n


def usable_rows(rows: list, state: str, feats: list) -> list:
    """학습에 쓸 수 있는 시간 행 — 정지·재가동 직후가 아니고, 비교 상태가 같고, 고른 지표가 모두 있는 시간(run_on_rows 와 같은 조건)"""
    return [r for r in rows if r["state"] != "STOP" and not r.get("restart") and r["state"] == state
            and not r.get("labelUnknown") and all(r.get(f) is not None for f in feats)]


def auto_min_alarms(rows: list, alarms, label_hours: int, train_from, train_to) -> int:
    """최소 알람 수를 비워 두면 — 학습 기간 사건 비율이 40%에 가장 가까운 값(1~20)을 고른다.
       ⚠️ 지금 알람 기록은 거의 매시간 있어(시뮬레이터) 1건 기준이면 거의 모든 시간이 사건이 된다."""
    tr = [r for r in rows if train_from <= r["hour"] < train_to and r["state"] != "STOP" and not r.get("restart")]
    if not tr:
        return 1
    best, gap = 1, None
    for k in range(1, 21):
        add_labels(tr, alarms, label_hours, k)
        rate = sum(r["label"] for r in tr) / len(tr)
        if 0 < rate < 1 and (gap is None or abs(rate - 0.4) < gap):
            best, gap = k, abs(rate - 0.4)
    return best


# =============================================
# 수집기·알람 읽기
# =============================================
_hist_cache: dict = {}


async def _target_points(target_id: str) -> dict:
    """대상 → {fac, point, adj(옆 존 TEMP), speed(SPEED 첫 점)}"""
    from app.core import temp_points as tp
    if ":" not in str(target_id or ""):
        raise EngineError(400, "validation", "대상을 선택하세요.", {"targetId": "대상을 선택하세요."})
    fac, code = target_id.split(":", 1)
    data = await tp.list_points(fac, values=False)
    pts = data.get("points") or []
    temps = [p for p in pts if p.get("kind") == "TEMP" and p.get("pvAddress") and p.get("svAddress")]
    me = next((p for p in temps if p.get("code") == code), None)
    if not me:
        raise EngineError(400, "validation", "등록되지 않은 대상입니다.", {"targetId": "등록되지 않은 대상입니다."})
    i = temps.index(me)
    adj = temps[i + 1] if i + 1 < len(temps) else (temps[i - 1] if i > 0 else None)
    speed = next((p for p in pts if p.get("kind") == "SPEED" and p.get("pvAddress")), None)
    return {"fac": fac, "point": me, "adj": adj, "speed": speed}


async def _history(equip_id, addrs, frm: datetime, to: datetime) -> dict:
    key = (int(equip_id), tuple(sorted(addrs)), frm, to)
    hit = _hist_cache.get(key)
    if hit and time.monotonic() - hit[1] < 120:
        return hit[0]
    from app.core.bigdata_status import _client
    data = await _client().history(int(equip_id), list(addrs), frm.strftime("%Y-%m-%dT%H:%M"),
                                   to.strftime("%Y-%m-%dT%H:%M"), "5m")
    series = {k.upper(): v.get("points") or [] for k, v in (data.get("series") or {}).items()}
    if len(_hist_cache) > 64:
        _hist_cache.clear()
    _hist_cache[key] = (series, time.monotonic())
    return series


HISTORY_CHUNK_DAYS = 31        # 수집기 이력은 한 번에 31일까지 — 더 긴 범위(학습 가능 점검)는 나눠 읽어 잇는다


async def _history_span(equip_id, addrs, frm: datetime, to: datetime) -> dict:
    """31일 이하는 _history 한 번(기존과 같음), 더 길면 31일씩 나눠 읽고 주소별로 이어 붙인다"""
    if to - frm <= timedelta(days=HISTORY_CHUNK_DAYS):
        return await _history(equip_id, addrs, frm, to)
    out: dict = {}
    cur = frm
    while cur < to:
        nxt = min(cur + timedelta(days=HISTORY_CHUNK_DAYS), to)
        for k, pts in (await _history(equip_id, addrs, cur, nxt)).items():
            out.setdefault(k, []).extend(pts)
        cur = nxt
    return out


def _alarms(fac: str, frm: datetime, to: datetime) -> list:
    rows = store._q("""SELECT alarm_dt FROM ez_bot_mes.bot_prc_alarm
                       WHERE fac_code = :f AND use_yn = 'Y' AND alarm_dt >= :a AND alarm_dt < :b""",
                    {"f": fac, "a": frm, "b": to})
    return [r["alarm_dt"] for r in rows if r.get("alarm_dt")]


async def load_rows(target_id: str, frm: datetime, to: datetime,
                    decay_half_life_h: float = ALARM_DECAY_HALF_LIFE_H, alarm_until: Optional[datetime] = None,
                    feats: Optional[list] = None) -> tuple:
    """→ (시간 행 목록, 대상 정보, 알람 시각 목록). 알람은 ALARM_7D 계산과 정답용으로 앞뒤를 넉넉히 읽는다.
       12-31: 대상이 설비 코드(":" 없음)면 파라미터별 지표 방식 — 고른 지표(feats)의 주소만 읽는다."""
    if target_id and ":" not in str(target_id):
        from app.core import ai_param_features as apf
        return await apf.load_rows(str(target_id), list(feats or []), frm, to, decay_half_life_h, alarm_until)
    t = await _target_points(target_id)
    me, adj, sp = t["point"], t["adj"], t["speed"]
    want = {}
    def add(p, addr):
        want.setdefault(p.get("equipId"), set()).add(str(addr).upper())
    add(me, me["pvAddress"]); add(me, me["svAddress"])
    if adj:
        add(adj, adj["pvAddress"])
    if sp:
        add(sp, sp["pvAddress"])
    series = {}
    try:
        for eq, addrs in want.items():
            got = await _history_span(eq, addrs, frm, to)
            for a, pts in got.items():
                series[(eq, a)] = pts
    except Exception as e:  # noqa: BLE001 — 주소·IP 는 화면에 내보내지 않는다
        raise EngineError(502, "collector", f"수집기 이력을 읽지 못했습니다({type(e).__name__}).")
    get = lambda p, addr: series.get((p.get("equipId"), str(addr).upper())) if p else None
    alarm_to = max(to + timedelta(days=2), alarm_until) if alarm_until else to + timedelta(days=2)   # 예측 기간만큼 뒤까지(정답용)
    alarms = await asyncio.to_thread(_alarms, t["fac"], frm - timedelta(days=7), alarm_to)
    rows = build_hourly(get(me, me["pvAddress"]), get(me, me["svAddress"]),
                        get(adj, adj["pvAddress"]) if adj else None,
                        get(sp, sp["pvAddress"]) if sp else None, alarms, frm, to, decay_half_life_h)
    return rows, t, alarms


# =============================================
# ② 모델 만들기
# =============================================
def make_model(algo: str, params: dict, n_rows: int):
    if algo == "ISOLATION":
        from sklearn.ensemble import IsolationForest
        return IsolationForest(n_estimators=params["n_estimators"], max_samples=min(params["max_samples"], n_rows),
                               random_state=params["random_state"])
    if algo == "RANDOM":
        from sklearn.ensemble import RandomForestClassifier
        return RandomForestClassifier(n_estimators=params["n_estimators"], max_depth=params.get("max_depth"),
                                      min_samples_leaf=params["min_samples_leaf"],
                                      class_weight=None if params["class_weight"] == "none" else "balanced",
                                      random_state=params["random_state"], n_jobs=1)
    from sklearn.ensemble import HistGradientBoostingClassifier
    # ⚠️ 조기 종료는 학습 기록의 10%를 검증용으로 뗀다 — 기록이 적으면 검증 칸에 사건이 없어 멈추지 않을 수 있다.
    return HistGradientBoostingClassifier(learning_rate=params["learning_rate"], max_iter=params["max_iter"],
                                          max_depth=params["max_depth"],
                                          early_stopping=bool(params["early_stopping"]) and n_rows >= 100,
                                          n_iter_no_change=params["n_iter_no_change"],
                                          random_state=params["random_state"])


def _fit(algo, params, X, y):
    m = make_model(algo, params, len(X))
    if algo == "ISOLATION":
        m.fit(X)
    else:
        m.fit(X, y)
    return m


def _predict(algo, m, X) -> list:
    """격리 → 격리 점수(0~1, 클수록 이상) / 분류 → 고장 확률(%)"""
    if algo == "ISOLATION":
        return [float(v) for v in -m.score_samples(X)]
    proba = m.predict_proba(X)
    cls = list(m.classes_)
    if 1 not in cls:
        return [0.0] * len(X)
    k = cls.index(1)
    return [float(p[k]) * 100.0 for p in proba]


def level_of(value: float, ths: list) -> Optional[str]:
    """ths = [(level, 기준)] 오름차순 → 넘은 가장 높은 단계"""
    lv = None
    for code, cut in ths:
        if cut is not None and value >= cut:
            lv = code
    return lv


def _quantile(vals, q):
    s = sorted(vals)
    if not s:
        return None
    pos = (len(s) - 1) * q
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


# =============================================
# ③ 테스트 실행
# =============================================
def _parse_dt(v, field, errors):
    s = str(v or "").strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    errors[field] = "날짜·시각 형식이 올바르지 않습니다(예 2026-12-14 00:00)."
    return None


def _clean_test(body: dict) -> dict:
    b = body if isinstance(body, dict) else {}
    errors = {}
    algo = str(b.get("algoType") or "").upper()
    if algo not in store.ALGOS:
        raise EngineError(400, "validation", "알고리즘이 올바르지 않습니다.", {"algoType": "알고리즘이 올바르지 않습니다."})
    kind = kinds.get(b.get("predKind"))
    if kind is None or not kind.available:
        msg = "값 예측은 준비 중입니다." if kind else "예측 종류가 올바르지 않습니다."
        raise EngineError(400, "validation", msg, {"predKind": msg})
    params, perr = store.clean_params(algo, b.get("params"))
    errors.update(perr)
    ths, terr = store.clean_thresholds(algo, b.get("thresholds"))
    errors.update(terr)
    feats = [str(x).upper() for x in (b.get("features") or []) if str(x).strip()]
    feats = list(dict.fromkeys(feats))
    master = store.feature_master()
    usable = {f["code"] for f in master if f["collected"]}
    decay_hl = next((f.get("decayHalfLifeHr") for f in master if f["code"] == "ALARM_DECAY"), None) or ALARM_DECAY_HALF_LIFE_H
    if not feats:
        errors["features"] = "사용 지표를 1개 이상 선택하십시오."
    elif any(f not in usable for f in feats):
        errors["features"] = "수집하지 않거나 없는 지표는 테스트할 수 없습니다."
    state = str(b.get("stateCond") or "HOLD").upper()
    if state not in store.STATES:
        errors["stateCond"] = "비교 상태가 올바르지 않습니다."
    t = b.get("test") if isinstance(b.get("test"), dict) else {}
    tf, tt = _parse_dt(t.get("trainFrom"), "test.trainFrom", errors), _parse_dt(t.get("trainTo"), "test.trainTo", errors)
    sf, st = _parse_dt(t.get("testFrom"), "test.testFrom", errors), _parse_dt(t.get("testTo"), "test.testTo", errors)
    if tf and tt and tf >= tt:
        errors["test.trainTo"] = "학습 종료는 학습 시작보다 뒤여야 합니다."
    if sf and st and sf >= st:
        errors["test.testTo"] = "테스트 종료는 테스트 시작보다 뒤여야 합니다."
    if tt and sf and sf < tt:
        errors["test.testFrom"] = "테스트 기간은 학습 기간이 끝난 뒤여야 합니다(겹치면 결과가 부풀려집니다)."
    if tf and st and (st - tf).days > MAX_SPAN_DAYS:
        errors["test.testTo"] = f"학습 시작부터 테스트 종료까지 {MAX_SPAN_DAYS}일 이내로 고르세요."
    # 부스팅은 모델의 예측 기간(일)으로 정답을 만든다(12-28 사용자 결정) — 판정 구간·최소 알람 수 입력은 쓰지 않음
    hz = None
    if algo == "BOOSTING":
        hz = store._to_int(b.get("horizonDays") if b.get("horizonDays") not in (None, "") else 7)
        if hz is None or not (1 <= hz <= 30):
            errors["horizonDays"] = "예측 기간은 1~30일 사이의 정수여야 합니다."
            hz = None
        t = {k: v for k, v in t.items() if k not in ("labelHours", "minAlarms")}
    lh = store._to_int(t.get("labelHours") if t.get("labelHours") not in (None, "") else LABEL_HOURS_DEFAULT)
    if kind.supervised(algo) and (lh is None or not (1 <= lh <= 168)):
        errors["test.labelHours"] = "사건 판정 구간은 1~168시간 사이의 정수여야 합니다."
    ma = t.get("minAlarms")
    ma = None if ma in (None, "") else store._to_int(ma)
    if kind.supervised(algo) and t.get("minAlarms") not in (None, "") and (ma is None or not (1 <= ma <= 50)):
        errors["test.minAlarms"] = "최소 알람 수는 1~50 사이의 정수여야 합니다(비우면 자동)."
    rh = t.get("restartHours")
    rh = RESTART_HOURS_DEFAULT if rh in (None, "") else store._to_int(rh)
    if rh is None or not (0 <= rh <= RESTART_HOURS_MAX):
        errors["test.restartHours"] = f"재가동 후 제외는 0~{RESTART_HOURS_MAX}시간 사이의 정수여야 합니다."
    if errors:
        raise EngineError(400, "validation", "입력값을 확인하세요.", errors)
    return {"restartHours": rh, "predKind": kind.code,
            "algo": algo, "params": params, "thresholds": ths, "features": feats, "state": state,
            "target": str(b.get("targetId") or ""), "trainFrom": tf, "trainTo": tt, "testFrom": sf, "testTo": st,
            "labelHours": lh or LABEL_HOURS_DEFAULT, "minAlarms": ma, "decayHalfLife": decay_hl,
            **({"horizonHours": hz * 24} if hz else {})}


async def suggest_periods(target_id: str, horizon_days: Optional[int] = None) -> dict:
    """테스트 기간 추천 — 이력이 있는 마지막 날까지(알람이 있는 날 기준), 앞 60% 학습 / 뒤 40% 테스트.
       예측 기간(부스팅)을 주면 끝을 '지금 − 예측 기간'으로 당긴다(그 뒤는 정답을 아직 모름)."""
    t = await _target_points(target_id)
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    last = store._q("SELECT MAX(alarm_dt) b FROM ez_bot_mes.bot_prc_alarm WHERE fac_code = :f AND use_yn = 'Y'",
                    {"f": t["fac"]})
    end = now
    if last and last[0].get("b"):
        end = min(now, (last[0]["b"] + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0))
    if horizon_days:
        end = min(end, (now - timedelta(days=int(horizon_days))).replace(hour=0))
    start = end - timedelta(days=14)
    try:
        h = await _history(t["point"]["equipId"], [t["point"]["pvAddress"].upper()], start, end)
        pts = next(iter(h.values()), [])
        if pts:
            first = datetime.fromtimestamp(pts[0][0]).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            start = max(start, first)
    except Exception:  # noqa: BLE001
        pass
    cut = start + (end - start) * 0.6
    cut = cut.replace(minute=0, second=0, microsecond=0)
    f = lambda d: d.strftime("%Y-%m-%d %H:%M")
    return {"trainFrom": f(start), "trainTo": f(cut), "testFrom": f(cut), "testTo": f(end),
            "labelHours": LABEL_HOURS_DEFAULT, "minAlarms": "", "restartHours": RESTART_HOURS_DEFAULT}


def run_on_rows(c: dict, rows: list, alarms: list) -> dict:
    """시간 행으로 학습·테스트 (DB·수집기 없이 — 테스트 대상)"""
    algo, feats = c["algo"], c["features"]
    kind = kinds.get(c.get("predKind"))            # 비어 있으면 문제 발생 예측(기존 모델·기존 호출)
    if kind is None or not kind.available:
        raise EngineError(400, "validation", "값 예측은 준비 중입니다." if kind else "예측 종류가 올바르지 않습니다.")
    dg = kind.digits(algo)
    rh = c.get("restartHours", RESTART_HOURS_DEFAULT)
    mark_restart(rows, rh)
    kind.make_labels(c, rows, alarms)
    missing = [f for f in feats if f in ("ADJ_DIFF", "BELT_SPEED") and all(r.get(f) is None for r in rows)]
    if missing:
        msg = {"ADJ_DIFF": "옆 존 값이 없어 '인접 존 차이'를 만들 수 없습니다.",
               "BELT_SPEED": "이 설비에는 벨트 속도 주소가 없어 '벨트 속도'를 쓸 수 없습니다."}
        raise EngineError(400, "validation", msg[missing[0]], {"features": msg[missing[0]]})
    in_tr = lambda r: c["trainFrom"] <= r["hour"] < c["trainTo"]
    in_te = lambda r: c["testFrom"] <= r["hour"] < c["testTo"]
    excl = lambda r: r["state"] == "STOP" or r.get("restart")
    usable = usable_rows(rows, c["state"], feats)   # 학습 가능 점검과 같은 조건(한 곳)
    train = [r for r in usable if in_tr(r)]
    test = [r for r in usable if in_te(r)]
    stop_tr = sum(1 for r in rows if in_tr(r) and r["state"] == "STOP")
    rst_tr = sum(1 for r in rows if in_tr(r) and r.get("restart"))
    sname = store.STATES[c["state"]]
    unk = sum(1 for r in rows if r.get("labelUnknown") and (in_tr(r) or in_te(r)))
    unk_msg = (f" 예측 기간({c['horizonHours'] // 24}일) 뒤의 기록이 아직 없어 {unk}시간은 정답을 몰라 뺐습니다."
               if unk and c.get("horizonHours") else "")
    if len(train) < MIN_TRAIN_ROWS:
        more = f" (정지 {stop_tr}시간·재가동 직후 {rst_tr}시간은 뺐습니다)" if stop_tr or rst_tr else ""
        raise EngineError(400, "no_data", f"학습 기간에 '{sname}' 상태 기록이 {len(train)}시간뿐입니다{more}. "
                                          f"최소 {MIN_TRAIN_ROWS}시간이 필요합니다 — 기간을 넓히거나 비교 상태를 바꾸세요.{unk_msg}")
    if not test:
        raise EngineError(400, "no_data", f"테스트 기간에 '{sname}' 상태 기록이 없습니다 — 기간을 바꾸세요.{unk_msg}")
    X = [[r[f] for f in feats] for r in train]
    Xt = [[r[f] for f in feats] for r in test]
    y = [r.get("label", 0) for r in train]
    yt = [r.get("label", 0) for r in test]
    kind.check_train(algo, y)
    model = kind.fit(algo, c["params"], X, y)
    vals = kind.predict(algo, model, Xt)

    th_col = kind.threshold_col(algo)
    ths = [(t["level"], t[th_col]) for t in c["thresholds"]]
    example = False
    if not ths:
        example = True
        ths = list(zip([k for k, _ in store.LEVELS], EXAMPLE_TH[algo]))
    timeline = [{"t": r["hour"].strftime("%Y-%m-%d %H:%M"), "v": round(v, dg),
                 "level": level_of(v, ths), "alarms": r["alarmCount"], "label": r.get("label")}
                for r, v in zip(test, vals)]

    # 지표별 — 정상 범위(학습 기간 5~95%), 최신 시간 영향(그 지표만 학습 중앙값으로 바꿨을 때 줄어드는 양),
    #          평균 영향(테스트 기간 전체), 그 지표 하나만으로 만든 모델의 예상 값·단계
    latest = Xt[-1]
    base_latest = vals[-1]
    medians = [_quantile([x[i] for x in X], 0.5) for i in range(len(feats))]
    per = []
    abl_latest, abl_mean = [], []
    for i, f in enumerate(feats):
        Xa = [row[:i] + [medians[i]] + row[i + 1:] for row in Xt]
        va = kind.predict(algo, model, Xa)
        abl_latest.append(base_latest - va[-1])
        abl_mean.append(sum(abs(a - b) for a, b in zip(vals, va)) / len(vals))
    tot_latest = sum(abs(d) for d in abl_latest) or 1.0
    tot_mean = sum(abl_mean) or 1.0
    for i, f in enumerate(feats):
        col = [x[i] for x in X]
        p5, p95 = _quantile(col, 0.05), _quantile(col, 0.95)
        v = latest[i]
        dev = 0.0 if p5 <= v <= p95 else (v - p95 if v > p95 else v - p5)
        single = kind.fit(algo, c["params"], [[x[i]] for x in X], y)
        sv = kind.predict(algo, single, [[x[i]] for x in Xt])
        per.append({
            "code": f, "name": FEATURE_NAMES.get(f, f), "unit": FEATURE_UNITS.get(f, ""),
            "latest": round(v, 3), "p5": round(p5, 3), "p95": round(p95, 3), "deviation": round(dev, 3),
            "inRange": dev == 0.0,
            "effect": round(abl_latest[i], dg),
            "effectShare": round(abs(abl_latest[i]) / tot_latest * 100, 1),
            "importance": round(abl_mean[i] / tot_mean * 100, 1),
            "single": round(sv[-1], dg),
            "singleLevel": level_of(sv[-1], ths),
            "singleAlertHours": sum(1 for s in sv if level_of(s, ths)),
        })

    # 테스트 지표
    hours = len(test)
    weeks = max(hours / 168.0, 1e-9)
    alert = [level_of(v, ths) is not None for v in vals]
    m = {"trainHours": len(train), "testHours": hours, "alertHours": sum(alert),
         "alertsPerWeek": round(sum(alert) / weeks, 1),
         "levelHours": {k: sum(1 for x in timeline if x["level"] == k) for k, _ in store.LEVELS},
         "alarmHoursTest": sum(1 for r in test if r["alarmCount"] > 0),
         "restartHours": rh, "stopHoursTrain": stop_tr, "restartHoursTrain": rst_tr,
         "stopHoursTest": sum(1 for r in rows if in_te(r) and r["state"] == "STOP"),
         "restartHoursTest": sum(1 for r in rows if in_te(r) and r.get("restart"))}
    m.update(kind.test_metrics(c, model, test, vals, alert, y, yt))   # 적중·놓침·AUC 등은 종류마다 다름

    warnings = []
    if len({round(v, 6) for v in vals}) == 1:
        warnings.append("테스트 기간 모든 시간의 값이 같습니다 — 학습 기록이 적어 모델이 기록을 나누지 못했습니다"
                        + (" (부스팅은 한 칸에 최소 20개 기록이 필요)" if algo == "BOOSTING" else "") + ". 학습 기간을 넓히세요.")
    warnings += kind.test_warnings(c, m)
    if example:
        warnings.append("알림 기준을 입력하지 않아 예시 기준으로 단계를 표시했습니다.")
    # 테스트 기간의 정지·재가동 직후 시간 — 그래프에 회색 구간으로(점수 없음)
    excluded = [{"t": r["hour"].strftime("%Y-%m-%d %H:%M"), "kind": "STOP" if r["state"] == "STOP" else "RESTART",
                 "by": r.get("stopBy"), "alarms": r["alarmCount"]}
                for r in sorted(rows, key=lambda x: x["hour"]) if in_te(r) and excl(r)]
    now_ex = excluded[-1] if excluded and excluded[-1]["t"] > timeline[-1]["t"] else None
    lv = level_of(base_latest, ths)
    return {"excluded": excluded,
            "nowExcluded": now_ex,
        "warnings": warnings,
        "algo": algo, "valueKind": th_col, "predKind": kind.code,
        "thresholds": [{"level": k, "name": dict(store.LEVELS)[k], "value": v} for k, v in ths],
        "exampleThresholds": example,
        "latest": {"t": timeline[-1]["t"], "value": timeline[-1]["v"], "level": lv,
                   "levelName": dict(store.LEVELS).get(lv, "정상")},
        "timeline": timeline, "features": per, "metrics": m,
        "notice": "시뮬레이터 값과 짧은 이력으로 계산한 결과입니다 — 기능 확인용이며 저장하지 않습니다.",
    }


async def run_test(body: dict) -> dict:
    c = _clean_test(body)
    tmap = {t["targetId"] for t in await store.targets()}
    if c["target"] not in tmap:
        raise EngineError(400, "validation", "등록되지 않은 대상입니다.", {"targetId": "등록되지 않은 대상입니다."})
    started = time.monotonic()
    known = None
    if c.get("horizonHours"):
        known = min(datetime.now().replace(minute=0, second=0, microsecond=0),
                    c["testTo"] + timedelta(hours=c["horizonHours"]))
        c["labelKnownUntil"] = known
    rows, _t, alarms = await load_rows(c["target"], c["trainFrom"], c["testTo"], c["decayHalfLife"], alarm_until=known)
    out = await asyncio.to_thread(run_on_rows, c, rows, alarms)
    out["elapsedMs"] = int((time.monotonic() - started) * 1000)
    out["period"] = {k: c[k].strftime("%Y-%m-%d %H:%M") for k in ("trainFrom", "trainTo", "testFrom", "testTo")}
    return out


# =============================================
# ④ 저장 전 학습 가능 여부 점검 (2026-12-28, 통합 요청서 3단계 B-3) — 읽기만, 저장 안 함, 저장을 막지 않음
# =============================================
CHECK_TIMEOUT_SEC = 10        # 넘으면 "확인할 수 없습니다"
CHECK_CACHE_SEC = 60          # 같은 조건 반복 점검은 1분 동안 같은 답
CHECK_MAX_DAYS = 90           # ⚠️ '전체'·긴 '최근 N일'도 최근 90일까지만 센다(수집기 이력 읽기 시간). 도움말에 적음
_check_cache: dict = {}


def check_range(scope: dict, now: datetime) -> tuple:
    """학습 데이터 범위 → (시작, 끝). 끝 = 지금(정시), 시작은 방식대로 하되 최근 CHECK_MAX_DAYS 일보다 앞으로 가지 않는다."""
    end = now.replace(minute=0, second=0, microsecond=0)
    floor = end - timedelta(days=CHECK_MAX_DAYS)
    wt = scope.get("train_window_type") or "all"
    start = floor
    if wt == "recent_days" and scope.get("train_window_days"):
        start = end - timedelta(days=int(scope["train_window_days"]))
    elif wt == "since_date" and scope.get("train_since_date"):
        start = datetime.strptime(scope["train_since_date"], "%Y-%m-%d")
    return max(start, floor), end


def _clean_check(body: dict, pcat: Optional[dict] = None) -> dict:
    """점검 조건 — 대상·비교 상태·사건 정의·예측 기간·지표·학습 데이터 범위. 틀린 칸은 EngineError(400, fields)."""
    b = body if isinstance(body, dict) else {}
    algo = str(b.get("algoType") or "").upper()
    if algo not in store.ALGOS:
        raise EngineError(400, "validation", "알고리즘이 올바르지 않습니다.", {"algoType": "알고리즘이 올바르지 않습니다."})
    kind = kinds.get(b.get("predKind"))
    if kind is None or not kind.available:
        msg = "값 예측은 준비 중입니다." if kind else "예측 종류가 올바르지 않습니다."
        raise EngineError(400, "validation", msg, {"predKind": msg})
    errors = {}
    target = str(b.get("targetId") or "")
    feats = list(dict.fromkeys(str(x).upper() for x in (b.get("features") or []) if str(x).strip()))
    master = store.feature_master()
    usable = {f["code"] for f in master if f["collected"]}
    mixed = None
    if kind.param_features(algo):       # 12-31 파라미터별 지표 — 대상 설비는 지표에서
        from app.core import ai_param_features as apf
        usable = {c for c, it in ((pcat or {}).get("byCode") or {}).items() if it["collected"]}
        fac, mixed = apf.facility_of(feats)
        target = fac or ""
    if not feats:
        errors["features"] = "사용 지표를 1개 이상 선택하십시오."
    elif mixed:
        errors["features"] = mixed
    elif any(f not in usable for f in feats):
        errors["features"] = "수집하지 않거나 없는 지표는 점검할 수 없습니다."
    state = str(b.get("stateCond") or "HOLD").upper()
    if state not in store.STATES:
        errors["stateCond"] = "비교 상태가 올바르지 않습니다."
    events = [str(x).upper() for x in (b.get("eventTypes") or [])]
    if kind.supervised(algo) and not events:
        errors["eventTypes"] = "사건 정의를 1개 이상 선택하세요."
    h = store._to_int(b.get("horizonDays")) if b.get("horizonDays") not in (None, "") else 7
    if kind.supervised(algo) and (h is None or not (1 <= h <= 30)):
        errors["horizonDays"] = "예측 기간은 1~30일 사이의 정수여야 합니다."
    scope, serr = store.clean_scope(algo, b.get("trainScope"))
    errors.update(serr)
    if errors:
        raise EngineError(400, "validation", "입력값을 확인하세요.", errors)
    decay_hl = next((f.get("decayHalfLifeHr") for f in master if f["code"] == "ALARM_DECAY"), None) or ALARM_DECAY_HALF_LIFE_H
    return {"algo": algo, "predKind": kind.code, "target": target, "features": feats, "state": state,
            "eventTypes": sorted(set(events)), "horizonDays": h, "scope": scope, "decayHalfLife": decay_hl,
            "minRows": scope["min_train_rows"], "minEvents": scope.get("min_events")}


async def _check(c: dict, now: datetime) -> dict:
    kind = kinds.get(c["predKind"])
    frm, to = check_range(c["scope"], now)
    rows, _t, alarms = await load_rows(c["target"], frm, to, c["decayHalfLife"], feats=c["features"])
    mark_restart(rows, RESTART_HOURS_DEFAULT)
    if c["algo"] == "BOOSTING" and c.get("horizonDays"):
        add_start_labels(rows, alarms, c["horizonDays"] * 24, to)   # 학습과 같게 — 마지막 예측 기간은 정답을 몰라 뺀다
    out = kind.trainable(c, usable_rows(rows, c["state"], c["features"]))
    out["range"] = {"from": frm.strftime("%Y-%m-%d %H:%M"), "to": to.strftime("%Y-%m-%d %H:%M")}
    return out


async def check_trainable(body: dict, now: Optional[datetime] = None) -> dict:
    """→ {verdict: OK | LACK_ROWS | LACK_EVENTS | UNKNOWN, rows, events, minRows, minEvents, range, cached}
       ⚠️ 시간 초과·수집기 오류는 UNKNOWN("확인할 수 없습니다") — 자세한 내용은 서버 로그에만(주소·SQL 노출 금지).
       입력이 틀리면 EngineError(400) 그대로(화면은 '확인할 수 없습니다'로 보임)."""
    import json
    import logging
    own_kind = kinds.get(body.get("predKind")) if isinstance(body, dict) else None
    if own_kind is not None:
        own = await own_kind.check_trainable(body, now)   # 종류만의 점검(값 예측: 배치 수 기준)
        if own is not None:
            return own
    pk = kinds.get(body.get("predKind")) if isinstance(body, dict) else None
    pmode = bool(pk and pk.param_features(str((body or {}).get("algoType") or "").upper()))
    pcat = None
    if pmode:
        from app.core import ai_param_features as apf
        pcat = await apf.catalog()
    c = _clean_check(body, pcat)
    tmap = {f["facCode"] for f in pcat["facilities"]} if pmode else {t["targetId"] for t in await store.targets()}
    if c["target"] not in tmap:
        raise EngineError(400, "validation", "등록되지 않은 대상입니다.", {"targetId": "등록되지 않은 대상입니다."})
    now = now or datetime.now()
    key = json.dumps({k: c[k] for k in ("algo", "predKind", "target", "features", "state", "eventTypes", "horizonDays", "scope")},
                     sort_keys=True, ensure_ascii=False, default=str)
    hit = _check_cache.get(key)
    if hit and time.monotonic() - hit[1] < CHECK_CACHE_SEC:
        return {**hit[0], "cached": True}
    try:
        out = await asyncio.wait_for(_check(c, now), timeout=CHECK_TIMEOUT_SEC)
    except asyncio.TimeoutError:
        logging.getLogger("ai_models").warning("학습 가능 점검 시간 초과(%s초) target=%s", CHECK_TIMEOUT_SEC, c["target"])
        return {"verdict": "UNKNOWN", "reason": "timeout"}
    except EngineError as e:
        if e.status == 400:
            raise
        logging.getLogger("ai_models").warning("학습 가능 점검 실패: %s", e.message)
        return {"verdict": "UNKNOWN", "reason": e.kind}
    except Exception:  # noqa: BLE001
        logging.getLogger("ai_models").exception("학습 가능 점검 실패")
        return {"verdict": "UNKNOWN", "reason": "error"}
    if len(_check_cache) > 128:
        _check_cache.clear()
    _check_cache[key] = (out, time.monotonic())
    return {**out, "cached": False}


async def _check_value(body: dict, now: Optional[datetime] = None) -> dict:
    """값 예측 학습 가능 여부 — 조회된 배치 수, 정답(최종 경도)이 연결된 배치 수, 학습에 쓸 수 있는 배치 수.
       같은 조건 1분 캐시, 10초 제한. 읽기만 한다."""
    import json
    import logging
    from app.core import ai_value_data as vd
    from app.core import ai_value_train as vt
    algo = str(body.get("algoType") or "").upper()
    if algo != "BOOSTING":
        raise EngineError(400, "validation", "값 예측은 부스팅 모델만 됩니다.", {"predKind": "값 예측은 부스팅 모델만 됩니다."})
    target = str(body.get("targetId") or "")
    measure = str((body.get("value") or {}).get("measure") or "").upper() if isinstance(body.get("value"), dict) else ""
    errors = {}
    info = await asyncio.to_thread(vd.target_info, target)
    if not info:
        errors["targetId"] = "등록되지 않은 제품입니다."
    elif measure not in [m["code"] for m in info["measures"]]:
        errors["value.measure"] = "맞힐 값을 선택하세요."
    feats = list(dict.fromkeys(str(x).upper() for x in (body.get("features") or []) if str(x).strip()))
    if info:
        cat = {c["code"] for c in await asyncio.to_thread(vd.feature_catalog, info["facCode"])}
        if not feats:
            errors["features"] = "사용 지표를 1개 이상 선택하십시오."
        elif any(f not in cat for f in feats):
            errors["features"] = "이 설비에 없는 지표는 점검할 수 없습니다."
    scope, serr = store.clean_scope(algo, body.get("trainScope"))
    errors.update(serr)
    if errors:
        raise EngineError(400, "validation", "입력값을 확인하세요.", errors)
    c = {"target": target, "measure": measure, "features": feats, "scope": scope, "minRows": scope["min_train_rows"]}
    key = "VALUE|" + json.dumps(c, sort_keys=True, ensure_ascii=False, default=str)
    hit = _check_cache.get(key)
    if hit and time.monotonic() - hit[1] < CHECK_CACHE_SEC:
        return {**hit[0], "cached": True}
    try:
        out = await asyncio.wait_for(vt.check(c, now or datetime.now()), timeout=CHECK_TIMEOUT_SEC)
    except asyncio.TimeoutError:
        logging.getLogger("ai_models").warning("값 예측 학습 가능 점검 시간 초과(%s초)", CHECK_TIMEOUT_SEC)
        return {"kind": "BATCH", "verdict": "UNKNOWN", "reason": "timeout"}
    except Exception:  # noqa: BLE001
        logging.getLogger("ai_models").exception("값 예측 학습 가능 점검 실패")
        return {"kind": "BATCH", "verdict": "UNKNOWN", "reason": "error"}
    if len(_check_cache) > 128:
        _check_cache.clear()
    _check_cache[key] = (out, time.monotonic())
    return {**out, "cached": False}
