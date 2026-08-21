from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.db.database import engine
from app.db import models
from app.api import chat, files, faq, keywords, feedback, lot, facility, rooms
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

# ✅ 챗봇 창 로드시 "최근 로트/알람" 즉시 보여주기 위한 대시보드 캐시 — 10분마다 백그라운드 갱신
@app.on_event("startup")
async def start_dashboard_refresh():
    from app.core.dashboard_cache import refresh_loop
    asyncio.create_task(refresh_loop())

@app.get("/")
def root():
    return {"message": "EZ Chat API 서버 정상 동작 중"}

@app.get("/health")
def health():
    return {"status": "ok"}