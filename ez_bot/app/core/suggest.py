"""
suggest.py
===========
챗봇 입력 자동완성 (2026-12-08 사용자 요청 — "소 입력하면 소로 시작하는거 쭈욱 나오게")

  입력한 글자로 **시작하는** 후보를 모아 돌려준다 (띄어쓰기·대소문자 무시).
  후보 (보이는 순서):
    항목    bot_mst_pattern_range.item        이 설비의 온도·CP·속도 항목 (소입1존, 소려속도 …)
    알람    bot_prc_alarm.alarm_nm (최근 30일) + bot_adm_alarm_policy.alarm_name   이 설비
    LOT     bot_prc_work.lot_no               이 설비 최근 LOT (입력이 2글자 이상일 때만 — 수가 많아서)
    FAQ     bot_adm_faq.question
    매뉴얼  uploaded_files.filename (확장자 뺀 이름)
    질문    bot_adm_chat_log.question         예전에 한 질문 (짧은 것만)
    주소    bot_adm_plc_device_comment        이 설비 PLC 의 주소·코멘트 — 주소로 시작하거나 이름에 들어 있으면
                                              {kind:'주소', text:주소, device, name, plc} (위젯: 왼쪽 주소 · 오른쪽 이름)
                                              이름은 1글자면 그 글자로 시작, 2글자부터는 들어 있기만 해도 (2026-12-08 사용자 요청)
  LOT 를 뺀 목록은 설비마다 CACHE_SEC 동안 메모리에 둔다.
"""
from __future__ import annotations

import re
import time

SCHEMA = "ez_bot_mes"
CACHE_SEC = 60
MAX_QUESTION_LEN = 40
KIND_ORDER = ("항목", "알람", "LOT", "FAQ", "매뉴얼", "질문")
DEFAULT_LIMIT = 50
DEVICE_LIMIT = 30

_ADDR_ONLY = re.compile(r"^[A-Za-z]{1,3}[0-9A-Fa-f]{1,8}(\.[0-9A-Fa-f])?$")
_cache = {}     # fac_code → (만든 시각, [(text, kind)])
_dev_cache = {} # fac_code → (만든 시각, [(plc_code, device, comment)])


def norm(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def _q(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def load_candidates(fac_code, query=None):
    """LOT 를 뺀 후보 [(text, kind)]"""
    q = query or _q
    f = {"f": str(fac_code or "")}
    out = []
    out += [(r["item"], "항목") for r in q(f"""SELECT item FROM {SCHEMA}.bot_mst_pattern_range
                                             WHERE fac_code = :f AND use_yn = 'Y' ORDER BY sort_order, id""", f)]
    out += [(r["n"], "알람") for r in q(f"""SELECT DISTINCT alarm_nm AS n FROM {SCHEMA}.bot_prc_alarm
                                          WHERE fac_code = :f AND use_yn = 'Y' AND alarm_nm IS NOT NULL
                                            AND alarm_dt >= NOW() - INTERVAL 30 DAY""", f)]
    out += [(r["n"], "알람") for r in q(f"""SELECT DISTINCT alarm_name AS n FROM {SCHEMA}.bot_adm_alarm_policy
                                          WHERE fac_code = :f AND alarm_name IS NOT NULL""", f)]
    out += [(r["question"], "FAQ") for r in q(f"SELECT question FROM {SCHEMA}.bot_adm_faq WHERE use_yn = 'Y'")]
    for r in q(f"SELECT filename FROM {SCHEMA}.uploaded_files WHERE status = 'completed'"):
        name = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(r.get("filename") or ""))
        if name:
            out.append((name, "매뉴얼"))
    out += [(r["question"], "질문") for r in q(f"""SELECT question, MAX(id) m FROM {SCHEMA}.bot_adm_chat_log
                                                 WHERE question IS NOT NULL AND CHAR_LENGTH(question) <= {MAX_QUESTION_LEN}
                                                 GROUP BY question ORDER BY m DESC LIMIT 1000""")]
    # 이름 없이 주소만 적힌 알람(예: 'M607')은 뺀다 — 주소 줄(왼쪽 주소·오른쪽 이름)로 나온다
    return [(str(t).strip(), k) for t, k in out
            if str(t or "").strip() and not (k == "알람" and _ADDR_ONLY.match(str(t).strip()))]


def candidates(fac_code, query=None, now=None):
    now = now or time.time()
    hit = _cache.get(fac_code)
    if query is None and hit and now - hit[0] < CACHE_SEC:
        return hit[1]
    rows = load_candidates(fac_code, query)
    if query is None:
        _cache[fac_code] = (now, rows)
    return rows


def lot_candidates(fac_code, prefix, query=None, limit=DEFAULT_LIMIT):
    if len(norm(prefix)) < 2:
        return []
    rows = (query or _q)(f"""SELECT lot_no FROM {SCHEMA}.bot_prc_work
                             WHERE fac_code = :f AND use_yn = 'Y' AND lot_no LIKE :p
                             ORDER BY work_strt DESC LIMIT :n""",
                         {"f": str(fac_code or ""), "p": str(prefix).strip() + "%", "n": int(limit)})
    return [(r["lot_no"], "LOT") for r in rows if r.get("lot_no")]


def match(cands, prefix, limit=DEFAULT_LIMIT):
    """prefix 로 시작하는 후보 → [{text, kind}] (같은 글은 한 번, 종류 순서 → 짧은 순 → 가나다)"""
    p = norm(prefix)
    if not p:
        return []
    seen, hits = set(), []
    for text, kind in cands:
        n = norm(text)
        if not n.startswith(p) or n == p or text in seen:
            continue
        seen.add(text)
        hits.append((KIND_ORDER.index(kind) if kind in KIND_ORDER else len(KIND_ORDER), len(text), text, kind))
    hits.sort()
    return [{"text": t, "kind": k} for _, _, t, k in hits[:int(limit)]]


def suggest(fac_code, prefix, limit=DEFAULT_LIMIT, query=None, plc_code=None):
    """항목·알람·LOT 다음에 주소, 그 뒤 FAQ·매뉴얼·질문"""
    if not norm(prefix):
        return []
    words = match(candidates(fac_code, query) + lot_candidates(fac_code, prefix, query, limit), prefix, limit)
    devs = match_devices(devices(fac_code, query), prefix, plc_code, min(DEVICE_LIMIT, limit))
    head = [w for w in words if w["kind"] in ("항목", "알람", "LOT")]
    tail = [w for w in words if w["kind"] not in ("항목", "알람", "LOT")]
    return (head + devs + tail)[:int(limit)]


# =============================================
# PLC 주소·이름 (2026-12-08) — "주소나 이름으로 검색해도 나오게, 왼쪽 주소 오른쪽 이름"
# =============================================
def load_devices(fac_code, query=None):
    rows = (query or _q)(f"""
        SELECT p.plc_code, c.device, c.comment
        FROM {SCHEMA}.bot_adm_plc_device_comment c
        JOIN {SCHEMA}.bot_adm_plc p ON p.id = c.plc_id AND p.use_yn = 'Y'
        JOIN {SCHEMA}.bot_adm_plc_facility pf ON pf.plc_id = p.id AND pf.use_yn = 'Y' AND pf.fac_code = :f
        JOIN {SCHEMA}.bot_mst_facility mf ON mf.fac_code = pf.fac_code AND mf.use_yn = 'Y'
        WHERE c.comment IS NOT NULL AND c.comment <> ''""", {"f": str(fac_code or "")})
    return [(r["plc_code"], str(r["device"]).upper(), str(r["comment"]).strip()) for r in rows if r.get("device")]


def devices(fac_code, query=None, now=None):
    now = now or time.time()
    hit = _dev_cache.get(fac_code)
    if query is None and hit and now - hit[0] < CACHE_SEC:
        return hit[1]
    rows = load_devices(fac_code, query)
    if query is None:
        _dev_cache[fac_code] = (now, rows)
    return rows


def _dev_key(device):
    m = re.match(r"^([A-Z]+)(.*)$", device)
    head, rest = (m.group(1), m.group(2)) if m else ("", device)
    return (head, len(rest), rest)


def match_devices(rows, prefix, plc_code=None, limit=DEVICE_LIMIT):
    """주소가 prefix 로 시작(대소문자 무시) → 먼저, 이름이 맞는 것 → 뒤. [{kind:'주소', text, device, name, plc}]"""
    p = norm(prefix)
    if not p:
        return []
    by_addr, by_name = [], []
    for plc, dev, name in rows:
        if plc_code and plc != plc_code:
            continue
        n = norm(name)
        if dev.lower().startswith(p):
            by_addr.append((_dev_key(dev), plc, dev, name))
        elif (n.startswith(p) if len(p) < 2 else p in n):
            by_name.append((0 if n.startswith(p) else 1, len(name), _dev_key(dev), plc, dev, name))
    by_addr.sort()
    by_name.sort()
    out = [(plc, dev, name) for _, plc, dev, name in by_addr] + [(plc, dev, name) for *_, plc, dev, name in by_name]
    return [{"kind": "주소", "text": dev, "device": dev, "name": name, "plc": plc} for plc, dev, name in out[:int(limit)]]
