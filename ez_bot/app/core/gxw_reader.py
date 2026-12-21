"""
gxw_reader.py
==============
GX Works2 프로젝트 파일(.gxw)에서 래더 프로그램·디바이스 코멘트를 꺼내
GX Works "명령 목록 CSV"(Step No. / Line Statement / Instruction / I/O(Device) …)와 같은 모양의 글로 바꾼다.
(2026-11-28 사용자 요청: CSV 대신 MELSEC 프로그램을 직접 업로드)

왜 CSV 모양으로 바꾸나
  - 래더 해석(LadderParser, 관리 백엔드)은 CSV 줄을 입력으로 받는다. 같은 입력을 만들어 주면 해석 규칙을
    두 군데에 두지 않아도 되고, CSV로 올린 것과 결과가 같은지 바로 비교할 수 있다.

파일 구조 (1001PLC.gxw 를 GX Works2 CSV 내보내기와 한 줄씩 맞춰 확인함)
  .gxw = OLE 복합 문서. 안의 `_hdb` 스트림이 다시 OLE 복합 문서이고, 그 안의 스트림 이름은 번호다.
  `projectdatalist.xml` 이 번호 → 항목 이름(예: 20 → "01_MAIN.Program.pou", 27 → "COMMENT.qcd")을 알려 준다.

  프로그램(*.Program.pou): 머리 뒤 FF FF FF FF 다음부터 "길이 L, 내용…, 길이 L" 틀(frame)이 이어진다.
    - 첫 바이트(종류) < 0x40   기본 명령. [코드] 또는 [코드, 스텝 수]
    - 0x40 ~ 0x7F             응용 명령. [그룹, 스텝 수, 기능, (02 = 펄스 P)]
    - 0x80                    문장(Line Statement) [0x80, 스텝 수, 글자(MS949)…]
    - 0x82                    노트(Note)           [0x82, 스텝 수, 글자…]
    - 0x90 이상               피연산자(디바이스·상수). [디바이스 코드(MC 프로토콜 코드), 번호(리틀엔디언)…]
      F0 n = 다음 디바이스에 인덱스 Zn, F1 n = 자릿수 Kn, F2 n = 워드의 비트 .n
  코멘트(COMMENT.qcd): 0x3A 에 구간 수, 0x3C 부터 구간(디바이스 코드 u16, 시작 번호 u32, 개수 u32)×N,
    그 뒤 구간 순서대로 코멘트 (u32, 글자 수 u32, 글자 u16×글자 수 — 한 u16에 MS949 한 바이트).

⚠️ 명령 코드표는 1001PLC.gxw 에서 확인한 것 + 매뉴얼 순서·짝(LD/LDI/LDP → LDF 등)으로 추정한 것이다.
   추정한 코드를 쓴 명령은 결과의 `inferred` 에 건수를 남긴다. 표에 없는 코드는 "?그룹기능" 으로 내보내고
   (래더 해석에서 "미등록 명령"으로 처리 → 그 줄은 불완전 표시), 결과의 `unknown` 에 남긴다.
⚠️ GX Works3(.gx3)·GX Developer(.gpj) 형식은 아직 지원하지 않는다.
"""
import io
import re
import struct
from dataclasses import dataclass, field

try:
    import olefile
except ImportError:          # pragma: no cover — requirements.txt 에 있음
    olefile = None


class GxwError(ValueError):
    """화면에 그대로 보여 줄 수 있는 오류(파일 내용·경로는 넣지 않는다)"""


# =============================================
# 명령 코드표
# =============================================
# 기본 명령 (첫 바이트). 1001PLC 에서 확인한 것 + 짝으로 추정한 것(_BASIC_INFERRED)
_BASIC = {
    0x00: "LD", 0x01: "LDI", 0x02: "LDP", 0x03: "LDF",
    0x06: "OR", 0x07: "ORI", 0x08: "ORP", 0x09: "ORF",
    0x0C: "AND", 0x0D: "ANI", 0x0E: "ANDP", 0x0F: "ANDF",
    0x12: "MEP", 0x13: "MEF", 0x14: "INV",
    0x18: "ORB", 0x19: "ANB", 0x1A: "MPS", 0x1B: "MRD", 0x1C: "MPP",
    0x20: "OUT", 0x21: "OUT", 0x23: "SET", 0x24: "RST", 0x25: "PLS", 0x26: "PLF", 0x27: "FF",
    0x2C: "MC", 0x30: "MCR", 0x34: "END",
}
_BASIC_INFERRED = {0x03, 0x09, 0x0F, 0x13, 0x25, 0x26}   # PLS/PLF: 매뉴얼 순서 OUT·SET·RST·PLS·PLF·FF (FF=27 확인)

# 비교 접점 (그룹 0x40): 기능 = 크기(0 16비트 / 1 32비트 D / 2 실수 E) × 6 + 연산자, 마지막 바이트 = LD/AND/OR
_CMP_OPS = ["=", "<>", ">", ">=", "<", "<="]
_CMP_SIZE = ["", "D", "E"]
_CMP_KIND = {0x10: "LD", 0x11: "AND", 0x12: "OR"}
_CMP_SEEN = {0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x0E, 0x0F, 0x10}

# 응용 명령 (그룹, 기능) → 이름. 기능 번호는 매뉴얼의 명령 순서와 맞는다(MOV 0, DMOV 1, EMOV 2 … BMOV 6, FMOV 7)
_APP = {
    (0x49, 0x00): "+", (0x49, 0x01): "+", (0x49, 0x02): "-", (0x49, 0x03): "-",
    (0x49, 0x04): "D+", (0x49, 0x05): "D+", (0x49, 0x06): "D-", (0x49, 0x07): "D-",
    (0x49, 0x08): "*", (0x49, 0x09): "D*", (0x49, 0x0A): "/", (0x49, 0x0B): "D/",
    (0x49, 0x1C): "E+", (0x49, 0x1D): "E+", (0x49, 0x1E): "E-", (0x49, 0x1F): "E-",
    (0x49, 0x20): "E*", (0x49, 0x21): "E/",
    (0x4A, 0x00): "INC", (0x4A, 0x01): "DINC", (0x4A, 0x02): "DEC", (0x4A, 0x03): "DDEC",
    (0x4B, 0x00): "BCD", (0x4B, 0x01): "DBCD", (0x4B, 0x02): "BIN", (0x4B, 0x03): "DBIN",
    (0x4B, 0x04): "INT", (0x4B, 0x05): "DINT", (0x4B, 0x06): "FLT", (0x4B, 0x07): "DFLT",
    (0x4C, 0x00): "MOV", (0x4C, 0x01): "DMOV", (0x4C, 0x02): "EMOV", (0x4C, 0x03): "$MOV", (0x4C, 0x06): "BMOV", (0x4C, 0x07): "FMOV",
    (0x51, 0x02): "BSFR", (0x51, 0x03): "BSFL",
}
_APP_SEEN = {
    (0x49, 0x01), (0x49, 0x03), (0x49, 0x08), (0x49, 0x0A), (0x49, 0x1D), (0x49, 0x1F), (0x49, 0x20), (0x49, 0x21),
    (0x4A, 0x00), (0x4B, 0x04), (0x4B, 0x06),
    (0x4C, 0x00), (0x4C, 0x02), (0x4C, 0x06), (0x4C, 0x07), (0x51, 0x03),
}
PULSE_FLAG = 0x02

# 디바이스 코드(MC 프로토콜 코드) → (이름, 16진수 번호 여부)
_DEVICES = {
    0x9C: ("X", True), 0x9D: ("Y", True), 0x90: ("M", False), 0x91: ("SM", False), 0x92: ("L", False),
    0x93: ("F", False), 0x94: ("V", False), 0xA0: ("B", True), 0xA1: ("SB", True), 0xA2: ("DX", True),
    0xA3: ("DY", True), 0xA8: ("D", False), 0xA9: ("SD", False), 0xAF: ("R", False), 0xB0: ("ZR", False),
    0xB4: ("W", True), 0xB5: ("SW", True), 0xC0: ("T", False), 0xC1: ("T", False), 0xC2: ("T", False),
    0xC3: ("C", False), 0xC4: ("C", False), 0xC5: ("C", False), 0xC6: ("ST", False), 0xC7: ("ST", False),
    0xC8: ("ST", False), 0xCC: ("Z", False), 0xD2: ("N", False),
}
_CONST_K, _CONST_K32, _CONST_H, _CONST_E, _CONST_STR = 0xE8, 0xE9, 0xEA, 0xEC, 0xEE
_MOD_INDEX, _MOD_DIGIT, _MOD_BIT = 0xF0, 0xF1, 0xF2

FRAME_STATEMENT, FRAME_NOTE = 0x80, 0x82


def _hex(n: int) -> str:
    """GX 표기 — 대문자, 첫 글자가 영문이면 앞에 0 (X0A, H0FF02)"""
    t = f"{n:X}"
    return "0" + t if t[0].isalpha() else t


def _float_text(v: float) -> str:
    t = f"{v:.7g}"
    return t


# =============================================
# 결과
# =============================================
@dataclass
class Program:
    name: str                       # POU 이름 (예: 01_MAIN)
    rows: list                      # [Step No., Line Statement, Instruction, I/O(Device), Blank, PI Statement, Note]
    instruction_count: int = 0
    unknown: dict = field(default_factory=dict)    # 이름 → 건수
    inferred: dict = field(default_factory=dict)   # 이름 → 건수 (추정 코드로 해석한 명령)

    @property
    def category_code(self) -> str:
        """분류 코드 — 앞의 순번("01_")을 뗀다. CSV로 올린 분류(MAIN/ALARM/DATA)와 같게"""
        code = re.sub(r"^\d+_?(?=[A-Za-z])", "", self.name).strip().upper()     # 01_MAIN·01AUTO → MAIN·AUTO
        if not re.fullmatch(r"[A-Z0-9_\-]{1,30}", code):
            # 한글 등 — 분류 코드는 영문·숫자만 되므로 이름에서 고정된 코드를 만든다(다시 올려도 같은 분류)
            import hashlib
            code = "PRG_" + hashlib.md5(self.name.encode("utf-8")).hexdigest()[:6].upper()
        return code


def unique_category_codes(programs) -> list:
    """프로젝트 안에서 분류 코드가 겹치지 않게 한다 (2026-12-15).
    ⚠️ 예: VW#2 프로젝트의 '1MAIN'(본 프로그램)과 'MAIN'(명령 1개)이 둘 다 MAIN 이 되어 작은 쪽이 본 프로그램을 덮어썼다.
    ✅ 겹치는 프로그램은 순번을 떼지 않은 이름(1MAIN, MAIN)을 코드로 쓴다 — 다시 올려도 같은 코드가 나온다."""
    base = [p.category_code for p in programs]
    out = []
    for p, code in zip(programs, base):
        if base.count(code) > 1:
            full = re.sub(r"[^A-Z0-9_\-]", "_", p.name.strip().upper())[:30]
            code = full if re.fullmatch(r"[A-Z0-9_\-]{1,30}", full) else code
        out.append(code)
    # 이름을 그대로 써도 겹치면(드묾) 뒤에 번호를 붙인다
    seen = {}
    for i, code in enumerate(out):
        if code in seen:
            seen[code] += 1
            out[i] = f"{code[:27]}_{seen[code]}"
        else:
            seen[code] = 1
    return out


@dataclass
class Project:
    cpu: str
    programs: list
    comments: dict                  # 디바이스 → 코멘트

    @property
    def plc_information(self) -> str:
        m = self.cpu.upper()
        if m.startswith("Q"):
            return f"QCPU (Q mode) {self.cpu}"
        if m.startswith("L"):
            return f"LCPU {self.cpu}"
        return self.cpu


# =============================================
# 프로그램(.pou) 해석
# =============================================
def _frames(data: bytes) -> list:
    i = data.find(b"\xff\xff\xff\xff")
    if i < 0:
        raise GxwError("프로그램 본문을 찾지 못했습니다.")
    i += 4
    out = []
    while i < len(data) and data[i]:
        n = data[i]
        if n < 3 or i + n > len(data) or data[i + n - 1] != n:
            raise GxwError("프로그램 본문 형식이 예상과 다릅니다.")
        out.append(data[i + 1:i + n - 1])
        i += n
    return out


def _operand(body: bytes, mods: dict) -> str:
    code, raw = body[0], body[1:]
    if code in (_CONST_K, _CONST_K32):
        return "K" + str(int.from_bytes(raw, "little", signed=True))
    if code == _CONST_H:
        return "H" + _hex(int.from_bytes(raw, "little"))
    if code == _CONST_E and len(raw) == 4:
        return "E" + _float_text(struct.unpack("<f", raw)[0])
    if code == _CONST_STR:
        return '"' + raw.split(b"\0")[0].decode("cp949", "replace") + '"'
    dev = _DEVICES.get(code)
    if dev is None:
        return f"?{code:02X}:{raw.hex().upper()}"
    name, is_hex = dev
    num = int.from_bytes(raw, "little")
    text = name + (_hex(num) if is_hex else str(num))
    if _MOD_DIGIT in mods:
        text = f"K{mods[_MOD_DIGIT]}{text}"
    if _MOD_BIT in mods:
        text = f"{text}.{mods[_MOD_BIT]:X}"
    if _MOD_INDEX in mods:
        text = f"{text}Z{mods[_MOD_INDEX]}"
    return text


def _instruction_name(body: bytes):
    """(이름, 추정 여부, 알 수 없음 여부)"""
    k = body[0]
    if k < 0x40:
        name = _BASIC.get(k)
        if name is None:
            return f"?{k:02X}", False, True
        return name, k in _BASIC_INFERRED, False
    if len(body) < 3:
        return f"?{k:02X}", False, True
    func = body[2]
    if k == 0x40:
        kind = _CMP_KIND.get(body[3]) if len(body) >= 4 else None
        size, op = divmod(func, 6)
        if kind is None or size >= len(_CMP_SIZE):
            return f"?{k:02X}{func:02X}", False, True
        return kind + _CMP_SIZE[size] + _CMP_OPS[op], func not in _CMP_SEEN, False
    name = _APP.get((k, func))
    if name is None:
        return f"?{k:02X}{func:02X}", False, True
    if len(body) >= 4 and body[3] == PULSE_FLAG:
        name += "P"
    return name, (k, func) not in _APP_SEEN, False


def _steps(body: bytes) -> int:
    return body[1] if len(body) >= 2 else 1


def parse_program(name: str, data: bytes) -> Program:
    rows, unknown, inferred = [], {}, {}
    step, count = 0, 0
    pending = None          # (이름, 시작 스텝, 피연산자들)
    mods = {}

    def flush():
        nonlocal pending
        if pending is None:
            return
        instr, at, ops = pending
        rows.append([str(at), "", instr, ops[0] if ops else "", "", "", ""])
        rows.extend(["", "", "", o, "", "", ""] for o in ops[1:])
        pending = None

    for body in _frames(data):
        k = body[0]
        if k in (FRAME_STATEMENT, FRAME_NOTE) or 0x80 <= k < 0x90:
            flush()
            text = body[2:].split(b"\0")[0].decode("cp949", "replace")
            if k == FRAME_NOTE:
                rows.append(["", "", "", "", "", "", text])
            else:
                rows.append([str(step), text, "", "", "", "", ""])
            step += _steps(body)
            continue
        if k >= 0x90:
            if pending is None:
                raise GxwError("명령 없이 피연산자가 나왔습니다.")
            if k in (_MOD_INDEX, _MOD_DIGIT, _MOD_BIT):
                mods[k] = body[1]
                continue
            pending[2].append(_operand(body, mods))
            mods = {}
            continue
        flush()
        instr, guessed, unk = _instruction_name(body)
        if unk:
            unknown[instr] = unknown.get(instr, 0) + 1
        elif guessed:
            inferred[instr] = inferred.get(instr, 0) + 1
        pending = (instr, step, [])
        step += _steps(body)
        count += 1
    flush()
    return Program(name, rows, count, unknown, inferred)


# =============================================
# 코멘트(.qcd) 해석
# =============================================
def parse_comments(data: bytes) -> dict:
    try:
        n = struct.unpack_from("<H", data, 0x3A)[0]
        p = 0x3C
        ranges = []
        for _ in range(n):
            ranges.append(struct.unpack_from("<HII", data, p))
            p += 10
        out = {}
        for code, start, cnt in ranges:
            for j in range(cnt):
                _, ln = struct.unpack_from("<II", data, p)
                p += 8
                units = struct.unpack_from(f"<{ln}H", data, p)
                p += 2 * ln
                if any(u > 0xFF for u in units):
                    text = "".join(chr(u) for u in units).split("\0")[0]
                else:
                    text = bytes(units).split(b"\0")[0].decode("cp949", "replace")
                dev = _DEVICES.get(code)
                if dev and text.strip():
                    name, is_hex = dev
                    num = start + j
                    out[name + (_hex(num) if is_hex else str(num))] = text.strip()
        return out
    except struct.error as e:
        raise GxwError("디바이스 코멘트 형식이 예상과 다릅니다.") from e


# =============================================
# 프로젝트(.gxw)
# =============================================
_ITEM_RE = re.compile(r"<iID>(\d+)</iID>\s*<szName>([^<]*)</szName>", re.S)


def _cpu_model(data: bytes) -> str:
    m = re.search(rb"((?:[A-Z0-9]\x00){4,24})\x00\x00", data[:256])
    return m.group(1).decode("utf-16-le") if m else ""


def read_project(content: bytes) -> Project:
    if olefile is None:
        raise GxwError("서버에 olefile 이 설치되어 있지 않습니다.")
    if not content or not olefile.isOleFile(io.BytesIO(content)):
        raise GxwError("GX Works2 프로젝트(.gxw) 파일이 아닙니다.")
    try:
        outer = olefile.OleFileIO(io.BytesIO(content))
        if not outer.exists("_hdb") or not outer.exists("projectdatalist.xml"):
            raise GxwError("GX Works2 프로젝트 구조가 아닙니다. (GX Works3 .gx3 / GX Developer 는 아직 지원하지 않습니다)")
        items = outer.openstream("projectdatalist.xml").read().decode("utf-8", "replace")
        inner = olefile.OleFileIO(io.BytesIO(outer.openstream("_hdb").read()))
    except GxwError:
        raise
    except Exception as e:
        raise GxwError("프로젝트 파일을 열지 못했습니다.") from e

    def stream(iid):
        return inner.openstream(str(iid)).read() if inner.exists(str(iid)) else None

    programs, comments, cpu = [], {}, ""
    for iid, name in _ITEM_RE.findall(items):
        if name.endswith(".Program.pou"):
            data = stream(iid)
            if data:
                programs.append(parse_program(name[: -len(".Program.pou")], data))
        elif name.upper().endswith(".QCD") and not comments:
            data = stream(iid)
            if data:
                comments = parse_comments(data)
        elif name.endswith(".prj") and not cpu:
            data = stream(iid)
            cpu = _cpu_model(data) if data else ""
    if not programs:
        raise GxwError("프로젝트에서 래더 프로그램을 찾지 못했습니다.")
    return Project(cpu, programs, comments)


# =============================================
# CSV 글 만들기 (GX Works 내보내기와 같은 모양, LadderCsvReader 가 그대로 읽는다)
# =============================================
CSV_HEADER = ["Step No.", "Line Statement", "Instruction", "I/O(Device)", "Blank", "PI Statement", "Note"]


def _q(cell: str) -> str:
    return '"' + str(cell).replace('"', '""') + '"'


def to_csv_text(project: Project, program: Program, project_name: str = "") -> str:
    lines = [
        _q(project_name or "(Untitled Project)"),
        "\t".join([_q("PLC Information:"), _q(project.plc_information)]),
        "\t".join(_q(c) for c in CSV_HEADER),
    ]
    lines += ["\t".join(_q(c) for c in r) for r in program.rows]
    return "\r\n".join(lines) + "\r\n"
