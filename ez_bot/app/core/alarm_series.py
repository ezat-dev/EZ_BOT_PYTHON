"""
alarm_series.py
================
알람 사전 경고 — 시계열 출처: EZ BigData 수집기 /history (뒤쪽 InfluxDB) (2026-11-28)
설계: md/alarm-early-warning.md  ·  판정 함수: alarm_risk.py (순수 함수, 출처와 무관)

  알람 이벤트   수집기 ALARM 태그 history 의 event_type 점 → [(발생 epoch, 해제 epoch 또는 None)]
                (1 발생, 2 해제, 3 조회 시작 시점에 이미 켜져 있음)
  아날로그 값   수집기 PERIODIC 태그 history → [(epoch초, 값)]  (alarm_risk.evaluate_rule 입력 그대로)

평가 (evaluate_rules)
  - 정의표(bot_adm_alarm_rule)에서 plc_code 가 있는 규칙만, 수집기 값으로 판정한다.
  - CONFIRMED 가 아닌 규칙은 alarm_risk.evaluate 가 "확정되지 않은 규칙"(unknown)으로 돌려준다 — 값을 추정하지 않는다.
  - 수집기에 닿지 못하면 그 규칙은 unknown("시계열을 읽지 못했습니다").
⚠️ 읽기 전용. 판정 문구는 "가능성" 표현만 쓴다(alarm_risk 규칙과 같음).
"""
from __future__ import annotations

import asyncio
import time
from statistics import mean

from app.core import alarm_risk
from app.core.bigdata_client import BigDataClient, BigDataError, get_bigdata_client

EVENT_ON, EVENT_OFF, EVENT_ACTIVE_AT_START = 1, 2, 3


# =============================================
# 변환 (순수 함수)
# =============================================
def _sorted_points(points):
    return sorted(((p[0], int(p[1])) for p in points or [] if p and p[0] is not None and p[1] is not None),
                  key=lambda p: p[0])


def events_from_points(points):
    """[(epoch초, event_type)] → [(켜진 시각, 꺼진 시각 또는 None)] — 시간순. 알람이 켜져 있던 구간.
       3(수집기가 시작할 때 이미 켜져 있음)은 그 시각부터 켜진 것으로 본다(실제 발생 시각은 모름).
       해제 없이 다시 발생이 오면 앞 구간을 그 시각에 닫는다."""
    out, open_at = [], None
    for t, ev in _sorted_points(points):
        if ev in (EVENT_ON, EVENT_ACTIVE_AT_START):
            if open_at is not None:
                out.append((open_at, t))
            open_at = t
        elif ev == EVENT_OFF and open_at is not None:
            out.append((open_at, t))
            open_at = None
    if open_at is not None:
        out.append((open_at, None))
    return out


def occur_times(points):
    """FREQ 규칙·백테스트 정답 — 실제 "발생"(event 1) 시각만. 3(시작 시 이미 켜짐)은 발생 시각을 몰라 뺀다."""
    return [t for t, ev in _sorted_points(points) if ev == EVENT_ON]


def summarize(points):
    """추세 요약 — {count, first, last, min, max, avg, slope_per_hour} (값이 없으면 count 0)"""
    pts = [(t, v) for t, v in points or [] if t is not None and v is not None]
    if not pts:
        return {"count": 0}
    ts, vs = [t for t, _ in pts], [v for _, v in pts]
    slope = alarm_risk.theil_sen_slope(ts, vs)
    return {
        "count": len(pts), "from": ts[0], "to": ts[-1],
        "first": vs[0], "last": vs[-1], "min": min(vs), "max": max(vs), "avg": round(mean(vs), 3),
        "slope_per_hour": None if slope is None else round(slope * 60, 4),
    }


# =============================================
# 수집기 조회
# =============================================
async def _equip(client: BigDataClient, plc_code: str) -> int:
    p = await client.find_plc(plc_code)
    if p is None:
        raise BigDataError("bad_request", f"수집기에 없는 PLC 코드입니다: {plc_code}")
    return p["equipId"]


async def fetch_series(plc_code, addresses, frm="-1h", to="now", every=None, client=None) -> dict:
    """→ {주소: [(epoch초, 값)]}"""
    client = client or get_bigdata_client()
    h = await client.history(await _equip(client, plc_code), addresses, frm, to, every)
    return {a: s["points"] for a, s in h["series"].items()}


async def fetch_alarm_points(plc_code, addresses, frm="-7d", to="now", client=None) -> dict:
    """ALARM 태그 → {주소: [(epoch초, event_type)]} (events_from_points / occur_times 입력)"""
    client = client or get_bigdata_client()
    h = await client.history(await _equip(client, plc_code), addresses, frm, to)
    return {a: s["points"] for a, s in h["series"].items()}


async def get_trend(plc_code, address, frm="-24h", to="now", every="10m", client=None) -> dict:
    """챗봇·화면용 추세 — {plcCode, address, name, every, summary, points}"""
    client = client or get_bigdata_client()
    h = await client.history(await _equip(client, plc_code), [address], frm, to, every)
    s = next(iter(h["series"].values()), {"points": [], "name": None})
    return {"plcCode": plc_code, "address": address.upper(), "name": s.get("name"), "every": every,
            "summary": summarize(s["points"]), "points": s["points"]}


# =============================================
# 정의표 평가
# =============================================
def _window_min(rule) -> int:
    if rule.get("rule_type") == "FREQ":
        return int(alarm_risk.param(rule, "freq_window_h")) * 60
    return int(alarm_risk.param(rule, "lookback_min")) + 5


async def evaluate_rule_row(rule: dict, now: float = None, client=None) -> dict:
    """정의표 한 행 → alarm_risk 결과 + {rule_id, alarm_nm, plc_code}"""
    now = now or time.time()
    base = {"rule_id": rule.get("id"), "alarm_nm": rule.get("alarm_nm"), "plc_code": rule.get("plc_code"),
            "fac_code": rule.get("fac_code"), "rule_type": rule.get("rule_type"), "status": rule.get("status")}
    if rule.get("status") != "CONFIRMED":
        return base | alarm_risk.evaluate(rule, now)          # 값을 읽지 않고 "확정되지 않은 규칙"
    plc = rule.get("plc_code")
    frm = f"-{_window_min(rule)}m"
    try:
        if rule.get("rule_type") == "FREQ":
            if not plc or not rule.get("alarm_tag"):
                return base | alarm_risk._unknown("알람 태그(alarm_tag)가 정해지지 않았습니다.")
            pts = (await fetch_alarm_points(plc, [rule["alarm_tag"]], frm, client=client)).get(rule["alarm_tag"].upper(), [])
            return base | alarm_risk.evaluate(rule, now, occur_times=occur_times(pts))
        tags = [t for t in (rule.get("pv_tag"), rule.get("sp_tag")) if t]
        if not plc or not rule.get("pv_tag"):
            return base | alarm_risk._unknown("값 태그(pv_tag)가 정해지지 않았습니다.")
        series = await fetch_series(plc, tags, frm, client=client)
        pv = series.get(rule["pv_tag"].upper(), [])
        sp = series.get(rule["sp_tag"].upper(), []) if rule.get("sp_tag") else None
        return base | alarm_risk.evaluate(rule, now, pv_points=pv, sp_points=sp)
    except BigDataError as e:
        return base | alarm_risk._unknown(f"시계열을 읽지 못했습니다({e.kind}).")


def load_rules(fac_code: str = None, plc_code: str = None) -> list:
    from app.core.db_query import execute_query
    sql = "SELECT * FROM ez_bot_mes.bot_adm_alarm_rule WHERE plc_code IS NOT NULL"
    params = {}
    if fac_code:
        sql += " AND fac_code = :f"
        params["f"] = fac_code
    if plc_code:
        sql += " AND plc_code = :p"
        params["p"] = plc_code
    return execute_query(sql + " ORDER BY fac_code, id", params)


async def evaluate_rules(fac_code: str = None, plc_code: str = None, now: float = None, client=None) -> list:
    rules = await asyncio.to_thread(load_rules, fac_code, plc_code)
    return [await evaluate_rule_row(r, now, client) for r in rules]
