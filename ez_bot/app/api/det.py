"""
det.py — 감지 모델(규칙 / 추세 / 격리) 관리 경로 (2026-12-23)
관리 웹 "추론모델관리 › 규칙·추세·격리 모델 / 알림 목록 / 문제 기록"가 자바(BotAdmDetController, 로그인·권한 sidebar.ai_model)를 거쳐 부른다.

  GET  /api/det/meta                                   화면용 기본값(방식·비교·집계·구간·단계)
  GET  /api/det/models?method=&q=&useYn=&plc=          목록
  GET  /api/det/model?id=                              상세(정의 + 정상 구간 + 버전 + 이력 + 최근 결과)
  POST /api/det/model/save    {modelId?, ...}          등록 / 수정 (method 는 만든 뒤 못 바꿈)
  POST /api/det/model/delete  {modelId}                삭제(논리 — 결과·알림 이력은 남김)
  POST /api/det/period/save   {modelId, periodId?, startAt, endAt, useYn, memo}   정상 구간 추가·수정·제외
  POST /api/det/period/delete {modelId, periodId}
  POST /api/det/model/train   {modelId}                격리 학습(수동)
  GET  /api/det/score-dist?id=&days=                   점수 분포 표
  GET  /api/det/results?from=&to=&modelId=&level=      판정 결과(기간 필수, 최대 7일)
  GET  /api/det/status                                 모델 현황·마지막 실행
  GET  /api/det/alerts?from=&to=&modelId=&state=&judge=   알림 이력
  POST /api/det/alert/opinion {alertId, opinion, memo}    사람 의견
  GET  /api/det/events?from=&to=&target=&type=         사건
  POST /api/det/event/save    {targetId, type, startedAt, endedAt, title, cause}   수동 등록
  POST /api/det/event/update  {eventId, cause, confirmedYn}                        원인 수정·확정
  GET  /api/det/missed?from=&to=                       미감지 사건
  GET  /api/det/stats?from=&to=                        모델별 적중/미적중/의견
  POST /api/det/recalc        {modelId?, from, to}     수동 재계산(최대 24시간)
  POST /api/det/run-now                                지금 한 번 실행(직전 판정 주기 기준 시각)
  POST /api/det/step/save     {stepMin}                판정 주기(5·10·15·30분) 저장 — 판정 루프가 바로 새 주기로

⚠️ 내부 호출 전용 — X-EZBOT-Internal-Token (plc.py _deny 와 같은 규칙). 로그인 사용자는 X-EZBOT-User(URL 인코딩).
⚠️ 오류 문구에 경로·SQL·IP 를 넣지 않는다.
"""
import asyncio
import logging
from datetime import datetime
from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.plc import USER_HEADER, _deny
from app.core import det_calc as dc
from app.core import det_runner as runner
from app.core import det_store as store
from app.core.det_store import DetError

router = APIRouter()
log = logging.getLogger("det")


def _user(request: Request) -> Optional[str]:
    return unquote((request.headers.get(USER_HEADER) or "").strip())[:40] or None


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
    except DetError as e:
        return JSONResponse(status_code=e.status, content={"ok": False, "error": e.kind, "message": e.message, "fields": e.fields})
    except Exception as e:  # noqa: BLE001
        log.exception("감지 모델 처리 실패")
        return JSONResponse(status_code=500, content={"ok": False, "error": "server",
                                                      "message": f"처리 중 오류가 났습니다({type(e).__name__})."})


def _t(fn, *a):
    async def f():
        return await asyncio.to_thread(fn, *a)
    return f


@router.get("/det/meta")
async def meta(request: Request):
    return await _run(request, _t(store.meta))


@router.get("/det/plcs")
async def plcs(request: Request):
    return await _run(request, _t(store.plcs))


@router.get("/det/tags")
async def tags(request: Request, plc: str = "", q: Optional[str] = None, kind: Optional[str] = None):
    return await _run(request, lambda: store.tags(plc, q, kind))


@router.get("/det/tag-values")
async def tag_values(request: Request, plc: str = "", address: str = ""):
    """12-28 파트 3 R1 — 화면 표시용 지금 값·단위 (주소 쉼표 구분, 최대 5개, 읽기만)"""
    return await _run(request, lambda: store.tag_values(plc, address))


@router.get("/det/pattern-cols")
async def pattern_cols(request: Request, plc: str = ""):
    """12-28 파트 3 R3 — 패턴 규칙 설정값 출처(이 설비 패턴 값 칸)"""
    return await _run(request, lambda: asyncio.to_thread(store.pattern_cols, plc))


@router.get("/det/pattern-runs")
async def pattern_runs(request: Request, frm: Optional[str] = None, to: Optional[str] = None,
                       plc: Optional[str] = None, ptrn: Optional[str] = None, level: Optional[str] = None, modelId: Optional[int] = None):
    """12-28 파트 3 R3 — 패턴 운전 결과(운전 1회 한 줄) + 패턴별 모아 보기"""
    f = request.query_params.get("from") or frm
    return await _run(request, lambda: asyncio.to_thread(store.pattern_runs, f, to, plc, ptrn, level, modelId))


# ---- 12-29 파트 5 — 비가동 이력 (Java BotAdmDowntimeController 가 권한 sidebar.det_downtime 확인) ----
@router.get("/det/downtime/meta")
async def downtime_meta(request: Request):
    return await _run(request, _t(store.downtime_meta))


@router.get("/det/downtime/list")
async def downtime_list(request: Request, to: Optional[str] = None, plc: Optional[str] = None,
                        status: Optional[str] = None, unentered: Optional[str] = None):
    f = request.query_params.get("from")
    return await _run(request, _t(store.downtime_list, f, to, plc, status, unentered))


@router.get("/det/downtime/detail")
async def downtime_detail(request: Request, id: Optional[str] = None):
    return await _run(request, _t(store.downtime_detail, id))


@router.post("/det/downtime/save")
async def downtime_save(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.save_downtime_input, body, user))


@router.get("/det/downtime/confirmed")
async def downtime_confirmed(request: Request, plc: Optional[str] = None, limit: Optional[str] = None):
    """설비별 확인됨 기록 최근순 — 읽기 전용(이후 프롬프트창 연결용)"""
    return await _run(request, _t(store.downtime_confirmed, plc, limit))


@router.get("/det/related")
async def related(request: Request, plc: str = "", address: str = ""):
    """래더로 연관 주소 — 그 주소를 켜고 끄는 조건에 쓰인 주소(수집기에서 모으는 주소만)"""
    return await _run(request, lambda: store.related_tags(plc, address))


@router.get("/det/dbcols")
async def dbcols(request: Request, plc: str = ""):
    """추세 모델 DB 지표로 고를 수 있는 표·칸 (경도 검사·온도 이력, 이 PLC 설비 값이 있는 숫자 칸)"""
    return await _run(request, _t(store.db_columns, plc))


@router.get("/det/models")
async def models(request: Request, method: Optional[str] = None, q: Optional[str] = None,
                 useYn: Optional[str] = None, plc: Optional[str] = None):
    return await _run(request, _t(store.list_models, method, q, useYn, plc))


@router.get("/det/model")
async def model(request: Request, id: int = 0):
    return await _run(request, _t(store.detail, id))


@router.post("/det/model/save")
async def model_save(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, lambda: store.save(body, user))


@router.post("/det/model/delete")
async def model_delete(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.delete, body.get("modelId"), user))


@router.post("/det/period/save")
async def period_save(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.save_period, body, user))


@router.post("/det/period/delete")
async def period_delete(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.delete_period, body, user))


@router.post("/det/model/train")
async def model_train(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, lambda: runner.train(body.get("modelId"), user))


@router.get("/det/score-dist")
async def score_dist(request: Request, id: int = 0, days: int = 7, source: str = "operate"):
    return await _run(request, _t(store.score_distribution, id, days, source))


@router.get("/det/results")
async def results(request: Request, frm: Optional[str] = None, to: Optional[str] = None,
                  modelId: Optional[int] = None, level: Optional[str] = None):
    # ⚠️ 기간 없이 부르면 거부(요청서 11번 9) — from 은 파이썬 예약어라 쿼리 이름만 from 으로 받는다
    f = request.query_params.get("from") or frm
    return await _run(request, _t(store.results, f, to, modelId, level))


@router.get("/det/status")
async def status(request: Request):
    return await _run(request, _t(runner.status))


@router.get("/det/alerts")
async def alerts(request: Request, to: Optional[str] = None, modelId: Optional[int] = None,
                 state: Optional[str] = None, judge: Optional[str] = None):
    return await _run(request, _t(store.alerts, request.query_params.get("from"), to, modelId, state, judge))


@router.post("/det/alert/opinion")
async def opinion(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.set_opinion, body, user))


@router.get("/det/events")
async def events(request: Request, to: Optional[str] = None, target: Optional[str] = None, type: Optional[str] = None):
    return await _run(request, _t(store.events, request.query_params.get("from"), to, target, type))


@router.post("/det/event/save")
async def event_save(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.save_event, body, user))


@router.post("/det/event/update")
async def event_update(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, _t(store.update_event, body, user))


@router.get("/det/missed")
async def missed(request: Request, to: Optional[str] = None):
    return await _run(request, _t(store.missed, request.query_params.get("from"), to, runner.judge_hours()))


@router.get("/det/stats")
async def stats(request: Request, to: Optional[str] = None):
    return await _run(request, _t(store.stats, request.query_params.get("from"), to))


@router.post("/det/recalc")
async def recalc(request: Request):
    body, user = await _body(request), _user(request)
    return await _run(request, lambda: runner.recalc(body, user))


@router.post("/det/run-now")
async def run_now(request: Request):
    async def f():
        return await runner.run_once(dc.floor_base(datetime.now()))
    return await _run(request, f)


@router.post("/det/step/save")
async def step_save(request: Request):
    """2026-12-24 판정 주기 저장 → 기다리던 판정 루프를 깨워 새 주기로 기준 시각을 다시 잡는다"""
    body, user = await _body(request), _user(request)

    async def f():
        r = await asyncio.to_thread(store.set_step, body, user)
        runner.wake()
        return r
    return await _run(request, f)


@router.post("/det/trend/preview")
async def trend_preview(request: Request):
    """2026-12-24 추세 "현재 판정 미리보기" — 저장·알림 없이 지금 입력으로 지금 시각 한 번 계산"""
    body = await _body(request)
    return await _run(request, lambda: runner.preview(body))
