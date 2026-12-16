"""
redistribute_all_days.py
=========================
daily_rollover.py가 매일 "어제→오늘" +1일 이동만 반복하면서, 원본에 있던
"같은 날짜 안에서 여러 로트가 거의 같은 시간대로 뭉쳐있는" 패턴을 그대로
매일 복사해온 문제를 한 번에 고치는 일회성 스크립트.

- 보관 중인 전체 기간(기본 최근 8일)을 대상으로 한다.
- 설비(fac_code) × 날짜 별로 그 날 로트를 전부 모아서, 하루(0~24시) 안에
  자연스럽게 흩어서 재배치한다 (여러 로트가 겹쳐도 정상 — 실제 멀티라인 설비면 흔함).
- 각 로트의 원래 "작업시간 길이(work_end-work_strt)"는 최대한 유지한다.
- 설비 전체를 통틀어 "가장 최근 날짜의 가장 마지막 로트" 딱 하나만 work_end=NULL(진행중)로 남긴다.
- 그 날짜의 알람들도, 자기 설비의 그 날 로트 중 하나에 겹치도록 라운드로빈으로 재배치한다.

⚠️ daily_rollover.py를 먼저 고친 뒤에 실행하세요 (안 그러면 내일 또 rollover가
   오늘 재배치한 걸 그대로 복사해서 지터 없이 내일로 넘길 수 있음 — 순서 중요).

실행:
    python redistribute_all_days.py
    python redistribute_all_days.py --dry-run
    python redistribute_all_days.py --fac-code 2420M001
"""

import os
import sys
import random
import argparse
from collections import defaultdict
from datetime import datetime, timedelta

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    print("❌ .env 에서 DATABASE_URL 을 찾을 수 없습니다.")
    sys.exit(1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def get_all_fac_codes(conn, only_fac_code=None):
    if only_fac_code:
        return [only_fac_code]
    rows = conn.execute(text("""
        SELECT DISTINCT fac_code FROM ez_bot_mes.bot_prc_work
        WHERE fac_code IS NOT NULL AND use_yn = 'Y'
    """)).fetchall()
    return sorted({r.fac_code for r in rows})


def get_distinct_dates(conn, fac_code):
    """오래된 날짜 → 최신 날짜 순으로 반환"""
    rows = conn.execute(text("""
        SELECT DISTINCT DATE(work_strt) AS d FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code AND use_yn = 'Y' AND work_strt IS NOT NULL
        ORDER BY d ASC
    """), {"fac_code": fac_code}).fetchall()
    return [r.d for r in rows]


def get_alarm_name_pool(conn, fac_code):
    rows = conn.execute(text("""
        SELECT DISTINCT alarm_nm FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND alarm_nm IS NOT NULL AND use_yn = 'Y'
        LIMIT 30
    """), {"fac_code": fac_code}).fetchall()
    names = [r.alarm_nm for r in rows if r.alarm_nm]
    return names or ["설비 이상", "온도 이상", "비상정지"]


def redistribute_facility(conn, fac_code, now, dry_run):
    dates = get_distinct_dates(conn, fac_code)
    if not dates:
        print(f"  ⚠️ [{fac_code}] 데이터가 없어 건너뜁니다.")
        return

    print(f"  [{fac_code}] 대상 날짜 {len(dates)}일: {dates[0]} ~ {dates[-1]}")

    total_lots = 0
    total_alarms = 0

    for date_idx, d in enumerate(dates):
        is_last_date = (date_idx == len(dates) - 1)  # 가장 최근 날짜인지

        day_start = datetime(d.year, d.month, d.day, 0, 0, 0)

        rows = conn.execute(text("""
            SELECT work_code, work_strt, work_end
            FROM ez_bot_mes.bot_prc_work
            WHERE fac_code = :fac_code AND use_yn = 'Y' AND DATE(work_strt) = :d
            ORDER BY work_strt ASC
        """), {"fac_code": fac_code, "d": d}).fetchall()

        n = len(rows)
        if n == 0:
            continue

        new_windows = []  # 이 날짜의 새 (start, end) 목록 — 알람 재배치용

        for i, row in enumerate(rows):
            # 원래 작업시간 길이는 최대한 유지 (없으면 기본 4시간)
            if row.work_strt and row.work_end:
                duration = row.work_end - row.work_strt
            else:
                duration = timedelta(hours=4)
            duration = max(duration, timedelta(minutes=10))  # 너무 짧은 이상값 방지

            # 하루 0~23시 사이 랜덤 시작 (겹쳐도 정상 — 멀티 로트 흔함)
            new_strt = day_start + timedelta(hours=random.uniform(0, 23))

            is_very_last = is_last_date and (i == n - 1)  # 전체 설비 통틀어 가장 최근 로트
            new_end = None if is_very_last else (new_strt + duration)

            new_windows.append((new_strt, new_end or now))

            if not dry_run:
                conn.execute(text("""
                    UPDATE ez_bot_mes.bot_prc_work
                    SET work_strt = :strt, work_end = :end
                    WHERE work_code = :work_code
                """), {"strt": new_strt, "end": new_end, "work_code": row.work_code})

        total_lots += n

        # ── 이 날짜의 알람도 새 로트 시간대에 라운드로빈으로 재배치 ──
        alarm_rows = conn.execute(text("""
            SELECT alarm_code, alarm_dt, clear_dt
            FROM ez_bot_mes.bot_prc_alarm
            WHERE fac_code = :fac_code AND use_yn = 'Y' AND DATE(alarm_dt) = :d
        """), {"fac_code": fac_code, "d": d}).fetchall()

        for j, arow in enumerate(alarm_rows):
            win_start, win_end = new_windows[j % len(new_windows)]
            span = max((win_end - win_start).total_seconds(), 1)
            new_alarm_dt = win_start + timedelta(seconds=random.uniform(0, span * 0.9))

            new_clear_dt = None
            if arow.clear_dt and arow.alarm_dt:
                dur = max((arow.clear_dt - arow.alarm_dt).total_seconds(), 60)
                remaining = (win_end - new_alarm_dt).total_seconds()
                new_clear_dt = new_alarm_dt + timedelta(seconds=min(dur, max(remaining, 60)))

            if not dry_run:
                conn.execute(text("""
                    UPDATE ez_bot_mes.bot_prc_alarm
                    SET alarm_dt = :dt, clear_dt = :clear
                    WHERE alarm_code = :code
                """), {"dt": new_alarm_dt, "clear": new_clear_dt, "code": arow.alarm_code})

        total_alarms += len(alarm_rows)
        print(f"    · {d}: 로트 {n}건 재배치, 알람 {len(alarm_rows)}건 재배치"
              + (" (진행중 1건 포함)" if is_last_date else ""))

    print(f"  [{fac_code}] 총 로트 {total_lots}건 / 알람 {total_alarms}건 재배치 완료\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--fac-code", default=None)
    args = parser.parse_args()

    with engine.begin() as conn:
        now = datetime.now()
        fac_codes = get_all_fac_codes(conn, only_fac_code=args.fac_code)
        if not fac_codes:
            print("❌ 대상 설비를 찾지 못했습니다.")
            return

        print(f"현재 시각: {now}")
        print(f"대상 설비 {len(fac_codes)}개: {fac_codes}\n")

        for fac_code in fac_codes:
            redistribute_facility(conn, fac_code, now, args.dry_run)

    if args.dry_run:
        print("DRY-RUN 모드라 실제 반영은 하지 않았습니다.")
    else:
        print("🎉 완료! daily_rollover.py도 지터 적용된 버전으로 교체하는 것 잊지 마세요 "
              "(안 그러면 내일 또 지금 재배치한 걸 그대로 복사만 하고 안 흔들려요).")


if __name__ == "__main__":
    main()