"""전체 화면 → API → 서버 → DB 테이블 연결을 코드에서 뽑아 JSON으로 저장한다(읽기 전용)."""
import json, os, re, sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2])
DB_T = json.load(open(sys.argv[3], encoding="utf-8"))
WEB = ROOT / "ez_bot_web/frontend/src"
JAVA = ROOT / "ez_bot_web/backend/src/main/java"
XML = ROOT / "ez_bot_web/backend/src/main/resources/mapper"
PY = ROOT / "ez_bot/app"
WID = ROOT / "ez_bot_front/src"

def rd(p):
    try:
        return Path(p).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""

def strip_comments_js(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", s)

SQL_T = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+`?(?:(?:\{\w+\}|\$\{\w+\}|\w+)`?\.`?)?([a-z][a-z0-9_]{2,})`?", re.I)
SKIP_T = {"dual", "information_schema", "select", "where", "set", "values", "the", "and", "table", "tables",
          "columns", "key_column_usage", "statistics", "schemata", "if", "not", "exists"}

def tables_in(text):
    out = set()
    for m in SQL_T.finditer(text):
        t = m.group(1).lower().replace("ez_bot_mes.", "")
        if t not in DB_T and t not in ORM_T.values():
            continue
        out.add(t)
    return out

ORM_T = dict(re.findall(r"class (\w+)\(Base\):\s*\n(?:\s*#.*\n|\s*\"\"\".*?\"\"\"\s*\n)*\s*__tablename__\s*=\s*[\"'](\w+)", rd(PY / "db/models.py")))

def orm_tables(body):
    return {t for c, t in ORM_T.items() if re.search(rf"\b{c}\b", body)}

# ───────── Python 엔드포인트 ─────────
def py_imports(text):
    mods = set(re.findall(r"from app\.core(?:\.(\w+))? import ([\w, ()\n]+)", text))
    names = set()
    for sub, items in mods:
        if sub:
            names.add(sub)
        else:
            names |= {x.strip().split(" as ")[0] for x in re.split(r"[,\n()]", items) if x.strip()}
    names |= set(re.findall(r"app\.core\.(\w+)", text))
    return {n for n in names if (PY / "core" / f"{n}.py").exists()}

core_cache = {}
def core_closure(start, depth=2):
    seen, frontier = set(), set(start)
    for _ in range(depth + 1):
        nxt = set()
        for m in frontier:
            if m in seen:
                continue
            seen.add(m)
            nxt |= py_imports(rd(PY / "core" / f"{m}.py"))
        frontier = nxt - seen
    return seen

EXTERNAL_HINTS = {
    "bigdata_client": "BigData 수집기",
    "plc_files": "BigData 수집기(래더·I/O 도면)",
    "ollama": "LLM(Ollama)",
    "rag": "매뉴얼 벡터 검색(RAG)",
    "base_data": "MES 기준DB",
    "scada_status": "MES 기준DB",
}

def py_func_body(text, fname):
    m = re.search(rf"(?m)^([ \t]*)(?:async\s+)?def\s+{re.escape(fname)}\s*\(", text)
    if not m:
        return ""
    ind = len(m.group(1))
    lines = text[m.start():].splitlines()
    out = [lines[0]]
    inq = lines[0].count('"""') % 2 == 1
    for ln in lines[1:]:
        if not inq and ln.strip() and (len(ln) - len(ln.lstrip())) <= ind and not ln.lstrip().startswith((")", "#")):
            break
        out.append(ln)
        if (ln.count('"""') + ln.count("'''")) % 2 == 1:
            inq = not inq
    return "\n".join(out)

def py_name_map(text):
    """이 파일에서 쓰는 이름 → (core 모듈, 함수명 또는 None)"""
    nm = {}
    for sub, par, one in re.findall(r"from app\.core(?:\.(\w+))? import (?:\(([^)]*)\)|([\w, ]+))", text):
        items = par or one
        for x in re.split(r"[,\n]", re.sub(r"#[^\n]*", "", items)):
            x = x.strip()
            if not x:
                continue
            orig, _, alias = x.partition(" as ")
            alias = alias.strip() or orig.strip()
            if sub:
                nm[alias] = (sub, orig.strip())
            elif (PY / "core" / f"{orig.strip()}.py").exists():
                nm[alias] = (orig.strip(), None)
    for mod, alias in re.findall(r"import app\.core\.(\w+)(?: as (\w+))?", text):
        nm[alias or mod] = (mod, None)
    return {k: v for k, v in nm.items() if (PY / "core" / f"{v[0]}.py").exists()}

def py_trace(body, file_text, names, depth=3, seen=None):
    """함수 본문에서 부르는 같은 파일 함수·core 함수를 따라가며 테이블·외부 연결을 모은다."""
    seen = seen if seen is not None else {}
    tabs, ext = set(tables_in(body)) | orm_tables(body), set()
    if depth < 0:
        return tabs, ext
    # 같은 파일 안의 함수
    for fn in sorted(set(re.findall(r"\b([a-z_]\w*)\s*\(", body))):
        key = (id(file_text), fn)
        if seen.get(key, -99) >= depth or fn in names:
            continue
        b = py_func_body(file_text, fn)
        if b and b not in body:
            seen[key] = depth
            t2, e2 = py_trace(b, file_text, names, depth - 1, seen)
            tabs |= t2; ext |= e2
    # core 모듈 함수
    for alias, (mod, fn) in names.items():
        calls = set()
        if fn and re.search(rf"(?<![.\w]){re.escape(alias)}\b(?!\s*=[^=])", body):
            calls.add(fn)
        if not fn:
            calls |= set(re.findall(rf"(?<![.\w]){re.escape(alias)}\.(\w+)", body))
        if not calls:
            continue
        if mod in EXTERNAL_HINTS:
            ext.add(EXTERNAL_HINTS[mod])
        mt = rd(PY / "core" / f"{mod}.py")
        mnames = py_name_map(mt)
        for c in sorted(calls):
            key = (mod, c)
            if seen.get(key, -99) >= depth:
                continue
            seen[key] = depth
            b = py_func_body(mt, c)
            if b:
                t2, e2 = py_trace(b, mt, mnames, depth - 1, seen)
                tabs |= t2; ext |= e2
    return tabs, ext

py_routes = []   # (path_regex, path, method, file, func_mods)
for f in sorted((PY / "api").glob("*.py")):
    if " " in f.name or f.name.startswith("__"):
        continue
    t = rd(f)
    pm = re.search(r"APIRouter\(([^)]*)\)", t)
    prefix = ""
    if pm:
        m2 = re.search(r"prefix\s*=\s*[\"']([^\"']*)", pm.group(1))
        prefix = m2.group(1) if m2 else ""
    names = py_name_map(t)
    decos = list(re.finditer(r"@router\.(get|post|put|delete|patch)\(\s*[\"']([^\"']*)", t))
    for i, dm in enumerate(decos):
        body = t[dm.start(): decos[i + 1].start() if i + 1 < len(decos) else len(t)]
        tabs, ext = py_trace(body, t, names)
        path = "/api" + prefix + dm.group(2)
        rx = "^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(path)) + "$"
        py_routes.append({"rx": rx, "path": path, "method": dm.group(1).upper(), "file": f"ez_bot/app/api/{f.name}",
                          "tables": sorted(tabs), "external": sorted(ext)})

def match_py(url):
    url = url.split("?")[0].rstrip("/") or "/"
    best = None
    for r in py_routes:
        if re.match(r["rx"], url) or re.match(r["rx"], url + "/"):
            return r
        # 템플릿 꼬리(${id}) 때문에 잘린 주소 — 앞부분 일치
        if r["path"].startswith(url + "/") or r["path"] == url:
            best = best or r
    return best

# ───────── Java ─────────
java_files = {p.stem: p for p in JAVA.rglob("*.java")}
xml_by_ns = {}
for x in XML.rglob("*.xml"):
    t = rd(x)
    m = re.search(r'namespace="([\w.]+)"', t)
    if m:
        xml_by_ns[m.group(1).split(".")[-1]] = x

def java_deps(cls, seen=None, depth=3):
    """클래스가 주입받는 Bot*/Mapper 클래스들(구현체 포함)."""
    seen = seen if seen is not None else set()
    if cls in seen or depth < 0 or cls not in java_files:
        return seen
    seen.add(cls)
    t = rd(java_files[cls])
    refs = set(re.findall(r"private\s+(?:final\s+)?(\w+)\s+\w+\s*;", t))
    for r in refs:
        for cand in (r, r + "Impl"):
            if cand in java_files and cand not in seen:
                java_deps(cand, seen, depth - 1)
    return seen

client_paths = {}
cli = rd(java_files.get("BotPlcPythonClient", ""))
consts = dict(re.findall(r'String\s+(\w+)\s*=\s*"(/api/[^"]*)"', cli))
for mm in re.finditer(r"public\s+[\w<>, ?]+\s+(\w+)\s*\(([^)]*)\)\s*\{(.*?)\n    \}", cli, re.S):
    body = mm.group(3)
    ps = set(re.findall(r'"(/api/[^"]*)"', body)) | {consts[c] for c in consts if re.search(rf"\b{c}\b", body)}
    if ps:
        client_paths[mm.group(1)] = sorted(ps)

controllers = []
for name, p in java_files.items():
    if not name.endswith("Controller"):
        continue
    t = rd(p)
    cm = re.search(r'@RequestMapping\("([^"]+)"\)\s*(?:@\w+(?:\([^)]*\))?\s*)*public class', t)
    if not cm:
        cm = re.search(r'@RequestMapping\("([^"]+)"\)', t)
    if not cm:
        continue
    base = cm.group(1)
    eps = [(m.group(1).replace("Mapping", "").upper(), base + m.group(2))
           for m in re.finditer(r'@(Get|Post|Put|Delete|Patch)Mapping\(\s*(?:value\s*=\s*)?"([^"]*)"', t)]
    # Python 중계 경로
    bases = dict(re.findall(r'String\s+(\w+)\s*=\s*"(/api/[^"]*)"', t))
    pyp = set(re.findall(r'"(/api/[^"]*)"', t))
    for c, v in bases.items():
        for suf in re.findall(rf"\b{c}\s*\+\s*\"([^\"]*)\"", t):
            pyp.add(v + suf)
        if re.search(rf"Json\(\s*{c}\s*,", t):
            pyp.add(v)
    deps = java_deps(name)
    for d in deps:
        dt = rd(java_files[d])
        for meth in re.findall(r"plcPythonClient\.(\w+)\(", dt):
            pyp |= set(client_paths.get(meth, []))
        if d != name and d not in ("BotPlcPythonClient",):
            b2 = dict(re.findall(r'String\s+(\w+)\s*=\s*"(/api/[^"]*)"', dt))
            for c, v in b2.items():
                for suf in re.findall(rf"\b{c}\s*\+\s*\"([^\"]*)\"", dt):
                    pyp.add(v + suf)
    tabs, mappers = set(), set()
    for d in deps:
        dt = rd(java_files[d])
        tabs |= tables_in(dt)
        for mp in set(re.findall(r"\b(\w+Mapper)\b", dt)):
            if mp in xml_by_ns:
                mappers.add(mp)
                tabs |= tables_in(rd(xml_by_ns[mp]))
    ext = set()
    if any(d in ("BotSourceRegistry", "BotFacSourceService", "SourceDbDialect") for d in deps):
        ext.add("MES 기준DB(설비별 출처)")
    controllers.append({"name": name, "base": base, "file": str(p.relative_to(ROOT)).replace("\\", "/"),
                        "endpoints": eps, "py": sorted(pyp), "tables": sorted(tabs), "mappers": sorted(mappers),
                        "external": sorted(ext)})

def j_method_bodies(text, name):
    out = []
    for m in re.finditer(rf"(?:public|private|protected)[^;{{=()]*\b{re.escape(name)}\s*\(", text):
        i = text.find("{", m.end())
        semi = text.find(";", m.end())
        if i < 0 or (0 <= semi < i):
            continue
        d, k = 0, i
        while k < len(text):
            if text[k] == "{": d += 1
            elif text[k] == "}":
                d -= 1
                if d == 0: break
            k += 1
        out.append(text[i:k + 1])
    return out

def j_fields(text):
    return dict((n, t) for t, n in re.findall(r"private\s+(?:final\s+)?(\w+)(?:<[^>]*>)?\s+(\w+)\s*[;=]", text))

xml_sql = {}
def xml_stmt_tables(mapper, sid):
    x = xml_by_ns.get(mapper)
    if not x:
        return set()
    t = xml_sql.setdefault(mapper, rd(x))
    m = re.search(rf'<(select|insert|update|delete)\b[^>]*\bid="{re.escape(sid)}"[^>]*>(.*?)</\1>', t, re.S)
    if not m:
        return set()
    body = m.group(2)
    for ref in re.findall(r'<include\s+refid="([\w.]+)"', body):
        sm = re.search(rf'<sql\s+id="{re.escape(ref.split(".")[-1])}"[^>]*>(.*?)</sql>', t, re.S)
        if sm:
            body += sm.group(1)
    out = tables_in(body)
    if "information_schema" in body.lower():
        out.add("__schema__")
    return out

def j_trace(cls, body, depth=4, seen=None):
    """메서드 본문 → (테이블, python 경로, 외부)"""
    seen = seen if seen is not None else {}
    tabs, pyp, ext = set(tables_in(body)), set(), set()
    if "information_schema" in body.lower() or "getMetaData" in body:
        ext.add("DB 구조 정보(information_schema)")
    if depth < 0 or cls not in java_files:
        return tabs, pyp, ext
    text = rd(java_files[cls])
    fields = j_fields(text)
    consts = dict(re.findall(r'String\s+(\w+)\s*=\s*"(/api/[^"]*)"', text))
    for c, v in consts.items():
        for suf in re.findall(rf"\b{c}\s*\+\s*\"([^\"]*)\"", body):
            pyp.add(v + suf)
        if re.search(rf"Json\(\s*{c}\s*,", body):
            pyp.add(v)
    pyp |= set(re.findall(r'"(/api/[^"]*)"', body))
    # DAO 방식: sqlSession.selectList(NS + "id") / "Mapper.id"
    nsc = dict(re.findall(r'String\s+(\w+)\s*=\s*"(\w+Mapper)\.?"', text))
    for c, ns in nsc.items():
        for sid in re.findall(rf'\b{c}\s*\+\s*"(\w+)"', body):
            tabs |= xml_stmt_tables(ns, sid)
    for ns, sid in re.findall(r'"(\w+Mapper)\.(\w+)"', body):
        tabs |= xml_stmt_tables(ns, sid)
    for var, meth in sorted(set(re.findall(r"\b(\w+)\.(\w+)\s*\(", body))):
        typ = fields.get(var)
        if not typ:
            continue
        if typ == "BotPlcPythonClient":
            pyp |= set(client_paths.get(meth, []))
            continue
        if typ in ("BotSourceRegistry", "BotFacSourceService", "SourceDbDialect"):
            ext.add("MES 기준DB(설비별 출처)")
        if typ.endswith("Mapper"):
            tabs |= xml_stmt_tables(typ, meth)
            continue
        impl = typ + "Impl" if typ + "Impl" in java_files else typ
        key = (impl, meth)
        if seen.get(key, -99) >= depth or impl not in java_files:
            continue
        seen[key] = depth
        for b in j_method_bodies(rd(java_files[impl]), meth):
            t2, p2, e2 = j_trace(impl, b, depth - 1, seen)
            tabs |= t2; pyp |= p2; ext |= e2
    # 같은 클래스의 private 메서드
    for meth in sorted(set(re.findall(r"(?<![.\w])(\w+)\s*\(", body))):
        key = (cls, meth)
        if seen.get(key, -99) >= depth or meth in ("if", "for", "while", "switch", "catch", "return", "new", "super", "this"):
            continue
        bs = [b for b in j_method_bodies(text, meth) if b not in body]
        if not bs:
            continue
        seen[key] = depth
        for b in bs:
            t2, p2, e2 = j_trace(cls, b, depth - 1, seen)
            tabs |= t2; pyp |= p2; ext |= e2
    if "__schema__" in tabs:
        tabs.discard("__schema__"); ext.add("DB 구조 정보(information_schema)")
    return tabs, pyp, ext

ep_cache = {}
def java_endpoint(c, url):
    """컨트롤러 c에서 url에 해당하는 메서드(들)를 찾아 추적. 못 찾으면 None."""
    text = rd(ROOT / c["file"])
    anns = list(re.finditer(r'@(Get|Post|Put|Delete|Patch|Request)Mapping\(\s*(?:value\s*=\s*|path\s*=\s*)?"([^"]*)"', text))
    anns = [a for a in anns if a.start() > text.find("public class")]
    u = url.split("?")[0]
    hits = []
    for i, a in enumerate(anns):
        full = c["base"] + a.group(2)
        rx = "^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(full)) + "$"
        if re.match(rx, u) or (full.startswith(u) and len(u) > len(c["base"]) + 1):
            end = anns[i + 1].start() if i + 1 < len(anns) else len(text)
            hits.append(text[a.start():end])
    if not hits:
        return None
    tabs, pyp, ext = set(), set(), set()
    for h in hits:
        key = (c["name"], h[:80])
        if key not in ep_cache:
            ep_cache[key] = j_trace(c["name"], h)
        t2, p2, e2 = ep_cache[key]
        tabs |= t2; pyp |= p2; ext |= e2
    return tabs, pyp, ext

def match_java(url):
    u = url.split("?")[0]
    best = None
    for c in controllers:
        if u == c["base"] or u.startswith(c["base"] + "/"):
            if not best or len(c["base"]) > len(best["base"]):
                best = c
    return best

# ───────── 관리 웹 화면 ─────────
def resolve(fr, spec):
    if not spec.startswith("."):
        return None
    base = (fr.parent / spec).resolve()
    for cand in (base, base.with_suffix(".jsx"), base.with_suffix(".js"), base / "index.jsx", base / "index.js"):
        if cand.is_file():
            return cand
    return None

def crawl(start, root):
    seen, stack = set(), [start]
    while stack:
        f = stack.pop()
        if f in seen:
            continue
        seen.add(f)
        if f.suffix not in (".js", ".jsx"):
            continue
        for spec in re.findall(r"import\s+(?:[^'\"]+?\s+from\s+)?['\"]([^'\"]+)['\"]", rd(f)):
            r = resolve(f, spec)
            if r and str(r).startswith(str(root.resolve())):
                stack.append(r)
    return seen

URL_RX = re.compile(r"[`'\"](/(?:bot|api|internal|plc|chat|sys|files|faq|settings|ai|temp|alarm|base)[A-Za-z0-9_/\-.]*)")

shared = {"components/common", "layouts", "hooks/useAuth", "api/bot/botApi.js", "api/bot/pyApiInstance.js"}
def is_shared(rel):
    return any(rel.startswith(s) for s in ("components/common/", "layouts/", "styles/", "utils/", "constants/", "context", "store"))

routes_txt = rd(WEB / "router/botRoutes.js")
imp = dict((n, s) for n, s in re.findall(r"import\s+(\w+)\s+from\s+['\"]([^'\"]+)['\"]", routes_txt))
pages_map = dict(re.findall(r"^\s*(\w+)\s*:\s*(\w+)\s*,?\s*(?://.*)?$", routes_txt.split("PAGES", 1)[1].split("}", 1)[0], re.M)) if "PAGES" in routes_txt else {}

menu_txt = rd(WEB / "constants/botMenu.js")
groups = []
for gm in re.finditer(r"key:\s*'(\w+)',\s*label:\s*'([^']+)',\s*icon:\s*\w+,\s*items:\s*\[(.*?)\n    \],", menu_txt, re.S):
    items = []
    for line in gm.group(3).splitlines():
        if line.strip().startswith("//"):
            continue
        im = re.search(r"key:\s*'(\w+)',\s*label:\s*'([^']+)',\s*path:\s*'([^']+)'", line)
        if im:
            items.append({"key": im.group(1), "label": im.group(2), "path": im.group(3)})
    groups.append({"key": gm.group(1), "label": gm.group(2), "items": items})

FN_START = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:(?:const|let|function)\s+)?(\w+)\s*(?:[:=]\s*(?:async\s*)?(?:\(|\w+\s*=>|function)|\()")

def urls_in(t):
    j, p = set(), set()
    for u in URL_RX.findall(t):
        if u.startswith("/bot/") or u.startswith("/internal/"):
            j.add(u)
        elif u.startswith("/api/"):
            p.add(u)
    for u in re.findall(r"pyApi\w*\.(?:get|post|put|delete|patch)\(\s*[`'\"](/[A-Za-z0-9_/\-.]*)", t):
        p.add("/api" + u)
    for u in re.findall(r"PY_SERVER_URL\}?\s*\+?\s*[`'\"]?(/api/[A-Za-z0-9_/\-.]*)", t):
        p.add(u)
    return j, p

def api_chunks(t):
    """api 파일을 함수 단위로 자른다 → [(이름 또는 None, java주소, python주소)]"""
    consts = dict(re.findall(r"(?m)^\s*(?:export\s+)?const\s+(\w+)\s*=\s*[`'\"](/[A-Za-z0-9_/\-.]*)[`'\"]\s*;?\s*$", t))
    for k, v in consts.items():
        t = re.sub(rf"(?m)^\s*(?:export\s+)?const\s+{k}\s*=.*$", "", t)
        t = t.replace("${" + k + "}", v)
        t = re.sub(rf"\b{k}\s*\+\s*[`'\"]", "'" + v, t)
    out, name, buf = [], None, []
    for line in t.splitlines():
        m = FN_START.match(line)
        if m and m.group(1) not in ("if", "for", "while", "return", "switch", "catch"):
            out.append((name, buf)); name, buf = m.group(1), []
        buf.append(line)
    out.append((name, buf))
    return [(n, *urls_in("\n".join(b))) for n, b in out]

def analyze_page(comp_file, root, py_default=False):
    files = crawl(comp_file, root)
    java_urls, py_urls = set(), set()
    comps, apis, comp_text = [], [], ""
    for f in files:
        rel = str(f.relative_to(root)).replace("\\", "/")
        if is_shared(rel):
            continue
        t = strip_comments_js(rd(f))
        if rel.startswith("api/"):
            apis.append(t)
        elif rel.startswith("pages/") or rel.startswith("components/"):
            comps.append(rel)
            comp_text += "\n" + t
            j, p = urls_in(t)
            java_urls |= j; py_urls |= p
    for t in apis:
        for name, j, p in api_chunks(t):
            if not j and not p:
                continue
            # 화면(컴포넌트)에서 실제로 부르는 함수의 주소만 — 이름을 못 찾으면 포함
            if name and not re.search(rf"(?:\.|\b){re.escape(name)}\s*\(|\.{re.escape(name)}\b", comp_text):
                continue
            java_urls |= j; py_urls |= p
    return sorted(comps), sorted(java_urls), sorted(py_urls)

HELPERS = {"BotMstFacilityController": "설비 목록", "BotMstCommCodeController": "공통코드"}

def chain(java_urls, py_urls, own_path=""):
    java, pyset = {}, {}
    tables, external = set(), set()
    def add_py(u, via):
        r = match_py(u)
        if not r:
            return
        s_ = pyset.setdefault(r["file"], {"urls": set(), "via": set(), "tables": set(), "external": set()})
        s_["urls"].add(r["path"]); s_["via"].add(via)
        s_["tables"] |= set(r["tables"]); s_["external"] |= set(r["external"])
    for u in java_urls:
        c = match_java(u)
        if not c:
            continue
        helper = c["name"] in HELPERS and own_path not in ("/bot/mst/facility", "/bot/mst/commonCode")
        j = java.setdefault(c["name"], {"file": c["file"], "base": c["base"], "urls": set(), "py": set(),
                                       "tables": set(), "helper": HELPERS.get(c["name"]) if helper else None})
        j["urls"].add(u)
        ep = java_endpoint(c, u)
        t_, p_, e_ = ep if ep else (set(c["tables"]), set(c["py"]), set(c["external"]))
        j["tables"] |= t_; j["py"] |= p_
        if helper:
            continue
        tables |= t_; external |= e_
        for pp in p_:
            add_py(pp, "Java 중계")
    for u in py_urls:
        add_py(u, "직접 호출")
    for s_ in pyset.values():
        tables |= s_["tables"]; external |= s_["external"]
    return ({k: {**v, "urls": sorted(v["urls"]), "py": sorted(v["py"]), "tables": sorted(v["tables"])} for k, v in java.items()},
            {k: {**v, "urls": sorted(v["urls"]), "via": sorted(v["via"]), "tables": sorted(v["tables"]), "external": sorted(v["external"])} for k, v in pyset.items()},
            sorted(tables), sorted(external))

screens = []
for g in groups:
    for it in g["items"]:
        comp = pages_map.get(it["key"])
        spec = imp.get(comp)
        f = resolve(WEB / "router/botRoutes.js", spec) if spec else None
        if not f:
            screens.append({**it, "group": g["label"], "app": "관리 웹", "missing": True})
            continue
        comps, ju, pu = analyze_page(f, WEB)
        j, p, tabs, ext = chain(ju, pu, it["path"])
        screens.append({**it, "group": g["label"], "app": "관리 웹",
                        "page": str(f.relative_to(ROOT)).replace("\\", "/"), "components": comps,
                        "java": j, "python": p, "tables": tabs, "external": ext})

# 관리 웹 홈
home = WEB / "pages/bot/BotHomePage.jsx"
if home.exists():
    comps, ju, pu = analyze_page(home, WEB)
    j, p, tabs, ext = chain(ju, pu)
    screens.insert(0, {"key": "home", "label": "포털 홈", "path": "/bot", "group": "공통", "app": "관리 웹",
                       "page": str(home.relative_to(ROOT)).replace("\\", "/"), "components": comps,
                       "java": j, "python": p, "tables": tabs, "external": ext})

# ───────── 챗봇 위젯 ─────────
WID_AREAS = [
    ("대화(질문·답변)", r"^/api/chat/?$|^/api/chat/suggest|^/api/demo-script"),
    ("대화방", r"^/api/rooms"),
    ("설비 선택·현황", r"^/api/facility|^/api/chat/dashboard|^/api/chat/equipment-status"),
    ("LOT·제품 조회", r"^/api/chat/(lot|product)"),
    ("알람·알림", r"^/api/chat/(notices|alarm)"),
    ("PLC 진단·래더·I/O", r"^/api/chat/plc|^/api/plc"),
    ("매뉴얼·첨부 파일", r"^/api/files"),
    ("질문 칩·설정·권한", r"^/api/(quick-chips|settings|user|logo|brand)"),
    ("피드백", r"^/api/feedback"),
]
wid_files = crawl(WID / "main.jsx", WID) if (WID / "main.jsx").exists() else set()
wurls = set()
for f in wid_files:
    if "admin" in str(f) or " " in f.name:
        continue
    t = strip_comments_js(rd(f))
    for m in re.finditer(r"\$\{API_URL\}(/api/[A-Za-z0-9_/\-]*)", t):
        wurls.add(m.group(1).rstrip("/"))
    for u in URL_RX.findall(t):
        if u.startswith("/api/"):
            wurls.add(u.rstrip("/"))
for name, rx in WID_AREAS:
    us = sorted(u for u in wurls if re.search(rx, u))
    j, p, tabs, ext = chain([], us)
    screens.append({"key": "w_" + name, "label": name, "path": "/ (위젯)", "group": "챗봇 위젯", "app": "챗봇 위젯",
                    "page": "ez_bot_front/src/components/ChatWidget.jsx", "components": [],
                    "java": j, "python": p, "tables": tabs, "external": ext, "unmatched": [u for u in us if not match_py(u)]})

# 위젯 쪽 옛 관리 화면(/admin)
adm = WID / "pages/admin/AdminPage.jsx"
if adm.exists():
    au = set()
    for f in crawl(adm, WID):
        for m in re.finditer(r"(?:\$\{\w+\}|:8082)(/api/[A-Za-z0-9_/\-]*)", strip_comments_js(rd(f))):
            au.add(m.group(1).rstrip("/"))
    j, p, tabs, ext = chain([], sorted(au))
    screens.append({"key": "w_admin", "label": "위젯 내장 관리(/admin)", "path": "/admin", "group": "챗봇 위젯",
                    "app": "챗봇 위젯", "page": "ez_bot_front/src/pages/admin/AdminPage.jsx", "components": [],
                    "java": j, "python": p, "tables": tabs, "external": ext})

OUT.write_text(json.dumps({"tableComments": DB_T, "screens": screens, "controllers": len(controllers), "pyRoutes": len(py_routes)},
                          ensure_ascii=False, indent=1), encoding="utf-8")
miss = [s["label"] for s in screens if s.get("missing")]
empty = [s["label"] for s in screens if not s.get("missing") and not s["java"] and not s["python"]]
print("screens", len(screens), "controllers", len(controllers), "pyRoutes", len(py_routes))
print("missing page:", miss)
print("no api found:", empty)
for s in screens:
    print(f"- {s['group']}/{s['label']}: java={list(s.get('java',{}))} py={list(s.get('python',{}))} tables={len(s.get('tables',[]))} ext={s.get('external')}")
