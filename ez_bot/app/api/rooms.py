"""
rooms.py
=========
대화방(멀티 세션) 관리 + 사용자별 설정(테마색/글씨크기/아이콘) API.

- 대화방 하나 = 세션 하나(session_id). 기존의 세션 기반 체계
  (bot_adm_session, bot_adm_chat_log, 설비 선택 등)를 그대로 재사용하기 위해,
  방을 만들면 그 즉시 session_id를 새로 발급해서 그걸 그대로 챗봇 세션으로 쓴다.
- 같은 설비라도 여러 방을 자유롭게 만들 수 있다 (요구사항).
- 방 이력/삭제, 사용자 설정 전부 서버 DB에 저장 — 어느 PC/브라우저에서도 동일하게 보임.
"""

import uuid
from typing import List, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.db_query import execute_query, execute_write

router = APIRouter()


# =============================================
# ✅ 대화방 목록/생성/삭제
# =============================================
@router.get("/rooms")
def get_rooms(user_id: str, fac_code: str = None):
    """이 사용자의 대화방 목록 (최근 활동순, 삭제(use_yn=N)된 방은 제외)
       fac_code를 주면 그 설비에 해당하는 대화방만 필터링."""
    sql = """
        SELECT r.room_id, r.room_name, r.fac_code, f.fac_name,
               r.session_id, r.created_at, r.updated_at
        FROM ez_bot_mes.bot_adm_chat_room r
        LEFT JOIN ez_bot_mes.bot_mst_facility f ON f.fac_code = r.fac_code
        WHERE r.user_id = :user_id AND r.use_yn = 'Y'
    """
    params = {"user_id": user_id}
    if fac_code:
        sql += " AND r.fac_code = :fac_code"
        params["fac_code"] = fac_code
    sql += " ORDER BY r.updated_at DESC"

    rows = execute_query(sql, params)
    return {"rooms": rows}


class RoomCreateRequest(BaseModel):
    user_id: str
    fac_code: str
    room_name: Optional[str] = None  # ✅ 안 주면 "채팅방 - N"으로 자동 채번


@router.post("/rooms")
def create_room(request: RoomCreateRequest):
    """새 대화방 생성 — 기존 대화방들의 이력은 그대로 유지되고, 이 방만 새 세션으로 시작됨.
       room_name을 안 주면(맨 처음 자동 생성되는 경우 등) '채팅방 - N'으로 자동 채번한다."""
    room_id    = uuid.uuid4().hex[:16]
    session_id = f"room_{room_id}"

    room_name = request.room_name
    if not room_name or not room_name.strip():
        existing = execute_query(
            "SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_adm_chat_room WHERE user_id = :user_id AND use_yn = 'Y'",
            {"user_id": request.user_id}
        )
        next_no  = (existing[0]["cnt"] if existing else 0) + 1
        room_name = f"채팅방 - {next_no}"

    execute_write("""
        INSERT INTO ez_bot_mes.bot_adm_chat_room (room_id, user_id, fac_code, room_name, session_id, use_yn)
        VALUES (:room_id, :user_id, :fac_code, :room_name, :session_id, 'Y')
    """, {
        "room_id": room_id, "user_id": request.user_id, "fac_code": request.fac_code,
        "room_name": room_name, "session_id": session_id
    })

    # ✅ 이 방(세션)에 설비를 미리 지정해둠 — 방 열자마자 그 설비로 바로 질문 가능하게
    execute_write("""
        INSERT INTO ez_bot_mes.bot_adm_session (session_id, fac_code, remember_yn)
        VALUES (:session_id, :fac_code, 'Y')
        ON DUPLICATE KEY UPDATE fac_code = VALUES(fac_code)
    """, {"session_id": session_id, "fac_code": request.fac_code})

    return {"room_id": room_id, "session_id": session_id, "room_name": room_name}


class RoomDeleteRequest(BaseModel):
    room_ids: List[str]


@router.post("/rooms/delete")
def delete_rooms(request: RoomDeleteRequest):
    """대화방 여러 개 한꺼번에 소프트 삭제 (체크박스 다중선택용)
       ⚠️ 실제로 지우지 않고 use_yn='N'만 세팅 — 대화 이력/데이터는 그대로 DB에 남는다."""
    if not request.room_ids:
        return {"deleted": 0}

    placeholders = ", ".join(f":id{i}" for i in range(len(request.room_ids)))
    params = {f"id{i}": rid for i, rid in enumerate(request.room_ids)}
    deleted = execute_write(
        f"UPDATE ez_bot_mes.bot_adm_chat_room SET use_yn = 'N' WHERE room_id IN ({placeholders})",
        params
    )
    return {"deleted": deleted}


@router.get("/rooms/{room_id}/history")
def get_room_history(room_id: str):
    """특정 대화방의 대화 이력 (질문/답변 순서대로)"""
    room = execute_query(
        "SELECT session_id, room_name, fac_code FROM ez_bot_mes.bot_adm_chat_room WHERE room_id = :room_id",
        {"room_id": room_id}
    )
    if not room:
        return {"messages": [], "session_id": None}

    session_id = room[0]["session_id"]
    logs = execute_query("""
        SELECT question, answer, source, created_at
        FROM ez_bot_mes.bot_adm_chat_log
        WHERE session_id = :session_id
        ORDER BY created_at ASC
    """, {"session_id": session_id})

    return {
        "messages":   logs,
        "session_id": session_id,
        "room_name":  room[0]["room_name"],
        "fac_code":   room[0]["fac_code"]
    }


# =============================================
# ✅ 사용자별 설정 (테마색 / 글씨크기 / 아이콘)
# =============================================
@router.get("/settings")
def get_user_settings(user_id: str):
    rows = execute_query("""
        SELECT theme_color, font_size, icon_key
        FROM ez_bot_mes.bot_adm_user_setting
        WHERE user_id = :user_id
    """, {"user_id": user_id})

    if not rows:
        return {"theme_color": "#4A90E2", "font_size": "medium", "icon_key": "default"}
    return rows[0]


class UserSettingRequest(BaseModel):
    user_id: str
    theme_color: Optional[str] = None
    font_size: Optional[str]   = None
    icon_key: Optional[str]    = None


@router.post("/settings")
def save_user_settings(request: UserSettingRequest):
    # ✅ 넘어온 값만 갱신 (None이면 기존 값 유지) — INSERT 시엔 컬럼 기본값이 채워짐
    execute_write("""
        INSERT INTO ez_bot_mes.bot_adm_user_setting (user_id, theme_color, font_size, icon_key)
        VALUES (:user_id,
                COALESCE(:theme_color, '#4A90E2'),
                COALESCE(:font_size, 'medium'),
                COALESCE(:icon_key, 'default'))
        ON DUPLICATE KEY UPDATE
            theme_color = COALESCE(:theme_color, theme_color),
            font_size   = COALESCE(:font_size, font_size),
            icon_key    = COALESCE(:icon_key, icon_key)
    """, request.dict())

    return {"success": True}