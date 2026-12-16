"""
redistribute_all_days.py
=========================
daily_rollover.py가 매일 "어제→오늘" +1일 이동만 반복하면서, 원본에 있던
"같은 날짜 안에서 여러 로트가 거의 같은 시간대로 뭉쳐있는" 패턴을 그대로
매일 복사해온 문제를 한 번에 고치는 일회성 스크립트.

- 보관 중인 전체 기간(기본 최근 8일)을 대상으로 한다.
- 설비(fac_code) × 생산일(07:00 기준, daily_rollover.py와 동일 경계) 별로 그 날 로트를
  전부 모아서, 하루 폭 안에 자연스럽게 흩어서 재배치한다 (여러 로트가 겹쳐도 정상).
  ⚠️ 오늘(가장 최근 생산일)은 아직 안 지난 미래 시각으로 배치되지 않도록,
     "지금까지 지난 만큼"만 하루 폭으로 씀.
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


PRODUCTION_DAY_CUTOFF_HOUR = 7  # daily_rollover.py와 동일한 "생산일" 경계(07:00)


def get_distinct_dates(conn, fac_code):
    """오래된 날짜 → 최신 날짜 순으로 반환.
       ⚠️ 캘린더 자정이 아니라 "생산일"(07:00 기준) 단위로 그룹핑함 —
          work_strt에서 7시간을 미리 빼고 날짜를 뽑으면, 07:00 이전 시각은
          자동으로 "전날 생산일"로 잡힌다 (daily_rollover.py와 동일한 기준)."""
    rows = conn.execute(text("""
        SELECT DISTINCT DATE(DATE_SUB(work_strt, INTERVAL :cutoff HOUR)) AS d
        FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code AND use_yn = 'Y' AND work_strt IS NOT NULL
        ORDER BY d ASC
    """), {"fac_code": fac_code, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR}).fetchall()
    return [r.d for r in rows]


def get_alarm_name_pool(conn, fac_code):
    # ✅ 1순위 — 이 설비에 매핑된 folder_name(BCF1~12)으로 실제 알람 카탈로그
    #    (ez_scada.tb_alarm_tag)에서 진짜 알람명 전체를 가져옴 (훨씬 풍부하고 정확함)
    try:
        mapping = conn.execute(text("""
            SELECT src_fac_id FROM ez_bot_mes.bot_adm_mapping_fac
            WHERE fac_code = :fac_code AND src_db = 'ez_scada' AND use_yn = 'Y'
            LIMIT 1
        """), {"fac_code": fac_code}).fetchone()

        if mapping and mapping.src_fac_id:
            rows = conn.execute(text("""
                SELECT DISTINCT t.alarm_msg
                FROM ez_scada.tb_alarm_tag t
                JOIN ez_scada.tb_alarm_folder f ON t.folder_id = f.folder_id
                WHERE f.folder_name = :folder_name AND t.enabled = 1
            """), {"folder_name": mapping.src_fac_id}).fetchall()
            names = [r.alarm_msg for r in rows if r.alarm_msg]
            if names:
                return names
    except Exception as e:
        print(f"    ⚠️ 실제 알람 카탈로그 조회 실패({fac_code}), 기존 방식으로 대체: {e}")

    # ✅ 2순위(폴백) — 아직 매핑이 없으면, 지금 그 설비에 이미 저장된 알람 이름 재사용
    rows = conn.execute(text("""
        SELECT DISTINCT alarm_nm FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND alarm_nm IS NOT NULL AND use_yn = 'Y'
        LIMIT 30
    """), {"fac_code": fac_code}).fetchall()
    names = [r.alarm_nm for r in rows if r.alarm_nm]
    return names or ["설비 이상", "온도 이상", "비상정지"]


FIXED_ALARM_COUNTS = [10, 8, 4, 3, 1, 1, 1, 1, 1]  # 합계 30건, 9종류
# ✅ 이 중 3건 이상(10/8/4/3)인 게 4개 → check_repeated_alarm_manual 기본기준(3건)을
#    만족하는 "반복 알람"이 정확히 4종류 나오게 됨


def build_lot_alarm_flat_list(alarm_name_pool):
    """이 로트에 들어갈 알람을 정확히 이 분포로 만든다: 9종류, 합계 30건,
       그 중 4종류(10/8/4/3건)는 반복알람 기준(3건 이상)을 만족하고,
       나머지 5종류는 1건씩만 나와서 반복알람으로 안 잡힌다."""
    names = list(alarm_name_pool)
    random.shuffle(names)

    need = len(FIXED_ALARM_COUNTS)
    if len(names) >= need:
        chosen = names[:need]
    else:
        # 알람 이름 후보가 9개보다 적으면 부족한 만큼 반복해서라도 9개를 채움
        chosen = (names * ((need // max(len(names), 1)) + 1))[:need]

    flat = []
    for nm, cnt in zip(chosen, FIXED_ALARM_COUNTS):
        flat.extend([nm] * cnt)
    random.shuffle(flat)
    return flat


def redistribute_facility(conn, fac_code, now, dry_run, next_alarm_code):
    dates = get_distinct_dates(conn, fac_code)
    if not dates:
        print(f"  ⚠️ [{fac_code}] 데이터가 없어 건너뜁니다.")
        return next_alarm_code

    print(f"  [{fac_code}] 대상 날짜 {len(dates)}일: {dates[0]} ~ {dates[-1]}")

    alarm_name_pool = get_alarm_name_pool(conn, fac_code)
    print(f"  [{fac_code}] 알람이름 후보 {len(alarm_name_pool)}개")

    total_lots = 0
    total_alarms = 0
    total_temps = 0

    for date_idx, d in enumerate(dates):
        is_last_date = (date_idx == len(dates) - 1)  # 가장 최근 생산일인지

        # ✅ 생산일 d의 시작 = 그 날짜 07:00 (daily_rollover.py와 동일 기준)
        day_start = datetime(d.year, d.month, d.day, PRODUCTION_DAY_CUTOFF_HOUR, 0, 0)

        # ✅ 오늘(현재 진행 중인 생산일)이면, 아직 안 지난 미래 시각까지 써버리는 걸
        #    막기 위해 "지금까지 지난 만큼"만 하루 폭으로 씀 (실제로 확인된 버그 —
        #    23시로 배치된 "진행중" 알람이 아직 안 된 미래 시각이었던 문제)
        if is_last_date:
            day_span = min(timedelta(hours=24), now - day_start)
            day_span = max(day_span, timedelta(minutes=30))  # 생산일 시작 직후(07:05 등)여도 최소 폭 확보
        else:
            day_span = timedelta(hours=24)

        rows = conn.execute(text("""
            SELECT work_code, work_strt, work_end
            FROM ez_bot_mes.bot_prc_work
            WHERE fac_code = :fac_code AND use_yn = 'Y'
              AND DATE(DATE_SUB(work_strt, INTERVAL :cutoff HOUR)) = :d
            ORDER BY work_strt ASC
        """), {"fac_code": fac_code, "d": d, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR}).fetchall()

        n = len(rows)
        if n == 0:
            continue

        new_windows = []  # 이 날짜의 새 (start, end) 목록 — 알람 재배치용

        # ✅ "최근 로트 5개" 카드는 항상 work_strt DESC LIMIT 5라서, 그 날 로트가
        #    많을수록(예: 140건) 원래대로면 마지막 5건이 서로 몇 분 간격밖에 안 남아
        #    붙어보임. 그래서 마지막 TAIL_COUNT건만 하루 뒷부분을 등분해서 넓게
        #    떨어뜨리고, 나머지 대부분은 앞부분에 촘촘하게(겹쳐도 정상) 배치함.
        #    ⚠️ 고정 시각(19시 등) 대신 day_span 비율로 계산 — 오늘처럼 폭이
        #       24시간보다 짧을 수 있기 때문
        TAIL_COUNT = min(5, n)
        bulk_count = n - TAIL_COUNT
        BULK_FRACTION = 19 / 24  # 대부분은 하루 폭의 앞 79% 사이에 촘촘하게
        bulk_span = day_span * BULK_FRACTION

        # ① 대부분 — 하루 앞부분에 랜덤하게 촘촘히 배치
        for i in range(bulk_count):
            row = rows[i]
            if row.work_strt and row.work_end:
                duration = row.work_end - row.work_strt
            else:
                duration = timedelta(hours=4)
            duration = max(duration, timedelta(minutes=10))

            new_strt = day_start + bulk_span * random.uniform(0, 1)
            new_end = new_strt + duration
            new_windows.append((new_strt, new_end))

            if not dry_run:
                conn.execute(text("""
                    UPDATE ez_bot_mes.bot_prc_work
                    SET work_strt = :strt, work_end = :end
                    WHERE work_code = :work_code
                """), {"strt": new_strt, "end": new_end, "work_code": row.work_code})

        # ② 마지막 TAIL_COUNT건 — 하루 뒷부분(bulk_span~day_span)을 등분해서 하나씩 넓게 배정
        tail_start = day_start + bulk_span
        tail_span = day_span - bulk_span
        seg_len = tail_span / TAIL_COUNT

        for k in range(TAIL_COUNT):
            idx = bulk_count + k
            row = rows[idx]
            seg_start = tail_start + seg_len * k

            if row.work_strt and row.work_end:
                duration = row.work_end - row.work_strt
            else:
                duration = timedelta(hours=4)
            # 세그먼트보다 로트 길이가 길면 세그먼트에 맞춰 줄여서 다음 세그먼트와 안 겹치게 함
            usable = min(max(duration, timedelta(minutes=10)), seg_len * 0.85)
            new_strt = seg_start + (seg_len - usable) * random.uniform(0.0, 0.3)

            is_very_last = is_last_date and (idx == n - 1)  # 전체 설비 통틀어 가장 최근 로트
            new_end = None if is_very_last else (new_strt + usable)
            new_windows.append((new_strt, new_end or now))

            if not dry_run:
                conn.execute(text("""
                    UPDATE ez_bot_mes.bot_prc_work
                    SET work_strt = :strt, work_end = :end
                    WHERE work_code = :work_code
                """), {"strt": new_strt, "end": new_end, "work_code": row.work_code})

        total_lots += n

        # ── 이 날짜의 알람은 완전히 새로 생성한다 (로트마다 정확히 이 분포로) ──
        #    ⚠️ 기존에 있던 이 날짜 알람은 지우고 새로 채움 (로트 수가 많으면
        #       예전 알람 총량이 로트 수보다 적어서 로트당 몇 건 안 나오는 문제가 있었음)
        if not dry_run:
            conn.execute(text("""
                DELETE FROM ez_bot_mes.bot_prc_alarm
                WHERE fac_code = :fac_code AND use_yn = 'Y'
                  AND DATE(DATE_SUB(alarm_dt, INTERVAL :cutoff HOUR)) = :d
            """), {"fac_code": fac_code, "d": d, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR})

        day_alarm_count = 0
        for lot_idx, (win_start, win_end) in enumerate(new_windows):
            # ✅ "진행중"인 로트(전체 설비 통틀어 딱 1개, 그 날짜의 마지막 로트)에서만
            #    미해제 알람이 나올 수 있게 함. 완료된(며칠 지난) 로트는 실제로는 그 사이에
            #    다 해제됐을 거라, 전부 해제 처리해야 "발생중 알람"이 로트 수만큼 누적되는
            #    문제(실제로 확인됨 — 986건까지 불어남)가 안 생김.
            is_progress_lot = is_last_date and (lot_idx == len(new_windows) - 1)

            flat_names = build_lot_alarm_flat_list(alarm_name_pool)
            span = max((win_end - win_start).total_seconds(), 1)

            for nm in flat_names:
                alarm_dt = win_start + timedelta(seconds=random.uniform(0, span * 0.9))
                is_active = is_progress_lot and (random.random() < 0.15)
                clear_dt = None if is_active else alarm_dt + timedelta(minutes=random.randint(1, 30))

                if not dry_run:
                    conn.execute(text("""
                        INSERT INTO ez_bot_mes.bot_prc_alarm
                            (alarm_code, fac_code, alarm_dt, alarm_cd, alarm_nm, status, clear_dt, use_yn)
                        VALUES
                            (:code, :fac_code, :dt, :cd, :nm, :status, :clear, 'Y')
                    """), {
                        "code": next_alarm_code, "fac_code": fac_code, "dt": alarm_dt,
                        "cd": f"AL{random.randint(1000, 9999)}", "nm": nm,
                        "status": 'Y' if is_active else 'N', "clear": clear_dt
                    })
                    next_alarm_code += 1
                day_alarm_count += 1

        total_alarms += day_alarm_count

        # ── 이 날짜의 온도이력도 로트 시간대 안으로 재배치 (트렌드 순서는 그대로 유지) ──
        #    ⚠️ 로트 시간을 옮겼는데 온도이력은 그대로 두면, 새 로트 구간 안에 온도 데이터가
        #       하나도 없어서 챗봇 답변에 온도 트렌드 차트가 안 나오는 문제가 있었음(실제 확인됨).
        temp_rows = conn.execute(text("""
            SELECT temp_code, measured_dt
            FROM ez_bot_mes.bot_prc_temp
            WHERE fac_code = :fac_code AND use_yn = 'Y'
              AND DATE(DATE_SUB(measured_dt, INTERVAL :cutoff HOUR)) = :d
            ORDER BY measured_dt ASC
        """), {"fac_code": fac_code, "d": d, "cutoff": PRODUCTION_DAY_CUTOFF_HOUR}).fetchall()

        day_temp_count = 0
        if temp_rows:
            num_lots_t = len(new_windows)
            base_t, extra_t = divmod(len(temp_rows), num_lots_t)
            idx = 0
            for lot_idx, (win_start, win_end) in enumerate(new_windows):
                cnt = base_t + (1 if lot_idx < extra_t else 0)
                if cnt <= 0:
                    continue
                span = max((win_end - win_start).total_seconds(), 1)
                for k in range(cnt):
                    if idx >= len(temp_rows):
                        break
                    trow = temp_rows[idx]
                    # ✅ 원래 순서(측정값 트렌드)를 그대로 유지한 채, 로트 구간 안에서
                    #    시간 순서대로 고르게 재배치 — 값(temp_val_*)은 안 건드리고 시각만 이동
                    frac = (k + 0.5) / cnt
                    new_measured_dt = win_start + timedelta(seconds=span * frac)
                    if not dry_run:
                        conn.execute(text("""
                            UPDATE ez_bot_mes.bot_prc_temp
                            SET measured_dt = :dt
                            WHERE temp_code = :code
                        """), {"dt": new_measured_dt, "code": trow.temp_code})
                    idx += 1
                    day_temp_count += 1

        total_temps += day_temp_count
        print(f"    · {d}: 로트 {n}건 재배치, 알람 {day_alarm_count}건 새로 생성, "
              f"온도이력 {day_temp_count}건 재배치 "
              f"(로트당 30건, 9종류·반복 4종류)"
              + (" (진행중 1건 포함)" if is_last_date else ""))

    print(f"  [{fac_code}] 총 로트 {total_lots}건 / 알람 {total_alarms}건 / 온도이력 {total_temps}건 처리 완료\n")
    return next_alarm_code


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

        next_alarm_code = conn.execute(text(
            "SELECT COALESCE(MAX(alarm_code), 0) + 1 AS next_val FROM ez_bot_mes.bot_prc_alarm"
        )).fetchone().next_val

        for fac_code in fac_codes:
            result = redistribute_facility(conn, fac_code, now, args.dry_run, next_alarm_code)
            if result is not None:
                next_alarm_code = result

    if args.dry_run:
        print("DRY-RUN 모드라 실제 반영은 하지 않았습니다.")
    else:
        print("🎉 완료! daily_rollover.py도 지터 적용된 버전으로 교체하는 것 잊지 마세요 "
              "(안 그러면 내일 또 지금 재배치한 걸 그대로 복사만 하고 안 흔들려요).")


if __name__ == "__main__":
    main()