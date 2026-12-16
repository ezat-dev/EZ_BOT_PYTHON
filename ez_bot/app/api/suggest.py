"""챗봇 입력 자동완성 API (2026-12-08) — app/core/suggest.py"""
import asyncio
from typing import Optional

from fastapi import APIRouter

from app.core import suggest as sg

router = APIRouter()


@router.get("/chat/suggest")
async def chat_suggest(q: str = "", fac_code: Optional[str] = None, limit: int = sg.DEFAULT_LIMIT,
                       plc_code: Optional[str] = None):
    q = (q or "")[:50]
    limit = max(1, min(int(limit or sg.DEFAULT_LIMIT), 80))
    items = await asyncio.to_thread(sg.suggest, fac_code, q, limit, None, plc_code or None)
    return {"items": items}
