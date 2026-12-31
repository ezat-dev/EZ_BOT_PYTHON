"""
plc_part_manual.py — 래더+I/O도면 진단 답변에 "부품매뉴얼의 조치 내용"을 붙인다 (2026-12-15 사용자 요청)

  · 대상: 진단에서 출력을 막고 있는(이상) X/Y 주소 — [I/O] 칸에 [막음]으로 나오는 주소
  · 우선 부품 종류 2개만: 차단기, 온도조절계 (PART_CATEGORIES — 늘릴 때 여기에 추가)
  · 어느 매뉴얼인지 (추측하지 않는다 — 못 찾으면 아무것도 붙이지 않는다)
      ① 그 주소가 나오는 I/O도면 쪽에 부품매뉴얼 모델명이 있으면 그 매뉴얼 (주소가 적은 쪽 = 배선도 먼저)
      ② 없으면 주소 코멘트의 부품 종류 낱말(차단기·온도조절계 …) + 그 종류 매뉴얼 중 이 PLC 도면에 모델명이 나오는 것
      모델명 = 파일 이름 "분류_모델명_종류.pdf" 의 모델명 (형식이 아니면 product_name — 매뉴얼 관리에서 이름 변경 가능)
  · 매뉴얼에서 조치(고장·원인·점검·Troubleshooting) 부분을 낱말 점수로 고르고, LLM이 "이 증상의 조치가 있는지" 판정해
    있으면 조치 줄(쪽 표시)만, 없으면 아무것도 붙이지 않는다 — 조치 없는 매뉴얼 참조는 의미가 없다(사용자 요청).
  · 판정 결과는 bot_adm_part_manual_action 에 저장 (없음도 저장 — 같은 증상으로 LLM을 다시 부르지 않는다)
⚠️ 읽기 전용(PLC·매뉴얼). 실패해도 진단 답변은 그대로 나가야 한다 — 호출하는 쪽에서 예외를 삼킨다.
"""
import hashlib
import re
import time

from app.core.ladder_eval import name_of

DOC_TYPE = "부품매뉴얼"
TABLE = "ez_bot_mes.bot_adm_part_manual_action"

# 부품 종류(uploaded_files.category) → 주소 코멘트에서 그 종류로 보는 낱말
PART_CATEGORIES = {
    "차단기": ["차단기", "브레이커", "BREAKER", "MCCB", "ELCB", "ELB", "NFB", "CIRCUIT PROTECTOR"],
    "온도조절계": ["온도조절", "온도 조절", "온조", "온도컨트롤", "온도 컨트롤", "TEMP CONTROL", "TEMP. CONTROL",
                 "TEMPERATURE CONTROL", "TIC"],
}

MAX_DEVICES = 2           # 매뉴얼 조치를 찾는 주소 수 (LLM 호출 상한과 같다)
MAX_PASSAGES = 4          # LLM에 주는 매뉴얼 조각 수
MAX_PASSAGE_LEN = 900
MIN_SCORE = 3             # 조치 조각으로 볼 최소 점수
MAX_ACTION_LINES = 3
CACHE_SEC = 300

# 조치 내용 낱말 (점수 2) / 증상 낱말 (점수 1) / 보증·안전 머리말 (감점)
_ACTION_RE = re.compile(r"troubleshoot|possible cause|probable cause|corrective|remed(y|ies)|failure symptom|"
                        r"error message|how to correct|what to do|how to do it|procedure\s*#|make sure|"
                        r"check the|replace the|verify|"
                        r"조치|대책|처치|원인|고장\s*진단|이상\s*시|점검\s*방법|해결\s*방법|"
                        r"확인하십시오|확인해\s*주십시오|교체하십시오|점검하십시오", re.I)
_SYMPTOM_RE = re.compile(r"\berror\b|\bfail|\balarm\b|\btrip|\bfault|\bcheck\b|\breplace|에러|오류|이상|고장|"
                         r"경보|알람|트립|단선|점검|교체", re.I)
_BOILER_RE = re.compile(r"warrant|copyright|trademark|customer support|보증\s*기간|무상|유상|저작권|"
                        r"안전상의\s*주의|사용상의\s*주의", re.I)
# 목차·개요 쪽 (조치 낱말은 있지만 실제 절차가 아니다) — 점수를 깎는다
_TOC_RE = re.compile(r"see page|what.s in this section|\bTOPIC\b|table of contents|\.{5,}|목\s*차", re.I)
# 한국어 코멘트 낱말 → 영어 매뉴얼에서도 찾을 낱말
_KO_EN = {"알람": "ALARM", "경보": "ALARM", "출력": "OUTPUT", "입력": "INPUT", "전원": "POWER", "통신": "COMMUNICATION",
          "단선": "BURNOUT", "트립": "TRIP", "과전류": "OVERCURRENT", "누전": "LEAKAGE", "센서": "SENSOR",
          "표시": "DISPLAY", "온도": "TEMPERATURE"}
# LLM이 줄 앞에 붙이는 머리말 ("조치 내용 —", "XE0B0 신호 켜져 있음 —") / 증상과 무관한 일반 문구
_LABEL_RE = re.compile(r"^(조치\s*(내용|방법)?|점검|원인)\s*[:：—\-]\s*|^[XY][0-9A-Z]{1,6}[^—]{0,40}—\s*")
_GENERIC_RE = re.compile(r"전문가에게|숙련된|자격\s*있는|감전\s*주의|안전에\s*유의")
_ABSENT_RE = re.compile(r"없음|없습니다|않음|않습니다|않았|명시되|나열되|포함되어 있지|알 수 없")
_PAGE_TAG_RE = re.compile(r"\((?:p\.?|P\.?)\s*(\d+)\)|\((\d+)\s*쪽\)")

SYSTEM_PROMPT = ("당신은 설비 보전 담당자를 돕는 도우미입니다. 주어진 매뉴얼 발췌 안의 내용만 근거로, "
                 "지시한 형식 그대로 짧게 답합니다. 인사말·마크다운 제목·추측은 쓰지 않습니다.")

_cache = {}


def _cached(key, fn):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SEC:
        return hit[1]
    val = fn()
    _cache[key] = (time.monotonic(), val)
    return val


def clear_cache():
    _cache.clear()


def _log(msg):
    print(f"[PLC_PART_MANUAL] {msg}")


# =============================================
# 모델명
# =============================================
def _compact(s):
    return re.sub(r"[\s\-]", "", str(s or "").upper())


def model_of(row):
    """부품매뉴얼 행 → 모델명(대문자, 공백·하이픈 없음) | None
       파일 이름 "분류_모델명_종류.pdf" 의 모델명 → 그 형식이 아니면 product_name(모델명처럼 생긴 것만)
       → 파일 이름에서 처음 나오는 "영문+숫자" 토큰 (UDC3500, UDC 3500 …)"""
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", str(row.get("filename") or ""))
    segs = [s.strip() for s in stem.split("_") if s.strip()]
    if len(segs) >= 2 and row.get("category") and segs[0] == row["category"]:
        m = _compact(segs[1])
        if m:
            return m
    # product_name 은 화면에서 "제품명/설명" 칸이라 설명 글일 수 있다 — 파일 이름 형식이 아닐 때만, 모델명처럼 생긴 것만
    pn = str(row.get("product_name") or "").strip()
    if pn and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 \-/.]{1,40}", pn) and re.search(r"\d", pn):
        return _compact(pn)
    hit = re.search(r"[A-Za-z]{2,}[\s\-]?\d[A-Za-z0-9\-]*", stem)
    return _compact(hit.group(0)) if hit else None


def models_of(model):
    """모델명 칸에 여러 모델을 쉼표로 적은 경우 → 낱개 목록. "UT100,130" → ["UT100", "UT130"]
       (뒤쪽이 숫자만이면 앞 모델의 영문 머리를 붙인다)"""
    parts = [p for p in re.split(r"[,，]", str(model or "")) if p]
    out, head = [], ""
    for p in parts:
        m = re.match(r"^([A-Z]+)", p)
        if m:
            head = m.group(1)
        elif head and re.match(r"^\d", p):
            p = head + p
        out.append(p)
    return out


def model_in_text(model, text):
    """도면 글에 모델명이 나오는가 — '앞이 영숫자가 아닌' 자리에서 시작하는지 본다
       (ABS → "ABS203C/250A" 은 맞고 "ENABS" 는 아니다, "6 UT130-RN" 은 UT130 으로 맞다)"""
    # 모델 글자 사이에 공백·하이픈이 끼어도 맞게 ("UDC3500" ↔ "UDC 3500"), 앞은 영숫자가 아니어야 한다
    pats = [re.compile(r"(?<![A-Z0-9])" + r"[\s\-]?".join(re.escape(ch) for ch in m)) for m in models_of(model) if m]
    if not pats:
        return False
    up = str(text or "").upper()
    return any(p.search(line) for line in up.split("\n") for p in pats)


def category_of_comment(comment):
    up = str(comment or "").upper()
    for cat, words in PART_CATEGORIES.items():
        if any(w.upper() in up for w in words):
            return cat
    return None


# =============================================
# 읽기 (DB · rag_collection)
# =============================================
def _q(query):
    if query is not None:
        return query
    from app.core.db_query import execute_query
    return execute_query


def manuals_for(fac_codes, query=None):
    """이 PLC 설비에서 쓸 수 있는 부품매뉴얼(차단기·온도조절계) [{id, filename, category, model}]
       설비 전용(FACILITY) 파일은 그 설비에 매핑된 것만"""
    def load():
        from app.core.plc_ladder_db import _in_clause
        q = _q(query)
        cin, cp = _in_clause("c", list(PART_CATEGORIES))
        rows = q("SELECT id, filename, category, product_name, scope_type FROM uploaded_files "
                 f"WHERE doc_type = :t AND status = 'completed' AND category IN {cin}", {"t": DOC_TYPE, **cp}) or []
        fac_ids = [int(r["id"]) for r in rows if r.get("scope_type") == "FACILITY"]
        mapped = set()
        if fac_ids and fac_codes:
            iin, ip = _in_clause("i", fac_ids)
            fin, fp = _in_clause("f", list(fac_codes))
            m = q(f"SELECT file_id FROM ez_bot_mes.bot_adm_file_facility WHERE file_id IN {iin} AND fac_code IN {fin}",
                  {**ip, **fp}) or []
            mapped = {int(r["file_id"]) for r in m}
        out = []
        for r in rows:
            if r.get("scope_type") == "FACILITY" and int(r["id"]) not in mapped:
                continue
            model = model_of(r)
            if model:
                out.append({"id": int(r["id"]), "filename": r.get("filename") or "", "category": r.get("category"),
                            "model": model})
        return out
    return load() if query is not None else _cached(("manuals", tuple(sorted(fac_codes or []))), load)


def fac_codes_for_plc(plc_id, query=None):
    rows = _q(query)("SELECT fac_code FROM ez_bot_mes.bot_adm_plc_facility WHERE plc_id = :p", {"p": plc_id}) or []
    return [r["fac_code"] for r in rows if r.get("fac_code")]


def _manual_chunks(file_id):
    """[(글, 쪽 0부터)] — 학습 때 rag_collection 에 넣은 그 매뉴얼 조각"""
    def load():
        from app.core.rag import get_chroma_client
        col = get_chroma_client().get_collection("rag_collection")
        r = col.get(where={"file_id": str(file_id)}, include=["documents", "metadatas"])
        return [(d or "", (m or {}).get("page")) for d, m in zip(r.get("documents") or [], r.get("metadatas") or [])]
    return _cached(("chunks", int(file_id)), load)


# =============================================
# 매뉴얼 고르기
# =============================================
def _pages(chunks):
    """I/O도면 조각 [(글, 쪽, file_id)] → [(file_id, 쪽, 글, 주소 집합)]"""
    by = {}
    for text, page, fid in chunks:
        by.setdefault((fid, page), []).append(text or "")
    out = []
    for (fid, page), ts in by.items():
        t = "\n".join(ts)
        from app.core.plc_io_doc import line_keys
        addrs = set().union(*[line_keys(ln) for ln in t.split("\n")]) if t else set()
        out.append((fid, page, t, addrs))
    return out


def _dev_key(dev):
    m = re.match(r"^([XY])([0-9A-F]+)$", str(dev or "").upper())
    return (m.group(1), int(m.group(2), 16)) if m else None


def pick_manuals(device, comment, pages, manuals, file_names=None):
    """→ {"manuals": [...], "how": 설명} | None
       ① 주소가 나오는 도면 쪽에 모델명 ② 코멘트의 부품 종류 + 이 PLC 도면에 모델명이 나오는 그 종류 매뉴얼"""
    if not manuals:
        return None
    key = _dev_key(device)
    if key:
        for fid, page, text, addrs in sorted((p for p in pages if key in p[3]), key=lambda p: len(p[3])):
            hit = [m for m in manuals if model_in_text(m["model"], text)]
            if hit:
                where = " ".join(x for x in ((file_names or {}).get(fid, ""),
                                             f"{int(page) + 1}쪽" if page is not None else "") if x)
                return {"manuals": hit, "how": f"도면 {where}에 {', '.join(sorted({m['model'] for m in hit}))}"}
    cat = category_of_comment(comment)
    if cat:
        all_text = "\n".join(p[2] for p in pages)
        hit = [m for m in manuals if m["category"] == cat and model_in_text(m["model"], all_text)]
        if hit:
            return {"manuals": hit, "how": f"코멘트의 '{cat}' + 이 PLC 도면에 있는 {', '.join(sorted({m['model'] for m in hit}))}"}
    return None


def _score(text, words):
    """조치 낱말이 하나도 없으면 0 (설정표·사양표에 'alarm'이 많이 나와도 조치 조각이 아니다).
       같은 낱말이 여러 번 나와도 한 번만 센다"""
    if _BOILER_RE.search(text):
        return 0
    actions = {m.group(0).lower() for m in _ACTION_RE.finditer(text)}
    if not actions:
        return 0
    symptoms = {m.group(0).lower() for m in _SYMPTOM_RE.finditer(text)}
    up = text.upper()
    s = 3 * len(actions) + min(3, len(symptoms)) + 2 * sum(1 for w in words if w and w.upper() in up)
    return max(0, s - 6) if _TOC_RE.search(text) else s


def symptom_words(comment):
    """코멘트에서 매뉴얼 조각 점수에 쓸 낱말 (2글자 이상, 주소·숫자만인 것 제외)"""
    words = re.findall(r"[A-Za-z]{3,}|[가-힣]{2,}", str(comment or ""))
    words = [w for w in words if not re.fullmatch(r"[XYMDL][0-9A-F]+", w.upper())]
    words += [en for ko, en in _KO_EN.items() if ko in str(comment or "")]
    return list(dict.fromkeys(words))[:8]


def action_passages(chunks_by_file, words, file_names=None):
    """{file_id: [(글, 쪽 0부터)]} → 조치 조각 [{"file", "fileId", "page"(1부터), "text"}] 점수 높은 순"""
    scored = []
    for fid, chunks in chunks_by_file.items():
        for text, page in chunks:
            t = re.sub(r"[ \t]+", " ", text or "").strip()
            s = _score(t, words)
            if s >= MIN_SCORE:
                scored.append((s, fid, page, t))
    scored.sort(key=lambda x: -x[0])
    out = []
    for s, fid, page, t in scored[:MAX_PASSAGES]:
        out.append({"fileId": fid, "file": (file_names or {}).get(fid, ""),
                    "page": None if page is None else int(page) + 1,
                    "text": t if len(t) <= MAX_PASSAGE_LEN else t[:MAX_PASSAGE_LEN] + "…"})
    return out


# =============================================
# 조치 판정 (LLM) + 저장
# =============================================
def symptom_text(device, comment, need):
    st = "ON되어 있어야 하는데 OFF되어 있음" if need == "on" else "OFF되어 있어야 하는데 ON되어 있음" if need == "off" else "이상"
    return f"{name_of(device, comment)} — {st}"


def cache_key(file_ids, symptom):
    raw = ",".join(str(i) for i in sorted(file_ids)) + "|" + symptom
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def build_prompt(symptom, passages):
    blocks = []
    for i, p in enumerate(passages, 1):
        where = f"{p['file']} {p['page']}쪽" if p.get("page") else p["file"]
        blocks.append(f"[발췌 {i} — {where}]\n{p['text']}")
    return ("설비 PLC 진단에서 아래 신호가 이상입니다.\n"
            f"증상: {symptom}\n\n"
            "아래는 이 부품의 매뉴얼에서 뽑은 부분입니다.\n\n" + "\n\n".join(blocks) + "\n\n"
            "할 일: 위 발췌에 이 증상과 관련된 조치(원인 확인·점검·해결 방법)가 적혀 있으면, "
            f"발췌 내용만 근거로 최대 {MAX_ACTION_LINES}줄을 한국어로 쓰세요.\n"
            "형식: 줄마다 '- 조치 내용 (N쪽)' — N은 그 내용이 있는 발췌의 쪽 번호.\n"
            "현장에서 바로 할 수 있는 구체적인 점검·조치(무엇을 확인하고 어떻게 고치는지)만 쓰고, "
            "'표를 참조하라'·'내용이 없다' 같은 줄은 쓰지 마세요.\n"
            "관련 조치가 없거나 목차·보증·사양·설치 설명뿐이면 '없음' 한 단어만 쓰세요. 발췌에 없는 내용은 쓰지 마세요.")


def validate_actions(text, passages):
    """LLM 답 → 조치 줄 목록 (없으면 []). 쪽 표시가 발췌 쪽과 맞는 줄만 남긴다 — 지어낸 줄을 거른다"""
    s = str(text or "").strip()
    if not s or s.startswith("없음") or s in ("없습니다", "없습니다."):
        return []
    pages = {p["page"] for p in passages if p.get("page")}
    out = []
    for line in s.splitlines():
        ln = line.strip().lstrip("-•*·").strip()
        if not ln or "없음" == ln:
            continue
        m = _PAGE_TAG_RE.search(ln)
        if not m:
            continue
        pg = int(m.group(1) or m.group(2))
        if pg not in pages:
            continue
        body = _PAGE_TAG_RE.sub("", ln).strip(" -—")
        body = _LABEL_RE.sub("", body).strip(" -—:")
        if len(body) < 4 or _ABSENT_RE.search(body) or _GENERIC_RE.search(body):      # "조치가 명시되어 있지 않음" 같은 줄은 조치가 아니다
            continue
        out.append(f"{body} ({pg}쪽)")
        if len(out) >= MAX_ACTION_LINES:
            break
    return out


class ActionStore:
    def __init__(self, query=None, write=None):
        self._qf = query
        self._wf = write

    def _query(self, sql, params):
        return _q(self._qf)(sql, params)

    def _write(self, sql, params):
        if self._wf is None:
            from app.core.db_query import execute_write
            return execute_write(sql, params)
        return self._wf(sql, params)

    def get(self, key):
        rows = self._query(f"SELECT id, found, answer FROM {TABLE} WHERE cache_key = :k", {"k": key}) or []
        return rows[0] if rows else None

    def touch(self, row_id):
        try:
            self._write(f"UPDATE {TABLE} SET hit_count = hit_count + 1 WHERE id = :id", {"id": row_id})
        except Exception as e:
            _log(f"사용 횟수 기록 실패(무시): {e}")

    def save(self, key, file_ids, symptom, lines):
        try:
            self._write(f"""
                INSERT INTO {TABLE} (cache_key, file_ids, symptom, found, answer, source)
                VALUES (:k, :f, :s, :found, :a, 'LLM')
                ON DUPLICATE KEY UPDATE
                    found = IF(source = 'ADMIN', found, VALUES(found)),
                    answer = IF(source = 'ADMIN', answer, VALUES(answer)), updated_at = NOW()
            """, {"k": key, "f": ",".join(str(i) for i in sorted(file_ids))[:200], "s": symptom[:500],
                  "found": 1 if lines else 0, "a": "\n".join(lines) or None})
        except Exception as e:
            _log(f"저장 실패(이번 답변엔 영향 없음): {e}")


def _default_llm(prompt, session_id=None):
    from app.core.ollama import chat_with_ollama
    return chat_with_ollama(prompt, session_id=session_id, system_prompt=SYSTEM_PROMPT)


# =============================================
# 진단에서 부르는 곳
# =============================================
def lookup(plc_id, items, *, allow_llm=True, max_llm=MAX_DEVICES, session_id=None, query=None, store=None,
           llm=None, io_chunks=None, io_names=None, manuals=None, chunk_reader=None):
    """items: 막힌 X/Y [{device, comment, need}] → {"entries": [...], "pending": bool, "llmCalls": int}
       entries: [{device, comment, how, files, actions}] — 조치가 있는 것만
       allow_llm=False 면 저장된 판정만 쓰고, 판정이 없는 것이 있으면 pending=True (나중에 /explain 에서)"""
    out = {"entries": [], "pending": False, "llmCalls": 0}
    items = [i for i in items if _dev_key(i.get("device"))][:MAX_DEVICES]
    if not items:
        return out
    if manuals is None:
        manuals = manuals_for(fac_codes_for_plc(plc_id, query=query), query=query)
    if not manuals:
        return out
    if io_chunks is None:
        from app.core import plc_io_doc
        files = plc_io_doc.files_for_plc(plc_id, query=query)
        io_names = {str(f["id"]): f["filename"] for f in files}
        io_chunks = plc_io_doc._chunks([f["id"] for f in files]) if files else []
    pages = _pages(io_chunks)
    store = store or ActionStore(query=query)
    llm = llm or _default_llm
    chunk_reader = chunk_reader or _manual_chunks
    left = max_llm

    for it in items:
        dev, comment = str(it["device"]).upper(), it.get("comment")
        if not str(comment or "").strip():
            continue          # 무슨 신호인지(증상) 모르면 매뉴얼 조치를 고를 수 없다
        pick = pick_manuals(dev, comment, pages, manuals, io_names)
        if not pick:
            continue
        mans = pick["manuals"]
        names = {m["id"]: m["filename"] for m in mans}
        symptom = symptom_text(dev, comment, it.get("need"))
        key = cache_key(names, symptom)
        try:
            row = store.get(key)
        except Exception as e:
            _log(f"조회 실패(판정 생략): {e}")
            row = None
        if row:
            store.touch(row["id"])
            lines = [x for x in str(row.get("answer") or "").splitlines() if x.strip()] if row.get("found") else []
        else:
            passages = action_passages({m["id"]: chunk_reader(m["id"]) for m in mans}, symptom_words(comment), names)
            if not passages:
                store.save(key, names, symptom, [])      # 조치로 보이는 조각이 없다 — 다음에도 LLM을 부르지 않는다
                continue
            if not allow_llm or left <= 0:
                out["pending"] = True
                continue
            left -= 1
            out["llmCalls"] += 1
            try:
                lines = validate_actions(llm(build_prompt(symptom, passages), session_id=session_id), passages)
            except Exception as e:
                _log(f"LLM 실패(이번엔 생략, 저장 안 함): {e}")
                continue
            store.save(key, names, symptom, lines)
        if lines:
            out["entries"].append({"device": dev, "comment": comment, "how": pick["how"],
                                   "files": [m["filename"] for m in mans], "actions": lines})
    return out


def render(result):
    """[부품매뉴얼] 텍스트. 조치가 없으면 "" (붙이지 않는다)"""
    entries = (result or {}).get("entries") or []
    if not entries:
        return ""
    lines = ["[부품매뉴얼 — 조치 내용]"]
    for e in entries:
        lines.append(f"• {name_of(e['device'], e.get('comment'))} — {', '.join(e['files'])}")
        lines.extend(f"  - {a}" for a in e["actions"])
        lines.append(f"  (찾은 근거: {e['how']})")
    return "\n".join(lines)


__all__ = ["lookup", "render", "pick_manuals", "model_of", "model_in_text", "category_of_comment",
           "action_passages", "validate_actions", "build_prompt", "symptom_text", "clear_cache", "PART_CATEGORIES"]
