"""
alarm_forecast.py
==================
알람 예상 알림 ① 반복 패턴 (2026-12-02 사용자 요청) — "추세를 보고 이 알람이 날 것 같다"

대상: 각 PLC의 알람 신호만 — signal_meaning.confident == FAULT(관리자 확정·수집기 ALARM 태그·확인 필요 아닌 코멘트 판정)
      이면서 EZ BigData 수집기가 모으는 주소.
판정: 최근 24시간 발생(꺼짐→켜짐) 시각 → alarm_risk.evaluate_frequency (평소 간격 중앙값의 0.5~1.5배 구간이면 "주의")
      · 지금 켜져 있는 알람은 예상이 아니라 "발생 중"이라 뺀다 (PLC 입출력 칩의 발생 중 목록에 나온다)
      · 평소 간격이 MIN_INTERVAL_MIN 보다 짧으면 채터링(떨림)으로 보고 뺀다 — 몇 분마다 켜졌다 꺼지는 신호는 예상할 거리가 아니다
② 값 추세: 관리자가 확정(CONFIRMED)한 bot_adm_alarm_rule(plc_code·alarm_tag·pv_tag·한계)만 alarm_risk 로 판정 —
   한계를 추정하지 않는다. 추천·저장은 alarm_pairing.py (관리 화면: PLC관리 › 알람 예상 규칙)

⚠️ 표현은 "가능성"으로만. 읽기 전용 — PLC 쓰기와 무관.
⚠️ 결과는 PLC별로 CACHE_SEC 동안 캐시 — 위젯이 1분마다 물어도 수집기 이력은 5분에 한 번만 읽는다.
"""
from __future__ import annotations

import time

from app.core import alarm_risk
from app.core import signal_meaning as sm

WINDOW = "-24h"
WINDOW_H = 24
FREQ_THRESHOLD = 3          # 24시간에 이 횟수 이상 반복된 알람만
MIN_INTERVAL_MIN = 10       # 평소 간격이 이보다 짧으면 채터링 — 예상하지 않는다
CACHE_SEC = 300
MAX_ITEMS = 10

_cache = {}                 # plc_id → (result, monotonic)


# =============================================
# 순수 함수
# =============================================
def onsets(points, store_mode=None):
    """이력 [(epoch초, 값)] → 발생 시각 목록, 마지막 상태(True 켜짐 / False 꺼짐 / None 모름)
       ALARM 태그: 값이 이벤트(1 발생, 2 해제, 3 시작 때 이미 켜짐) / 그 밖의 비트: 0→1 이 발생"""
    pts = sorted((float(t), v) for t, v in points or [] if t is not None and v is not None)
    if not pts:
        return [], None
    if str(store_mode or "").upper() == "ALARM":
        from app.core.alarm_series import occur_times
        last = int(float(pts[-1][1]))
        return occur_times(pts), last in (1, 3)
    out, prev = [], None
    for t, v in pts:
        on = bool(float(v))
        if on and prev is False:
            out.append(t)
        prev = on
    return out, prev


def forecast_one(points, now, store_mode=None):
    """신호 하나 → None(예상 없음) 또는 {count, medianIntervalMin, sinceLastMin, etaMin}"""
    times, on_now = onsets(points, store_mode)
    if on_now:
        return None
    r = alarm_risk.evaluate_frequency({"freq_window_h": WINDOW_H, "freq_threshold": FREQ_THRESHOLD}, times, now)
    if r["state"] != "watch":
        return None
    m = r["metrics"]
    mid = m.get("median_interval_min")
    if mid is None or mid < MIN_INTERVAL_MIN:
        return None
    return {"count": m["count"], "medianIntervalMin": mid, "sinceLastMin": m["since_last_min"],
            "etaMin": round(mid - m["since_last_min"], 1)}


def minutes_text(m):
    m = int(round(abs(m)))
    if m < 60:
        return f"{m}분"
    h, mm = divmod(m, 60)
    return f"{h}시간 {mm}분" if mm else f"{h}시간"


def forecast_text(f):
    """'약 12분 안에 다시 날 가능성' / '평소 간격을 8분 지났습니다 — 언제든 다시 날 가능성'"""
    eta = f["etaMin"]
    head = (f"약 {minutes_text(eta)} 안에 다시 날 가능성" if eta > 0
            else f"평소 간격을 {minutes_text(eta)} 지났습니다 — 언제든 다시 날 가능성")
    return (f"{head} (최근 24시간 {f['count']}회, 평소 간격 약 {minutes_text(f['medianIntervalMin'])}, "
            f"마지막 발생 {minutes_text(f['sinceLastMin'])} 전)")


# =============================================
# 수집기
# =============================================
HISTORY_CHUNK = 20          # 한 번에 묻는 주소 수 — 수집기는 한 번에 10만 점까지만 준다


async def history_safe(client, equip_id, addresses, frm=WINDOW):
    """주소를 나눠 이력을 읽는다. "10만 점 초과"면 반으로 더 나눈다. 주소 하나도 넘치면 그 주소는 뺀다 → {주소: series}"""
    from app.core.bigdata_client import BigDataError
    out = {}

    async def run(addrs):
        try:
            h = await client.history(equip_id, addrs, frm, "now")
            out.update(h.get("series") or {})
        except BigDataError as e:
            if "100000" not in str(e) and "points" not in str(e):
                raise
            if len(addrs) == 1:
                print(f"[ALARM_FC] {addrs[0]} 이력이 너무 많아 뺌(채터링 의심)")
                return
            mid = len(addrs) // 2
            await run(addrs[:mid])
            await run(addrs[mid:])

    for i in range(0, len(addresses), HISTORY_CHUNK):
        await run(list(addresses[i:i + HISTORY_CHUNK]))
    return out

async def forecast_plc(plc, *, now=None, force=False):
    """PLC 하나 → {items, checked, error}"""
    pid = int(plc["id"])
    hit = _cache.get(pid)
    if hit and not force and time.monotonic() - hit[1] < CACHE_SEC:
        return hit[0]
    if str(plc.get("value_source") or "").upper() != "BIGDATA":
        return {"items": [], "checked": 0, "error": None}
    from app.core.bigdata_status import _client, _tags
    from app.core.ladder_eval import name_of
    client = _client()
    try:
        info = await client.find_plc(plc["plc_code"])
        if not info:
            return {"items": [], "checked": 0, "error": None}
        tags = {str(t.get("address") or "").upper(): t for t in await _tags(client, info["equipId"])}
        table = await sm.table_for(pid)
        targets = [d for d, v in table.items() if sm.confident(v) == sm.FAULT and d in tags]
        if not targets:
            result = {"items": [], "checked": 0, "error": None}
        else:
            series = await history_safe(client, info["equipId"], targets)
            now = now or time.time()
            items = []
            for addr, s in series.items():
                d = str(addr).upper()
                f = forecast_one(s.get("points"), now, s.get("storeMode") or tags.get(d, {}).get("storeMode"))
                if not f:
                    continue
                comment = (table.get(d) or {}).get("comment") or tags.get(d, {}).get("name")
                items.append({"plcCode": plc["plc_code"], "plcName": plc.get("plc_name") or plc["plc_code"],
                              "device": d, "comment": comment, "label": name_of(d, comment), **f,
                              "text": forecast_text(f)})
            items.sort(key=lambda it: it["etaMin"])
            result = {"items": items, "checked": len(targets), "error": None}
        _cache[pid] = (result, time.monotonic())
        return result
    except Exception as e:
        print(f"[ALARM_FC] {plc.get('plc_code')} 알람 예상 계산 실패: {e}")
        return {"items": [], "checked": 0, "error": f"{plc.get('plc_name') or plc['plc_code']}: 수집기 이력을 읽지 못함"}
    finally:
        await client.aclose()


# =============================================
# ② 값 추세 — 관리자가 확정(CONFIRMED)한 규칙만 (bot_adm_alarm_rule, alarm_pairing 에서 저장)
# =============================================
TREND_CACHE_SEC = 60
_trend_cache = {}           # plc_code → (items, monotonic)


def invalidate_trend():
    _trend_cache.clear()


def trend_item(rule, result, plc):
    """규칙 판정 결과 → 배너 항목 (watch/warning 만). 이미 넘었으면 etaMin 0"""
    st = result.get("state")
    if st not in ("watch", "warning"):
        return None
    m = result.get("metrics") or {}
    eta = m.get("minutes_to_limit")
    if m.get("margin") is not None and m["margin"] <= 0:
        eta = 0
    reason = (result.get("reasons") or [""])[0]
    cur = m.get("smoothed")
    unit = rule.get("unit") or ""
    text = f"{rule.get('pv_tag')} 지금 {cur:g}{unit} — {reason}" if cur is not None else reason
    return {"kind": "TREND", "level": st, "plcCode": plc["plc_code"], "plcName": plc.get("plc_name") or plc["plc_code"],
            "device": str(rule.get("alarm_tag") or "").upper(), "label": rule.get("alarm_nm"),
            "etaMin": eta if eta is not None else 9999, "text": text, "ruleId": rule.get("id")}


async def trend_plc(plc, *, force=False):
    code = plc["plc_code"]
    hit = _trend_cache.get(code)
    if hit and not force and time.monotonic() - hit[1] < TREND_CACHE_SEC:
        return hit[0]
    import asyncio
    from app.core.alarm_series import evaluate_rule_row, load_rules
    from app.core.ladder_eval import name_of
    items = []
    try:
        rules = [r for r in await asyncio.to_thread(load_rules, None, code)
                 if r.get("status") == "CONFIRMED" and r.get("alarm_tag") and r.get("rule_type") != "FREQ"]
        if rules:
            table = await sm.table_for(plc["id"])
            for r in rules:
                it = trend_item(r, await evaluate_rule_row(r), plc)
                if it:
                    d = it["device"]
                    it["label"] = name_of(d, (table.get(d) or {}).get("comment"))
                    items.append(it)
    except Exception as e:
        print(f"[ALARM_FC] {code} 값 추세 판정 실패: {e}")
    _trend_cache[code] = (items, time.monotonic())
    return items


async def forecast(plcs, *, force=False):
    """설비의 PLC 여러 대 → {items(가까운 순, 최대 MAX_ITEMS), checked, errors, computedAt}"""
    out = {"items": [], "checked": 0, "errors": [], "computedAt": int(time.time())}
    for plc in plcs:
        r = await forecast_plc(plc, force=force)
        out["items"] += [{**it, "kind": "REPEAT", "level": "watch"} for it in r["items"]]
        out["items"] += await trend_plc(plc, force=force)
        out["checked"] += r["checked"]
        if r["error"]:
            out["errors"].append(r["error"])
    # 같은 알람이 반복·추세 둘 다면 추세(근거가 더 강함)만 / 경고(warning) 먼저, 그다음 가까운 순
    trend_keys = {(it["plcCode"], it["device"]) for it in out["items"] if it["kind"] == "TREND"}
    out["items"] = [it for it in out["items"] if it["kind"] == "TREND" or (it["plcCode"], it["device"]) not in trend_keys]
    out["items"].sort(key=lambda it: (it["level"] != "warning", it["etaMin"]))
    out["items"] = out["items"][:MAX_ITEMS]
    if len(plcs) > 1:
        for it in out["items"]:
            it["label"] = f"{it['label']} · {it['plcName']}"
    return out
