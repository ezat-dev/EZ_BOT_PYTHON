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

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.db_query import execute_query, execute_write, get_bot_config
from app.core.user_facility import allowed_fac_codes, is_fac_allowed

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
               r.session_id, r.created_at, r.updated_at, r.token_usage
        FROM ez_bot_mes.bot_adm_chat_room r
        LEFT JOIN ez_bot_mes.bot_mst_facility f ON f.fac_code = r.fac_code
        WHERE r.user_id = :user_id AND r.use_yn = 'Y'
          AND (r.fac_code IS NULL OR r.fac_code = '' OR f.use_yn = 'Y')   -- 설비관리 사용 설비만 (2026-12-08)
    """
    params = {"user_id": user_id}
    if fac_code:
        sql += " AND r.fac_code = :fac_code"
        params["fac_code"] = fac_code
    sql += " ORDER BY r.updated_at DESC"

    rows = execute_query(sql, params)
    # 2026-12-07: 볼 수 없는 설비(사용자별 설비 제한)의 방은 빼고 보여 준다
    allowed = allowed_fac_codes(user_id)
    if allowed is not None:
        rows = [r for r in rows if r.get("fac_code") in allowed]
    return {"rooms": rows}


class RoomCreateRequest(BaseModel):
    user_id: str
    fac_code: str
    room_name: Optional[str] = None  # ✅ 안 주면 "새로운 대화 - N"으로 자동 채번


@router.post("/rooms")
def create_room(request: RoomCreateRequest):
    """새 대화방 생성 — 기존 대화방들의 이력은 그대로 유지되고, 이 방만 새 세션으로 시작됨.
       room_name을 안 주면(맨 처음 자동 생성되는 경우 등) '새로운 대화 - N'으로 자동 채번한다."""
    # 2026-12-07: 볼 수 없는 설비로는 방을 만들 수 없다
    if not is_fac_allowed(request.user_id, request.fac_code):
        raise HTTPException(status_code=403, detail="이 설비를 볼 수 있는 권한이 없습니다.")
    room_id    = uuid.uuid4().hex[:16]
    session_id = f"room_{room_id}"

    room_name = request.room_name
    if not room_name or not room_name.strip():
        existing = execute_query(
            "SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_adm_chat_room WHERE user_id = :user_id AND use_yn = 'Y'",
            {"user_id": request.user_id}
        )
        next_no  = (existing[0]["cnt"] if existing else 0) + 1
        room_name = f"새로운 대화 - {next_no}"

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


class RoomRenameRequest(BaseModel):
    room_id: str
    room_name: str


@router.post("/rooms/rename")
def rename_room(request: RoomRenameRequest):
    """대화방 이름 변경"""
    new_name = (request.room_name or "").strip()
    if not new_name:
        return {"message": "이름을 입력해주세요.", "success": False}

    updated = execute_write(
        "UPDATE ez_bot_mes.bot_adm_chat_room SET room_name = :room_name WHERE room_id = :room_id",
        {"room_name": new_name, "room_id": request.room_id}
    )
    return {"message": "이름이 변경되었습니다.", "updated": updated}


@router.get("/rooms/{room_id}/token-usage")
def get_room_token_usage(room_id: str):
    """✅ 질문 하나 보낼 때마다 게이지를 갱신하려고 만든 가벼운 엔드포인트 —
       history 전체를 다시 안 불러와도 토큰 사용량만 빠르게 확인 가능"""
    row = execute_query(
        "SELECT token_usage FROM ez_bot_mes.bot_adm_chat_room WHERE room_id = :room_id",
        {"room_id": room_id}
    )
    return {
        "token_usage": (row[0]["token_usage"] if row else 0) or 0,
        "token_usage_threshold": int(get_bot_config("TOKEN_USAGE_WARNING_THRESHOLD", "8000"))
    }


@router.get("/rooms/{room_id}/history")
def get_room_history(room_id: str):
    """특정 대화방의 대화 이력 (질문/답변 순서대로)
       ✅ ref_manual도 같이 가져옴 — 새로고침/방 전환 후에도 "참고 페이지" 컴포넌트를
          다시 그릴 수 있게 (안 가져오면 프론트에서 재구성할 데이터 자체가 없어서 사라짐)
       ✅ token_usage/threshold도 같이 반환 — 방 열자마자 게이지를 바로 그릴 수 있게"""
    room = execute_query(
        "SELECT session_id, room_name, fac_code, token_usage FROM ez_bot_mes.bot_adm_chat_room WHERE room_id = :room_id",
        {"room_id": room_id}
    )
    if not room:
        return {"messages": [], "session_id": None}

    session_id = room[0]["session_id"]
    logs = execute_query("""
        SELECT question, answer, source, ref_manual, created_at
        FROM ez_bot_mes.bot_adm_chat_log
        WHERE session_id = :session_id
        ORDER BY created_at ASC
    """, {"session_id": session_id})

    return {
        "messages":    logs,
        "session_id":  session_id,
        "room_name":   room[0]["room_name"],
        "fac_code":    room[0]["fac_code"],
        "token_usage": room[0]["token_usage"] or 0,
        "token_usage_threshold": int(get_bot_config("TOKEN_USAGE_WARNING_THRESHOLD", "8000"))
    }


# =============================================
# ✅ 사용자별 설정 (테마색 / 글씨크기 / 아이콘 크기·투명도)
#    ⚠️ font_size/icon_size는 "작게/보통/크게" 같은 라벨 대신, 실제 수치(pt, px)를
#       그대로 저장/응답한다 — 기준이 애매하다는 피드백이 있어서 라벨 방식을 없앰.
#       (기존 컬럼이 VARCHAR라 숫자를 문자열로 저장해도 스키마 변경 없이 그대로 들어감.
#        icon_size_px / icon_opacity는 이번에 새로 추가되는 컬럼이라 ALTER TABLE 필요 —
#        같이 첨부한 alter_user_setting_icon.sql 참고)
# =============================================
@router.get("/settings")
def get_user_settings(user_id: str):
    rows = execute_query("""
        SELECT theme_color, font_size, icon_key, icon_size_px, icon_opacity,
               popup_width, popup_height
        FROM ez_bot_mes.bot_adm_user_setting
        WHERE user_id = :user_id
    """, {"user_id": user_id})

    if not rows:
        return {
            "theme_color": "#4A90E2", "font_size": 12, "icon_key": "default",
            "icon_size_px": 52, "icon_opacity": 1.0,
            "popup_width": 480, "popup_height": 780
        }
    row = rows[0]
    # ✅ 예전에 'small'/'medium'/'large'로 저장된 값이 남아있을 수 있어서, 숫자로 못 바꾸면
    #    안전하게 기본값(12pt)으로 대체 — 프론트가 항상 숫자를 받는다고 믿고 그대로 써도 되게
    try:
        row["font_size"] = int(row["font_size"])
    except (TypeError, ValueError):
        row["font_size"] = 12
    row["icon_size_px"]  = row.get("icon_size_px") or 52
    row["icon_opacity"]  = row.get("icon_opacity") if row.get("icon_opacity") is not None else 1.0
    row["popup_width"]   = row.get("popup_width") or 480
    row["popup_height"]  = row.get("popup_height") or 780
    return row


class UserSettingRequest(BaseModel):
    user_id: str
    theme_color: Optional[str]   = None
    font_size: Optional[int]     = None   # ✅ pt 수치 그대로 (예: 12, 13, 14)
    icon_key: Optional[str]      = None
    icon_size_px: Optional[int]  = None   # ✅ 원 지름(px) 그대로 (예: 44, 52, 64)
    icon_opacity: Optional[float] = None  # 0.3 ~ 1.0
    popup_width: Optional[int]   = None   # ✅ 채팅창 리사이즈 결과(px) — 로더가 직접 저장함
    popup_height: Optional[int]  = None


@router.post("/settings")
def save_user_settings(request: UserSettingRequest):
    # ✅ 넘어온 값만 갱신 (None이면 기존 값 유지) — INSERT 시엔 컬럼 기본값이 채워짐
    execute_write("""
        INSERT INTO ez_bot_mes.bot_adm_user_setting
            (user_id, theme_color, font_size, icon_key, icon_size_px, icon_opacity,
             popup_width, popup_height)
        VALUES (:user_id,
                COALESCE(:theme_color, '#4A90E2'),
                COALESCE(:font_size, 12),
                COALESCE(:icon_key, 'default'),
                COALESCE(:icon_size_px, 52),
                COALESCE(:icon_opacity, 1.0),
                COALESCE(:popup_width, 480),
                COALESCE(:popup_height, 780))
        ON DUPLICATE KEY UPDATE
            theme_color  = COALESCE(:theme_color, theme_color),
            font_size    = COALESCE(:font_size, font_size),
            icon_key     = COALESCE(:icon_key, icon_key),
            icon_size_px = COALESCE(:icon_size_px, icon_size_px),
            icon_opacity = COALESCE(:icon_opacity, icon_opacity),
            popup_width  = COALESCE(:popup_width, popup_width),
            popup_height = COALESCE(:popup_height, popup_height)
    """, request.dict())

    return {"success": True}