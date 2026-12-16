"""
permissions.py
================
자바쪽에서 이미 쓰고 있는 권한 시스템(bot_adm_permission/bot_mst_user)을
파이썬(챗봇) 쪽에서도 그대로 재사용하기 위한 공용 모듈.

- 메인관리자(bot_mst_user.user_val_009 = '3')는 모든 리소스에 항상 허용
- 그 외는 bot_adm_permission에서 (user_id, resource_key)로 조회해서 확인
"""

import os
from sqlalchemy import create_engine, text

DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

MAIN_ADMIN_GRADE = "3"  # bot_mst_user.user_val_009 — 3:메인관리자
_ALLOWED_ACTIONS = {"can_read", "can_create", "can_update", "can_delete"}


def _execute_query(sql, params=None):
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params or {}).mappings().all()
        return [dict(r) for r in rows]


def get_user_by_login_id(login_id: str):
    """로그인ID(MES 계정)로 bot_mst_user의 id/등급코드를 조회.
       ⚠️ user_val_011=로그인ID, user_val_009=등급코드(3:메인관리자) — 컬럼 라벨관리 참고."""
    rows = _execute_query("""
        SELECT id, user_val_009 AS grade
        FROM ez_bot_mes.bot_mst_user
        WHERE user_val_011 = :login_id AND use_yn = 'Y'
    """, {"login_id": login_id})
    return rows[0] if rows else None


def is_main_admin(login_id: str) -> bool:
    """등급코드 3(메인관리자)인지 확인 — 예전엔 'ez_bot' 문자열을 하드코딩했었는데,
       실제로는 이 등급코드로 판단하는 게 맞음(자바쪽과 동일한 기준)."""
    user = get_user_by_login_id(login_id)
    return bool(user) and str(user["grade"]) == MAIN_ADMIN_GRADE


def has_permission(login_id: str, resource_key: str, action: str = "can_read") -> bool:
    """지정한 리소스에 대해 해당 action 권한이 있는지 확인.
       메인관리자는 항상 True. 그 외엔 bot_adm_permission에서 (user_id, resource_key) 조회."""
    if action not in _ALLOWED_ACTIONS:
        raise ValueError(f"알 수 없는 action: {action}")

    user = get_user_by_login_id(login_id)
    if not user:
        return False
    if str(user["grade"]) == MAIN_ADMIN_GRADE:
        return True

    rows = _execute_query(f"""
        SELECT {action} AS val
        FROM ez_bot_mes.bot_adm_permission
        WHERE user_id = :uid AND resource_key = :rk
    """, {"uid": user["id"], "rk": resource_key})
    return bool(rows) and rows[0]["val"] == "Y"
