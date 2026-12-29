"""
det_calc.py — 감지 모델(규칙 / 추세 / 격리) 판정 계산 — 순수 함수만 (2026-12-23)
요청서: ez_bot/fererence/추론모델/claude-code-prompt-detection-model.md (7·8번)

  지표 계산  indicator_value()   구간 (base−W, base] 을 요약 — 워드는 수집기 1분 묶음(평균), 비트는 바뀔 때만 저장(직전 값 이어 붙임)
  유지 판정  hold_state()        구간 안 설정값 변화 ≤ band 이고 PV 기울기 |b| ≤ slope_max(시간당) 이면 유지
  규칙       eval_rule()         결과값 = 성립 조건 수 / 전체 조건 수 (조건 1개면 0 또는 1)
  추세       eval_trend()        기울기로 한계까지 남은 시간(시간). 멀어지거나 거의 안 움직이면 값 없음 → 정상
  격리       iso_score()         0~1, 클수록 평소와 다름 (= 원 논문 이상 점수 s(x, n) = -score_samples)
  단계       level_of()          주의 < 경고 < 심각 — 기준을 만족하는 가장 높은 단계
  알림       alert_step()        연속 n회 주의 이상 → 열기, 연속 m회 정상 → 닫기, 열려 있으면 최고 단계만 갱신
  자동 판정  judge()             알림 후 N시간 안에 같은 대상 사건 → HIT, 지나도록 없으면 MISS

⚠️ DB·수집기를 부르지 않는다(시험하기 쉽게). PLC 에 쓰지 않는다.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Optional

METHODS = {"RULE": "규칙", "TREND": "추세", "ISOLATION": "격리"}
METHOD_LABELS = {**METHODS, "BOOSTING": "부스팅"}
# 12-28 명명 규칙 보완 — 서버가 만드는 화면 문구(변경 이력·오류)에 쓰는 약칭. API 의 methodName 값은 그대로(METHODS)
METHOD_SHORT = {"RULE": "Rule", "TREND": "Limit", "ISOLATION": "Isolation", "BOOSTING": "Boosting"}   # 12-28 목록 표시용 — 부스팅 운영 예측 결과·알림이 같은 표에 들어온다(등록 방식은 METHODS 그대로)
OPS = (">", ">=", "<", "<=", "=", "!=")
OP_NAMES = {">": "초과(>)", ">=": "이상(≥)", "<": "미만(<)", "<=": "이하(≤)", "=": "같음(=)", "!=": "다름(≠)"}
AGG = {
    "WORD": (("MEAN", "평균"), ("STD", "변동폭(표준편차)"), ("SLOPE", "기울기(시간당)"), ("MIN", "최솟값"), ("MAX", "최댓값"),
             ("LAST", "마지막 값"), ("DEV_MEAN", "설정값 대비 편차 평균")),
    "BIT": (("ON_RATIO", "ON 비율"), ("CHANGE_COUNT", "변화 횟수")),
    "ALARM": (("COUNT", "발생 횟수"), ("SINCE_LAST", "마지막 알람 후 경과(시간)")),
    # 2026-12-23 DB 값(경도 검사·온도 이력) — 검사·기록할 때만 생기는 값이라 구간 안 건수 기준이 없다(1건 이상이면 계산)
    "DB": (("LAST", "마지막 값"), ("MEAN", "평균"), ("MIN", "최솟값"), ("MAX", "최댓값")),
}
AGG_NAMES = {c: n for v in AGG.values() for c, n in v}
WINDOWS = {"WORD": (10, 30, 60, 240, 1440), "BIT": (10, 30, 60, 240, 1440), "ALARM": (60, 1440, 10080),
           "DB": (60, 240, 1440, 10080)}
# DB 지표로 고를 수 있는 표 — ez_bot_mes 의 MES 동기화 표만(읽기). 설비 칸(fac_code)으로 모델 PLC 의 설비 값만 읽는다.
#   지표 저장: address = 칸 이름, ref_address = 표 이름 (표 구조를 바꾸지 않으려고 편차용 칸을 같이 쓴다)
DB_TABLES = {
    "bot_prc_spc": {"name": "경도 검사", "time": "insp_dt", "skip": ("id",), "skipSuffix": ("_min", "_max"),
                    # 칸 이름 앞부분 → (기준 하한 칸, 기준 상한 칸)
                    "limits": {"surf_hrc": ("surf_hrc_min", "surf_hrc_max"), "core_hrc": ("core_hrc_min", "core_hrc_max"),
                               "ecd": ("ecd_min", "ecd_max")},
                    "limitNames": {"surf_hrc": "표면경도", "core_hrc": "심부경도", "ecd": "유효경화깊이"}},
    "bot_prc_temp": {"name": "온도 이력", "time": "measured_dt", "skip": ("id", "ilbo_code"), "skipSuffix": (),
                     "comment": "bot_prc_temp_comment"},
}
DB_LOOKBACK_D = 60            # 추세 '최근 N개 값'일 때 DB 를 거슬러 읽는 최대 일수


def db_key(table, column) -> str:
    return f"{str(table or '').lower()}.{str(column or '').lower()}"


# 2026-12-23 알람별 판정 — 규칙 모델에 주소를 비운 알람 지표(알람 전체)가 있으면 화면에는 지표 1행이지만
#   판정·결과·알림은 그 PLC 알람 태그마다 따로 한다. 대상 = "PLC:알람주소", 모델 대상(PLC) 행은 대표(가장 높은 단계) 요약.
TARGET_SEP = ":"


def split_alarm(model: dict) -> bool:
    return model.get("method") == "RULE" and any(
        d.get("sourceType") == "ALARM" and not d.get("address") for d in model.get("indicators") or [])


def alarm_target(plc, addr) -> str:
    return f"{plc}{TARGET_SEP}{str(addr or '').upper()}"


def parse_target(target) -> tuple:
    """'PLC:주소' → (PLC, 주소) / 'PLC' → (PLC, None)"""
    s = str(target or "")
    if TARGET_SEP in s:
        a, b = s.split(TARGET_SEP, 1)
        return a, b or None
    return s, None


def alert_levels(rows: list, bases: list, missing_normal: bool) -> list:
    """알림 판정용 최근 단계 — rows: {기준시각: 단계}, bases: 오래된 것 → 최신.
       알람별 대상은 정상이면 행을 남기지 않으므로 빠진 시각 = 정상(missing_normal). 그 밖에는 빠진 시각을 건너뛴다."""
    out = []
    for b in bases:
        if b in rows:
            out.append(rows[b])
        elif missing_normal:
            out.append("NORMAL")
    return out


def rule_summary(per: list, total: int) -> tuple:
    """알람별 판정 [(주소, 이름, 값, 단계, 근거)] → (대표 값, 대표 단계, 근거) — 가장 높은 단계, 같으면 큰 값"""
    if not per:
        return None, "NODATA", f"알람 태그 {total}개 — 판정할 알람이 없습니다."
    ranked = sorted(per, key=lambda p: (RANK.get(p[3], -1), p[2] if p[2] is not None else -1), reverse=True)
    top = ranked[0]
    bad = [p for p in ranked if RANK.get(p[3], 0) >= 1]
    hit = [p for p in ranked if p[2] is not None and p[2] >= 1 - 1e-9]
    head = f"알람 {total}개 따로 판정 · 성립 {len(hit)}개 · 주의 이상 {len(bad)}개"
    names = [f"{p[0]}{('(' + p[1] + ')') if p[1] else ''} {LEVEL_NAMES.get(p[3], p[3])}" for p in (bad or hit)[:5]]
    return top[2], top[3], head + (" — " + ", ".join(names) if names else "")
WINDOW_NAMES = {10: "10분", 30: "30분", 60: "1시간", 240: "4시간", 1440: "24시간", 10080: "7일"}
LEVELS = (("OBSERVE", "주의"), ("CAUTION", "경고"), ("WARNING", "심각"))
LEVEL_NAMES = {"NORMAL": "정상", "OBSERVE": "주의", "CAUTION": "경고", "WARNING": "심각", "NODATA": "데이터 부족", "SKIP": "대상 외"}
RANK = {"NORMAL": 0, "OBSERVE": 1, "CAUTION": 2, "WARNING": 3}
STEP_MIN = 10
SAMPLE_MIN_RATIO = 0.5        # 구간 안 원본 건수가 기대치의 이 비율 미만이면 지표 값 없음(NULL) → 모델 NODATA
SINCE_LAST_CAP_H = 168.0      # 마지막 알람 후 경과 시간 상한(7일)
TREND_MIN_POINTS = 5


def floor_base(dt: datetime) -> datetime:
    """기준 시각 — 10분 단위로 내림 (10:10:07 → 10:10)"""
    return dt.replace(minute=dt.minute - dt.minute % STEP_MIN, second=0, microsecond=0)


def ts(dt: datetime) -> float:
    return dt.timestamp()


# =============================================
# 지표
# =============================================
def _in_window(pts, base, win_min):
    lo = base - win_min * 60
    return [(t, v) for t, v in pts or [] if lo < t <= base and v is not None]


def _slope_per_hour(pairs) -> Optional[float]:
    """최소제곱 기울기(시간당). 점이 2개 미만이거나 시간이 한 점이면 None"""
    if len(pairs) < 2:
        return None
    t0 = pairs[0][0]
    xs = [(t - t0) / 3600.0 for t, _ in pairs]
    ys = [float(v) for _, v in pairs]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def _std(vals) -> Optional[float]:
    if len(vals) < 2:
        return None
    m = sum(vals) / len(vals)
    return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals))


def bit_state_at(pts, t, now_value=None):
    """비트(바뀔 때만 저장) t 시각의 값 — t 이전 점이 있으면 그 값, 없고 뒤에 점이 있으면 첫 점의 반대,
       점이 하나도 없으면 지금 값(그동안 바뀐 적 없음), 그것도 없으면 None"""
    last = None
    for tt, v in pts or []:
        if tt > t:
            break
        last = v
    if last is not None:
        return bool(last)
    if pts:
        return not bool(pts[0][1])
    return None if now_value is None else bool(now_value)


def indicator_value(ind: dict, data: dict, base: float, sample_ratio: float = SAMPLE_MIN_RATIO) -> tuple:
    """지표 하나 → (값 또는 None, 원본 건수)
       ind: {sourceType, address, refAddress, aggMethod, aggWindowMin}
       data: {"word": {주소: [(epoch, 값)] 1분 묶음}, "bit": {주소: [(epoch, bool)]}, "bitNow": {주소: bool},
              "events": [(epoch, 주소)] 이 PLC 알람 발생}"""
    src, m, w = ind["sourceType"], ind["aggMethod"], int(ind["aggWindowMin"])
    addr = (ind.get("address") or "").upper()
    need = max(1, math.ceil(w * sample_ratio))
    if src == "WORD":
        pts = _in_window((data.get("word") or {}).get(addr), base, w)
        if m == "DEV_MEAN":
            ref = dict(_in_window((data.get("word") or {}).get((ind.get("refAddress") or "").upper()), base, w))
            pairs = [(t, float(v) - float(ref[t])) for t, v in pts if t in ref and ref[t] is not None]
            if len(pairs) < need:
                return None, len(pairs)
            return sum(v for _, v in pairs) / len(pairs), len(pairs)
        n = len(pts)
        if n < need:
            return None, n
        vals = [float(v) for _, v in pts]
        if m == "MEAN":
            return sum(vals) / n, n
        if m == "STD":
            return _std(vals), n
        if m == "SLOPE":
            return _slope_per_hour(pts), n
        if m == "MIN":
            return min(vals), n
        if m == "MAX":
            return max(vals), n
        if m == "LAST":
            return vals[-1], n
        return None, n
    if src == "BIT":
        pts = (data.get("bit") or {}).get(addr) or []
        now_v = (data.get("bitNow") or {}).get(addr)
        lo = base - w * 60
        start = bit_state_at(pts, lo, now_v)
        if start is None:
            return None, 0
        inside = [(t, bool(v)) for t, v in pts if lo < t <= base]
        changes, on_sec, cur, at = 0, 0.0, start, lo
        for t, v in inside:
            if v != cur:
                changes += 1
            if cur:
                on_sec += t - at
            cur, at = v, t
        if cur:
            on_sec += base - at
        if m == "ON_RATIO":
            return on_sec / (w * 60.0), len(inside) + 1
        if m == "CHANGE_COUNT":
            return float(changes), len(inside) + 1
        return None, 0
    if src == "ALARM":
        evs = [t for t, a in data.get("events") or [] if not addr or str(a or "").upper() == addr]
        if m == "COUNT":
            n = sum(1 for t in evs if base - w * 60 < t <= base)
            return float(n), n
        if m == "SINCE_LAST":
            past = [t for t in evs if t <= base]
            if not past:
                return SINCE_LAST_CAP_H, 0
            return min(SINCE_LAST_CAP_H, (base - max(past)) / 3600.0), 1
    if src == "DB":
        pts = _in_window((data.get("db") or {}).get(db_key(ind.get("refAddress"), ind.get("address"))), base, w)
        if not pts:
            return None, 0
        vals = [float(v) for _, v in pts]
        n = len(vals)
        return {"LAST": vals[-1], "MEAN": sum(vals) / n, "MIN": min(vals), "MAX": max(vals)}.get(m), n
    return None, 0


def hold_state(pv_pts, sv_pts, base: float, win_min: int = STEP_MIN, band: float = 2.0, slope_max: float = 10.0):
    """유지 구간인지 — True(유지) / False(승온·강온 → 대상 외) / None(값 없음)
       설정값 최대−최소 ≤ band 이고 PV 기울기 절댓값 ≤ slope_max(시간당)"""
    sv = [float(v) for _, v in _in_window(sv_pts, base, win_min)]
    pv = _in_window(pv_pts, base, win_min)
    if len(sv) < max(1, win_min // 2) or len(pv) < max(2, win_min // 2):
        return None
    if max(sv) - min(sv) > band:
        return False
    b = _slope_per_hour(pv)
    return b is not None and abs(b) <= slope_max


# =============================================
# 규칙 / 추세 / 격리
# =============================================
def compare(v, op, ref) -> bool:
    v, ref = float(v), float(ref)
    return {">": v > ref, ">=": v >= ref, "<": v < ref, "<=": v <= ref,
            "=": abs(v - ref) < 1e-9, "!=": abs(v - ref) >= 1e-9}.get(op, False)


def eval_rule(conds: list, values: dict) -> tuple:
    """conds: [{indicatorId, op, value, label}], values: {indicatorId: 값|None}
       → (성립 비율 또는 None(NODATA), 근거 문자열)"""
    if not conds:
        return None, "조건 없음"
    hit, missing, parts = 0, [], []
    for c in conds:
        v = values.get(c["indicatorId"])
        if v is None:
            missing.append(c.get("label") or str(c["indicatorId"]))
            continue
        ok = compare(v, c["op"], c["value"])
        hit += ok
        parts.append(f"{'●' if ok else '○'} {c.get('label') or c['indicatorId']} {fmt(v)} {c['op']} {fmt(c['value'])}")
    if missing:
        return None, "값 없음: " + ", ".join(missing[:3])
    return hit / len(conds), f"성립 {hit}/{len(conds)} — " + " · ".join(parts)


# 12-28 파트 3 R1 — Rule "설정값 ± 허용폭" 비교
#   결과값 = |감시 값 − 설정값 태그의 현재 값|. 허용폭 안이면 정상, 넘으면 단계 기준(차이 ≥ N)으로 단계를 정한다.
#   설정값을 읽지 못하면 판정하지 않는다(NODATA — 틀린 알림 금지). 설정값이 바뀐 뒤 안정 대기 N분은 대상 외(SKIP).
RULE_TYPES = {"COND": "조건표", "SETPOINT": "설정값 ± 허용폭", "PROGRESS": "진행 비트(승온·강온)", "PATTERN": "패턴 규칙(LOT 단위)",
              "DOWNTIME": "비가동 감지"}      # 12-29 파트 5 — 비가동 감지 → 비가동 이력 자동 기록
# 12-29 파트 5 비가동 감지 — 신호마다 ON일 때/OFF일 때 비가동, 여러 신호는 하나라도/모두
DT_WHEN = {"ON": "ON일 때", "OFF": "OFF일 때"}
DT_COMBINE = {"OR": "하나라도 만족", "AND": "모두 만족"}
DT_DAYS = ("월", "화", "수", "목", "금", "토", "일")
# 12-28 파트 3 R3 — 패턴 운전 1회 결과 종합 판정 (주의·경고·심각 + 평가 불가 / 알 수 없는 패턴)
RUN_LEVEL_NAMES = {"NORMAL": "정상", "OBSERVE": "주의", "CAUTION": "경고", "WARNING": "심각", "NOEVAL": "평가 불가", "UNKNOWN": "알 수 없는 패턴"}
SV_FRESH_MIN = 10      # 설정값 최근 값으로 인정하는 범위(분) — 1분 묶음이 이 안에 하나도 없으면 "읽을 수 없음"


def sv_at(sv_pts, base: float, fresh_min: int = SV_FRESH_MIN):
    """base 이전 가장 최근 설정값(fresh_min 분 안) 또는 None"""
    got = [(t, v) for t, v in sv_pts or [] if v is not None and base - fresh_min * 60 < t <= base]
    return float(got[-1][1]) if got else None


def sv_changed_at(sv_pts, base: float, stable_min) -> Optional[float]:
    """안정 대기 안(base − stable_min 분 ~ base)에서 설정값이 마지막으로 바뀐 시각, 없으면 None"""
    if not stable_min:
        return None
    lo = base - float(stable_min) * 60
    pts = [(t, float(v)) for t, v in sv_pts or [] if v is not None and t <= base]
    last = None
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t1 > lo and abs(v1 - v0) > 1e-9:
            last = t1
    return last


def eval_setpoint(watch, sv_pts, base: float, rule: dict, name: str = "") -> tuple:
    """→ (결과값 | None, hint, 근거, info)   hint: OK / IN_TOL / NOSV / NODATA / STABLE"""
    unit = f" {rule['unit']}" if rule.get("unit") else ""
    tol = float(rule.get("tol") or 0)
    sv = sv_at(sv_pts, base)
    if sv is None:
        return None, "NOSV", "설정값을 읽을 수 없음 — 판정하지 않습니다.", {}
    ch = sv_changed_at(sv_pts, base, rule.get("stableMin"))
    if ch is not None:
        left = int(math.ceil((ch + float(rule["stableMin"]) * 60 - base) / 60))
        return None, "STABLE", f"설정값이 바뀐 뒤 안정 대기 중 — {max(left, 1)}분 뒤에 판정합니다.", {"sv": sv}
    if watch is None:
        return None, "NODATA", f"값 없음: {name}", {"sv": sv}
    diff = float(watch) - sv
    info = {"sv": sv, "value": float(watch), "diff": diff, "tol": tol, "dir": "UP" if diff > 0 else "DOWN" if diff < 0 else None}
    det = f"{name} {fmt(watch)}{unit} · 설정값 {fmt(sv)} ± {fmt(tol)}{unit} → 차이 {'+' if diff > 0 else ''}{fmt(diff)}{unit}"
    if abs(diff) <= tol:
        return abs(diff), "IN_TOL", det + " (허용폭 안)", info
    return abs(diff), "OK", det, info


# 12-28 파트 3 R2 — 진행 비트(승온·강온) 조건
#   진행 지속 지연: 진행 비트 ON 이 이어진 시간 − 설정시간(워드, 분) = 지연(분). 단계 기준 = "여유 N분 초과"(op >)
#   끊김: OFF 가 gapMin 분 미만이면 같은 진행으로 이어 붙인다(짧은 깜박임·통신 끊김). gapMin 분 이상이면 끝난 것
#   도달 확인: 진행이 끝난 시각의 감시 값이 목표 ± 허용폭 밖이면 "도달 실패" — 그 끝을 판정하는 한 번만(중복 없음)
def progress_runs(pts, base: float, now_value=None, gap_min: float = 2, lookback_from: Optional[float] = None) -> list:
    """비트(바뀔 때만 저장) → ON 구간 [(시작, 끝 | None)] (끝 None = base 에 아직 ON). gap_min 분 미만 OFF 는 이어 붙임"""
    lo = lookback_from if lookback_from is not None else (pts[0][0] - 1 if pts else base - 1)
    state = bit_state_at(pts, lo, now_value)
    runs, start = [], (lo if state else None)
    for t, v in pts or []:
        if t <= lo or t > base:
            continue
        v = bool(v)
        if v and start is None:
            start = t
        elif not v and start is not None:
            runs.append([start, t])
            start = None
    if start is not None:
        runs.append([start, None])
    merged = []
    for r in runs:
        if merged and merged[-1][1] is not None and r[0] - merged[-1][1] < gap_min * 60:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [tuple(r) for r in merged]


def eval_progress(bit_pts, bit_now, set_pts, base: float, rule: dict, thresholds: list, step_min: int = None,
                  pv_pts=None, sv_pts=None, lookback_from: Optional[float] = None, name: str = "") -> dict:
    """→ {level 후보 hint, value(지연 분), detail, oneShot}
       hint: RUN(진행 중) / END(이번 판정에서 끝남) / IDLE(진행 중 아님) / NOSET(설정시간 없음)"""
    step = step_min or STEP_MIN
    gap = float(rule.get("gapMin") if rule.get("gapMin") is not None else 2)
    runs = progress_runs(bit_pts, base, bit_now, gap, lookback_from)
    last = runs[-1] if runs else None
    unit = f" {rule['unit']}" if rule.get("unit") else ""
    if last and (last[1] is None or base - last[1] < gap * 60):
        st = sv_at(set_pts, base)
        if st is None:
            return {"hint": "NOSET", "value": None, "detail": "설정시간을 읽을 수 없음 — 판정하지 않습니다."}
        lb = last[0] <= (lookback_from if lookback_from is not None else -math.inf)
        el = (base - last[0]) / 60
        delay = el - st
        det = (f"{name} 진행 {el:.0f}분{' 이상' if lb else ''} / 설정시간 {fmt(st)}분 → "
               + (f"지연 {fmt(round(delay, 1))}분" if delay > 0 else f"남은 {fmt(round(-delay, 1))}분"))
        return {"hint": "RUN", "value": round(delay, 3), "detail": det, "level": level_of(delay, thresholds)}
    if last and last[1] is not None and base - step * 60 < last[1] + gap * 60 <= base:
        st = sv_at(set_pts, last[1])
        took = (last[1] - last[0]) / 60
        delay = None if st is None else took - st
        det = f"{name} 진행 끝 — 걸린 {took:.0f}분" + (f" / 설정시간 {fmt(st)}분 (지연 {fmt(round(max(delay, 0), 1))}분)" if st is not None else "")
        out = {"hint": "END", "value": None if delay is None else round(delay, 3), "level": "NORMAL", "detail": det}
        if rule.get("arrivePv") and rule.get("arriveSv"):
            pv, sv = sv_at(pv_pts, last[1] + 60, 3), sv_at(sv_pts, last[1] + 60, 3)
            tol = float(rule.get("tol") or 0)
            if pv is None or sv is None:
                out["detail"] += " · 도달 확인: 값을 읽을 수 없음"
            elif abs(pv - sv) <= tol:
                out["detail"] += f" · 도달 ({fmt(pv)}{unit}, 목표 {fmt(sv)} ± {fmt(tol)}{unit})"
            else:
                out.update(level=rule.get("arriveLevel") or "CAUTION", oneShot=True,
                           detail=out["detail"] + f" · 도달 실패 ({fmt(pv)}{unit}, 목표 {fmt(sv)} ± {fmt(tol)}{unit})")
        return out
    return {"hint": "IDLE", "value": None, "level": "NORMAL", "detail": f"{name} 진행 중 아님"}


# 12-28 파트 3 R3 — 패턴 규칙(LOT 단위)
#   운전 1회 = 작업 기록(bot_prc_work) 한 줄의 시작 ~ 종료. 그 LOT 의 패턴 값(패턴 DB 칸) 또는 PLC 설정값 태그 ± 허용폭과
#   항목별 현재값을 비교한다. 패턴 DB 에 스텝(승온·유지·강온) 정보가 없어 스텝 단위 평가는 하지 않는다(현장 태그 확인 뒤 후속).
def item_level(diff, tol, th: dict) -> str:
    """항목 하나 — |차이| ≤ 허용폭 정상, 넘으면 |차이| ≥ 단계 기준 중 가장 높은 단계(기준 미만이면 정상)"""
    a = abs(diff)
    if a <= float(tol or 0):
        return "NORMAL"
    best = "NORMAL"
    for lv, _nm in LEVELS:
        v = (th or {}).get(lv)
        if v is not None and a >= float(v) and RANK[lv] > RANK[best]:
            best = lv
    return best


def work_at(works: list, base: float) -> Optional[dict]:
    """works: [{lotNo, ptrnCode, strt(epoch), end(epoch|None)}] — base 시각에 진행 중인 작업"""
    hit = None
    for w in works or []:
        if w["strt"] <= base and (w["end"] is None or w["end"] > base):
            if hit is None or w["strt"] > hit["strt"]:
                hit = w
    return hit


def eval_pattern(items: list, pvs: list, targets: list, ctx: str = "") -> tuple:
    """→ (단계 | None(평가 불가), 결과값, 근거, 항목별 [{label, pv, target, diff, level}])"""
    per, parts = [], []
    for it, pv, tg in zip(items, pvs, targets):
        u = f" {it['unit']}" if it.get("unit") else ""
        if pv is None or tg is None:
            per.append({"label": it["label"], "pv": pv, "target": tg, "diff": None, "level": None})
            parts.append(f"{it['label']} 평가 불가({'설정값' if tg is None else '현재값'} 없음)")
            continue
        d = float(pv) - float(tg)
        lv = item_level(d, it.get("tol"), it.get("th"))
        per.append({"label": it["label"], "pv": pv, "target": tg, "diff": d, "level": lv})
        parts.append(f"{it['label']} {fmt(pv)}/{fmt(tg)}±{fmt(it.get('tol') or 0)}{u} ({'+' if d > 0 else ''}{fmt(round(d, 3))})"
                     + ("" if lv == "NORMAL" else f" {LEVEL_NAMES[lv]}"))
    ok = [x for x in per if x["level"] is not None]
    det = (ctx + " — " if ctx else "") + " · ".join(parts)
    if not ok:
        return None, None, det, per
    worst = max(ok, key=lambda x: (RANK[x["level"]], abs(x["diff"])))
    return worst["level"], abs(worst["diff"]), det, per


def summarize_item(pv_pts, tg_of, tol, frm: float, to: float) -> dict:
    """운전 1회 항목 요약(1분 값) — 최대 편차(부호 있음), 허용폭 밖 분, 값 개수. tg_of(t) → 그 시각 설정값"""
    mx, out, n = None, 0, 0
    for t, v in pv_pts or []:
        if not frm < t <= to or v is None:
            continue
        tg = tg_of(t)
        if tg is None:
            continue
        d = float(v) - float(tg)
        n += 1
        if mx is None or abs(d) > abs(mx):
            mx = d
        if abs(d) > float(tol or 0):
            out += 1
    return {"maxDev": None if mx is None else round(mx, 4), "outMin": out, "n": n}


def run_overall(levels: list) -> str:
    """운전 중 10분 판정 단계들 → 종합 (가장 높은 단계, 판정된 게 하나도 없으면 평가 불가)"""
    got = [l for l in levels if l in RANK]
    if not got:
        return "NOEVAL"
    return max(got, key=lambda l: RANK[l])


def progress_threshold_error(thresholds: list) -> Optional[str]:
    rows = [t for t in thresholds or [] if t.get("value") is not None]
    if not rows:
        return "주의·경고·심각 중 하나 이상에 여유(분)를 넣으세요."
    if any(float(t["value"]) < 0 for t in rows):
        return "여유는 0분 이상으로 넣으세요."
    return threshold_order_error([{**t, "op": ">"} for t in rows])


def setpoint_threshold_error(thresholds: list, tol) -> Optional[str]:
    """설정값 비교 단계 기준 — 차이 ≥ N, 하나 이상, 주의 < 경고 < 심각, 허용폭 이상"""
    rows = [t for t in thresholds or [] if t.get("value") is not None]
    if not rows:
        return "주의·경고·심각 중 하나 이상에 차이 기준을 넣으세요."
    for t in rows:
        if float(t["value"]) <= 0:
            return "차이 기준은 0보다 크게 넣으세요."
        if tol is not None and float(t["value"]) < float(tol):
            return f"{LEVEL_NAMES[t['level']]} 기준({fmt(t['value'])})이 허용폭({fmt(tol)})보다 작습니다. 허용폭 안은 정상이라 쓰이지 않습니다."
    return threshold_order_error([{**t, "op": ">="} for t in rows])


def _trend_select(pts: list, base: float, p: dict) -> list:
    if str(p.get("windowType") or "MINUTES").upper() == "COUNT":
        return [(t, v) for t, v in pts if t <= base and v is not None][-int(p.get("windowCount") or 20):]
    return _in_window(pts, base, int(p.get("windowMin") or 60))


# 2026-12-23 추세 기준 — "어떤 값이 기준이 되고, 감시 값이 그 범위 안에 있어야 한다"
#   FIXED    직접 입력한 상한·하한 (예전 방식)
#   PATTERN  그 시각 작업 중인 LOT 의 작업표준패턴 하한·상한 (bot_prc_work → bot_mst_pattern, 짝은 bot_mst_pattern_range)
#            또는 패턴 설정값 ± 허용폭 (bot_mst_pattern_tol)
#   PRODUCT  제품 규격 하한·상한 — 경도 검사 행에 함께 기록된 *_min / *_max (그 시각 작업 제품 기준)
#   SETPOINT PLC 설정값 주소 ± 허용폭
BASIS = {"FIXED": "직접 입력", "PATTERN": "패턴 기준", "PRODUCT": "제품 기준", "SETPOINT": "설정값 기준"}


def range_at(steps: list, t: float) -> tuple:
    """steps: [(시작 epoch, 하한, 상한)] 시간순 계단 — t 에 걸린 (하한, 상한). 없으면 (None, None)"""
    lo = hi = None
    for s, a, b in steps or []:
        if s > t:
            break
        lo, hi = a, b
    return lo, hi


def josa(word, a="이", b="가") -> str:
    """받침 있으면 a(이·을·은), 없으면 b(가·를·는). 한글·숫자가 아니면 'a(b)'"""
    w = str(word or "").strip()
    if not w:
        return b
    c = w[-1]
    if "가" <= c <= "힣":
        return a if (ord(c) - 0xAC00) % 28 else b
    if c.isdigit():
        return a if c in "013678" else b
    return f"{a}({b})"


def eval_trend_range(pts: list, steps: list, base: float, p: dict, unit: str = "", name: str = "", basis: str = "") -> tuple:
    """추세 — 요청서(추세 화면 수정) 3번 판정 로직.
       v = 구간의 마지막 값, 기준 [하한, 상한] = 판정 시각의 기준, 기울기 s = 최소제곱 직선의 시간당 기울기.
       LOT·제품이 바뀌어 구간 안에서 기준이 달라지면 값마다 그 시각 범위 안 위치로 바꿔 기울기를 구한 뒤 지금 범위 폭으로 환산한다.
       v 가 범위 밖이면 T=0 / |s| < 최소 기울기면 도달 없음 / s>0 이면 T=(상한−v)/s, s<0 이면 T=(v−하한)/|s|
       → (T(시간) | None, 힌트 'NODATA'|'NONE'|'OK', 근거, 정보 {n, slope, value, lo, hi, dir, hours})
       2026-12-24 명명 규칙: 근거는 알림 문장 — "OO이 현재 추세로 약 3시간 20분 뒤 상한(855)에 닿을 것으로 예상됩니다. (현재 845, 1시간당 +3)" """
    sel = _trend_select(pts, base, p)
    need = int(p.get("minPoints") or TREND_MIN_POINTS)
    info = {"n": 0, "slope": None, "value": None, "lo": None, "hi": None, "dir": None, "hours": None}
    if not sel:
        return None, "NODATA", f"변화 구간 안 값 0개 — 최소 데이터 수 {need}개 필요 (감시 값이 기록되지 않음)", info
    rows = []
    for t, v in sel:
        lo, hi = range_at(steps, t)
        if lo is None and hi is None:
            continue
        rows.append((t, float(v), None if lo is None else float(lo), None if hi is None else float(hi)))
    info["n"] = len(rows)
    if len(rows) < need:
        miss = len(sel) - len(rows)
        return None, "NODATA", f"상·하한이 있는 값 {len(rows)}개 — 최소 데이터 수 {need}개 필요" + (f" (상·하한이 없는 시각의 값 {miss}개 제외)" if miss else ""), info
    lo, hi = range_at(steps, base)
    if lo is None and hi is None:
        lo, hi = rows[-1][2], rows[-1][3]
    lo = None if lo is None else float(lo)
    hi = None if hi is None else float(hi)
    used = {(r[2], r[3]) for r in rows}
    both = lo is not None and hi is not None and hi - lo > 1e-12 and all(r[2] is not None and r[3] is not None and r[3] - r[2] > 1e-12 for r in rows)
    if both and len(used) > 1:
        b = _slope_per_hour([(t, (v - a) / (c - a)) for t, v, a, c in rows])
        s = None if b is None else b * (hi - lo)
    else:
        s = _slope_per_hour([(t, v) for t, v, _a, _c in rows])
    if s is None:
        return None, "NODATA", "기울기를 계산할 수 없음", info
    v = rows[-1][1]
    u = unit or ""
    info.update(slope=s, value=v, lo=lo, hi=hi)
    nm = (name or "감시 값").strip()
    sub = f"{nm}{josa(nm)}"
    sr = round(s, 4)
    tail = [f"현재 {fmt(v)}{u}", f"1시간당 {'+' if sr > 0 else ''}{fmt(sr)}{u}"]
    if len(used) > 1:
        tail.append("변화 구간 안 상·하한 바뀜")
    if basis:
        tail.append(f"상·하한 {basis}")
    end = f" ({', '.join(tail)})"
    if hi is not None and v > hi:
        info.update(dir="UP", hours=0.0)
        return 0.0, "OK", f"{sub} 상한({fmt(hi)}{u})을 이미 넘었습니다.{end}", info
    if lo is not None and v < lo:
        info.update(dir="DOWN", hours=0.0)
        return 0.0, "OK", f"{sub} 하한({fmt(lo)}{u}) 아래로 이미 내려갔습니다.{end}", info
    ms = float(p.get("minSlope") or 0)
    if abs(s) < max(ms, 1e-12):
        if ms <= 0:
            return None, "NONE", f"{sub} 움직이지 않아 정상입니다.{end}", info
        return None, "NONE", f"{sub} 최소 변화({fmt(ms)}{u}/시간)보다 적게 변해 정상입니다.{end}", info
    if s > 0:
        if hi is None:
            return None, "NONE", f"{sub} 상한이 없는 쪽으로 움직여 정상입니다.{end}", info
        h = (hi - v) / s
        info.update(dir="UP", hours=h)
        return h, "OK", f"{sub} 현재 변화 속도로 약 {fmt_hours(h)} 뒤 상한({fmt(hi)}{u})에 닿을 것으로 예상됩니다.{end}", info
    if lo is None:
        return None, "NONE", f"{sub} 하한이 없는 쪽으로 움직여 정상입니다.{end}", info
    h = (v - lo) / -s
    info.update(dir="DOWN", hours=h)
    return h, "OK", f"{sub} 현재 변화 속도로 약 {fmt_hours(h)} 뒤 하한({fmt(lo)}{u})에 닿을 것으로 예상됩니다.{end}", info


def setpoint_steps(sv_pts: list, tol_lo, tol_hi) -> list:
    """설정값 기준 — 설정값 주소 값 [(epoch, 값)] → 계단 [(epoch, 설정값−허용 아래, 설정값+허용 위)]"""
    lo_t, hi_t = float(tol_lo or 0), float(tol_hi or 0)
    return [(t, float(v) - lo_t, float(v) + hi_t) for t, v in sv_pts or [] if v is not None]


def work_steps(works: list, values: dict) -> list:
    """작업 이력 [(시작 epoch, 끝 epoch|None, 키)] + {키: (하한, 상한)} → 계단. 작업 사이 빈 시간은 기준 없음."""
    out = []
    ws = sorted(works or [], key=lambda w: w[0])
    for i, (s, e, k) in enumerate(ws):
        lo, hi = values.get(k, (None, None))
        out.append((s, lo, hi))
        nxt = ws[i + 1][0] if i + 1 < len(ws) else None
        if e is not None and (nxt is None or e < nxt):
            out.append((e, None, None))
    return out


def eval_trend(pts: list, base: float, p: dict, name: str = "", basis: str = "", unit: str = "") -> tuple:
    """직접 입력 기준(상한·하한 고정) — eval_trend_range 와 같은 계산. → (T|None, 힌트, 근거, 정보)"""
    return eval_trend_range(pts, [(-math.inf, p.get("limitLo"), p.get("limitHi"))], base, p, unit=unit, name=name, basis=basis)


# 2026-12-24 유지 구간(상태 비트) — 요청서 수정 2. PV 값으로 유지 여부를 정하지 않는다.
#   유지 = 자동운전 비트 ON 이고 온도변경(진행) 비트 OFF, 온도변경이 OFF 로 바뀐 뒤 안정화 대기 시간이 지났을 때
def _since(pts, base: float, val: bool) -> float:
    """비트(바뀔 때만 저장)가 마지막으로 val 이 된 시각. 기록 안에서 바뀐 적이 없으면 -inf(계속 그 값)"""
    last, prev = -math.inf, None
    for t, v in pts or []:
        if t > base:
            break
        b = bool(v)
        if b == val and prev is not val:
            last = t
        prev = b
    return last


def hold_start_at(auto_pts, chg_pts, base: float, stable_min: float) -> float:
    """유지 구간이 시작되는(된) 시각 = max(자동운전이 마지막으로 ON 된 시각, 온도변경이 마지막으로 OFF 된 시각 + 안정 대기).
       기록 안에서 바뀐 적이 없으면 -inf. (12-28 파트 2 — 첫 판정 시점 계산용, hold_since 와 같은 식)"""
    return max(_since(auto_pts, base, True), _since(chg_pts, base, False) + float(stable_min or 0) * 60)


def first_judge_wait_min(start: float, base: float, window_min) -> Optional[int]:
    """12-28 파트 2 수정 2 — 유지 구간 진입 후 (안정 대기 + 변화 구간)분이 지나야 첫 판정. 아직이면 남은 분(올림), 지났으면 None"""
    if start is None or start == -math.inf or not window_min:
        return None
    left = start + float(window_min) * 60 - base
    return int(math.ceil(left / 60)) if left > 0 else None


def hold_since(auto_pts, chg_pts, base: float, stable_min: float, auto_now=None, chg_now=None) -> tuple:
    """→ (유지가 시작된 epoch | None, 대상 외 이유). 시작 시각 이후 값만 추세에 쓴다."""
    a = bit_state_at(auto_pts, base, auto_now)
    c = bit_state_at(chg_pts, base, chg_now)
    if a is None or c is None:
        return None, "상태 비트 값이 없습니다"
    if not a:
        return None, "자동운전 OFF(수동 운전)"
    if c:
        return None, "온도변경 진행 중"
    start = max(_since(auto_pts, base, True), _since(chg_pts, base, False) + float(stable_min or 0) * 60)
    if start > base:
        return None, f"온도변경 끝난 뒤 안정 대기 중({fmt(stable_min)}분)"
    return start, ""


STEP_CHOICES = (5, 10, 15, 30)       # 판정 주기(분) — 설정 DET_STEP_MIN
DIR_NAMES = {"UP": "상한", "DOWN": "하한"}


def robust_stats(rows: list) -> tuple:
    """학습 행 [[값…]] → (지표별 중앙값, 사분위 폭(0이면 표준편차, 그것도 0이면 1))"""
    cols = list(zip(*rows)) if rows else []
    med, spread = [], []
    for c in cols:
        s = sorted(float(x) for x in c)
        n = len(s)
        q = lambda p: s[min(n - 1, max(0, int(round(p * (n - 1)))))]
        iqr = q(0.75) - q(0.25)
        sd = _std(s) or 0.0
        med.append(q(0.5))
        spread.append(iqr if iqr > 1e-12 else (sd if sd > 1e-12 else 1.0))
    return med, spread


def constant_columns(rows: list) -> list:
    """값이 거의 변하지 않는 지표 위치 — 최대−최소가 0(또는 아주 작음)이면 학습에서 뺀다"""
    if not rows:
        return []
    out = []
    for i, c in enumerate(zip(*rows)):
        if max(c) - min(c) <= 1e-9 * max(1.0, abs(max(c))):
            out.append(i)
    return out


def iso_score(model, x: list) -> float:
    """0~1, 클수록 평소와 다름. sklearn score_samples 는 원 논문 점수의 음수라 부호만 바꾼다(변환 없음)"""
    s = -float(model.score_samples([x])[0])
    return max(0.0, min(1.0, s))


def contributions(x: list, med: list, spread: list, labels: list, top: int = 3) -> list:
    """평소 중앙값 대비 차이가 큰 지표 순서 (|x − 중앙값| / 사분위 폭)"""
    z = [(abs(float(v) - m) / s, lab, float(v), m) for v, m, s, lab in zip(x, med, spread, labels)]
    z.sort(key=lambda r: -r[0])
    return [f"{lab} {fmt(v)}({_vs_usual(v, m)})" for _, lab, v, m in z[:top]]


def _vs_usual(v, m) -> str:
    """2026-12-24 기여 지표에 방향 — "평소 10.1보다 높음" / "평소 10.1보다 낮음" / 같으면 평소 10.1 만"""
    if abs(float(v) - float(m)) <= 1e-9:
        return f"평소 {fmt(m)}"
    return f"평소 {fmt(m)}보다 {'높음' if float(v) > float(m) else '낮음'}"


# =============================================
# 격리 점수 분포 (2026-12-24 격리 알림 기준 화면 요청서)
# =============================================
ISO_TOPS = (("top10", 0.10), ("top5", 0.05), ("top1", 0.01), ("top01", 0.001))
ISO_BIN = 0.05      # 분포표 구간
ISO_FINE = 1000     # 세밀 건수 단위 = 1/1000 (화면에서 "상위 N%"를 서버 없이 계산)


def top_score(sorted_vals: list, p: float):
    """상위 p 비율에 해당하는 점수 — 이 점수 이상이 전체의 p 정도. sorted_vals 는 오름차순"""
    n = len(sorted_vals)
    if not n:
        return None
    k = max(0, min(n - 1, int(math.ceil((1 - p) * n)) - 1))
    return sorted_vals[k]


def iso_dist(vals: list) -> dict:
    """점수 0~1 → 0.05 구간표(건수 있는 범위만)·상위 10/5/1/0.1% 점수·1/1000 세밀 건수 [[칸, 건수], ...]"""
    s = sorted(max(0.0, min(1.0, float(v))) for v in vals if v is not None)
    n = len(s)
    if not n:
        return {"count": 0, "bins": [], "tops": {}, "fine": []}
    nb = int(round(1 / ISO_BIN))
    cnt = [0] * nb
    fine = {}
    for v in s:
        cnt[min(nb - 1, int(v / ISO_BIN + 1e-9))] += 1
        k = min(ISO_FINE, int(v * ISO_FINE + 1e-9))
        fine[k] = fine.get(k, 0) + 1
    lo = next(i for i, c in enumerate(cnt) if c)
    hi = max(i for i, c in enumerate(cnt) if c)
    above = sum(cnt[lo:])
    bins = []
    for i in range(lo, hi + 1):
        bins.append({"from": round(i * ISO_BIN, 2), "to": round((i + 1) * ISO_BIN, 2), "count": cnt[i],
                     "ratio": round(cnt[i] * 100 / n, 3), "topCum": round(above * 100 / n, 3)})
        above -= cnt[i]
    return {"count": n, "bins": bins, "tops": {k: round(top_score(s, p), 4) for k, p in ISO_TOPS},
            "fine": [[k, fine[k]] for k in sorted(fine)]}


# =============================================
# 단계 / 알림 / 자동 판정
# =============================================
def level_of(value, thresholds: list) -> str:
    """thresholds: [{level, op, value}] — 만족하는 가장 높은 단계. 값이 없거나 기준이 없으면 NORMAL"""
    if value is None:
        return "NORMAL"
    best = "NORMAL"
    for t in thresholds or []:
        if t.get("op") and t.get("value") is not None and t.get("level") in RANK and compare(value, t["op"], t["value"]):
            if RANK[t["level"]] > RANK[best]:
                best = t["level"]
    return best


def trend_threshold_error(thresholds: list) -> Optional[str]:
    """추세 알림 기준 — 단계마다 '남은 시간 N시간 M분 이내' 하나, 세 단계 모두 필수, 0 < 심각 < 경고 < 주의"""
    by = {t.get("level"): t for t in thresholds or []}
    vals = {}
    for lv, nm in LEVELS:
        t = by.get(lv)
        if not t or t.get("value") is None:
            return "주의·경고·심각 남은 시간을 모두 넣으세요."
        if t.get("op") != "<=":
            return "Limit Approach 알림 기준은 남은 시간 'N시간 M분 이내'로 넣습니다."
        if float(t["value"]) <= 0:
            return f"{nm} 남은 시간은 0보다 커야 합니다."
        vals[lv] = float(t["value"])
    if not vals["WARNING"] < vals["CAUTION"] < vals["OBSERVE"]:
        return "남은 시간은 심각 < 경고 < 주의 순서여야 합니다 (예: 심각 2시간 · 경고 8시간 · 주의 24시간)."
    return None


def threshold_order_error(thresholds: list) -> Optional[str]:
    """주의 < 경고 < 심각 순서(비교 방향에 맞게). 같은 방향(>,>= 또는 <,<=)끼리만 비교한다"""
    rows = [t for t in thresholds or [] if t.get("op") and t.get("value") is not None]
    rows.sort(key=lambda t: RANK.get(t["level"], 0))
    for a, b in zip(rows, rows[1:]):
        up = a["op"] in (">", ">=") and b["op"] in (">", ">=")
        down = a["op"] in ("<", "<=") and b["op"] in ("<", "<=")
        if up and not float(a["value"]) < float(b["value"]):
            return f"{LEVEL_NAMES[a['level']]} 기준({fmt(a['value'])})은 {LEVEL_NAMES[b['level']]} 기준({fmt(b['value'])})보다 작아야 합니다."
        if down and not float(a["value"]) > float(b["value"]):
            return f"{LEVEL_NAMES[a['level']]} 기준({fmt(a['value'])})은 {LEVEL_NAMES[b['level']]} 기준({fmt(b['value'])})보다 커야 합니다."
        if (a["op"] in (">", ">=")) != (b["op"] in (">", ">=")) and a["op"] not in ("=", "!=") and b["op"] not in ("=", "!="):
            return "주의·경고·심각의 비교 방향(크면 / 작으면)을 같게 맞추세요."
    return None


def alert_step(levels: list, open_alert: Optional[dict], persist: int, release: int) -> Optional[tuple]:
    """levels: 최근 판정 단계(오래된 것 → 최신). NODATA·SKIP 은 끊김으로 본다(연속에 안 셈, 알림을 만들지 않음).
       → ("open", 단계) | ("update", 단계, 최고 단계) | ("close",) | None"""
    ranks = [RANK.get(l) for l in levels]
    lastn = ranks[-persist:] if persist > 0 else []
    sustained = None
    if len(lastn) == persist and all(r is not None and r >= 1 for r in lastn):
        sustained = min(lastn)
    if open_alert is None:
        if sustained is not None:
            return ("open", _lvl(sustained))
        return None
    lastm = ranks[-release:] if release > 0 else []
    if len(lastm) == release and all(r == 0 for r in lastm):
        return ("close",)
    if sustained is not None:
        peak = max(RANK.get(open_alert.get("peakLevel"), 1), sustained)
        if _lvl(sustained) != open_alert.get("level") or _lvl(peak) != open_alert.get("peakLevel"):
            return ("update", _lvl(sustained), _lvl(peak))
    return None


def _lvl(rank: int) -> str:
    return next(k for k, v in RANK.items() if v == rank)


def judge(opened: float, event_times: list, now: float, hours: float) -> Optional[tuple]:
    """→ ("HIT", 사건 시각) | ("MISS",) | None(아직 판정 전)"""
    end = opened + hours * 3600
    hits = sorted(t for t in event_times if opened <= t <= end)
    if hits:
        return ("HIT", hits[0])
    if now > end:
        return ("MISS",)
    return None


def fmt_hours(h) -> str:
    """시간(소수) → 'N시간 M분' (분 반올림). 2026-12-24 알림 기준을 시간·분으로 넣게 하면서 문구도 같이"""
    if h is None:
        return "-"
    m = int(round(float(h) * 60))
    hh, mm = divmod(max(m, 0), 60)
    if hh and mm:
        return f"{hh}시간 {mm}분"
    return f"{hh}시간" if hh else f"{mm}분"


def fmt(v) -> str:
    if v is None:
        return "-"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(f - round(f)) < 1e-9 and abs(f) < 1e12:
        return str(int(round(f)))
    return f"{f:.3f}".rstrip("0").rstrip(".") if abs(f) < 100 else f"{f:.1f}"


def base_times(frm: datetime, to: datetime) -> list:
    """frm~to 사이 10분 기준 시각들 (frm 을 올림, to 포함)"""
    b = floor_base(frm)
    if b < frm:
        b += timedelta(minutes=STEP_MIN)
    out = []
    while b <= to:
        out.append(b)
        b += timedelta(minutes=STEP_MIN)
    return out


# =============================================
# 12-29 파트 5 — 계획 정지 시간대 (요일 + 시각 범위, 밤을 넘기면 다음 날 새벽까지)
# =============================================
def hm_min(s) -> Optional[int]:
    """'HH:MM' → 0~1440 분 (24:00 허용), 형식이 틀리면 None"""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(s or "").strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if mi > 59 or h > 24 or (h == 24 and mi):
        return None
    return h * 60 + mi


def plan_hit(t: datetime, plans) -> bool:
    """t(시작 시각)가 계획 정지 시간대 안인가 — days 0=월 … 6=일, from > to 이면 밤을 넘김(전날 요일 기준)"""
    m, wd = t.hour * 60 + t.minute, t.weekday()
    for p in plans or []:
        days, f, to = set(p.get("days") or []), hm_min(p.get("from")), hm_min(p.get("to"))
        if f is None or to is None or f == to:
            continue
        if f < to:
            if wd in days and f <= m < to:
                return True
        elif (wd in days and m >= f) or ((wd - 1) % 7 in days and m < to):
            return True
    return False


# =============================================
# 12-29 파트 5 3단계 — 비가동 구간 찾기 (순수 함수)
#   비트는 바뀐 순간만 저장되므로, 신호마다 "그 시각 직전 값"으로 상태를 정하고 바뀐 시각들로 구간을 나눈다.
#   ① 결합 상태 구간(True=비가동 조건, False=아님, None=값 모름) → ② 끊김이 종료 유지보다 짧으면 이어 붙임
#   → ③ 최소 지속보다 짧은 구간은 버림(깜빡임) → ④ 병합 간격 안에 다시 시작하면 한 건 → ⑤ 끝난 뒤 종료 유지가 지나야 종료
# =============================================
def _bit_at(pts, t: float):
    """t 이전(같은 시각 포함) 마지막 비트 값, 없으면 None — pts 는 시각순"""
    v = None
    for a, x in pts or []:
        if a > t:
            break
        v = x
    return None if v is None else bool(float(v))


def dt_segments(series: dict, signals: list, combine: str, t0: float, t1: float) -> list:
    """[(시작, 끝, 상태)] — 상태 True = 비가동 조건. 신호 값을 모르면 None(비가동으로 치지 않음)"""
    pts = {str(s["address"]).upper(): sorted(series.get(str(s["address"]).upper()) or []) for s in signals}
    cuts = sorted({t0} | {a for p in pts.values() for a, _ in p if t0 < a < t1})
    segs = []
    for i, a in enumerate(cuts):
        b = cuts[i + 1] if i + 1 < len(cuts) else t1
        sts = []
        for s in signals:
            v = _bit_at(pts[str(s["address"]).upper()], a)
            sts.append(None if v is None else v == (s.get("when") == "ON"))
        if combine == "AND":
            st = False if any(x is False for x in sts) else (None if any(x is None for x in sts) else True)
        else:
            st = True if any(x is True for x in sts) else (None if any(x is None for x in sts) else False)
        if segs and segs[-1][2] == st:
            segs[-1] = (segs[-1][0], b, st)
        else:
            segs.append((a, b, st))
    return segs


def dt_episodes(segs: list, now: float, min_min, merge_min, end_min) -> list:
    """비가동 건 [{start, end(진행 중이면 None), lastDown}] — 초 단위 epoch"""
    end_s, min_s, merge_s = float(end_min or 0) * 60, float(min_min or 0) * 60, float(merge_min or 0) * 60
    runs = []
    for a, b, st in segs:
        if not st:
            continue
        if runs and a - runs[-1][1] < end_s:
            runs[-1][1] = b
        else:
            runs.append([a, b])
    kept = [r for r in runs if r[1] - r[0] >= min_s]
    eps = []
    for a, b in kept:
        if eps and a - eps[-1][1] < merge_s:
            eps[-1][1] = b
        else:
            eps.append([a, b])
    out = []
    for a, b in eps:
        ongoing = b >= now or now - b < end_s
        out.append({"start": a, "end": None if ongoing else b, "lastDown": b})
    return out
