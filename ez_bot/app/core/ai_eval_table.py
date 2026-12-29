"""
ai_eval_table.py — 문제 발생 예측(부스팅)의 기준 확률별 시험 결과 표 (2026-12-29, 6단계 B — 사용자 승인 "추천대로")

  학습(저장)과 [테스트 실행]이 같은 함수를 쓴다 → 테스트에서 본 표와 학습 후 버전에 저장된 표가 같다.
  입력은 시험(검증) 구간의 시간별 예측 확률과 문제 기록 시작 시각뿐이다(DB·파일 없음 — 단위 시험 대상).

  정의(승인된 계산 정의 그대로)
    · 알림 1건 = 기준 확률 이상인 시간이 한 시간 간격으로 이어지면 1건
    · 주당 = 건수 ÷ (시험 시간 ÷ 168)
    · 오경보 = 알림이 시작된 시간 뒤 예측 기간 안(정답과 같은 창: 그 시간 끝 ~ 예측 기간)에 새 문제 기록이 시작되지 않은 알림
    · 놓침 = 시험 기간에 시작된 문제 기록 중, 그 앞 예측 기간 안(시작 − 예측 기간 ≤ 시간 < 시작)에 알림 시간이 하나도 없는 것
    · 먼저 알린 시간 = 잡은 문제 기록마다 (시작 − 그 창 안 첫 알림 시간)의 중앙값(시간)
    · 기준 후보 = 시험 기간 확률의 상위 10·5·2·1·0.5% 지점 + 고정 5·10·20·30·50% 중 알림이 1건 이상 나는 값,
                  0.1% 단위로 내림·겹침 제거, 최대 10행
  ⚠️ 운영 알림의 '알림 시작·해제 연속 횟수'는 이 표에 적용하지 않는다(도움말에 적음) — 운영 알림은 이 표보다 조금 적다.
  ⚠️ 문제 기록 묶음은 eng.alarm_starts 와 같다(한 시간씩 이어진 알람은 1건). 시작 목록은 호출하는 쪽이 넘긴다.
"""
from __future__ import annotations

import bisect
import math
from datetime import datetime, timedelta
from typing import Optional

TOP_SHARES = (10, 5, 2, 1, 0.5)          # 상위 N% 지점
FIXED = (5, 10, 20, 30, 50)              # 고정 격자(%)
MAX_ROWS = 10
FEW_EVENTS = 3                           # 이보다 적으면 "신뢰하기 어렵습니다"
H = timedelta(hours=1)

NOTE_NO_EVENTS = "시험 기간에 문제 기록이 없어 놓침은 계산할 수 없습니다. 오경보만 표시합니다."
NOTE_FEW_EVENTS = "문제 기록이 적어 결과를 신뢰하기 어렵습니다."


def _floor1(v: float) -> float:
    return math.floor(v * 10 + 1e-9) / 10


def candidates(ps: list) -> list:
    """시험 기간 확률(%) → 기준 확률 후보(오름차순, 알림이 1건 이상 나는 값만)"""
    if not ps:
        return []
    s = sorted(ps)
    n = len(s)
    out = set()
    for share in TOP_SHARES:
        k = max(0, min(n - 1, int(math.ceil(n * (1 - share / 100.0))) - 1))
        out.add(_floor1(s[k]))
    out.update(float(x) for x in FIXED)
    top = s[-1]
    return sorted(x for x in out if 0 < x <= top)[:MAX_ROWS]


def _alert_starts(hours: list) -> list:
    """알림 시간(정렬) → 알림 시작 시각 목록(한 시간 간격으로 이어지면 1건)"""
    out, prev = [], None
    for h in hours:
        if prev is None or h - prev > H:
            out.append(h)
        prev = h
    return out


def _median(vals: list) -> Optional[float]:
    if not vals:
        return None
    s = sorted(vals)
    m = len(s) // 2
    return float(s[m]) if len(s) % 2 else (s[m - 1] + s[m]) / 2.0


def stats_at(rows: list, starts: list, events: list, horizon_h: int, th: float) -> dict:
    """한 기준 확률의 결과. rows = [(시각, 확률%)] 시각순, starts = 전체 문제 기록 시작(정렬), events = 시험 기간 시작"""
    weeks = max(len(rows) / 168.0, 1e-9)
    hz = timedelta(hours=horizon_h)
    hours = [t for t, p in rows if p >= th]
    alerts = _alert_starts(hours)
    fa = 0
    for a in alerts:
        lo, hi = a + H, a + H + hz
        if bisect.bisect_left(starts, hi) - bisect.bisect_left(starts, lo) == 0:
            fa += 1
    missed, leads = 0, []
    for s in events:
        i = bisect.bisect_left(hours, s - hz)
        if i < len(hours) and hours[i] < s:
            leads.append((s - hours[i]).total_seconds() / 3600.0)
        else:
            missed += 1
    lead = _median(leads)
    return {"th": th, "alerts": len(alerts), "alertsPw": round(len(alerts) / weeks, 1),
            "fa": fa, "faPw": round(fa / weeks, 1),
            "missed": missed if events else None, "events": len(events),
            "leadH": round(lead, 1) if lead is not None else None}


def event_table(rows: list, starts: list, horizon_h: int) -> dict:
    """시험 구간 시간별 (시각, 확률%) + 문제 기록 시작 시각 → {table, events, eventStarts, notes}"""
    rows = sorted(rows, key=lambda x: x[0])
    starts = sorted(s for s in (starts or []) if isinstance(s, datetime))
    if not rows:
        return {"table": [], "events": 0, "eventStarts": [], "notes": []}
    frm, to = rows[0][0], rows[-1][0] + H
    events = [s for s in starts if frm <= s < to]
    table = [stats_at(rows, starts, events, horizon_h, th) for th in candidates([p for _t, p in rows])]
    notes = [NOTE_NO_EVENTS] if not events else ([NOTE_FEW_EVENTS] if len(events) < FEW_EVENTS else [])
    return {"table": table, "events": len(events),
            "eventStarts": [s.strftime("%Y-%m-%d %H:%M") for s in events], "notes": notes}


__all__ = ["candidates", "stats_at", "event_table", "NOTE_NO_EVENTS", "NOTE_FEW_EVENTS", "MAX_ROWS"]
