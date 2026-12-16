"""
temp_points.py
==============
EZ BigData 수집기의 설비별 온도 주소 표(temp_point) — 조회 / 추가·변경 / 삭제 (2026-12-03)
2026-12-07: 화면 이름 "설비 파라미터" — 구분(kind TEMP/SPEED/CP/ETC)·설정값 허용 범위(svMin~svMax)·설정값(SV) 쓰기·쓰기 이력
기준 문서: ez_bot/fererence/chatbot-bigdata/온도-주소.md (2장 API, 6장 설정값 쓰기)

  GET    /api/v1/temp-points?unit=&equip=&values=0|1   목록 (+ 현재값 pv/sv)
  POST   /api/v1/temp-points                           추가(pointId 없음) / 변경(pointId 있음, 보낸 항목만)
  DELETE /api/v1/temp-points?pointId=                  표에서만 지움 (태그는 계속 수집)
  POST   /api/v1/params/sv {pointId, value, user, dryRun}   설정값(SV) 쓰기 — dryRun 은 검사만 (2026-12-07)
  GET    /api/v1/params/writes?pointId=&unit=&limit=      설정값 쓰기 이력 (최근 것부터)

설비 연결
  수집기 unit(code: MESH-01 / BATCH-01 / CONT-01) ↔ 챗봇 fac_code — 코드가 같으면 같은 설비.
  unitId·equipId 는 코드에 고정하지 않고 /api/v1/hierarchy 에서 찾는다.

설정
  주소 : ez_bot_mes.bot_adm_source (source_kind='BIGDATA_API') api_base_url → 없으면 .env BIGDATA_BASE_URL → FALLBACK_BASE
  키   : .env {cred_env_key}_API_KEY (보통 BIGDATA_API_KEY). 키는 요청 헤더에만 넣고 로그·오류 문구에 쓰지 않는다.

⚠️ 목록·추가·변경·삭제는 PLC 에 아무것도 쓰지 않는다 (수집기의 temp_point 표와 수집 태그 목록 tag_master 만 바뀜).
⚠️ 설정값 쓰기(write_setpoint)만 PLC 에 쓴다 (2026-12-07). 잠금:
   - 자바에서 메인관리자만 부른다 (설비 제한 계정·그 밖의 계정은 403).
   - 실제로 쓰기 전에 반드시 dryRun 으로 검사하고, 응답 simulated 가 true(시뮬레이터 PLC)가 아니면 거절한다.
     실제 PLC 쓰기는 .env BIGDATA_SV_WRITE_REAL=1 일 때만 (기본 꺼짐).
   - 주소·배율은 코드에 적지 않고 수집기 응답만 쓴다 (수집기가 SV 주소·svMin~svMax·배율을 다시 검사).
"""
from __future__ import annotations

import math
import os
import re
import time
from typing import Optional

import httpx

FALLBACK_BASE = "http://192.168.1.102:8090"
API = "/api/v1"
BOOL_TYPES = {"BOOL", "BIT", "ALARM"}
ADDRESS_RE = re.compile(r"^[A-Z]{1,3}[0-9A-F]{1,8}$")
# 비트 디바이스(온도로 쓸 수 없음) — MELSEC 기준(T·C 는 접점, 현재값은 TN·CN). 수집기도 다시 검사한다.
BIT_PREFIXES = ("M", "X", "Y", "L", "B", "F", "V", "S", "SM", "SB", "T", "C", "ST", "TS", "TC", "CS", "CC", "STS", "STC")
CODE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,20}$")
SETTINGS_CACHE_SEC = 60
HIER_CACHE_SEC = 30
TAG_CACHE_SEC = 120
MAX_TAG_ROWS = 300

# 보낼 수 있는 항목 (그 밖은 버린다)
POINT_FIELDS = ("pointId", "unitId", "kind", "code", "name", "equipId", "pvAddress", "svAddress", "dataType", "scale",
                "unitLabel", "simMin", "simMax", "svMin", "svMax", "sortOrder", "enabled", "description")
DATA_TYPES = ("INT16", "UINT16", "INT32", "UINT32", "FLOAT32", "FLOAT64")
KINDS = ("TEMP", "SPEED", "CP", "ETC")          # 구분: 온도 · 속도 · CP · 기타 (2026-12-07)

# 설정값 쓰기 (2026-12-07)
SV_WRITE_REAL_ENV = "BIGDATA_SV_WRITE_REAL"      # 1/true/Y 이면 실제 PLC 에도 씀 (기본 꺼짐 = 시뮬레이터 PLC 만)
REAL_LOCKED_MSG = ("실제 PLC 쓰기는 아직 막혀 있습니다 — 시뮬레이터 PLC만 쓸 수 있습니다. "
                   "(챗봇 서버 .env BIGDATA_SV_WRITE_REAL 이 꺼져 있음)")
WRITES_MAX = 500
# 수집기 /params/sv 오류 → (화면 상태, 종류, 기본 문구). 수집기가 보낸 message 가 있으면 그것을 쓴다.
SV_ERRORS = {
    403: (403, "write_off", "수집기가 설정값 쓰기를 막고 있습니다. (수집기 plc.setpoint.write · api.write.keys 확인)"),
    404: (404, "not_found", "없는 파라미터 번호입니다. (다른 사람이 지웠을 수 있습니다 — 새로고침)"),
    409: (409, "not_collecting", "PLC 가 수집 중이 아니거나 설정값 주소를 수집하지 않아 쓸 수 없습니다."),
    502: (502, "plc_rejected", "PLC 가 쓰기를 거부했습니다."),
    503: (503, "plc_disconnected", "PLC 통신이 끊겨 쓸 수 없습니다."),
    504: (504, "plc_timeout", "PLC 응답이 없습니다(8초). 실제로 쓰였는지 현재값을 확인하세요."),
}

_settings_cache = None          # ((base, key), 받은 시각)
_hier_cache = None              # (응답, 받은 시각)
_tag_cache: dict = {}           # equipId → (태그 목록, 받은 시각)


def _log(msg: str):
    print(f"[TEMP-POINT] {msg}")


class TempPointError(Exception):
    """status: 화면에 돌려줄 HTTP 상태 (400 입력 / 403 권한 / 404 없음 / 502 수집기 / 503 설정·표 없음)"""
    def __init__(self, status: int, message: str, kind: str = "error"):
        super().__init__(message)
        self.status = status
        self.kind = kind
        self.message = message


# =============================================
# 설정 / HTTP
# =============================================
def _settings() -> tuple:
    global _settings_cache
    hit = _settings_cache
    if hit and time.monotonic() - hit[1] < SETTINGS_CACHE_SEC:
        return hit[0]
    import app.core.db_query as dbq     # .env 로드 + ez_bot_mes engine
    from sqlalchemy import text
    base, key_name = None, None
    try:
        with dbq.engine.connect() as c:
            row = c.execute(text("SELECT api_base_url, cred_env_key FROM ez_bot_mes.bot_adm_source "
                                 "WHERE source_kind = 'BIGDATA_API' AND use_yn = 'Y' ORDER BY sort_order LIMIT 1")).first()
        if row:
            base, key_name = row[0], row[1]
    except Exception as e:  # noqa: BLE001
        _log(f"출처 표 조회 실패 — .env 주소 사용 ({type(e).__name__})")
    base = (base or os.getenv("BIGDATA_BASE_URL") or FALLBACK_BASE).strip().rstrip("/")
    key = ""
    if key_name:
        key = (os.getenv(f"{key_name}_API_KEY") or "").strip()
    key = key or (os.getenv("BIGDATA_API_KEY") or "").strip()
    _settings_cache = ((base, key), time.monotonic())
    return base, key


async def _call(method: str, path: str, params: dict = None, body: dict = None, errors: dict = None) -> dict:
    """errors: 상태 → (화면 상태, 종류, 기본 문구) — 경로마다 뜻이 다른 상태(예: 설정값 쓰기의 503 통신 끊김)를 덮어쓴다"""
    base, key = _settings()
    if not key:
        raise TempPointError(503, "수집기 API 키(.env BIGDATA_API_KEY)가 없습니다.", "not_configured")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=3.0)) as client:
            resp = await client.request(method, base + API + path, params=params, json=body,
                                        headers={"Authorization": f"Bearer {key}"})
    except httpx.TimeoutException:
        _log(f"타임아웃 {method} {path}")
        raise TempPointError(502, "수집기 응답이 늦습니다. 잠시 후 다시 시도하세요.", "unreachable")
    except httpx.HTTPError as e:
        _log(f"연결 실패 {method} {path}: {type(e).__name__}")
        raise TempPointError(502, "수집기에 연결하지 못했습니다. (수집기 주소·전원 확인)", "unreachable")
    try:
        data = resp.json()
    except ValueError:
        data = None
    msg = ""
    if isinstance(data, dict):
        msg = str(data.get("error") or data.get("message") or "")[:300]
    st = resp.status_code
    if st == 200 and isinstance(data, dict):
        return data
    _log(f"HTTP {st} {method} {path}{(': ' + msg) if msg and st in (400, 409, 502, 503, 504) else ''}")
    if errors and st in errors:
        if isinstance(data, dict) and str(data.get("result") or "").upper() in ("MISMATCH", "FAIL"):
            return data                           # 설정값 쓰기 결과(다시 읽은 값이 다름·통신 실패) — 화면에 결과로 보여 준다
        out, kind, default = errors[st]
        raise TempPointError(out, msg or default, kind)
    if st == 400:
        raise TempPointError(400, msg or "수집기가 입력을 거절했습니다.", "bad_request")
    if st == 401:
        raise TempPointError(502, "수집기 인증에 실패했습니다. (.env BIGDATA_API_KEY 확인)", "unauthorized")
    if st == 403:
        raise TempPointError(403, "이 수집기 키는 조회만 할 수 있습니다. 수집기 설정 api.write.keys 에 chatbot 을 넣어야 바꿀 수 있습니다.",
                             "read_only")
    if st == 404:
        raise TempPointError(404, msg or "없는 온도 주소 번호입니다. (다른 사람이 지웠을 수 있습니다 — 새로고침)", "not_found")
    if st == 405:
        raise TempPointError(502, "수집기가 이 요청을 받지 않습니다. 수집기 버전을 확인하세요(temp-points 지원 필요).", "http")
    if st == 503:
        raise TempPointError(503, "수집기에 온도 주소 표가 없습니다. (수집기 업그레이드 SQL 2026-12-03_temp_point.sql 미적용)",
                             "no_table")
    raise TempPointError(502, f"수집기 응답 오류 ({st})", "http")


# =============================================
# 설비 (수집기 unit ↔ 챗봇 fac_code)
# =============================================
async def hierarchy(force: bool = False) -> dict:
    global _hier_cache
    hit = _hier_cache
    if hit and not force and time.monotonic() - hit[1] < HIER_CACHE_SEC:
        return hit[0]
    data = await _call("GET", "/hierarchy")
    _hier_cache = (data, time.monotonic())
    return data


def _chatbot_facilities() -> dict:
    """챗봇 설비 fac_code → 이름 (bot_mst_facility). 읽기 실패면 빈 dict"""
    import app.core.db_query as dbq
    from sqlalchemy import text
    try:
        with dbq.engine.connect() as c:
            return {r[0]: r[1] for r in c.execute(text("SELECT fac_code, fac_name FROM ez_bot_mes.bot_mst_facility WHERE use_yn = 'Y'"))}
    except Exception as e:  # noqa: BLE001
        _log(f"챗봇 설비 조회 실패: {type(e).__name__}")
        return {}


async def facilities() -> list:
    """수집기 unit 중 챗봇 설비 코드와 같은 것 → [{facCode, facName, unitId, unitName, plcs:[{equipId, code, name, connected}]}]"""
    h = await hierarchy()
    fac_names = _chatbot_facilities()
    plcs = h.get("plcs") or []
    out = []
    for u in h.get("units") or []:
        code = str(u.get("code") or "")
        if fac_names and code not in fac_names:
            continue
        out.append({
            "facCode": code, "facName": fac_names.get(code) or u.get("name"), "unitId": u.get("unitId"),
            "unitName": u.get("name"),
            "plcs": [{"equipId": p.get("equipId"), "code": p.get("code"), "name": p.get("name"),
                      "connected": bool(p.get("connected")), "plcType": p.get("plcType")}
                     for p in plcs if p.get("unitId") == u.get("unitId")],
        })
    return out


async def _facility(fac_code: str) -> dict:
    code = str(fac_code or "").strip()
    for f in await facilities():
        if f["facCode"] == code:
            return f
    raise TempPointError(400, f"수집기에 설비 {code or '(빈 값)'} 가 없습니다. (수집기 설비 코드와 챗봇 설비 코드가 같아야 합니다)",
                         "no_facility")


# =============================================
# 목록 / 저장 / 삭제
# =============================================
async def list_points(fac_code: Optional[str] = None, equip_id: Optional[int] = None, values: bool = True) -> dict:
    """→ {canEdit, now, facilities, points:[수집기 행 + facCode]}  — fac_code 가 있으면 그 설비만"""
    facs = await facilities()
    by_unit = {f["unitId"]: f["facCode"] for f in facs}
    params = {"values": "1" if values else "0"}
    if fac_code:
        params["unit"] = (await _facility(fac_code))["unitId"]
    if equip_id:
        params["equip"] = int(equip_id)
    data = await _call("GET", "/temp-points", params)
    points = []
    for p in data.get("points") or []:
        if not isinstance(p, dict):
            continue
        p = dict(p)
        p["facCode"] = by_unit.get(p.get("unitId"))
        points.append(p)
    points.sort(key=lambda p: (str(p.get("facCode") or ""), p.get("sortOrder") or 0, p.get("pointId") or 0))
    return {"canEdit": bool(data.get("canEdit")), "now": data.get("now"), "facilities": facs, "points": points}


def _addr(v, label: str):
    if v is None:
        return None
    t = str(v).strip().upper()
    if not t:
        return None
    if not ADDRESS_RE.fullmatch(t):
        raise TempPointError(400, f"{label} 형식이 올바르지 않습니다: {t[:20]} (예: D2301, R1171 — 비트 주소 M·X 는 쓸 수 없음)")
    if _is_bit(t):
        raise TempPointError(400, f"{label} {t} 는 비트 주소라 온도로 쓸 수 없습니다. (D·R·W 같은 워드 주소)")
    return t


def _is_bit(addr: str) -> bool:
    m = re.match(r"^([A-Z]+)", addr or "")
    return bool(m) and m.group(1) in BIT_PREFIXES


def _num(v, label: str):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise TempPointError(400, f"{label}은(는) 숫자여야 합니다.")


async def _clean(point: dict) -> dict:
    """화면 입력 → 수집기 본문. facCode/plcCode 는 unitId/equipId 로 바꾼다. 보낸 항목만 남긴다(null = 비우기)."""
    if not isinstance(point, dict):
        raise TempPointError(400, "요청 본문은 JSON 객체여야 합니다.")
    body = {k: point[k] for k in POINT_FIELDS if k in point}
    is_new = body.get("pointId") in (None, "")
    if is_new:
        body.pop("pointId", None)
    else:
        try:
            body["pointId"] = int(body["pointId"])
        except (TypeError, ValueError):
            raise TempPointError(400, "pointId 는 정수여야 합니다.")

    fac = await _facility(point["facCode"]) if point.get("facCode") else None
    if fac and "unitId" not in body:
        body["unitId"] = fac["unitId"]
    if point.get("plcCode") and "equipId" not in body:
        plcs = fac["plcs"] if fac else [p for f in await facilities() for p in f["plcs"]]
        hit = next((p for p in plcs if str(p["code"]).upper() == str(point["plcCode"]).upper()), None)
        if not hit:
            raise TempPointError(400, f"PLC {point['plcCode']} 를 수집기에서 찾지 못했습니다.")
        body["equipId"] = hit["equipId"]

    if "code" in body:
        body["code"] = str(body["code"] or "").strip().upper()
        if not CODE_RE.fullmatch(body["code"]):
            raise TempPointError(400, "코드는 영문·숫자·_- 20자 이내여야 합니다. (예: Q5, CARB)")
    if "name" in body:
        body["name"] = str(body["name"] or "").strip()[:50]
        if not body["name"]:
            raise TempPointError(400, "이름을 넣으세요.")
    for k in ("unitId", "equipId", "sortOrder"):
        if k in body and body[k] not in (None, ""):
            try:
                body[k] = int(body[k])
            except (TypeError, ValueError):
                raise TempPointError(400, f"{k} 는 정수여야 합니다.")
        elif k in body:
            body[k] = None
    if "pvAddress" in body:
        body["pvAddress"] = _addr(body["pvAddress"], "현재값 주소")
    if "svAddress" in body:
        body["svAddress"] = _addr(body["svAddress"], "설정값 주소")
    if "dataType" in body:
        dt = str(body["dataType"] or "").strip().upper() or None
        if dt and dt not in DATA_TYPES:
            raise TempPointError(400, f"데이터형은 {', '.join(DATA_TYPES)} 중 하나여야 합니다.")
        body["dataType"] = dt
        if dt is None:
            body.pop("dataType")                  # 비우면 기존 태그 방식을 따르게 아예 안 보낸다
    if "scale" in body:
        body["scale"] = _num(body["scale"], "배율")
        if body["scale"] is None:
            body.pop("scale")
        elif body["scale"] == 0:
            raise TempPointError(400, "배율은 0 일 수 없습니다.")
    for k, label in (("simMin", "샘플 최소"), ("simMax", "샘플 최대")):
        if k in body:
            body[k] = _num(body[k], label)
    if ("simMin" in body) != ("simMax" in body) or (("simMin" in body) and ((body["simMin"] is None) != (body["simMax"] is None))):
        raise TempPointError(400, "샘플 범위는 최소·최대를 함께 넣거나 함께 비워야 합니다.")
    if body.get("simMin") is not None and body["simMin"] >= body["simMax"]:
        raise TempPointError(400, "샘플 범위 최소가 최대보다 작아야 합니다.")
    for k, label in (("svMin", "설정값 허용 최소"), ("svMax", "설정값 허용 최대")):
        if k in body:
            body[k] = _num(body[k], label)
    if ("svMin" in body) != ("svMax" in body) or (("svMin" in body) and ((body["svMin"] is None) != (body["svMax"] is None))):
        raise TempPointError(400, "설정값 허용 범위는 최소·최대를 함께 넣거나 함께 비워야 합니다.")
    if body.get("svMin") is not None and body["svMin"] >= body["svMax"]:
        raise TempPointError(400, "설정값 허용 범위 최소가 최대보다 작아야 합니다.")
    if "kind" in body:
        kd = str(body["kind"] or "").strip().upper() or None
        if kd and kd not in KINDS:
            raise TempPointError(400, f"구분은 {', '.join(KINDS)} 중 하나여야 합니다.")
        body["kind"] = kd
        if kd is None:
            body.pop("kind")                      # 비우면 수집기가 단위·코드·이름으로 정한다
    if "unitLabel" in body:
        body["unitLabel"] = (str(body["unitLabel"] or "").strip()[:10]) or None
    if "description" in body:
        body["description"] = (str(body["description"] or "").strip()[:200]) or None
    if "enabled" in body:
        body["enabled"] = body["enabled"] in (True, 1, "1", "true", "Y", "y")

    if is_new and body.get("kind") == "SPEED" and not body.get("unitLabel"):
        body["unitLabel"] = "Hz"                  # 2026-12-08 속도 단위는 모두 Hz (사용자 요청)
    if is_new:
        miss = [label for k, label in (("unitId", "설비"), ("code", "코드"), ("name", "이름"), ("equipId", "PLC"))
                if body.get(k) in (None, "")]
        if miss:
            raise TempPointError(400, f"추가할 때는 {', '.join(miss)}이(가) 필요합니다.")
    elif len(body) == 1:
        raise TempPointError(400, "바뀐 항목이 없습니다.")
    return body


async def save_point(point: dict, user: Optional[str] = None) -> dict:
    """추가/변경 → 수집기 응답 {ok, point, tags:[{role, address, tagId, dataType, scale, action}], note}"""
    body = await _clean(point)
    body["user"] = (str(user or "").strip()[:40]) or "관리화면"
    data = await _call("POST", "/temp-points", body=body)
    pt = data.get("point") or {}
    _log(f"저장 pointId={pt.get('pointId') or body.get('pointId')} code={pt.get('code') or body.get('code')} "
         f"pv={pt.get('pvAddress')} sv={pt.get('svAddress')} svRange={pt.get('svMin')}~{pt.get('svMax')} by={body['user']} "
         f"tags={[(t.get('role'), t.get('address'), t.get('action')) for t in data.get('tags') or []]}")
    _tag_cache.clear()
    return data


async def delete_point(point_id, user: Optional[str] = None) -> dict:
    try:
        pid = int(point_id)
    except (TypeError, ValueError):
        raise TempPointError(400, "pointId 가 필요합니다.")
    data = await _call("DELETE", "/temp-points", {"pointId": pid})   # 문서상 DELETE 는 pointId 만 받는다
    _log(f"삭제 pointId={pid} by={user or '-'}")
    return data


# =============================================
# 설정값(SV) 쓰기 · 쓰기 이력 (2026-12-07)
# =============================================
def real_write_enabled() -> bool:
    """.env BIGDATA_SV_WRITE_REAL 이 켜져 있어야 실제 PLC(시뮬레이터 아님)에 쓴다. 기본 꺼짐."""
    return (os.getenv(SV_WRITE_REAL_ENV) or "").strip().lower() in ("1", "true", "y", "yes", "on")


def _sv_input(point_id, value) -> tuple:
    try:
        pid = int(point_id)
    except (TypeError, ValueError):
        raise TempPointError(400, "pointId 가 필요합니다.")
    if pid <= 0:
        raise TempPointError(400, "pointId 가 올바르지 않습니다.")
    if isinstance(value, bool):
        raise TempPointError(400, "설정값은 숫자여야 합니다.")
    v = _num(value, "설정값")
    if v is None or not math.isfinite(v):
        raise TempPointError(400, "설정값을 숫자로 넣으세요.")
    return pid, v


async def write_setpoint(point_id, value, user: Optional[str] = None, dry_run: bool = False) -> dict:
    """설정값 쓰기. value 는 화면 단위(℃·%C·Hz …) — 원시값은 수집기가 SV 태그 배율로 만든다.

    dry_run=True  → 수집기 검사 결과만 {ok, pointId, code, name, equipId, simulated, address, before, value, raw,
                    unitLabel, svMin, svMax, dryRun} + writeAllowed / blockReason (확인 창용)
    dry_run=False → 먼저 dryRun 으로 검사하고, simulated 가 true 가 아니면(실제 PLC) .env 가 켜져 있을 때만 쓴다.
                    → 수집기 응답 {ok, before, value, raw, readBack, result: OK|MISMATCH, note} + check(dryRun 결과)
    """
    pid, v = _sv_input(point_id, value)
    who = (str(user or "").strip()[:40]) or "관리화면"
    body = {"pointId": pid, "value": v, "user": who}
    check = await _call("POST", "/params/sv", body={**body, "dryRun": True}, errors=SV_ERRORS)
    simulated = check.get("simulated") is True
    allowed = simulated or real_write_enabled()
    if dry_run:
        out = dict(check)
        out["dryRun"] = True
        out["writeAllowed"] = allowed
        out["blockReason"] = None if allowed else REAL_LOCKED_MSG
        return out
    if not allowed:
        _log(f"설정값 쓰기 거절(실제 PLC) pointId={pid} equip={check.get('equipId')} addr={check.get('address')} by={who}")
        raise TempPointError(403, REAL_LOCKED_MSG, "real_plc_locked")
    data = await _call("POST", "/params/sv", body=body, errors=SV_ERRORS)   # dryRun 을 보내지 않음 = 실제로 씀
    _log(f"설정값 쓰기 pointId={pid} code={data.get('code') or check.get('code')} equip={data.get('equipId') or check.get('equipId')} "
         f"addr={data.get('address') or check.get('address')} {data.get('before')}→{data.get('value')} raw={data.get('raw')} "
         f"readBack={data.get('readBack')} result={data.get('result')} sim={data.get('simulated', check.get('simulated'))} by={who}")
    out = dict(data)
    out["check"] = check
    return out


async def setpoint_writes(point_id=None, fac_code: Optional[str] = None, limit: int = 50) -> dict:
    """쓰기 이력 → {count, writes:[{logId, ts, pointId, unitId, equipId, address, oldValue, newValue, raw, readBack,
    result, message, user, facCode, code, name, unitLabel}]}  — code·name 은 지금 표에서 찾아 붙인다(지워진 것은 비어 있음)"""
    params = {"limit": max(1, min(int(limit or 50), WRITES_MAX))}
    if point_id not in (None, ""):
        try:
            params["pointId"] = int(point_id)
        except (TypeError, ValueError):
            raise TempPointError(400, "pointId 는 정수여야 합니다.")
    facs = await facilities()
    by_unit = {f["unitId"]: f["facCode"] for f in facs}
    if fac_code:
        params["unit"] = (await _facility(fac_code))["unitId"]
    data = await _call("GET", "/params/writes", params)
    names = {}
    try:
        pts = await _call("GET", "/temp-points", {"values": "0"})
        names = {p.get("pointId"): p for p in pts.get("points") or [] if isinstance(p, dict)}
    except TempPointError:
        pass
    writes = []
    for w in data.get("writes") or []:
        if not isinstance(w, dict):
            continue
        w = dict(w)
        p = names.get(w.get("pointId")) or {}
        w["facCode"] = by_unit.get(w.get("unitId"))
        w["code"], w["name"], w["unitLabel"], w["kind"] = p.get("code"), p.get("name"), p.get("unitLabel"), p.get("kind")
        writes.append(w)
    return {"count": len(writes), "writes": writes}


# =============================================
# 주소 고르기 — 설비 PLC 의 숫자(비트 아닌) 태그 + 챗봇 디바이스 코멘트
# =============================================
async def _equip_tags(equip_id: int) -> list:
    hit = _tag_cache.get(equip_id)
    if hit and time.monotonic() - hit[1] < TAG_CACHE_SEC:
        return hit[0]
    data = await _call("GET", "/tags", {"equip": int(equip_id)})
    tags = [t for t in data.get("tags") or [] if str(t.get("dataType") or "").upper() not in BOOL_TYPES]
    _tag_cache[equip_id] = (tags, time.monotonic())
    return tags


def _device_comments(plc_codes: list) -> dict:
    """(plc_code, 주소) → 챗봇 래더 디바이스 코멘트 (bot_adm_plc_device_comment)"""
    if not plc_codes:
        return {}
    import app.core.db_query as dbq
    from sqlalchemy import bindparam, text
    try:
        with dbq.engine.connect() as c:
            rows = c.execute(text(
                "SELECT p.plc_code, d.device, d.comment FROM ez_bot_mes.bot_adm_plc_device_comment d "
                "JOIN ez_bot_mes.bot_adm_plc p ON p.id = d.plc_id WHERE p.plc_code IN :codes "
                "AND d.device REGEXP '^[A-Z]{1,3}[0-9A-F]+$'").bindparams(bindparam("codes", expanding=True)),
                {"codes": list(plc_codes)}).fetchall()
        return {(r[0], str(r[1]).upper()): r[2] for r in rows}
    except Exception as e:  # noqa: BLE001
        _log(f"디바이스 코멘트 조회 실패: {type(e).__name__}")
        return {}


def _addr_key(a: str):
    m = re.match(r"^([A-Z]+)(\d+)$", a or "")
    return (m.group(1), int(m.group(2))) if m else (a or "", 0)


async def analog_tags(fac_code: str, q: Optional[str] = None, equip_id: Optional[int] = None,
                      limit: int = MAX_TAG_ROWS) -> dict:
    """→ {items:[{equipId, plcCode, address, comment, name, description, dataType, collected}], total, truncated}
    q 는 주소·코멘트·설명에서 찾는다(대소문자 무시). 코멘트가 있는 주소를 먼저."""
    fac = await _facility(fac_code)
    plcs = [p for p in fac["plcs"] if not equip_id or p["equipId"] == int(equip_id)]
    comments = _device_comments([p["code"] for p in plcs])
    needle = str(q or "").strip().lower()
    items = []
    for p in plcs:
        seen = set()
        rows = []
        for t in await _equip_tags(p["equipId"]):
            addr = str(t.get("address") or "").upper()
            seen.add(addr)
            rows.append({"equipId": p["equipId"], "plcCode": p["code"], "address": addr,
                         "comment": comments.get((p["code"], addr)),
                         "name": t.get("name") if t.get("name") != addr else None, "description": t.get("description"),
                         "dataType": t.get("dataType"), "collected": True})
        # 수집 안 하는 주소라도 래더 코멘트가 있는 워드 주소는 고를 수 있게 (저장하면 수집기가 태그로 등록)
        for (code, addr), cm in comments.items():
            if code == p["code"] and addr not in seen and not _is_bit(addr):
                rows.append({"equipId": p["equipId"], "plcCode": p["code"], "address": addr, "comment": cm,
                             "name": None, "description": None, "dataType": None, "collected": False})
        for row in rows:
            if needle and needle not in " ".join(str(row[k] or "") for k in ("address", "comment", "name", "description")).lower():
                continue
            items.append(row)
    items.sort(key=lambda r: (r["comment"] is None, r["plcCode"], _addr_key(r["address"])))
    total = len(items)
    limit = max(1, min(int(limit or MAX_TAG_ROWS), 1000))
    return {"items": items[:limit], "total": total, "truncated": total > limit}
