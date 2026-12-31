"""
ladder_eval.py
===============
PLC 래더 조건트리 평가 엔진 — 순수 로직(네트워크/DB 없음).
기준 문서: plc_ladder_tree_api.md 4장(판정 규칙)

3값 논리: True(성립) / False(불성립) / None(판정 불가: 값 없음, 펄스 등)
  - AND: 자식에 False가 하나라도 있으면 False, 모두 True면 True, 그 외 None
  - OR : 자식에 True가 하나라도 있으면 True, 모두 False면 False, 그 외 None
  - 값을 모르는 접점이 있어도 "이 조건 때문에 안 켜진다"를 확정할 수 있음 (AND의 False)

⚠️ 모름(None)을 OFF로 취급하지 않는다 — 값이 없는 접점을 꺼진 것으로 단정하면
   엉뚱한 원인을 자신 있게 말하게 되므로, 항상 "값 없음"으로 따로 구분한다.
"""
import re

_CONST_RE = re.compile(r"^(K-?\d+|H[0-9A-F]+|E-?[\d.]+)$", re.IGNORECASE)

# 특수 릴레이 고정값 — 현재값 응답에 있으면 그 값을 쓰고, 없을 때만 이 값으로 대체
SPECIAL_FIXED = {"SM400": 1, "SM401": 0}

_COMPARE_OPS = {
    "=":  lambda a, b: a == b,
    "<>": lambda a, b: a != b,
    ">":  lambda a, b: a > b,
    "<":  lambda a, b: a < b,
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
}


# ---------------------------------------------------------------
# 상수/값 해석
# ---------------------------------------------------------------
def is_const_text(text) -> bool:
    return text is not None and bool(_CONST_RE.match(str(text).strip()))


def parse_const(text):
    """K10 → 10, H1F → 31, E1.5 → 1.5. 상수가 아니면 None"""
    if not is_const_text(text):
        return None
    t = str(text).strip()
    head, body = t[0].upper(), t[1:]
    try:
        if head == "K":
            return int(body)
        if head == "H":
            return int(body, 16)
        return float(body)
    except ValueError:
        return None


def _to_number(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    try:
        s = str(v).strip()
        if s == "":
            return None
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        return None


class Values:
    """현재값. 값이 없는 디바이스는 키가 없음(→ None = 모름).

    raw 의 값은 두 가지 모양을 받는다.
      - 숫자: {"M302": 1, "D100": 350} — 예전 방식(테스트 테이블 등)
      - plc_gateway 정규화 값: {"M302": {"ok": True, "on": False}, "C190": {"ok": True, "on": True, "current": 12},
                               "D100": {"ok": True, "value": 0, "judgeable": False}, "Q5": {"ok": False, …}}
        · 접점 판정(bit)은 on, 비교(get/operand)는 current → value 순으로 쓴다 — 카운터 C190 의 접점과 현재값이 다르다
        · ok=False(읽기 실패·불확실)는 값 없음 → "모름" (0/OFF로 단정하지 않는다)
        · judgeable=False(의미 확인 전인 WORD)는 비교에 쓰지 않고 unverified 로 남긴다 → "판정 보류"
    """

    def __init__(self, raw=None):
        self._raw = {}
        self._bits = {}
        self.unverified = set()
        for k, v in (raw or {}).items():
            d = str(k).strip().upper()
            if isinstance(v, dict):
                if not v.get("ok"):
                    continue
                if isinstance(v.get("on"), bool):
                    self._bits[d] = v["on"]
                if v.get("judgeable") is False:
                    self.unverified.add(d)
                    continue
                num = v.get("current") if v.get("current") is not None else v.get("value")
                if num is None and isinstance(v.get("on"), bool):
                    num = 1 if v["on"] else 0
                nv = _to_number(num)
            else:
                nv = _to_number(v)
            if nv is not None:
                self._raw[d] = nv

    def get(self, dev):
        if dev is None:
            return None
        d = str(dev).strip().upper()
        if d in self._raw:
            return self._raw[d]
        return SPECIAL_FIXED.get(d)

    def bit(self, dev):
        if dev is not None:
            d = str(dev).strip().upper()
            if d in self._bits:
                return self._bits[d]
        v = self.get(dev)
        return None if v is None else (v != 0)

    def operand(self, text):
        """비교의 한쪽: 상수면 직접 계산, 아니면 디바이스 현재값"""
        if text is None:
            return None
        if is_const_text(text):
            return parse_const(text)
        return self.get(text)


# ---------------------------------------------------------------
# 평가
# ---------------------------------------------------------------
def evaluate(node, vals):
    t = node.get("type")
    ch = node.get("children") or []

    if t == "AND":
        if not ch:
            return None
        rs = [evaluate(c, vals) for c in ch]
        if any(r is False for r in rs):
            return False
        if all(r is True for r in rs):
            return True
        return None

    if t == "OR":
        if not ch:
            return None
        rs = [evaluate(c, vals) for c in ch]
        if any(r is True for r in rs):
            return True
        if all(r is False for r in rs):
            return False
        return None

    if t == "CONTACT":
        if node.get("edge"):
            return None   # 펄스 접점은 "바뀌는 순간"이라 현재값 한 번으로 판정 안 함
        return vals.bit(node.get("device"))

    if t == "NOT_CONTACT":
        if node.get("edge"):
            return None
        b = vals.bit(node.get("device"))
        return None if b is None else (not b)

    if t == "COMPARE":
        fn = _COMPARE_OPS.get(node.get("compareOp"))
        a = vals.operand(node.get("device"))
        b = vals.operand(node.get("constValue"))
        if fn is None or a is None or b is None:
            return None
        return fn(a, b)

    if t == "NOT":
        if len(ch) != 1:
            return None
        r = evaluate(ch[0], vals)
        return None if r is None else (not r)

    if t == "PULSE":
        return None

    return None


def needed_devices(node) -> set:
    """현재값을 받아와야 하는 디바이스 목록 (트리의 device + 상수가 아닌 constValue)"""
    out = set()

    def walk(n):
        t = n.get("type")
        if t in ("CONTACT", "NOT_CONTACT"):
            if n.get("device"):
                out.add(str(n["device"]).strip().upper())
        elif t == "COMPARE":
            for txt in (n.get("device"), n.get("constValue")):
                if txt and not is_const_text(txt):
                    out.add(str(txt).strip().upper())
        for c in n.get("children") or []:
            walk(c)

    if node:
        walk(node)
    return out


# ---------------------------------------------------------------
# 설명용 문자열
# ---------------------------------------------------------------
NO_COMMENT = "(코멘트 없음)"


# 켜져/꺼져/살아/죽어 → ON되어/OFF되어 (2026-12-31 사용자 요청 — PLC 답변은 ON/OFF로만 말한다)
_ONOFF_WORDS = (
    ("켜져", "ON되어"), ("꺼져", "OFF되어"), ("살아", "ON되어"), ("죽어", "OFF되어"),
    ("켜지지", "ON되지"), ("꺼지지", "OFF되지"), ("켜진", "ON된"), ("꺼진", "OFF된"),
)


def onoff_words(text):
    """사람에게 보이는 PLC 문장의 켜짐·꺼짐 낱말을 ON/OFF 표현으로 바꾼다 (LLM 설명문 등 고정 문구가 아닌 글에 쓴다)"""
    if not text:
        return text
    for a, b in _ONOFF_WORDS:
        text = text.replace(a, b)
    return text


def name_of(dev, comment=None):
    """주소(코멘트). 코멘트가 없으면 "주소 (코멘트 없음)" — 상수(K12 등)는 그대로."""
    if comment:
        return f"{dev}({comment})"
    if dev is None or is_const_text(dev):
        return str(dev)
    return f"{dev} {NO_COMMENT}"


def fmt_value(v):
    if v is None:
        return "값 없음"
    if isinstance(v, float) and not v.is_integer():
        return f"{v:g}"
    return str(int(v)) if isinstance(v, (int, float)) else str(v)


def describe(node) -> str:
    t = node.get("type")
    ch = node.get("children") or []
    edge = node.get("edge")
    edge_txt = {"RISING": "켜지는 순간", "FALLING": "꺼지는 순간"}.get(edge)

    if t in ("CONTACT", "NOT_CONTACT"):
        nm = name_of(node.get("device"), node.get("comment"))
        if edge_txt:
            return f"{'NOT ' if t == 'NOT_CONTACT' else ''}{nm} {edge_txt}"
        return f"{nm} {'ON' if t == 'CONTACT' else 'OFF'}"
    if t == "COMPARE":
        left = name_of(node.get("device"), node.get("comment"))
        right = name_of(node.get("constValue"), node.get("constComment"))
        return f"{left} {node.get('compareOp')} {right}"
    if t == "NOT":
        return f"NOT({describe(ch[0])})" if ch else "NOT(?)"
    if t == "PULSE":
        inner = describe(ch[0]) if ch else "?"
        return f"({inner}) {edge_txt or '변하는 순간'}"
    if t in ("AND", "OR"):
        sep = " AND " if t == "AND" else " OR "
        return "(" + sep.join(describe(c) for c in ch) + ")"
    return str(t)


# ---------------------------------------------------------------
# 불성립 원인 / 판정 불가 항목 수집
# ---------------------------------------------------------------
def collect_blockers(node, vals):
    """evaluate(node)가 False일 때, 그 원인이 되는 리프 목록.
       OR가 False면 "모든 가지가 불성립"이라 any_of로 묶어서 가지별로 반환."""
    t = node.get("type")
    ch = node.get("children") or []

    if t == "AND":
        out = []
        for c in ch:
            if evaluate(c, vals) is False:
                out.extend(collect_blockers(c, vals))
        return out

    if t == "OR":
        return [{"kind": "any_of", "options": [collect_blockers(c, vals) for c in ch]}]

    if t == "CONTACT":
        return [{"kind": "off", "node": node, "value": vals.get(node.get("device"))}]

    if t == "NOT_CONTACT":
        return [{"kind": "on", "node": node, "value": vals.get(node.get("device"))}]

    if t == "COMPARE":
        return [{
            "kind": "compare", "node": node,
            "a": vals.operand(node.get("device")),
            "b": vals.operand(node.get("constValue")),
        }]

    if t == "NOT":
        return [{"kind": "not", "node": node}]

    return []


def collect_unknowns(node, vals):
    """evaluate(node)가 None일 때, 판정을 막고 있는 리프(값 없음/펄스) 목록"""
    t = node.get("type")
    ch = node.get("children") or []

    if t in ("AND", "OR"):
        out = []
        for c in ch:
            if evaluate(c, vals) is None:
                out.extend(collect_unknowns(c, vals))
        return out

    if t == "NOT":
        return collect_unknowns(ch[0], vals) if ch else []

    if evaluate(node, vals) is None:
        if t == "PULSE" or node.get("edge"):
            why = "pulse"
        elif t == "COMPARE":
            missing = [x for x in (node.get("device"), node.get("constValue"))
                       if x and not is_const_text(x) and vals.get(x) is None]
            # 값은 왔지만 의미 확인 전(WORD)이라 비교하지 않은 것 — "현재값 없음"과 구분
            unverified = getattr(vals, "unverified", set())
            why = "unverified" if missing and all(str(x).strip().upper() in unverified for x in missing) else "no_value"
            return [{"node": node, "why": why, "missing": missing}]
        else:
            why = "no_value"
        return [{"node": node, "why": why,
                 "missing": [node.get("device")] if node.get("device") else []}]
    return []
