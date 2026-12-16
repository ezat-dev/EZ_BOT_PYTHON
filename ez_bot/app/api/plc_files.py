"""
PLC/도면 관리 화면용 (2026-12-14) — 래더 · I/O·판넬 도면 · I/O 표를 수집기 보관소에 올리고/보고/뺀다.
실제 일은 app.core.plc_files 가 한다. 다른 관리 화면(파일 관리)과 같이 user_id 는 파라미터로 받는다.
"""
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse, Response

from app.core import plc_files as pf

router = APIRouter()

_TYPES = {"pdf": "application/pdf", "csv": "text/csv; charset=utf-8"}


def _err(e: pf.PlcFileError):
    return JSONResponse(status_code=e.status, content={"error": str(e)})


@router.get("/plc-files")
async def list_files(plc_id: int, all: int = 0):
    try:
        return await pf.list_files(plc_id, include_old=bool(all))
    except pf.PlcFileError as e:
        return _err(e)


@router.get("/plc-files/io-points")
async def io_points(plc_id: int):
    try:
        return await pf.io_points(plc_id)
    except pf.PlcFileError as e:
        return _err(e)


@router.post("/plc-files/upload")
async def upload(plc_id: int = Form(...), kind: str = Form(...), files: List[UploadFile] = File(...),
                 note: Optional[str] = Form(None), user_id: Optional[str] = Form(None)):
    items = []
    for f in files:
        data = await f.read(pf.MAX_FILE + 1)
        items.append((f.filename or "file", data))
    try:
        return await pf.upload(plc_id, kind, items, note=note, user=user_id)
    except pf.PlcFileError as e:
        return _err(e)


@router.get("/plc-files/{file_id}/download")
async def download(file_id: int, plc_id: int, inline: int = 0):
    try:
        data, name = await pf.download(plc_id, file_id)
    except pf.PlcFileError as e:
        return _err(e)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    disp = "inline" if inline and ext == "pdf" else "attachment"
    return Response(content=data, media_type=_TYPES.get(ext, "application/octet-stream"),
                    headers={"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(name)}",
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.post("/plc-files/{file_id}/delete")
async def remove(file_id: int, plc_id: int, user_id: Optional[str] = None):
    try:
        return await pf.remove(plc_id, file_id, user=user_id)
    except pf.PlcFileError as e:
        return _err(e)


@router.post("/plc-files/sync")
async def sync(plc_id: int):
    try:
        return await pf.sync_plc(plc_id, force=True)
    except pf.PlcFileError as e:
        return _err(e)
