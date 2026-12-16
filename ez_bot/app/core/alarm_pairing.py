"""
alarm_pairing.py
=================
알람 예상 ② 값 추세 — 알람 ↔ 감시 값(아날로그) 짝과 한계 "추천" (2026-12-02 사용자 요청)

알람 신호(예: M618 Carb-2Z OverHeat)를 미리 알려면 "어떤 값이 얼마가 되면" 알람이 나는지 알아야 한다.
래더에 비교 조건으로 들어 있는 경우는 적고(PLC마다 2~6개), 대부분은 외부 기기(온도조절기 등)가 X 입력으로 넣는다.
그래서 이 모듈은 **추천만** 만든다 — 관리자가 확정(CONFIRMED)한 규칙만 판정에 쓴다(한계를 추정해서 쓰지 않는다).

추천 근거
  ① LADDER   알람을 켜는 래더(2단계까지)의 비교 조건 — D100 > K850 → UPPER 850 (그대로 쓸 수 있는 값)
  ② NAME     이름(코멘트)이 비슷한 아날로그 값 — 존·실 번호와 낱말이 겹치는 것
  ③ HISTORY  고른 값이 과거 알람이 켜질 때 얼마였는지(중앙값·범위) — 한계 후보를 보여 줄 뿐 자동으로 넣지 않는다

⚠️ 읽기 전용(수집기·DB 읽기만). 규칙 저장은 save_rule 한 곳.
"""
from __future__ import annotations

import re
import time
from statistics import median

from app.core import signal_meaning as sm

RULE_TYPES = ("UPPER", "LOWER", "DEV_HIGH", "DEV_LOW")
_WORD_DEV = re.compile(r"^(D|R|W|ZR|SD|SW)[0-9A-F]+$")
_DEVICE = re.compile(r"^[A-Z]{1,2}[0-9A-F]+$")


# =============================================
# 순수 함수
# =============================================
def parse_const(text):
    """비교 상수 → ("num", 값) / ("dev", 주소) / None(비트 묶음 K4M601 등 — 한계로 못 씀)"""
    t = str(text or "").strip().upper()
    if not t:
        return None
    m = re.fullmatch(r"K(-?\d+)", t)
    if m:
        return ("num", float(m.group(1)))
    m = re.fullmatch(r"E(-?[\d.]+(?:E[-+]?\d+)?)", t)
    if m:
        try:
            return ("num", float(m.group(1)))
        except ValueError:
            return None
    m = re.fullmatch(r"H([0-9A-F]+)", t)
    if m:
        return ("num", float(int(m.group(1), 16)))
    if re.fullmatch(r"-?\d+(\.\d+)?", t):
        return ("num", float(t))
    if re.fullmatch(r"K\d+[XYMLB].*", t):
        return None
    if _DEVICE.match(t):
        return ("dev", t)
    return None


def rule_from_compare(device, op, const):
    """비교 조건 하나 → 규칙 초안 {rule_type, pv_tag, limit_value|sp_tag, dev_limit} 또는 None
       "D100 > K850" 이 참이면 알람 → UPPER 850. '=' '<>' 는 한계가 아니라 뺀다."""
    pv = str(device or "").upper()
    c = parse_const(const)
    if not _WORD_DEV.match(pv) or c is None or op not in (">", ">=", "<", "<="):
        return None
    up = op in (">", ">=")
    if c[0] == "num":
        return {"rule_type": "UPPER" if up else "LOWER", "pv_tag": pv, "limit_value": c[1]}
    return {"rule_type": "DEV_HIGH" if up else "DEV_LOW", "pv_tag": pv, "sp_tag": c[1], "dev_limit": 0.0}


_ZONE = re.compile(r"(\d+)\s*(?:존|실|Z(?![A-Z])|ZONE)|(?:ZONE|#)\s*(\d+)", re.IGNORECASE)
_KIND = [("TEMP", re.compile(r"(온도|과열|저온|과냉|HEAT|TEMP|℃|°C)", re.IGNORECASE)),
         ("PRESS", re.compile(r"(압력|PRESS|MPA|KPA|BAR)", re.IGNORECASE)),
         ("FLOW", re.compile(r"(유량|FLOW)", re.IGNORECASE)),
         ("LEVEL", re.compile(r"(레벨|수위|LEVEL)", re.IGNORECASE)),
         ("GAS", re.compile(r"(가스|GAS|CP|분위기|O2|CO)", re.IGNORECASE))]
# 설정·시간·계수 값 — 알람과 이름이 겹쳐도 감시 값일 가능성이 낮다
_AUX_TAG = re.compile(r"(TIMER|TIME|COUNT|CNT|CYCLE|NO\.|설정시간|경과|남은|변경값|기억|카운트|횟수|CHECK|SELECT|Q'TY)", re.IGNORECASE)
_PV_TAG = re.compile(r"((?<![A-Z])PV(?![A-Z])|현재값|측정값|현재\s*온도)", re.IGNORECASE)
_STOP = {"이상", "알람", "경보", "ALARM", "ALM", "ABNORMAL", "ERR", "ERROR", "TRIP", "FAULT", "HIGH", "LOW",
         "OVER", "UNDER", "OVERHEAT", "SUPPLY", "확인", "신호", "동작", "운전", "저하", "과열", "온도", "부져", "정지후",
         "PV", "SV", "SP", "MV", "ON", "OFF", "NO", "OK", "NG"}


def zones(text):
    return {int(a or b) for a, b in _ZONE.findall(str(text or ""))}


def kinds(text):
    return {k for k, rx in _KIND if rx.search(str(text or ""))}


def areas(text):
    """구역·장치 낱말 — 한글은 숫자·존 앞뒤로 끊고(소려로4존온도 → 소려로), 영문은 3글자 이상"""
    t = _ZONE.sub(" ", str(text or ""))
    out = set()
    for w in re.findall(r"[가-힣]{2,}|[A-Za-z]{2,}", t):
        u = w.upper()
        for k in ("온도", "압력", "유량", "레벨", "저하", "과열", "이상", "변경값", "설정"):
            u = u.replace(k, " ")
        for part in u.split():
            if len(part) >= 2 and part not in _STOP:
                out.add(part)
    return out


def tokens(text):
    return areas(text) | {f"Z{z}" for z in zones(text)}


def name_score(alarm_comment, tag_comment):
    """이름이 얼마나 맞는지 — 구역 낱말 겹침 + 존 번호 일치(+1.5, 다르면 −1) + 값 종류 일치(+0.5) − 설정·시간 값(−0.7)"""
    a_area, b_area = areas(alarm_comment), areas(tag_comment)
    s = 0.0
    hit = 0
    for x in a_area:
        if any(x == y or (len(x) >= 2 and len(y) >= 2 and (x in y or y in x)) for y in b_area):
            hit += 1
    s += hit
    if a_area and b_area and not hit:
        s -= 1                     # 구역 낱말이 하나도 안 겹침(Carb-2Z ↔ Hard-2Z)
    za, zb = zones(alarm_comment), zones(tag_comment)
    if za and zb:
        same_area = hit or not (a_area and b_area)          # 구역이 다르면 존 번호가 같아도 다른 곳이다
        s += (1.5 if same_area else 0) if za & zb else -1
    if kinds(alarm_comment) & kinds(tag_comment):
        s += 0.5
    if _AUX_TAG.search(str(tag_comment or "")):
        s -= 0.7
    if s >= 1 and _PV_TAG.search(str(tag_comment or "")):
        s += 0.7                   # 측정값(PV·현재값)이 감시 값일 가능성이 가장 높다
    return round(s, 2)


def direction_hint(alarm_comment):
    """알람 이름으로 본 방향 — 'UPPER'(과열·상한·HIGH) / 'LOWER'(저하·하한·LOW) / None"""
    c = str(alarm_comment or "")
    if re.search(r"(과열|상한|초과|과부하|높|HIGH|OVER|HH)", c, re.IGNORECASE):
        return "UPPER"
    if re.search(r"(저하|하한|부족|낮|LOW|UNDER|LL)", c, re.IGNORECASE):
        return "LOWER"
    return None


def onset_values(pv_points, onset_times, max_back_sec=600):
    """알람이 켜진 시각마다 바로 앞의 값 → [값] (앞 max_back_sec 안에 값이 없으면 뺀다)"""
    pts = sorted((float(t), float(v)) for t, v in pv_points or [] if t is not None and v is not None)
    out, i = [], 0
    for on in sorted(onset_times or []):
        while i < len(pts) and pts[i][0] <= on:
            i += 1
        if i and on - pts[i - 1][0] <= max_back_sec:
            out.append(pts[i - 1][1])
    return out


def onset_stats(values):
    if not values:
        return {"count": 0}
    return {"count": len(values), "median": round(median(values), 3), "min": round(min(values), 3),
            "max": round(max(values), 3)}


# =============================================
# DB
# =============================================
def ladder_compares(plc_id, device, depth=2, query=None):
    """알람을 켜는 출력(OUT/SET)의 조건에서 비교 조건 — depth 단계까지 내부 릴레이(M/L/B/F)를 따라간다
       → [{device, op, const, via, rule}] (rule 은 rule_from_compare 결과, 한계로 못 쓰면 None)"""
    if query is None:
        from app.core.db_query import execute_query as query
    seen, frontier, out = set(), [(str(device).upper(), None)], []
    for _ in range(depth):
        nxt = []
        for dev, via in frontier:
            if dev in seen:
                continue
            seen.add(dev)
            rows = query("""
                SELECT n.node_type, n.device, n.compare_op, n.const_value
                FROM ez_bot_mes.bot_adm_plc_condition_node n
                JOIN ez_bot_mes.bot_adm_plc_device_output o ON o.id = n.output_id
                WHERE o.plc_id = :p AND o.device = :d AND o.control_type IN ('OUT', 'SET')
            """, {"p": int(plc_id), "d": dev})
            for r in rows:
                if r["node_type"] == "COMPARE":
                    out.append({"device": str(r["device"] or "").upper(), "op": r["compare_op"], "const": r["const_value"],
                                "via": via, "rule": rule_from_compare(r["device"], r["compare_op"], r["const_value"])})
                elif r["node_type"] in ("CONTACT", "NOT_CONTACT") and re.match(r"^(M|L|B|F)[0-9A-F]+$", str(r["device"] or "").upper()):
                    nxt.append((str(r["device"]).upper(), via or str(r["device"]).upper()))
        frontier = nxt
    return out


def comments_of(plc_id, query=None):
    if query is None:
        from app.core.db_query import execute_query as query
    rows = query("SELECT device, comment FROM ez_bot_mes.bot_adm_plc_device_comment WHERE plc_id = :p", {"p": int(plc_id)})
    return {str(r["device"]).upper(): r.get("comment") for r in rows}


def load_rules(plc_code, query=None):
    if query is None:
        from app.core.db_query import execute_query as query
    rows = query("""SELECT * FROM ez_bot_mes.bot_adm_alarm_rule
                    WHERE plc_code = :p AND alarm_tag IS NOT NULL AND status <> 'OFF' ORDER BY id""", {"p": plc_code})
    return {str(r["alarm_tag"]).upper(): r for r in rows}


def _num(v):
    if v is None or str(v).strip() == "":
        return None
    return float(v)


def _int(v):
    if v is None or str(v).strip() == "":
        return None
    return int(float(v))


def save_rule(plc, device, body, user, query=None, execute=None):
    """규칙 저장(있으면 고침) — plc_code + alarm_tag 로 찾는다. → id
       확정(CONFIRMED)은 감시 값과 한계(또는 설정값 태그)가 있어야 한다."""
    if query is None:
        from app.core.db_query import execute_query as query
    if execute is None:
        from sqlalchemy import text
        from app.core.db_query import engine

        def execute(sql, params):
            with engine.begin() as c:
                r = c.execute(text(sql), params)
                return r.lastrowid
    d = str(device or "").upper()
    rt = str(body.get("rule_type") or "").upper()
    status = str(body.get("status") or "DRAFT").upper()
    if rt not in RULE_TYPES:
        raise ValueError("규칙 종류는 UPPER / LOWER / DEV_HIGH / DEV_LOW 중 하나입니다.")
    if status not in ("DRAFT", "CONFIRMED", "OFF"):
        raise ValueError("상태는 DRAFT / CONFIRMED / OFF 중 하나입니다.")
    pv = str(body.get("pv_tag") or "").strip().upper() or None
    sp = str(body.get("sp_tag") or "").strip().upper() or None
    limit, dev = _num(body.get("limit_value")), _num(body.get("dev_limit"))
    if status == "CONFIRMED":
        if not pv:
            raise ValueError("확정하려면 감시 값(주소)이 필요합니다.")
        if rt in ("UPPER", "LOWER") and limit is None:
            raise ValueError("확정하려면 한계값이 필요합니다.")
        if rt in ("DEV_HIGH", "DEV_LOW") and (not sp or dev is None):
            raise ValueError("확정하려면 설정값 주소와 허용 편차가 필요합니다.")
    fac = query("""SELECT f.fac_code FROM ez_bot_mes.bot_adm_plc_facility f
                   WHERE f.plc_id = :p AND f.use_yn = 'Y' ORDER BY f.sort_order LIMIT 1""", {"p": int(plc["id"])})
    if not fac:
        raise ValueError("이 PLC에 연결된 설비가 없습니다.")
    params = {
        "fac": fac[0]["fac_code"], "plc": plc["plc_code"], "tag": d,
        "nm": str(body.get("alarm_nm") or f"{plc['plc_code']} {d}")[:200],
        "rt": rt, "pv": pv, "sp": sp, "lim": limit, "dev": dev,
        "unit": (str(body.get("unit") or "").strip() or None), "hold": _int(body.get("hold_sec")),
        "lead": _int(body.get("lead_min")), "st": status, "src": str(body.get("source") or "MANUAL")[:20],
        "note": (str(body.get("note") or "").strip()[:1000] or None), "u": user,
    }
    cur = query("SELECT id FROM ez_bot_mes.bot_adm_alarm_rule WHERE plc_code = :plc AND alarm_tag = :tag",
                {"plc": plc["plc_code"], "tag": d})
    if cur:
        params["id"] = cur[0]["id"]
        execute("""UPDATE ez_bot_mes.bot_adm_alarm_rule SET alarm_nm = :nm, rule_type = :rt, pv_tag = :pv, sp_tag = :sp,
                     limit_value = :lim, dev_limit = :dev, unit = :unit, hold_sec = :hold, lead_min = :lead,
                     status = :st, source = :src, note = :note, updated_by = :u
                   WHERE id = :id""", params)
        rid = cur[0]["id"]
    else:
        rid = execute("""INSERT INTO ez_bot_mes.bot_adm_alarm_rule
                           (fac_code, plc_code, alarm_nm, rule_type, pv_tag, sp_tag, alarm_tag, limit_value, dev_limit, unit,
                            hold_sec, lead_min, status, source, note, updated_by)
                         VALUES (:fac, :plc, :nm, :rt, :pv, :sp, :tag, :lim, :dev, :unit, :hold, :lead, :st, :src, :note, :u)""",
                      params)
    from app.core import alarm_forecast
    alarm_forecast.invalidate_trend()
    return rid


# =============================================
# 수집기 — 목록 · 추천 · 미리보기
# =============================================
async def _plc_ctx(plc):
    from app.core.bigdata_status import _client, _tags
    client = _client()
    info = await client.find_plc(plc["plc_code"])
    if not info:
        await client.aclose()
        raise ValueError("수집기에 등록되지 않은 PLC입니다.")
    tags = {str(t.get("address") or "").upper(): t for t in await _tags(client, info["equipId"])}
    return client, info, tags


async def list_alarms(plc):
    """알람 예상 규칙 화면 왼쪽 목록 — 이 PLC의 알람 신호(수집 중) + 저장된 규칙"""
    import asyncio
    client, info, tags = await _plc_ctx(plc)
    try:
        table = await sm.table_for(plc["id"])
        rules = await asyncio.to_thread(load_rules, plc["plc_code"])
        from app.core.ladder_eval import name_of
        items = []
        for d, v in table.items():
            if sm.confident(v) != sm.FAULT or d not in tags:
                continue
            r = rules.get(d)
            items.append({"device": d, "comment": v.get("comment"), "label": name_of(d, v.get("comment")),
                          "storeMode": tags[d].get("storeMode"),
                          "rule": None if not r else {k: r.get(k) for k in (
                              "id", "rule_type", "pv_tag", "sp_tag", "limit_value", "dev_limit", "unit", "hold_sec",
                              "lead_min", "status", "source", "note", "updated_at", "updated_by")}})
        items.sort(key=lambda it: (it["rule"] is None, it["device"][:1], len(it["device"]), it["device"]))
        return {"items": items, "ruleCount": sum(1 for it in items if it["rule"])}
    finally:
        await client.aclose()


async def suggest(plc, device):
    """→ {alarm, ladder:[...], similar:[{pv_tag, comment, dataType, score}], direction}"""
    import asyncio
    from app.core.ladder_eval import name_of
    d = str(device).upper()
    client, info, tags = await _plc_ctx(plc)
    try:
        comments = await asyncio.to_thread(comments_of, plc["id"])
        alarm_comment = comments.get(d) or tags.get(d, {}).get("name")
        ladder = await asyncio.to_thread(ladder_compares, plc["id"], d)
        for c in ladder:
            c["collected"] = c["device"] in tags
            c["comment"] = comments.get(c["device"])
        analog = [(a, t) for a, t in tags.items()
                  if str(t.get("dataType") or "").upper() not in ("BOOL", "BIT", "ALARM") and _WORD_DEV.match(a)]
        scored = []
        for a, t in analog:
            name = comments.get(a) or t.get("description") or t.get("name")
            s = name_score(alarm_comment, name)
            if s >= 1:
                scored.append({"pv_tag": a, "comment": name, "label": name_of(a, comments.get(a)), "dataType": t.get("dataType"),
                               "unit": t.get("unit"), "score": s})
        scored.sort(key=lambda x: (-x["score"], len(x["pv_tag"]), x["pv_tag"]))
        return {"alarm": {"device": d, "comment": alarm_comment, "label": name_of(d, alarm_comment),
                          "storeMode": tags.get(d, {}).get("storeMode")},
                "direction": direction_hint(alarm_comment), "ladder": ladder, "similar": scored[:8],
                "analogCount": len(analog)}
    finally:
        await client.aclose()


async def preview(plc, device, pv_tag, rule=None, *, now=None):
    """감시 값 하나를 고르면 — 최근 24시간 추세(차트용) + 지난 7일 알람 발생 때 값 + (규칙이 있으면) 지금 판정
       → {series:[(t, v)], onsets24h:[t], onsetStats, current, evaluation}"""
    from app.core import alarm_risk
    from app.core.alarm_forecast import onsets as onset_times_of
    d, pv = str(device).upper(), str(pv_tag or "").upper()
    if not _WORD_DEV.match(pv):
        raise ValueError("감시 값은 D·R·W 같은 워드 주소여야 합니다.")
    client, info, tags = await _plc_ctx(plc)
    try:
        now = now or time.time()
        eq = info["equipId"]
        trend = (await client.history(eq, [pv], "-24h", "now", "5m")).get("series") or {}
        series = next(iter(trend.values()), {}).get("points") or []
        week = (await client.history(eq, [pv], "-7d", "now", "1m")).get("series") or {}
        pv_week = next(iter(week.values()), {}).get("points") or []
        try:
            al = (await client.history(eq, [d], "-7d", "now")).get("series") or {}
            s = next(iter(al.values()), {})
            times, _ = onset_times_of(s.get("points"), s.get("storeMode") or tags.get(d, {}).get("storeMode"))
        except Exception as e:
            print(f"[ALARM_PAIR] 알람 이력을 읽지 못함 {d}: {e}")
            times = []
        stats = onset_stats(onset_values(pv_week, times))
        cur = (await client.values(eq, [pv])).get("values") or {}
        row = next(iter(cur.values()), None)
        current = None if not row or row.get("value") is None else row.get("value")
        evaluation = None
        if rule and str(rule.get("rule_type") or "").upper() in RULE_TYPES:
            r = {**rule, "status": "CONFIRMED", "pv_tag": pv}
            for k in ("limit_value", "dev_limit"):
                r[k] = _num(r.get(k))
            for k in ("lead_min", "hold_sec"):
                r[k] = _int(r.get(k))
            look = int(alarm_risk.param(r, "lookback_min")) + 5
            tags_need = [pv] + ([str(r["sp_tag"]).upper()] if r.get("sp_tag") else [])
            h = (await client.history(eq, tags_need, f"-{look}m", "now")).get("series") or {}
            pts = {str(a).upper(): s.get("points") or [] for a, s in h.items()}
            evaluation = alarm_risk.evaluate(r, now, pv_points=pts.get(pv, []),
                                             sp_points=pts.get(str(r.get("sp_tag") or "").upper()))
        return {"pvTag": pv, "series": series, "onsets24h": [t for t in times if t >= now - 86400],
                "onsetCount7d": len(times), "onsetStats": stats, "current": current, "evaluation": evaluation}
    finally:
        await client.aclose()
