"""
ladder_diagnosis.py
====================
"M302가 왜 안 켜져?" 류 질문에 대한 래더 기반 진단.

흐름
  1) 디바이스의 출력(OUT/SET/RST...) 조건 트리 조회
  2) 트리에 나온 디바이스들의 현재값을 한 번에 조회
  3) ladder_eval의 3값 논리로 평가 → 불성립 원인 수집
  4) 원인이 "꺼져 있는 내부릴레이"이면 그 릴레이의 조건으로 한 단계씩 더 추적
     (이미 지나온 디바이스는 다시 따라가지 않음 — 자기유지/순환 방지)
  5) 답변은 LLM 없이 템플릿으로만 만든다 (PLC 조건을 자신 있게 틀리게 말하면 안 되므로)

⚠️ 읽기 전용 — 현재값 "조회"만 쓰며, 값 쓰기(write) 계열 API는 절대 호출하지 않는다.
"""
import json
import re
import urllib.parse
import urllib.request

try:
    from app.core.ladder_eval import (
        Values, evaluate, needed_devices, collect_blockers, collect_unknowns,
        describe, name_of, fmt_value, is_const_text,
    )
except ImportError:  # 단독 테스트 실행용
    from ladder_eval import (
        Values, evaluate, needed_devices, collect_blockers, collect_unknowns,
        describe, name_of, fmt_value, is_const_text,
    )


# ===============================================================
# 데이터 소스 (자바 API) — 테스트에서는 가짜 소스로 교체
# ===============================================================
class LadderApiError(Exception):
    pass


class JavaApiSource:
    """자바 백엔드(/bot/adm/plc/...) 호출 어댑터.
       ⚠️ 문서상 인증이 필요(JSESSIONID)하므로, 파이썬 서버에서 어떻게 인증할지는
          별도로 정해야 함 — 우선 cookie/headers를 주입할 수 있게만 열어둠."""

    def __init__(self, base_url, cookie=None, headers=None, timeout=5):
        self.base_url = base_url.rstrip("/")
        self.headers = dict(headers or {})
        if cookie:
            self.headers["Cookie"] = cookie
        self.timeout = timeout

    def _get(self, path, params):
        qs = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        req = urllib.request.Request(f"{self.base_url}{path}?{qs}", headers=self.headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if not body.get("success"):
            raise LadderApiError(body.get("message") or body.get("code") or "API 실패")
        return body.get("data")

    def list_plcs(self, fac_code):
        return self._get("/bot/adm/plc/list/Q_S", {"facCode": fac_code}) or []

    def search_devices(self, plc_id, keyword):
        return self._get("/bot/adm/plc/ladder/devices/Q_S",
                         {"plcId": plc_id, "searchVal": keyword}) or []

    def get_device(self, plc_id, device):
        return self._get("/bot/adm/plc/ladder/device/Q_S",
                         {"plcId": plc_id, "device": device, "depth": 0}) or {}

    def get_values(self, plc_id, devices):
        if not devices:
            return {}
        return self._get("/bot/adm/plc/ladder/values/Q_S",
                         {"plcId": plc_id, "devices": ",".join(devices)}) or {}


# ===============================================================
# 질문에서 디바이스 주소 추출
# ===============================================================
# 한글 조사가 바로 붙는 경우("M302가")도 잡도록 \b 대신 ASCII 기준 lookaround 사용
_ADDR_RE = re.compile(r"(?<![A-Za-z0-9])((?:SM|SD|[XYMLBFVSTCDWRZ])[0-9A-F]{1,5})(?![A-Za-z0-9])", re.IGNORECASE)


def extract_device_address(question: str):
    """질문에서 PLC 디바이스 주소(M302, X1F, SM400 …)를 찾음. 없으면 None.
       글자 뒤에 숫자가 반드시 있어야 하므로 'ON', 'OFF' 같은 단어는 걸리지 않음."""
    m = _ADDR_RE.search(question or "")
    return m.group(1).upper() if m else None


# ===============================================================
# 진단 (내부릴레이 추적)
# ===============================================================
class _Diagnoser:
    def __init__(self, source, plc_id, max_depth=2, max_devices=8, max_traces_per_output=3):
        self.source = source
        self.plc_id = plc_id
        self.max_depth = max_depth
        self.max_devices = max_devices
        self.max_traces = max_traces_per_output
        self.explained = 0

    def explain(self, device, depth, visited):
        self.explained += 1
        view = self.source.get_device(self.plc_id, device) or {}
        outputs = view.get("outputs") or {}

        need = {device.upper()}
        for lst in outputs.values():
            for o in lst:
                need |= needed_devices(o.get("tree"))
        vals = Values(self.source.get_values(self.plc_id, sorted(need)))

        result = {
            "device": device,
            "comment": view.get("comment"),
            "found": bool(outputs),
            "value": vals.get(device),
            "outputs": [],
        }

        for ctype, lst in outputs.items():
            for o in lst:
                tree = o.get("tree")
                res = evaluate(tree, vals) if tree else None
                entry = {
                    "output_id": o.get("outputId"),     # 이상현상 캐시 키 (래더를 다시 올리면 바뀐다)
                    "control_type": ctype,
                    "category": o.get("categoryName") or o.get("categoryCode"),
                    "section": o.get("section"),
                    "start": o.get("startStepNo"),
                    "end": o.get("endStepNo"),
                    "incomplete": bool(o.get("incomplete")),
                    "result": res,
                    "blockers": [],
                    "unknowns": [],
                    "tree": tree,
                }
                if res is False:
                    entry["blockers"] = collect_blockers(tree, vals)
                elif res is None and tree:
                    entry["unknowns"] = collect_unknowns(tree, vals)
                result["outputs"].append(entry)

        for entry in result["outputs"]:
            if entry["control_type"] in ("OUT", "SET") and entry["result"] is False:
                # 순환 표시는 추가 호출이 없으니 깊이와 상관없이 붙이고, 실제 추적만 깊이 한계를 적용
                self._attach_traces(entry, depth, visited, can_trace=depth < self.max_depth)
        return result

    def _attach_traces(self, entry, depth, visited, can_trace=True):
        count = 0
        for leaf in _iter_leaf_reasons(entry["blockers"]):
            node = leaf.get("node") or {}
            dev = (node.get("device") or "").upper()
            # "켜져 있어야 하는데 꺼진" 내부릴레이만 따라감 (출력으로도 쓰이는 접점)
            if leaf["kind"] != "off" or not node.get("expandable") or not dev:
                continue
            if dev in visited:
                leaf["cycle"] = True      # 이미 지나온 디바이스 — 더 따라가지 않고 표시만 남김
                continue
            if not can_trace or count >= self.max_traces or self.explained >= self.max_devices:
                continue
            leaf["trace"] = self.explain(dev, depth + 1, visited + [dev])
            count += 1


def _iter_leaf_reasons(reasons):
    for r in reasons:
        if r["kind"] == "any_of":
            for opt in r["options"]:
                yield from _iter_leaf_reasons(opt)
        else:
            yield r


def diagnose(source, plc_id, device, max_depth=2, max_devices=8):
    d = _Diagnoser(source, plc_id, max_depth=max_depth, max_devices=max_devices)
    return d.explain(device.upper(), 0, [device.upper()])


# ===============================================================
# 답변 템플릿 (LLM 미사용)
# ===============================================================
_TYPE_LABEL = {
    "OUT": "코일(OUT) 조건",
    "SET": "SET 조건",
    "RST": "RST 조건",
    "FF": "FF(반전) 조건",
    "PLS": "PLS(켜지는 순간 1스캔) 조건",
    "PLF": "PLF(꺼지는 순간 1스캔) 조건",
}
MAX_REASONS = 6


def _operand_view(text, comment, value):
    if is_const_text(text):
        return str(text)
    return f"{name_of(text, comment)}={fmt_value(value)}"


def _reason_text(r):
    k = r["kind"]
    n = r.get("node") or {}
    if k == "off":
        return f"{name_of(n.get('device'), n.get('comment'))} ON 필요 → 현재 OFF({fmt_value(r.get('value'))})"
    if k == "on":
        return f"{name_of(n.get('device'), n.get('comment'))} OFF 필요 → 현재 ON({fmt_value(r.get('value'))})"
    if k == "compare":
        return (f"{describe(n)} 필요 → 현재 "
                f"{_operand_view(n.get('device'), n.get('comment'), r.get('a'))}, "
                f"{_operand_view(n.get('constValue'), n.get('constComment'), r.get('b'))}")
    if k == "not":
        return f"{describe(n)} 필요 → 안쪽 조건이 성립해서 불성립"
    if k == "any_of":
        return "(" + " 또는 ".join(_options_inline(r["options"])) + ")"
    return str(k)


# ✅ 2026-12-22: 차근차근 점검 화면용 구조 — 한 줄 문장(text)은 그대로 두고(대화창 체크리스트가 씀),
#    화면이 주소·코멘트·필요/지금을 들여쓰기로 나눠 보이게 조건 하나하나를 따로 준다.
def _reason_item(r):
    """막힌 조건 하나 → {dev, comment, need, now} (화면 표시용, 값은 이미 판정된 것만)"""
    k = r.get("kind")
    n = r.get("node") or {}
    dev = n.get("device")
    if k == "off":
        return {"dev": dev, "comment": n.get("comment"), "need": "ON", "now": "OFF"}
    if k == "on":
        return {"dev": dev, "comment": n.get("comment"), "need": "OFF", "now": "ON"}
    if k == "compare":
        a_txt, b_txt, a_val, b_val = dev, n.get("constValue"), r.get("a"), r.get("b")
        a_nm, b_nm, op = n.get("comment"), n.get("constComment"), n.get("compareOp") or "="
        if is_const_text(a_txt) and not is_const_text(b_txt):
            a_txt, b_txt, a_val, b_val, a_nm, b_nm = b_txt, a_txt, b_val, a_val, b_nm, a_nm
            op = _OP_FLIP.get(op, op)
        target = fmt_value(b_val) if is_const_text(b_txt) else f"{name_of(b_txt, b_nm)}({fmt_value(b_val)})"
        need = _OP_NEED.get(op, "{c}과 비교 조건을 만족해야").format(c=target) + " 함"
        return {"dev": a_txt, "comment": a_nm, "need": need, "now": fmt_value(a_val), "value": True}
    if k == "not":
        return {"dev": None, "comment": describe(n), "need": "안쪽 조건 불성립", "now": "성립"}
    if k == "any_of":
        return {"dev": None, "comment": " 또는 ".join(_options_inline(r.get("options") or [])), "need": "", "now": ""}
    return {"dev": dev, "comment": n.get("comment"), "need": "", "now": ""}


def _node_items(node):
    """조건 트리(값 없음) → 같은 꼴의 줄 목록 — RST 조건 설명용. AND 는 펼치고 나머지는 한 줄"""
    t = (node or {}).get("type")
    if t == "AND":
        return [x for c in node.get("children") or [] for x in _node_items(c)]
    if t in ("CONTACT", "NOT_CONTACT") and not node.get("edge"):
        return [{"dev": node.get("device"), "comment": node.get("comment"),
                 "need": "ON" if t == "CONTACT" else "OFF", "now": ""}]
    return [{"dev": None, "comment": describe(node or {}), "need": "", "now": ""}]


def _options_inline(options):
    return [" 그리고 ".join(_reason_text(x) for x in opt) or "(조건 없음)" for opt in options]


def _render_reasons(reasons, lines, indent):
    pad = "  " * indent
    shown = reasons[:MAX_REASONS]
    for r in shown:
        if r["kind"] == "any_of":
            lines.append(f"{pad}• 다음 중 하나라도 성립해야 하는데 모두 불성립:")
            for i, text in enumerate(_options_inline(r["options"]), 1):
                lines.append(f"{pad}    {i}) {text}")
        else:
            lines.append(f"{pad}• {_reason_text(r)}")
        if r.get("cycle"):
            lines.append(f"{pad}   ↳ (이미 추적한 디바이스라 더 따라가지 않음 — 자기유지/순환)")
        tr = r.get("trace")
        if tr:
            lines.append(f"{pad}   ↳ {name_of(tr['device'], tr['comment'])} 가 OFF인 이유:")
            _render_entries(tr, lines, indent + 2, compact=True)
    if len(reasons) > MAX_REASONS:
        lines.append(f"{pad}• … 외 {len(reasons) - MAX_REASONS}건")


def _render_entries(res, lines, indent, compact=False, explanations=None):
    pad = "  " * indent
    explanations = explanations or {}
    device_on = res.get("value") not in (None, 0)
    for e in res["outputs"]:
        ct = e["control_type"]
        if compact and ct not in ("OUT", "SET"):
            continue
        label = _TYPE_LABEL.get(ct, ct)
        loc = " · ".join(x for x in (e.get("category"), e.get("section")) if x)
        steps = ""
        if e.get("start") is not None and e.get("end") is not None:
            steps = f" (Step {e['start']}~{e['end']})"
        lines.append(f"{pad}■ {label}" + (f" — {loc}{steps}" if loc and not compact else ""))
        r = e["result"]

        if ct == "OUT":
            if r is True:
                lines.append(f"{pad}  조건이 성립 중입니다."
                             + ("" if device_on else
                                " 그런데도 OFF라면 같은 코일을 쓰는 다른 명령(이중 코일), 스캔 순서, 값 갱신 지연을 확인하세요."))
            elif r is False:
                lines.append(f"{pad}  조건이 성립하지 않아 ON되지 않습니다. 원인:")
                _render_reasons(e["blockers"], lines, indent + 1)
            else:
                lines.append(f"{pad}  조건을 판정할 수 없습니다.")
        elif ct == "SET":
            if r is True:
                lines.append(f"{pad}  SET 조건이 지금 성립합니다."
                             + ("" if device_on else " 그런데도 OFF라면 RST 조건이 함께 성립 중인지 확인하세요."))
            elif r is False:
                lines.append(f"{pad}  SET 조건이 지금 성립하지 않습니다. 원인:")
                _render_reasons(e["blockers"], lines, indent + 1)
                if not compact:
                    lines.append(f"{pad}  (SET은 래치라서, 과거에 한 번 성립했다면 지금 조건과 상관없이 ON일 수 있습니다.)")
            else:
                lines.append(f"{pad}  SET 조건을 판정할 수 없습니다.")
        elif ct == "RST":
            if r is True:
                lines.append(f"{pad}  RST 조건이 지금 성립 중입니다 — 이 때문에 OFF되거나 ON되어도 곧 OFF될 수 있습니다.")
            elif r is False:
                lines.append(f"{pad}  RST 조건은 성립하지 않습니다.")
            else:
                lines.append(f"{pad}  RST 조건을 판정할 수 없습니다.")
        else:
            lines.append(f"{pad}  에지/반전으로 동작하는 출력이라 현재값만으로 원인을 단정할 수 없습니다."
                         + (f" 조건: {describe(e['tree'])}" if e.get("tree") else ""))

        # ✅ 이상현상 설명문(DB 또는 LLM) — 판정 근거 목록 아래에 붙인다. 근거 목록은 항상 같이 보인다(계약서 §6)
        expl = explanations.get(e.get("output_id"))
        if expl and not compact:
            lines.append(f"{pad}  설명: {expl}")

        if r is None and e["unknowns"]:
            parts = []
            for u in e["unknowns"][:MAX_REASONS]:
                why = {"pulse": "펄스 접점", "unverified": "워드 값 판정 보류"}.get(u["why"], "현재값 없음")
                parts.append(f"{describe(u['node'])}({why})")
            lines.append(f"{pad}  ※ 판정을 막는 항목: " + ", ".join(parts))
        if e["incomplete"] and not compact:
            lines.append(f"{pad}  ※ 이 출력은 래더 일부 명령이 사전에 없어 조건이 빠졌을 수 있습니다(불완전).")


def render_answer(res, explanations=None) -> str:
    """explanations: {output_id: 설명문} — plc_symptom_cache.explain_output 결과. 없으면 판정 근거만."""
    dev = name_of(res["device"], res["comment"])
    if not res["found"]:
        return (f"{dev}는 이 PLC 래더에서 출력(코일)으로 사용되는 곳이 없습니다. "
                f"입력(X) 등 외부 신호이거나 다른 PLC/주소일 수 있어요.")
    v = res["value"]
    if v is None:
        state = "현재값을 확인할 수 없습니다(현재값 없음)."
    elif v != 0:
        state = "현재 ON입니다."
    else:
        state = "현재 OFF입니다."
    lines = [f"{dev}은(는) {state}", ""]
    _render_entries(res, lines, 0, explanations=explanations)
    return "\n".join(lines).rstrip()


# ===============================================================
# 관련 신호 목록 — "주소(코멘트) = 현재값" (2026-11-26 사용자 요청)
#   PLC 입출력 확인 답변에서 결론 바로 아래에 먼저 나열하고, 래더 그림은 [래더 보기]를 눌러야 보인다.
#   대상 디바이스 줄의 접점·비교 주소 + 따라간(추적한) 하위 디바이스의 막힌 원인을 모은다.
# ===============================================================
SIGNAL_GROUPS = (
    ("X", "입력(X)"),
    ("Y", "출력(Y)"),
    ("M", "내부 릴레이(M·L·B·F)"),
    ("TC", "타이머·카운터(T·C)"),
    ("D", "데이터(D·W·R)"),
    ("SM", "특수(SM·SD)"),
    ("ETC", "기타"),
)
MAX_SIGNALS = 40
_PREFIX_RE = re.compile(r"^([A-Z]+)")


def signal_group(dev):
    m = _PREFIX_RE.match(str(dev or "").upper())
    p = m.group(1) if m else ""
    if p in ("SM", "SD"):
        return "SM"
    if p == "X" or p == "DX":
        return "X"
    if p == "Y" or p == "DY":
        return "Y"
    if p in ("M", "L", "B", "F", "V", "SB"):
        return "M"
    if p in ("T", "ST", "C", "TS", "TC", "TN", "CS", "CC", "CN", "STS", "STC", "STN"):
        return "TC"
    if p in ("D", "W", "R", "ZR", "SW", "Z"):
        return "D"
    return "ETC"


def collect_signals(res, limit=MAX_SIGNALS):
    """→ [{device, comment, group, need('on'/'off'/None), blocked, via(추적한 상위 디바이스 또는 None), target}]
       대상 → 대상 줄의 조건(트리 순서) → 추적한 하위 디바이스의 조건. 같은 주소는 한 번만(막힘 표시는 합친다)."""
    out, idx = [], {}

    def add(dev, comment, need, blocked, via, target=False):
        if not dev or is_const_text(dev):
            return
        d = str(dev).strip().upper()
        if d in idx:
            s = out[idx[d]]
            s["blocked"] = s["blocked"] or blocked
            s["comment"] = s["comment"] or comment
            if s["need"] is None:
                s["need"] = need
            return
        idx[d] = len(out)
        out.append({"device": d, "comment": comment, "group": signal_group(d), "need": need,
                    "blocked": bool(blocked), "via": via, "target": target})

    def blocked_devices(reasons, acc):
        for r in reasons:
            if r["kind"] == "any_of":
                for opt in r["options"]:
                    blocked_devices(opt, acc)
                continue
            n = r.get("node") or {}
            if r["kind"] in ("off", "on", "compare"):
                for t in (n.get("device"), n.get("constValue") if r["kind"] == "compare" else None):
                    if t and not is_const_text(t):
                        acc.add(str(t).strip().upper())
        return acc

    def walk_tree(node, blocked, via):
        t = node.get("type")
        if t == "CONTACT":
            add(node.get("device"), node.get("comment"), "on", str(node.get("device") or "").upper() in blocked, via)
        elif t == "NOT_CONTACT":
            add(node.get("device"), node.get("comment"), "off", str(node.get("device") or "").upper() in blocked, via)
        elif t == "COMPARE":
            for txt, cm in ((node.get("device"), node.get("comment")), (node.get("constValue"), node.get("constComment"))):
                if txt and not is_const_text(txt):
                    add(txt, cm, None, str(txt).upper() in blocked, via)
        for c in node.get("children") or []:
            walk_tree(c, blocked, via)

    def traces(reasons):
        for r in reasons:
            if r["kind"] == "any_of":
                for opt in r["options"]:
                    yield from traces(opt)
            elif r.get("trace"):
                yield r["trace"]

    def walk_res(r, via):
        subs = []
        for e in r.get("outputs") or []:
            blocked = blocked_devices(e.get("blockers") or [], set())
            if via is None:
                if e.get("tree"):
                    walk_tree(e["tree"], blocked, None)
            else:
                # 하위 디바이스는 막힌 원인만 — 전부 나열하면 목록이 너무 길어진다
                for leaf in _iter_leaf_reasons(e.get("blockers") or []):
                    n = leaf.get("node") or {}
                    need = {"off": "on", "on": "off"}.get(leaf["kind"])
                    add(n.get("device"), n.get("comment"), need, True, via)
                    if leaf["kind"] == "compare":
                        add(n.get("constValue"), n.get("constComment"), None, True, via)
            subs.extend(traces(e.get("blockers") or []))
        for tr in subs:
            walk_res(tr, tr["device"])

    add(res.get("device"), res.get("comment"), None, False, None, target=True)
    walk_res(res, None)
    return out[:limit], max(0, len(out) - limit)


def signal_value_text(entry):
    """게이트웨이 정규화 값 {ok, on, value, current} → "ON" / "OFF" / "350" / "값 없음" """
    if not entry or not entry.get("ok"):
        return "값 없음"
    parts = []
    if isinstance(entry.get("on"), bool):
        parts.append("ON" if entry["on"] else "OFF")
    num = entry.get("current") if entry.get("current") is not None else entry.get("value")
    if num is not None:
        parts.append(f"현재값 {fmt_value(num)}" if parts else fmt_value(num))
    return ", ".join(parts) or "값 없음"


def _signal_mark(s, entry):
    if s["blocked"]:
        return "[이상]"
    if s["need"] and entry and entry.get("ok") and isinstance(entry.get("on"), bool):
        return "[정상]" if entry["on"] == (s["need"] == "on") else "[ - ]"
    return "·"


_MARK_ORDER = {"[이상]": 0, "[정상]": 1}


def render_signals(signals, values, more=0, history_lines=None):
    """[관련 신호] 텍스트 — 결론 바로 아래에 붙인다. values: 게이트웨이 정규화 값 dict
       2026-12-31: [이상] 신호를 먼저, [정상]은 그다음(나머지는 맨 뒤). 같은 표시 안에서는 종류(입력·출력·…) 순서.
       history_lines: 머리(대상 줄)와 첫 신호 사이에 넣을 "문제신호 이력" 줄 (plc_problem_history.brief_lines)"""
    if not signals:
        return ""
    values = values or {}
    val = lambda d: values.get(d) or values.get(d.upper())   # noqa: E731
    lines = ["[관련 신호] [이상] 맞지 않는 조건 · [정상] 맞는 조건"]
    tgt = next((s for s in signals if s["target"]), None)
    if tgt:
        lines.append(f"대상: {name_of(tgt['device'], tgt['comment'])} = {signal_value_text(val(tgt['device']))}")
    lines += list(history_lines or [])
    gorder = {key: i for i, (key, _) in enumerate(SIGNAL_GROUPS)}
    glabel = dict(SIGNAL_GROUPS)
    rows = []
    for s in signals:
        if s["target"] or s["group"] not in gorder:
            continue
        e = val(s["device"])
        mark = _signal_mark(s, e)
        rows.append((_MARK_ORDER.get(mark, 2), gorder[s["group"]], len(rows), mark, s, e))
    for _, _, _, mark, s, e in sorted(rows):
        need = {"on": " — ON 필요", "off": " — OFF 필요"}.get(s["need"], "") if s["blocked"] else ""
        via = f" ({s['via']}의 조건)" if s["via"] else ""
        kind = glabel[s["group"]].split("(")[0]
        lines.append(f"  {mark} {name_of(s['device'], s['comment'])} = {signal_value_text(e)}{need}{via} · {kind}")
    if more:
        lines.append(f"  … 외 {more}개")
    return "\n".join(lines)


# ===============================================================
# 차근차근 점검 순서 (2026-11-30 사용자 요청)
#   PLC를 모르는 사람도 "무엇을 먼저 보면 되는지" 따라가게 — 막힌 조건을 순서대로 한 단계씩.
#   순서: 대상 줄에서 충족되지 않은 주소 → (그 주소가 내부 릴레이면) 그 릴레이를 켜는 줄의 막힌 주소 → …
#   (넓이 우선 — 같은 줄의 막힌 조건을 먼저 다 보고 다음 단계 릴레이로 내려간다)
#   막힌 조건이 없는데도 대상이 안 돈다면 "출력 이후(배선·접촉기·기기)" 단계로 끝낸다.
# ===============================================================
MAX_STEPS = 20

CHECK_HINTS = {
    "X": "현장에서 이 입력(스위치·센서·리미트센서)이 실제로 동작하는지, PLC 입력 카드의 램프가 ON되는지 확인하세요.",
    "Y": "이 출력이 실제로 나가는지(출력 카드 램프, 릴레이·접촉기 동작) 확인하세요.",
    "M": "PLC 안의 조건 신호라서 직접 볼 수 없습니다. 이 신호를 ON하는 조건을 이어서 확인합니다.",
    "TC": "타이머·카운터입니다. 설정 시간이 지났는지(또는 횟수가 찼는지) 잠시 기다린 뒤 다시 확인하세요.",
    "D": "설정값·측정값 조건입니다. 조작 화면(HMI)에서 값이 기준을 만족하는지 확인하세요.",
    "SM": "PLC 특수 신호입니다. PLC가 RUN 상태인지, 오류 램프가 ON되어 있지 않은지 확인하세요.",
    "ETC": "이 신호의 상태를 확인하세요.",
}


_OP_NEED = {"=": "{c}이어야", "<>": "{c}이 아니어야", ">": "{c}보다 커야", ">=": "{c} 이상이어야",
            "<": "{c}보다 작아야", "<=": "{c} 이하여야"}
_OP_FLIP = {">": "<", "<": ">", ">=": "<=", "<=": ">=", "=": "=", "<>": "<>"}


def _compare_text(n, leaf):
    """비교 조건 → "D1100(소입 FLOW) 값이 110이어야 하는데 지금 323입니다." (상수가 왼쪽이면 뒤집는다)"""
    a_txt, b_txt = n.get("device"), n.get("constValue")
    a_val, b_val = leaf.get("a"), leaf.get("b")
    op = n.get("compareOp") or "="
    a_nm, b_nm = n.get("comment"), n.get("constComment")
    if is_const_text(a_txt) and not is_const_text(b_txt):
        a_txt, b_txt, a_val, b_val, a_nm, b_nm = b_txt, a_txt, b_val, a_val, b_nm, a_nm
        op = _OP_FLIP.get(op, op)
    if not is_const_text(a_txt):
        target = fmt_value(b_val) if is_const_text(b_txt) else f"{name_of(b_txt, b_nm)}({fmt_value(b_val)})"
        need = _OP_NEED.get(op, "{c}과 비교 조건을 만족해야").format(c=target)
        return f"{name_of(a_txt, a_nm)} 값이 {need} 하는데 지금 {fmt_value(a_val)}입니다."
    return f"{describe(n)} 조건이 맞지 않습니다."


# ✅ 2026-12-15: 실제 신호(X/Y)는 코멘트를 보고 "무슨 기기인지 + 현장에서 무엇을 볼지"를 안내한다
#    (규칙은 위에서부터 처음 맞는 것 하나). 짧은 약어(LS·PH·MC …)는 앞뒤가 영문이 아닐 때만 맞춘다.
_PHYS_HINTS = {
    "X": [
        (r"비상|EMG|E-?STOP|EMERGENCY", "비상정지 신호입니다. 비상정지 버튼이 눌려 있지 않은지, 돌려서 복귀됐는지, 배선이 끊어지지 않았는지 확인하세요."),
        (r"트립|TRIP|\bTHR\b|\bOL\b|과부하|EOCR|차단기|\bCB\b|MCCB|ELB", "차단기·열동계전기(THR/EOCR) 신호입니다. 트립됐는지 확인하고, 과부하·구속 같은 원인을 없앤 뒤 리셋하세요."),
        (r"FLAME|화염|염검출|\bUV\b", "화염 검출 신호입니다. 화염 검출기(UV/플레임 로드)가 더럽거나 틀어지지 않았는지, 버너가 실제로 점화됐는지 확인하세요."),
        (r"\bLS\b|리밋|리미트|LIMIT|\bDOG\b|도어|DOOR|CLOSE|OPEN", "리미트센서 신호입니다. 도어·실린더가 끝까지 움직였는지, 리미트센서 레버가 실제로 눌리는지, 레버 위치와 배선을 확인하세요."),
        (r"\bPH\b|광전|PHOTO|근접|PROX|\bNSW\b|센서|SENSOR|검출|DETECT", "센서 신호입니다. 감지 대상이 실제로 있는지, 센서 감지면이 더럽거나 위치가 틀어지지 않았는지, 센서 동작 램프가 켜지는지 확인하세요."),
        (r"압력|\bPS\b|PRESS", "압력 스위치 신호입니다. 실제 압력(게이지)과 압력 스위치 설정값을 비교해 확인하세요."),
        (r"레벨|LEVEL|수위|\bFS\b|FLOAT", "레벨(플로트) 스위치 신호입니다. 실제 수위에서 스위치가 동작하는지, 플로트가 걸려 있지 않은지 확인하세요."),
        (r"과열|OVER\s*HEAT|온도|TEMP", "온도 관련 신호입니다. 온도조절계의 경보 표시와 실제 온도를 확인하세요."),
        (r"\bPB\b|버튼|PUSH|\bSW\b|스위치|\bSS\b|선택|SELECT|AUTO|MANU|자동|수동|\bCOS\b", "조작 스위치·버튼 신호입니다. 스위치가 올바른 위치(자동/수동 등)에 있는지, 눌렀을 때 접점이 실제로 붙는지 확인하세요."),
        (r"\bRUN\b|운전|\bANS\b|응답|동작중", "기기 운전 응답 신호입니다. 모터·펌프 등이 실제로 돌고 있는지, 접촉기 보조접점 신호가 들어오는지 확인하세요."),
    ],
    "Y": [
        (r"트립|TRIP", "차단기 트립 출력입니다. 이 출력이 왜 ON되는지(어떤 이상 때문에 강제 트립하는지) 먼저 확인하세요."),
        (r"\bSV\b|솔레노이드|밸브|VALVE", "솔레노이드 밸브 출력입니다. 밸브 코일에 전압이 나가는지, 밸브가 실제로 동작하는지(에어 압력, 수동 조작) 확인하세요."),
        (r"\bPL\b|램프|LAMP|\bBZ\b|부저|BUZZER", "램프·부저 출력입니다. 램프·부저 자체(단선)와 배선을 확인하세요."),
        (r"히터|HEATER|\bSCR\b", "히터 출력입니다. 히터 접촉기·SCR이 동작하는지, 히터가 단선되지 않았는지 확인하세요."),
        (r"\bMC\b|\bMS\b|접촉기|모터|MOTOR|PUMP|펌프|FAN|팬|BLOWER|블로워|CHAIN|ROLLER|FWD|REV", "모터·접촉기 출력입니다. 출력 카드 램프가 켜지는지, 접촉기(MC/MS)가 실제로 붙는지(코일 전압·접점), 열동계전기가 트립되지 않았는지 확인하세요."),
    ],
}


def _ascii_bounds(pat):
    """r"\bLS\b|리밋" → 각 \b 쌍을 영문·숫자 경계로 바꾼다"""
    out, open_ = [], True
    for part in re.split(r"(\\b)", pat):
        if part == "\\b":
            out.append(r"(?<![A-Z0-9])" if open_ else r"(?![A-Z0-9])")
            open_ = not open_
        else:
            out.append(part)
    return "".join(out)


def physical_hint(device, comment, need=None):
    """X/Y 주소 + 코멘트 → 현장 점검 안내 (맞는 규칙이 없으면 X/Y 기본 안내)
       need="off" 인 출력(Y) — 켜져 있어서 막는 인터록이라 "붙는지"가 아니라 "지금 동작 중인지"를 안내한다"""
    dev = str(device or "").upper()
    group = "X" if dev.startswith("X") else "Y" if dev.startswith("Y") else None
    if not group:
        return None
    up = str(comment or "").upper()
    hint = CHECK_HINTS[group]
    for pat, h in _PHYS_HINTS[group]:
        # \b 는 한글도 글자로 봐서 "도어LS" 의 LS 를 못 잡는다 — 앞뒤가 영문·숫자가 아닌지만 본다
        if re.search(_ascii_bounds(pat), up):
            hint = h
            break
    if group == "Y" and need == "off":
        kind = hint.split("입니다.")[0] if "입니다." in hint else "이 출력"
        return (f"{kind}이 지금 ON이라 이상입니다(함께 ON이면 안 되는 인터록). "
                f"이 기기가 실제로 동작 중인지 확인하세요 — 그 동작이 끝나거나 멈춰야 진행됩니다.")
    return hint


def _leaf_step(leaf, via, via_comment, level, loc):
    n = leaf.get("node") or {}
    k = leaf["kind"]
    dev = str(n.get("device") or "").upper()
    nm = name_of(dev, n.get("comment")) if dev else describe(n)
    group = signal_group(dev) if dev else "ETC"
    devices = [d for d in (dev, str(n.get("constValue") or "").upper() if k == "compare" else "") if d and not is_const_text(d)]
    if k == "off":
        text, need = f"{nm} — ON 필요, 지금 OFF입니다.", "on"
    elif k == "on":
        text, need = f"{nm} — OFF 필요, 지금 ON입니다.", "off"
    elif k == "compare":
        text, need = _compare_text(n, leaf), None
        if dev and is_const_text(dev):            # 상수가 왼쪽(K110 = D1100) — 주소 쪽으로 강조·분류
            other = str(n.get("constValue") or "").upper()
            group = signal_group(other) if other else group
        group = "D" if group in ("M", "ETC") else group
    else:   # not
        text, need = f"{describe(n)} — 안쪽 조건이 성립해서 이상입니다.", None
    traced = bool(leaf.get("trace"))
    hint = CHECK_HINTS.get(group, CHECK_HINTS["ETC"])
    if group in ("X", "Y"):
        hint = physical_hint(dev, n.get("comment"), need) or hint
    if group == "M" and not traced:
        hint = ("PLC 안의 조건 신호입니다. 이 신호를 ON하는 조건은 [래더 보기]에서 이 주소를 펼쳐(+) 이어서 볼 수 있습니다."
                if not leaf.get("cycle") else
                "자기유지(스스로 ON을 유지하는) 신호입니다. 처음 켜 주는 버튼·조건이 눌렸는지 확인하세요.")
    return {
        "kind": "relay" if traced else ("compare" if k == "compare" else "signal"),
        "group": group, "device": dev or None, "comment": n.get("comment"), "devices": devices,
        "need": need, "text": text, "hint": hint, "via": via, "viaComment": via_comment, "level": level, "where": loc,
        "traced": traced, "detail": {"mode": "one", "items": [_reason_item(leaf)]},
    }


def _step_rank(s):
    """점검 순서 — RST 성립 → 원천 신호(X·Y·T·C·D·SM·비교·값 못 읽음) → 내부 비트·여러 경로 중 하나 → 추적한 내부 릴레이 → 마지막 안내.
       같은 순위 안에서는 원래(래더를 따라간) 순서를 그대로 둔다(sort 는 안정 정렬)."""
    k = s.get("kind")
    if k == "reset":
        return 0
    if k == "final":
        return 4
    if k == "relay":
        return 3
    if k == "any_of" or (k == "signal" and s.get("group") == "M"):
        return 2
    return 1


def build_check_steps(res, limit=MAX_STEPS):
    """진단 결과(diagnose) → 점검 단계 목록
       [{kind(signal|relay|compare|any_of|unknown|reset|final|external), group, device, comment, devices[], need,
         text, hint, via, viaComment, level, where}]"""
    target = res["device"]
    tname = name_of(target, res.get("comment"))
    if not res.get("found"):
        g = signal_group(target)
        return [{"kind": "external", "group": g, "device": target, "comment": res.get("comment"), "devices": [target],
                 "need": None, "level": 0, "via": None, "viaComment": None, "where": None,
                 "text": f"{tname}은(는) 래더에서 출력으로 쓰이지 않는 외부 신호입니다.",
                 "hint": CHECK_HINTS.get(g, CHECK_HINTS["ETC"])}]
    steps, seen = [], set()
    queue = [(res, None, None, 0)]
    any_blocked = False
    while queue and len(steps) < limit:
        r, via, via_comment, level = queue.pop(0)
        for e in r.get("outputs") or []:
            ct = e["control_type"]
            loc = " · ".join(str(x) for x in (e.get("category"), e.get("section")) if x) or None
            if level == 0 and ct == "RST" and e.get("result") is True:
                steps.append({"kind": "reset", "group": "M", "device": target, "comment": res.get("comment"),
                              "devices": sorted(needed_devices(e.get("tree")))[:6], "need": None, "level": 0,
                              "via": None, "viaComment": None, "where": loc,
                              "text": f"{tname}을(를) 끄는 RST 조건이 지금 성립 중입니다 ({describe(e['tree'])}).",
                              "detail": {"mode": "all", "title": "끄는(RST) 조건 — 지금 모두 성립", "items": _node_items(e.get("tree"))},
                              "hint": "이 조건이 풀려야 다시 ON될 수 있습니다. 알람·정지 신호가 남아 있는지 확인하세요."})
                any_blocked = True
                continue
            if ct not in ("OUT", "SET"):
                continue
            if e.get("result") is None:
                for u in (e.get("unknowns") or [])[:4]:
                    dev = str((u.get("node") or {}).get("device") or "").upper()
                    if dev in seen:
                        continue
                    seen.add(dev)
                    steps.append({"kind": "unknown", "group": signal_group(dev), "device": dev or None,
                                  "comment": (u.get("node") or {}).get("comment"), "devices": [dev] if dev else [],
                                  "need": None, "level": level, "via": via, "viaComment": via_comment, "where": loc,
                                  "text": f"{describe(u['node'])} — 값을 읽지 못해 판정하지 못했습니다.",
                                  "detail": {"mode": "one", "items": [{"dev": dev or None, "comment": (u.get("node") or {}).get("comment"),
                                                                        "need": "", "now": "값 없음"}]},
                                  "hint": "수집기에서 이 주소를 수집하는지, 통신 상태를 확인하세요."})
                continue
            if e.get("result") is not False:
                continue
            any_blocked = True
            for r0 in e.get("blockers") or []:
                if len(steps) >= limit:
                    break
                if r0["kind"] == "any_of":
                    opts = _options_inline(r0["options"])
                    devs = sorted({str((x.get("node") or {}).get("device") or "").upper()
                                   for x in _iter_leaf_reasons([r0]) if (x.get("node") or {}).get("device")})
                    if devs and all(d in seen for d in devs):     # 이미 안내한 주소들뿐이면 다시 묻지 않는다
                        continue
                    seen.update(devs)
                    steps.append({"kind": "any_of", "group": "ETC", "device": devs[0] if devs else None,
                                  "comment": None, "devices": devs, "need": None, "level": level, "via": via,
                                  "viaComment": via_comment, "where": loc,
                                  "text": "다음 중 하나라도 맞아야 합니다: " + " / ".join(opts),
                                  "detail": {"mode": "any", "title": "다음 경로 중 하나만 맞으면 됩니다",
                                             "options": [[_reason_item(x) for x in opt] for opt in r0["options"]]},
                                  "hint": "여러 경로 중 하나만 ON되어 있으면 됩니다. 평소 쓰는 경로(자동·수동 등)부터 확인하세요."})
                    continue
                dev = str((r0.get("node") or {}).get("device") or "").upper()
                if dev and dev in seen:       # 같은 주소가 여러 줄·여러 릴레이에 쓰여도 한 번만 (2026-12-31)
                    continue
                if dev:
                    seen.add(dev)
                steps.append(_leaf_step(r0, via, via_comment, level, loc))
                if r0.get("trace"):
                    queue.append((r0["trace"], dev, (r0.get("node") or {}).get("comment"), level + 1))
    value = res.get("value")
    if not any_blocked:
        on = value not in (None, 0)
        steps.append({"kind": "final", "group": signal_group(target), "device": target, "comment": res.get("comment"),
                      "devices": [target], "need": None, "level": 0, "via": None, "viaComment": None, "where": None,
                      "text": (f"래더 조건은 모두 맞고 PLC는 {tname}을(를) ON하고 있습니다." if on else
                               f"래더 조건은 모두 맞습니다. {tname} — ON 필요, 지금 값은 "
                               f"{'OFF' if value == 0 else '알 수 없음'}입니다."),
                      "hint": ("PLC 다음 단계(출력 배선, 차단기·접촉기, 인버터, 모터·기기 자체)를 확인하세요."
                               if on else "같은 코일을 쓰는 다른 명령(이중 코일)이나 값 갱신 지연이 있을 수 있습니다. 잠시 뒤 다시 확인하세요.")})
    steps.sort(key=_step_rank)        # 원천 신호(X·Y·T·C·비교 등)를 먼저, 그것들로 만들어지는 내부 릴레이는 뒤로 (2026-12-31)
    for i, s in enumerate(steps, 1):
        s["no"] = i
    return steps
