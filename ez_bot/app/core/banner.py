"""
챗봇 위젯 상단 배너 (2026-12-02) — 무엇을 띄울지 관리 화면(PLC관리 › 배너 알림 설정)에서 정한다.

배너 종류
  ACTIVE    알람 발생     지금 켜져 있는 "ON이면 이상" 신호 (plc_active)
  REPEAT    알람 예상     최근 24시간 반복 패턴 → "약 N분 뒤 알람 발생 예상" (alarm_forecast)
  TREND     문제 예상     확정한 값 추세 규칙 → "약 N분 뒤 문제 발생 예상" (alarm_forecast)
  HARDNESS  경도값        (가) 측정값이 기준 밖 → 바로 / (나) 최근 로트가 한쪽 끝으로 쏠림 → 주의
                          경도 테이블은 MES↔챗봇 연동으로 ez_bot_mes 에 만들 예정 — 생기면 화면에서 테이블·컬럼만 고른다
  TEST      테스트        관리 화면 [테스트 배너 보내기] — 정한 시간 동안만, 실제 데이터는 건드리지 않는다

설정: ez_bot_mes.bot_adm_banner_setting (종류별 한 줄) / 테스트: ez_bot_mes.bot_adm_banner_test
DDL: ez_bot_web/docs/sql/bot_adm_banner.sql
"""
import asyncio
import json
import re
import time
from datetime import datetime, timedelta

KINDS = ("EQUIP", "STANDARD", "HARDNESS", "ACTIVE", "REPEAT", "TREND")   # 앞 3개 = 알림 구분(notice.py), 뒤 3개 = 예전 배너
KIND_LABEL = {"EQUIP": "설비알람", "STANDARD": "기준정보알람", "ACTIVE": "알람 발생", "REPEAT": "알람 예상", "TREND": "문제 예상", "HARDNESS": "경도", "TEST": "테스트"}
LEVEL_ORDER = {"fault": 0, "warning": 1, "watch": 2}
MAX_ITEMS = 12

HARDNESS_DEFAULT = {
    "table": "", "colFac": "", "colLot": "", "colValue": "", "colMin": "", "colMax": "", "colTime": "",
    "recentHours": 24,     # (가) 이 시간 안에 측정한 로트만
    "watchN": 5,           # (나) 최근 N 로트 중
    "watchM": 4,           #      M 로트 이상이
    "bandPct": 25,         #      기준 폭의 위·아래 이 % 안(끝 쪽)에 같은 방향으로 몰리면 주의
}
DEFAULTS = {
    "EQUIP":    {"enabled": True,  "withinMin": None, "facCodes": [], "options": {}},
    "STANDARD": {"enabled": True,  "withinMin": 30,   "facCodes": [], "options": {}},   # 온도·CP·속도 알람 공통 (범위 = 패턴 절대 하한·상한, bot_mst_pattern_range)
    "ACTIVE":   {"enabled": True,  "withinMin": None, "facCodes": [], "options": {}},
    "REPEAT":   {"enabled": True,  "withinMin": 60,   "facCodes": [], "options": {}},
    "TREND":    {"enabled": True,  "withinMin": 60,   "facCodes": [], "options": {}},
    "HARDNESS": {"enabled": False, "withinMin": None, "facCodes": [], "options": dict(HARDNESS_DEFAULT)},
}
SCHEMA = "ez_bot_mes"
_IDENT = re.compile(r"^[A-Za-z0-9_]{1,64}$")
CACHE_SEC = 30
_cache = {"at": 0.0, "value": None}


def _query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _execute(sql, params=None):
    from sqlalchemy import text
    from app.core.db_query import engine
    with engine.begin() as c:
        return c.execute(text(sql), params or {}).rowcount


# =============================================
# 설정
# =============================================
def _row_to_setting(kind, row):
    base = json.loads(json.dumps(DEFAULTS[kind]))
    if not row:
        return base
    opts = row.get("options")
    if isinstance(opts, (bytes, str)) and opts:
        try:
            opts = json.loads(opts)
        except ValueError:
            opts = {}
    base["enabled"] = str(row.get("enabled") or "N").upper() == "Y"
    base["withinMin"] = row.get("within_min")
    base["facCodes"] = [c for c in str(row.get("fac_codes") or "").split(",") if c.strip()]
    if isinstance(opts, dict):
        base["options"].update(opts)
    base["updatedAt"] = str(row.get("updated_at") or "") or None
    base["updatedBy"] = row.get("updated_by")
    return base


def load_settings(*, force=False, query=None):
    """→ {kind: {enabled, withinMin, facCodes, options}} — 줄이 없으면 기본값"""
    if not force and query is None and _cache["value"] and time.monotonic() - _cache["at"] < CACHE_SEC:
        return _cache["value"]
    q = query or _query
    try:
        rows = {r["kind"]: r for r in q(f"SELECT * FROM {SCHEMA}.bot_adm_banner_setting")}
    except Exception as e:
        print(f"[BANNER] 설정 읽기 실패(기본값 사용): {e}")
        rows = {}
    out = {k: _row_to_setting(k, rows.get(k)) for k in KINDS}
    if query is None:
        _cache.update(at=time.monotonic(), value=out)
    return out


def validate_setting(kind, body):
    """화면에서 온 값 → 저장할 dict. 틀리면 ValueError"""
    if kind not in KINDS:
        raise ValueError(f"알 수 없는 배너 종류: {kind}")
    within = body.get("withinMin")
    if within in ("", None):
        within = None
    else:
        within = int(within)
        if not 1 <= within <= 1440:
            raise ValueError("미리 알릴 시간은 1~1440분 사이로 넣어 주세요.")
    facs = body.get("facCodes") or []
    if isinstance(facs, str):
        facs = facs.split(",")
    facs = [str(f).strip() for f in facs if str(f).strip()]
    opts = {}
    if kind == "HARDNESS":
        src = body.get("options") or {}
        for k in ("table", "colFac", "colLot", "colValue", "colMin", "colMax", "colTime"):
            v = str(src.get(k) or "").strip()
            if v and not _IDENT.match(v):
                raise ValueError(f"{k}: 영문·숫자·밑줄만 쓸 수 있습니다.")
            opts[k] = v
        for k, lo, hi in (("recentHours", 1, 720), ("watchN", 2, 50), ("watchM", 1, 50), ("bandPct", 1, 50)):
            v = src.get(k, HARDNESS_DEFAULT[k])
            v = int(v)
            if not lo <= v <= hi:
                raise ValueError(f"{k} 값은 {lo}~{hi} 사이로 넣어 주세요.")
            opts[k] = v
        if opts["watchM"] > opts["watchN"]:
            raise ValueError("상한·하한 이상 판정 로트 수(M)는 최근 로트 수(N)보다 클 수 없습니다.")
        if bool(body.get("enabled")) and not (opts["table"] and opts["colValue"] and opts["colMin"] and opts["colMax"]):
            raise ValueError("경도 배너를 켜려면 테이블과 측정값·하한·상한 컬럼을 골라 주세요.")
    return {"enabled": bool(body.get("enabled")), "withinMin": within, "facCodes": facs, "options": opts}


def save_setting(kind, body, user, execute=None):
    s = validate_setting(kind, body)
    (execute or _execute)(f"""
        INSERT INTO {SCHEMA}.bot_adm_banner_setting (kind, enabled, within_min, fac_codes, options, updated_by)
        VALUES (:k, :e, :w, :f, :o, :u)
        ON DUPLICATE KEY UPDATE enabled = VALUES(enabled), within_min = VALUES(within_min),
            fac_codes = VALUES(fac_codes), options = VALUES(options), updated_by = VALUES(updated_by)
    """, {"k": kind, "e": "Y" if s["enabled"] else "N", "w": s["withinMin"],
          "f": ",".join(s["facCodes"]) or None, "o": json.dumps(s["options"], ensure_ascii=False), "u": user})
    _cache["value"] = None
    return s


def applies_to(setting, fac_code):
    return bool(setting.get("enabled")) and (not setting.get("facCodes") or str(fac_code) in setting["facCodes"])


# =============================================
# 경도 — (가) 기준 밖 / (나) 한쪽 끝 쏠림
# =============================================
def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt(v):
    return f"{v:g}"


HARD_ITEM = "표면경도"
HARD_UNIT = "HRC"


def hardness_items(rows, opts, now=None):
    """rows: 최근 순 [{lot, value, min, max, at}] → 배너 항목.
    (가) recentHours 안에 잰 값 중 기준 밖 → level fault (쪽마다 가장 최근 한 건)
    (나) 최근 watchN 회 중 watchM 회 이상이 기준 폭의 위(또는 아래) bandPct% 안 → level watch (같은 쪽이 이미 기준 밖이면 생략)
    ✅ 2026-12-08 사용자 요청 "패턴알람과 비슷하게": 항목 이름 '표면경도', 쪽(side: low|high)마다 알림 하나 —
       예상(watch) → 발생(fault)이 같은 알림으로 올라간다(패턴알람의 '기준 미달 예상' → '기준 미달'과 같은 흐름).
       내용 "기준 : 58~62HRC / 현재 : 57.5HRC (기준 미달 0.5HRC)" · 예상은 "(기준 미달 예상 — 최근 5회 중 4회 하한 가까이)"
    """
    now = now or datetime.now()
    o = {**HARDNESS_DEFAULT, **(opts or {})}
    u = HARD_UNIT
    items = []
    recent_from = now - timedelta(hours=int(o["recentHours"]))
    clean = []
    for r in rows:
        v, lo, hi = _num(r.get("value")), _num(r.get("min")), _num(r.get("max"))
        if v is None or lo is None or hi is None or hi <= lo:
            continue
        clean.append({**r, "value": v, "min": lo, "max": hi})
    faulted = set()
    for r in clean:
        at = r.get("at")
        if isinstance(at, datetime) and at < recent_from:
            continue
        if r["value"] < r["min"] or r["value"] > r["max"]:
            side = "low" if r["value"] < r["min"] else "high"
            if side in faulted:
                continue
            faulted.add(side)
            word = "기준 미달" if side == "low" else "기준 초과"
            diff = abs(r["value"] - (r["min"] if side == "low" else r["max"]))
            items.append({"kind": "HARDNESS", "level": "fault", "etaMin": 0, "device": "", "side": side,
                          "label": HARD_ITEM, "head": f"{HARD_ITEM} {word}",
                          "text": f"LOT {r.get('lot') or '-'} 측정 {_fmt(r['value'])}{u} — 기준 {_fmt(r['min'])}~{_fmt(r['max'])}{u}",
                          "content": f"기준 : {_fmt(r['min'])}~{_fmt(r['max'])}{u}\n현재 : {_fmt(r['value'])}{u} "
                                     f"({word} {_fmt(round(diff, 4))}{u})"})
    last = clean[:int(o["watchN"])]
    if len(last) >= int(o["watchN"]):
        band = int(o["bandPct"]) / 100.0
        hi_n = sum(1 for r in last if r["min"] <= r["value"] <= r["max"] and r["value"] >= r["max"] - (r["max"] - r["min"]) * band)
        lo_n = sum(1 for r in last if r["min"] <= r["value"] <= r["max"] and r["value"] <= r["min"] + (r["max"] - r["min"]) * band)
        for n, side in ((hi_n, "high"), (lo_n, "low")):
            if n < int(o["watchM"]) or side in faulted:
                continue
            word, edge = ("기준 초과", "상한") if side == "high" else ("기준 미달", "하한")
            vals = ", ".join(_fmt(r["value"]) for r in last)
            items.append({"kind": "HARDNESS", "level": "watch", "etaMin": 9999, "device": "", "side": side,
                          "label": HARD_ITEM, "head": f"{HARD_ITEM} {word} 예상",
                          "text": f"최근 {len(last)}회 중 {n}회가 {edge} 가까이 (최근 값 {vals})",
                          "content": f"기준 : {_fmt(last[0]['min'])}~{_fmt(last[0]['max'])}{u}\n현재 : {_fmt(last[0]['value'])}{u} "
                                     f"({word} 예상 — 최근 {len(last)}회 중 {n}회 {edge} 가까이)"})
    return items


def hardness_columns_ok(opts):
    return bool(opts.get("table") and opts.get("colValue") and opts.get("colMin") and opts.get("colMax"))


def load_hardness_rows(fac_code, opts, query=None, limit=200):
    """설정한 ez_bot_mes 테이블에서 최근 측정값 → [{lot, value, min, max, at}] (최근 순)"""
    if not hardness_columns_ok(opts):
        return []
    for k in ("table", "colFac", "colLot", "colValue", "colMin", "colMax", "colTime"):
        if opts.get(k) and not _IDENT.match(opts[k]):
            raise ValueError(f"잘못된 이름: {opts[k]}")
    sel = [f"`{opts['colValue']}` AS value", f"`{opts['colMin']}` AS min_v", f"`{opts['colMax']}` AS max_v",
           f"`{opts['colLot']}` AS lot" if opts.get("colLot") else "NULL AS lot",
           f"`{opts['colTime']}` AS at_t" if opts.get("colTime") else "NULL AS at_t"]
    where, params = "", {"lim": int(limit)}
    if opts.get("colFac"):
        where, params["fac"] = f"WHERE `{opts['colFac']}` = :fac", str(fac_code)
    order = f"ORDER BY `{opts['colTime']}` DESC" if opts.get("colTime") else ""
    rows = (query or _query)(f"SELECT {', '.join(sel)} FROM {SCHEMA}.`{opts['table']}` {where} {order} LIMIT :lim", params)
    return [{"lot": r.get("lot"), "value": r.get("value"), "min": r.get("min_v"), "max": r.get("max_v"), "at": r.get("at_t")}
            for r in rows]


def schema_tables(query=None):
    """경도 테이블 고르기용 — ez_bot_mes 의 테이블과 컬럼"""
    rows = (query or _query)("""
        SELECT table_name AS t, column_name AS c, data_type AS dt, column_comment AS cm
        FROM information_schema.columns WHERE table_schema = :s ORDER BY table_name, ordinal_position
    """, {"s": SCHEMA})
    out = {}
    for r in rows:
        out.setdefault(r["t"], []).append({"name": r["c"], "type": r["dt"], "comment": r.get("cm") or ""})
    return [{"table": t, "columns": cols} for t, cols in out.items()]


# =============================================
# 테스트 배너
# =============================================
def add_test(body, user, execute=None):
    fac = str(body.get("facCode") or "").strip()
    kind = str(body.get("kind") or "").upper()
    if not fac:
        raise ValueError("설비를 골라 주세요.")
    if kind not in KINDS:
        raise ValueError("배너 종류를 골라 주세요.")
    minutes = int(body.get("minutes") or 5)
    if not 1 <= minutes <= 120:
        raise ValueError("보여 줄 시간은 1~120분 사이로 넣어 주세요.")
    eta = body.get("etaMin")
    eta = None if eta in ("", None) else int(eta)
    level = str(body.get("level") or "").lower() or ("fault" if kind in ("ACTIVE", "HARDNESS") else "watch")
    if level not in LEVEL_ORDER:
        raise ValueError("단계가 올바르지 않습니다.")
    label = str(body.get("label") or "").strip()[:200] or "테스트 신호"
    text = str(body.get("text") or "").strip()[:500]
    (execute or _execute)(f"""
        INSERT INTO {SCHEMA}.bot_adm_banner_test (fac_code, kind, level, label, text, eta_min, expires_at, created_by)
        VALUES (:f, :k, :l, :lb, :t, :e, DATE_ADD(NOW(), INTERVAL :m MINUTE), :u)
    """, {"f": fac, "k": kind, "l": level, "lb": label, "t": text, "e": eta, "m": minutes, "u": user})
    return True


def clear_tests(fac_code=None, execute=None):
    if fac_code:
        return (execute or _execute)(f"DELETE FROM {SCHEMA}.bot_adm_banner_test WHERE fac_code = :f", {"f": str(fac_code)})
    return (execute or _execute)(f"DELETE FROM {SCHEMA}.bot_adm_banner_test WHERE expires_at < NOW()", {})


def test_items(fac_code, query=None):
    try:
        rows = (query or _query)(f"""
            SELECT id, kind, level, label, text, eta_min,
                   TIMESTAMPDIFF(SECOND, NOW(), expires_at) AS left_sec,
                   TIMESTAMPDIFF(MINUTE, created_at, NOW()) AS age_min
            FROM {SCHEMA}.bot_adm_banner_test WHERE fac_code = :f AND expires_at > NOW() ORDER BY id DESC
        """, {"f": str(fac_code)})
    except Exception as e:
        print(f"[BANNER] 테스트 배너 읽기 실패: {e}")
        return []
    return [test_item(r) for r in rows]


def test_item(r):
    kind, eta = r["kind"], r.get("eta_min")
    if eta is not None:                       # 보낸 뒤 지난 시간만큼 줄어든다 (15분 뒤 → 14분 뒤 …)
        eta = max(0, int(eta) - int(r.get("age_min") or 0))
    return {"kind": kind, "test": True, "testId": r["id"], "level": r.get("level") or "watch",
            "etaMin": eta if eta is not None else (0 if kind in ("ACTIVE", "HARDNESS") else 9999),
            "device": "", "label": r.get("label") or "테스트 신호",
            "head": head_of(kind, eta), "text": r.get("text") or "테스트 배너입니다.",
            "leftSec": r.get("left_sec")}


# =============================================
# 합치기
# =============================================
def head_of(kind, eta):
    """배너 앞머리 — '약 12분 뒤 알람 발생 예상' / '약 30분 뒤 문제 발생 예상' / '알람 발생 중'"""
    from app.core.alarm_forecast import minutes_text
    if kind == "ACTIVE":
        return "알람 발생 중"
    if kind == "HARDNESS":
        return "경도 기준 밖" if not eta else "경도 주의"
    what = "알람" if kind == "REPEAT" else "문제"
    if eta is None or eta >= 9999:
        return f"{what} 발생 주의"
    if eta <= 0:
        return "지금 한계 넘음" if kind == "TREND" else "언제든 알람 발생 가능"
    return f"약 {minutes_text(eta)} 뒤 {what} 발생 예상"


def merge(items, settings, fac_code):
    """종류별 켜기·설비 범위·미리 알릴 시간 적용 → 정렬 (테스트 항목은 설정과 무관하게 통과)"""
    out = []
    for it in items:
        k = it.get("kind")
        if not it.get("test"):
            s = settings.get(k)
            if not s or not applies_to(s, fac_code):
                continue
            w = s.get("withinMin")
            if w and k in ("REPEAT", "TREND") and 0 < (it.get("etaMin") or 0) < 9999 and it["etaMin"] > w:
                continue
        it.setdefault("head", head_of(k, it.get("etaMin")))
        it["kindLabel"] = KIND_LABEL.get("TEST" if it.get("test") else k, k)
        out.append(it)
    out.sort(key=lambda it: (not it.get("test"), LEVEL_ORDER.get(it.get("level"), 9), it.get("etaMin") if it.get("etaMin") is not None else 9999))
    return out[:MAX_ITEMS]


def summary(items):
    """배너 첫머리 — '알람 발생 2 · 알람 예상 1' 처럼 종류별 건수"""
    order = ["TEST", "ACTIVE", "TREND", "REPEAT", "HARDNESS"]
    cnt = {}
    for it in items:
        k = "TEST" if it.get("test") else it.get("kind")
        cnt[k] = cnt.get(k, 0) + 1
    return " · ".join(f"{KIND_LABEL[k]} {cnt[k]}" for k in order if cnt.get(k))


async def banner_for(fac_code, plcs, *, can_plc=True, settings=None, force=False):
    """위젯·관리 화면 공용 — 설비 하나의 지금 배너 → {items, summary, checked, errors, computedAt}"""
    settings = settings or await asyncio.to_thread(load_settings)
    items, errors, checked = [], [], 0
    if can_plc and plcs:
        if applies_to(settings["REPEAT"], fac_code) or applies_to(settings["TREND"], fac_code):
            from app.core.alarm_forecast import forecast
            fc = await forecast(plcs, force=force)
            items += fc["items"]
            errors += fc["errors"]
            checked += fc["checked"]
        if applies_to(settings["ACTIVE"], fac_code):
            from app.core.plc_active import active_faults
            af = await active_faults(plcs, kind="alarm")
            for a in af["items"]:
                items.append({"kind": "ACTIVE", "level": "fault", "etaMin": 0, "plcCode": a.get("plcCode"),
                              "plcName": a.get("plcName"), "device": a.get("device"), "label": a.get("label"),
                              "text": a.get("sinceText") or "발생 중"})
            errors += [e for e in af["errors"] if e not in errors]
    hs = settings["HARDNESS"]
    if applies_to(hs, fac_code) and hardness_columns_ok(hs["options"]):
        try:
            rows = await asyncio.to_thread(load_hardness_rows, fac_code, hs["options"])
            items += hardness_items(rows, hs["options"])
        except Exception as e:
            errors.append(f"경도 테이블을 읽지 못함: {e}")
    items += await asyncio.to_thread(test_items, fac_code)
    merged = merge(items, settings, fac_code)
    return {"items": merged, "summary": summary(merged), "checked": checked, "errors": errors,
            "computedAt": int(time.time())}
