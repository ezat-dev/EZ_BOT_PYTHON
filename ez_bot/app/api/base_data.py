"""
base_data.py — 시스템관리 › 기준데이터관리 내부 경로 (2026-12-03)

101 서버 예시 MES 스키마(ez_bot_batch / ez_bot_mesh / ez_bot_cm) 표의 조회·추가·수정·삭제.
처리는 app/core/base_data.py 에 있고, 여기서는 내부 토큰 확인과 JSON 응답만 한다.

⚠️ 내부 호출 전용 — 관리 백엔드(자바 BotSysBaseDataController)가 로그인·권한(sidebar.sys_base_data)을 본 뒤
   X-EZBOT-Internal-Token(.env PLC_INTERNAL_TOKEN)을 붙여 부른다. 토큰이 없거나 다르면 403.
"""
import asyncio
import hmac
import os
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

router = APIRouter()

TOKEN_HEADER = "X-EZBOT-Internal-Token"
USER_HEADER = "X-EZBOT-User"


def _token_ok(request: Request) -> bool:
    expected = (os.getenv("PLC_INTERNAL_TOKEN") or "").strip()
    if not expected:
        return False
    given = (request.headers.get(TOKEN_HEADER) or "").strip()
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _deny(request: Request):
    if _token_ok(request):
        return None
    client = request.client.host if request.client else "-"
    print(f"[BASE_DATA] {request.url.path} 거부 — 내부 토큰 불일치 또는 미설정 (from {client})")
    return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden", "message": "권한이 없습니다."})


def _user(request: Request):
    return unquote((request.headers.get(USER_HEADER) or "").strip())[:20] or None


def _bad(msg):
    return JSONResponse(status_code=400, content={"ok": False, "error": "bad_request", "message": str(msg)})


async def _json_body(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = None
    return body if isinstance(body, dict) else None


async def _run(fn, *args, **kwargs):
    """처리 함수를 스레드에서 — 잘못된 요청은 400, DB 오류는 400(문구만), 그 밖은 500"""
    from app.core import base_data as bd
    try:
        return await asyncio.to_thread(fn, *args, **kwargs), None
    except bd.BaseDataError as e:
        return None, _bad(e)
    except SQLAlchemyError as e:
        msg = bd.db_error_message(e)
        print(f"[BASE_DATA] {getattr(fn, '__name__', '?')} 실패 — {msg}")
        return None, _bad(msg)
    except Exception as e:
        print(f"[BASE_DATA] {getattr(fn, '__name__', '?')} 오류 — {type(e).__name__}: {e}")
        return None, JSONResponse(status_code=500, content={"ok": False, "error": "server_error",
                                                            "message": "처리 중 오류가 났습니다."})


@router.get("/base-data/schemas")
async def schemas(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import base_data as bd
    return {"ok": True, "schemas": [{"schema": k, "label": v} for k, v in bd.SCHEMAS.items()]}


@router.get("/base-data/tables")
async def tables(request: Request, schema: str):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import base_data as bd
    res, err = await _run(bd.list_tables, schema)
    return err or jsonable_encoder({"ok": True, "tables": res})


@router.get("/base-data/columns")
async def columns(request: Request, schema: str, table: str):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import base_data as bd
    res, err = await _run(bd.table_info, schema, table)
    return err or jsonable_encoder({"ok": True, **res})


@router.get("/base-data/rows")
async def rows(request: Request, schema: str, table: str, page: int = 1, size: int = 50,
               q: Optional[str] = None, sort: Optional[str] = None, dir: Optional[str] = "ASC"):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import base_data as bd
    res, err = await _run(bd.list_rows, schema, table, page=page, size=size, search=q, sort=sort, direction=dir)
    return err or jsonable_encoder({"ok": True, **res})


@router.post("/base-data/insert")
async def insert(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.insert_row, body.get("schema"), body.get("table"), body.get("values"),
                          user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})


@router.post("/base-data/update")
async def update(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.update_row, body.get("schema"), body.get("table"), body.get("pk"),
                          body.get("values"), user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})


@router.post("/base-data/delete")
async def delete(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.delete_rows, body.get("schema"), body.get("table"), body.get("keys"),
                          user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})


# ── 경도 입력 (2026-12-07) — LOT 고르기 / 경도 검사 한 줄 넣기 ──
@router.get("/base-data/hardness/lots")
async def hardness_lots(request: Request, schema: str, q: Optional[str] = None, limit: int = 100):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import base_data as bd
    res, err = await _run(bd.hardness_lots, schema, q=q, limit=limit)
    return err or jsonable_encoder({"ok": True, **res})


@router.post("/base-data/hardness/insert")
async def hardness_insert(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.insert_hardness, body.get("schema"), body, user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})


# ── 컬럼 관리 (2026-12-03) — 추가 / 설명 변경 / 삭제 ──
@router.post("/base-data/column/add")
async def column_add(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.add_column, body.get("schema"), body.get("table"), body.get("column"), user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})


@router.post("/base-data/column/comment")
async def column_comment(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.comment_column, body.get("schema"), body.get("table"), body.get("column"),
                          body.get("comment"), user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})


@router.post("/base-data/column/drop")
async def column_drop(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body:
        return _bad("요청 본문은 JSON 객체여야 합니다.")
    from app.core import base_data as bd
    res, err = await _run(bd.drop_column, body.get("schema"), body.get("table"), body.get("column"), user=_user(request))
    return err or jsonable_encoder({"ok": True, **res})
