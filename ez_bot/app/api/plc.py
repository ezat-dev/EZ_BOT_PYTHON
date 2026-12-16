"""
plc.py — POST /api/plc/read : 관리 백엔드(자바)가 부르는 PLC 값 읽기 경로 (계약서 §2-4)
챗봇 흐름은 이 경로를 거치지 않고 plc_gateway.get_gateway().read() 를 직접 부른다 (같은 함수·같은 캐시).

⚠️ 내부 호출 전용 — 헤더 X-EZBOT-Internal-Token 이 .env 의 PLC_INTERNAL_TOKEN 과 같아야만 받는다.
   위젯의 Vite 프록시가 /api 전체를 Python으로 넘기고 공유기 포워딩으로 인터넷에서도 닿기 때문에,
   보낸 쪽 주소만으로는 관리 백엔드와 구분할 수 없다 (둘 다 103번 PC에서 온 것으로 보임). (결정 D9)
⚠️ PLC_INTERNAL_TOKEN 이 비어 있으면 모든 요청을 거부한다.
"""
import asyncio
import hmac
import os
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.core.plc_gateway import get_gateway
from app.core.plc_symptom_cache import SymptomCacheStore

router = APIRouter()

TOKEN_HEADER = "X-EZBOT-Internal-Token"
USER_HEADER  = "X-EZBOT-User"     # 관리 백엔드가 확인한 로그인 ID — 읽기 기록용


def _token_ok(request: Request) -> bool:
    expected = (os.getenv("PLC_INTERNAL_TOKEN") or "").strip()
    if not expected:
        return False
    given = (request.headers.get(TOKEN_HEADER) or "").strip()
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


@router.post("/plc/read")
async def plc_read(request: Request):
    # ✅ async def — LLM 호출(동기 함수, 스레드풀)이 오래 걸려도 이 경로는 이벤트 루프에서 바로 처리된다
    if not _token_ok(request):
        client = request.client.host if request.client else "-"
        print(f"[PLC] /api/plc/read 거부 — 내부 토큰 불일치 또는 미설정 (from {client})")
        return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden", "message": "권한이 없습니다."})
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        return JSONResponse(status_code=400, content={"ok": False, "error": "bad_request",
                                                      "message": "요청 본문은 JSON 객체여야 합니다."})
    user = (request.headers.get(USER_HEADER) or "").strip()[:64] or None
    result = await get_gateway().read(body.get("plcCode"), body.get("addresses"), user=user)
    return JSONResponse(status_code=result.status, content=result.body)


# =============================================
# 이상현상(래더 진단) 설명 캐시 — 목록 / 삭제 (래더가 수정됐을 때를 대비)
# 반복알람 매뉴얼 캐시(/api/adm/alarm-manual-cache)와 같은 역할이지만, 이쪽은 내부 토큰이 있어야 한다(결정 L3).
# 관리 화면은 자바(로그인·권한 확인)를 거쳐 부른다. 래더 업로드·다시 파싱 때는 자바가 그 PLC 행을 직접 지운다.
# =============================================
def _deny(request: Request):
    if _token_ok(request):
        return None
    client = request.client.host if request.client else "-"
    print(f"[PLC] {request.url.path} 거부 — 내부 토큰 불일치 또는 미설정 (from {client})")
    return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden", "message": "권한이 없습니다."})


@router.get("/plc/symptom-cache")
async def list_symptom_cache(request: Request, plcCode: str, device: Optional[str] = None):
    denied = _deny(request)
    if denied:
        return denied
    rows = await asyncio.to_thread(SymptomCacheStore().list, plcCode, device)
    return {"ok": True, "items": jsonable_encoder(rows)}


@router.delete("/plc/symptom-cache")
async def delete_symptom_cache(request: Request, plcCode: str, id: Optional[int] = None, device: Optional[str] = None):
    """id 가 있으면 그 행 하나, device 가 있으면 그 디바이스 전부, 둘 다 없으면 그 PLC 전부"""
    denied = _deny(request)
    if denied:
        return denied
    store = SymptomCacheStore()
    if id is not None:
        deleted = await asyncio.to_thread(store.delete_one, plcCode, id)
    elif device:
        deleted = await asyncio.to_thread(store.delete_device, plcCode, device)
    else:
        deleted = await asyncio.to_thread(store.delete_plc, plcCode)
    print(f"[PLC] 이상현상 캐시 삭제 plc={plcCode} id={id} device={device} → {deleted}건")
    return {"ok": True, "deleted": deleted}


# =============================================
# PLC 프로그램 파일(.gxw) → 래더 CSV 글 + 디바이스 코멘트 (2026-11-28)
# 관리 백엔드(자바)가 업로드받은 파일을 그대로(application/octet-stream) 넘기고,
# 받은 CSV 글을 기존 CSV 업로드 경로(LadderParser)로 저장한다. 파일은 여기서 저장하지 않는다.
# =============================================
MAX_PROJECT_BYTES = 64 * 1024 * 1024


@router.post("/plc/project/convert")
async def convert_plc_project(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import gxw_reader
    content = await request.body()
    if not content:
        return JSONResponse(status_code=400, content={"ok": False, "error": "empty", "message": "파일이 비어 있습니다."})
    if len(content) > MAX_PROJECT_BYTES:
        return JSONResponse(status_code=400, content={"ok": False, "error": "too_large",
                                                      "message": "파일이 너무 큽니다. (최대 64MB)"})
    from urllib.parse import unquote_plus
    name = unquote_plus(request.headers.get("X-EZBOT-File-Name") or "").strip()[:200]   # 자바 URLEncoder 로 인코딩해서 보냄(한글 파일명)
    try:
        project = await asyncio.to_thread(gxw_reader.read_project, content)
    except gxw_reader.GxwError as e:
        print(f"[PLC] 프로그램 파일 변환 실패 file={name or '-'}: {e}")
        return JSONResponse(status_code=400, content={"ok": False, "error": "bad_project", "message": str(e)})
    project_name = name.rsplit(".", 1)[0] if name else ""
    codes = gxw_reader.unique_category_codes(project.programs)
    programs = [{
        "name": p.name,
        "categoryCode": code,
        "instructionCount": p.instruction_count,
        "unknown": p.unknown,
        "inferred": p.inferred,
        "csv": gxw_reader.to_csv_text(project, p, project_name),
    } for p, code in zip(project.programs, codes)]
    print(f"[PLC] 프로그램 파일 변환 file={name or '-'} cpu={project.cpu or '-'} "
          f"프로그램 {len(programs)}개 코멘트 {len(project.comments)}개")
    return {"ok": True, "cpu": project.cpu, "plcInformation": project.plc_information,
            "programs": programs, "comments": project.comments}


@router.delete("/plc/symptom-cache/orphans")
async def delete_symptom_cache_orphans(request: Request, plcCode: str):
    """래더를 다시 올려 없어진 출력(output_id)의 행만 정리"""
    denied = _deny(request)
    if denied:
        return denied
    deleted = await asyncio.to_thread(SymptomCacheStore().delete_orphans, plcCode)
    print(f"[PLC] 이상현상 캐시 정리(없어진 출력) plc={plcCode} → {deleted}건")
    return {"ok": True, "deleted": deleted}


# =============================================
# 신호의 "ON일 때 의미" — 관리 화면(PLC관리 › 신호 의미 관리)이 자바를 거쳐 부른다 (2026-11-30)
# 판정 규칙은 app/core/signal_meaning.py 한 곳. 관리자 확정값은 bot_adm_plc_device_comment.on_meaning
# =============================================
@router.get("/plc/signal-meaning")
async def list_signal_meaning(request: Request, plcId: int, force: bool = False):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import signal_meaning as sm
    table = await sm.table_for(plcId, force=force)
    items = sorted(table.values(), key=lambda v: (not v.get("check"), v["device"][:1], len(v["device"]), v["device"]))
    return jsonable_encoder({"ok": True, "summary": sm.summarize(table), "items": items})


@router.post("/plc/signal-meaning")
async def save_signal_meaning(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or not body.get("plcId") or not isinstance(body.get("items"), list):
        return JSONResponse(status_code=400, content={"ok": False, "error": "bad_request",
                                                      "message": "plcId와 items가 필요합니다."})
    from urllib.parse import unquote
    from app.core import signal_meaning as sm
    user = unquote((request.headers.get(USER_HEADER) or "").strip())[:20] or None
    n = await asyncio.to_thread(sm.save_admin, int(body["plcId"]), body["items"], user)
    print(f"[PLC] 신호 의미 확정 plc={body['plcId']} {n}건 user={user or '-'}")
    return {"ok": True, "saved": n}


# =============================================
# 알람 예상 규칙(② 값 추세) — 관리 화면(PLC관리 › 알람 예상 규칙)이 자바를 거쳐 부른다 (2026-12-02)
# 추천·미리보기·저장 로직은 app/core/alarm_pairing.py. 확정(CONFIRMED)된 규칙만 챗봇 알람 예상 배너에 쓴다.
# =============================================
async def _rule_plc(plc_id):
    from app.core.signal_meaning import _plc_row
    plc = await asyncio.to_thread(_plc_row, int(plc_id))
    if not plc:
        return None, JSONResponse(status_code=400, content={"ok": False, "error": "bad_request", "message": "PLC를 찾을 수 없습니다."})
    if str(plc.get("value_source") or "").upper() != "BIGDATA":
        return None, JSONResponse(status_code=400, content={"ok": False, "error": "bad_request",
                                                            "message": "수집기(BIGDATA)로 값을 읽는 PLC만 알람 예상 규칙을 만들 수 있습니다."})
    return plc, None


def _bad(e):
    return JSONResponse(status_code=400, content={"ok": False, "error": "bad_request", "message": str(e)})


@router.get("/plc/alarm-rules")
async def list_alarm_rules(request: Request, plcId: int):
    denied = _deny(request)
    if denied:
        return denied
    plc, err = await _rule_plc(plcId)
    if err:
        return err
    from app.core import alarm_pairing as ap
    try:
        return jsonable_encoder({"ok": True, **await ap.list_alarms(plc)})
    except ValueError as e:
        return _bad(e)


@router.get("/plc/alarm-rules/suggest")
async def suggest_alarm_rule(request: Request, plcId: int, device: str):
    denied = _deny(request)
    if denied:
        return denied
    plc, err = await _rule_plc(plcId)
    if err:
        return err
    from app.core import alarm_pairing as ap
    try:
        return jsonable_encoder({"ok": True, **await ap.suggest(plc, device)})
    except ValueError as e:
        return _bad(e)


@router.post("/plc/alarm-rules/preview")
async def preview_alarm_rule(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or not body.get("plcId") or not body.get("device") or not body.get("pvTag"):
        return _bad("plcId, device, pvTag가 필요합니다.")
    plc, err = await _rule_plc(body["plcId"])
    if err:
        return err
    from app.core import alarm_pairing as ap
    try:
        return jsonable_encoder({"ok": True, **await ap.preview(plc, body["device"], body["pvTag"], body.get("rule"))})
    except ValueError as e:
        return _bad(e)


@router.post("/plc/alarm-rules")
async def save_alarm_rule(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or not body.get("plcId") or not body.get("device"):
        return _bad("plcId와 device가 필요합니다.")
    plc, err = await _rule_plc(body["plcId"])
    if err:
        return err
    from urllib.parse import unquote
    from app.core import alarm_pairing as ap
    user = unquote((request.headers.get(USER_HEADER) or "").strip())[:20] or None
    try:
        rid = await asyncio.to_thread(ap.save_rule, plc, body["device"], body, user)
    except ValueError as e:
        return _bad(e)
    print(f"[PLC] 알람 예상 규칙 저장 plc={plc['plc_code']} {str(body['device']).upper()} "
          f"{body.get('rule_type')} {body.get('status')} id={rid} user={user or '-'}")
    return {"ok": True, "id": rid}


# =============================================
# 챗봇 배너 알림 설정·테스트 (2026-12-02) — 관리 화면: PLC관리 > 배너 알림 설정
# =============================================
def _banner_user(request: Request):
    from urllib.parse import unquote
    return unquote((request.headers.get(USER_HEADER) or "").strip())[:20] or None


async def _json_body(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = None
    return body if isinstance(body, dict) else None


@router.get("/plc/banner/settings")
async def banner_settings(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import banner as bn
    s = await asyncio.to_thread(bn.load_settings, force=True)
    return jsonable_encoder({"ok": True, "settings": s, "kindLabel": bn.KIND_LABEL,
                             "hardnessDefault": bn.HARDNESS_DEFAULT})


@router.post("/plc/banner/settings")
async def banner_settings_save(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or not body.get("kind"):
        return _bad("kind가 필요합니다.")
    from app.core import banner as bn
    kind, user = str(body["kind"]).upper(), _banner_user(request)
    try:
        s = await asyncio.to_thread(bn.save_setting, kind, body, user)
    except ValueError as e:
        return _bad(e)
    print(f"[PLC] 배너 설정 저장 {kind} enabled={s['enabled']} within={s['withinMin']} facs={s['facCodes'] or '전체'} user={user or '-'}")
    return jsonable_encoder({"ok": True, "setting": s})


@router.get("/plc/banner/preview")
async def banner_preview(request: Request, facCode: str):
    """설비 하나 — 지금 위젯 배너에 뜰 내용 (실제 데이터 + 살아 있는 테스트 배너)"""
    denied = _deny(request)
    if denied:
        return denied
    from app.core import banner as bn
    from app.core.plc_ladder_db import LadderDb
    plcs = await asyncio.to_thread(LadderDb().plcs_for_facility, facCode)
    r = await bn.banner_for(facCode, plcs)
    return jsonable_encoder({"ok": True, "plcCount": len(plcs), **r})


@router.get("/plc/banner/tables")
async def banner_tables(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import banner as bn
    return jsonable_encoder({"ok": True, "schema": bn.SCHEMA, "tables": await asyncio.to_thread(bn.schema_tables)})


@router.post("/plc/banner/test")
async def banner_test(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request) or {}
    from app.core import banner as bn
    user = _banner_user(request)
    try:
        await asyncio.to_thread(bn.add_test, body, user)
    except (ValueError, TypeError) as e:
        return _bad(e)
    print(f"[PLC] 테스트 배너 fac={body.get('facCode')} {body.get('kind')} {body.get('minutes')}분 user={user or '-'}")
    return {"ok": True}


@router.post("/plc/banner/test/clear")
async def banner_test_clear(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request) or {}
    if not body.get("facCode"):
        return _bad("facCode가 필요합니다.")
    from app.core import banner as bn
    n = await asyncio.to_thread(bn.clear_tests, body["facCode"])
    return {"ok": True, "deleted": n}



# =============================================
# 알림 (관리 화면) — 판정 상태·테스트 알림·이력 (2026-12-02)
#   온도·CP·속도 범위는 패턴의 절대 하한·상한(bot_mst_pattern_range), 설비알람 우선순위·횟수는 알람 관리(bot_adm_alarm_policy)에서 정한다.
# =============================================
@router.get("/plc/notice/tolerance-items")
async def notice_status(request: Request):
    """판정 상태 — 경로는 Java 중계(/bot/adm/plc/banner/notice/items/Q_S)가 부르는 그대로 둔다. items 는 예전 호환용 빈 목록"""
    denied = _deny(request)
    if denied:
        return denied
    from app.core import notice as nt
    return jsonable_encoder({"ok": True, "items": [], "status": nt._status})


@router.post("/plc/notice/test")
async def notice_test(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request) or {}
    from app.core import notice as nt
    try:
        nid = await asyncio.to_thread(nt.add_test, body, _banner_user(request))
    except (ValueError, TypeError) as e:
        return _bad(e)
    return {"ok": True, "id": nid}


@router.get("/plc/notice/list")
async def notice_admin_list(request: Request, facCode: str = None, dateFrom: str = None, dateTo: str = None,
                            category: str = None, status: str = None, openOnly: bool = False):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import notice as nt
    if openOnly and facCode:
        items = await asyncio.to_thread(nt.open_list, facCode)
    else:
        items = await asyncio.to_thread(nt.history, facCode or None, dateFrom, dateTo, (category or "").upper() or None,
                                        (status or "").upper() or None)
    return jsonable_encoder({"ok": True, "items": items, "summary": nt.summary([i for i in items if i["status"] == "OPEN"]),
                             "fastPoll": nt.demo_active()})   # 시연 테스트 중이면 화면이 10초마다 받아 가게


@router.post("/plc/notice/run")
async def notice_run_now(request: Request):
    """지금 바로 한 번 판정 (설비 하나 또는 전체)"""
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request) or {}
    from app.core import notice as nt
    if body.get("facCode"):
        r = await nt.run_facility(body["facCode"])
        return jsonable_encoder({"ok": True, **r})
    await nt.run_all()
    return jsonable_encoder({"ok": True, "status": nt._status})


# =============================================
# 알람 관리 — 우선순위·횟수 / 발생 달력 / 달력대로 시뮬레이터 알람 발생 (2026-12-03)
# 관리 화면: PLC관리 > 알람 관리 (자바 BotAdmPlcAlarmPlanController). 로직은 app/core/alarm_plan.py
# =============================================
@router.get("/plc/alarm-plan/facilities")
async def alarm_plan_facilities(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import alarm_plan as apn
    return jsonable_encoder({"ok": True, "items": await asyncio.to_thread(apn.facilities)})


@router.get("/plc/alarm-plan/policy")
async def alarm_plan_policy(request: Request, facCode: str):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import alarm_plan as apn
    return jsonable_encoder({"ok": True, **await apn.facility_alarms(facCode)})


@router.post("/plc/alarm-plan/policy")
async def alarm_plan_policy_save(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or not body.get("facCode") or not isinstance(body.get("items"), list):
        return _bad("facCode와 items가 필요합니다.")
    from app.core import alarm_plan as apn
    user = _banner_user(request)
    try:
        n = await asyncio.to_thread(apn.save_policy, body["facCode"], body["items"], user)
    except ValueError as e:
        return _bad(e)
    print(f"[PLC] 알람 우선순위 저장 fac={body['facCode']} {n}건 user={user or '-'}")
    return {"ok": True, "saved": n}


@router.get("/plc/alarm-plan/month")
async def alarm_plan_month(request: Request, facCode: str, month: str):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import alarm_plan as apn
    try:
        days = await asyncio.to_thread(apn.month_totals, facCode, month)
    except ValueError as e:
        return _bad(e)
    return {"ok": True, "days": days, "maxPerDay": apn.MAX_PER_DAY}


@router.get("/plc/alarm-plan/day")
async def alarm_plan_day(request: Request, facCode: str, date: str):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import alarm_plan as apn
    try:
        rows = await asyncio.to_thread(apn.day_rows, facCode, date)
    except ValueError as e:
        return _bad(e)
    items = [{"plcCode": r["plc_code"], "device": r["device"], "occurCount": r["occur_count"],
              "durationMin": r["duration_min"], "note": r["note"]} for r in rows]
    return jsonable_encoder({"ok": True, "date": date, "items": items, "total": sum(i["occurCount"] for i in items),
                             "maxPerDay": apn.MAX_PER_DAY,
                             "defaultDuration": await asyncio.to_thread(apn.default_duration)})


@router.post("/plc/alarm-plan/day")
async def alarm_plan_day_save(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or not body.get("facCode") or not body.get("date") or not isinstance(body.get("items"), list):
        return _bad("facCode, date, items가 필요합니다.")
    from app.core import alarm_plan as apn
    user = _banner_user(request)
    try:
        r = await asyncio.to_thread(apn.save_day, body["facCode"], body["date"], body["items"], user)
    except ValueError as e:
        return _bad(e)
    print(f"[PLC] 알람 발생 계획 저장 fac={body['facCode']} {r['date']} {r['total']}건 user={user or '-'}")
    return {"ok": True, **r}


@router.post("/plc/alarm-plan/copy")
async def alarm_plan_copy(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or not body.get("facCode") or not body.get("fromDate") or not isinstance(body.get("toDates"), list):
        return _bad("facCode, fromDate, toDates가 필요합니다.")
    from app.core import alarm_plan as apn
    user = _banner_user(request)
    try:
        done = await asyncio.to_thread(apn.copy_day, body["facCode"], body["fromDate"], body["toDates"], user)
    except ValueError as e:
        return _bad(e)
    print(f"[PLC] 알람 발생 계획 복사 fac={body['facCode']} {body['fromDate']} -> {len(done)}일 user={user or '-'}")
    return {"ok": True, "dates": done}


@router.post("/plc/alarm-plan/range")
async def alarm_plan_range(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or not all(body.get(k) for k in ("facCode", "fromDate", "start", "end")):
        return _bad("facCode, fromDate, start, end가 필요합니다.")
    from app.core import alarm_plan as apn
    user = _banner_user(request)
    try:
        done = await asyncio.to_thread(apn.apply_range, body["facCode"], body["fromDate"], body["start"], body["end"], user)
    except ValueError as e:
        return _bad(e)
    print(f"[PLC] 알람 발생 계획 기간 적용 fac={body['facCode']} {body['fromDate']} -> {body['start']}~{body['end']} "
          f"{len(done)}일 user={user or '-'}")
    return {"ok": True, "dates": done}


@router.get("/plc/alarm-plan/switch")
async def alarm_plan_switch(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import alarm_plan as apn
    enabled = await asyncio.to_thread(apn.is_enabled)
    dur = await asyncio.to_thread(apn.default_duration)
    sim_key = bool((os.getenv("BIGDATA_SIM_PANEL_KEY") or "").strip())
    return jsonable_encoder({"ok": True, "enabled": enabled, "defaultDuration": dur, "simConfigured": sim_key,
                             "status": apn.status()})


@router.post("/plc/alarm-plan/switch")
async def alarm_plan_switch_save(request: Request):
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or "enabled" not in body:
        return _bad("enabled가 필요합니다.")
    from app.core import alarm_plan as apn
    on = body["enabled"] in (True, "Y", "y", 1, "1", "true")
    try:
        released = await apn.set_enabled(on, _banner_user(request))
    except Exception as e:
        return _bad(e)
    return {"ok": True, "enabled": on, "released": released}


@router.post("/plc/alarm-plan/default-duration")
async def alarm_plan_default_duration(request: Request):
    """실제 설비 연동(0분) / 시험용(2분) — 기본값과 오늘 이후 모든 설비 계획 행을 같이 바꾼다"""
    denied = _deny(request)
    if denied:
        return denied
    body = await _json_body(request)
    if not body or body.get("minutes") is None:
        return _bad("minutes가 필요합니다.")
    from app.core import alarm_plan as apn
    user = _banner_user(request)
    try:
        n = await asyncio.to_thread(apn.set_default_duration, body["minutes"], user)
    except (ValueError, TypeError) as e:
        return _bad(e)
    print(f"[PLC] 알람 발생 기본 지속 {body['minutes']}분 — 오늘 이후 계획 {n}행 변경 user={user or '-'}")
    return {"ok": True, "updated": n, "defaultDuration": int(body["minutes"])}


@router.get("/plc/alarm-plan/runs")
async def alarm_plan_runs(request: Request, facCode: str, date: str):
    denied = _deny(request)
    if denied:
        return denied
    from app.core import alarm_plan as apn
    try:
        rows = await asyncio.to_thread(apn.run_rows, facCode, date)
    except ValueError as e:
        return _bad(e)
    items = [{"id": r["id"], "plcCode": r["plc_code"], "device": r["device"], "seq": r["seq"],
              "onAt": r["on_at"], "offAt": r["off_at"], "status": r["status"], "message": r["message"]} for r in rows]
    return jsonable_encoder({"ok": True, "items": items})
