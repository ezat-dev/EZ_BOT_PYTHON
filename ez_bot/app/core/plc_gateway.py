"""
plc_gateway.py
===============
PLC 값 읽기의 유일한 관문 — C# PLC API(POST {PLC_API_URL}/api/ezat_bot/read)를 부르는 곳은 여기 한 군데뿐.
기준 문서: ez_bot_master/md/plc-flow-contract.md §2, §3 (2026-10-23 결정 D1~D12)

하는 일
  - 보내기 전 정리: 대문자·앞의 0 제거·중복 제거, 해석할 수 없는 형식은 보내지 않음, 상수(K/H/E)는 직접 해석
  - 주소 오류(0xC056, 형식 오류)가 난 주소는 차단 목록에 넣어 일정 시간 다시 보내지 않음
  - 모든 요청에 카나리 SM400(항상 ON)·SM401(항상 OFF)을 같이 보내 응답을 믿을 수 있는지 확인
  - 응답 정규화(§2-3) + 주소 검증(X/Y/B/W/SB/SW는 16진수, 그 외 10진수, PLC_ADDRESS_CHECK=block|warn)
  - PLC별 최소 간격(5초)·캐시, 동시 요청 합치기, 호출 간 최소 간격(3초)
  - 오류 뒤 복구: 정리 호출(SM400, 결과 버림) → 대기 → 카나리 확인 → 재개 / 실패하면 대기 2배 (최대 60초)

⚠️ 읽기 전용 — 이 모듈은 PLC에 값을 쓰는 API를 절대 호출하지 않는다.
⚠️ 상태(캐시·차단 목록·복구)는 프로세스 메모리에 있다. uvicorn을 --workers 여러 개로 띄우면
   프로세스마다 따로 돌아서 "PLC당 5초에 1번"이 깨진다 — 단일 프로세스 전제.
⚠️ C#의 오류 원문에는 PLC 이름과 내부 IP:포트가 들어 있다. 원문은 로그에만 남기고,
   이 모듈이 돌려주는 결과에는 분류된 메시지(MSG_*)만 넣는다.
"""
import asyncio
import inspect
import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import httpx

from app.core.ladder_eval import is_const_text, parse_const


# =============================================
# 화면(브라우저)으로 나가는 메시지 — C# 원문 대신 이것만 내보낸다
# =============================================
MSG_READ_FAILED   = "읽기 실패"
MSG_ADDRESS_ERROR = "읽기 불가 (주소 오류)"
MSG_UNSTABLE      = "통신 불안정 — 잠시 후 다시 시도"

REASON_READ_FAILED   = "read_failed"
REASON_ADDRESS_ERROR = "address_error"
REASON_BLOCKED       = "blocked"
REASON_UNCERTAIN     = "uncertain"
REASON_ADDR_MISMATCH = "addr_mismatch"

_REASON_MESSAGE = {
    REASON_READ_FAILED:   MSG_READ_FAILED,
    REASON_ADDRESS_ERROR: MSG_ADDRESS_ERROR,
    REASON_BLOCKED:       MSG_ADDRESS_ERROR,
    REASON_UNCERTAIN:     MSG_READ_FAILED,
    REASON_ADDR_MISMATCH: MSG_READ_FAILED,
}

READ_PATH = "/api/ezat_bot/read"

# ✅ 카나리 — 미쓰비시 특수 릴레이. SM400은 항상 ON, SM401은 항상 OFF라서 응답이 어긋났는지 바로 알 수 있다.
CANARY = {"SM400": True, "SM401": False}


# =============================================
# 설정 (.env)
# =============================================
def _log(msg: str):
    print(f"[PLC] {datetime.now():%Y-%m-%d %H:%M:%S} {msg}")


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        _log(f"⚠️ 설정 {name} 값이 숫자가 아니라 기본값 {default} 사용")
        return default


@dataclass
class PlcSettings:
    api_url: Optional[str] = None           # PLC_API_URL — 경로 없는 기본 주소 (예: http://<C# 서버 IP>:5050)
    timeout_sec: float = 5.0                # 첫 호출이 2초 걸린 적이 있음 (계약서 2-0b 5번) → 5초 이상
    connect_timeout_sec: float = 2.0
    address_check: str = "block"            # block(기본) | warn(내부 테스트 서버용)
    min_interval_sec: float = 5.0           # 같은 PLC 보통 읽기의 최소 간격
    call_gap_sec: float = 3.0               # 같은 PLC로 가는 C# 호출 사이 최소 간격 (정리 호출 제외)
    recovery_wait_sec: float = 3.0
    recovery_max_sec: float = 60.0
    address_block_sec: float = 3600.0
    max_addresses: int = 100                # 임시 상한 (계약서 2-0b 5번)
    allowed_instr_sets: tuple = ("MELSEC_Q",)
    plc_info_cache_sec: float = 60.0
    recovery_idle_stop_sec: float = 600.0   # 요청이 이만큼 없으면 복구 확인을 멈춤 (다음 요청 때 다시 시작)

    @classmethod
    def from_env(cls) -> "PlcSettings":
        mode = (os.getenv("PLC_ADDRESS_CHECK") or "block").strip().lower()
        if mode not in ("block", "warn"):
            _log(f"⚠️ PLC_ADDRESS_CHECK 값 '{mode}'을 알 수 없어 block으로 동작")
            mode = "block"
        instr = os.getenv("PLC_ALLOWED_INSTR_SETS") or "MELSEC_Q"
        return cls(
            api_url=(os.getenv("PLC_API_URL") or "").strip() or None,
            timeout_sec=_env_float("PLC_API_TIMEOUT_SEC", 5.0),
            address_check=mode,
            min_interval_sec=_env_float("PLC_MIN_INTERVAL_SEC", 5.0),
            call_gap_sec=_env_float("PLC_CALL_GAP_SEC", 3.0),
            recovery_wait_sec=_env_float("PLC_RECOVERY_WAIT_SEC", 3.0),
            recovery_max_sec=_env_float("PLC_RECOVERY_MAX_SEC", 60.0),
            address_block_sec=_env_float("PLC_ADDRESS_BLOCK_SEC", 3600.0),
            max_addresses=int(_env_float("PLC_MAX_ADDRESSES", 100)),
            allowed_instr_sets=tuple(s.strip().upper() for s in instr.split(",") if s.strip()),
        )


# =============================================
# 주소 해석
# =============================================
# ✅ 미쓰비시 Q/L/iQ-R 기준. X/Y/B/W/SB/SW는 16진수, 그 외는 10진수.
#    ⚠️ C#은 X/Y를 "8진수로 읽을 수 있으면 8진수"로 읽는 문제가 있다 (계약서 2-0) → 응답의 address를 검증한다.
HEX_DEVICES = ("SB", "SW", "X", "Y", "B", "W")
DEC_DEVICES = ("SM", "SD", "ZR", "M", "L", "F", "V", "S", "T", "C", "D", "R")
_DEVICES_LONGEST_FIRST = sorted(HEX_DEVICES + DEC_DEVICES, key=len, reverse=True)
_HEX_BODY = re.compile(r"[0-9A-F]{1,6}")
_DEC_BODY = re.compile(r"[0-9]{1,7}")

# 응답의 device 값을 확인한 디바이스만 검사한다 (C190 → "CS", T800 → "TS" 는 실제 응답에서 확인됨).
# 나머지(SM, B, W 등)는 C#이 어떤 이름을 주는지 확인하지 못해서 번호만 검사한다.
_RESPONSE_DEVICE = {"X": "X", "Y": "Y", "M": "M", "D": "D", "C": "CS", "T": "TS"}


@dataclass(frozen=True)
class Address:
    device: str
    number: int

    @property
    def is_hex(self) -> bool:
        return self.device in HEX_DEVICES

    @property
    def text(self) -> str:
        """C#에 보내는 표기 — 대문자, 앞의 0 없음 (X048 → X48, X0A8 → XA8)"""
        return f"{self.device}{self.number:X}" if self.is_hex else f"{self.device}{self.number}"


def parse_address(raw) -> Optional[Address]:
    """'x048' → Address('X', 0x48). 해석할 수 없으면 None (예: Q5, D100.5)."""
    t = str(raw or "").strip().upper()
    for dev in _DEVICES_LONGEST_FIRST:
        if t.startswith(dev):
            body = t[len(dev):]
            if dev in HEX_DEVICES:
                return Address(dev, int(body, 16)) if _HEX_BODY.fullmatch(body) else None
            return Address(dev, int(body)) if _DEC_BODY.fullmatch(body) else None
    return None


# =============================================
# C# 오류 문구 분류 (결정 D1, 계약서 §3 ※ 표)
# =============================================
# ⚠️ 지금은 한글 문구로만 구분할 수 있다. C#에 구조화된 code가 생기면(계약서 2-2 5번) 그쪽을 우선해야 한다.
#    알 수 없는 문구는 복구 쪽(안전한 쪽)으로 분류하므로, 문구가 바뀌어도 위험하게 틀리지는 않는다.
ERR_COOLDOWN = "cooldown"     # 연결 쿨다운 — 복구
ERR_FRAME    = "frame"        # 0x00D0/0xD000/0xFF00 — 응답 프레임이 어긋난 것으로 보임 — 복구
ERR_PLC_CODE = "plc_code"     # 그 밖의 PLC 종료 코드 오류 (0xC056 등) — 복구
ERR_NO_VALUE = "no_value"     # "PLC 응답에 값이 없습니다." — C# 쪽 오류, 다음 요청에 영향 없음 — 복구 안 함
ERR_FORMAT   = "format"       # "주소 형식을 해석할 수 없습니다." — 복구 안 함
ERR_UNKNOWN  = "unknown"      # 처음 보는 문구 — 복구 (안전한 쪽)

_NO_RECOVERY_KINDS = {ERR_NO_VALUE, ERR_FORMAT}
_FRAME_CODES = {"0X00D0", "0XD000", "0XFF00"}
_CODE_RE = re.compile(r"에러코드\s*:\s*(0x[0-9A-Fa-f]+)")
ADDRESS_ERROR_CODE = "0XC056"   # 범위 밖 주소


def classify_error(text) -> tuple:
    """C# errors[].error 문구 → (분류, PLC 종료 코드 또는 None)"""
    t = str(text or "")
    if "쿨다운" in t or "최근 연결 실패" in t:
        return ERR_COOLDOWN, None
    m = _CODE_RE.search(t)
    if m:
        code = m.group(1).upper()
        return (ERR_FRAME if code in _FRAME_CODES else ERR_PLC_CODE), code
    if "PLC 응답에 값이 없습니다" in t:
        return ERR_NO_VALUE, None
    if "주소 형식을 해석할 수 없습니다" in t:
        return ERR_FORMAT, None
    return ERR_UNKNOWN, None


# =============================================
# 정규화 (계약서 §2-3)
# =============================================
def normalize_entry(entry) -> Optional[dict]:
    """C# values[주소] 한 개 → 내부 형식. 해석할 수 없는 모양이면 None."""
    if not isinstance(entry, dict):
        return None
    typ = str(entry.get("type") or "").upper()
    if typ == "BIT":
        on = entry.get("on")
        if on is None:
            on = entry.get("value") == 1
        return {"ok": True, "on": bool(on)}
    if typ in ("COUNTER", "TIMER"):
        # ✅ on = 접점 상태, current = 현재값. value는 의미를 확인하지 못해 쓰지 않는다 (계약서 2-0b 6번)
        if entry.get("on") is None or entry.get("current") is None:
            return None
        return {"ok": True, "on": bool(entry["on"]), "current": entry["current"]}
    if typ == "WORD":
        # ⚠️ value/raw 의미(부호, 스케일)를 확인하기 전까지 비교 판정에 쓰지 않는다 (결정 D5)
        return {"ok": True, "value": entry.get("value"), "judgeable": False}
    if typ == "CONST":
        return {"ok": True, "value": entry.get("value")}
    return None


def check_address(addr: Address, entry: dict) -> tuple:
    """(맞는지, 기대 번호, 응답 번호). 응답에 address가 없으면 검증할 수 없으므로 불일치로 본다."""
    returned = entry.get("address")
    try:
        returned_num = int(returned)
    except (TypeError, ValueError):
        return False, addr.number, returned
    ok = returned_num == addr.number
    expected_dev = _RESPONSE_DEVICE.get(addr.device)
    dev = entry.get("device")
    if ok and expected_dev and dev is not None and str(dev).upper() != expected_dev:
        ok = False
    return ok, addr.number, returned_num


def _fail(reason: str) -> dict:
    return {"ok": False, "reason": reason, "message": _REASON_MESSAGE[reason]}


# =============================================
# 결과
# =============================================
@dataclass
class ReadResult:
    status: int     # HTTP 상태 (200 / 400 / 503)
    body: dict


def _error_result(status: int, error: str, message: str) -> ReadResult:
    return ReadResult(status, {"ok": False, "error": error, "message": message})


@dataclass
class _Outcome:
    kind: str                                    # "ok" | "unreachable" | "recovering"
    entries: dict = field(default_factory=dict)  # 주소 표기 → 정규화 결과
    read_at: Optional[str] = None


class _Batch:
    """한 번의 C# 호출에 묶이는 주소들 — 기다리는 요청들은 같은 future 결과를 나눠 쓴다 (동시 요청 합치기)"""
    def __init__(self):
        self.addrs: dict = {}
        self.future = asyncio.get_running_loop().create_future()


class _PlcState:
    def __init__(self):
        self.cache: dict = {}            # 주소 → (정규화 결과, readAt, 읽은 시각 mono)
        self.last_good: dict = {}        # 주소 → (정상 값, readAt) — "불확실"일 때 흐리게 보여줄 직전 값
        self.last_read_mono = None       # 마지막 보통 읽기를 보낸 시각
        self.last_call_mono = None       # 마지막 C# 호출 시각 (정리 호출·카나리 확인 포함)
        self.open_batch: Optional[_Batch] = None
        self.inflight: Optional[_Batch] = None
        self.batch_task = None
        self.recovering = False
        self.recovery_until = 0.0
        self.recovery_task = None
        self.last_request_mono = 0.0


# =============================================
# 관문
# =============================================
def _lookup_plc_from_db(plc_code: str):
    from app.core.db_query import execute_query
    rows = execute_query(
        "SELECT plc_code, instr_set, value_source FROM ez_bot_mes.bot_adm_plc WHERE plc_code = :c AND use_yn = 'Y'",
        {"c": plc_code},
    )
    return rows[0] if rows else None


# 값 출처 (bot_adm_plc.value_source) — BIGDATA 면 C# 대신 EZ BigData 수집기 현재값을 읽는다 (2026-11-28)
SOURCE_BIGDATA = "BIGDATA"
# 수집기는 타이머·카운터를 접점(TS/CS/STS)과 현재값(TN/CN/STN)으로 나눠 수집한다
_BIGDATA_TIMER = {"T": ("TS", "TN"), "C": ("CS", "CN"), "ST": ("STS", "STN")}


class PlcGateway:
    def __init__(self, settings: PlcSettings = None, *, transport=None, now=None, sleep=None, plc_lookup=None,
                 bigdata=None):
        # ✅ now/sleep/transport/plc_lookup/bigdata 는 테스트에서 바꿔 끼우기 위한 것 (실제 시간·네트워크·DB 없이 검증)
        self.settings = settings or PlcSettings.from_env()
        self._bigdata = bigdata
        self._transport = transport
        self._now = now or time.monotonic
        self._sleep = sleep or asyncio.sleep
        self._plc_lookup = plc_lookup or _lookup_plc_from_db
        self._client = None
        self._states: dict = {}
        self._blocked: dict = {}         # (plcCode, 주소) → 해제 시각
        self._plc_info: dict = {}        # plcCode → (조회 결과, 조회 시각)
        self._seen_unknown: set = set()

    # ---------------------------------------------
    # 공개 함수 — 관리 화면 경로(/api/plc/read)와 챗봇 흐름이 같이 쓴다
    # ---------------------------------------------
    async def read(self, plc_code, addresses, user: str = None) -> ReadResult:
        s = self.settings
        if not isinstance(plc_code, str) or not plc_code.strip():
            return _error_result(400, "bad_request", "plcCode가 필요합니다.")
        if (not isinstance(addresses, list) or not addresses
                or not all(isinstance(a, str) and a.strip() for a in addresses)):
            return _error_result(400, "bad_request", "addresses는 주소 문자열 목록이어야 합니다.")
        plc_code = plc_code.strip()
        keys = list(dict.fromkeys(a.strip() for a in addresses))
        if len(keys) > s.max_addresses:
            return _error_result(400, "too_many_addresses", f"한 번에 {s.max_addresses}개까지 읽을 수 있습니다.")

        try:
            info = await self._get_plc_info(plc_code)
        except Exception as e:
            _log(f"PLC 정보 조회 실패 plc={plc_code}: {e}")
            return _error_result(503, "plc_lookup_failed", MSG_READ_FAILED)
        if not info:
            return _error_result(400, "plc_not_found", "등록되지 않았거나 사용하지 않는 PLC입니다.")
        instr = str(info.get("instr_set") or "").strip().upper()
        if instr not in s.allowed_instr_sets:
            _log(f"지원하지 않는 PLC 기종 plc={plc_code} instr_set={instr or '-'}")
            return _error_result(400, "plc_not_supported", "지원하지 않는 PLC입니다.")

        if str(info.get("value_source") or "").strip().upper() == SOURCE_BIGDATA:
            return await self._read_bigdata(plc_code, keys, user)
        if not s.api_url:
            _log("⚠️ PLC_API_URL 이 설정되지 않아 읽기를 거부함")
            return _error_result(503, "plc_not_configured", MSG_UNSTABLE)

        state = self._state(plc_code)
        state.last_request_mono = self._now()

        # ✅ 보내기 전 정리 — 상수는 직접 해석, 해석 불가·차단 주소는 보내지 않는다
        local, to_read = {}, {}
        for key in keys:
            if is_const_text(key):
                v = parse_const(key)
                local[key] = {"ok": True, "value": v} if v is not None else _fail(REASON_ADDRESS_ERROR)
                continue
            addr = parse_address(key)
            if addr is None:
                _log(f"해석할 수 없는 주소라 보내지 않음 plc={plc_code} 주소={key}")
                local[key] = _fail(REASON_ADDRESS_ERROR)
            elif self._is_blocked(plc_code, addr.text):
                local[key] = _fail(REASON_BLOCKED)
            else:
                to_read[key] = addr

        _log(f"읽기 요청 plc={plc_code} user={user or '-'} 주소 {len(keys)}개 (보낼 것 {len(to_read)}개)")

        if not to_read:
            body = self._body(True, plc_code, None, False, self._retry_after(state), state, local)
            return ReadResult(200, body)

        needed = {addr.text: addr for addr in to_read.values()}
        outcome, from_cache = await self._obtain(plc_code, state, needed)

        values = dict(local)
        for key, addr in to_read.items():
            if outcome.kind == "ok":
                values[key] = dict(outcome.entries[addr.text])
            elif self._is_blocked(plc_code, addr.text):
                values[key] = _fail(REASON_BLOCKED)
            else:
                values[key] = self._uncertain(state, addr.text)
        values = {k: values[k] for k in keys}

        body = self._body(outcome.kind == "ok", plc_code, outcome.read_at, from_cache,
                          self._retry_after(state), state, values)
        if outcome.kind == "ok":
            _log(f"읽기 완료 plc={plc_code} fromCache={from_cache}")
            return ReadResult(200, body)

        # ⚠️ 통신 실패 / 복구 중 — 직전 값은 "불확실"로만 돌려준다 (계약서 §2-4, §3)
        body["error"] = "plc_unreachable" if outcome.kind == "unreachable" else "plc_recovering"
        body["message"] = MSG_UNSTABLE
        last = {k: v["last"] for k, v in values.items() if isinstance(v, dict) and "last" in v}
        body["lastValues"] = last
        stamps = [v["lastReadAt"] for v in values.values() if isinstance(v, dict) and v.get("lastReadAt")]
        body["lastReadAt"] = max(stamps) if stamps else None
        return ReadResult(503, body)

    # ---------------------------------------------
    # 값 출처 BIGDATA — EZ BigData 수집기 현재값 (2026-11-28)
    # 수집기가 PLC를 계속 읽고 있으므로 C#의 최소 간격·카나리·복구 절차는 쓰지 않는다(수집기 메모리 조회라 가볍다).
    # quality≠0(통신 끊김·범위 밖·지연)·notCollected(수집 안 함)는 판정에서 빼도록 실패 모양으로 돌려준다.
    # ---------------------------------------------
    async def _read_bigdata(self, plc_code: str, keys: list, user: str = None) -> ReadResult:
        from app.core import bigdata_client as bd
        client = self._bigdata or bd.get_bigdata_client()

        local, plan = {}, {}           # plan: 요청 키 → (주소, 현재값 주소 또는 None)
        for key in keys:
            if is_const_text(key):
                v = parse_const(key)
                local[key] = {"ok": True, "value": v} if v is not None else _fail(REASON_ADDRESS_ERROR)
                continue
            addr = parse_address(key)
            if addr is None:
                local[key] = _fail(REASON_ADDRESS_ERROR)
                continue
            pair = _BIGDATA_TIMER.get(addr.device)
            if pair:
                plan[key] = (f"{pair[0]}{addr.number}", f"{pair[1]}{addr.number}")
            else:
                plan[key] = (addr.text, None)

        _log(f"수집기 읽기 plc={plc_code} user={user or '-'} 주소 {len(keys)}개 (보낼 것 {len(plan)}개)")
        state = self._state(plc_code)
        if not plan:
            return ReadResult(200, self._body(True, plc_code, None, False, 0, state, local) | {"source": SOURCE_BIGDATA})

        wanted = list(dict.fromkeys(a for pair in plan.values() for a in pair if a))
        try:
            plc = await client.find_plc(plc_code)
            if plc is None:
                _log(f"⚠️ 수집기 hierarchy 에 PLC 코드가 없음 plc={plc_code}")
                return _error_result(400, "plc_not_in_collector", "수집기에 등록되지 않은 PLC입니다.")
            data = await client.values(plc["equipId"], wanted)
        except bd.BigDataError as e:
            _log(f"수집기 읽기 실패 plc={plc_code} 분류={e.kind}")
            values = dict(local)
            values.update({k: _fail(REASON_READ_FAILED) for k in plan})
            body = self._body(False, plc_code, None, False, 0, state, {k: values[k] for k in keys})
            body.update(error="bigdata_unreachable", message=MSG_UNSTABLE, source=SOURCE_BIGDATA)
            return ReadResult(503, body)

        rows = data["values"]
        values = dict(local)
        stamps = []
        for key, (main, cur) in plan.items():
            row = rows.get(main)
            values[key] = bd.normalize_timer(row, rows.get(cur)) if cur else bd.normalize_value(row)
            if row and row.get("ts"):
                stamps.append(row["ts"])
        read_at = bd.epoch_ms_to_iso(max(stamps) if stamps else data.get("now"))
        body = self._body(True, plc_code, read_at, False, 0, state, {k: values[k] for k in keys})
        body["source"] = SOURCE_BIGDATA
        if data.get("plc") and data["plc"].get("connected") is False:
            body["warnings"].append("수집기가 이 PLC와 연결되어 있지 않습니다 — 마지막으로 읽은 값입니다")
        missing = [k for k, v in values.items() if isinstance(v, dict) and v.get("reason") == "not_collected"]
        if missing:
            body["warnings"].append(f"수집하지 않는 주소 {len(missing)}개: {', '.join(missing[:10])}"
                                    f"{' …' if len(missing) > 10 else ''}")
        _log(f"수집기 읽기 완료 plc={plc_code} readAt={read_at} 수집 안 함 {len(missing)}개")
        return ReadResult(200, body)

    # ---------------------------------------------
    # 캐시 / 최소 간격 / 동시 요청 합치기
    # ---------------------------------------------
    async def _obtain(self, plc, state: _PlcState, needed: dict):
        s = self.settings
        while True:
            now = self._now()
            if state.recovering:
                self._ensure_recovery_task(plc, state)
                return _Outcome("recovering"), False

            # ✅ 최소 간격 안이고 요청 주소가 모두 캐시에 있으면 C#을 부르지 않는다
            cached = [state.cache.get(t) for t in needed]
            if all(c is not None and now - c[2] < s.min_interval_sec for c in cached):
                stamps = [c[1] for c in cached if c[1]]
                entries = {t: c[0] for t, c in zip(needed, cached)}
                return _Outcome("ok", entries, min(stamps) if stamps else None), True

            if state.inflight is not None and set(needed) <= set(state.inflight.addrs):
                batch = state.inflight
            elif state.open_batch is not None:
                if len(set(state.open_batch.addrs) | set(needed)) > s.max_addresses:
                    # 기다리는 묶음이 꽉 찼으면 그 묶음이 끝난 뒤 다시 시도
                    await asyncio.shield(state.open_batch.future)
                    continue
                batch = state.open_batch
                batch.addrs.update(needed)
            else:
                # ✅ 최소 간격 안에 캐시에 없는 주소가 오면 간격이 끝날 때까지 기다렸다가 합쳐서 읽는다 (결정 D6)
                batch = _Batch()
                batch.addrs.update(needed)
                state.open_batch = batch
                state.batch_task = asyncio.create_task(self._run_batch(plc, state, batch))

            # ⚠️ shield — 요청 하나가 취소돼도(브라우저가 끊김) 같이 기다리던 다른 요청의 결과는 지킨다
            outcome = await asyncio.shield(batch.future)
            if outcome.kind == "ok" and not all(t in outcome.entries for t in needed):
                continue
            return outcome, False

    def _next_call_delay(self, state: _PlcState) -> float:
        s, now = self.settings, self._now()
        delay = 0.0
        if state.last_read_mono is not None:
            delay = max(delay, state.last_read_mono + s.min_interval_sec - now)
        if state.last_call_mono is not None:
            delay = max(delay, state.last_call_mono + s.call_gap_sec - now)
        return delay

    def _retry_after(self, state: _PlcState) -> int:
        if state.recovering:
            return max(1, math.ceil(state.recovery_until - self._now() - 1e-9))
        return max(0, math.ceil(self._next_call_delay(state) - 1e-9))

    async def _run_batch(self, plc, state: _PlcState, batch: _Batch):
        outcome = None
        try:
            while not state.recovering:
                delay = self._next_call_delay(state)
                if delay <= 0:
                    break
                await self._sleep(delay)
            if state.open_batch is batch:
                state.open_batch = None
            if state.recovering:
                outcome = _Outcome("recovering")
                return
            state.inflight = batch
            state.last_read_mono = state.last_call_mono = self._now()
            outcome = await self._read_batch(plc, state, batch.addrs)
        except Exception as e:
            # 예상 못 한 오류에도 기다리던 요청이 멈춰 있지 않게
            _log(f"⚠️ 읽기 처리 중 예외 plc={plc}: {type(e).__name__}: {e}")
            outcome = _Outcome("unreachable")
            self._enter_recovery(plc, state, skip_cleanup=True)
        finally:
            if state.open_batch is batch:
                state.open_batch = None
            if state.inflight is batch:
                state.inflight = None
            if not batch.future.done():
                batch.future.set_result(outcome or _Outcome("unreachable"))

    # ---------------------------------------------
    # C# 응답 처리
    # ---------------------------------------------
    async def _read_batch(self, plc, state: _PlcState, addrs: dict) -> _Outcome:
        s = self.settings
        send = list(addrs) + [c for c in CANARY if c not in addrs]
        data, failure = await self._post(plc, send)
        if data is None:
            # 타임아웃·통신 실패면 남은 데이터가 없으므로 정리 호출은 생략. success:false 는 정리 호출부터.
            self._enter_recovery(plc, state, skip_cleanup=(failure != "success_false"))
            return _Outcome("unreachable")

        values = {str(k).strip().upper(): v for k, v in (data.get("values") or {}).items()} \
            if isinstance(data.get("values"), dict) else {}
        errors: dict = {}
        for e in data.get("errors") or []:
            if isinstance(e, dict):
                errors.setdefault(str(e.get("address") or "").strip().upper(), []).append(str(e.get("error") or ""))

        causes, cooldown = [], False

        # ✅ 요청한 주소는 values 와 errors 중 정확히 한 곳에 있어야 한다 (count 는 "성공한 수"라 비교하지 않음)
        for t in send:
            if (t in values) == (t in errors):
                _log(f"⚠️ 응답 규칙 위반 plc={plc} 주소={t} (values/errors {'둘 다' if t in values else '둘 다 없음'})")
                causes.append("rule")
        extra = (set(values) | set(errors)) - set(send)
        if extra:
            _log(f"⚠️ 요청하지 않은 주소가 응답에 있음 plc={plc} {sorted(extra)}")

        first_kind = {}
        for t, texts in errors.items():
            for text in texts:
                kind, code = classify_error(text)
                first_kind.setdefault(t, kind)
                _log(f"C# 오류 plc={plc} 주소={t} 분류={kind} 원문={text}")      # 원문은 로그에만
                if kind == ERR_UNKNOWN and text not in self._seen_unknown:
                    self._seen_unknown.add(text)
                    _log(f"⚠️ 처음 보는 오류 문구 — 안전하게 복구로 처리: {text}")
                if kind not in _NO_RECOVERY_KINDS:
                    causes.append(kind)
                if kind == ERR_COOLDOWN:
                    cooldown = True
                if t in addrs and t not in CANARY and (kind == ERR_FORMAT or code == ADDRESS_ERROR_CODE):
                    self._block(plc, t)

        if not self._canary_ok(values):
            _log(f"⚠️ 카나리 불일치 plc={plc} — 응답 전체를 불확실로 처리")
            causes.append("canary")

        if causes:
            # ⚠️ 복구 대상 오류가 섞인 응답은 "성공"으로 나온 값도 믿지 않는다 (계약서 2-0b 7번, 결정 D2)
            self._enter_recovery(plc, state, skip_cleanup=cooldown)
            return _Outcome("recovering")

        read_at = data.get("readAt")
        now = self._now()
        entries = {}
        for t, addr in addrs.items():
            if t in errors:
                reason = REASON_ADDRESS_ERROR if first_kind.get(t) == ERR_FORMAT else REASON_READ_FAILED
                entries[t] = _fail(reason)
                continue
            raw = values.get(t)
            n = normalize_entry(raw)
            if n is None:
                _log(f"⚠️ 해석할 수 없는 값 모양 plc={plc} 주소={t}")
                entries[t] = _fail(REASON_READ_FAILED)
                continue
            if str(raw.get("type") or "").upper() != "CONST":
                ok, expected, returned = check_address(addr, raw)
                if not ok:
                    _log(f"⚠️ 주소 해석 불일치 plc={plc} 주소={t} 기대={expected} 응답={returned} "
                         f"(device={raw.get('device')}) 모드={s.address_check}")
                    if s.address_check == "warn":
                        n.update(addrMismatch=True, expectedAddress=expected, returnedAddress=returned)
                    else:
                        entries[t] = _fail(REASON_ADDR_MISMATCH)
                        continue
            entries[t] = n

        for t, entry in entries.items():
            state.cache[t] = (entry, read_at, now)
            if entry.get("ok"):
                state.last_good[t] = (entry, read_at)
        return _Outcome("ok", entries, read_at)

    def _canary_ok(self, values: dict) -> bool:
        for name, expect in CANARY.items():
            raw = values.get(name)
            if not isinstance(raw, dict) or str(raw.get("type") or "").upper() != "BIT":
                return False
            n = normalize_entry(raw)
            if n is None or n["on"] is not expect:
                return False
            if not check_address(parse_address(name), raw)[0]:
                return False
        return True

    async def _post(self, plc, addresses: list):
        """C# 호출 — (응답 dict, None) 또는 (None, 실패 종류)"""
        if self._client is None:
            s = self.settings
            self._client = httpx.AsyncClient(
                transport=self._transport,
                timeout=httpx.Timeout(s.timeout_sec, connect=s.connect_timeout_sec),
            )
        url = self.settings.api_url.rstrip("/") + READ_PATH
        try:
            resp = await self._client.post(url, json={"plcId": plc, "addresses": addresses})
        except httpx.TimeoutException:
            _log(f"C# 호출 타임아웃 plc={plc} 주소 {len(addresses)}개")
            return None, "timeout"
        except httpx.HTTPError as e:
            _log(f"C# 호출 실패 plc={plc}: {type(e).__name__}: {e}")
            return None, "connect"
        if resp.status_code != 200:
            _log(f"C# 응답 상태 {resp.status_code} plc={plc}")
            return None, "http"
        try:
            data = resp.json()
        except ValueError:
            _log(f"C# 응답이 JSON이 아님 plc={plc}")
            return None, "json"
        if not isinstance(data, dict):
            return None, "json"
        if data.get("success") is not True:
            _log(f"C# success=false plc={plc} errors={data.get('errors')}")
            return None, "success_false"
        return data, None

    # ---------------------------------------------
    # 오류 뒤 복구 (계약서 §3 3~6)
    # ---------------------------------------------
    def _enter_recovery(self, plc, state: _PlcState, skip_cleanup: bool):
        if state.recovering:
            return
        state.recovering = True
        state.recovery_until = self._now() + self.settings.recovery_wait_sec
        _log(f"복구 대기 시작 plc={plc} (정리 호출 {'생략' if skip_cleanup else '함'})")
        self._start_recovery_task(plc, state, skip_cleanup)

    def _ensure_recovery_task(self, plc, state: _PlcState):
        # 요청이 없어 복구 확인을 멈췄던 경우 — 오래 쉬었으므로 정리 호출 없이 대기 → 카나리 확인부터
        if state.recovering and state.recovery_task is None:
            state.recovery_until = self._now() + self.settings.recovery_wait_sec
            _log(f"복구 확인 다시 시작 plc={plc}")
            self._start_recovery_task(plc, state, skip_cleanup=True)

    def _start_recovery_task(self, plc, state: _PlcState, skip_cleanup: bool):
        state.recovery_task = asyncio.create_task(self._recovery_loop(plc, state, skip_cleanup))

    async def _recovery_loop(self, plc, state: _PlcState, skip_cleanup: bool):
        s = self.settings
        wait = s.recovery_wait_sec
        try:
            while True:
                if not skip_cleanup:
                    # ① 정리 호출 — 오류 직후 첫 요청은 실패하는 것이 정상(시험 3회 모두)이라 결과는 버린다
                    state.last_call_mono = self._now()
                    await self._post(plc, ["SM400"])
                # ② 대기 — 이 동안 C#을 부르지 않는다 (즉시 재조회 금지)
                state.recovery_until = self._now() + wait
                await self._sleep(wait)
                if self._now() - state.last_request_mono > s.recovery_idle_stop_sec:
                    _log(f"요청이 없어 복구 확인을 멈춤 plc={plc} (다음 요청 때 다시 시작)")
                    return
                # ③ 카나리 확인
                state.last_call_mono = self._now()
                data, failure = await self._post(plc, list(CANARY))
                values = {}
                cooldown = False
                if data is not None:
                    values = {str(k).strip().upper(): v for k, v in (data.get("values") or {}).items()} \
                        if isinstance(data.get("values"), dict) else {}
                    for e in data.get("errors") or []:
                        if isinstance(e, dict):
                            text = str(e.get("error") or "")
                            _log(f"복구 확인 중 C# 오류 plc={plc} 원문={text}")
                            if classify_error(text)[0] == ERR_COOLDOWN:
                                cooldown = True
                if data is not None and not data.get("errors") and self._canary_ok(values):
                    state.recovering = False
                    _log(f"복구됨 plc={plc}")
                    return
                # ④ 실패 → 정리 호출부터 다시, 대기 2배. 쿨다운·통신 실패면 정리 호출 생략 (결정 D8)
                skip_cleanup = cooldown or (failure is not None and failure != "success_false")
                wait = min(wait * 2, s.recovery_max_sec)
                _log(f"복구 확인 실패 plc={plc} → 대기 {wait:g}초 (쿨다운={cooldown}, 실패={failure or '-'})")
        except Exception as e:
            # recovering 은 그대로 두고 끝낸다 — 다음 요청 때 _ensure_recovery_task 가 다시 시작함
            _log(f"⚠️ 복구 확인 중 예외 plc={plc}: {type(e).__name__}: {e}")
        finally:
            state.recovery_task = None

    # ---------------------------------------------
    # 차단 목록 / 상태 / 응답 조립
    # ---------------------------------------------
    def _block(self, plc, text: str):
        self._blocked[(plc, text)] = self._now() + self.settings.address_block_sec
        _log(f"주소 오류로 차단 plc={plc} 주소={text} ({self.settings.address_block_sec:g}초)")

    def _is_blocked(self, plc, text: str) -> bool:
        until = self._blocked.get((plc, text))
        if until is None:
            return False
        if self._now() >= until:
            del self._blocked[(plc, text)]
            _log(f"차단 해제 plc={plc} 주소={text}")
            return False
        return True

    def _state(self, plc) -> _PlcState:
        if plc not in self._states:
            self._states[plc] = _PlcState()
        return self._states[plc]

    async def _get_plc_info(self, plc):
        hit = self._plc_info.get(plc)
        now = self._now()
        if hit and now - hit[1] < self.settings.plc_info_cache_sec:
            return hit[0]
        if inspect.iscoroutinefunction(self._plc_lookup):
            info = await self._plc_lookup(plc)
        else:
            info = await asyncio.to_thread(self._plc_lookup, plc)    # 동기 DB 조회 — 이벤트 루프를 막지 않게
        self._plc_info[plc] = (info, now)
        return info

    def _uncertain(self, state: _PlcState, text: str) -> dict:
        r = _fail(REASON_UNCERTAIN)
        last = state.last_good.get(text)
        if last:
            r["last"] = dict(last[0])
            r["lastReadAt"] = last[1]
        return r

    def _body(self, ok, plc, read_at, from_cache, retry_after, state: _PlcState, values: dict) -> dict:
        mismatched = [k for k, v in values.items() if isinstance(v, dict) and v.get("addrMismatch")]
        warnings = []
        if mismatched:
            warnings.append(f"{', '.join(mismatched)} — 주소 해석이 맞지 않아 값이 다른 주소의 값일 수 있습니다")
        return {
            "ok": ok,
            "plcCode": plc,
            "readAt": read_at,
            "fromCache": from_cache,
            "retryAfterSec": retry_after,
            "state": "recovering" if state.recovering else "normal",
            "message": None if ok else MSG_UNSTABLE,
            "warnings": warnings,
            "values": values,
        }


_gateway: Optional[PlcGateway] = None


def get_gateway() -> PlcGateway:
    """앱 전체에서 하나만 쓴다 — 캐시·최소 간격·복구 상태를 관리 화면과 챗봇이 공유해야 하므로"""
    global _gateway
    if _gateway is None:
        _gateway = PlcGateway()
    return _gateway
