"""
챗봇 DB(ez_bot_mes) 보관 기간 정리 (2026-12-03).

- 설정: ez_bot_mes.bot_adm_config  DATA_RETENTION_DAYS  (기본 90, '0' 이면 정리하지 않음)
  실제 현장에 적용할 때는 0 으로 바꿔 지우지 않게 한다(사용자 결정).
- 대상: 실적 테이블(온도·알람·작업·입고·출고·경도 검사)과 끝난 알림(완료·조치완료). 기준정보(bot_mst_*)는 지우지 않는다.
- 한 번에 BATCH 행씩 지워 잠금을 짧게 한다. 서버가 6시간마다 돌린다(main.py startup, RETENTION_LOOP=0 이면 끔).
"""
import asyncio
import os
from datetime import datetime, timedelta

SCHEMA = "ez_bot_mes"
CONFIG_KEY = "DATA_RETENTION_DAYS"
DEFAULT_DAYS = 90
BATCH = 20000
LOOP_SEC = 6 * 3600

# (테이블, 기준 시각 식, 추가 조건)
TARGETS = [
    ("bot_prc_temp", "measured_dt", ""),
    ("bot_prc_alarm", "alarm_dt", ""),
    ("bot_prc_work", "COALESCE(work_end, work_strt)", "AND work_strt IS NOT NULL"),
    ("bot_prc_in", "in_date", ""),
    ("bot_prc_out", "out_date", ""),
    ("bot_prc_spc", "insp_dt", ""),
    ("bot_adm_notice", "occurred_at", "AND status IN ('RESOLVED', 'ACKED')"),
]

_status = {"lastRun": None, "deleted": {}, "days": None, "error": None}


def _query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _execute(sql, params=None):
    from sqlalchemy import text
    from app.core.db_query import engine
    with engine.begin() as c:
        return c.execute(text(sql), params or {}).rowcount


def retention_days(query=None):
    """설정값 → 정수 일수. 0 이하 = 정리 안 함. 행이 없으면 기본 90"""
    try:
        rows = (query or _query)(f"SELECT config_value FROM {SCHEMA}.bot_adm_config WHERE config_key = :k", {"k": CONFIG_KEY})
    except Exception:
        return DEFAULT_DAYS
    if not rows:
        return DEFAULT_DAYS
    try:
        return int(str(rows[0]["config_value"]).strip())
    except (TypeError, ValueError):
        return DEFAULT_DAYS


def plan(days, now=None, query=None):
    """지울 건수 미리보기 → {table: count}"""
    cut = (now or datetime.now()) - timedelta(days=days)
    out = {}
    for t, col, extra in TARGETS:
        rows = (query or _query)(f"SELECT COUNT(*) AS n FROM {SCHEMA}.{t} WHERE {col} < :cut {extra}", {"cut": cut})
        out[t] = int(rows[0]["n"]) if rows else 0
    return out


def run(days=None, now=None, execute=None):
    """정리 실행 → {table: 지운 건수}. days 가 0 이하면 아무것도 하지 않는다"""
    days = retention_days() if days is None else days
    _status.update(days=days, error=None)
    if days <= 0:
        _status.update(lastRun=datetime.now().isoformat(timespec="seconds"), deleted={})
        return {}
    cut = (now or datetime.now()) - timedelta(days=days)
    ex = execute or _execute
    done = {}
    for t, col, extra in TARGETS:
        total = 0
        while True:
            n = ex(f"DELETE FROM {SCHEMA}.{t} WHERE {col} < :cut {extra} LIMIT {BATCH}", {"cut": cut})
            total += n or 0
            if not n or n < BATCH:
                break
        done[t] = total
    _status.update(lastRun=datetime.now().isoformat(timespec="seconds"), deleted=done)
    if any(done.values()):
        print(f"[RETENTION] {days}일 지난 행 정리: {done}")
    return done


async def retention_loop():
    if os.getenv("RETENTION_LOOP", "1") == "0":
        print("[RETENTION] RETENTION_LOOP=0 — 보관 기간 정리를 돌리지 않습니다")
        return
    await asyncio.sleep(120)
    while True:
        try:
            await asyncio.to_thread(run)
        except Exception as e:
            _status["error"] = str(e)
            print(f"[RETENTION] 정리 실패: {e}")
        await asyncio.sleep(LOOP_SEC)
