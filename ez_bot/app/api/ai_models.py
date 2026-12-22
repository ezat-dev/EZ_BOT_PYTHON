"""
ai_models.py — 추론모델관리 경로 (2026-12-21)
관리 웹 "추론모델관리 › 격리 모델 / 랜덤 모델 / 부스팅 모델"이 자바(BotAdmAiModelController, 로그인·권한 sidebar.ai_model)를 거쳐 부른다.

  GET  /api/ai-models?algo=&target=&useYn=&q=&page=&size=   목록
  GET  /api/ai-models/defaults?algo=                        설정값 초기값·범위·사건 정의·상태
  GET  /api/ai-models/features                              지표 마스터
  GET  /api/ai-models/targets                               대상(수집기 온도 존)
  GET  /api/ai-models/detail?id=                            상세 (+ 변경 이력)
  GET  /api/ai-models/versions?id=                          버전 이력(조회만)
  GET  /api/ai-models/test-periods?targetId=                테스트 기간 추천
  POST /api/ai-models/save        {modelId?, ...}           등록(modelId 없음) / 수정
  POST /api/ai-models/delete      {modelId}                 삭제(소프트, 운영 버전 있으면 거부)
  POST /api/ai-models/test        {algoType, targetId, ..., test:{trainFrom..}}   테스트 실행(저장 안 함)

⚠️ 내부 호출 전용 — X-EZBOT-Internal-Token (plc.py _deny 와 같은 규칙). 로그인 사용자는 X-EZBOT-User(URL 인코딩).
⚠️ 오류 문구에 경로·SQL·IP 를 넣지 않는다(요청서 8번).
"""
import logging
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.plc import USER_HEADER, _deny
from app.core import ai_model_engine as engine
from app.core import ai_model_store as store

router = APIRouter()
log = logging.getLogger("ai_models")


def _user(request: Request) -> Optional[str]:
    return unquote((request.headers.get(USER_HEADER) or "").strip())[:40] or None


def _fail(e: store.AiModelError) -> JSONResponse:
    return JSONResponse(status_code=e.status,
                        content={"ok": False, "error": e.kind, "message": e.message, "fields": e.fields})


def _oops(e: Exception) -> JSONResponse:
    log.exception("추론모델 처리 실패")
    return JSONResponse(status_code=500, content={"ok": False, "error": "server",
                                                  "message": f"처리 중 오류가 났습니다({type(e).__name__})."})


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
        return {"ok": True, **(await fn())}
    except store.AiModelError as e:
        return _fail(e)
    except Exception as e:  # noqa: BLE001
        return _oops(e)


@router.get("/ai-models")
async def list_models(request: Request, algo: Optional[str] = None, target: Optional[str] = None,
                      useYn: Optional[str] = None, q: Optional[str] = None, page: int = 1, size: int = 20):
    return await _run(request, lambda: store.list_models(algo, target, useYn, q, page, size))


@router.get("/ai-models/defaults")
async def defaults(request: Request, algo: str = ""):
    async def f():
        return store.defaults(algo)
    return await _run(request, f)


@router.get("/ai-models/features")
async def features(request: Request):
    async def f():
        return {"items": store.feature_master()}
    return await _run(request, f)


@router.get("/ai-models/targets")
async def targets(request: Request):
    async def f():
        return {"items": await store.targets()}
    return await _run(request, f)


@router.get("/ai-models/detail")
async def detail(request: Request, id: str = ""):
    async def f():
        m = store.get_model(id)
        if not m:
            raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
        return {"model": m, "audits": store.audits(m["modelId"], 20)}
    return await _run(request, f)


@router.get("/ai-models/versions")
async def versions(request: Request, id: str = ""):
    async def f():
        m = store.get_model(id)
        if not m:
            raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
        return {"items": store.versions(m["modelId"])}
    return await _run(request, f)


@router.get("/ai-models/test-periods")
async def test_periods(request: Request, targetId: str = ""):
    async def f():
        return await engine.suggest_periods(targetId)
    return await _run(request, f)


@router.post("/ai-models/save")
async def save(request: Request):
    async def f():
        b = await _body(request)
        mid = b.get("modelId")
        if mid in (None, "", 0):
            return {"model": await store.create_model(b, _user(request)), "created": True}
        return {"model": await store.update_model(mid, b, _user(request)), "created": False}
    return await _run(request, f)


@router.post("/ai-models/delete")
async def delete(request: Request):
    async def f():
        b = await _body(request)
        return {"deleted": store.delete_model(b.get("modelId"), _user(request))}
    return await _run(request, f)


@router.post("/ai-models/test")
async def test(request: Request):
    async def f():
        return {"result": await engine.run_test(await _body(request))}
    return await _run(request, f)


# =============================================
# 알람별 판단 지표 주소 (2026-12-22) — app/core/ai_alarm_feature.py
#   GET  /api/ai-models/alarm-features/plcs                      수집기 PLC + 집계 방식·구간 목록
#   GET  /api/ai-models/alarm-features/alarms?plcCode=           알람 신호 + 지정 수
#   GET  /api/ai-models/alarm-features/tags?plcCode=&q=&kind=    고를 수 있는 주소(수집기 태그)
#   GET  /api/ai-models/alarm-features/detail?plcCode=&alarmTag= 지정한 주소 + 변경 이력
#   POST /api/ai-models/alarm-features/save  {plcCode, alarmTag, items:[...]}  통째로 저장
# =============================================
from app.core import ai_alarm_feature as alarm_feat  # noqa: E402


@router.get("/ai-models/alarm-features/plcs")
async def af_plcs(request: Request):
    async def f():
        import asyncio
        return await asyncio.to_thread(alarm_feat.plcs)
    return await _run(request, f)


@router.get("/ai-models/alarm-features/alarms")
async def af_alarms(request: Request, plcCode: str = ""):
    return await _run(request, lambda: alarm_feat.alarms(plcCode))


@router.get("/ai-models/alarm-features/tags")
async def af_tags(request: Request, plcCode: str = "", q: Optional[str] = None, kind: Optional[str] = None):
    return await _run(request, lambda: alarm_feat.tags(plcCode, q, kind))


@router.get("/ai-models/alarm-features/detail")
async def af_detail(request: Request, plcCode: str = "", alarmTag: str = ""):
    return await _run(request, lambda: alarm_feat.detail(plcCode, alarmTag))


@router.post("/ai-models/alarm-features/save")
async def af_save(request: Request):
    async def f():
        return await alarm_feat.save(await _body(request), _user(request))
    return await _run(request, f)
