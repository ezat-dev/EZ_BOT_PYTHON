"""
alarm_backtest.py
==================
알람 사전 경고 백테스트 — 지표 계산(순수 함수). 설계: ez_bot_master/md/alarm-early-warning.md §6

과거를 1분 간격으로 다시 재생하며 alarm_risk 로 판정한 결과(경고 시각들)와 실제 알람 발생 시각을 비교한다.

지표
  적중(hit)    알람 발생 직전 horizon_min 안에 경고가 한 번이라도 있었음 → 선행 시간 = 발생 - 그 창의 첫 경고
  미탐(miss)   발생 직전 horizon_min 안에 경고가 없었음
  오경보       경고 묶음(연속 경고를 dedup_min 간격으로 묶은 것) 뒤 horizon_min 안에 알람이 없었음 → 하루당 횟수
  ※ 이미 알람이 켜져 있는 동안(발생~해제)의 경고는 "사전" 경고가 아니므로 적중·오경보 어느 쪽에도 세지 않는다.

학습·검증은 시간 순서로 나눈다(split_by_time) — 앞 구간에서 파라미터를 고르고 뒤 구간 성적만 보고한다.
"""
from __future__ import annotations

from statistics import mean, median


def split_by_time(start, end, ratio=0.7):
    """→ ((학습 시작, 학습 끝), (검증 시작, 검증 끝)) — 섞지 않고 시간 순서로 자른다"""
    cut = start + (end - start) * ratio
    return (start, cut), (cut, end)


def group_warnings(warn_times, dedup_min=30):
    """연속 경고를 묶음으로 — 앞 경고와 dedup_min 분 안이면 같은 묶음. → [(묶음 시작, 묶음 끝)]"""
    out = []
    for t in sorted(warn_times):
        if out and t - out[-1][1] <= dedup_min * 60:
            out[-1] = (out[-1][0], t)
        else:
            out.append((t, t))
    return out


def _active(t, events):
    """t 에 알람이 켜져 있었는지 (발생 ≤ t < 해제, 해제 없으면 발생 후 계속)"""
    return any(o <= t < (c if c is not None else float("inf")) for o, c in events)


def evaluate_warnings(events, warn_times, start, end, horizon_min=30, dedup_min=30):
    """events: [(발생 epoch, 해제 epoch 또는 None)] / warn_times: [epoch] (경고 판정이 난 시각들)
       → {events, hits, misses, hit_rate, lead_min_avg, lead_min_median, false_alarms, false_per_day, days,
          warning_groups}"""
    hz = horizon_min * 60
    evs = sorted((o, c) for o, c in events if start <= o < end)
    # 알람이 켜져 있는 동안의 경고는 뺀다
    warns = sorted(t for t in warn_times if start <= t < end and not _active(t, events))

    hits, leads = 0, []
    for o, _ in evs:
        win = [t for t in warns if o - hz <= t < o]
        if win:
            hits += 1
            leads.append((o - win[0]) / 60.0)
    groups = group_warnings(warns, dedup_min)
    false = 0
    for g0, g1 in groups:
        if not any(g0 <= o <= g1 + hz for o, _ in evs):
            false += 1
    days = max((end - start) / 86400.0, 1e-9)
    n = len(evs)
    return {
        "events": n,
        "hits": hits,
        "misses": n - hits,
        "hit_rate": (hits / n) if n else None,
        "lead_min_avg": round(mean(leads), 1) if leads else None,
        "lead_min_median": round(median(leads), 1) if leads else None,
        "warning_groups": len(groups),
        "false_alarms": false,
        "false_per_day": round(false / days, 2),
        "days": round(days, 2),
    }


def replay(judge, start, end, step_sec=60):
    """judge(now) → 상태 문자열. start~end 를 step 간격으로 돌며 상태별 시각을 모은다.
       → {"warning": [...], "watch": [...], "unknown": [...], "normal": [...]}"""
    out = {"normal": [], "watch": [], "warning": [], "unknown": []}
    t = start
    while t < end:
        out.setdefault(judge(t), []).append(t)
        t += step_sec
    return out


__all__ = ["split_by_time", "group_warnings", "evaluate_warnings", "replay"]
