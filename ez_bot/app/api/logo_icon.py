"""
logo_icon.py
============
EZ BOT 전체 공통(관리자 설정) 로고/아이콘 관리:
  - 메인 로고 (main.jsp 좌측상단)
  - 챗봇 런처 아이콘 (우측하단 플로팅 버튼)

✅ 기존 사용자별 개인 아이콘 설정(user_setting.icon_key)은 폐지하고,
   여기 있는 "관리자 전역 설정 1개"로 통일한다 (요청사항 반영).
✅ 실제 파일은 app/uploads/logo_icon/ 에 저장하고, 현재 파일명은 bot_adm_config에 기록해서
   (기존에 있던 설정 키-값 테이블 재사용) 별도 테이블 추가 없이 관리한다.
"""
import os
import shutil
from fastapi import APIRouter, UploadFile, File, Form
from fastapi.responses import FileResponse
from app.core.db_query import execute_query, execute_write

router = APIRouter()

LOGO_ICON_DIR = "app/uploads/logo_icon"
CONFIG_KEY_MAP = {
    "logo": "MAIN_LOGO_FILENAME",
    "icon": "LAUNCHER_ICON_FILENAME",
}


def _get_config_value(key: str):
    rows = execute_query(
        "SELECT config_value FROM ez_bot_mes.bot_adm_config WHERE config_key = :key",
        {"key": key}
    )
    return rows[0]["config_value"] if rows else None


def _set_config_value(key: str, value: str):
    existing = execute_query(
        "SELECT 1 FROM ez_bot_mes.bot_adm_config WHERE config_key = :key", {"key": key}
    )
    if existing:
        execute_write(
            "UPDATE ez_bot_mes.bot_adm_config SET config_value = :value WHERE config_key = :key",
            {"key": key, "value": value}
        )
    else:
        execute_write(
            "INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value) VALUES (:key, :value)",
            {"key": key, "value": value}
        )


@router.post("/logo-icon/upload")
async def upload_logo_icon(
    type: str = Form(...),   # "logo" 또는 "icon"
    file: UploadFile = File(...)
):
    """✅ 관리자만 호출해야 함 — 이 API 자체엔 별도 인증이 없고,
       업로드 UI(adm_logo_icon.jsp)가 관리자에게만 노출되는 것으로 접근을 제한한다
       (이 앱의 다른 관리화면들과 동일한 신뢰 수준)."""
    if type not in CONFIG_KEY_MAP:
        return {"error": "type은 'logo' 또는 'icon'이어야 합니다."}

    os.makedirs(LOGO_ICON_DIR, exist_ok=True)
    ext = os.path.splitext(file.filename)[1].lower()
    saved_name = f"{type}{ext}"   # ✅ 매번 같은 이름으로 덮어씀 (로고/아이콘은 최신 1개만 유지)
    save_path = f"{LOGO_ICON_DIR}/{saved_name}"

    with open(save_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    _set_config_value(CONFIG_KEY_MAP[type], saved_name)
    return {"message": f"{type} 업로드 완료", "filename": saved_name}


@router.get("/logo-icon/config")
def get_logo_icon_config():
    """현재 등록된 로고/아이콘 파일이 있는지 여부 + 파일명 반환
       (main.jsp / chatbot-loader.js가 이걸 보고 커스텀 이미지를 쓸지, 기본값을 쓸지 판단)"""
    logo_file = _get_config_value(CONFIG_KEY_MAP["logo"])
    icon_file = _get_config_value(CONFIG_KEY_MAP["icon"])
    return {
        "logo": {"exists": bool(logo_file), "filename": logo_file},
        "icon": {"exists": bool(icon_file), "filename": icon_file},
    }


@router.get("/logo-icon/{type}")
def get_logo_icon_file(type: str):
    """로고/아이콘 원본 파일 그대로 반환 (없으면 404 대신 안내 메시지)"""
    if type not in CONFIG_KEY_MAP:
        return {"error": "type은 'logo' 또는 'icon'이어야 합니다."}

    filename = _get_config_value(CONFIG_KEY_MAP[type])
    if not filename:
        return {"error": f"등록된 {type}가 없습니다."}

    path = f"{LOGO_ICON_DIR}/{filename}"
    if not os.path.exists(path):
        return {"error": "파일을 찾을 수 없습니다."}

    return FileResponse(path)


@router.get("/user/is-admin")
def check_is_admin(user_id: str):
    """✅ MES 로그인ID 기준으로 관리자 여부 확인
       bot_mst_user.user_val_009 = 등급코드 (0:방문자, 1:일반사용자, 2:관리자, 3:메인관리자)
       (user_val_008은 사람이 보기 좋은 한글 등급명 — 판단에는 코드값인 009를 씀)
       2 이상이면 관리자로 취급 (관리자/메인관리자 둘 다 로고/아이콘 관리 등 접근 가능)"""
    if not user_id or user_id == "guest":
        return {"is_admin": False}

    rows = execute_query(
        "SELECT user_val_008 AS grade_name, user_val_009 AS grade_code "
        "FROM ez_bot_mes.bot_mst_user "
        "WHERE user_val_011 = :user_id AND use_yn = 'Y' LIMIT 1",
        {"user_id": user_id}
    )
    grade_code = str(rows[0].get("grade_code")) if rows else None
    is_admin = grade_code in ("2", "3")
    return {"is_admin": is_admin, "grade_code": grade_code,
            "grade_name": rows[0].get("grade_name") if rows else None}


@router.get("/user/chat-permissions")
def get_chat_permissions(user_id: str):
    """✅ 챗봇 위젯의 새대화방(➕)/대화이력(📜)/설정(⚙️) 버튼을 보여줄지 판단
       메인관리자(등급3)는 항상 전체 허용, 그 외는 bot_adm_permission 테이블(chat.* 리소스) 기준
       ⚠️ 자바 쪽 BotAdmPermissionServiceImpl.hasPermission()과 같은 테이블/같은 판단 기준을 씀
          (판단 로직이 두 언어에 나뉘어 있긴 하지만, "메인관리자=항상허용, 나머지=테이블조회"라는
           규칙 자체는 반드시 동일하게 유지해야 함 — 여기 로직 바꾸면 자바 쪽도 같이 바꿀 것)"""
    default = {"new_room": False, "room_history": False, "settings": False}
    if not user_id or user_id == "guest":
        return default

    rows = execute_query(
        "SELECT id, user_val_009 AS grade_code FROM ez_bot_mes.bot_mst_user "
        "WHERE user_val_011 = :user_id AND use_yn = 'Y' LIMIT 1",
        {"user_id": user_id}
    )
    if not rows:
        return default

    user_pk = rows[0]["id"]
    grade_code = str(rows[0].get("grade_code"))

    if grade_code == "3":
        return {"new_room": True, "room_history": True, "settings": True}

    perm_rows = execute_query(
        "SELECT resource_key, can_read FROM ez_bot_mes.bot_adm_permission "
        "WHERE user_id = :uid AND resource_key IN ('chat.new_room','chat.room_history','chat.settings')",
        {"uid": user_pk}
    )
    perm_map = {r["resource_key"]: r.get("can_read") == "Y" for r in perm_rows}
    return {
        "new_room":     perm_map.get("chat.new_room", False),
        "room_history": perm_map.get("chat.room_history", False),
        "settings":     perm_map.get("chat.settings", False),
    }