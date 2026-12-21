"""
plc_io_doc.py — 진단 답변에 "업로드한 I/O도면" 내용을 붙인다 (2026-12-08 사용자 요청)
  · PLC 프로그램(래더)만 있으면 래더 기준으로만 답한다(이 모듈은 아무것도 붙이지 않는다).
  · 그 PLC에 I/O도면(PLC관리 › I/O도면 관리, uploaded_files.doc_type='I/O도면', ref_id=PLC id)이 있으면
    막고 있는 X/Y 주소가 나오는 도면 줄을 찾아 "[I/O도면]" 칸으로 붙인다 — 어느 파일 몇 쪽인지 함께.
  · 주소는 숫자 값으로 맞춘다(X40 = X040 = X0040). "X040~X07F" 같은 범위 표기는 할당표라 건너뛴다.
  · 도면 글은 학습(챗봇 지식 등록) 때 rag_collection 에 쪼개 넣은 조각을 그대로 읽는다(LLM 없이, 빠르게).
⚠️ 읽기 전용. 실패해도 진단 답변은 래더만으로 나가야 한다 — 호출하는 쪽에서 예외를 삼킨다.
"""
import re
import time

from app.core.ladder_eval import name_of

DOC_TYPE = "I/O도면"
MAX_DEVICES = 10         # 도면을 찾아 붙이는 주소 수 (2026-12-16: 4 → 10, 막힌 주소만이 아니라 답변의 관련 주소도)
MAX_CANDIDATES = 40      # 도면에서 찾아볼 후보 주소 수(관련 주소 전부 — 래더 한 줄 규모면 충분)
MAX_LINES = 2           # 주소 하나당 붙이는 도면 줄 수
MAX_LINE_LEN = 160
CACHE_SEC = 300

_ADDR_RE = re.compile(r"(?<![0-9A-Za-z/~])([XY])([0-9A-F]{1,5})(?![0-9A-Za-z])(?!\s*~)")
# ✅ 2026-12-15: 배선 표기 — 주소 앞에 패널 기호 한 글자가 붙는다. BCF#4 "XE0B0"(=X0B0), VW#2 "YG263"(=Y263)
#    패널 기호가 G~Z면 바로 알 수 있고, A~F(16진 글자)면 값이 PLC 주소 범위(0x1FFF)를 넘을 때만 기호로 본다
_WIRE_RE = re.compile(r"(?<![0-9A-Za-z/~])([XY])([G-Z])([0-9A-F]{3,4})(?![0-9A-Za-z])(?!\s*~)")
MAX_IO_ADDR = 0x1FFF
_DEV_RE = re.compile(r"^([XY])([0-9A-F]+)$")
_cache = {}              # key → (시각, 값)


def _cached(key, fn):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SEC:
        return hit[1]
    val = fn()
    _cache[key] = (time.monotonic(), val)
    return val


def clear_cache():
    _cache.clear()


def _dev_key(dev):
    m = _DEV_RE.match(str(dev or "").upper())
    return (m.group(1), int(m.group(2), 16)) if m else None


def files_for_plc(plc_id, query=None):
    """그 PLC에 올린 I/O도면 [{id, filename}]"""
    def load():
        if query is None:
            from app.core.db_query import execute_query as q
        else:
            q = query
        rows = q("SELECT id, filename FROM uploaded_files WHERE doc_type = :t AND ref_id = :r ORDER BY id",
                 {"t": DOC_TYPE, "r": str(plc_id)}) or []
        return [{"id": int(r["id"]), "filename": r.get("filename") or ""} for r in rows]
    return load() if query is not None else _cached(("files", str(plc_id)), load)


def _chunks(file_ids):
    """[(글, 쪽 0부터, file_id)] — rag_collection 에서 그 파일 조각 전부"""
    def load():
        from app.core.rag import get_chroma_client
        col = get_chroma_client().get_collection("rag_collection")
        r = col.get(where={"file_id": {"$in": [str(i) for i in file_ids]}}, include=["documents", "metadatas"])
        return [(d or "", (m or {}).get("page"), str((m or {}).get("file_id") or ""))
                for d, m in zip(r.get("documents") or [], r.get("metadatas") or [])]
    return _cached(("chunks", tuple(sorted(file_ids))), load)


def line_keys(line):
    """도면 한 줄에 나오는 X/Y 주소 키 {(X|Y, 값)} — 배선 표기(XE0B0, YG263)도 PLC 주소로 함께 넣는다"""
    up = str(line or "").upper()
    keys = set()
    for m in _ADDR_RE.finditer(up):
        dev, hexs = m.group(1), m.group(2)
        v = int(hexs, 16)
        keys.add((dev, v))
        if len(hexs) >= 4 and hexs[0] in "ABCDEF" and v > MAX_IO_ADDR:
            keys.add((dev, int(hexs[1:], 16)))
    for m in _WIRE_RE.finditer(up):
        keys.add((m.group(1), int(m.group(3), 16)))
    return keys


def _clean(line):
    s = re.sub(r"\s+", " ", line).strip(" |")
    return s if len(s) <= MAX_LINE_LEN else s[:MAX_LINE_LEN - 1] + "…"


def find_lines(devices, chunks, names=None):
    """devices: 찾을 X/Y 주소들(순서대로). chunks: [(글, 쪽, file_id)]. names: {file_id: 파일 이름}
       → {주소: [{"file", "page", "text"}]} — 그 주소가 나오는 도면 줄(같은 줄은 한 번만)"""
    want = {}
    for d in devices:
        k = _dev_key(d)
        if k and k not in want:
            want[k] = str(d).upper()
    out = {d: [] for d in want.values()}
    seen = set()
    for text, page, fid in chunks:
        for line in re.split(r"[\n|]", text or ""):
            hits = line_keys(line)
            for k in hits & set(want):
                dev = want[k]
                t = _clean(line)
                if not t or (dev, t) in seen or len(out[dev]) >= MAX_LINES:
                    continue
                seen.add((dev, t))
                out[dev].append({"file": (names or {}).get(fid, ""), "page": None if page is None else int(page) + 1,
                                 "text": t})
    return {d: v for d, v in out.items() if v}


def lookup(plc_id, devices, query=None):
    """PLC의 I/O도면에서 주소들의 줄을 찾는다 → {"files": [...], "found": {...}} (도면이 없으면 files 빈 목록)"""
    # 2026-12-16: 후보는 넓게(답변의 관련 주소 전부) 찾고, 도면에 실제로 나온 주소만 앞에서부터 MAX_DEVICES 개 붙인다
    #   (예전엔 후보를 먼저 4개로 잘라서 도면에 있는 주소가 빠질 수 있었다). 순서 = 넘겨준 순서(막힌 주소 먼저)
    devs = [d for d in devices if _dev_key(d)][:MAX_CANDIDATES]
    files = files_for_plc(plc_id, query=query)
    if not files or not devs:
        return {"files": files, "found": {}}
    names = {str(f["id"]): f["filename"] for f in files}
    found = find_lines(devs, _chunks([f["id"] for f in files]), names)
    return {"files": files, "found": dict(list(found.items())[:MAX_DEVICES])}


def render(doc, comments=None):
    """[I/O도면] 텍스트. 도면이 없으면 "" (래더만으로 답한다)"""
    if not doc or not doc.get("files"):
        return ""
    found = doc.get("found") or {}
    if not found:
        return ""
    lines = ["[I/O도면 — 업로드한 도면에서 찾은 내용]"]
    for dev, hits in found.items():
        lines.append(f"• {name_of(dev, (comments or {}).get(dev))}")
        for h in hits:
            where = " ".join(x for x in (h["file"], f"{h['page']}쪽" if h.get("page") else "") if x)
            lines.append(f"  {h['text']}" + (f"  ({where})" if where else ""))
    return "\n".join(lines)


__all__ = ["lookup", "render", "find_lines", "files_for_plc", "clear_cache"]
