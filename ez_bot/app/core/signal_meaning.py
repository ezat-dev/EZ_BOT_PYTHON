"""
signal_meaning.py
==================
신호의 "ON일 때 의미" — ON이면 이상(FAULT)인지, ON이면 정상 동작(NORMAL)인지 (2026-11-30 사용자 요청)
  "모터 트립"은 ON이면 문제, "모터 동작"은 ON이면 정상 — 같은 ON 이라도 뜻이 반대라서 따로 판단해야 한다.

판단 순서 (앞이 이긴다)
  ① ADMIN      관리자가 확정한 값 (bot_adm_plc_device_comment.on_meaning)
  ② ALARM_TAG  수집기에 ALARM 태그로 등록된 주소 → FAULT
  ③ COMMENT    코멘트 낱말 — TRIP·FAULT·이상·과부하 … → FAULT / RUN·운전·동작·ON … → NORMAL
               버튼·스위치·리셋(조작 신호)과 브레이크·인터록·정지처럼 설비마다 뜻이 갈리는 낱말 → NONE(판정 안 함)
  ④ LADDER     래더에서 출력(OUT/SET) 조건에 b접점으로만 쓰임 → 켜지면 출력을 막는 신호 → FAULT 추천(확인 필요)
  그 밖       판단 근거 없음 → None (판정하지 않는다 — 추정하지 않는다)

코멘트와 래더가 어긋나면(코멘트는 정상 낱말인데 b접점으로만 쓰임) "확인 필요(check)"로 표시한다.
⚠️ 읽기 전용. 이 모듈은 값을 읽거나 PLC에 쓰지 않는다 — 판정용 의미표만 만든다.
"""
from __future__ import annotations

import re

FAULT, NORMAL, NONE = "FAULT", "NORMAL", "NONE"
MEANINGS = (FAULT, NORMAL, NONE)

# 비트 신호만 — 값(D·W·R)·타이머/카운터 현재값은 "ON 의미"가 없다
_BIT_DEVICE = re.compile(r"^(X|Y|M|L|B|F|V|SB|DX|DY)[0-9A-F]+$")


def _rx(words_ko, words_en):
    en = "|".join(re.escape(w) for w in words_en)
    ko = "|".join(re.escape(w) for w in words_ko)
    return re.compile(rf"({ko})|((?<![A-Z0-9])({en})(?![A-Z0-9]))", re.IGNORECASE)


_OPERATOR = _rx(["버튼", "스위치", "셀렉터", "선택", "리셋", "푸시"],
                ["PB", "P/B", "SW", "S/W", "RESET", "RST", "SELECT", "SEL", "BUTTON", "ACK"])
_AMBIGUOUS = _rx(["브레이크", "인터록", "인터로크", "정지", "멈춤"],
                 ["BRAKE", "INTERLOCK", "STOP"])
_FAULT = _rx(["이상", "트립", "과부하", "과전류", "고장", "알람", "경보", "에러", "누전", "단선", "저하", "초과",
              "비상", "이탈", "불량", "실패", "오류"],
             ["TRIP", "FAULT", "EOCR", "OCR", "ALARM", "ALM", "ERR", "ERROR", "EMG", "EMERGENCY", "OVERLOAD",
              "ABNORMAL", "ABNOR", "FAIL", "NG"])
_NORMAL = _rx(["운전", "동작", "구동", "기동", "가동", "작동", "준비완료", "운전중", "정상"],
              ["RUN", "RUNNING", "ON", "READY", "OPERATION", "START", "STARTED", "NORMAL"])

# 보조 신호 낱말 — "장입이상체크시작", "ERR체크 시간 OK" 처럼 이상·동작 자체가 아니라 그것을 재는 신호일 수 있다 → 확인 필요
_AUX = _rx(["체크", "시간", "딜레이", "설정", "카운트", "해제", "무시", "기억", "보조", "지령", "확인"],
           ["CHECK", "CHK", "TIME", "TIMER", "DELAY", "COUNT", "CNT", "HOLD", "MEMO"])

LABEL = {FAULT: "ON이면 이상", NORMAL: "ON이면 정상(동작)", NONE: "판정 안 함"}


def is_bit_device(device):
    return bool(_BIT_DEVICE.match(str(device or "").upper()))


# "이상부져 OFF", "혼 정지" — 경보를 끄는 조작 신호 (끝이 OFF·정지로 끝날 때만 — "혼정지후 오일레벨이상"은 이상 신호)
_ALARM_SILENCE = re.compile(r"(부져|부저|BUZZER|혼|HORN)\s*(\(.*?\))?\s*[-_]?\s*(OFF|정지|STOP|해제)\s*$", re.IGNORECASE)


def from_comment(comment):
    """코멘트 낱말 → (의미 또는 None, 근거)"""
    c = str(comment or "")
    if not c.strip():
        return None, ""
    m = _ALARM_SILENCE.search(c)
    if m:
        return NONE, f"경보 끄기 조작 '{m.group(0).strip()}'"
    m = _OPERATOR.search(c)
    if m:
        return NONE, f"조작 신호 낱말 '{m.group(0)}'"
    m = _FAULT.search(c)
    if m:
        return FAULT, f"이상 낱말 '{m.group(0)}'"
    m = _AMBIGUOUS.search(c)
    if m:
        return NONE, f"설비마다 뜻이 갈리는 낱말 '{m.group(0)}'"
    m = _NORMAL.search(c)
    if m:
        return NORMAL, f"동작 낱말 '{m.group(0)}'"
    return None, ""


def from_ladder(usage):
    """usage {nc: b접점으로 쓰인 출력 수, no: a접점으로 쓰인 출력 수} → (의미 또는 None, 근거)"""
    if not usage:
        return None, ""
    nc, no = usage.get("nc", 0), usage.get("no", 0)
    if nc > 0 and no == 0:
        return FAULT, f"출력 {nc}곳의 조건에 b접점으로만 쓰임 — 켜지면 출력을 막음"
    return None, ""


def judge(device, comment, *, admin=None, alarm_tag=False, usage=None):
    """→ {meaning(FAULT|NORMAL|NONE|None), source(ADMIN|ALARM_TAG|COMMENT|LADDER|None), reason, check(bool)}"""
    if admin in MEANINGS:
        return {"meaning": admin, "source": "ADMIN", "reason": "관리자 확정", "check": False}
    if alarm_tag:
        return {"meaning": FAULT, "source": "ALARM_TAG", "reason": "수집기 ALARM 태그", "check": False}
    cm, creason = from_comment(comment)
    lm, lreason = from_ladder(usage)
    if cm:
        # 코멘트는 정상 낱말인데 래더에서는 켜지면 막는 신호 — 사람이 봐야 한다
        conflict = cm == NORMAL and lm == FAULT
        aux = _AUX.search(str(comment or "")) if cm in (FAULT, NORMAL) else None
        reason = creason + (f" · 그런데 래더는 {lreason}" if conflict else (f" · {lreason}" if lm == cm else ""))
        if aux:
            reason += f" · 보조 신호 낱말 '{aux.group(0)}'"
        return {"meaning": cm, "source": "COMMENT", "reason": reason, "check": bool(conflict or aux)}
    if lm:
        return {"meaning": lm, "source": "LADDER", "reason": lreason, "check": True}
    return {"meaning": None, "source": None, "reason": "판단 근거 없음", "check": False}


def confident(meaning_info):
    """챗봇 판정에 쓸 의미 — 관리자 확정이거나 확인 필요가 아닌 자동 판정만. 그 밖은 None(판정 안 함)"""
    mi = meaning_info or {}
    if mi.get("source") == "ADMIN" or not mi.get("check"):
        return mi.get("meaning")
    return None


def status_of(meaning_info, value_entry):
    """의미 + 현재값 → 후보 상태 {level: fault|ok|run|off|unknown, text}
       FAULT ON → 이상 / FAULT OFF → 이상 없음 / NORMAL ON → 동작 중 / NORMAL OFF → 꺼짐 / 그 밖 → 판정 안 함
       확인 필요(check)인 자동 판정은 쓰지 않는다 — 잘못된 "이상" 표시보다 판정 안 함이 낫다"""
    m = confident(meaning_info)
    e = value_entry or {}
    on = e.get("on") if e.get("ok") and isinstance(e.get("on"), bool) else None
    if on is None:
        return {"level": "unknown", "text": (e.get("message") or "값 없음") if m else "판정 안 함"}
    if m == FAULT:
        return {"level": "fault", "text": "이상 발생(ON)"} if on else {"level": "ok", "text": "이상 없음"}
    if m == NORMAL:
        return {"level": "run", "text": "동작 중(ON)"} if on else {"level": "off", "text": "꺼짐(OFF)"}
    return {"level": "unknown", "text": f"{'ON' if on else 'OFF'} · 판정 안 함"}


LEVEL_ORDER = {"fault": 0, "unknown": 2, "off": 3, "run": 4, "ok": 5}
# 상태 글자 — 이모지를 쓰지 않는다(UI 지침). 색은 화면이 level 로 입힌다
LEVEL_MARK = {"fault": "이상", "run": "동작", "ok": "정상", "off": "꺼짐", "unknown": "-"}


# =============================================
# DB — PLC 하나의 의미표
# =============================================
def ladder_usage(plc_id, query=None):
    """디바이스 → {nc, no} — 출력(OUT/SET) 조건에서 b접점·a접점으로 쓰인 출력 수"""
    if query is None:
        from app.core.db_query import execute_query as query
    rows = query("""
        SELECT n.device, n.node_type, COUNT(DISTINCT o.id) AS cnt
        FROM ez_bot_mes.bot_adm_plc_condition_node n
        JOIN ez_bot_mes.bot_adm_plc_device_output o ON o.id = n.output_id
        WHERE o.plc_id = :p AND o.control_type IN ('OUT', 'SET') AND n.node_type IN ('CONTACT', 'NOT_CONTACT')
        GROUP BY n.device, n.node_type
    """, {"p": plc_id})
    out = {}
    for r in rows:
        d = str(r["device"] or "").upper()
        u = out.setdefault(d, {"nc": 0, "no": 0})
        u["nc" if r["node_type"] == "NOT_CONTACT" else "no"] += int(r["cnt"] or 0)
    return out


def meaning_table(plc_id, *, alarm_tags=(), query=None):
    """코멘트가 있는 비트 신호 + 알람 태그 → {device: {comment, meaning, source, reason, check, admin}}"""
    if query is None:
        from app.core.db_query import execute_query as query
    rows = query("""
        SELECT device, comment, on_meaning FROM ez_bot_mes.bot_adm_plc_device_comment WHERE plc_id = :p
    """, {"p": plc_id})
    usage = ladder_usage(plc_id, query)
    alarm = {str(a).upper() for a in alarm_tags}
    out = {}
    for r in rows:
        d = str(r["device"] or "").upper()
        if not is_bit_device(d):
            continue
        j = judge(d, r.get("comment"), admin=r.get("on_meaning"), alarm_tag=d in alarm, usage=usage.get(d))
        out[d] = {"device": d, "comment": r.get("comment"), "admin": r.get("on_meaning"), **j,
                  "usage": usage.get(d) or {"nc": 0, "no": 0}}
    for d in alarm - set(out):
        if is_bit_device(d):
            out[d] = {"device": d, "comment": None, "admin": None,
                      **judge(d, None, alarm_tag=True), "usage": usage.get(d) or {"nc": 0, "no": 0}}
    return out


def summarize(table):
    """의미표 → 건수 {total, admin, alarm_tag, comment, ladder, check, none, unknown, fault, normal}"""
    s = {"total": len(table), "admin": 0, "alarm_tag": 0, "comment": 0, "ladder": 0, "check": 0,
         "none": 0, "unknown": 0, "fault": 0, "normal": 0}
    for v in table.values():
        src = v.get("source")
        if src:
            s[src.lower()] += 1
        if v.get("check"):
            s["check"] += 1
        m = v.get("meaning")
        if m == FAULT:
            s["fault"] += 1
        elif m == NORMAL:
            s["normal"] += 1
        elif m == NONE:
            s["none"] += 1
        else:
            s["unknown"] += 1
    return s


# =============================================
# 서비스 — 관리 화면 목록·저장, 챗봇 후보 상태
# =============================================
import asyncio
import time

TABLE_CACHE_SEC = 300
_table_cache = {}          # plc_id → (table, monotonic)


def invalidate(plc_id=None):
    if plc_id is None:
        _table_cache.clear()
    else:
        _table_cache.pop(int(plc_id), None)


async def alarm_tags_for(plc_code):
    """수집기에 ALARM 태그로 등록된 주소 — 수집기에 없거나 닿지 않으면 빈 목록(판정은 코멘트·래더로 계속)"""
    try:
        from app.core.bigdata_status import _client, _tags
        client = _client()
        try:
            info = await client.find_plc(plc_code)
            if not info:
                return []
            return [str(t.get("address") or "").upper() for t in await _tags(client, info["equipId"])
                    if t.get("storeMode") == "ALARM"]
        finally:
            await client.aclose()
    except Exception as e:
        print(f"[SIGNAL] 수집기 알람 태그를 읽지 못함 plc={plc_code}: {e}")
        return []


def _plc_row(plc_id=None, plc_code=None, query=None):
    if query is None:
        from app.core.db_query import execute_query as query
    if plc_id is not None:
        rows = query("SELECT id, plc_code, plc_name, value_source FROM ez_bot_mes.bot_adm_plc WHERE id = :v", {"v": int(plc_id)})
    else:
        rows = query("SELECT id, plc_code, plc_name, value_source FROM ez_bot_mes.bot_adm_plc WHERE plc_code = :v", {"v": plc_code})
    return rows[0] if rows else None


async def table_for(plc_id, *, force=False):
    """PLC 하나의 의미표 (5분 캐시 — 관리자 저장 때 비운다)"""
    pid = int(plc_id)
    hit = _table_cache.get(pid)
    if hit and not force and time.monotonic() - hit[1] < TABLE_CACHE_SEC:
        return hit[0]
    plc = await asyncio.to_thread(_plc_row, pid)
    if not plc:
        return {}
    tags = await alarm_tags_for(plc["plc_code"]) if str(plc.get("value_source") or "").upper() == "BIGDATA" else []
    table = await asyncio.to_thread(meaning_table, pid, alarm_tags=tags)
    _table_cache[pid] = (table, time.monotonic())
    return table


def save_admin(plc_id, items, user, query=None, execute=None):
    """관리자 확정 — items [{device, meaning: FAULT|NORMAL|NONE|None(확정 취소)}] → 바뀐 수
       코멘트 행이 없는 주소(수집기 알람 태그만 있는 주소)는 빈 코멘트 행을 만든다"""
    if execute is None:
        from sqlalchemy import text
        from app.core.db_query import engine

        def execute(sql, params):
            with engine.begin() as c:
                return c.execute(text(sql), params).rowcount
    n = 0
    for it in items or []:
        d = str((it or {}).get("device") or "").strip().upper()
        m = (it or {}).get("meaning") or None
        if not is_bit_device(d) or (m is not None and m not in MEANINGS):
            continue
        if m is None:
            n += execute("""UPDATE ez_bot_mes.bot_adm_plc_device_comment
                            SET on_meaning = NULL, on_meaning_by = :u, on_meaning_at = NOW()
                            WHERE plc_id = :p AND device = :d""", {"p": int(plc_id), "d": d, "u": user}) and 1
        else:
            n += execute("""INSERT INTO ez_bot_mes.bot_adm_plc_device_comment
                              (plc_id, device, comment, on_meaning, on_meaning_by, on_meaning_at, updated_at, updated_by)
                            VALUES (:p, :d, '', :m, :u, NOW(), NOW(), :u)
                            ON DUPLICATE KEY UPDATE on_meaning = :m, on_meaning_by = :u, on_meaning_at = NOW()""",
                         {"p": int(plc_id), "d": d, "m": m, "u": user}) and 1
    invalidate(plc_id)
    return n


async def attach_status(items, *, read=None):
    """챗봇 후보 [{plcCode, device, …}] 에 status {level, text, mark, meaning} 을 붙이고 이상을 앞으로.
       값을 못 읽거나 의미가 없으면 level=unknown — 후보 자체는 그대로 보여준다."""
    if not items:
        return items
    if read is None:
        from app.core.plc_gateway import get_gateway
        read = get_gateway().read
    by_plc = {}
    for it in items:
        by_plc.setdefault(it["plcCode"], []).append(it)
    for code, its in by_plc.items():
        try:
            plc = await asyncio.to_thread(_plc_row, None, code)
            table = await table_for(plc["id"]) if plc else {}
            bits = [it["device"] for it in its if is_bit_device(it["device"])]
            values = {}
            if bits:
                res = await read(code, bits)
                values = (res.body or {}).get("values") or {} if getattr(res, "body", None) else {}
        except Exception as e:
            print(f"[SIGNAL] 후보 상태를 만들지 못함 plc={code}: {e}")
            table, values = {}, {}
        for it in its:
            d = str(it["device"]).upper()
            mi = table.get(d)
            st = status_of(mi, values.get(d))
            st["mark"] = LEVEL_MARK[st["level"]]
            st["meaning"] = confident(mi)
            it["status"] = st
    order = {id(it): i for i, it in enumerate(items)}
    items.sort(key=lambda it: (0 if it.get("status", {}).get("level") == "fault" else 1, order[id(it)]))
    return items


def status_summary(items):
    """'이상 2 · 동작 중 3 · 꺼짐 4' — 판정한 것만 센다"""
    cnt = {}
    for it in items or []:
        lv = (it.get("status") or {}).get("level")
        cnt[lv] = cnt.get(lv, 0) + 1
    parts = [(cnt.get("fault"), "이상"), (cnt.get("run"), "동작 중"), (cnt.get("ok"), "이상 없음"),
             (cnt.get("off"), "꺼짐")]
    return " · ".join(f"{label} {n}" for n, label in parts if n)
