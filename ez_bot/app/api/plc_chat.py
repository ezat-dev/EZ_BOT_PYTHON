"""
plc_chat.py — 챗봇 "PLC 입출력" 흐름 (md/plc-flow-contract.md §5)
  질문영역 칩 → 주소/코멘트 입력 → 후보 선택 → 래더 모달(값 · 판정 근거 · 설명)

경로 — 위젯이 부른다 (Vite 프록시 경유). 응답 모양은 다른 위젯 경로처럼 실패 시 {"error", "message"}.
  GET  /api/chat/plc/plcs       대화방 설비에 연결된 PLC 목록 (결정 K1)
  GET  /api/chat/plc/search     주소/코멘트 낱말 검색 → 후보 최대 20 (결정 K2)
  POST /api/chat/plc/diagnose   진단 — 판정 근거 + DB에 있는 설명을 바로 (LLM 없이)
  POST /api/chat/plc/explain    DB에 없던 설명을 LLM으로 (요청당 3회 상한) — 판정을 먼저 보여주고 나중에 붙인다 (§6)
  GET  /api/chat/plc/device     모달에서 하위 디바이스(▸) 펼치기용 조건 트리 (값 없음)
  POST /api/chat/plc/refresh    모달 [PLC 새로고침] — 모달에 보이는 주소 값만 다시 읽기 (결정 K5)
  GET  /api/chat/plc/sim/can    값 변경 창을 열 수 있는지 (메인관리자 + 시뮬레이터 PLC)
  POST /api/chat/plc/sim/set    시뮬레이터 값 바꾸기 — on/off/value/release

⚠️ 권한: 메인관리자 또는 has_permission(user_id, "sidebar.plc_ladder", "can_read") (결정 K6).
⚠️ user_id 는 위젯이 보내는 값이라 서버가 검증하지 못한다 — 기존 위젯 경로(설비상태조회 쓰기 권한 포함)와 같은 한계.
   위젯 인증(서명된 토큰 등)이 생기면 _context 한 곳만 바꾸면 된다.
⚠️ 읽기 전용 — PLC에 값을 쓰지 않는다. PLC 읽기는 plc_gateway 를 거쳐 PLC당 5초에 한 번.
   예외: /chat/plc/sim/* (2026-12-22) — 메인관리자가 수집기 시뮬레이터 값만 바꾼다(실제 PLC 아님).
"""
import asyncio
from typing import List, Optional

from fastapi import APIRouter
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel

from app.core.ladder_eval import name_of
from app.core.plc_diagnosis_service import diagnose_device
from app.core.plc_gateway import get_gateway
from app.core.plc_ladder_db import LadderDb

router = APIRouter()

PLC_LADDER_RESOURCE = "sidebar.plc_ladder"
SEARCH_LIMIT = 20
MAX_REFRESH_DEVICES = 100


def _err(code, message):
    return {"error": code, "message": message}


def _fac_code_of(session_id):
    from app.core.db_query import execute_query
    # 2026-12-08: 설비관리에서 미사용(또는 없는) 설비면 설비 없음으로 본다
    rows = execute_query("""SELECT s.fac_code FROM ez_bot_mes.bot_adm_session s
                            JOIN ez_bot_mes.bot_mst_facility f ON f.fac_code = s.fac_code AND f.use_yn = 'Y'
                            WHERE s.session_id = :s""", {"s": session_id})
    return rows[0]["fac_code"] if rows and rows[0].get("fac_code") else None


def _can_read(user_id):
    uid = (user_id or "").strip()
    if not uid or uid == "guest":
        return False
    from app.core.permissions import has_permission, is_main_admin
    return is_main_admin(uid) or has_permission(uid, PLC_LADDER_RESOURCE, "can_read")


async def _context(session_id, user_id, plc_code=None):
    """→ (ctx, None) 또는 (None, 오류 dict). ctx = {fac_code, plcs, plc}"""
    if not session_id:
        return None, _err("BAD_REQUEST", "session_id가 필요합니다.")
    fac_code = await asyncio.to_thread(_fac_code_of, session_id)
    if not fac_code:
        return None, _err("FACILITY_NOT_SELECTED", "설비를 먼저 선택해주세요.")
    if not await asyncio.to_thread(_can_read, user_id):
        print(f"[PLC_CHAT] 권한 없음 user={user_id or '-'} session={session_id}")
        return None, _err("FORBIDDEN", "PLC 값을 볼 권한이 없습니다. 관리자에게 'PLC 래더 조회' 권한을 요청하세요.")
    plcs = await asyncio.to_thread(LadderDb().plcs_for_facility, fac_code)
    if not plcs:
        return None, _err("NO_PLC", "이 설비에 연결된 PLC가 없습니다.")
    plc = None
    if plc_code:
        plc = next((p for p in plcs if p["plc_code"] == plc_code), None)
        if plc is None:
            return None, _err("PLC_NOT_IN_FACILITY", "이 설비에 연결된 PLC가 아닙니다.")
    return {"fac_code": fac_code, "plcs": plcs, "plc": plc}, None


def _save_log(session_id, question, answer):
    """대화 기록 — 출처 "PLC" (chat.get_recent_history 의 문맥 재작성에서는 뺀다)"""
    try:
        from app.db.database import SessionLocal
        from app.db.models import ChatLog
        db = SessionLocal()
        try:
            log = ChatLog(session_id=session_id, question=question, answer=answer, source="PLC")
            db.add(log)
            db.commit()
            return log.id
        finally:
            db.close()
    except Exception as e:
        print(f"[PLC_CHAT] 대화 기록 저장 실패(무시): {e}")
        return None


# =============================================
# PLC / 검색
# =============================================
@router.get("/chat/plc/plcs")
async def chat_plc_list(session_id: str, user_id: str = "guest"):
    ctx, err = await _context(session_id, user_id)
    if err:
        return err
    return {"plcs": [{"plcCode": p["plc_code"], "plcName": p["plc_name"]} for p in ctx["plcs"]]}


@router.get("/chat/plc/search")
async def chat_plc_search(session_id: str, plc_code: str, q: str, user_id: str = "guest"):
    ctx, err = await _context(session_id, user_id, plc_code)
    if err:
        return err
    keyword = (q or "").strip()
    if not keyword:
        return _err("BAD_REQUEST", "주소나 코멘트를 입력해주세요.")
    rows = await asyncio.to_thread(LadderDb().search_devices, ctx["plc"]["id"], keyword, SEARCH_LIMIT)
    items = [{"plcCode": ctx["plc"]["plc_code"], "device": r["device"], "comment": r.get("comment"),
              "label": name_of(r["device"], r.get("comment")),
              "hasLadder": r["output_count"] > 0} for r in rows]
    # 지금 값 + "ON일 때 의미"로 상태 — 이상을 앞으로 (2026-11-30)
    from app.core.signal_meaning import attach_status, status_summary
    try:
        items = await attach_status(items)
    except Exception as e:
        print(f"[PLC_CHAT] 후보 상태 생략: {e}")
    return {"items": items, "statusSummary": status_summary(items)}


@router.get("/chat/plc/active")
async def chat_plc_active(session_id: str, user_id: str = "guest", plc_code: str = ""):
    """PLC 입출력 칩을 누르면 먼저 보여 주는 목록
       2026-12-08: 지금 켜져 있는 출력 Y · 내부 비트 (입력 X · 알람 · "ON이면 이상" 신호 제외, 코멘트 있는 것만)
       (예전: 2026-12-02 "ON이면 이상" 신호 → 2026-12-07 알람 제외)"""
    # 2026-12-15: plc_code 를 주면 고른 PLC(설비)만 — 칩을 누르면 먼저 PLC를 고르고 그 PLC의 목록을 보여 준다
    ctx, err = await _context(session_id, user_id, plc_code or None)
    if err:
        return err
    from app.core.plc_active import active_faults
    r = await active_faults([ctx["plc"]] if ctx["plc"] else ctx["plcs"], kind="on_io")
    print(f"[PLC_CHAT] 켜진 출력·비트 fac={ctx['fac_code']} {r['total']}건 (확인 {r['checked']}개) user={user_id or '-'}")
    return jsonable_encoder(r)


@router.get("/chat/alarm-forecast")
async def chat_alarm_forecast(session_id: str, user_id: str = "guest"):
    """위젯 상단 배너 — 1분마다 묻는다 (2026-12-02: 배너 알림 설정 반영)
    알람 발생·알람 예상(반복)·문제 예상(추세)·경도·테스트. PLC 항목은 'PLC 래더 조회' 권한이 있을 때만"""
    if not session_id:
        return _err("BAD_REQUEST", "session_id가 필요합니다.")
    fac_code = await asyncio.to_thread(_fac_code_of, session_id)
    if not fac_code:
        return _err("FACILITY_NOT_SELECTED", "설비를 먼저 선택해주세요.")
    can_plc = await asyncio.to_thread(_can_read, user_id)
    plcs = await asyncio.to_thread(LadderDb().plcs_for_facility, fac_code) if can_plc else []
    from app.core.banner import banner_for
    return jsonable_encoder(await banner_for(fac_code, plcs, can_plc=can_plc))


# =============================================
# 진단 / 설명
# =============================================
class DiagnoseRequest(BaseModel):
    session_id: str
    plc_code: str
    device: str
    user_id: str = "guest"


def _diagnosis_body(r):
    if not r.get("ok"):
        return _err((r.get("error") or "PLC_UNAVAILABLE").upper(), r.get("message") or "진단하지 못했습니다.")
    keep = ("plcCode", "device", "answer", "explanations", "pendingExplain", "readOk", "readAt", "retryAfterSec",
            "plcState", "message", "warnings", "ladder", "values", "io", "signals", "parts", "steps", "history")
    return jsonable_encoder({k: r.get(k) for k in keep})


@router.post("/chat/plc/diagnose")
async def chat_plc_diagnose(request: DiagnoseRequest):
    ctx, err = await _context(request.session_id, request.user_id, request.plc_code)
    if err:
        return err
    # ✅ 판정 근거 + DB에 있는 설명만 바로 돌려준다 (LLM은 /explain 에서 — 느린 LLM을 기다리지 않게)
    r = await diagnose_device(request.plc_code, request.device, user=request.user_id,
                              session_id=request.session_id, max_llm=0)
    body = _diagnosis_body(r)
    if r.get("ok"):
        # 간단 요약 — 이상 신호면 언제부터·켜지면 멈추는 출력 (2026-12-02)
        try:
            from app.core.plc_active import brief_for
            dev = str(r.get("device") or request.device).upper()
            entry = (r.get("values") or {}).get(dev) if isinstance(r.get("values"), dict) else None
            body["brief"] = (await brief_for(ctx["plc"], dev, entry)).get("text") or None
        except Exception as e:
            print(f"[PLC_CHAT] 간단 요약 생략: {e}")
        body["chat_log_id"] = await asyncio.to_thread(
            _save_log, request.session_id, f"[PLC] {r['device']} 진단", r["answer"])
    return body


@router.post("/chat/plc/explain")
async def chat_plc_explain(request: DiagnoseRequest):
    ctx, err = await _context(request.session_id, request.user_id, request.plc_code)
    if err:
        return err
    # 같은 PLC는 5초 안이면 게이트웨이가 직전 값을 돌려주므로, 보통 /diagnose 와 같은 값으로 판정한다
    r = await diagnose_device(request.plc_code, request.device, user=request.user_id, session_id=request.session_id)
    return _diagnosis_body(r)


# =============================================
# 모달 — 하위 디바이스 펼치기 / 새로고침
# =============================================
@router.get("/chat/plc/device")
async def chat_plc_device(session_id: str, plc_code: str, device: str, user_id: str = "guest"):
    ctx, err = await _context(session_id, user_id, plc_code)
    if err:
        return err
    view = await asyncio.to_thread(LadderDb().device_view, ctx["plc"]["id"], device)
    return jsonable_encoder(view)


class RefreshRequest(BaseModel):
    session_id: str
    plc_code: str
    devices: List[str]
    user_id: str = "guest"


@router.post("/chat/plc/refresh")
async def chat_plc_refresh(request: RefreshRequest):
    ctx, err = await _context(request.session_id, request.user_id, request.plc_code)
    if err:
        return err
    devices = [d for d in dict.fromkeys(str(x).strip().upper() for x in request.devices or []) if d][:MAX_REFRESH_DEVICES]
    if not devices:
        return _err("BAD_REQUEST", "읽을 주소가 없습니다.")
    result = await get_gateway().read(request.plc_code, devices, user=request.user_id)
    body = result.body or {}
    if result.status == 400 or "values" not in body:
        return _err((body.get("error") or "PLC_UNAVAILABLE").upper(), body.get("message") or "PLC 값을 읽지 못했습니다.")
    return body


# =============================================
# 메인관리자 전용 — 시뮬레이터 값 바꾸기 (2026-12-22 사용자 요청)
#   래더 주소를 더블클릭 → 값 변경 창 → 비트 ON/OFF 고정, 워드 값 고정, 원래대로(자동 신호)
#   조건이 안 맞는 신호를 바꿔 가며 래더 판정을 시험하려는 용도.
# ⚠️ 수집기 시뮬레이터 목록(/sim/api/plcs)에 있는 PLC 만 — 실제 PLC 에는 쓰지 않는다(sim_control 이 시뮬레이터 API 만 부른다).
# ⚠️ user_id 는 위젯 URL 값이라 서버가 검증하지 못한다(모듈 머리 설명과 같은 한계) — 시뮬레이터 한정이라 위험이 작다.
#    MES 로그인 연동 때 _context 와 같이 바꾼다. 바꾼 기록은 이 로그 + 수집기 감사 로그에 남는다.
# =============================================
def _is_main_admin(user_id):
    uid = (user_id or "").strip()
    if not uid or uid == "guest":
        return False
    from app.core.permissions import is_main_admin
    return is_main_admin(uid)


async def _sim_equip(plc_code):
    """PLC 코드 → (시뮬레이터 equipId, None) 또는 (None, 안내 문구)"""
    from app.core import sim_control as sc
    from app.core.bigdata_status import _client
    client = _client()
    try:
        info = await client.find_plc(plc_code)
    finally:
        await client.aclose()
    if not info or info.get("equipId") is None:
        return None, "수집기에 등록되지 않은 PLC라 값을 바꿀 수 없습니다."
    equip = int(info["equipId"])
    if equip not in await sc.sim_equips():
        return None, "시뮬레이터 PLC가 아니라 값을 바꿀 수 없습니다. (실제 PLC에는 쓰지 않습니다)"
    return equip, None


def _sim_address(dev, action):
    """래더 주소 → 시뮬레이터(수집기 태그) 주소. 타이머·카운터는 수집기가 접점(TS/CS/STS)과 현재값(TN/CN/STN)으로 나눠 모은다
       (plc_gateway._BIGDATA_TIMER 와 같은 규칙) — ON/OFF 는 접점, 값은 현재값으로 보낸다."""
    import re
    from app.core.plc_gateway import _BIGDATA_TIMER
    m = re.fullmatch(r"(ST|T|C)(\d+)", dev)
    if not m:
        return dev
    contact, current = _BIGDATA_TIMER[m.group(1)]
    return (current if action == "value" else contact) + m.group(2)


@router.get("/chat/plc/sim/can")
async def chat_plc_sim_can(session_id: str, plc_code: str, user_id: str = "guest"):
    """값 변경 창을 열 수 있는지 — 메인관리자 + 시뮬레이터 PLC. 아니면 canEdit=false (오류 아님)"""
    ctx, err = await _context(session_id, user_id, plc_code)
    if err:
        return {"canEdit": False, "message": err["message"]}
    if not await asyncio.to_thread(_is_main_admin, user_id):
        return {"canEdit": False, "message": "메인관리자만 값을 바꿀 수 있습니다."}
    try:
        equip, msg = await _sim_equip(plc_code)
    except Exception as e:  # noqa: BLE001 — 수집기·시뮬레이터에 닿지 못함
        print(f"[PLC_SIM] 시뮬레이터 확인 실패 plc={plc_code}: {type(e).__name__}")
        return {"canEdit": False, "message": "시뮬레이터에 연결하지 못했습니다."}
    return {"canEdit": equip is not None, "message": msg}


SIM_PULSE_SEC = 2.0     # 펄스 길이 — 수집기가 1초마다 읽어서 이보다 짧으면 기록·래더에 안 잡힐 수 있다


class SimSetRequest(BaseModel):
    session_id: str
    plc_code: str
    device: str
    action: str                 # on | off | pulse_on | pulse_off | value | release
    value: Optional[float] = None
    user_id: str = "guest"


@router.post("/chat/plc/sim/set")
async def chat_plc_sim_set(request: SimSetRequest):
    from app.core import sim_control as sc
    ctx, err = await _context(request.session_id, request.user_id, request.plc_code)
    if err:
        return err
    if not await asyncio.to_thread(_is_main_admin, request.user_id):
        return _err("FORBIDDEN", "메인관리자만 값을 바꿀 수 있습니다.")
    action = str(request.action or "").lower()
    if action not in ("on", "off", "pulse_on", "pulse_off", "value", "release"):
        return _err("BAD_REQUEST", "바꾸는 방식이 올바르지 않습니다.")
    try:
        equip, msg = await _sim_equip(request.plc_code)
        if equip is None:
            return _err("NOT_SIMULATOR", msg)
        dev = _sim_address(sc._addr(request.device), action)
        if action == "release":
            r = await sc.release(equip, dev)
        elif action in ("on", "off"):
            r = await sc.set_bit(equip, dev, action == "on")
        elif action in ("pulse_on", "pulse_off"):
            # ON 펄스: 잠깐 ON → OFF 로 고정 / OFF 펄스: 잠깐 OFF → ON 으로 고정 (2026-12-22 사용자 요청)
            on = action == "pulse_on"
            await sc.set_bit(equip, dev, on)
            await asyncio.sleep(SIM_PULSE_SEC)
            r = await sc.set_bit(equip, dev, not on)
        else:
            if request.value is None:
                return _err("BAD_REQUEST", "바꿀 값을 넣어 주세요.")
            r = await sc.set_value(equip, dev, request.value, 0, 1.0)
    except sc.SimError as e:
        return _err("SIM_ERROR", str(e))
    except Exception as e:  # noqa: BLE001
        print(f"[PLC_SIM] 값 바꾸기 실패 plc={request.plc_code} dev={request.device}: {type(e).__name__}")
        return _err("SIM_ERROR", "시뮬레이터 값을 바꾸지 못했습니다.")
    print(f"[PLC_SIM] user={request.user_id} plc={request.plc_code} {dev} {action}"
          f"{'' if request.value is None else ' ' + str(request.value)}")
    return jsonable_encoder({"ok": True, "device": dev, "action": action, **(r or {})})


# =============================================
# 위젯 알림 목록·이력·조치완료 (2026-12-02) — app/core/notice.py
# =============================================
@router.get("/chat/notices")
async def chat_notices(session_id: str, user_id: str = "guest"):
    """지금 설비의 발생(OPEN) 알림 → {items, summary:{counts, text}, facCode}"""
    if not session_id:
        return _err("BAD_REQUEST", "session_id가 필요합니다.")
    fac_code = await asyncio.to_thread(_fac_code_of, session_id)
    if not fac_code:
        return _err("FACILITY_NOT_SELECTED", "설비를 먼저 선택해주세요.")
    from app.core import notice as nt
    items = await asyncio.to_thread(nt.open_list, fac_code)
    return jsonable_encoder({"facCode": fac_code, "items": items, "summary": nt.summary(items),
                             "fastPoll": bool(nt.demo_items(fac_code))})


@router.get("/chat/notices/history")
async def chat_notice_history(session_id: str, user_id: str = "guest", date_from: str = None, date_to: str = None,
                              category: str = None, status: str = None, all_facilities: bool = False):
    """이력 — 발생·완료·조치완료 모두. 기본은 지금 설비"""
    fac_code = await asyncio.to_thread(_fac_code_of, session_id) if session_id else None
    from app.core import notice as nt
    rows = await asyncio.to_thread(nt.history, None if all_facilities else fac_code, date_from, date_to,
                                   (category or "").upper() or None, (status or "").upper() or None)
    return jsonable_encoder({"items": rows})


class NoticeAckRequest(BaseModel):
    session_id: str
    user_id: str = "guest"
    note: str = ""


@router.post("/chat/notices/{notice_id}/ack")
async def chat_notice_ack(notice_id: int, request: NoticeAckRequest):
    """조치완료 — 목록에서 빠지고 이력에만 남는다"""
    fac_code = await asyncio.to_thread(_fac_code_of, request.session_id)
    from app.core import notice as nt
    try:
        n = await asyncio.to_thread(nt.ack, notice_id, request.user_id, request.note, fac_code)
    except PermissionError as e:
        return _err("FORBIDDEN", str(e))
    if not n:
        return _err("NOT_OPEN", "이미 완료됐거나 조치완료된 알림입니다.")
    print(f"[NOTICE] 조치완료 id={notice_id} fac={fac_code} user={request.user_id}")
    return {"ok": True}


@router.get("/chat/notices/{notice_id}/standard")
async def chat_notice_standard(notice_id: int, session_id: str, user_id: str = "guest"):
    """[기준정보 확인] — 기준값·현재값·생산 중 LOT 설명 텍스트"""
    from app.core import notice as nt
    n = await asyncio.to_thread(nt.get_one, notice_id)
    if not n:
        return _err("NOT_FOUND", "알림을 찾지 못했습니다.")
    try:
        detail = await asyncio.to_thread(nt.standard_detail, n["facCode"])
    except Exception as e:
        print(f"[NOTICE] 기준정보 확인 — 생산 중 작업·패턴을 읽지 못함: {e}")
        detail = None
    return jsonable_encoder({"notice": n, "text": nt.standard_text(n, detail)})
