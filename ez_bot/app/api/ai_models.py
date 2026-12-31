"""
ai_models.py — 추론모델관리 경로 (2026-12-21)
관리 웹 "추론모델관리 › 격리 모델 / 랜덤 모델 / 부스팅 모델"이 자바(BotAdmAiModelController, 로그인·권한 sidebar.ai_model)를 거쳐 부른다.

  GET  /api/ai-models?algo=&target=&useYn=&q=&page=&size=   목록
  GET  /api/ai-models/defaults?algo=                        설정값 초기값·범위·사건 정의·상태
  GET  /api/ai-models/features                              지표 마스터
  GET  /api/ai-models/targets                               대상(수집기 온도 존)
  GET  /api/ai-models/detail?id=                            상세 (+ 변경 이력)
  GET  /api/ai-models/versions?id=                          버전 이력(조회만)
  GET  /api/ai-models/test-periods?targetId=&horizonDays=   테스트 기간 추천(부스팅은 예측 기간만큼 끝을 당김)
  POST /api/ai-models/save        {modelId?, ...}           등록(modelId 없음) / 수정
  POST /api/ai-models/delete      {modelId}                 삭제(소프트, 운영 버전 있으면 거부)
  POST /api/ai-models/test        {algoType, targetId, ..., test:{trainFrom..}}   테스트 실행(저장 안 함)
  POST /api/ai-models/test-run    {algoType=BOOSTING, ...}  부스팅 테스트 실행 — 저장 학습과 같은 코드, 저장 안 함(12-29 6단계 B)
  GET  /api/ai-models/test-runs?targetId=&predKind=   테스트 실행 이력(대상별 최근 30건, 12-29 후속 F1)
  GET  /api/ai-models/test-run-detail?id=             테스트 실행 이력 1건(화면 표시용 결과 그대로)
  GET  /api/ai-models/feature-defs              지표 정의 목록 + 변경 이력(12-29 후속 F4)
  POST /api/ai-models/feature-defs/save  {items:[{code, name, description, recommendYn, sortNo}]}  지표 정의 저장(바뀐 칸만, 이력 남김)
  POST /api/ai-models/check-trainable  {algoType, predKind, targetId, ..., trainScope}  학습 가능 여부 점검(저장 안 함)
  POST /api/ai-models/train            {modelId}               학습 실행 → 버전 저장(부스팅만, 12-28 4단계)
  POST /api/ai-models/version-predict  {modelId, versionNo}    저장된 버전으로 최근 시간 다시 예측(저장 안 함, 상태만)
  POST /api/ai-models/activate         {modelId, versionNo}    운영 적용(이전 운영 버전 보관, 12-28 후속 3)
  POST /api/ai-models/deactivate       {modelId}               운영 해제(열린 알림 닫음)
  GET  /api/ai-models/oper?id=                                 운영 예측 최근 결과·알림
  GET  /api/ai-models/value-status                             값 예측 제품별 모델 현황(12-29 파트 4 5c)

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
    """대상 목록 — items(온도 존, 문제 발생 예측) + 값 예측 대상(제품 × 설비)·설비별 배치 요약 지표(12-29 파트 4).
       자바 중계 경로는 그대로(응답에 칸만 추가)."""
    async def f():
        import asyncio
        from app.core import ai_value_data as vd
        def value_part():
            ts = vd.targets()
            return ts, {fac: vd.feature_catalog(fac) for fac in sorted({t["facCode"] for t in ts})}
        try:
            vts, vfs = await asyncio.to_thread(value_part)
        except Exception:  # noqa: BLE001 — 값 예측 재료를 못 읽어도 기존 대상 목록은 보낸다
            logging.getLogger("ai_models").exception("값 예측 대상 읽기 실패")
            vts, vfs = [], {}
        try:       # 12-31 부스팅 문제 발생 예측 — 설비별 파라미터 지표(대상 칸 대신)
            from app.core import ai_param_features as apf
            pfs = (await apf.catalog())["facilities"]
        except Exception:  # noqa: BLE001
            logging.getLogger("ai_models").exception("파라미터 지표 읽기 실패")
            pfs = []
        return {"items": await store.targets(), "valueTargets": vts, "valueFeatures": vfs, "paramFeatures": pfs}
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
async def test_periods(request: Request, targetId: str = "", horizonDays: Optional[str] = None):
    async def f():
        hz = store._to_int(horizonDays) if horizonDays not in (None, "") else None
        return await engine.suggest_periods(targetId, hz if hz and 1 <= hz <= 30 else None)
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


@router.post("/ai-models/check-trainable")
async def check_trainable(request: Request):
    """저장 전 학습 가능 여부 점검(2026-12-28 통합 요청서 B-3) — 읽기만, 10초 제한, 같은 조건 1분 캐시"""
    async def f():
        return {"check": await engine.check_trainable(await _body(request))}
    return await _run(request, f)


@router.post("/ai-models/train")
async def train(request: Request):
    async def f():
        from app.core import ai_model_train as trainer
        b = await _body(request)
        return {"train": await trainer.train(b.get("modelId"), _user(request))}
    return await _run(request, f)


@router.post("/ai-models/version-predict")
async def version_predict(request: Request):
    async def f():
        from app.core import ai_model_train as trainer
        b = await _body(request)
        return {"predict": await trainer.predict_version(b.get("modelId"), b.get("versionNo"))}
    return await _run(request, f)


@router.post("/ai-models/activate")
async def activate(request: Request):
    async def f():
        import asyncio
        from app.core import ai_model_runner as air
        b = await _body(request)
        return {"activate": await asyncio.to_thread(air.activate, b.get("modelId"), b.get("versionNo"), _user(request))}
    return await _run(request, f)


@router.post("/ai-models/deactivate")
async def deactivate(request: Request):
    async def f():
        import asyncio
        from app.core import ai_model_runner as air
        b = await _body(request)
        return {"deactivate": await asyncio.to_thread(air.deactivate, b.get("modelId"), _user(request))}
    return await _run(request, f)


@router.get("/ai-models/oper")
async def oper(request: Request, id: str = ""):
    async def f():
        import asyncio
        from app.core import ai_model_runner as air
        return {"oper": await asyncio.to_thread(air.oper_view, id)}
    return await _run(request, f)


@router.get("/ai-models/value-status")
async def value_status(request: Request):
    async def f():
        import asyncio
        from app.core import ai_value_status as vs
        return {"status": await asyncio.to_thread(vs.product_status)}
    return await _run(request, f)


@router.post("/ai-models/test")
async def test(request: Request):
    async def f():
        return {"result": await engine.run_test(await _body(request))}
    return await _run(request, f)


@router.post("/ai-models/test-run")
async def test_run(request: Request):
    """부스팅 [테스트 실행] — 동시에 1건(넘으면 409 '잠시 후 다시 시도하십시오'), 60초 넘으면 '확인할 수 없습니다'"""
    async def f():
        from app.core import ai_model_train as trainer
        return {"result": await trainer.run_test(await _body(request), user=_user(request))}
    return await _run(request, f)


@router.post("/ai-models/auto-pick")
async def auto_pick(request: Request):
    """후속 F2·F3 [자동 추천] — 고를 수 있는 지표 전체로 한 번 학습해 추천 지표를 돌려준다(저장·이력 없음).
       테스트 실행과 같은 자리(동시에 1건, 60초)를 쓴다."""
    async def f():
        from app.core import ai_model_train as trainer
        return {"pick": await trainer.run_auto_pick(await _body(request))}
    return await _run(request, f)


@router.get("/ai-models/test-runs")
async def test_runs(request: Request, targetId: str = "", predKind: str = "EVENT"):
    async def f():
        import asyncio
        from app.core import ai_test_runs as runs
        return {"runs": await asyncio.to_thread(runs.list_runs, targetId, predKind)}
    return await _run(request, f)


@router.get("/ai-models/test-run-detail")
async def test_run_detail(request: Request, id: str = ""):
    async def f():
        import asyncio
        from app.core import ai_test_runs as runs
        return {"result": await asyncio.to_thread(runs.get_run, id)}
    return await _run(request, f)


@router.get("/ai-models/feature-defs")
async def feature_defs(request: Request):
    async def f():
        import asyncio
        from app.core import ai_feature_def as fd
        return {"defs": await asyncio.to_thread(fd.list_defs)}
    return await _run(request, f)


@router.post("/ai-models/feature-defs/save")
async def feature_defs_save(request: Request):
    async def f():
        import asyncio
        from app.core import ai_feature_def as fd
        b = await _body(request)
        return {"save": await asyncio.to_thread(fd.save, b.get("items"), _user(request))}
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
