"""
shift_historical_data.py
=========================
설비(fac_code)별로 "최초 1회만" 실행하는 스크립트.

✅ 이번에 고친 부분: 예전엔 전체 데이터를 통틀어 딱 하나의 오프셋만 계산해서
   모든 설비에 똑같이 적용했음 — 그러다보니 "이미 최근 데이터로 밀려있는 설비"가
   기준이 돼버려서, 나중에 새로 추가한 설비(과거 데이터)에는 오프셋이 너무 작게
   적용되는 문제가 있었음 (실제로 확인된 버그).
   → 이제 설비별로 각자의 최근값을 기준으로 각자의 오프셋을 계산해서 적용한다.

- 오프셋은 설비별로 "지금(NOW) - 그 설비의 세 테이블 통틀어 가장 최근 시각" 으로 계산한다.
- 같은 설비 안에서는 모든 로우에 같은 오프셋을 더하므로, 로트별 처리시간/온도추이 패턴/
  알람 발생 간격 같은 "상대적인 시간 관계"는 전혀 깨지지 않는다.
- lot_no/work_code 앞부분이 날짜 형식(YYYYMMDD 또는 YYMMDD)이면, 새 날짜로 같이 바꿔준다.

⚠️ 이미 밀어놓은 설비를 다시 돌려도, 그 설비의 최근값이 이미 "오늘 근처"라서
   오프셋이 0에 가깝게 계산되므로 안전합니다 (사실상 아무 일도 안 일어남).
   즉, "새로 추가한 설비만" 처리하고 싶으면 --fac-code로 지정하거나,
   그냥 전체를 다시 돌려도 괜찮습니다.

실행:
    python shift_historical_data.py                      ← 전체 설비, 설비별로 각자 오프셋 적용
    python shift_historical_data.py --fac-code 2420M011   ← 특정 설비만 적용
    python shift_historical_data.py --dry-run             ← 실제 UPDATE 없이 오프셋/영향 건수만 확인
    python shift_historical_data.py --fac-code 2420M011 --dry-run
"""

import os
import re
import sys
import argparse
from datetime import datetime, timedelta

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    print("❌ .env 에서 DATABASE_URL 을 찾을 수 없습니다.")
    sys.exit(1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)

# lot_no/work_code 맨 앞의 날짜부분(YYYYMMDD 또는 YYMMDD)을 찾는 정규식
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


def get_all_fac_codes(conn, only_fac_code=None):
    """세 테이블에 등장하는 fac_code 전체 목록 (UNION, 중복 제거).
       only_fac_code가 주어지면 그 설비 하나만 반환."""
    if only_fac_code:
        return [only_fac_code]

    rows = conn.execute(text("""
        SELECT fac_code FROM ez_bot_mes.bot_prc_work  WHERE fac_code IS NOT NULL
        UNION
        SELECT fac_code FROM ez_bot_mes.bot_prc_temp   WHERE fac_code IS NOT NULL
        UNION
        SELECT fac_code FROM ez_bot_mes.bot_prc_alarm  WHERE fac_code IS NOT NULL
    """)).fetchall()
    return sorted({r.fac_code for r in rows})


def get_work_max(conn, fac_code):
    row = conn.execute(text("""
        SELECT MAX(GREATEST(
            COALESCE(work_strt, CAST('1970-01-01' AS DATETIME)),
            COALESCE(work_end,  CAST('1970-01-01' AS DATETIME))
        )) AS m FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code
    """), {"fac_code": fac_code}).fetchone()
    return _normalize(row.m) if row else None


def get_temp_max(conn, fac_code):
    row = conn.execute(text("""
        SELECT MAX(measured_dt) AS m FROM ez_bot_mes.bot_prc_temp
        WHERE fac_code = :fac_code
    """), {"fac_code": fac_code}).fetchone()
    return _normalize(row.m) if row else None


def get_alarm_max(conn, fac_code):
    row = conn.execute(text("""
        SELECT MAX(GREATEST(
            alarm_dt,
            COALESCE(clear_dt, CAST('1970-01-01' AS DATETIME))
        )) AS m FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code
    """), {"fac_code": fac_code}).fetchone()
    return _normalize(row.m) if row else None


def shift_lot_no(lot_no: str, offset_days: int) -> str:
    """lot_no/work_code 앞부분이 날짜형식이면 offset_days 만큼 밀어서 새 값을 만든다.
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
        new_d = d + timedelta(days=offset_days)
        new_raw = new_d.strftime(fmt)
        return new_raw + lot_no[len(raw):]

    return lot_no


def days_between(a_date, b_date):
    return (a_date.date() - b_date.date()).days


def process_facility(conn, fac_code, now, dry_run):
    """설비 하나(fac_code)에 대해, 그 설비 자신의 최근값 기준으로 오프셋을 계산해서 적용한다."""
    work_max  = get_work_max(conn, fac_code)
    temp_max  = get_temp_max(conn, fac_code)
    alarm_max = get_alarm_max(conn, fac_code)

    if not any([work_max, temp_max, alarm_max]):
        print(f"  ⚠️ [{fac_code}] 세 테이블 모두 데이터가 없어 건너뜁니다.")
        return

    work_offset_days  = days_between(now, work_max)  if work_max  else None
    temp_offset_days  = days_between(now, temp_max)  if temp_max  else None
    alarm_offset_days = days_between(now, alarm_max) if alarm_max else None

    print(f"  [{fac_code}] work_max={work_max}(offset {work_offset_days}일) "
          f"temp_max={temp_max}(offset {temp_offset_days}일) "
          f"alarm_max={alarm_max}(offset {alarm_offset_days}일)")

    if dry_run:
        for tbl in ["bot_prc_work", "bot_prc_temp", "bot_prc_alarm"]:
            cnt = conn.execute(text(
                f"SELECT COUNT(*) AS c FROM ez_bot_mes.{tbl} WHERE fac_code = :fac_code"
            ), {"fac_code": fac_code}).fetchone().c
            print(f"    [DRY-RUN] {tbl}: {cnt}건 영향받을 예정")
        return

    # 1) bot_prc_work — work_strt / work_end 이동 (이 설비 자신의 offset, 날짜만)
    if work_offset_days is not None:
        res = conn.execute(text("""
            UPDATE ez_bot_mes.bot_prc_work
            SET work_strt = DATE_ADD(work_strt, INTERVAL :days DAY),
                work_end  = CASE WHEN work_end IS NULL THEN NULL
                                 ELSE DATE_ADD(work_end, INTERVAL :days DAY)
                            END
            WHERE fac_code = :fac_code AND work_strt IS NOT NULL
        """), {"days": work_offset_days, "fac_code": fac_code})
        print(f"    ✅ bot_prc_work 날짜 이동: {res.rowcount}건 (offset {work_offset_days}일)")

    # 1-1) work_end가 NULL인 로우는 work_strt + 4시간으로 강제 완료 처리 (이 설비만)
    res = conn.execute(text("""
        UPDATE ez_bot_mes.bot_prc_work
        SET work_end = DATE_ADD(work_strt, INTERVAL 4 HOUR)
        WHERE fac_code = :fac_code AND work_end IS NULL
    """), {"fac_code": fac_code})
    print(f"    ✅ work_end NULL → work_strt+4시간 강제완료: {res.rowcount}건")

    # 2) bot_prc_temp — measured_dt 이동 (이 설비 자신의 offset, 날짜만)
    if temp_offset_days is not None:
        res = conn.execute(text("""
            UPDATE ez_bot_mes.bot_prc_temp
            SET measured_dt = DATE_ADD(measured_dt, INTERVAL :days DAY)
            WHERE fac_code = :fac_code AND measured_dt IS NOT NULL
        """), {"days": temp_offset_days, "fac_code": fac_code})
        print(f"    ✅ bot_prc_temp 날짜 이동: {res.rowcount}건 (offset {temp_offset_days}일)")

    # 3) bot_prc_alarm — alarm_dt / clear_dt 이동 (이 설비 자신의 offset, 날짜만)
    if alarm_offset_days is not None:
        res = conn.execute(text("""
            UPDATE ez_bot_mes.bot_prc_alarm
            SET alarm_dt = DATE_ADD(alarm_dt, INTERVAL :days DAY),
                clear_dt = CASE WHEN clear_dt IS NULL THEN NULL
                                ELSE DATE_ADD(clear_dt, INTERVAL :days DAY)
                           END
            WHERE fac_code = :fac_code AND alarm_dt IS NOT NULL
        """), {"days": alarm_offset_days, "fac_code": fac_code})
        print(f"    ✅ bot_prc_alarm 날짜 이동: {res.rowcount}건 (offset {alarm_offset_days}일)")

    # 4) lot_no 앞부분 날짜 이동 (이 설비 자신의 offset, 있는 경우만)
    rows = conn.execute(text(
        "SELECT DISTINCT lot_no FROM ez_bot_mes.bot_prc_work WHERE fac_code = :fac_code"
    ), {"fac_code": fac_code}).fetchall()
    updated_lots = 0
    for r in rows:
        old_lot = r.lot_no
        new_lot = shift_lot_no(old_lot, work_offset_days or 0)
        if new_lot != old_lot:
            conn.execute(
                text("UPDATE ez_bot_mes.bot_prc_work SET lot_no = :new WHERE fac_code = :fac_code AND lot_no = :old"),
                {"new": new_lot, "fac_code": fac_code, "old": old_lot}
            )
            updated_lots += 1
    print(f"    ✅ lot_no 날짜부분 이동: {updated_lots}건")

    # 5) work_code 앞부분 날짜 이동 (PK라서 하나씩, 이 설비 자신의 offset)
    rows = conn.execute(text(
        "SELECT work_code FROM ez_bot_mes.bot_prc_work WHERE fac_code = :fac_code"
    ), {"fac_code": fac_code}).fetchall()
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
    print(f"    ✅ work_code 날짜부분 이동: {updated_work_codes}건")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="실제 UPDATE 없이 확인만")
    parser.add_argument("--fac-code", default=None, help="특정 설비 하나만 처리 (안 주면 전체 설비 각자 처리)")
    args = parser.parse_args()

    with engine.begin() as conn:
        now = datetime.now()
        print(f"현재 시각: {now}\n")

        fac_codes = get_all_fac_codes(conn, only_fac_code=args.fac_code)
        if not fac_codes:
            print("❌ 대상 설비를 찾지 못했습니다 (데이터가 없거나 fac_code가 안 맞는 것 같아요).")
            return

        print(f"대상 설비 {len(fac_codes)}개: {fac_codes}\n")

        for fac_code in fac_codes:
            process_facility(conn, fac_code, now, args.dry_run)

    if args.dry_run:
        print("\nDRY-RUN 모드라 실제 UPDATE는 하지 않았습니다.")
    else:
        print("\n🎉 전체 완료! 설비별로 각자 최근값 기준으로 밀렸어요.")
        print("   앞으로는 daily_rollover.py를 매일 07시에 스케줄 등록해서 이어붙이세요.")


if __name__ == "__main__":
    main()