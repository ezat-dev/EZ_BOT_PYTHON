"""
shift_historical_data.py
=========================
최초 1회만 실행하는 스크립트.

지금 DB에 있는 과거 실데이터(bot_prc_work / bot_prc_temp / bot_prc_alarm)를
"가장 최근 데이터가 오늘 기준으로 방금 생긴 데이터"가 되도록,
전체 데이터에 동일한 시간 오프셋(offset)을 더해서 한꺼번에 밀어준다.

- 오프셋은 "지금(NOW) - 세 테이블 통틀어 가장 최근 시각" 으로 계산한다.
- 모든 로우에 같은 오프셋을 더하기 때문에, 로트별 처리시간/온도추이 패턴/
  알람 발생 간격 같은 "상대적인 시간 관계"는 전혀 깨지지 않는다.
- 전체 설비(fac_code) 대상으로 적용한다.
- lot_no 앞부분이 날짜 형식(YYYYMMDD 또는 YYMMDD)이면, 새 날짜로 같이 바꿔준다.
  (그래야 로트번호만 보고도 날짜가 안 맞는 게 눈에 띄지 않는다)

⚠️ 이 스크립트는 "최초 세팅 시 한 번만" 실행하세요.
   그 이후로는 daily_rollover.py가 매일 07시에 데이터를 이어붙입니다.
   이미 daily_rollover.py를 며칠 돌린 뒤에 이 스크립트를 다시 실행하면
   전체 데이터가 통째로 또 밀려버리니 주의하세요.

실행:
    python shift_historical_data.py
    python shift_historical_data.py --dry-run   ← 실제 UPDATE 없이 오프셋/영향 건수만 확인
"""

import os
import re
import sys
import argparse
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    print("❌ .env 에서 DATABASE_URL 을 찾을 수 없습니다.")
    sys.exit(1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)

# lot_no 맨 앞의 날짜부분(YYYYMMDD 또는 YYMMDD)을 찾는 정규식
LOT_DATE_PATTERNS = [
    re.compile(r"^(\d{8})"),  # YYYYMMDD
    re.compile(r"^(\d{6})"),  # YYMMDD
]


def _normalize(value):
    """MariaDB가 GREATEST/COALESCE 결과를 문자열로 돌려주는 경우가 있어 datetime으로 통일"""
    if value is None:
        return None
    if isinstance(value, str):
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    return value


def get_work_max(conn):
    row = conn.execute(text("""
        SELECT MAX(GREATEST(
            COALESCE(work_strt, CAST('1970-01-01' AS DATETIME)),
            COALESCE(work_end,  CAST('1970-01-01' AS DATETIME))
        )) AS m FROM ez_bot_mes.bot_prc_work
    """)).fetchone()
    return _normalize(row.m) if row else None


def get_temp_max(conn):
    row = conn.execute(text("""
        SELECT MAX(measured_dt) AS m FROM ez_bot_mes.bot_prc_temp
    """)).fetchone()
    return _normalize(row.m) if row else None


def get_alarm_max(conn):
    row = conn.execute(text("""
        SELECT MAX(GREATEST(
            alarm_dt,
            COALESCE(clear_dt, CAST('1970-01-01' AS DATETIME))
        )) AS m FROM ez_bot_mes.bot_prc_alarm
    """)).fetchone()
    return _normalize(row.m) if row else None


def shift_lot_no(lot_no: str, offset_days: int) -> str:
    """lot_no 앞부분이 날짜형식이면 offset_days 만큼 밀어서 새 lot_no를 만든다.
       매칭되는 패턴이 없으면 원본 그대로 반환."""
    if not lot_no:
        return lot_no

    for pat, fmt in [(LOT_DATE_PATTERNS[0], "%Y%m%d"), (LOT_DATE_PATTERNS[1], "%y%m%d")]:
        m = pat.match(lot_no)
        if not m:
            continue
        raw = m.group(1)
        try:
            d = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        from datetime import timedelta
        new_d = d + timedelta(days=offset_days)
        new_raw = new_d.strftime(fmt)
        return new_raw + lot_no[len(raw):]

    return lot_no


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="실제 UPDATE 없이 확인만")
    args = parser.parse_args()

    with engine.begin() as conn:
        now = datetime.now()

        work_max  = get_work_max(conn)
        temp_max  = get_temp_max(conn)
        alarm_max = get_alarm_max(conn)

        if not any([work_max, temp_max, alarm_max]):
            print("❌ 세 테이블 모두 데이터가 없습니다. 확인해주세요.")
            return

        # ✅ 날짜(년-월-일)만 차이를 계산 — 시:분:초는 원본 그대로 유지하기 위해
        #    datetime 전체 차이(offset)가 아니라 date()끼리의 일수 차이만 구한다.
        def days_between(a_date, b_date):
            return (a_date.date() - b_date.date()).days

        work_offset_days  = days_between(now, work_max)  if work_max  else None
        temp_offset_days  = days_between(now, temp_max)  if temp_max  else None
        alarm_offset_days = days_between(now, alarm_max) if alarm_max else None

        print(f"현재 시각: {now}")
        print(f"  bot_prc_work  가장 최근값: {work_max}  → 적용 offset: {work_offset_days}일 (시:분:초는 원본 유지)")
        print(f"  bot_prc_temp  가장 최근값: {temp_max}  → 적용 offset: {temp_offset_days}일 (시:분:초는 원본 유지)")
        print(f"  bot_prc_alarm 가장 최근값: {alarm_max}  → 적용 offset: {alarm_offset_days}일 (시:분:초는 원본 유지)")

        if args.dry_run:
            for tbl in ["bot_prc_work", "bot_prc_temp", "bot_prc_alarm"]:
                cnt = conn.execute(text(f"SELECT COUNT(*) AS c FROM ez_bot_mes.{tbl}")).fetchone().c
                print(f"  [DRY-RUN] {tbl}: {cnt}건 영향받을 예정")
            print("DRY-RUN 모드라 실제 UPDATE는 하지 않았습니다.")
            return

        # 1) bot_prc_work — work_strt / work_end 이동 (work 테이블 자체 offset 사용, 날짜만)
        if work_offset_days is not None:
            res = conn.execute(text("""
                UPDATE ez_bot_mes.bot_prc_work
                SET work_strt = DATE_ADD(work_strt, INTERVAL :days DAY),
                    work_end  = CASE WHEN work_end IS NULL THEN NULL
                                     ELSE DATE_ADD(work_end, INTERVAL :days DAY)
                                END
                WHERE work_strt IS NOT NULL
            """), {"days": work_offset_days})
            print(f"✅ bot_prc_work 날짜 이동 완료: {res.rowcount}건 (offset {work_offset_days}일, 시:분:초 원본 유지)")

        # 1-1) work_end가 NULL인 로우는 work_strt + 4시간으로 강제 완료 처리
        res = conn.execute(text("""
            UPDATE ez_bot_mes.bot_prc_work
            SET work_end = DATE_ADD(work_strt, INTERVAL 4 HOUR)
            WHERE work_end IS NULL
        """))
        print(f"✅ work_end NULL → work_strt+4시간으로 강제 완료 처리: {res.rowcount}건")

        # 2) bot_prc_temp — measured_dt 이동 (temp 테이블 자체 offset 사용, 날짜만)
        if temp_offset_days is not None:
            res = conn.execute(text("""
                UPDATE ez_bot_mes.bot_prc_temp
                SET measured_dt = DATE_ADD(measured_dt, INTERVAL :days DAY)
                WHERE measured_dt IS NOT NULL
            """), {"days": temp_offset_days})
            print(f"✅ bot_prc_temp 날짜 이동 완료: {res.rowcount}건 (offset {temp_offset_days}일, 시:분:초 원본 유지)")

        # 3) bot_prc_alarm — alarm_dt / clear_dt 이동 (alarm 테이블 자체 offset 사용, 날짜만)
        if alarm_offset_days is not None:
            res = conn.execute(text("""
                UPDATE ez_bot_mes.bot_prc_alarm
                SET alarm_dt = DATE_ADD(alarm_dt, INTERVAL :days DAY),
                    clear_dt = CASE WHEN clear_dt IS NULL THEN NULL
                                    ELSE DATE_ADD(clear_dt, INTERVAL :days DAY)
                               END
                WHERE alarm_dt IS NOT NULL
            """), {"days": alarm_offset_days})
            print(f"✅ bot_prc_alarm 날짜 이동 완료: {res.rowcount}건 (offset {alarm_offset_days}일, 시:분:초 원본 유지)")

        # 4) lot_no 앞부분 날짜도 같이 이동 (work 테이블 자체 offset 사용, 있는 경우만)
        rows = conn.execute(text("SELECT DISTINCT lot_no FROM ez_bot_mes.bot_prc_work")).fetchall()
        updated_lots = 0
        for r in rows:
            old_lot = r.lot_no
            new_lot = shift_lot_no(old_lot, work_offset_days or 0)
            if new_lot != old_lot:
                conn.execute(
                    text("UPDATE ez_bot_mes.bot_prc_work SET lot_no = :new WHERE lot_no = :old"),
                    {"new": new_lot, "old": old_lot}
                )
                updated_lots += 1
        print(f"✅ lot_no 날짜부분 이동 완료: {updated_lots}건")

        # 5) work_code 앞부분 날짜도 같이 이동 (work 테이블 자체 offset 사용, 있는 경우만)
        #    work_code는 PK라서, 하나씩 UPDATE ... WHERE work_code = 옛값 방식으로 이름만 바꿔준다.
        rows = conn.execute(text("SELECT work_code FROM ez_bot_mes.bot_prc_work")).fetchall()
        updated_work_codes = 0
        for r in rows:
            old_code = r.work_code
            new_code = shift_lot_no(old_code, work_offset_days or 0)
            if new_code != old_code:
                conn.execute(
                    text("UPDATE ez_bot_mes.bot_prc_work SET work_code = :new WHERE work_code = :old"),
                    {"new": new_code, "old": old_code}
                )
                updated_work_codes += 1
        print(f"✅ work_code 날짜부분 이동 완료: {updated_work_codes}건")

    print("\n🎉 전체 완료! 이제 최근 데이터가 '지금'을 기준으로 최신처럼 보일 거예요.")
    print("   앞으로는 daily_rollover.py를 매일 07시에 스케줄 등록해서 이어붙이세요.")


if __name__ == "__main__":
    main()