"""
alarm_risk.py
==============
알람 사전 경고 1단계(규칙 기반) — 계산 함수. 설계: ez_bot_master/md/alarm-early-warning.md

"곧 알람이 날 가능성"을 **코드가 규칙으로** 판정한다. LLM은 이 결과를 설명만 한다.
이 파일은 순수 함수만 둔다 — DB·시계열 DB·시계를 직접 부르지 않는다(값과 현재 시각을 인자로 받는다).
시계열 출처(InfluxDB, 사내 PLC 수집 시스템의 시계열 DB …)가 바뀌어도 이 파일은 그대로 쓴다.

상태값
  normal  정상 — 한계와 거리가 있고 한계 쪽으로 빠르게 가고 있지도 않다
  watch   주의 — 한계에 가까워지고 있다(남은 시간 2×lead 이내, 또는 허용 편차의 watch_frac 이상 벗어남)
  warning 경고 — lead_min 안에 한계에 닿을 것으로 계산되거나, 이미 한계를 넘었다
  unknown 판단 불가 — 결측·통신 이상·값 부족·설정 누락 (추정하지 않는다)

⚠️ 표현은 "가능성"으로만 — 판정 문구에 "반드시" 같은 단정 표현을 쓰지 않는다.
⚠️ 읽기 전용 — PLC 쓰기·제어와 무관하다.
"""
from __future__ import annotations

import math
from statistics import median

STATES = ("normal", "watch", "warning", "unknown")
RULE_TYPES = ("UPPER", "LOWER", "DEV_HIGH", "DEV_LOW", "FREQ")

DEFAULTS = {
    "lookback_min": 30,     # 기울기를 보는 창(분)
    "smooth_n": 5,          # 중앙값 필터 창(점 수)
    "lead_min": 15,         # 이 시간 안에 한계에 닿을 것으로 계산되면 경고
    "watch_frac": 0.5,      # 허용 편차의 이 비율 이상 벗어나면 주의
    "max_gap_sec": 180,     # 직전 값 이어 채우기 최대 간격(이보다 오래 값이 없으면 결측)
    "min_coverage": 0.8,    # 창 안에서 값이 있는 칸 비율이 이보다 낮으면 판단 불가
    "step_sec": 60,         # 계산 격자 간격
    "freq_window_h": 24,    # 빈도 규칙 — 최근 몇 시간
    "freq_threshold": 3,    # 빈도 규칙 — 이 횟수 이상이면 반복 중
}


def param(rule, key):
    v = (rule or {}).get(key)
    return DEFAULTS[key] if v is None else v


# =============================================
# 1) 시계열 정리
# =============================================
def to_grid(points, start, end, step_sec=60, max_gap_sec=180):
    """[(epoch초, 값)] → 격자 [(t, 값 또는 None)]  — 직전 값 이어 채우기(LOCF)
       상태 비트처럼 "변할 때 저장 + 1분 스냅샷"인 데이터는 직전 값을 이어 써야 한다.
       단, 직전 값이 max_gap_sec 보다 오래됐으면 결측(None)으로 둔다 — 통신이 끊긴 구간을 값으로 메우지 않게.
       값이 None·NaN 인 점은 결측 표시로 보고 이어 채우기를 끊는다."""
    pts = sorted((float(t), v) for t, v in points if t is not None)
    grid, i, last_t, last_v = [], 0, None, None
    t = float(start)
    while t <= end + 1e-9:
        while i < len(pts) and pts[i][0] <= t:
            last_t, last_v = pts[i]
            i += 1
        ok = (last_t is not None and last_v is not None and not _isnan(last_v) and t - last_t <= max_gap_sec)
        grid.append((t, float(last_v) if ok else None))
        t += step_sec
    return grid


def _isnan(v):
    return isinstance(v, float) and math.isnan(v)


def coverage(grid):
    return (sum(1 for _, v in grid if v is not None) / len(grid)) if grid else 0.0


def median_filter(values, n):
    """가운데가 아닌 "뒤쪽" 창 — 실시간 계산에서 미래 값을 쓰지 않게. None 은 건너뛴다."""
    out = []
    for i in range(len(values)):
        win = [v for v in values[max(0, i - n + 1): i + 1] if v is not None]
        out.append(median(win) if win else None)
    return out


def moving_average(values, n):
    out = []
    for i in range(len(values)):
        win = [v for v in values[max(0, i - n + 1): i + 1] if v is not None]
        out.append(sum(win) / len(win) if win else None)
    return out


def smooth(values, n):
    """튀는 값은 중앙값으로 누르고, 남은 잔떨림은 이동평균으로"""
    return moving_average(median_filter(values, n), max(1, n // 2 + 1))


def theil_sen_slope(ts, vs, max_pairs=4000):
    """기울기(값/분) — 쌍별 기울기의 중앙값이라 튀는 점 몇 개에 흔들리지 않는다. 점이 2개 미만이면 None"""
    pts = [(t, v) for t, v in zip(ts, vs) if v is not None]
    n = len(pts)
    if n < 2:
        return None
    stride = max(1, int(math.ceil(n * (n - 1) / 2 / max_pairs)))
    slopes, k = [], 0
    for i in range(n):
        for j in range(i + 1, n):
            k += 1
            if k % stride:
                continue
            dt = pts[j][0] - pts[i][0]
            if dt > 0:
                slopes.append((pts[j][1] - pts[i][1]) / dt * 60.0)
    return median(slopes) if slopes else None


# =============================================
# 2) 규칙 판정
# =============================================
def _direction(rule_type):
    return "up" if rule_type in ("UPPER", "DEV_HIGH") else "down"


def _limit(rule, sp):
    rt = rule.get("rule_type")
    if rt in ("UPPER", "LOWER"):
        return rule.get("limit_value")
    if sp is None or rule.get("dev_limit") is None:
        return None
    return sp + rule["dev_limit"] if rt == "DEV_HIGH" else sp - rule["dev_limit"]


def _unknown(reason, metrics=None):
    return {"state": "unknown", "reasons": [reason], "metrics": metrics or {}}


def evaluate_rule(rule, pv_points, now, sp_points=None):
    """아날로그 규칙(UPPER/LOWER/DEV_HIGH/DEV_LOW) 한 번 판정.
       rule: bot_adm_alarm_rule 한 행(dict). pv_points/sp_points: [(epoch초, 값)]. now: epoch초.
       → {state, reasons[], metrics{last, smoothed, setpoint, limit, margin, slope_per_min, minutes_to_limit,
                                    beyond_sec, coverage, last_age_sec}}"""
    rt = rule.get("rule_type")
    if rt not in ("UPPER", "LOWER", "DEV_HIGH", "DEV_LOW"):
        return _unknown(f"아날로그 규칙이 아닙니다({rt}).")
    step = param(rule, "step_sec")
    look = param(rule, "lookback_min") * 60
    gap = param(rule, "max_gap_sec")
    start = now - look

    grid = to_grid(pv_points or [], start, now, step, gap)
    cov = coverage(grid)
    pts = [(t, v) for t, v in (pv_points or []) if t is not None and t <= now and v is not None and not _isnan(v)]
    last_age = (now - max(t for t, _ in pts)) if pts else None
    metrics = {"coverage": round(cov, 3), "last_age_sec": None if last_age is None else round(last_age)}
    if not pts or last_age is None or last_age > gap:
        return _unknown("최근 값이 없습니다(통신 이상 또는 수집 중단 가능성).", metrics)
    if cov < param(rule, "min_coverage"):
        return _unknown(f"최근 {param(rule, 'lookback_min')}분 중 값이 있는 구간이 {cov:.0%}라 판단하기 어렵습니다.", metrics)

    vals = smooth([v for _, v in grid], param(rule, "smooth_n"))
    ts = [t for t, _ in grid]
    cur = vals[-1]
    sp = None
    if rt in ("DEV_HIGH", "DEV_LOW"):
        if not sp_points:
            return _unknown("설정값(SP) 데이터가 없습니다.", metrics)
        sgrid = to_grid(sp_points, start, now, step, gap)
        sp = next((v for _, v in reversed(sgrid) if v is not None), None)
        if sp is None:
            return _unknown("최근 설정값(SP)이 없습니다.", metrics)
    limit = _limit(rule, sp)
    if limit is None or cur is None:
        return _unknown("한계값이 정해지지 않았습니다(정의표 확인 필요).", metrics)

    up = _direction(rt) == "up"
    margin = (limit - cur) if up else (cur - limit)            # 한계까지 남은 거리(+면 아직 안 넘음)
    slope = theil_sen_slope(ts, vals)
    toward = slope is not None and ((slope > 0) if up else (slope < 0))
    mtl = (margin / abs(slope)) if (toward and margin > 0 and abs(slope) > 1e-9) else None

    # 한계를 넘은 채 이어진 시간(지금부터 거꾸로)
    beyond = 0
    for t, v in zip(reversed(ts), reversed(vals)):
        if v is None or ((v < limit) if up else (v > limit)):
            break
        beyond = now - t + step
    metrics.update({"last": round(pts[-1][1], 3) if pts else None, "smoothed": round(cur, 3),
                    "setpoint": None if sp is None else round(sp, 3), "limit": round(limit, 3),
                    "margin": round(margin, 3), "slope_per_min": None if slope is None else round(slope, 4),
                    "minutes_to_limit": None if mtl is None else round(mtl, 1), "beyond_sec": int(beyond)})

    lead = param(rule, "lead_min")
    word = "상한" if up else "하한"
    reasons = []
    if margin <= 0:
        hold = rule.get("hold_sec")
        tail = f" 알람 지속 조건 {hold}초 중 {int(beyond)}초가 지났습니다." if hold else ""
        reasons.append(f"이미 {word}({limit:g})을 넘었습니다.{tail}")
        return {"state": "warning", "reasons": reasons, "metrics": metrics}
    if mtl is not None and mtl <= lead:
        reasons.append(f"지금 변화 속도(분당 {slope:+.3g})라면 약 {mtl:.0f}분 뒤 {word}({limit:g})에 닿을 가능성이 있습니다.")
        return {"state": "warning", "reasons": reasons, "metrics": metrics}

    band = rule.get("dev_limit")
    state = "normal"
    if mtl is not None and mtl <= 2 * lead:
        state = "watch"
        reasons.append(f"{word}({limit:g})까지 약 {mtl:.0f}분 거리로 가까워지고 있습니다.")
    if band and rt in ("DEV_HIGH", "DEV_LOW"):
        dev = (cur - sp) if up else (sp - cur)
        metrics["deviation"] = round(dev, 3)
        if dev >= param(rule, "watch_frac") * band:
            state = "watch"
            reasons.append(f"설정값 대비 {dev:g} 벗어나 있습니다(허용 {band:g}).")
    if state == "normal":
        reasons.append(f"{word}({limit:g})까지 여유가 있고 한계 쪽으로 빠르게 움직이지 않습니다.")
    return {"state": state, "reasons": reasons, "metrics": metrics}


def evaluate_frequency(rule, occur_times, now):
    """빈도 규칙(FREQ) — 아날로그 신호가 없는 알람(예: 파이로트 실화)용.
       최근 freq_window_h 시간 발생 횟수가 기준 이상이고, 마지막 발생 후 경과 시간이 평소 간격(중앙값)의
       0.5~1.5배 구간이면 "주의"(곧 다시 날 수 있는 구간). 경고(warning)는 내지 않는다 — 추세 근거가 없으므로.
       occur_times: [epoch초] (now 이후 것은 무시)"""
    win = param(rule, "freq_window_h") * 3600
    thr = param(rule, "freq_threshold")
    ts = sorted(t for t in occur_times if t is not None and now - win <= t <= now)
    metrics = {"count": len(ts), "window_h": param(rule, "freq_window_h")}
    if not ts:
        return {"state": "normal", "reasons": [f"최근 {metrics['window_h']}시간 발생이 없습니다."], "metrics": metrics}
    since = (now - ts[-1]) / 60.0
    gaps = [(b - a) / 60.0 for a, b in zip(ts, ts[1:]) if b > a]
    mid = median(gaps) if gaps else None
    metrics.update({"since_last_min": round(since, 1), "median_interval_min": None if mid is None else round(mid, 1)})
    if len(ts) < thr or mid is None:
        return {"state": "normal", "reasons": [f"최근 {metrics['window_h']}시간 {len(ts)}회 발생 — 반복 기준({thr}회) 미만입니다."],
                "metrics": metrics}
    if 0.5 * mid <= since <= 1.5 * mid:
        return {"state": "watch",
                "reasons": [f"최근 {metrics['window_h']}시간 {len(ts)}회 반복됐고, 평소 간격(약 {mid:.0f}분) 기준으로 "
                            f"다시 날 수 있는 구간입니다(마지막 발생 {since:.0f}분 전)."],
                "metrics": metrics}
    return {"state": "normal",
            "reasons": [f"최근 {metrics['window_h']}시간 {len(ts)}회 반복됐지만, 지금은 평소 간격(약 {mid:.0f}분) 구간이 아닙니다."],
            "metrics": metrics}


def evaluate(rule, now, pv_points=None, sp_points=None, occur_times=None):
    """정의표 한 행을 종류에 맞게 판정. 확정(CONFIRMED)되지 않은 규칙은 판정하지 않는다(미확정 값 추정 금지)."""
    if (rule or {}).get("status") != "CONFIRMED":
        return _unknown("확정되지 않은 규칙입니다(정의표 확인 필요).")
    if rule.get("rule_type") == "FREQ":
        return evaluate_frequency(rule, occur_times or [], now)
    return evaluate_rule(rule, pv_points or [], now, sp_points)


__all__ = ["STATES", "RULE_TYPES", "DEFAULTS", "to_grid", "coverage", "median_filter", "moving_average", "smooth",
           "theil_sen_slope", "evaluate_rule", "evaluate_frequency", "evaluate"]
