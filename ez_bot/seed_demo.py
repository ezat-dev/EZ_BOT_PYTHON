"""
seed_demo.py
=============
1호기(2420M001)/6호기(2420M011) 시연용 데이터 생성 — redistribute_all_days.py와
동일한 방식/컨벤션 사용 (생산일 07:00 경계, 파이썬에서 채번 카운터를 들고
순차 INSERT — SQL 중복키/자기참조 서브쿼리 문제를 원천적으로 피함)

구성 (두 설비 동일):
- 로트 6건: "오늘"(생산일 07:00~지금) 안에 분산, 각 4~6시간, 마지막 1건만 진행중
  ⚠️ 로트 길이가 하루 폭보다 길 수 있어서 서로 겹칠 수 있음 — 정상(여러 로트가
     동시에 진행중인 것처럼 보이는 것도 실제와 같음)
- 온도: 1분 간격, 설비별로 실제 매핑된 컬럼 전체(1호기 7개/6호기 16개)를 채움
- 알람: 로트마다 정확히 20건씩, 아래 비율로
    유조 과열 이상            : 5건
    침탄1실 온도 저하          : 6건
    침탄2실 온도 저하          : 7건
    입구배기 파이로트 실화이상   : 2건

실행:
    python seed_demo.py                       # 1호기, 6호기 둘 다
    python seed_demo.py --fac-code 2420M001   # 1호기만
    python seed_demo.py --dry-run             # 실제 반영 없이 미리보기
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

DEFAULT_FAC_CODES = ["2420M001", "2420M011"]  # 1호기, 6호기 — 둘 다 동일한 알람구성으로
PRODUCTION_DAY_CUTOFF_HOUR = 7  # redistribute_all_days.py와 동일한 "생산일" 경계(07:00)

LOT_COUNT = 6
LOT_DURATION_HOURS = (4.0, 6.0)  # 로트당 작업시간 범위(시간)

# ✅ 알람 구성 — 로트마다 정확히 이 건수로 (합계 20건, 두 설비 동일)
ALARM_COUNTS_PER_LOT = {
    "유조 과열 이상": 5,
    "침탄1실 온도 저하": 6,
    "침탄2실 온도 저하": 7,
    "입구배기 파이로트 실화이상": 2,
}

# ✅ 설비별 실제 매핑된 온도 컬럼(bot_adm_mapping_fac 기준) — (컬럼명, 기준값, 변동폭, 알람연동키)
#    알람연동키가 있으면, 그 알람이 발생한 시각 근처에 이 컬럼값이 튀도록 연출함
TEMP_COLUMNS = {
    "2420M001": [
        # (temp_val_NNN, base, variance, alarm_link)
        ("temp_val_001", 850, 5, "유조 과열 이상"),        # BCF_1_CT_PV
        ("temp_val_002", 900, 5, "침탄1실 온도 저하"),      # BCF_1_UJ_PV
        ("temp_val_003", 900, 5, "침탄2실 온도 저하"),      # BCF_1_CP_PV
        ("temp_val_004", 860, 3, None),                    # BCF_1_CT_SP
        ("temp_val_005", 905, 3, None),                    # BCF_1_UJ_SP
        ("temp_val_006", 905, 3, None),                    # BCF_1_CP_SP
        ("temp_val_007", 20,  3, None),                    # BCF_1_C3H8 (가스유량 — 다른 스케일)
    ],
    "2420M011": [
        ("temp_val_001", 850, 5, None),                    # BCF_6_AIR_PV
        ("temp_val_002", 900, 5, None),                    # BCF_6_GAS_PV
        ("temp_val_003", 900, 5, "침탄1실 온도 저하"),      # BCF_6_CT1_PV
        ("temp_val_004", 895, 5, "침탄2실 온도 저하"),      # BCF_6_CT2_PV
        ("temp_val_005", 870, 5, "유조 과열 이상"),        # BCF_6_QT_PV
        ("temp_val_006", 900, 5, None),                    # BCF_6_CP_PV
        ("temp_val_007", 890, 5, None),                    # BCF_6_CT_CP_PV
        ("temp_val_008", 855, 3, None),                    # BCF_6_AIR_SP
        ("temp_val_009", 905, 3, None),                    # BCF_6_GAS_SP
        ("temp_val_010", 905, 3, None),                    # BCF_6_CT1_SP
        ("temp_val_011", 900, 3, None),                    # BCF_6_CT2_SP
        ("temp_val_012", 875, 3, None),                    # BCF_6_QT_SP
        ("temp_val_013", 905, 3, None),                    # BCF_6_CP_SP
        ("temp_val_014", 895, 3, None),                    # BCF_6_CT_CP_SP
        ("temp_val_015", 20,  3, None),                    # BCF_6_GAS_C3H8
        ("temp_val_016", 20,  3, None),                    # BCF_6_CT_C3H8
    ],
}


_unique_id_counter = int(time.time())  # 유닉스타임스탬프(초) 시작점 — MAX()쿼리에 의존 안 함

def next_unique_id():
    """work_code/alarm_code/temp_code 채번용 — 이 값이면 기존 어떤 데이터와도 안 겹침
       (현재시각 기준 밀리초라 과거에 쌓인 값보다 항상 큼). MAX+1 방식이 원인 불명 채번
       충돌을 계속 일으켜서, 아예 MAX 쿼리에 의존하지 않는 이 방식으로 교체함."""
    global _unique_id_counter
    _unique_id_counter += 1
    return _unique_id_counter


def insert_with_code_retry(conn, code_query, code_params, insert_sql, insert_params_fn, max_retries=10):
    """호환을 위해 이름은 유지하되, 이제 MAX 쿼리 대신 타임스탬프 채번을 씀.
       (code_query/code_params는 더 이상 사용하지 않음 — 시그니처만 유지)"""
    for attempt in range(max_retries):
        next_val = next_unique_id()
        try:
            conn.execute(text(insert_sql), insert_params_fn(next_val))
            return next_val
        except IntegrityError:
            continue
    raise RuntimeError(f"채번 재시도 {max_retries}회 초과 — insert_sql: {insert_sql[:60]}...")


def get_prod_code(conn, fac_code):
    """이 설비에 이미 있던(과거) 로트에서 실제 존재하는 prod_code를 재사용 —
       없으면 bot_mst_product에서 아무거나 하나 가져옴 (임의 코드로 새로 안 만듦)."""
    row = conn.execute(text("""
        SELECT prod_code FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code AND prod_code IS NOT NULL
        ORDER BY work_strt DESC LIMIT 1
    """), {"fac_code": fac_code}).fetchone()
    if row and row.prod_code:
        return row.prod_code

    row = conn.execute(text("SELECT prod_code FROM ez_bot_mes.bot_mst_product LIMIT 1")).fetchone()
    if row and row.prod_code:
        return row.prod_code

    print(f"  ⚠️ [{fac_code}] 참고할 prod_code를 못 찾았습니다 — 'YCOA-DEMO'로 진행합니다"
          f"(실제 제품코드로 나중에 바꿔주세요).")
    return "YCOA-DEMO"


def build_alarm_flat_list():
    """로트 1개에 들어갈 알람 20건 (정확한 비율, 순서만 섞음)"""
    flat = []
    for nm, cnt in ALARM_COUNTS_PER_LOT.items():
        flat.extend([nm] * cnt)
    random.shuffle(flat)
    return flat


def seed_facility(conn, fac_code, now, dry_run):
    print(f"\n=== [{fac_code}] 시작 ===")

    # ✅ "생산일"(07:00 기준) — 지금이 07:00 이전이면 어제가 아직 오늘 생산일임
    if now.hour < PRODUCTION_DAY_CUTOFF_HOUR:
        day_start = datetime(now.year, now.month, now.day, PRODUCTION_DAY_CUTOFF_HOUR, 0, 0) - timedelta(days=1)
    else:
        day_start = datetime(now.year, now.month, now.day, PRODUCTION_DAY_CUTOFF_HOUR, 0, 0)

    day_span = max(now - day_start, timedelta(minutes=30))
    print(f"  생산일 시작(07:00 기준): {day_start} / 폭: {day_span}")

    prod_code = get_prod_code(conn, fac_code)
    print(f"  사용할 prod_code: {prod_code}")

    # ── 1) 오늘(이 생산일) 기존 데이터 정리 ──
    d = day_start.date()
    if not dry_run:
        conn.execute(text("""
            DELETE FROM bot_prc_work WHERE fac_code = :fac_code AND use_yn = 'Y'
              AND DATE(DATE_SUB(work_strt, INTERVAL :cutoff HOUR)) = :d
        """), {"fac_code": fac_code, "d": d, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR})
        conn.execute(text("""
            DELETE FROM bot_prc_alarm WHERE fac_code = :fac_code AND use_yn = 'Y'
              AND DATE(DATE_SUB(alarm_dt, INTERVAL :cutoff HOUR)) = :d
        """), {"fac_code": fac_code, "d": d, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR})
        conn.execute(text("""
            DELETE FROM bot_prc_temp WHERE fac_code = :fac_code AND use_yn = 'Y'
              AND DATE(DATE_SUB(measured_dt, INTERVAL :cutoff HOUR)) = :d
        """), {"fac_code": fac_code, "d": d, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR})
        print("  기존 오늘 데이터 삭제 완료")

    # ── 2) 로트 6건 — 시작시각은 하루 폭 안에 고르게, 길이는 4~6시간(겹쳐도 정상) ──
    lot_windows = []
    for i in range(LOT_COUNT):
        # 시작시각: 하루 폭을 LOT_COUNT등분한 지점 근처(약간의 지터 포함)
        new_strt = day_start + day_span * (i / LOT_COUNT) + timedelta(minutes=random.uniform(0, 20))
        duration = timedelta(hours=random.uniform(*LOT_DURATION_HOURS))
        is_last = (i == LOT_COUNT - 1)
        new_end = None if is_last else new_strt + duration
        lot_windows.append((new_strt, new_end or now))

        lot_no = f"{new_strt.strftime('%Y%m%d')}{i+1:03d}"
        if not dry_run:
            insert_with_code_retry(
                conn,
                "SELECT COALESCE(MAX(work_code), 0) + 1 AS next_val FROM ez_bot_mes.bot_prc_work", {},
                """
                INSERT INTO bot_prc_work
                    (work_code, fac_code, lot_no, prod_code, work_strt, work_end,
                     work_amnt, work_danw, work_jung, work_okng, ptrn_code, use_yn, created_at)
                VALUES
                    (:code, :fac_code, :lot_no, :prod_code, :strt, :end,
                     100, 'kg', 100, 'OK', NULL, 'Y', NOW())
                """,
                lambda code: {
                    "code": code, "fac_code": fac_code, "lot_no": lot_no, "prod_code": prod_code,
                    "strt": new_strt, "end": (None if is_last else new_end)
                }
            )
        print(f"    로트{i+1}: {lot_no} {new_strt} ~ {'진행중' if is_last else new_end}")

    # ── 3) 알람 — 로트마다 20건씩 각자의 시간대 안에 배치 ──
    alarm_count = 0
    all_alarm_events = []  # (alarm_dt, alarm_nm) — 온도 스파이크 연출용으로 재사용
    for lot_idx, (win_start, win_end) in enumerate(lot_windows):
        is_progress_lot = (lot_idx == LOT_COUNT - 1)
        flat_alarms = build_alarm_flat_list()
        span = max((win_end - win_start).total_seconds(), 1)

        for nm in flat_alarms:
            alarm_dt = win_start + timedelta(seconds=random.uniform(0, span * 0.95))
            is_active = is_progress_lot and (random.random() < 0.1)
            clear_dt = None if is_active else alarm_dt + timedelta(minutes=random.randint(1, 20))

            if not dry_run:
                insert_with_code_retry(
                    conn,
                    "SELECT COALESCE(MAX(alarm_code), 0) + 1 AS next_val FROM ez_bot_mes.bot_prc_alarm", {},
                    """
                    INSERT INTO bot_prc_alarm
                        (alarm_code, fac_code, alarm_dt, alarm_cd, alarm_nm, status, clear_dt, use_yn, created_at)
                    VALUES
                        (:code, :fac_code, :dt, :cd, :nm, :status, :clear, 'Y', NOW())
                    """,
                    lambda code, dt=alarm_dt, nm=nm, active=is_active, clear=clear_dt: {
                        "code": code, "fac_code": fac_code, "dt": dt,
                        "cd": f"AL{random.randint(1000, 9999)}", "nm": nm,
                        "status": 'Y' if active else 'N', "clear": clear
                    }
                )
            alarm_count += 1
            all_alarm_events.append((alarm_dt, nm))
    print(f"  알람 {alarm_count}건 생성 완료 (로트당 {sum(ALARM_COUNTS_PER_LOT.values())}건 × {LOT_COUNT}개 로트, "
          f"{dict(ALARM_COUNTS_PER_LOT)})")

    # ── 4) 온도 — 1분 간격, 이 설비에 실제 매핑된 컬럼 전체를 채움 ──
    temp_columns = TEMP_COLUMNS.get(fac_code)
    if not temp_columns:
        print(f"  ⚠️ [{fac_code}] TEMP_COLUMNS에 정의가 없어 온도는 건너뜁니다.")
        temp_count = 0
    else:
        col_names = [c[0] for c in temp_columns]
        insert_cols = ", ".join(col_names)
        insert_vals = ", ".join(f":{c}" for c in col_names)

        temp_count = 0
        cur = day_start
        while cur <= now:
            params = {"code": next_unique_id(), "fac_code": fac_code, "dt": cur}
            for col_name, base, variance, alarm_link in temp_columns:
                val = base + random.uniform(-variance, variance)
                if alarm_link:
                    for a_dt, a_nm in all_alarm_events:
                        if a_nm == alarm_link and abs((cur - a_dt).total_seconds()) <= 900:
                            val += 40 if "과열" in alarm_link else -40
                            break
                params[col_name] = round(val, 1)

            if not dry_run:
                conn.execute(text(f"""
                    INSERT INTO bot_prc_temp
                        (temp_code, fac_code, measured_dt, {insert_cols}, use_yn, created_at)
                    VALUES
                        (:code, :fac_code, :dt, {insert_vals}, 'Y', NOW())
                """), params)
            temp_count += 1
            cur += timedelta(minutes=1)
        print(f"  온도 {temp_count}건 생성 완료 (1분 간격, 컬럼 {len(temp_columns)}개: {', '.join(col_names)})")

    print(f"=== [{fac_code}] 완료 — 로트 {LOT_COUNT}건 / 알람 {alarm_count}건 / 온도 {temp_count}건 ===")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--fac-code", default=None, help="지정하지 않으면 1호기/6호기 둘 다 생성")
    args = parser.parse_args()

    fac_codes = [args.fac_code] if args.fac_code else DEFAULT_FAC_CODES
    now = datetime.now()
    print(f"현재 시각: {now}")
    print(f"대상 설비: {fac_codes}")

    # ✅ 설비마다 별도 트랜잭션 — 한 설비에서 에러가 나도 이미 성공한 다른 설비의
    #    커밋된 데이터까지 같이 롤백되지 않게 함 (실제로 이 문제로 채번이 꼬였음)
    ok_facs, fail_facs = [], []
    for fac_code in fac_codes:
        try:
            with engine.begin() as conn:
                seed_facility(conn, fac_code, now, args.dry_run)
            ok_facs.append(fac_code)
        except Exception as e:
            print(f"  ❌ [{fac_code}] 실패 — 이 설비만 롤백되고 다른 설비는 영향 없음: {e}")
            fail_facs.append(fac_code)

    if args.dry_run:
        print("\nDRY-RUN 모드라 실제 반영은 하지 않았습니다.")
    else:
        print(f"\n🎉 완료! 성공: {ok_facs}" + (f" / 실패: {fail_facs}" if fail_facs else ""))


if __name__ == "__main__":
    main()