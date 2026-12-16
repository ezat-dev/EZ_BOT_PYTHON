"""
user_facility.py
================
사용자별 볼 수 있는 설비 (2026-12-07) — 자바 관리 포털과 같은 기준(ez_bot_mes.bot_adm_user_facility).

- 메인관리자(등급 3)는 언제나 전체
- 그 외: bot_adm_user_facility 에 행이 없으면 전체, 있으면 그 설비만
- 로그인 ID가 없거나(guest 등) bot_mst_user 에 없는 사람도 행이 없으니 전체(지금까지와 같다)
- 표가 아직 없으면(SQL 적용 전) 조용히 전체로 본다
"""

from typing import Optional, Set

from sqlalchemy import text

from app.core.permissions import engine, MAIN_ADMIN_GRADE


def allowed_fac_codes(login_id: Optional[str]) -> Optional[Set[str]]:
    """볼 수 있는 설비 코드 집합. None = 제한 없음(전체)."""
    if not login_id:
        return None
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT u.user_val_009 AS grade, uf.fac_code
                FROM ez_bot_mes.bot_mst_user u
                LEFT JOIN ez_bot_mes.bot_adm_user_facility uf ON uf.user_id = u.id
                WHERE u.user_val_011 = :login_id AND u.use_yn = 'Y'
            """), {"login_id": login_id}).mappings().all()
    except Exception as e:  # 표가 아직 없을 때 등 — 막지 않는다
        print(f"[USER-FAC] 설비 제한 조회 실패(전체로 봄): {e}")
        return None
    if not rows or str(rows[0]["grade"]) == MAIN_ADMIN_GRADE:
        return None
    codes = {r["fac_code"] for r in rows if r["fac_code"]}
    return codes or None


def is_fac_allowed(login_id: Optional[str], fac_code: Optional[str]) -> bool:
    """이 사람이 이 설비를 볼 수 있는가. 설비가 비어 있으면(선택 해제) 허용."""
    if not fac_code:
        return True
    allowed = allowed_fac_codes(login_id)
    return allowed is None or fac_code in allowed


def user_of_session(session_id: Optional[str]) -> Optional[str]:
    """챗봇 세션의 주인 — 대화방(room_*)이면 방 주인, 위젯 기본 세션(widget_<id>)이면 그 id."""
    if not session_id:
        return None
    try:
        with engine.connect() as conn:
            row = conn.execute(text(
                "SELECT user_id FROM ez_bot_mes.bot_adm_chat_room WHERE session_id = :sid LIMIT 1"
            ), {"sid": session_id}).first()
        if row and row[0]:
            return str(row[0])
    except Exception as e:
        print(f"[USER-FAC] 세션 주인 조회 실패: {e}")
    if session_id.startswith("widget_"):
        return session_id[len("widget_"):] or None
    return None


def is_fac_allowed_for(fac_code: Optional[str], user_id: Optional[str] = None, session_id: Optional[str] = None) -> bool:
    """요청에 실린 user_id 와 세션 주인 둘 다 이 설비를 볼 수 있어야 허용."""
    if not fac_code:
        return True
    users = {u for u in (user_id, user_of_session(session_id)) if u}
    return all(is_fac_allowed(u, fac_code) for u in users)
