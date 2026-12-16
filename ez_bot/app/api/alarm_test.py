"""
alarm_test.py — PLC관리 › 알람 관리 › 알람테스트 · 기타설정(범위 ↔ 온도 주소) 경로 (2026-12-07)
관리 화면이 자바(BotAdmPlcAlarmTestController — 로그인·권한 sidebar.plc_alarm_plan·설비 범위 확인)를 거쳐 부른다.

  GET  /api/plc/alarm-test/pattern?facCode=              생산 중 LOT·패턴 기준 범위 + 짝지은 온도 주소 실시간 값·시뮬레이터 상태
  POST /api/plc/alarm-test/sim/point   {facCode, pointCode, action: value|release, target, rate}
                                       {facCode, item, action: demo, side: low|high}  시연 테스트(빠른 판정, 2026-12-08)
  POST /api/plc/alarm-test/sim/alarm   {facCode, plcCode, device, mode: on|off|release}
  GET  /api/plc/alarm-test/sim/alarm?facCode=&plcCode=&device=   고른 알람 비트의 시뮬레이터 상태
  GET  /api/plc/alarm-test/hardness?facCode=             진행 중 LOT·제품 경도 기준·최근 경도(bot_prc_spc)
  POST /api/plc/alarm-test/hardness    {facCode, woNo, surf1..3, core, ecd, memo}   예시 MES 에 '공정순회' 한 줄
  GET  /api/plc/alarm-test/pairing?facCode=              범위 항목 ↔ 온도 주소 짝 + 이름으로 찾은 후보
  POST /api/plc/alarm-test/pairing     {facCode, items:[{item, pointCode}]}
  POST /api/plc/alarm-test/pairing/auto {facCode, apply, overwrite}

⚠️ 내부 호출 전용 — X-EZBOT-Internal-Token (plc.py _deny 와 같은 규칙). 로그인 사용자는 X-EZBOT-User(URL 인코딩).
"""
import asyncio
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.plc import USER_HEADER, _deny
from app.core import alarm_test as at

router = APIRouter()


def _user(request: Request) -> Optional[str]:
    return unquote((request.headers.get(USER_HEADER) or "").strip())[:40] or None


def _bad(e):
    return JSONResponse(status_code=400, content={"ok": False, "error": "bad_request", "message": str(e)})


def _fail(e):
    print(f"[ALARM_TEST] 실패: {type(e).__name__}: {e}")
    return JSONResponse(status_code=502, content={"ok": False, "error": "failed",
                                                  "message": f"처리하지 못했습니다 ({type(e).__name__})"})


async def _body(request: Request) -> dict:
    try:
        b = await request.json()
    except Exception:
        b = None
    return b if isinstance(b, dict) else {}


async def _run(request: Request, fn):
    denied = _deny(request)
    if denied:
        return denied
    try:
        data = await fn()
    except ValueError as e:
        return _bad(e)
    except Exception as e:  # noqa: BLE001
        return _fail(e)
    return jsonable_encoder({"ok": True, **(data or {})})


@router.get("/plc/alarm-test/pattern")
async def pattern(request: Request, facCode: str):
    return await _run(request, lambda: at.pattern_overview(facCode))


@router.post("/plc/alarm-test/sim/point")
async def sim_point(request: Request):
    b = await _body(request)
    if str(b.get("action") or "") == "demo":
        # [테스트] 열 [미달]/[초과] 시연 (2026-12-08) — 자바 경로를 새로 만들지 않고 sim/point 로 받는다
        return await _run(request, lambda: at.sim_demo(b.get("facCode"), b.get("item"), str(b.get("side") or "")))
    return await _run(request, lambda: at.sim_point(b.get("facCode"), b.get("pointCode"), str(b.get("action") or ""),
                                                    b.get("target"), b.get("rate") or 0))


@router.post("/plc/alarm-test/range")
async def range_save(request: Request):
    """패턴알람 기준(하한·상한) 바꾸기 — 생산 중 패턴의 원본 MES 표 + bot_mst_pattern (2026-12-08)"""
    b = await _body(request)
    user = _user(request)
    return await _run(request, lambda: asyncio.to_thread(at.range_save, b.get("facCode"), b.get("item"),
                                                         b.get("lo"), b.get("hi"), user))


@router.post("/plc/alarm-test/sim/alarm")
async def sim_alarm(request: Request):
    b = await _body(request)
    return await _run(request, lambda: at.sim_alarm(b.get("facCode"), b.get("plcCode"), b.get("device"),
                                                    str(b.get("mode") or "")))


@router.get("/plc/alarm-test/sim/alarm")
async def sim_alarm_state(request: Request, facCode: str, plcCode: str, device: str):
    return await _run(request, lambda: at.sim_alarm_state(facCode, plcCode, device))


@router.get("/plc/alarm-test/hardness")
async def hardness(request: Request, facCode: str):
    return await _run(request, lambda: asyncio.to_thread(at.hardness_overview, facCode))


@router.post("/plc/alarm-test/hardness")
async def hardness_save(request: Request):
    b = await _body(request)
    user = _user(request)
    return await _run(request, lambda: asyncio.to_thread(at.hardness_save, b.get("facCode"), b, user))


@router.get("/plc/alarm-test/pairing")
async def pairing(request: Request, facCode: str):
    return await _run(request, lambda: at.pairing(facCode))


@router.post("/plc/alarm-test/pairing")
async def pairing_save(request: Request):
    b = await _body(request)
    user = _user(request)
    return await _run(request, lambda: at.save_pairing(b.get("facCode"), b.get("items"), user))


@router.post("/plc/alarm-test/pairing/auto")
async def pairing_auto(request: Request):
    b = await _body(request)
    user = _user(request)
    return await _run(request, lambda: at.auto_pairing(b.get("facCode"), bool(b.get("apply")), bool(b.get("overwrite")), user))
