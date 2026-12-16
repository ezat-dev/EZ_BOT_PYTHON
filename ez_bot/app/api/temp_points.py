"""
temp_points.py — 수집기 온도 주소 표(temp_point) 관리 경로 (2026-12-03)
관리 화면 "PLC관리 › 온도 주소 관리"가 자바(BotAdmPlcTempPointController, 로그인·권한 확인)를 거쳐 부른다.

  GET  /api/plc/temp-points?facCode=&values=1      설비(수집기 unit) 목록 + 온도 주소 + 현재값
  POST /api/plc/temp-points                        추가/변경 (본문 = 수집기 형식, facCode·plcCode 도 받음)
  POST /api/plc/temp-points/delete  {pointId}      삭제 (DELETE /api/plc/temp-points?pointId= 도 같음)
  GET  /api/plc/temp-points/tags?facCode=&q=&equipId=   주소 고르기 — 설비 PLC 의 숫자 태그 + 래더 코멘트
  POST /api/plc/temp-points/sv  {pointId, value, dryRun}   설정값(SV) 쓰기 (2026-12-07, 화면 이름 "설비 파라미터")
                                 dryRun=true 검사만 / false 면 dryRun 으로 다시 검사 → 시뮬레이터 PLC 만 씀(.env BIGDATA_SV_WRITE_REAL 꺼짐)
                                 메인관리자 확인은 자바(BotAdmPlcTempPointController)가 한다.
  GET  /api/plc/temp-points/writes?pointId=&facCode=&limit=   설정값 쓰기 이력

⚠️ 내부 호출 전용 — X-EZBOT-Internal-Token (plc.py _deny 와 같은 규칙). 로그인 사용자는 X-EZBOT-User(URL 인코딩).
"""
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.plc import USER_HEADER, _deny
from app.core import temp_points as tp

router = APIRouter()


def _user(request: Request) -> Optional[str]:
    return unquote((request.headers.get(USER_HEADER) or "").strip())[:40] or None


def _fail(e: tp.TempPointError) -> JSONResponse:
    return JSONResponse(status_code=e.status, content={"ok": False, "error": e.kind, "message": e.message})


@router.get("/plc/temp-points")
async def list_temp_points(request: Request, facCode: Optional[str] = None, values: int = 1,
                           equipId: Optional[int] = None):
    denied = _deny(request)
    if denied:
        return denied
    try:
        data = await tp.list_points(facCode or None, equipId, bool(values))
    except tp.TempPointError as e:
        return _fail(e)
    return {"ok": True, **data}


@router.post("/plc/temp-points")
async def save_temp_point(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    try:
        body = await request.json()
    except Exception:
        body = None
    try:
        data = await tp.save_point(body, _user(request))
    except tp.TempPointError as e:
        return _fail(e)
    return {"ok": True, "point": data.get("point"), "tags": data.get("tags") or [], "note": data.get("note")}


async def _delete(request: Request, point_id):
    denied = _deny(request)
    if denied:
        return denied
    try:
        data = await tp.delete_point(point_id, _user(request))
    except tp.TempPointError as e:
        return _fail(e)
    return {"ok": True, "deleted": point_id, "note": data.get("note") or "표에서만 지웠습니다. 태그는 계속 수집됩니다."}


@router.post("/plc/temp-points/delete")
async def delete_temp_point_post(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    return await _delete(request, (body or {}).get("pointId"))


@router.delete("/plc/temp-points")
async def delete_temp_point(request: Request, pointId: Optional[int] = None):
    return await _delete(request, pointId)


@router.get("/plc/temp-points/tags")
async def temp_point_tags(request: Request, facCode: str, q: Optional[str] = None, equipId: Optional[int] = None,
                          limit: int = 300):
    denied = _deny(request)
    if denied:
        return denied
    try:
        data = await tp.analog_tags(facCode, q, equipId, limit)
    except tp.TempPointError as e:
        return _fail(e)
    return {"ok": True, **data}


@router.post("/plc/temp-points/sv")
async def write_setpoint(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        return _fail(tp.TempPointError(400, "요청 본문은 JSON 객체여야 합니다."))
    dry = body.get("dryRun") in (True, 1, "1", "true")
    try:
        data = await tp.write_setpoint(body.get("pointId"), body.get("value"), _user(request), dry_run=dry)
    except tp.TempPointError as e:
        return _fail(e)
    return {**data, "ok": bool(data.get("ok", True)), "dryRun": dry}


@router.get("/plc/temp-points/writes")
async def setpoint_writes(request: Request, pointId: Optional[int] = None, facCode: Optional[str] = None, limit: int = 50):
    denied = _deny(request)
    if denied:
        return denied
    try:
        data = await tp.setpoint_writes(pointId, facCode or None, limit)
    except tp.TempPointError as e:
        return _fail(e)
    return {"ok": True, **data}
