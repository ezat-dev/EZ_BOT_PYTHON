"""
daily_rollover.py
==================
매일 07:00에 Windows 작업 스케줄러로 자동 실행되는 스크립트.

생산일 기준(07:00)으로:
  1. "어제 생산일"(어제 07:00 ~ 오늘 07:00) 데이터를 그대로 복제해서
     +1일 밀어 "오늘 생산일" 데이터로 새로 INSERT 한다.
     (work / temp / alarm 전부, 전체 설비 fac_code 대상)
  2. "오늘 생산일 기준 7일 이전" 데이터는 삭제한다. (롤링 7일 윈도우 유지)

전제:
  - shift_historical_data.py 를 최초 1회 실행해서 "가장 최근 데이터 = 지금"으로
    맞춰둔 상태여야 한다. 그래야 매일 이어붙일 "어제 데이터"가 존재한다.
  - PK 컬럼(work_code/temp_code/alarm_code)은 AUTO_INCREMENT가 아니라서
    새로 채번해서 넣는다 (UUID 기반, 다른 채번 규칙과 충돌 안 나도록).

실행 로그는 stdout으로 출력되며, Windows 작업 스케줄러에서
로그 파일로 리다이렉트해서 남기는 걸 권장한다 (아래 설명 참고).
"""

import os
import re
import sys
import uuid
import random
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

PRODUCTION_DAY_CUTOFF_HOUR = 7   # 생산일 경계 (07:00)
RETENTION_DAYS = 7               # 이 일수보다 오래된 데이터는 삭제

# 2026-12-07 — 샘플 MES(101) 설비는 수집기·시간별 작업(tools/sample_mes)이 채우고 90일 보관(DATA_RETENTION_DAYS)한다.
#   여기서 +1일 복제하면 미래 시각·같은 분 중복 온도가 생겨 온도 추이 선이 표 밖으로 나갔다 → 복제·7일 정리 모두 제외.
SKIP_FACS = ("BATCH-01", "MESH-01", "CONT-01")

# 2026-12-16 — alarm_code 90억 이상은 예약 번호대 (샘플 MES 원천 91~93억, 발생달력 이력 95억+실행 id).
#   예전엔 MAX+1 로 채번해서 복제 행이 95억대로 넘어가 달력 이력 번호를 먼저 차지했다 → 이 아래에서만 채번.
ALARM_CODE_RESERVED_FROM = 9_000_000_000

LOT_DATE_PATTERNS = [
    (re.compile(r"^(\d{8})"), "%Y%m%d"),
    (re.compile(r"^(\d{6})"), "%y%m%d"),
]


def shift_lot_no(lot_no, days: int = 1):
    """lot_no 앞부분이 날짜형식이면 +days 만큼 밀어서 새 lot_no를 만든다.
       ⚠️ work_code에도 이 함수가 그대로 호출되는데, work_code가 숫자(정수) 타입이면
          re.match()가 문자열이 아닌 값을 받아 TypeError로 스크립트 전체가 죽는
          문제가 있었음(실제로 확인됨). 문자열로 변환 후 처리하도록 방어."""
    if lot_no is None or lot_no == "":
        return lot_no
    lot_no = str(lot_no)  # ✅ 숫자 등 문자열이 아닌 값이 들어와도 안전하게 처리
    for pat, fmt in LOT_DATE_PATTERNS:
        m = pat.match(lot_no)
        if not m:
            continue
        raw = m.group(1)
        try:
            d = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        new_raw = (d + timedelta(days=days)).strftime(fmt)
        return new_raw + lot_no[len(raw):]
    return lot_no


def new_code(prefix: str) -> str:
    """AUTO_INCREMENT가 아닌 _code 컬럼용 - 충돌 걱정 없는 고유 코드 생성"""
    return f"{prefix}{uuid.uuid4().hex[:16].upper()}"


def get_production_day_bounds(now: datetime):
    """지금 시각 기준 '오늘 생산일'의 [시작, 끝) 경계를 반환.
       07:00 이전에 실행되면 아직 전날 생산일이 안 끝난 것으로 보고 하루 당긴다."""
    today_cutoff = now.replace(hour=PRODUCTION_DAY_CUTOFF_HOUR, minute=0, second=0, microsecond=0)
    if now < today_cutoff:
        today_cutoff -= timedelta(days=1)
    return today_cutoff  # 이 시각이 "오늘 생산일의 시작"


def rollover(force: bool = False, dry_run: bool = False):
    now = datetime.now()
    today_start = get_production_day_bounds(now)     # 오늘 생산일 시작 (예: 오늘 07:00)
    yesterday_start = today_start - timedelta(days=1)  # 어제 생산일 시작
    yesterday_end = today_start                        # 어제 생산일 끝 = 오늘 생산일 시작

    print(f"[{now}] 롤오버 시작" + (" (DRY-RUN)" if dry_run else ""))
    print(f"  복제 대상(어제 생산일): {yesterday_start} ~ {yesterday_end}")
    print(f"  생성될 날짜(오늘 생산일): {today_start} ~")

    # ✅ dry_run이면 실제로 전부 실행은 하되(진짜와 동일하게 검증하기 위해),
    #    마지막에 commit 대신 rollback해서 DB에는 아무 것도 안 남게 함.
    #    engine.begin()은 성공 시 자동 commit이라 dry-run에 못 씀 —
    #    직접 connect() + 수동 트랜잭션으로 제어.
    conn_ctx = engine.connect()
    conn = conn_ctx.__enter__()
    trans = conn.begin()
    try:
        # ✅ 오늘 생산일 데이터가 이미 있으면 "복제" 단계만 건너뜀 (중복 쌓이는 걸 막기 위해).
        #    ⚠️ 알람 보정/7일 정리는 복제와 무관하게 매번 실행돼야 해서 여기서 return하지 않음
        existing_today = conn.execute(text("""
            SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_prc_work WHERE work_strt >= :today_start AND fac_code NOT IN :skip_facs
        """), {"today_start": today_start, "skip_facs": SKIP_FACS}).fetchone().cnt

        skip_duplication = existing_today > 0 and not force
        if skip_duplication:
            print(f"⚠️  오늘 생산일({today_start} 이후) 데이터가 이미 {existing_today}건 있습니다.")
            print("    복제(work/temp/alarm)는 건너뛰고, 알람 보정/정리만 진행합니다.")
            print("    복제까지 다시 하려면: python daily_rollover.py --force")

        if not skip_duplication:
            # ── 1) bot_prc_work 복제 ──────────────────────────
            work_rows = conn.execute(text("""
                SELECT * FROM ez_bot_mes.bot_prc_work
                WHERE work_strt >= :start AND work_strt < :end
                  AND use_yn = 'Y' AND fac_code NOT IN :skip_facs
            """), {"start": yesterday_start, "end": yesterday_end, "skip_facs": SKIP_FACS}).mappings().all()

            old_to_new_work_code = {}
            new_windows_by_fac = defaultdict(list)  # ✅ 오늘 새로 생긴 작업시간대 — 알람 재배치용으로 수집
            inserted_work = 0
            for row in work_rows:
                new_work_code = shift_lot_no(row["work_code"], days=1)
                if new_work_code == row["work_code"] or new_work_code == str(row["work_code"]):
                    # work_code에 날짜 패턴이 없는 경우(숫자 채번 등) 대비 폴백
                    new_work_code = new_code("WK")
                old_to_new_work_code[row["work_code"]] = new_work_code

                new_work_strt = row["work_strt"] + timedelta(days=1) if row["work_strt"] else None
                new_work_end  = row["work_end"]  + timedelta(days=1) if row["work_end"]  else None
                new_lot_no    = shift_lot_no(row["lot_no"], days=1)

                cols = dict(row)
                cols.pop("id", None)  # ✅ id는 별도 AUTO_INCREMENT PK — 원본 값 그대로 복사하면 PK 충돌남
                cols["work_code"] = new_work_code
                cols["lot_no"]    = new_lot_no
                cols["work_strt"] = new_work_strt
                cols["work_end"]  = new_work_end

                col_names = ", ".join(cols.keys())
                placeholders = ", ".join(f":{k}" for k in cols.keys())
                conn.execute(text(f"""
                    INSERT INTO ez_bot_mes.bot_prc_work ({col_names})
                    VALUES ({placeholders})
                """), cols)
                inserted_work += 1

                if new_work_strt and new_work_end:
                    new_windows_by_fac[row["fac_code"]].append((new_work_strt, new_work_end))

            print(f"  ✅ bot_prc_work: {inserted_work}건 복제 (신규 로트로 생성)")

            # ── 2) bot_prc_temp 복제 ──────────────────────────
            temp_rows = conn.execute(text("""
                SELECT * FROM ez_bot_mes.bot_prc_temp
                WHERE measured_dt >= :start AND measured_dt < :end
                  AND use_yn = 'Y' AND fac_code NOT IN :skip_facs
            """), {"start": yesterday_start, "end": yesterday_end, "skip_facs": SKIP_FACS}).mappings().all()

            inserted_temp = 0
            for row in temp_rows:
                cols = dict(row)
                cols.pop("id", None)  # ✅ id는 별도 AUTO_INCREMENT PK
                cols["temp_code"]   = new_code("TP")
                cols["measured_dt"] = row["measured_dt"] + timedelta(days=1)

                col_names = ", ".join(cols.keys())
                placeholders = ", ".join(f":{k}" for k in cols.keys())
                conn.execute(text(f"""
                    INSERT INTO ez_bot_mes.bot_prc_temp ({col_names})
                    VALUES ({placeholders})
                """), cols)
                inserted_temp += 1

            print(f"  ✅ bot_prc_temp: {inserted_temp}건 복제")

            # ── 3) bot_prc_alarm 복제 ──────────────────────────
            #    ✅ 예전엔 "+1일" 그대로 shift만 했는데, 그러면 원본의 "하루 안 시간대 패턴"이
            #       매번 반복돼서 실제 작업시간대(로트)와 안 겹치는 문제가 있었음.
            #       그래서 오늘 새로 생긴 작업시간대(new_windows_by_fac)에 라운드로빈으로
            #       재배치해서, 항상 그 설비의 실제 로트 안에 알람이 들어가게 함.
            alarm_rows = conn.execute(text("""
                SELECT * FROM ez_bot_mes.bot_prc_alarm
                WHERE alarm_dt >= :start AND alarm_dt < :end
                  AND use_yn = 'Y' AND fac_code NOT IN :skip_facs
                ORDER BY alarm_dt
            """), {"start": yesterday_start, "end": yesterday_end, "skip_facs": SKIP_FACS}).mappings().all()

            # ✅ alarm_code는 work_code/temp_code와 달리 정수(INT) 컬럼이라
            #    문자열 채번(new_code)을 못 씀 — 현재 MAX값 다음부터 순번으로 채번
            next_alarm_code = conn.execute(text(
                "SELECT COALESCE(MAX(alarm_code), 0) + 1 AS next_val FROM ez_bot_mes.bot_prc_alarm "
                "WHERE alarm_code < :reserved"
            ), {"reserved": ALARM_CODE_RESERVED_FROM}).fetchone().next_val

            round_robin_idx = defaultdict(int)
            inserted_alarm = 0
            fallback_shift = 0  # 그 설비에 오늘 새 작업시간대가 없으면 예전 방식(+1일)으로 폴백

            for row in alarm_rows:
                fac_code = row["fac_code"]
                windows = new_windows_by_fac.get(fac_code)

                if windows:
                    idx = round_robin_idx[fac_code] % len(windows)
                    round_robin_idx[fac_code] += 1
                    win_start, win_end = windows[idx]
                    window_span = (win_end - win_start).total_seconds()

                    offset_sec = random.uniform(0, max(window_span * 0.9, 1))
                    new_alarm_dt = win_start + timedelta(seconds=offset_sec)

                    new_clear_dt = None
                    if row["clear_dt"]:
                        duration_sec = max((row["clear_dt"] - row["alarm_dt"]).total_seconds(), 1)
                        remaining = (win_end - new_alarm_dt).total_seconds()
                        clipped_duration = min(duration_sec, max(remaining, 1))
                        new_clear_dt = new_alarm_dt + timedelta(seconds=clipped_duration)
                else:
                    # ✅ 이 설비는 오늘 새로 생긴 작업이 없음 — 예전처럼 그냥 +1일
                    fallback_shift += 1
                    new_alarm_dt = row["alarm_dt"] + timedelta(days=1)
                    new_clear_dt = row["clear_dt"] + timedelta(days=1) if row["clear_dt"] else None

                cols = dict(row)
                cols.pop("id", None)  # ✅ id는 별도 AUTO_INCREMENT PK
                cols["alarm_code"] = next_alarm_code
                next_alarm_code += 1
                cols["alarm_dt"]   = new_alarm_dt
                cols["clear_dt"]   = new_clear_dt

                col_names = ", ".join(cols.keys())
                placeholders = ", ".join(f":{k}" for k in cols.keys())
                conn.execute(text(f"""
                    INSERT INTO ez_bot_mes.bot_prc_alarm ({col_names})
                    VALUES ({placeholders})
                """), cols)
                inserted_alarm += 1

            print(f"  ✅ bot_prc_alarm: {inserted_alarm}건 복제 "
                  f"(작업시간대 재배치: {inserted_alarm - fallback_shift}건 / 폴백(+1일): {fallback_shift}건)")

        # ── 4) 7일 지난 데이터 삭제 (오늘 생산일 기준 -7일 이전) ──
        retention_cutoff = today_start - timedelta(days=RETENTION_DAYS)

        res = conn.execute(text("""
            DELETE FROM ez_bot_mes.bot_prc_work WHERE work_strt < :cutoff AND fac_code NOT IN :skip_facs
        """), {"cutoff": retention_cutoff, "skip_facs": SKIP_FACS})
        print(f"  🗑️  bot_prc_work 7일 이전 데이터 삭제: {res.rowcount}건")

        res = conn.execute(text("""
            DELETE FROM ez_bot_mes.bot_prc_temp WHERE measured_dt < :cutoff AND fac_code NOT IN :skip_facs
        """), {"cutoff": retention_cutoff, "skip_facs": SKIP_FACS})
        print(f"  🗑️  bot_prc_temp 7일 이전 데이터 삭제: {res.rowcount}건")

        res = conn.execute(text("""
            DELETE FROM ez_bot_mes.bot_prc_alarm WHERE alarm_dt < :cutoff AND fac_code NOT IN :skip_facs
        """), {"cutoff": retention_cutoff, "skip_facs": SKIP_FACS})
        print(f"  🗑️  bot_prc_alarm 7일 이전 데이터 삭제: {res.rowcount}건")

        if dry_run:
            trans.rollback()
            print("  ↩️  DRY-RUN이라 위 내용을 전부 롤백했습니다 (DB에는 반영되지 않음).")
        else:
            trans.commit()
    except Exception:
        trans.rollback()
        raise
    finally:
        conn_ctx.__exit__(None, None, None)

    print(f"[{datetime.now()}] 롤오버 완료\n")


if __name__ == "__main__":
    try:
        force = "--force" in sys.argv
        dry_run = "--dry-run" in sys.argv
        rollover(force=force, dry_run=dry_run)
    except Exception as e:
        print(f"❌ 롤오버 중 오류 발생: {e}")
        sys.exit(1)