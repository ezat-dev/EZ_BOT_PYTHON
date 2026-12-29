from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.db.database import engine
from app.db import models
from app.api import chat, files, faq, keywords, feedback, lot, facility, rooms
from app.api import logo_icon, dashboard_summary, quick_chips, alarm_master
from app.api import plc, plc_chat
from app.api import base_data
from app.api import temp_points
from app.api import alarm_test
from app.api import suggest   # 챗봇 입력 자동완성 (2026-12-08)
from app.api import plc_files   # PLC/도면 관리 — 수집기 파일 보관소 (2026-12-14)
from app.api import ai_models   # 추론모델관리 (2026-12-21)
from app.api import det   # 감지 모델(규칙/추세/격리) 운영 (2026-12-23)
import asyncio

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="EZ Bot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,  # True → False
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(chat.router, prefix="/api")
app.include_router(files.router, prefix="/api")
app.include_router(faq.router, prefix="/api")
app.include_router(keywords.router, prefix="/api")
app.include_router(feedback.router, prefix="/api")
app.include_router(lot.router, prefix="/api")
app.include_router(facility.router, prefix="/api", tags=["facility"])
app.include_router(rooms.router, prefix="/api", tags=["rooms"])
app.include_router(logo_icon.router, prefix="/api", tags=["brand"])
app.include_router(dashboard_summary.router, prefix="/api", tags=["dashboard_summary"])
app.include_router(quick_chips.router, prefix="/api", tags=["quick_chips"])
app.include_router(suggest.router, prefix="/api", tags=["suggest"])
app.include_router(plc_files.router, prefix="/api", tags=["plc_files"])
app.include_router(alarm_master.router, prefix="/api", tags=["alarm_master"])
# ✅ PLC 값 읽기 (관리 백엔드 전용, 내부 토큰 필요) — md/plc-flow-contract.md §2-4
app.include_router(plc.router, prefix="/api", tags=["plc"])
# ✅ 챗봇 "PLC 입출력" 흐름 (검색 → 진단 → 래더 모달) — md/plc-flow-contract.md §5
app.include_router(plc_chat.router, prefix="/api", tags=["plc_chat"])
# ✅ 기준데이터관리 — 101 예시 MES 스키마 표 조회·추가·수정·삭제 (관리 백엔드 전용, 내부 토큰 필요)
app.include_router(base_data.router, prefix="/api", tags=["base_data"])
# ✅ 온도 주소 관리 — 수집기 temp_point 표 조회·추가·변경·삭제 (관리 백엔드 전용, 내부 토큰 필요)
app.include_router(temp_points.router, prefix="/api", tags=["temp_points"])
# ✅ 알람 관리 › 알람테스트(패턴·설비·경도) · 범위↔온도 주소 짝 (관리 백엔드 전용, 내부 토큰 필요, 2026-12-07)
app.include_router(alarm_test.router, prefix="/api", tags=["alarm_test"])
app.include_router(ai_models.router, prefix="/api", tags=["ai_models"])
app.include_router(det.router, prefix="/api", tags=["det"])

# ✅ 챗봇 창 로드시 "최근 로트/알람" 즉시 보여주기 위한 대시보드 캐시 — 10분마다 백그라운드 갱신
@app.on_event("startup")
async def start_dashboard_refresh():
    from app.core.dashboard_cache import refresh_loop
    asyncio.create_task(refresh_loop())

# 위젯 알림(설비·기준정보·경도) — 1분마다 모든 설비 판정, 발생·완료를 bot_adm_notice 에 기록 (2026-12-02, NOTICE_LOOP=0 이면 끔)
@app.on_event("startup")
async def start_notice_loop():
    from app.core.notice import notice_loop
    asyncio.create_task(notice_loop())

# 챗봇 DB 보관 기간 정리 — bot_adm_config DATA_RETENTION_DAYS(기본 90, 0=끔), 6시간마다 (2026-12-03, RETENTION_LOOP=0 이면 끔)
@app.on_event("startup")
async def start_retention_loop():
    from app.core.retention import retention_loop
    asyncio.create_task(retention_loop())

# 알람 발생 달력 — bot_adm_config ALARM_PLAN_ENABLED='Y' 일 때 계획대로 시뮬레이터 알람 비트를 켜고 끔 (2026-12-03, ALARM_PLAN_LOOP=0 이면 끔)
@app.on_event("startup")
async def start_alarm_plan_loop():
    from app.core.alarm_plan import alarm_plan_loop
    asyncio.create_task(alarm_plan_loop())

# PLC 파일 동기화 — 수집기 보관소의 래더·도면·I/O 표가 바뀌면 챗봇 자료에 반영 (2026-12-14, PLC_FILES_SYNC_LOOP=0 이면 끔)
@app.on_event("startup")
async def start_plc_files_loop():
    from app.core.plc_files import plc_files_loop
    asyncio.create_task(plc_files_loop())

# 감지 모델 판정 — 10분마다(기준 시각 + 60초) 규칙·추세·격리 판정, 결과를 bot_det_result 에 저장 (2026-12-23)
#   bot_adm_config DET_ENABLED='N' 이면 판정 안 함, 환경 변수 DET_LOOP=0 이면 루프 자체를 띄우지 않음
@app.on_event("startup")
async def start_det_loop():
    import os
    if os.getenv("DET_LOOP", "1") == "0":
        return
    from app.core.det_runner import det_loop
    asyncio.create_task(det_loop())

@app.get("/")
def root():
    return {"message": "EZ Chat API 서버 정상 동작 중"}

@app.get("/health")
def health():
    return {"status": "ok"}