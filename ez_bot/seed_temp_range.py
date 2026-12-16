"""
seed_temp_range.py
====================
1호기(2420M001)/6호기(2420M011)의 9/11~9/13 온도 데이터를 채운다.
로트/알람은 이미 그 날짜에 있는데 온도만 비어있는 경우를 채우기 위함.

- 각 날짜(생산일 07:00 기준)에 실제 존재하는 로트(work) 시간대를 조회해서,
  그 시간대 "안에서만" 1분 간격으로 온도를 채운다 (로트 밖 시간대는 안 채움 —
  실제로도 로트가 없는 시간엔 온도 데이터가 없는 게 자연스러움).
- 로트가 그 날짜에 하나도 없으면 건너뛴다(그 날은 채울 데이터가 없다는 뜻).
- 설비별로 실제 매핑된 온도 컬럼 전체(1호기 7개/6호기 16개)를 채운다.
- 이미 그 날짜에 온도 데이터가 있으면 지우고 새로 채운다(중복 방지).

실행:
    python seed_temp_range.py
    python seed_temp_range.py --dry-run
"""

import os
import sys
import time
import random
import argparse
from datetime import datetime, timedelta

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    print("❌ .env 에서 DATABASE_URL 을 찾을 수 없습니다.")
    sys.exit(1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)

PRODUCTION_DAY_CUTOFF_HOUR = 7
FAC_CODES = ["2420M001", "2420M011"]
TARGET_DATES = [datetime(2026, 9, 11).date(), datetime(2026, 9, 12).date(), datetime(2026, 9, 13).date()]

# ✅ seed_demo.py와 동일한 설비별 온도 컬럼 구성 (bot_adm_mapping_fac 기준)
TEMP_COLUMNS = {
    "2420M001": [
        ("temp_val_001", 850, 5),
        ("temp_val_002", 900, 5),
        ("temp_val_003", 900, 5),
        ("temp_val_004", 860, 3),
        ("temp_val_005", 905, 3),
        ("temp_val_006", 905, 3),
        ("temp_val_007", 20,  3),
    ],
    "2420M011": [
        ("temp_val_001", 850, 5),
        ("temp_val_002", 900, 5),
        ("temp_val_003", 900, 5),
        ("temp_val_004", 895, 5),
        ("temp_val_005", 870, 5),
        ("temp_val_006", 900, 5),
        ("temp_val_007", 890, 5),
        ("temp_val_008", 855, 3),
        ("temp_val_009", 905, 3),
        ("temp_val_010", 905, 3),
        ("temp_val_011", 900, 3),
        ("temp_val_012", 875, 3),
        ("temp_val_013", 905, 3),
        ("temp_val_014", 895, 3),
        ("temp_val_015", 20,  3),
        ("temp_val_016", 20,  3),
    ],
}

_unique_id_counter = int(time.time())  # ✅ MAX()쿼리 신뢰성 문제로 타임스탬프 기반 채번 사용


def next_unique_id():
    global _unique_id_counter
    _unique_id_counter += 1
    return _unique_id_counter


def insert_with_retry(conn, insert_sql, params_fn, max_retries=10):
    for _ in range(max_retries):
        code = next_unique_id()
        try:
            conn.execute(text(insert_sql), params_fn(code))
            return code
        except IntegrityError:
            continue
    raise RuntimeError("채번 재시도 초과")


def seed_facility_date(conn, fac_code, d, dry_run):
    day_start = datetime(d.year, d.month, d.day, PRODUCTION_DAY_CUTOFF_HOUR, 0, 0)
    day_end = day_start + timedelta(days=1)

    # 그 생산일의 실제 로트(work) 시간대 조회
    rows = conn.execute(text("""
        SELECT work_strt, work_end FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code AND use_yn = 'Y'
          AND work_strt >= :start AND work_strt < :end
        ORDER BY work_strt ASC
    """), {"fac_code": fac_code, "start": day_start, "end": day_end}).fetchall()

    if not rows:
        print(f"    [{fac_code}] {d}: 로트가 없어 건너뜁니다.")
        return 0

    windows = [(r.work_strt, r.work_end or day_end) for r in rows]

    # 기존 이 날짜의 온도 데이터 정리
    if not dry_run:
        conn.execute(text("""
            DELETE FROM ez_bot_mes.bot_prc_temp WHERE fac_code = :fac_code AND use_yn = 'Y'
              AND measured_dt >= :start AND measured_dt < :end
        """), {"fac_code": fac_code, "start": day_start, "end": day_end})

    temp_columns = TEMP_COLUMNS[fac_code]
    col_names = [c[0] for c in temp_columns]
    insert_cols = ", ".join(col_names)
    insert_vals = ", ".join(f":{c}" for c in col_names)
    insert_sql = f"""
        INSERT INTO bot_prc_temp
            (temp_code, fac_code, measured_dt, {insert_cols}, use_yn, created_at)
        VALUES
            (:code, :fac_code, :dt, {insert_vals}, 'Y', NOW())
    """

    count = 0
    for win_start, win_end in windows:
        cur = win_start
        while cur <= win_end:
            def make_params(code, cur=cur):
                params = {"code": code, "fac_code": fac_code, "dt": cur}
                for col_name, base, variance in temp_columns:
                    params[col_name] = round(base + random.uniform(-variance, variance), 1)
                return params

            if not dry_run:
                insert_with_retry(conn, insert_sql, make_params)
            count += 1
            cur += timedelta(minutes=1)

    print(f"    [{fac_code}] {d}: 로트 {len(windows)}건 시간대 안에 온도 {count}건 생성 "
          f"(컬럼 {len(temp_columns)}개)")
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print(f"대상 설비: {FAC_CODES}")
    print(f"대상 날짜: {TARGET_DATES}")

    for fac_code in FAC_CODES:
        print(f"\n=== [{fac_code}] ===")
        try:
            with engine.begin() as conn:
                total = 0
                for d in TARGET_DATES:
                    total += seed_facility_date(conn, fac_code, d, args.dry_run)
                print(f"  [{fac_code}] 총 온도 {total}건")
        except Exception as e:
            print(f"  ❌ [{fac_code}] 실패: {e}")

    if args.dry_run:
        print("\nDRY-RUN 모드라 실제 반영은 하지 않았습니다.")
    else:
        print("\n🎉 완료!")


if __name__ == "__main__":
    main()
