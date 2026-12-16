"""
dashboard_summary.py
====================
EZ BOT 메인화면(자바 앱 안의 새 랜딩 페이지)에서 쓰는 API.
전체 활성 설비의 "오늘 로트수 / 발생중 알람수"를 한 번에 반환한다.

⚠️ 설비마다 매번 DB를 직접 조회하지 않고, dashboard_cache.py가 10분마다
   갱신해두는 캐시를 그대로 읽는다 — 설비가 수십 대여도 이 API는 항상 빠르다.
"""

from typing import Optional

from fastapi import APIRouter
from app.core.db_query import execute_query
from app.core.user_facility import allowed_fac_codes
from app.core import dashboard_cache

router = APIRouter()


@router.get("/facility/summary-all")
def get_facility_summary_all(user_id: Optional[str] = None):
    """✅ 메인화면 설비 카드용 — 활성 설비 전체의 요약을 정렬 순서대로 반환.
       캐시가 아직 한 번도 안 돌았으면(앱 갓 시작 등) 해당 설비는 0/0으로 표시됨(에러 아님).
       ⚠️ "공통"(가상설비)은 실제 로트/알람이 없는 설비라서 이 목록에서는 제외함."""
    facilities = execute_query(
        "SELECT fac_code, fac_name FROM ez_bot_mes.bot_mst_facility "
        "WHERE use_yn = 'Y' AND fac_code != 'COMMON' ORDER BY sort_order, fac_code",
        {}
    )

    # 2026-12-07: user_id 를 주면 그 사람이 볼 수 있는 설비만(메인관리자·미지정은 전체)
    allowed = allowed_fac_codes(user_id)
    if allowed is not None:
        facilities = [f for f in facilities if f["fac_code"] in allowed]

    result = []
    for f in facilities:
        cached = dashboard_cache.get_dashboard(f["fac_code"])
        result.append({
            "fac_code":           f["fac_code"],
            "fac_name":           f["fac_name"],
            "active_lot_count":   (cached or {}).get("active_lot_count", 0),
            "active_alarm_count": (cached or {}).get("active_alarm_count", 0),
        })

    return {"facilities": result}