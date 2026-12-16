"""
bigdata_client.py
==================
EZ BigData 수집기(사내 PLC 데이터 수집 시스템) 읽기 전용 API 클라이언트 — 2026-11-28
기준 문서: ez_bot/fererence/chatbot-bigdata/API-명세.md

  GET /api/v1/hierarchy   그룹 → 설비(units) → PLC(plcs: code, equipId, 연결 상태)   (수집기도 30초 캐시)
  GET /api/v1/tags        수집 중인 태그 (address = 래더 디바이스, name = PLC 코멘트)
  GET /api/v1/values      현재값 (수집기 메모리, quality 0 정상 / 1 통신 끊김 / 2 범위 밖 / 3 지연)
  GET /api/v1/history     과거값 (InfluxDB, equip 하나 + 주소 50개, 최대 31일, 100,000점)

설정 (.env — 값은 코드·로그·문서에 쓰지 않는다)
  BIGDATA_BASE_URL   예: http://192.168.1.102:8090
  BIGDATA_API_KEY    수집기에서 발급한 chatbot 키 (Authorization: Bearer …)

⚠️ 읽기 전용 — 수집기 API 자체가 GET 만 받는다(그 밖은 405). PLC 쓰기 기능은 없다.
⚠️ 키는 요청 헤더에만 넣는다. 오류 메시지·로그에는 URL 경로와 상태 코드만 남긴다.
⚠️ equipId 는 코드에 고정하지 않는다 — PLC 코드(예: BATCH-01-ACF)로 hierarchy 에서 찾는다.
"""
import asyncio
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

KST = timezone(timedelta(hours=9))
API = "/api/v1"

ADDRESS_RE = re.compile(r"^[A-Z]{1,3}[0-9A-F]{1,8}(\.[0-9A-F])?$")
TIME_RE = re.compile(r"^(now|-\d{1,4}[smhd]|\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?|\d{10,13})$")
EVERY_RE = re.compile(r"^\d{1,4}[smhd]$")

MAX_HISTORY_TAGS = 50
VALUES_CHUNK = 200          # 한 번에 보내는 주소 수 (URL 길이 여유)

QUALITY_TEXT = {1: "통신 끊김", 2: "범위 밖", 3: "지연"}
BOOL_TYPES = {"BOOL", "BIT", "ALARM"}


def _log(msg: str):
    print(f"[BIGDATA] {msg}")


class BigDataError(Exception):
    """kind: not_configured | unreachable | unauthorized | bad_request | http | bad_response"""
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass
class BigDataSettings:
    base_url: str = ""
    api_key: str = ""
    timeout_sec: float = 10.0
    connect_timeout_sec: float = 3.0
    hierarchy_cache_sec: float = 30.0

    @classmethod
    def from_env(cls) -> "BigDataSettings":
        def f(name, default):
            try:
                return float(os.getenv(name) or default)
            except ValueError:
                return default
        return cls(
            base_url=(os.getenv("BIGDATA_BASE_URL") or "").strip().rstrip("/"),
            api_key=(os.getenv("BIGDATA_API_KEY") or "").strip(),
            timeout_sec=f("BIGDATA_TIMEOUT_SEC", 10.0),
        )

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)


def normalize_address(raw) -> Optional[str]:
    t = str(raw or "").strip().upper()
    return t if ADDRESS_RE.fullmatch(t) else None


def epoch_ms_to_iso(ms) -> Optional[str]:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, KST).isoformat(timespec="milliseconds")


class BigDataClient:
    def __init__(self, settings: BigDataSettings = None, *, transport=None, now=None):
        self.settings = settings or BigDataSettings.from_env()
        self._transport = transport
        self._now = now or time.monotonic
        self._client: Optional[httpx.AsyncClient] = None
        self._hier = None            # (응답, 받은 시각)
        self._hier_lock = asyncio.Lock()

    # ---------------------------------------------
    # HTTP
    # ---------------------------------------------
    async def _get(self, path: str, params: dict) -> dict:
        s = self.settings
        if not s.configured:
            raise BigDataError("not_configured", "수집기 연결 설정(BIGDATA_BASE_URL/BIGDATA_API_KEY)이 없습니다.")
        if self._client is None:
            self._client = httpx.AsyncClient(
                transport=self._transport,
                timeout=httpx.Timeout(s.timeout_sec, connect=s.connect_timeout_sec),
            )
        try:
            resp = await self._client.get(s.base_url + API + path, params=params,
                                          headers={"Authorization": f"Bearer {s.api_key}"})
        except httpx.TimeoutException:
            _log(f"타임아웃 {path}")
            raise BigDataError("unreachable", "수집기 응답이 늦습니다.")
        except httpx.HTTPError as e:
            _log(f"연결 실패 {path}: {type(e).__name__}")
            raise BigDataError("unreachable", "수집기에 연결하지 못했습니다.")
        if resp.status_code == 401:
            _log(f"401 {path} — API 키 확인 필요")
            raise BigDataError("unauthorized", "수집기 인증에 실패했습니다.")
        if resp.status_code == 400:
            try:
                msg = str(resp.json().get("error") or "")[:200]
            except ValueError:
                msg = ""
            _log(f"400 {path}: {msg}")
            raise BigDataError("bad_request", msg or "수집기가 요청을 거절했습니다.")
        if resp.status_code != 200:
            _log(f"HTTP {resp.status_code} {path}")
            raise BigDataError("http", f"수집기 응답 오류 ({resp.status_code})")
        try:
            data = resp.json()
        except ValueError:
            raise BigDataError("bad_response", "수집기 응답을 해석하지 못했습니다.")
        if not isinstance(data, dict):
            raise BigDataError("bad_response", "수집기 응답을 해석하지 못했습니다.")
        return data

    async def _send(self, method: str, path: str, params: dict = None, json_body=None,
                    timeout: float = None) -> httpx.Response:
        """파일 API용 (2026-12-14): 200이면 응답 그대로, 아니면 수집기의 {"error"} 문구로 BigDataError."""
        s = self.settings
        if not s.configured:
            raise BigDataError("not_configured", "수집기 연결 설정(BIGDATA_BASE_URL/BIGDATA_API_KEY)이 없습니다.")
        if self._client is None:
            self._client = httpx.AsyncClient(
                transport=self._transport,
                timeout=httpx.Timeout(s.timeout_sec, connect=s.connect_timeout_sec),
            )
        kw = {"params": params or {}, "headers": {"Authorization": f"Bearer {s.api_key}"}}
        if json_body is not None:
            kw["json"] = json_body
        if timeout:
            kw["timeout"] = httpx.Timeout(timeout, connect=s.connect_timeout_sec)
        try:
            resp = await self._client.request(method, s.base_url + API + path, **kw)
        except httpx.TimeoutException:
            _log(f"타임아웃 {method} {path}")
            raise BigDataError("unreachable", "수집기 응답이 늦습니다.")
        except httpx.HTTPError as e:
            _log(f"연결 실패 {method} {path}: {type(e).__name__}")
            raise BigDataError("unreachable", "수집기에 연결하지 못했습니다.")
        if resp.status_code == 200:
            return resp
        try:
            msg = str(resp.json().get("error") or "")[:300]
        except ValueError:
            msg = ""
        _log(f"HTTP {resp.status_code} {method} {path}: {msg}")
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 400: "bad_request", 413: "too_large"}.get(resp.status_code, "http")
        if resp.status_code == 404 and (not msg or msg == "unknown path"):
            msg = "수집기에 이 기능이 없습니다. 수집기를 최신 버전으로 올려주세요."
        raise BigDataError(code, msg or f"수집기 응답 오류 ({resp.status_code})")

    # ---------------------------------------------
    # PLC 파일 보관소 (프로그램 원본 · I/O·판넬 도면 · I/O 표) — 수집기와 이지봇이 같이 쓴다
    # ---------------------------------------------
    async def files(self, equip_id: int, kind: str = None, include_old: bool = False) -> list:
        params = {"equip": int(equip_id)}
        if kind:
            params["kind"] = kind
        if include_old:
            params["all"] = "1"
        r = await self._send("GET", "/files", params)
        return list((r.json() or {}).get("files") or [])

    async def file_bytes(self, file_id: int) -> tuple:
        """→ (bytes, sha256 헤더)"""
        r = await self._send("GET", f"/files/{int(file_id)}", timeout=120)
        return r.content, r.headers.get("X-Content-SHA256")

    async def upload_files(self, equip_id: int, kind: str, files: list, note: str = None, user: str = None) -> dict:
        """files: [(이름, bytes)] — 수집기 설정 api.write.keys 에 이 키가 있어야 한다"""
        import base64
        body = {"equip": int(equip_id), "kind": kind, "note": note, "user": user,
                "files": [{"name": n, "data": base64.b64encode(b).decode("ascii")} for n, b in files]}
        r = await self._send("POST", "/files", json_body=body, timeout=180)
        return r.json()

    async def remove_file(self, file_id: int) -> dict:
        r = await self._send("POST", f"/files/{int(file_id)}/delete")
        return r.json()

    async def io_points(self, equip_id: int) -> dict:
        r = await self._send("GET", "/io-points", {"equip": int(equip_id)})
        return r.json()

    async def aclose(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ---------------------------------------------
    # hierarchy / PLC 찾기
    # ---------------------------------------------
    async def hierarchy(self, force: bool = False) -> dict:
        async with self._hier_lock:
            hit = self._hier
            if hit and not force and self._now() - hit[1] < self.settings.hierarchy_cache_sec:
                return hit[0]
            data = await self._get("/hierarchy", {})
            self._hier = (data, self._now())
            return data

    async def find_plc(self, plc_code: str) -> Optional[dict]:
        """PLC 코드(예: BATCH-01-ACF) → hierarchy 의 plcs 행 (equipId, connected …). 없으면 None"""
        code = str(plc_code or "").strip().upper()
        for p in (await self.hierarchy()).get("plcs") or []:
            if str(p.get("code") or "").upper() == code:
                return p
        return None

    # ---------------------------------------------
    # 태그 / 현재값 / 과거값
    # ---------------------------------------------
    async def tags(self, equip_id: int, q: str = None, addresses=None) -> list:
        params = {"equip": int(equip_id)}
        if q:
            params["q"] = str(q)[:100]
        if addresses:
            params["address"] = ",".join(self._addresses(addresses))
        return list((await self._get("/tags", params)).get("tags") or [])

    async def values(self, equip_id: int, addresses) -> dict:
        """→ {"now": ms, "plc": {equipId, connected, lastOk}, "values": {주소: 원본 행}, "notCollected": [주소…]}"""
        addrs = self._addresses(addresses)
        out = {"now": None, "plc": None, "values": {}, "notCollected": []}
        for i in range(0, len(addrs), VALUES_CHUNK):
            chunk = addrs[i:i + VALUES_CHUNK]
            data = await self._get("/values", {"equip": int(equip_id), "address": ",".join(chunk)})
            out["now"] = data.get("now")
            plcs = data.get("plcs") or []
            if plcs and out["plc"] is None:
                out["plc"] = plcs[0]
            for v in data.get("values") or []:
                if isinstance(v, dict) and v.get("address"):
                    out["values"][str(v["address"]).upper()] = v
            out["notCollected"] += [str(a).upper() for a in data.get("notCollected") or []]
        return out

    async def history(self, equip_id: int, addresses, frm: str = "-1h", to: str = "now", every: str = None) -> dict:
        """→ {"from": ms, "to": ms, "every", "series": {주소: {"name", "storeMode", "points": [(epoch초, 값)…]}}}
        주소가 50개를 넘으면 나눠서 부른다."""
        addrs = self._addresses(addresses)
        for t in (frm, to):
            if not TIME_RE.fullmatch(str(t)):
                raise BigDataError("bad_request", f"시각 형식이 올바르지 않습니다: {t}")
        if every is not None and not EVERY_RE.fullmatch(str(every)):
            raise BigDataError("bad_request", f"묶음 간격 형식이 올바르지 않습니다: {every}")
        out = {"from": None, "to": None, "every": every, "series": {}}
        for i in range(0, len(addrs), MAX_HISTORY_TAGS):
            params = {"equip": int(equip_id), "address": ",".join(addrs[i:i + MAX_HISTORY_TAGS]),
                      "from": frm, "to": to}
            if every:
                params["every"] = every
            data = await self._get("/history", params)
            out["from"], out["to"] = data.get("from"), data.get("to")
            for s in data.get("series") or []:
                addr = str(s.get("address") or "").upper()
                pts = [(p[0] / 1000.0, p[1]) for p in s.get("points") or []
                       if isinstance(p, (list, tuple)) and len(p) >= 2 and p[0] is not None]
                cur = out["series"].setdefault(addr, {"name": s.get("name"), "storeMode": s.get("storeMode"),
                                                      "field": s.get("field"), "points": []})
                cur["points"].extend(pts)
        return out

    @staticmethod
    def _addresses(addresses) -> list:
        if isinstance(addresses, str):
            addresses = addresses.split(",")
        out = []
        for a in addresses or []:
            n = normalize_address(a)
            if n is None:
                raise BigDataError("bad_request", f"주소 형식이 올바르지 않습니다: {str(a)[:20]}")
            if n not in out:
                out.append(n)
        if not out:
            raise BigDataError("bad_request", "주소가 없습니다.")
        return out


# =============================================
# 수집기 값 → 관문(plc_gateway) 정규화 모양 {ok, on, value, current}
# =============================================
def quality_failure(row: dict) -> Optional[dict]:
    """값을 믿을 수 없으면 실패 모양, 믿을 수 있으면 None"""
    if row is None:
        return {"ok": False, "reason": "not_collected", "message": "수집 안 함"}
    q = row.get("quality")
    if row.get("ts") is None:
        return {"ok": False, "reason": "read_failed", "message": "아직 읽은 값 없음"}
    if q not in (0, None):
        return {"ok": False, "reason": "uncertain", "message": f"신뢰 불가 ({QUALITY_TEXT.get(q, q)})", "quality": q}
    return None


def normalize_value(row: dict) -> dict:
    """한 주소 → {ok, on} (BOOL) / {ok, value} (숫자). 수집기 value 는 공학값(배율·오프셋 적용)이다."""
    bad = quality_failure(row)
    if bad:
        return bad
    v = row.get("value")
    if str(row.get("dataType") or "").upper() in BOOL_TYPES:
        return {"ok": True, "on": bool(v)}
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return {"ok": True, "value": v}


def normalize_timer(contact_row: dict, current_row: dict) -> dict:
    """T/C — 접점(TS/CS)과 현재값(TN/CN)을 합쳐 {ok, on, current}"""
    bad = quality_failure(contact_row)
    if bad:
        return bad
    out = {"ok": True, "on": bool(contact_row.get("value"))}
    if current_row is not None and quality_failure(current_row) is None:
        cur = current_row.get("value")
        out["current"] = int(cur) if isinstance(cur, float) and cur.is_integer() else cur
    return out


_client: Optional[BigDataClient] = None


def get_bigdata_client() -> BigDataClient:
    global _client
    if _client is None:
        _client = BigDataClient()
    return _client
