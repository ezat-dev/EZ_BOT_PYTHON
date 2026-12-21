"""screens.json → 단독 HTML 구조도 (외부 파일·네트워크 없음)."""
import json, sys, html, datetime, hashlib
from collections import defaultdict

data = json.load(open(sys.argv[1], encoding="utf-8"))
out = sys.argv[2]
S = data["screens"]
TC = data.get("tableComments", {})
e = lambda x: html.escape(str(x))

def short(path):
    return path.split("/")[-1]

def tbl_chip(t):
    c = TC.get(t, "")
    return f'<span class="chip t" title="{e(c)}">{e(t)}{f"<i>{e(c)}</i>" if c else ""}</span>'

EXT_CLASS = {"BigData": "x-bd", "LLM": "x-llm", "벡터": "x-vec", "MES": "x-mes", "DB 구조": "x-db"}
def ext_chip(x):
    cls = next((v for k, v in EXT_CLASS.items() if k in x), "")
    return f'<span class="chip x {cls}">{e(x)}</span>'

# 테이블 → 화면 역색인
rev = defaultdict(list)
for s in S:
    for t in s["tables"]:
        rev[t].append(s)

groups = []
for s in S:
    if not groups or groups[-1][0] != s["group"]:
        groups.append((s["group"], []))
    groups[-1][1].append(s)

def anchor(s):
    return "s-" + hashlib.md5((s["group"] + s["label"]).encode("utf-8")).hexdigest()[:8]

def lane_front(s):
    rows = [f'<div class="file"><b>{e(short(s["page"]))}</b><small>{e(s["page"])}</small></div>']
    comps = [c for c in s.get("components", []) if not c.endswith(".css") and short(c) != short(s["page"])]
    if comps:
        rows.append('<details><summary>포함 컴포넌트 ' + str(len(comps)) + '개</summary><ul>' +
                    "".join(f"<li>{e(c)}</li>" for c in comps) + "</ul></details>")
    return "".join(rows)

def lane_java(s):
    if not s["java"]:
        return '<div class="none">거치지 않음<br><small>Python을 직접 호출</small></div>' if s["python"] else '<div class="none">없음</div>'
    out = []
    for name, j in sorted(s["java"].items(), key=lambda kv: (kv[1].get("helper") is not None, kv[0])):
        tag = f'<span class="tag">보조 · {e(j["helper"])}</span>' if j.get("helper") else ""
        urls = "".join(f"<li>{e(u)}</li>" for u in j["urls"])
        out.append(f'<div class="file{" helper" if j.get("helper") else ""}"><b>{e(name)}</b>{tag}'
                   f'<small>{e(j["base"])}</small><details><summary>API {len(j["urls"])}개</summary><ul>{urls}</ul></details></div>')
    return "".join(out)

def lane_py(s):
    if not s["python"]:
        return '<div class="none">없음</div>'
    out = []
    for f, p in sorted(s["python"].items()):
        via = " · ".join(p["via"])
        urls = "".join(f"<li>{e(u)}</li>" for u in p["urls"])
        out.append(f'<div class="file"><b>{e(short(f))}</b><span class="tag">{e(via)}</span>'
                   f'<small>{e(f)}</small><details><summary>API {len(p["urls"])}개</summary><ul>{urls}</ul></details></div>')
    return "".join(out)

def lane_data(s):
    parts = []
    if s["tables"]:
        parts.append('<div class="sub">챗봇 DB 테이블 ' + str(len(s["tables"])) + '개</div><div class="chips">' +
                     "".join(tbl_chip(t) for t in s["tables"]) + "</div>")
    if s["external"]:
        parts.append('<div class="sub">외부 연결</div><div class="chips">' + "".join(ext_chip(x) for x in s["external"]) + "</div>")
    helpers = sorted({j["helper"] for j in s["java"].values() if j.get("helper")})
    if helpers:
        parts.append(f'<div class="note">보조 조회({e(", ".join(helpers))})의 테이블은 해당 기준관리 화면에 표시</div>')
    return "".join(parts) or '<div class="none">DB 사용 없음</div>'

cards = []
for g, items in groups:
    cards.append(f'<h3 class="grp" id="g-{e(g)}">{e(g)} <small>{len(items)}개 화면</small></h3>')
    for s in items:
        key = " ".join([s["group"], s["label"], s["path"], " ".join(s["tables"]), " ".join(s["java"]), " ".join(s["python"])]).lower()
        cards.append(f'''<section class="card" id="{anchor(s)}" data-k="{e(key)}">
  <header><span class="app">{e(s["app"])}</span><h4>{e(s["label"])}</h4><code>{e(s["path"])}</code></header>
  <div class="flow">
    <div class="lane l1"><div class="lh">① 화면 (React)</div>{lane_front(s)}</div><div class="arr">→</div>
    <div class="lane l2"><div class="lh">② 관리 백엔드 (Java)</div>{lane_java(s)}</div><div class="arr">→</div>
    <div class="lane l3"><div class="lh">③ 챗봇 서버 (Python)</div>{lane_py(s)}</div><div class="arr">→</div>
    <div class="lane l4"><div class="lh">④ 데이터</div>{lane_data(s)}</div>
  </div>
</section>''')

index_rows = []
for s in S:
    index_rows.append(f'<tr data-k="{e((s["group"]+" "+s["label"]+" "+s["path"]).lower())}"><td>{e(s["group"])}</td>'
                      f'<td><a href="#{anchor(s)}">{e(s["label"])}</a></td><td><code>{e(s["path"])}</code></td>'
                      f'<td class="n">{len([j for j in s["java"].values() if not j.get("helper")])}</td>'
                      f'<td class="n">{len(s["python"])}</td><td class="n">{len(s["tables"])}</td>'
                      f'<td>{" ".join(ext_chip(x) for x in s["external"])}</td></tr>')

rev_rows = []
for t in sorted(rev):
    rev_rows.append(f'<tr data-k="{e((t+" "+TC.get(t,"")).lower())}"><td><code>{e(t)}</code></td><td>{e(TC.get(t, ""))}</td>'
                    f'<td>{" ".join(f"<a href=#{anchor(s)}>{e(s["label"])}</a>" for s in rev[t])}</td></tr>')

n_admin = sum(1 for s in S if s["app"] == "관리 웹")
n_wid = sum(1 for s in S if s["app"] == "챗봇 위젯")
today = datetime.date.today().isoformat()

OVERVIEW = '''
<svg viewBox="0 0 1100 400" class="ov" role="img" aria-label="EZ BOT 전체 구성도">
  <defs><marker id="ah" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto"><path d="M0,0 L10,4 L0,8 z" fill="#3f4a52"/></marker></defs>
  <g font-size="14" text-anchor="middle">
    <rect x="20" y="170" width="140" height="60" class="b0"/><text x="90" y="198">사용자 브라우저</text><text x="90" y="216" class="s">관리자 · 현장 작업자</text>

    <rect x="220" y="80" width="190" height="70" class="b1"/><text x="315" y="108">관리 웹 (React)</text><text x="315" y="128" class="s">포트 5051 · 메뉴 ''' + str(n_admin - 1) + '''개 + 홈</text>
    <rect x="220" y="250" width="190" height="70" class="b1"/><text x="315" y="278">챗봇 위젯 (React)</text><text x="315" y="298" class="s">포트 5173 · MES 화면에 삽입</text>

    <rect x="470" y="80" width="190" height="70" class="b2"/><text x="565" y="108">관리 백엔드 (Java)</text><text x="565" y="128" class="s">Spring Boot · 포트 8081</text>
    <rect x="470" y="250" width="190" height="70" class="b3"/><text x="565" y="278">챗봇 서버 (Python)</text><text x="565" y="298" class="s">FastAPI · 포트 8082</text>

    <rect x="740" y="30" width="200" height="56" class="b4"/><text x="840" y="55">챗봇 DB (MariaDB)</text><text x="840" y="73" class="s">ez_bot_mes · 테이블 ''' + str(len(TC)) + '''개</text>
    <rect x="740" y="100" width="200" height="56" class="b5"/><text x="840" y="125">MES 기준DB</text><text x="840" y="143" class="s">설비별 출처(배치·메시·연속)</text>
    <rect x="740" y="170" width="200" height="56" class="b5"/><text x="840" y="195">BigData 수집기</text><text x="840" y="213" class="s">실시간값 · 래더 · I/O 도면</text>
    <rect x="740" y="240" width="200" height="56" class="b5"/><text x="840" y="265">LLM (Ollama)</text><text x="840" y="283" class="s">답변 문장 생성</text>
    <rect x="740" y="310" width="200" height="56" class="b5"/><text x="840" y="335">매뉴얼 벡터 검색</text><text x="840" y="353" class="s">RAG · 첨부 매뉴얼</text>
  </g>
  <g stroke="#3f4a52" stroke-width="1.6" fill="none" marker-end="url(#ah)">
    <path d="M160,195 L218,120"/><path d="M160,205 L218,282"/>
    <path d="M410,115 L468,115"/>
    <path d="M410,285 L468,285"/>
    <path d="M565,150 L565,248"/>
    <path d="M410,135 C440,200 440,230 468,270" stroke-dasharray="5 4"/>
    <path d="M660,100 L738,62"/><path d="M660,120 L738,128"/>
    <path d="M660,270 L738,70"/><path d="M660,275 L738,135"/><path d="M660,282 L738,198"/><path d="M660,290 L738,268"/><path d="M660,300 L738,336"/>
  </g>
  <g font-size="12" fill="#333">
    <text x="575" y="205" text-anchor="start">중계(내부 토큰)</text>
    <text x="300" y="215" text-anchor="start">일부 화면은 Python 직접 호출</text>
  </g>
</svg>'''

CSS = '''
*{box-sizing:border-box}body{margin:0;font-family:"Malgun Gothic","맑은 고딕",sans-serif;color:#1f2328;background:#fff;font-size:14px;line-height:1.5}
.wrap{max-width:1500px;margin:0 auto;padding:24px 28px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 12px;padding-bottom:6px;border-bottom:2px solid #3f4a52}
.meta{color:#555;margin-bottom:16px}
.howto{border:1px solid #cfd5db;background:#f7f8fa;padding:12px 16px;margin:12px 0}
.howto ol{margin:4px 0 0 18px;padding:0}
.ov{width:100%;max-width:1100px;border:1px solid #cfd5db;background:#fff}
.ov rect{rx:4;stroke:#3f4a52;stroke-width:1.2}.ov .b0{fill:#fff}.ov .b1{fill:#e8eef5}.ov .b2{fill:#eef2e6}.ov .b3{fill:#f5ede3}.ov .b4{fill:#e9e6f2}.ov .b5{fill:#f2f2f2}
.ov text{fill:#1f2328}.ov text.s{font-size:12px;fill:#555}
.bar{position:sticky;top:0;background:#fff;padding:10px 0;z-index:5;border-bottom:1px solid #e1e4e8;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.bar input{width:340px;padding:7px 10px;border:1px solid #9aa4ad;font-size:14px}
.bar a{color:#1f2328;text-decoration:none;border:1px solid #9aa4ad;padding:4px 10px;background:#fff;box-shadow:0 1px 0 #9aa4ad}
table{border-collapse:collapse;width:100%}th{background:#3f4a52;color:#fff;font-weight:600;text-align:left;padding:7px 8px}
td{border-bottom:1px solid #e1e4e8;padding:6px 8px;vertical-align:top}td.n{text-align:center;width:70px}
a{color:#1d4f91}code{font-family:Consolas,monospace;font-size:12.5px;color:#333}
.grp{font-size:17px;margin:28px 0 10px;padding:6px 10px;background:#3f4a52;color:#fff}.grp small{font-weight:400;opacity:.85}
.card{border:1px solid #cfd5db;margin:0 0 14px}
.card header{display:flex;gap:10px;align-items:baseline;padding:8px 12px;border-bottom:1px solid #e1e4e8;background:#f7f8fa}
.card h4{margin:0;font-size:16px}.app{font-size:12px;border:1px solid #9aa4ad;padding:0 6px;background:#fff}
.flow{display:grid;grid-template-columns:1fr 24px 1fr 24px 1fr 24px 1.35fr;align-items:stretch}
.lane{padding:10px 12px;min-width:0}.lh{font-weight:600;font-size:13px;margin-bottom:6px;color:#3f4a52}
.l1{background:#f4f7fb}.l2{background:#f6f8f1}.l3{background:#fbf6f0}.l4{background:#f7f6fb}
.arr{display:flex;align-items:center;justify-content:center;color:#3f4a52;font-weight:700}
.file{border:1px solid #d5dbe1;background:#fff;padding:6px 8px;margin-bottom:6px;overflow-wrap:anywhere}
.file b{display:inline-block;margin-right:6px}.file small{display:block;color:#666;font-size:11.5px}
.file.helper{opacity:.75;border-style:dashed}
.tag{font-size:11.5px;border:1px solid #9aa4ad;padding:0 5px;color:#333;background:#fff}
details summary{cursor:pointer;font-size:12px;color:#1d4f91;margin-top:2px}details ul{margin:4px 0 0 16px;padding:0;font-family:Consolas,monospace;font-size:11.5px}
.none{color:#777;font-size:13px}.sub{font-size:12px;font-weight:600;margin:2px 0 4px;color:#3f4a52}
.chips{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px}
.chip{border:1px solid #c3cad1;background:#fff;padding:1px 6px;font-size:12px;font-family:Consolas,monospace}
.chip i{font-style:normal;font-family:"Malgun Gothic",sans-serif;color:#666;margin-left:4px;font-size:11px}
.chip.x{font-family:"Malgun Gothic",sans-serif;border-color:#3f4a52}
.x-bd{background:#eef4fa}.x-llm{background:#f6eefa}.x-vec{background:#eefaf3}.x-mes{background:#faf6ea}.x-db{background:#f2f2f2}
.note{font-size:12px;color:#666}
.hide{display:none!important}
@media (max-width:1100px){.flow{grid-template-columns:1fr}.arr{transform:rotate(90deg);height:18px}}
@media print{.bar{position:static}details{display:block}details>ul{display:block}}
'''

JS = '''
const q=document.getElementById('q');
q.addEventListener('input',()=>{const v=q.value.trim().toLowerCase();
 document.querySelectorAll('[data-k]').forEach(el=>{el.classList.toggle('hide',!!v&&!el.dataset.k.includes(v));});
 document.querySelectorAll('.grp').forEach(h=>{let n=h.nextElementSibling,any=false;while(n&&!n.classList.contains('grp')&&n.tagName!=='H2'){if(n.classList.contains('card')&&!n.classList.contains('hide'))any=true;n=n.nextElementSibling;}h.classList.toggle('hide',!!v&&!any);});
});
document.getElementById('openall').addEventListener('click',e=>{e.preventDefault();const o=!document.querySelector('.card details[open]');document.querySelectorAll('.card details').forEach(d=>d.open=o);});
'''

doc = f'''<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EZ BOT 전체 화면 구조도</title><style>{CSS}</style></head>
<body><div class="wrap">
<h1>EZ BOT 전체 화면 구조도</h1>
<div class="meta">관리 웹 {n_admin}개 화면 · 챗봇 위젯 {n_wid}개 기능 영역 · 챗봇 DB 테이블 {len(TC)}개 · 작성일 {today}</div>
<div class="howto"><b>읽는 법</b>
<ol>
<li>화면마다 <b>① 화면(React) → ② 관리 백엔드(Java) → ③ 챗봇 서버(Python) → ④ 데이터</b> 순서로 요청이 흘러갑니다.</li>
<li>Java를 거치지 않는 화면은 Python을 직접 부릅니다(③의 표시: <b>직접 호출</b>). Java가 대신 부르는 경우는 <b>Java 중계</b>입니다.</li>
<li>"보조" 표시는 설비 목록·공통코드처럼 여러 화면이 같이 쓰는 조회입니다. 그 테이블은 해당 기준관리 화면에만 적었습니다.</li>
<li>테이블 이름에 마우스를 올리면 DB 주석(설명)이 보입니다. 아래 <b>테이블별 사용 화면</b>에서 거꾸로 찾을 수도 있습니다.</li>
<li>이 문서는 코드(React import·API 주소, Java 매핑·서비스·Mapper SQL, Python 라우터·함수 호출)를 자동으로 따라가 만들었습니다. 변수로 조립하는 SQL이나 동적 호출은 빠질 수 있습니다.</li>
</ol></div>

<h2>1. 전체 구성</h2>
{OVERVIEW}

<div class="bar"><input id="q" type="search" placeholder="화면·주소·테이블·파일 이름으로 찾기"><a href="#idx">화면 목록</a><a href="#cards">화면별 구조</a><a href="#rev">테이블별 사용 화면</a><a href="#" id="openall">API 목록 모두 펼치기/접기</a></div>

<h2 id="idx">2. 화면 목록</h2>
<table><thead><tr><th>구분</th><th>화면</th><th>주소</th><th>Java</th><th>Python</th><th>테이블</th><th>외부 연결</th></tr></thead>
<tbody>{"".join(index_rows)}</tbody></table>

<h2 id="cards">3. 화면별 구조</h2>
{"".join(cards)}

<h2 id="rev">4. 테이블별 사용 화면</h2>
<table><thead><tr><th>테이블</th><th>설명(DB 주석)</th><th>사용 화면</th></tr></thead><tbody>{"".join(rev_rows)}</tbody></table>
</div><script>{JS}</script></body></html>'''

open(out, "w", encoding="utf-8").write(doc)
print("written", out, len(doc))
