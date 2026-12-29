"""
ai_alarm_feature.py — 추론모델관리: 알람별 판단 지표 주소 (2026-12-22 사용자 요청)
  "격리, 랜덤, 부스팅의 알람별 판단의 지표가 되는 주소들을 지정하는 화면"
  결정(12-22 사용자): 알람별 1벌을 세 알고리즘이 같이 쓴다 · 워드+비트 · 이번에는 지정·저장까지(모델 연결은 다음 단계)

  관리 화면(추론모델관리 › 알람별 지표 주소) → 자바 BotAdmAiModelController → Python app/api/ai_models.py → 여기
  · 알람 목록 = 수집기(BIGDATA) PLC 의 알람 신호 — 알람 예상 규칙 화면과 같은 기준(의미표 FAULT + 수집기 태그에 있음)
  · 주소 목록 = 수집기에 등록된 그 PLC 의 태그(워드·비트) — 주소를 코드에 적지 않는다
  · 주소마다 집계 방식·구간: 워드 = 평균·변동폭·기울기·최댓값·최솟값 / 비트 = ON 비율·변화 횟수
  · 알람 자기 주소는 지표로 고를 수 없다(정답을 지표로 쓰는 누출)
  · 저장은 그 알람의 목록을 통째로 바꾸고, 바뀐 내용을 bot_ai_alarm_feature_audit 에 남긴다.
⚠️ 설비 제어와 무관 — PLC 에 쓰지 않는다(수집기 읽기만). SQL 은 모두 파라미터 바인딩.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from app.core.ai_model_store import AiModelError

METHODS = {
    "WORD": (("MEAN", "평균"), ("STD", "변동폭"), ("SLOPE", "기울기"), ("MAX", "최댓값"), ("MIN", "최솟값")),
    "BIT": (("ON_RATIO", "ON 비율"), ("CHANGE_COUNT", "변화 횟수")),
}
WINDOWS = (("10M", "10분"), ("1H", "1시간"), ("24H", "24시간"), ("7D", "7일"))
MAX_ITEMS = 30
MAX_TAGS = 400
_ADDR = re.compile(r"^[A-Z]{1,3}[0-9A-F]+(\.[0-9A-F])?$")
BOOL_TYPES = ("BOOL", "BIT", "BOOLEAN")


def options() -> dict:
    return {"methods": {k: [{"code": c, "name": n} for c, n in v] for k, v in METHODS.items()},
            "windows": [{"code": c, "name": n} for c, n in WINDOWS], "maxItems": MAX_ITEMS,
            "defaultMethod": {"WORD": "MEAN", "BIT": "ON_RATIO"}, "defaultWindow": "1H"}


def kind_of(address: str, data_type: Optional[str] = None) -> str:
    """BOOL 형이거나 비트 디바이스(M·X·Y·L·B 등)면 BIT, 아니면 WORD"""
    if str(data_type or "").upper() in BOOL_TYPES:
        return "BIT"
    from app.core.signal_meaning import is_bit_device
    return "BIT" if is_bit_device(address) else "WORD"


# =============================================
# 검증 (순수 함수 — 테스트는 이 함수로)
# =============================================
def validate(body: dict, *, alarms: set, tags: dict) -> tuple:
    """body = {plcCode, alarmTag, items:[{address, aggMethod, aggWindow, note}]}
       alarms = 이 PLC 의 알람 주소 집합, tags = {주소: {dataType}} (수집기 태그)
       → (정리된 값, 오류 {필드: 문구})"""
    b = body if isinstance(body, dict) else {}
    errors, clean = {}, {}
    alarm = str(b.get("alarmTag") or "").strip().upper()
    if not alarm:
        errors["alarmTag"] = "알람을 선택하세요."
    elif alarm not in alarms:
        errors["alarmTag"] = "이 PLC 의 알람 신호가 아닙니다."
    clean["alarmTag"] = alarm
    raw = b.get("items")
    raw = raw if isinstance(raw, list) else []
    if len(raw) > MAX_ITEMS:
        errors["items"] = f"지표 주소는 알람 하나에 {MAX_ITEMS}개까지 지정할 수 있습니다."
    items, seen = [], set()
    win_codes = {c for c, _ in WINDOWS}
    for i, r in enumerate(raw[:MAX_ITEMS]):
        r = r if isinstance(r, dict) else {}
        key = f"items.{i}"
        addr = str(r.get("address") or "").strip().upper()
        if not addr or not _ADDR.match(addr):
            errors[f"{key}.address"] = "주소 형식이 올바르지 않습니다(예 D100, M618)."
            continue
        if addr == alarm:
            errors[f"{key}.address"] = "알람 자기 주소는 지표로 쓸 수 없습니다(정답을 지표로 쓰게 됨)."
            continue
        if addr not in tags:
            errors[f"{key}.address"] = "수집기에 등록되지 않은 주소입니다. 수집기에서 태그를 먼저 등록하세요."
            continue
        kind = kind_of(addr, (tags.get(addr) or {}).get("dataType"))
        meth = str(r.get("aggMethod") or "").strip().upper()
        if meth not in dict(METHODS[kind]):
            errors[f"{key}.aggMethod"] = (f"{'비트' if kind == 'BIT' else '워드'} 주소의 집계 방식은 "
                                         + " / ".join(n for _, n in METHODS[kind]) + " 중 하나입니다.")
            continue
        win = str(r.get("aggWindow") or "").strip().upper()
        if win not in win_codes:
            errors[f"{key}.aggWindow"] = "집계 구간은 " + " / ".join(n for _, n in WINDOWS) + " 중 하나입니다."
            continue
        k = (addr, meth, win)
        if k in seen:
            errors[f"{key}.address"] = "같은 주소·집계 방식·구간이 이미 있습니다."
            continue
        seen.add(k)
        note = str(r.get("note") or "").strip() or None
        if note and len(note) > 200:
            errors[f"{key}.note"] = "메모는 200자 이하로 입력하세요."
            continue
        items.append({"address": addr, "kind": kind, "aggMethod": meth, "aggWindow": win, "note": note})
    clean["items"] = items
    return clean, errors


_NAMES = {c: n for v in METHODS.values() for c, n in v} | dict(WINDOWS)


def _label(x) -> str:
    """("D100", "SLOPE", "24H") → "D100 기울기·24시간" """
    return f"{x[0]} {_NAMES.get(x[1], x[1])}·{_NAMES.get(x[2], x[2])}"


def change_summary(before: list, after: list) -> str:
    f = lambda rows: {(r["address"], r["aggMethod"], r["aggWindow"]) for r in rows}
    b, a = f(before), f(after)
    add = sorted(a - b)
    rem = sorted(b - a)
    parts = []
    if add:
        parts.append("추가: " + ", ".join(_label(x) for x in add))
    if rem:
        parts.append("삭제: " + ", ".join(_label(x) for x in rem))
    notes = {(r["address"], r["aggMethod"], r["aggWindow"]): r.get("note") for r in before}
    ch = [f"{r['address']} 메모" for r in after if (k := (r["address"], r["aggMethod"], r["aggWindow"])) in notes
          and notes[k] != r.get("note")]
    if ch:
        parts.append("수정: " + ", ".join(ch))
    return "; ".join(parts) or "변경 없음"


# =============================================
# DB
# =============================================
def _q(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _plc(plc_code) -> dict:
    rows = _q("""SELECT id, plc_code, plc_name, fac_code, value_source FROM ez_bot_mes.bot_adm_plc
                 WHERE plc_code = :c AND use_yn = 'Y'""", {"c": str(plc_code or "")})
    if not rows:
        raise AiModelError(400, "bad_request", "PLC를 찾을 수 없습니다.")
    p = rows[0]
    if str(p.get("value_source") or "").upper() != "BIGDATA":
        raise AiModelError(400, "bad_request", "수집기(BIGDATA)로 값을 읽는 PLC만 지정할 수 있습니다.")
    return p


def plcs() -> dict:
    """PLC 고르기 — bot_adm_plc 에 등록된(사용 중) PLC 그대로, 이름·순서도 bot_adm_plc 기준 (12-22 사용자 요청)"""
    rows = _q("""SELECT p.plc_code, p.plc_name, p.fac_code, p.value_source,
                        (SELECT COUNT(DISTINCT a.alarm_tag) FROM ez_bot_mes.bot_ai_alarm_feature a WHERE a.plc_code = p.plc_code) AS alarms_set
                 FROM ez_bot_mes.bot_adm_plc p
                 WHERE p.use_yn = 'Y'
                 ORDER BY p.sort_order, p.id""")
    return {"items": [{"plcCode": r["plc_code"], "plcName": r.get("plc_name") or r["plc_code"], "facCode": r.get("fac_code"),
                       "valueSource": r.get("value_source"), "alarmsSet": int(r.get("alarms_set") or 0)}
                      for r in rows], **options()}


async def _collector(plc) -> tuple:
    """→ (알람 {주소: 코멘트}, 태그 {주소: {dataType, name, description, storeMode}}) — 수집기·의미표 읽기만"""
    from app.core import alarm_pairing as ap
    from app.core import signal_meaning as sm
    try:
        client, _info, tags = await ap._plc_ctx(plc)
    except ValueError as e:
        raise AiModelError(400, "bad_request", str(e))
    except Exception as e:  # noqa: BLE001 — 주소·IP 는 내보내지 않는다
        raise AiModelError(502, "collector", f"수집기에 연결하지 못했습니다({type(e).__name__}).")
    try:
        table = await sm.table_for(plc["id"])
    finally:
        await client.aclose()
    alarms = {d: v.get("comment") for d, v in table.items() if sm.confident(v) == sm.FAULT and d in tags}
    return alarms, tags


def _name(addr, tag, com) -> Optional[str]:
    """주소 이름 — 래더 코멘트 우선, 없으면 수집기 태그 이름(주소와 같으면 없음)
       (2026-12-23 수정: 이 함수가 빠져 있어 주소 고르기·상세가 NameError 로 실패했다)"""
    c = str((com or {}).get(str(addr).upper()) or "").strip()
    if c:
        return c
    n = str((tag or {}).get("name") or "").strip()
    return n if n and n.upper() != str(addr).upper() else None


def _saved(plc_code, alarm=None) -> list:
    sql = """SELECT alarm_tag, alarm_nm, address, addr_kind, agg_method, agg_window, note, sort_no, updated_by, updated_at
             FROM ez_bot_mes.bot_ai_alarm_feature WHERE plc_code = :p""" + (" AND alarm_tag = :a" if alarm else "") + \
          " ORDER BY alarm_tag, sort_no, id"
    return _q(sql, {"p": plc_code, "a": alarm})


async def alarms(plc_code) -> dict:
    """왼쪽 목록 — 알람 신호 + 지정한 지표 주소 수"""
    import asyncio
    from app.core.ladder_eval import name_of
    plc = await asyncio.to_thread(_plc, plc_code)
    al, _tags = await _collector(plc)
    saved = await asyncio.to_thread(_saved, plc["plc_code"])
    cnt = {}
    for r in saved:
        cnt[r["alarm_tag"]] = cnt.get(r["alarm_tag"], 0) + 1
    items = [{"device": d, "comment": c, "label": name_of(d, c), "count": cnt.get(d, 0)} for d, c in al.items()]
    # 수집기에서 알람이 빠졌는데 저장된 것 — 지우지 않고 표시만
    for d in sorted(set(cnt) - set(al)):
        items.append({"device": d, "comment": None, "label": f"{d} (지금 알람 목록에 없음)", "count": cnt[d], "missing": True})
    items.sort(key=lambda it: (it["count"] == 0, it["device"][:1], len(it["device"]), it["device"]))
    return {"items": items, "setCount": sum(1 for it in items if it["count"])}


async def tags(plc_code, q=None, kind=None) -> dict:
    """오른쪽 주소 고르기 — 수집기 태그(워드·비트) + 래더 코멘트. 알람 신호는 '알람'으로 표시"""
    import asyncio
    from app.core import alarm_pairing as ap
    plc = await asyncio.to_thread(_plc, plc_code)
    al, tg = await _collector(plc)
    com = await asyncio.to_thread(ap.comments_of, plc["id"])
    needle = str(q or "").strip().lower()
    kind = str(kind or "").upper()
    items = []
    for addr, t in tg.items():
        k = kind_of(addr, t.get("dataType"))
        if kind in ("WORD", "BIT") and k != kind:
            continue
        name = _name(addr, t, com)
        row = {"address": addr, "kind": k, "comment": name, "description": t.get("description"),
               "dataType": t.get("dataType"), "isAlarm": addr in al}
        if needle and needle not in " ".join(str(row[x] or "") for x in ("address", "comment", "description")).lower():
            continue
        items.append(row)
    items.sort(key=lambda r: (r["kind"] != "WORD", r["comment"] is None, r["address"][:1], len(r["address"]), r["address"]))
    total = len(items)
    return {"items": items[:MAX_TAGS], "total": total, "truncated": total > MAX_TAGS}


async def detail(plc_code, alarm) -> dict:
    import asyncio
    plc = await asyncio.to_thread(_plc, plc_code)
    alarm = str(alarm or "").strip().upper()
    rows = await asyncio.to_thread(_saved, plc["plc_code"], alarm)
    tg, com = {}, {}
    if rows:   # 이름 — 고르기 창과 같은 규칙. 수집기에 닿지 못해도 저장한 목록은 보여 준다
        from app.core import alarm_pairing as ap
        com = await asyncio.to_thread(ap.comments_of, plc["id"])
        try:
            tg = (await _collector(plc))[1]
        except AiModelError:
            tg = {}
    audits = await asyncio.to_thread(_q, """SELECT summary, changed_by, changed_at FROM ez_bot_mes.bot_ai_alarm_feature_audit
                                            WHERE plc_code = :p AND alarm_tag = :a ORDER BY id DESC LIMIT 20""",
                                     {"p": plc["plc_code"], "a": alarm})
    fmt = lambda v: v.strftime("%Y-%m-%d %H:%M:%S") if hasattr(v, "strftime") else (str(v) if v else None)
    return {"items": [{"address": r["address"], "kind": r["addr_kind"], "aggMethod": r["agg_method"],
                       "aggWindow": r["agg_window"], "note": r.get("note"), "comment": _name(r["address"], tg.get(r["address"]), com)} for r in rows],
            "updatedBy": rows[0].get("updated_by") if rows else None,
            "updatedAt": fmt(rows[0].get("updated_at")) if rows else None,
            "audits": [{"summary": a["summary"], "changedBy": a.get("changed_by"), "changedAt": fmt(a.get("changed_at"))}
                       for a in audits]}


async def save(body: dict, user: Optional[str]) -> dict:
    import asyncio
    plc = await asyncio.to_thread(_plc, (body or {}).get("plcCode"))
    al, tg = await _collector(plc)
    clean, errors = validate(body, alarms=set(al), tags=tg)
    if errors:
        raise AiModelError(400, "validation", "입력값을 확인하세요.", errors)
    alarm = clean["alarmTag"]
    before = [{"address": r["address"], "aggMethod": r["agg_method"], "aggWindow": r["agg_window"], "note": r.get("note")}
              for r in await asyncio.to_thread(_saved, plc["plc_code"], alarm)]
    summary = change_summary(before, clean["items"])
    await asyncio.to_thread(_write, plc["plc_code"], alarm, al.get(alarm), clean["items"], summary, user)
    out = await detail(plc["plc_code"], alarm)
    out["summary"] = summary
    return out


def _write(plc_code, alarm, alarm_nm, items, summary, user):
    from sqlalchemy import text
    from app.db.database import engine
    with engine.begin() as c:
        c.execute(text("DELETE FROM ez_bot_mes.bot_ai_alarm_feature WHERE plc_code = :p AND alarm_tag = :a"),
                  {"p": plc_code, "a": alarm})
        for i, it in enumerate(items, 1):
            c.execute(text("""INSERT INTO ez_bot_mes.bot_ai_alarm_feature
                   (plc_code, alarm_tag, alarm_nm, address, addr_kind, agg_method, agg_window, note, sort_no,
                    created_by, created_at, updated_by, updated_at)
                   VALUES (:p, :a, :nm, :addr, :k, :m, :w, :note, :s, :u, NOW(), :u, NOW())"""),
                      {"p": plc_code, "a": alarm, "nm": (alarm_nm or "")[:200] or None, "addr": it["address"], "k": it["kind"],
                       "m": it["aggMethod"], "w": it["aggWindow"], "note": it.get("note"), "s": i, "u": user})
        if summary != "변경 없음":
            c.execute(text("""INSERT INTO ez_bot_mes.bot_ai_alarm_feature_audit (plc_code, alarm_tag, summary, changed_by, changed_at)
                              VALUES (:p, :a, :s, :u, NOW())"""), {"p": plc_code, "a": alarm, "s": summary[:60000], "u": user})


__all__ = ["options", "validate", "change_summary", "kind_of", "plcs", "alarms", "tags", "detail", "save", "json"]
