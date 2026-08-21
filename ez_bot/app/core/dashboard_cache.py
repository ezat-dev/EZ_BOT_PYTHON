"""
dashboard_cache.py
====================
챗봇 창을 열자마자 바로 "최근 로트 5개 / 많이 발생한 알람 5개"를 보여주기 위한
설비별 요약 데이터를 메모리에 캐싱하고, 10분마다 백그라운드로 갱신한다.

- 챗봇 로드 시점에 DB를 직접 조회하면 로딩이 길어질 수 있어서,
  미리 계산해둔 캐시를 즉시 반환하는 방식으로 처리한다.
- 어차피 "최근" 데이터지 실시간 데이터가 아니므로, 10분 정도의 지연은 문제없다는 판단.

main.py의 FastAPI startup 이벤트에서 refresh_loop()를 백그라운드 태스크로 띄워서 사용한다.
"""

import asyncio
import threading
from datetime import datetime

REFRESH_INTERVAL_SEC = 600  # 10분

_cache = {}          # { fac_code: {"recent_lots":[...], "top_alarms":[...], "updated_at": iso문자열} }
_lock = threading.Lock()


def get_dashboard(fac_code):
    """캐시된 대시보드 요약을 즉시 반환. 아직 한 번도 갱신 안 됐으면 None."""
    with _lock:
        return _cache.get(fac_code)


def refresh_dashboard(fac_code):
    """이 설비 하나의 대시보드 요약을 다시 계산해서 캐시에 저장."""
    from app.core.db_query import build_dashboard_summary
    try:
        data = build_dashboard_summary(fac_code)
        with _lock:
            _cache[fac_code] = data
        print(f"[dashboard_cache] {fac_code} 갱신 완료 "
              f"(로트 {len(data['recent_lots'])}건, 알람 {len(data['top_alarms'])}종)")
    except Exception as e:
        print(f"[dashboard_cache] {fac_code} 갱신 실패: {e}")


def _get_active_facility_codes():
    from app.core.db_query import execute_query
    rows = execute_query(
        "SELECT fac_code FROM ez_bot_mes.bot_mst_facility WHERE use_yn = 'Y'", {}
    )
    return [r["fac_code"] for r in rows if r.get("fac_code")]


async def refresh_loop():
    """앱 시작 시 백그라운드로 띄워서, 활성 설비 전체를 10분마다 순회하며 갱신한다."""
    # 시작하자마자 한 번 즉시 갱신 (앱 켜지고 10분 기다리지 않도록)
    await _refresh_all()
    while True:
        await asyncio.sleep(REFRESH_INTERVAL_SEC)
        await _refresh_all()


async def _refresh_all():
    try:
        fac_codes = _get_active_facility_codes()
        for fac_code in fac_codes:
            # DB 조회는 동기 함수라, 이벤트 루프 안 막히게 스레드로 돌림
            await asyncio.to_thread(refresh_dashboard, fac_code)
        print(f"[dashboard_cache] 전체 갱신 완료 — {len(fac_codes)}개 설비, {datetime.now()}")
    except Exception as e:
        print(f"[dashboard_cache] 전체 갱신 중 오류: {e}")