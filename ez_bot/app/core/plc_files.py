"""
PLC 파일 (2026-12-14) — 래더 원본 · I/O·판넬 도면(PDF / CAD) · I/O 표를 수집기 보관소 하나에 두고 같이 쓴다.

- 이지봇 'PLC/도면 관리'에서 올리면 수집기 /api/v1/files 로 보낸다 (수집기 관리화면에서 올려도 같은 곳).
- 동기화(sync_plc): 수집기 목록과 bot_adm_plc_file_sync 를 비교해 바뀐 것만 반영한다.
    PROGRAM  → Java 내부 통로(/internal/plc/project/replace)로 래더 교체 (분류·출력·조건 노드·코멘트)
    IO_PDF   → uploaded_files(doc_type='I/O도면', ref_id=plc_id) + RAG — 진단 답변(plc_io_doc)이 그대로 읽는다
    IO_TABLE → bot_adm_plc_io_point 를 그 PLC 기준으로 다시 채운다
    IO_CAD   → 내려받기용. 이지봇에 따로 두지 않는다
- 1분마다 수집기 PLC(value_source='BIGDATA') 전체를 돈다(plc_files_loop). 실패한 파일은 같은 판으로 다시 시도하지 않고
  '다시 받기'(force) 때만 다시 한다.
"""
import asyncio
import base64
import json
import os
import time
import uuid
from typing import Optional

import httpx
from sqlalchemy import text

from app.core.bigdata_client import BigDataClient, BigDataError
from app.core.db_query import execute_query
from app.db.database import engine

KINDS = {
    "PROGRAM": "PLC 프로그램 (래더)",
    "IO_PDF": "I/O·판넬 도면 (PDF)",
    "IO_CAD": "I/O·판넬 도면 (CAD 원본)",
    "IO_TABLE": "I/O 표 (CSV)",
}
UPLOAD_KINDS = set(KINDS)
IO_DOC_TYPE = "I/O도면"
UPLOAD_DIR = "app/uploads"
LOOP_SEC = 60
MAX_FILE = 60 * 1024 * 1024
SYNC_USER = "collector-sync"

_locks: dict = {}


def _log(msg: str):
    print(f"[PLC파일] {msg}", flush=True)


class PlcFileError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ 조회 도우미

def plc_row(plc_id: int) -> dict:
    rows = execute_query("SELECT id, plc_code, plc_name, value_source, use_yn FROM ez_bot_mes.bot_adm_plc WHERE id = :p",
                         {"p": int(plc_id)})
    if not rows:
        raise PlcFileError("없는 PLC입니다.", 404)
    return rows[0]


def plc_fac_codes(plc_id: int) -> list:
    return [r["fac_code"] for r in execute_query(
        "SELECT fac_code FROM ez_bot_mes.bot_adm_plc_facility WHERE plc_id = :p AND use_yn = 'Y' ORDER BY sort_order",
        {"p": int(plc_id)})]


def _client() -> BigDataClient:
    from app.core.bigdata_status import _client as source_client
    return source_client()


async def equip_of(client: BigDataClient, plc: dict) -> int:
    if plc.get("value_source") != "BIGDATA":
        raise PlcFileError("수집기에서 값을 읽는 PLC(값 출처 BIGDATA)만 이 화면에서 파일을 관리합니다.")
    p = await client.find_plc(plc["plc_code"])
    if not p:
        raise PlcFileError(f"수집기에 PLC 코드 '{plc['plc_code']}'가 없습니다. 수집기 설비 코드와 이지봇 PLC 코드를 맞춰주세요.")
    return int(p["equipId"])


def sync_rows(plc_id: int) -> dict:
    return {int(r["file_id"]): r for r in execute_query(
        "SELECT file_id, kind, file_name, sha256, local_file_id, status, message, synced_at "
        "FROM ez_bot_mes.bot_adm_plc_file_sync WHERE plc_id = :p", {"p": int(plc_id)})}


def _exec(sql: str, params: dict):
    with engine.begin() as c:
        c.execute(text(sql), params)


def _save_state(plc_id: int, f: dict, status: str, message: str = None, local_file_id=None):
    _exec("INSERT INTO ez_bot_mes.bot_adm_plc_file_sync (plc_id, file_id, kind, file_name, sha256, local_file_id, status, message) "
          "VALUES (:p, :f, :k, :n, :s, :l, :st, :m) ON DUPLICATE KEY UPDATE kind = VALUES(kind), file_name = VALUES(file_name), "
          "sha256 = VALUES(sha256), local_file_id = VALUES(local_file_id), status = VALUES(status), message = VALUES(message), "
          "synced_at = NOW()",
          {"p": plc_id, "f": int(f["id"]), "k": f["kind"], "n": str(f.get("name") or "")[:255], "s": f.get("sha256") or "",
           "l": local_file_id, "st": status, "m": (message or "")[:500] or None})


def _drop_state(plc_id: int, file_id: int):
    _exec("DELETE FROM ez_bot_mes.bot_adm_plc_file_sync WHERE plc_id = :p AND file_id = :f", {"p": plc_id, "f": int(file_id)})


# ------------------------------------------------------------------ 화면용

async def list_files(plc_id: int, include_old: bool = False) -> dict:
    plc = plc_row(plc_id)
    client = _client()
    try:
        equip = await equip_of(client, plc)
        files = await client.files(equip, include_old=include_old)
    except BigDataError as e:
        raise PlcFileError(str(e), 502)
    finally:
        await client.aclose()
    state = sync_rows(plc_id)
    for f in files:
        st = state.get(int(f["id"]))
        f["sync"] = None if not st else {
            "status": st["status"], "message": st["message"], "same": st["sha256"] == f.get("sha256"),
            "syncedAt": st["synced_at"].isoformat(sep=" ", timespec="seconds") if st.get("synced_at") else None,
            "localFileId": st["local_file_id"]}
        f["label"] = KINDS.get(f.get("kind"), f.get("kind"))
    return {"plc": {"id": plc["id"], "code": plc["plc_code"], "name": plc["plc_name"]}, "equipId": equip,
            "kinds": KINDS, "files": files}


async def io_points(plc_id: int) -> dict:
    plc = plc_row(plc_id)
    client = _client()
    try:
        equip = await equip_of(client, plc)
        return await client.io_points(equip)
    except BigDataError as e:
        raise PlcFileError(str(e), 502)
    finally:
        await client.aclose()


async def upload(plc_id: int, kind: str, files: list, note: str = None, user: str = None) -> dict:
    """files: [(이름, bytes)] → 수집기에 올리고 바로 동기화"""
    if kind not in UPLOAD_KINDS:
        raise PlcFileError("파일 종류를 고르세요.")
    if not files:
        raise PlcFileError("파일을 고르세요.")
    for n, b in files:
        if not b:
            raise PlcFileError(f"{n}: 빈 파일입니다.")
        if len(b) > MAX_FILE:
            raise PlcFileError(f"{n}: 파일이 너무 큽니다 (최대 60 MB).")
    if kind == "PROGRAM" and any(not n.lower().endswith(".gxw") for n, _ in files):
        raise PlcFileError("래더는 GX Works2 프로젝트 파일(.gxw)만 올릴 수 있습니다.")
    plc = plc_row(plc_id)
    client = _client()
    try:
        equip = await equip_of(client, plc)
        res = await client.upload_files(equip, kind, files, note=note, user=user)
    except BigDataError as e:
        if e.kind == "forbidden":
            raise PlcFileError("수집기가 이지봇의 파일 올리기를 막고 있습니다. 수집기 설정 api.write.keys 에 이지봇 키 이름을 넣어주세요.", 403)
        raise PlcFileError(str(e), 502)
    finally:
        await client.aclose()
    sync = await sync_plc(plc_id)
    _log(f"올림 plc={plc['plc_code']} {kind} {[n for n, _ in files]} by {user}")
    return {"uploaded": res.get("files") or [], "rows": res.get("rows"), "problems": res.get("problems") or [], "sync": sync}


async def download(plc_id: int, file_id: int) -> tuple:
    """→ (bytes, 파일 이름) — 그 PLC의 파일인지 확인한다"""
    plc = plc_row(plc_id)
    client = _client()
    try:
        equip = await equip_of(client, plc)
        mine = {int(f["id"]): f for f in await client.files(equip, include_old=True)}
        if int(file_id) not in mine:
            raise PlcFileError("이 PLC의 파일이 아닙니다.", 404)
        data, _ = await client.file_bytes(file_id)
        return data, mine[int(file_id)]["name"]
    except BigDataError as e:
        raise PlcFileError(str(e), 502)
    finally:
        await client.aclose()


async def remove(plc_id: int, file_id: int, user: str = None) -> dict:
    plc = plc_row(plc_id)
    client = _client()
    try:
        equip = await equip_of(client, plc)
        if int(file_id) not in {int(f["id"]) for f in await client.files(equip)}:
            raise PlcFileError("이 PLC의 현재 파일이 아닙니다.", 404)
        await client.remove_file(file_id)
    except BigDataError as e:
        if e.kind == "forbidden":
            raise PlcFileError("수집기가 이지봇의 파일 빼기를 막고 있습니다. 수집기 설정 api.write.keys 를 확인해주세요.", 403)
        raise PlcFileError(str(e), 502)
    finally:
        await client.aclose()
    _log(f"뺌 plc={plc['plc_code']} file={file_id} by {user}")
    return {"sync": await sync_plc(plc_id)}


# ------------------------------------------------------------------ 동기화

async def sync_plc(plc_id: int, force: bool = False) -> dict:
    lock = _locks.setdefault(int(plc_id), asyncio.Lock())
    async with lock:
        return await _sync_plc(int(plc_id), force)


async def _sync_plc(plc_id: int, force: bool) -> dict:
    plc = plc_row(plc_id)
    out = {"plc": plc["plc_code"], "program": None, "ioPdf": [], "ioTable": None, "removed": [], "errors": []}
    client = _client()
    try:
        equip = await equip_of(client, plc)
        files = await client.files(equip)
        state = sync_rows(plc_id)
        active = {int(f["id"]): f for f in files}

        # 1) 래더: 현재 프로그램 묶음이 바뀌었으면 통째로 교체
        progs = [f for f in files if f["kind"] == "PROGRAM"]
        old_progs = {fid: s for fid, s in state.items() if s["kind"] == "PROGRAM"}
        same = {int(f["id"]) for f in progs} == set(old_progs) and all(old_progs[int(f["id"])]["sha256"] == f["sha256"] for f in progs)
        failed_same = same and any(s["status"] != "OK" for s in old_progs.values())
        if progs and (not same or (force and failed_same)):
            out["program"] = await _sync_program(client, plc, progs, old_progs)
        elif not progs and old_progs:
            for fid in old_progs:
                _drop_state(plc_id, fid)       # 수집기에서 래더를 뺐다: 이지봇 래더는 그대로 두고 상태만 정리

        # 2) PDF 도면: 새 판은 넣고, 빠진 판은 지운다
        for f in files:
            if f["kind"] != "IO_PDF":
                continue
            st = state.get(int(f["id"]))
            if st and st["sha256"] == f["sha256"] and (st["status"] == "OK" or not force):
                continue
            out["ioPdf"].append(await _sync_pdf(client, plc, f, st))
        for fid, st in state.items():
            if st["kind"] == "IO_PDF" and fid not in active:
                await asyncio.to_thread(_delete_local_pdf, st.get("local_file_id"))
                _drop_state(plc_id, fid)
                out["removed"].append(st["file_name"])

        # 3) I/O 표
        tables = [f for f in files if f["kind"] == "IO_TABLE"]
        old_tables = {fid: s for fid, s in state.items() if s["kind"] == "IO_TABLE"}
        if tables:
            t = tables[0]
            st = old_tables.get(int(t["id"]))
            if not st or st["sha256"] != t["sha256"] or (force and st["status"] != "OK"):
                out["ioTable"] = await _sync_table(client, plc, equip, t)
            for fid in old_tables:
                if fid != int(t["id"]):
                    _drop_state(plc_id, fid)
        else:
            for fid in old_tables:
                _drop_state(plc_id, fid)

        # 4) CAD: 상태만 남긴다(목록에 '반영' 표시용)
        for f in files:
            if f["kind"] == "IO_CAD" and int(f["id"]) not in state:
                _save_state(plc_id, f, "OK", "내려받기용 (챗봇은 PDF를 읽습니다)")
        for fid, st in state.items():
            if st["kind"] == "IO_CAD" and fid not in active:
                _drop_state(plc_id, fid)
    except BigDataError as e:
        out["errors"].append(str(e))
    except PlcFileError as e:
        out["errors"].append(str(e))
    finally:
        await client.aclose()
    for part in [out["program"], out["ioTable"], *out["ioPdf"]]:
        if part and part.get("error"):
            out["errors"].append(part["error"])
    return out


async def _sync_program(client: BigDataClient, plc: dict, progs: list, old_progs: dict) -> dict:
    plc_id = int(plc["id"])
    try:
        files = []
        for f in progs:
            data, _ = await client.file_bytes(f["id"])
            files.append({"name": f["name"], "data": base64.b64encode(data).decode("ascii")})
        res = await _java_replace(plc_id, files)
    except (BigDataError, PlcFileError) as e:
        res = {"error": f"래더 반영 실패: {e}"}
    status = "ERR" if res.get("error") else "OK"
    msg = res.get("error") or _program_summary(res)
    for fid in old_progs:
        if fid not in {int(f["id"]) for f in progs}:
            _drop_state(plc_id, fid)
    for f in progs:
        _save_state(plc_id, f, status, msg)
    _log(f"래더 {plc['plc_code']}: {msg}")
    return {"status": status, "message": msg, **({"error": res["error"]} if res.get("error") else {})}


def _program_summary(res: dict) -> str:
    progs = [p for f in res.get("files") or [] for p in f.get("programs") or []]
    ok = sum(1 for p in progs if p.get("ok"))
    outputs = sum(int(((p.get("result") or {}).get("outputCount")) or 0) for p in progs if p.get("ok"))
    removed = res.get("removedCategories") or []
    s = f"프로그램 {ok}/{len(progs)}개 반영"
    if outputs:
        s += f", 출력 {outputs:,}개"
    if removed:
        s += f", 없어진 분류 {len(removed)}개 정리"
    rc = int(res.get("removedComments") or 0)
    if rc:
        s += f", 예전 코멘트 {rc:,}건 정리"
    bad = [f"{p.get('program')}: {p.get('message')}" for p in progs if not p.get("ok")]
    if bad:
        s += " / 실패: " + "; ".join(bad)[:250]
    return s


async def _java_replace(plc_id: int, files: list) -> dict:
    token = (os.getenv("PLC_INTERNAL_TOKEN") or "").strip()
    if not token:
        raise PlcFileError("PLC_INTERNAL_TOKEN 이 없어 래더를 반영할 수 없습니다.")
    base = (os.getenv("EZBOT_WEB_URL") or "http://127.0.0.1:8081").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5)) as c:
            r = await c.post(base + "/internal/plc/project/replace", headers={"X-EZBOT-Internal-Token": token},
                             json={"plcId": plc_id, "user": SYNC_USER, "files": files})
    except httpx.HTTPError as e:
        raise PlcFileError(f"이지봇 백엔드(Java)에 닿지 못했습니다: {type(e).__name__}")
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code != 200 or not body.get("success"):
        raise PlcFileError(str(body.get("message") or f"Java 응답 {r.status_code}"))
    return body.get("data") or {}


async def _sync_pdf(client: BigDataClient, plc: dict, f: dict, st: Optional[dict]) -> dict:
    plc_id = int(plc["id"])
    try:
        data, _ = await client.file_bytes(f["id"])
        new_id, chunks = await asyncio.to_thread(_store_pdf, plc_id, f["name"], data)
    except Exception as e:      # noqa: BLE001 — 도면 하나 실패가 나머지를 막지 않게
        msg = f"도면 반영 실패 ({f['name']}): {e}"
        _save_state(plc_id, f, "ERR", msg, st.get("local_file_id") if st else None)
        return {"file": f["name"], "error": msg}
    if st and st.get("local_file_id"):
        await asyncio.to_thread(_delete_local_pdf, st["local_file_id"])
    msg = f"챗봇 검색에 넣음 (조각 {chunks}개)" if chunks else "글자를 읽지 못했습니다 (스캔 PDF는 CAD에서 내보낸 PDF로 올려주세요)"
    _save_state(plc_id, f, "OK", msg, new_id)
    _log(f"도면 {plc['plc_code']} {f['name']}: {msg}")
    return {"file": f["name"], "message": msg}


def _store_pdf(plc_id: int, name: str, data: bytes) -> tuple:
    """uploaded_files 에 I/O도면으로 넣고 RAG 처리 (files.upload_file 과 같은 방식) → (id, 조각 수)"""
    from app.core.rag import process_file
    from app.db.database import SessionLocal
    from app.db.models import UploadedFile, UploadedFileFacility
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    path = f"{UPLOAD_DIR}/{uuid.uuid4().hex[:12]}_{os.path.basename(name)}"
    with open(path, "wb") as fh:
        fh.write(data)
    facs = plc_fac_codes(plc_id)
    db = SessionLocal()
    try:
        row = UploadedFile(filename=name, file_path=path, status="processing", doc_type=IO_DOC_TYPE,
                           scope_type="FACILITY", product_name="수집기", ref_id=str(plc_id))
        db.add(row)
        db.commit()
        db.refresh(row)
        for fc in facs:
            db.add(UploadedFileFacility(file_id=row.id, fac_code=fc))
        db.commit()
        chunks, ocr = process_file(path, str(row.id), metadata={"doc_type": IO_DOC_TYPE, "scope_type": "FACILITY",
                                                               "fac_codes": facs, "category": ""})
        row.status = "completed"
        row.chroma_id = f"file_{row.id}"
        row.ocr_used = ocr
        db.commit()
        _clear_io_doc_cache()
        return row.id, chunks
    finally:
        db.close()


def _delete_local_pdf(local_file_id):
    if not local_file_id:
        return
    from app.api.files import delete_file
    from app.db.database import SessionLocal
    db = SessionLocal()
    try:
        delete_file(int(local_file_id), db)
    finally:
        db.close()
    _clear_io_doc_cache()


def _clear_io_doc_cache():
    from app.core import plc_io_doc
    plc_io_doc.clear_cache()


IO_KIND = {"X": "IN", "Y": "OUT"}


async def _sync_table(client: BigDataClient, plc: dict, equip: int, f: dict) -> dict:
    plc_id = int(plc["id"])
    try:
        res = await client.io_points(equip)
        rows = io_rows(plc_id, res.get("points") or [])
        await asyncio.to_thread(_replace_io_points, plc_id, rows)
    except Exception as e:      # noqa: BLE001
        msg = f"I/O 표 반영 실패: {e}"
        _save_state(plc_id, f, "ERR", msg)
        return {"error": msg}
    msg = f"I/O {len(rows)}줄 반영"
    _save_state(plc_id, f, "OK", msg)
    _log(f"I/O 표 {plc['plc_code']}: {msg}")
    return {"message": msg}


def io_rows(plc_id: int, points: list) -> list:
    """수집기 I/O 표 줄 → bot_adm_plc_io_point 행 (같은 주소는 첫 줄만)"""
    out, seen = [], set()
    for i, p in enumerate(points):
        dev = str(p.get("address") or "").strip().upper()
        if not dev or dev in seen:
            continue
        seen.add(dev)
        note = " / ".join(x for x in [f"도면 {p['page']}쪽" if p.get("page") else "", p.get("note") or ""] if x)
        out.append({"plc_id": plc_id, "device": dev[:50], "io_kind": IO_KIND.get(dev[:1], "M"),
                    "signal_name": (p.get("name") or None) and str(p["name"])[:200],
                    "terminal_no": (p.get("terminal") or None) and str(p["terminal"])[:50],
                    "cable_no": (p.get("wire") or None) and str(p["wire"])[:50],
                    "com_group": (p.get("common") or None) and str(p["common"])[:50],
                    "power_group": (p.get("power") or None) and str(p["power"])[:50],
                    "check_note": note[:1000] or None, "sort_order": i, "updated_by": "collector"})
    return out


def _replace_io_points(plc_id: int, rows: list):
    with engine.begin() as c:
        c.execute(text("DELETE FROM ez_bot_mes.bot_adm_plc_io_point WHERE plc_id = :p"), {"p": plc_id})
        if rows:
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_adm_plc_io_point (plc_id, device, io_kind, signal_name, terminal_no, cable_no, "
                "com_group, power_group, check_note, is_sample, sort_order, updated_by) VALUES (:plc_id, :device, :io_kind, "
                ":signal_name, :terminal_no, :cable_no, :com_group, :power_group, :check_note, 0, :sort_order, :updated_by)"),
                rows)


# ------------------------------------------------------------------ 주기 동기화

def collector_plc_ids() -> list:
    return [int(r["id"]) for r in execute_query(
        "SELECT id FROM ez_bot_mes.bot_adm_plc WHERE value_source = 'BIGDATA' AND use_yn = 'Y' ORDER BY id")]


async def run_once() -> list:
    out = []
    for pid in collector_plc_ids():
        try:
            r = await sync_plc(pid)
        except Exception as e:      # noqa: BLE001
            r = {"plc": pid, "errors": [f"{type(e).__name__}: {e}"]}
        if r.get("program") or r.get("ioPdf") or r.get("ioTable") or r.get("removed"):
            out.append(r)
    return out


_last_error = {"msg": None, "at": 0.0}


async def plc_files_loop():
    if (os.getenv("PLC_FILES_SYNC_LOOP") or "1").strip() in ("0", "false", "off", "N"):
        _log("주기 동기화 꺼짐 (PLC_FILES_SYNC_LOOP)")
        return
    await asyncio.sleep(20)
    while True:
        try:
            changed = await run_once()
            for r in changed:
                _log(f"동기화 {json.dumps(r, ensure_ascii=False, default=str)[:400]}")
        except Exception as e:      # noqa: BLE001
            msg = f"{type(e).__name__}: {e}"
            if msg != _last_error["msg"] or time.time() - _last_error["at"] > 3600:
                _log(f"동기화 실패 {msg}")
                _last_error.update(msg=msg, at=time.time())
        await asyncio.sleep(LOOP_SEC)
