"""
seed_alarm_9to18_7days.py
==========================
사용자매뉴얼(업로드된 업체 자료)에 실제로 매칭되는 알람명 5종을 기준으로,
최근 N일(기본 7일)치 샘플 알람을 09시~18시 사이에 "집중"해서 추가로 INSERT한다.

⚠️ 기존에 올려주신 원본 데이터(bot_prc_alarm)는 전혀 건드리지 않는다.
   DELETE/UPDATE 없이 순수 INSERT만 한다 — 원본 위에 겹쳐 쌓이는 방식.

배경: 기존 테스트용 알람명과 사용자매뉴얼(다른 업체 자료)의 알람명이 서로 달라서,
      "조치방법" 질문 시 매뉴얼에서 매칭되는 내용을 못 찾는 경우가 잦았음.
      실제 업로드하신 알람 데이터(2420M011)에서 확인된 5종 알람명을 그대로 써서
      데이터와 매뉴얼이 서로 맞아떨어지게 만든다.

실행:
    python seed_alarm_9to18_7days.py
    python seed_alarm_9to18_7days.py --dry-run
    python seed_alarm_9to18_7days.py --fac-code 2420M011 --days 7
"""

import os
import sys
import random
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

# ✅ 사용자매뉴얼(업로드된 업체 자료)과 실제로 매칭되는 알람명 —
#    업로드해주신 2420M011 실데이터에서 확인된 고유 알람명 5종
ALARM_NAMES = [
    "유조 과열 이상",
    "침탄1실 온도저하 이상",
    "입구배기 파이로트 실화 이상",
    "입구문 파이로트 실화 이상",
    "출구문 파이로트 실화 이상",
]

DAY_START_HOUR = 9   # 이 시각부터
DAY_END_HOUR   = 18  # 이 시각까지만 알람이 몰리게 함


def get_next_alarm_code(conn) -> int:
    """alarm_code가 AUTO_INCREMENT가 아니라서 직접 채번해야 함 — 지금 MAX값+1부터 시작"""
    row = conn.execute(text(
        "SELECT COALESCE(MAX(alarm_code), 0) + 1 AS next_val FROM ez_bot_mes.bot_prc_alarm"
    )).fetchone()
    return row.next_val


def seed_facility(conn, fac_code: str, days: int, dry_run: bool, next_alarm_code: int) -> int:
    now = datetime.now()
    total_inserted = 0

    for day_offset in range(days):
        day = (now - timedelta(days=day_offset)).date()
        day_start = datetime(day.year, day.month, day.day, DAY_START_HOUR, 0, 0)
        day_end   = datetime(day.year, day.month, day.day, DAY_END_HOUR, 0, 0)
        span_sec  = (day_end - day_start).total_seconds()

        day_count = 0
        for alarm_nm in ALARM_NAMES:
            # ✅ 하루에 알람 이름별로 3~8건씩 — "반복 알람" 기능(기본 3건 이상 기준)이
            #    자연스럽게 발동되도록 넉넉히 넣음
            reps = random.randint(3, 8)
            for _ in range(reps):
                alarm_dt = day_start + timedelta(seconds=random.uniform(0, max(span_sec, 1)))
                # 대부분 금방 해제 처리, 아주 가끔만(오늘 데이터에 한해서만) 미해제로 남김
                is_active = (day_offset == 0) and (random.random() < 0.1)
                clear_dt = None if is_active else alarm_dt + timedelta(minutes=random.randint(1, 30))

                if not dry_run:
                    conn.execute(text("""
                        INSERT INTO ez_bot_mes.bot_prc_alarm
                            (alarm_code, fac_code, alarm_dt, alarm_cd, alarm_nm, status, clear_dt, use_yn)
                        VALUES
                            (:code, :fac_code, :dt, :cd, :nm, :status, :clear, 'Y')
                    """), {
                        "code": next_alarm_code, "fac_code": fac_code, "dt": alarm_dt,
                        "cd": f"AL{random.randint(1000, 9999)}", "nm": alarm_nm,
                        "status": 'Y' if is_active else 'N', "clear": clear_dt
                    })
                    next_alarm_code += 1
                day_count += 1

        total_inserted += day_count
        print(f"    · {day}: {day_count}건 추가 ({DAY_START_HOUR}~{DAY_END_HOUR}시 사이 집중)")

    print(f"  [{fac_code}] 총 {total_inserted}건 추가 완료 (원본 데이터는 그대로 유지)\n")
    return next_alarm_code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="실제 반영 없이 계획만 확인")
    parser.add_argument("--fac-code", default="2420M011", help="대상 설비 (기본: 2420M011)")
    parser.add_argument("--days", type=int, default=7, help="며칠치를 만들지(오늘 포함, 기본 7일)")
    args = parser.parse_args()

    with engine.begin() as conn:
        print(f"현재 시각: {datetime.now()}")
        print(f"대상 설비: {args.fac_code} / 최근 {args.days}일 / {DAY_START_HOUR}시~{DAY_END_HOUR}시 집중\n")

        next_alarm_code = get_next_alarm_code(conn)
        seed_facility(conn, args.fac_code, args.days, args.dry_run, next_alarm_code)

    if args.dry_run:
        print("DRY-RUN 모드라 실제 반영은 하지 않았습니다.")
    else:
        print("🎉 완료! 원본 데이터는 그대로 있고, 09~18시 구간에 반복 알람이 추가됐어요.")


if __name__ == "__main__":
    main()
