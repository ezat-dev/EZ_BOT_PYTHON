from app.db.database import engine
from sqlalchemy import text
from datetime import datetime, timedelta
from collections import Counter
import re

# =============================================
# ✅ 질문에서 날짜(+선택적 시간범위) 파싱
#    지원 예시: "5월 2일", "2026년 5월 2일", "2026-05-02",
#              "오늘", "어제", "그제",
#              "오전 9시부터 11시까지", "9시~11시", "09:00~11:00"
# =============================================
def extract_date_range(question: str, now: datetime = None):
    """파싱 성공 시 (start_dt, end_dt) 튜플, 실패 시 None 반환"""
    if now is None:
        now = datetime.now()

    base_date = None

    if "그제" in question or "그저께" in question:
        base_date = (now - timedelta(days=2)).date()
    elif "어제" in question:
        base_date = (now - timedelta(days=1)).date()
    elif "오늘" in question:
        base_date = now.date()

    if base_date is None:
        m = re.search(r'(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일', question)
        if m:
            year  = int(m.group(1)) if m.group(1) else now.year
            try:
                base_date = datetime(year, int(m.group(2)), int(m.group(3))).date()
            except ValueError:
                base_date = None

    if base_date is None:
        m = re.search(r'(\d{4})[-.](\d{1,2})[-.](\d{1,2})', question)
        if m:
            try:
                base_date = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
            except ValueError:
                base_date = None

    if base_date is None:
        return None  # 날짜가 특정되지 않음 → 호출부에서 기본(최근 N시간) 동작으로 처리

    start_hour, start_min = 0, 0
    end_hour,   end_min   = 23, 59

    def to_24h(period, h):
        h = int(h)
        if period == "오후" and h < 12:
            h += 12
        if period == "오전" and h == 12:
            h = 0
        return h

    time_matches = re.findall(r'(오전|오후)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?', question)
    if len(time_matches) >= 2:
        p1, h1, mi1 = time_matches[0]
        p2, h2, mi2 = time_matches[1]
        start_hour, start_min = to_24h(p1, h1), int(mi1) if mi1 else 0
        end_hour,   end_min   = to_24h(p2 or p1, h2), int(mi2) if mi2 else 0
    elif len(time_matches) == 1:
        p1, h1, mi1 = time_matches[0]
        start_hour = end_hour = to_24h(p1, h1)
        start_min, end_min = (int(mi1) if mi1 else 0), 59

    m2 = re.search(r'(\d{1,2}):(\d{2})\s*[~\-]\s*(\d{1,2}):(\d{2})', question)
    if m2:
        start_hour, start_min = int(m2.group(1)), int(m2.group(2))
        end_hour,   end_min   = int(m2.group(3)), int(m2.group(4))

    start_dt = datetime(base_date.year, base_date.month, base_date.day, start_hour, start_min)
    end_dt   = datetime(base_date.year, base_date.month, base_date.day, end_hour, end_min, 59)
    return (start_dt, end_dt)

# =============================================
# DB 스키마 정보 (LLM에게 알려줄 테이블 구조)
# =============================================
DB_SCHEMA = """
테이블 목록 (ez_bot_mes 스키마):

1. bot_prc_work: 작업이력
   - work_code: 작업코드 (PK)
   - fac_code: 설비코드
   - lot_no: LOT번호
   - work_strt: 작업시작일시
   - work_end: 작업종료일시
   - work_amnt: 작업수량
   - work_danw: 단위
   - work_jung: 중량
   - work_okng: OK/NG여부
   - ptrn_code: 패턴코드
   - work_val_001~030: 작업값 (설비별 다른 의미)

2. bot_prc_work_comment: 작업값 컬럼 설명
   - fac_code: 설비코드
   - col_name: 컬럼명 (work_val_001 등)
   - col_comment: 컬럼설명 (N2유량, 퀜칭온도 등)
   - col_unit: 단위

3. bot_prc_temp: 온도이력
   - temp_code: 온도코드 (PK)
   - fac_code: 설비코드
   - measured_dt: 측정일시
   - temp_val_001~050: 온도값 (설비별 다른 존)

4. bot_prc_temp_comment: 온도값 컬럼 설명
   - fac_code: 설비코드
   - col_name: 컬럼명 (temp_val_001 등)
   - col_comment: 컬럼설명 (1존온도, 2존온도 등)
   - col_unit: 단위

5. bot_prc_alarm: 알람이력
   - alarm_code: 알람코드 (PK)
   - fac_code: 설비코드
   - alarm_dt: 알람발생일시
   - alarm_cd: 알람코드
   - alarm_nm: 알람내용
   - status: 상태 (Y:발생/N:해제)
   - clear_dt: 해제일시

6. bot_prc_in: 입고이력
   - in_code: 입고코드 (PK)
   - lot_no: LOT번호
   - in_date: 입고일자
   - in_name: 담당자
   - in_amnt: 수량
   - in_danw: 단위
   - in_jung: 중량

7. bot_prc_out: 출고이력
   - out_code: 출고코드 (PK)
   - in_code: 입고코드 FK
   - work_code: 작업코드 FK
   - lot_no: LOT번호
   - out_date: 출고일자
   - out_amnt: 출고수량

8. bot_mst_pattern: 처리패턴
   - ptrn_code: 패턴코드 (PK)
   - fac_code: 설비코드
   - ptrn_val_001~050: 패턴값

9. bot_mst_pattern_comment: 패턴값 컬럼 설명
   - fac_code: 설비코드
   - col_name: 컬럼명
   - col_comment: 컬럼설명
   - col_unit: 단위
"""

# =============================================
# DB 관련 키워드 매핑
# =============================================
QUERY_KEYWORDS = {
    "work":    ["작업", "작업이력", "생산", "LOT", "로트", "공정", "처리조건", "작업조건"],
    "temp":    ["온도", "온도이력", "온도추이", "온도 이력", "온도 추이", "트렌드", "차트"],
    "alarm":   ["알람", "경보", "이상", "알람이력", "경보이력"],
    "in":      ["입고", "입고이력", "수입"],
    "out":     ["출고", "출고이력", "납품"],
    "pattern": ["패턴", "처리패턴", "처리조건", "작업표준"],
}

# =============================================
# LOT번호 추출
# =============================================
def extract_lot_no(question: str) -> str:
    patterns = [
        r'\d{6}-[A-Z]+-\d{3}',   # 260429-AAA-001
        r'[A-Z]{2,}-\d{4,}',      # LOT-20240101
        r'\d{8}-\d{3}',            # 20240101-001
    ]
    for pattern in patterns:
        match = re.search(pattern, question)
        if match:
            return match.group()
    return None

# =============================================
# 질문 유형 판단
# =============================================
def detect_query_type(question: str) -> list:
    """질문에서 조회 유형 감지 (복수 가능)"""
    types = []
    for qtype, keywords in QUERY_KEYWORDS.items():
        for kw in keywords:
            if kw in question:
                if qtype not in types:
                    types.append(qtype)
                break
    return types if types else ["work"]  # 기본: 작업이력

def is_db_query(question: str) -> bool:
    """DB 조회 필요 여부 판단"""
    lot_no = extract_lot_no(question)
    if lot_no:
        return True
    if is_recent_lot_list_query(question):
        return True
    for keywords in QUERY_KEYWORDS.values():
        for kw in keywords:
            if kw in question:
                return True
    return False

# =============================================
# ✅ "지금 무슨 제품 생산중이야?" 같은 생산현황 질의 감지
# =============================================
PRODUCTION_STATUS_HINTS = ["지금", "현재", "생산중", "가동중", "만들고 있", "돌아가고 있"]

def is_production_status_query(question: str) -> bool:
    """진행중인 LOT 기준 정보(로트+온도+알람)를 한 번에 보여줘야 하는 질문인지 판단"""
    has_time_hint = any(h in question for h in PRODUCTION_STATUS_HINTS)
    has_prod_word = any(w in question for w in ["생산", "제품", "만들", "작업"])
    return has_time_hint and has_prod_word

# =============================================
# ✅ "생산 로트/작업정보" 같은 목록형 질의 감지
#    특정 로트 하나를 콕 집은 질문(로트번호 명시)이 아니면,
#    바로 1건 상세를 보여주지 않고 최근 N건 목록을 먼저 보여준 뒤
#    사용자가 그 중 하나를 선택하면 그때 상세정보(처리조건/패턴/온도/알람)를 보여준다.
#    ("최근"이라는 단어가 있어야만 목록이 뜨던 걸, "오늘/생산 로트" 같은
#     일반적인 표현에도 목록이 기본으로 뜨도록 확장함)
# =============================================
LOT_LIST_WORDS    = ["작업", "작업정보", "작업이력", "로트", "로트정보", "제품", "생산", "생산이력"]
LOT_LIST_EXCLUDE  = ["온도", "알람"]  # 이 단어가 있으면 목록이 아니라 해당 데이터 자체를 조회

def is_recent_lot_list_query(question: str) -> bool:
    """로트번호를 콕 집지 않은 일반적인 '로트/작업/생산' 질문인지 판단 → 목록으로 보여줌"""
    if extract_lot_no(question):
        return False  # 특정 로트를 콕 집었으면 목록이 아니라 그 로트 상세 조회
    if is_production_status_query(question):
        return False  # "지금 뭐 만들고 있어?" → 진행중 1건 조회 (기존 로직 유지)
    if any(ex in question for ex in LOT_LIST_EXCLUDE):
        return False
    return any(w in question for w in LOT_LIST_WORDS)

# =============================================
# 쿼리 실행
# =============================================
def execute_query(sql: str, params: dict = None) -> list:
    try:
        with engine.connect() as conn:
            result = conn.execute(text(sql), params or {})
            columns = result.keys()
            rows = result.fetchall()
            return [dict(zip(columns, row)) for row in rows]
    except Exception as e:
        print(f"[DB] SQL 실행 오류: {e}")
        print(f"[DB] SQL: {sql}")
        return []

def execute_write(sql: str, params: dict = None) -> int:
    """INSERT/UPDATE/DELETE 전용 — execute_query와 달리 실제로 커밋까지 한다.
    반환값은 영향받은 행 수."""
    try:
        with engine.begin() as conn:  # engine.begin()은 정상 종료 시 자동 커밋
            result = conn.execute(text(sql), params or {})
            return result.rowcount
    except Exception as e:
        print(f"[DB] 쓰기 SQL 실행 오류: {e}")
        print(f"[DB] SQL: {sql}")
        raise

# =============================================
# 작업 코멘트 조회 (work_val 컬럼 설명)
# =============================================
def get_work_comments(fac_code: int) -> dict:
    """설비별 작업값 컬럼 설명 조회 (스케일 보정값 포함)"""
    rows = execute_query(
        "SELECT col_name, col_comment, col_unit, scale_factor "
        "FROM ez_bot_mes.bot_prc_work_comment "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' "
        "ORDER BY sort_order",
        {"fac_code": fac_code}
    )
    return {r["col_name"]: r for r in rows}

# =============================================
# 온도 코멘트 조회 (temp_val 컬럼 설명)
# =============================================
def get_temp_comments(fac_code: int) -> dict:
    """설비별 온도값 컬럼 설명 조회 (스케일 보정값 포함)"""
    rows = execute_query(
        "SELECT col_name, col_comment, col_unit, scale_factor "
        "FROM ez_bot_mes.bot_prc_temp_comment "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' "
        "ORDER BY sort_order",
        {"fac_code": fac_code}
    )
    return {r["col_name"]: r for r in rows}

# =============================================
# 최근 작업 조회
# =============================================
def get_recent_work(fac_code: int, lot_no: str = None, limit: int = 1) -> list:
    """설비별 최근 작업이력 조회"""
    sql = """
        SELECT w.work_code, w.lot_no, w.work_strt, w.work_end,
               w.work_amnt, w.work_danw, w.work_jung, w.work_okng,
               w.ptrn_code,
               w.work_val_001, w.work_val_002, w.work_val_003,
               w.work_val_004, w.work_val_005, w.work_val_006,
               w.work_val_007, w.work_val_008, w.work_val_009,
               w.work_val_010
        FROM ez_bot_mes.bot_prc_work w
        WHERE w.fac_code = :fac_code
          AND w.use_yn   = 'Y'
    """
    params = {"fac_code": fac_code, "limit": limit}

    if lot_no:
        sql += " AND w.lot_no = :lot_no"
        params["lot_no"] = lot_no

    sql += " ORDER BY w.work_strt DESC LIMIT :limit"
    return execute_query(sql, params)

# =============================================
# ✅ 최근 작업(로트) N건 목록 조회 (선택형 목록용)
# =============================================
def get_recent_lots(fac_code: int, limit: int = 10) -> list:
    """설비별 최근 작업(로트) N건을 최신순으로 조회 (목록에서 사용자가 선택하는 용도)
       ✅ 그 작업시간대 안에 알람이 몇 건 있었는지도 같이 조회 (목록에서 바로 보이게)"""
    sql = """
        SELECT w.work_code, w.lot_no, w.prod_code,
               w.work_strt, w.work_end, w.work_amnt, w.work_okng,
               (SELECT COUNT(*) FROM ez_bot_mes.bot_prc_alarm a
                WHERE a.fac_code = w.fac_code AND a.use_yn = 'Y'
                  AND a.alarm_dt BETWEEN w.work_strt AND COALESCE(w.work_end, NOW())
               ) AS alarm_count
        FROM ez_bot_mes.bot_prc_work w
        WHERE w.fac_code = :fac_code AND w.use_yn = 'Y'
        ORDER BY w.work_strt DESC
        LIMIT :limit
    """
    return execute_query(sql, {"fac_code": fac_code, "limit": limit})

# =============================================
# ✅ 대시보드용 — "오늘" 생산된 로트만 (날짜 기준 필터)
# =============================================
def get_today_lots(fac_code, limit: int = 5) -> list:
    """오늘(work_strt 날짜 기준) 생산된 로트만 최신순으로 조회. 없으면 빈 리스트.
       ✅ 그 작업시간대 안에 알람이 몇 건 있었는지도 같이 조회"""
    sql = """
        SELECT w.work_code, w.lot_no, w.prod_code,
               w.work_strt, w.work_end, w.work_amnt, w.work_okng,
               (SELECT COUNT(*) FROM ez_bot_mes.bot_prc_alarm a
                WHERE a.fac_code = w.fac_code AND a.use_yn = 'Y'
                  AND a.alarm_dt BETWEEN w.work_strt AND COALESCE(w.work_end, NOW())
               ) AS alarm_count
        FROM ez_bot_mes.bot_prc_work w
        WHERE w.fac_code = :fac_code AND w.use_yn = 'Y'
          AND DATE(w.work_strt) = CURDATE()
        ORDER BY w.work_strt DESC
        LIMIT :limit
    """
    return execute_query(sql, {"fac_code": fac_code, "limit": limit})

# =============================================
# ✅ 대시보드용 — "오늘" 발생한 알람 중 상위 N (날짜 기준 필터)
# =============================================
def get_today_top_alarms(fac_code, limit: int = 5) -> list:
    """오늘(alarm_dt 날짜 기준) 발생한 알람만 발생건수 순으로 조회. 없으면 빈 리스트."""
    sql = """
        SELECT alarm_nm, COUNT(*) AS cnt, MAX(alarm_dt) AS last_dt
        FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND use_yn = 'Y' AND alarm_nm IS NOT NULL
          AND DATE(alarm_dt) = CURDATE()
        GROUP BY alarm_nm
        ORDER BY cnt DESC
        LIMIT :limit
    """
    return execute_query(sql, {"fac_code": fac_code, "limit": limit})

# =============================================
# ✅ 대시보드용 — 최근 N일 동안 가장 많이 발생한 알람 top N
#    (알람 상세조회에서 계속 사용 — 대시보드 요약 자체는 get_today_top_alarms를 씀)
# =============================================
def get_top_alarms(fac_code, limit: int = 5, days: int = 7) -> list:
    """최근 N일 동안 발생건수가 가장 많은 알람 top N (alarm_nm 기준 집계)"""
    since = datetime.now() - timedelta(days=days)
    sql = """
        SELECT alarm_nm, COUNT(*) AS cnt, MAX(alarm_dt) AS last_dt
        FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND alarm_dt >= :since
          AND use_yn = 'Y' AND alarm_nm IS NOT NULL
        GROUP BY alarm_nm
        ORDER BY cnt DESC
        LIMIT :limit
    """
    return execute_query(sql, {"fac_code": fac_code, "since": since, "limit": limit})

# =============================================
# ✅ 대시보드에서 특정 알람을 선택했을 때 상세정보 조회
#    (최근 발생이력 + 반복되면 매뉴얼 안내까지)
# =============================================
def get_alarm_detail(fac_code, alarm_nm: str, days: int = 7, limit: int = 50):
    """특정 알람명의 최근 발생이력 + (반복되면) 매뉴얼 안내를 함께 반환"""
    since = datetime.now() - timedelta(days=days)
    rows = execute_query("""
        SELECT alarm_code, alarm_dt, alarm_cd, alarm_nm,
               CASE WHEN status = 'Y' THEN '발생중' ELSE '해제' END AS status,
               clear_dt
        FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND alarm_nm = :alarm_nm
          AND alarm_dt >= :since AND use_yn = 'Y'
        ORDER BY alarm_dt DESC
        LIMIT :limit
    """, {"fac_code": fac_code, "alarm_nm": alarm_nm, "since": since, "limit": limit})

    if not rows:
        return None

    result = {"answer": "", "components": []}
    result["components"].append({
        "type":  "alarm_table",
        "title": f"'{alarm_nm}' 최근 {days}일 발생이력",
        "data":  rows
    })

    if len(rows) >= 3:
        from app.core.rag import search_documents, rag_chat
        docs = search_documents(f"{alarm_nm} 알람 원인 조치")
        if docs:
            manual_text = rag_chat(f"{alarm_nm} 알람의 원인과 조치방법", docs)
            result["components"].append({
                "type":  "manual_note",
                "title": f"'{alarm_nm}' 매뉴얼 안내",
                "data":  manual_text
            })

    return result

# =============================================
# ✅ 대시보드 요약 조립 — "오늘" 로트 5건 + "오늘" 상위 알람 5건
#    (10분 주기 백그라운드 갱신에서 호출됨, dashboard_cache.py 참고)
#    ⚠️ 둘 다 오늘 날짜 기준 필터라서, 자정이 지나면 다음 갱신 때 자연히 비워짐
# =============================================
def build_dashboard_summary(fac_code, lot_limit: int = 5, alarm_limit: int = 5) -> dict:
    lots = get_today_lots(fac_code, limit=lot_limit)
    lot_rows = [{
        "work_code": r.get("work_code"),
        "lot_no":    r.get("lot_no"),
        "prod_code": r.get("prod_code"),
        "work_strt": str(r.get("work_strt")) if r.get("work_strt") else None,
        "work_end":  str(r.get("work_end"))  if r.get("work_end")  else None,
        "status":    "진행중" if r.get("work_end") is None else "완료",
        "alarm_count": r.get("alarm_count") or 0
    } for r in lots]

    alarms = get_today_top_alarms(fac_code, limit=alarm_limit)
    alarm_rows = [{
        "alarm_nm": r.get("alarm_nm"),
        "count":    r.get("cnt"),
        "last_dt":  str(r.get("last_dt")) if r.get("last_dt") else None
    } for r in alarms]

    return {
        "recent_lots": lot_rows,
        "top_alarms":  alarm_rows,
        "updated_at":  datetime.now().isoformat()
    }

# =============================================
# ✅ 진행중인(종료되지 않은) 로트 조회
# =============================================
def get_current_lot(fac_code: int) -> dict:
    """work_end가 NULL인(=아직 진행중인) 최신 로트를 조회. 없으면 가장 최근 완료건 반환."""
    rows = execute_query("""
        SELECT work_code, lot_no, work_strt, work_end, ptrn_code, prod_code
        FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code AND use_yn = 'Y' AND work_end IS NULL
        ORDER BY work_strt DESC
        LIMIT 1
    """, {"fac_code": fac_code})
    if rows:
        return rows[0]

    fallback = get_recent_work(fac_code, limit=1)
    return fallback[0] if fallback else None

# =============================================
# 알람 조회
# =============================================
def get_alarms(fac_code: int, start_dt: datetime = None, end_dt: datetime = None,
               work_code: int = None, limit: int = 10) -> list:
    """설비별 알람이력 조회
    ⚠️ bot_prc_alarm 테이블엔 lot_no 컬럼이 없어서(설비 단위 이벤트라 로트와 직접 연결 안 됨),
       특정 로트의 알람을 보려면 그 로트의 작업시간대(start_dt~end_dt)로 필터링한다."""
    sql = """
        SELECT alarm_code, alarm_dt, alarm_cd, alarm_nm,
               CASE WHEN status = 'Y' THEN '발생중' ELSE '해제' END AS status,
               clear_dt
        FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code
          AND use_yn   = 'Y'
    """
    params = {"fac_code": fac_code, "limit": limit}

    if start_dt and end_dt:
        sql += " AND alarm_dt BETWEEN :start_dt AND :end_dt"
        params["start_dt"] = start_dt
        params["end_dt"]   = end_dt

    sql += " ORDER BY alarm_dt DESC LIMIT :limit"
    return execute_query(sql, params)

# =============================================
# 온도 이력 조회
# =============================================
def get_temp_history(fac_code: int, work_code: int = None,
                     hours: int = 24, limit: int = 100) -> list:
    """설비별 온도이력 조회"""
    sql = """
        SELECT measured_dt,
               temp_val_001, temp_val_002, temp_val_003,
               temp_val_004, temp_val_005, temp_val_006,
               temp_val_007, temp_val_008, temp_val_009,
               temp_val_010
        FROM ez_bot_mes.bot_prc_temp
        WHERE fac_code    = :fac_code
          AND use_yn      = 'Y'
          AND measured_dt >= DATE_SUB(NOW(), INTERVAL :hours HOUR)
        ORDER BY measured_dt ASC
        LIMIT :limit
    """
    return execute_query(sql, {
        "fac_code": fac_code,
        "hours":    hours,
        "limit":    limit
    })

# =============================================
# ✅ 폴백: 시간 제한 없이 최신 N건 온도이력 조회
#    (배치 동기화가 뜸해서 "최근 N시간" 창에 데이터가 없을 때 사용)
# =============================================
def get_recent_temp_any_time(fac_code: int, limit: int = 100) -> list:
    """시간 제한 없이 최신 온도이력 N건을 조회 (오래된 순으로 정렬해서 반환 → 차트용)"""
    sql = """
        SELECT * FROM (
            SELECT measured_dt,
                   temp_val_001, temp_val_002, temp_val_003,
                   temp_val_004, temp_val_005, temp_val_006,
                   temp_val_007, temp_val_008, temp_val_009,
                   temp_val_010
            FROM ez_bot_mes.bot_prc_temp
            WHERE fac_code = :fac_code AND use_yn = 'Y'
            ORDER BY measured_dt DESC
            LIMIT :limit
        ) t
        ORDER BY measured_dt ASC
    """
    return execute_query(sql, {"fac_code": fac_code, "limit": limit})

# =============================================
# ✅ 특정 날짜/시간 범위로 온도 조회 (질문에서 파싱된 날짜 사용)
# =============================================
def get_temp_history_range(fac_code: int, start_dt: datetime, end_dt: datetime, limit: int = 500) -> list:
    """지정된 시작~종료 시각 사이의 온도이력 조회 (시간 범위를 벗어나면 폴백 없이 빈 결과 반환)"""
    sql = """
        SELECT measured_dt,
               temp_val_001, temp_val_002, temp_val_003,
               temp_val_004, temp_val_005, temp_val_006,
               temp_val_007, temp_val_008, temp_val_009,
               temp_val_010
        FROM ez_bot_mes.bot_prc_temp
        WHERE fac_code = :fac_code AND use_yn = 'Y'
          AND measured_dt BETWEEN :start_dt AND :end_dt
        ORDER BY measured_dt ASC
        LIMIT :limit
    """
    return execute_query(sql, {
        "fac_code": fac_code, "start_dt": start_dt, "end_dt": end_dt, "limit": limit
    })

# =============================================
# 처리패턴 조회
# =============================================
def get_pattern(fac_code: int, ptrn_code: int = None) -> list:
    """설비별 처리패턴 조회"""
    sql = """
        SELECT p.ptrn_code,
               p.ptrn_val_001, p.ptrn_val_002, p.ptrn_val_003,
               p.ptrn_val_004, p.ptrn_val_005, p.ptrn_val_006,
               p.ptrn_val_007, p.ptrn_val_008, p.ptrn_val_009,
               p.ptrn_val_010
        FROM ez_bot_mes.bot_mst_pattern p
        WHERE p.fac_code = :fac_code
          AND p.use_yn   = 'Y'
    """
    params = {"fac_code": fac_code}
    if ptrn_code:
        sql += " AND p.ptrn_code = :ptrn_code"
        params["ptrn_code"] = ptrn_code
    sql += " ORDER BY p.ptrn_code"
    return execute_query(sql, params)

# =============================================
# ✅ 로트 상세조회용 bot_mst_* 기준정보
#    (corp_val_*/prd_val_* 등은 별도 코멘트(라벨) 테이블이 없어서
#     컬럼명 그대로 보여준다 — _row_to_display_list 참고)
# =============================================
def get_facility_info(fac_code) -> dict:
    """설비 기준정보 1건 조회"""
    rows = execute_query(
        "SELECT * FROM ez_bot_mes.bot_mst_facility WHERE fac_code = :fac_code AND use_yn = 'Y'",
        {"fac_code": fac_code}
    )
    return rows[0] if rows else None

def get_product_info(prod_code) -> dict:
    """제품 기준정보 1건 조회"""
    if not prod_code:
        return None
    rows = execute_query(
        "SELECT * FROM ez_bot_mes.bot_mst_product WHERE prod_code = :prod_code AND use_yn = 'Y'",
        {"prod_code": prod_code}
    )
    return rows[0] if rows else None

def get_corp_info(corp_code) -> dict:
    """거래처 기준정보 1건 조회"""
    if not corp_code:
        return None
    rows = execute_query(
        "SELECT * FROM ez_bot_mes.bot_mst_corp WHERE corp_code = :corp_code AND use_yn = 'Y'",
        {"corp_code": corp_code}
    )
    return rows[0] if rows else None

def get_out_history(lot_no: str) -> list:
    """해당 로트의 출고이력 조회 (bot_prc_out이 없거나 데이터가 없으면 빈 리스트)"""
    try:
        return execute_query(
            "SELECT out_code, in_code, work_code, lot_no, out_date, out_amnt "
            "FROM ez_bot_mes.bot_prc_out WHERE lot_no = :lot_no ORDER BY out_date DESC",
            {"lot_no": lot_no}
        )
    except Exception:
        return []

# 화면에 보여주지 않을 내부관리용 컬럼
_MASTER_HIDE_COLS = {"id", "use_yn", "created_at", "created_by", "updated_at", "updated_by"}

def _row_to_display_list(row: dict) -> list:
    """라벨(코멘트) 테이블이 없는 마스터 row를, 값이 있는 컬럼만 컬럼명 그대로 표시용 리스트로 변환"""
    if not row:
        return []
    items = []
    for k, v in row.items():
        if k in _MASTER_HIDE_COLS:
            continue
        if v is None or v == "":
            continue
        items.append({"name": k, "value": v})
    return items

# =============================================
# work_val 데이터를 의미있는 형태로 변환
# =============================================
def format_work_data(work_rows: list, comments: dict) -> list:
    """work_val_xxx 컬럼을 컬럼 설명으로 변환"""
    result = []
    for row in work_rows:
        formatted = {
            "work_code": row.get("work_code"),
            "lot_no":    row.get("lot_no"),
            "work_strt": str(row.get("work_strt", "")),
            "work_end":  str(row.get("work_end", "")),
            "work_amnt": row.get("work_amnt"),
            "work_okng": row.get("work_okng"),
            "conditions": []
        }
        # work_val_001~010 → 설명으로 변환 (scale_factor 보정 적용)
        for i in range(1, 11):
            col_name = f"work_val_{i:03d}"
            val = row.get(col_name)
            if val and col_name in comments:
                comment = comments[col_name]
                scale = comment.get("scale_factor") or 1
                try:
                    display_val = float(val) * float(scale)
                except (TypeError, ValueError):
                    display_val = val
                formatted["conditions"].append({
                    "name":  comment.get("col_comment", col_name),
                    "value": display_val,
                    "unit":  comment.get("col_unit", "")
                })
        result.append(formatted)
    return result

# =============================================
# 온도 데이터를 차트용으로 변환
# =============================================
def format_temp_for_chart(temp_rows: list, comments: dict) -> dict:
    """온도 데이터를 Highchart 형식으로 변환 (컨트롤러별 scale_factor 보정 적용)"""
    series = {}
    times  = []

    for row in temp_rows:
        dt = str(row.get("measured_dt", ""))
        if dt not in times:
            times.append(dt)

        for i in range(1, 11):
            col_name = f"temp_val_{i:03d}"
            val = row.get(col_name)
            if val is None:
                continue

            label = col_name
            unit  = "℃"
            scale = 1
            if col_name in comments:
                c = comments[col_name]
                label = c.get("col_comment", col_name)
                unit  = c.get("col_unit", "℃")
                scale = c.get("scale_factor") or 1

            # ✅ 컨트롤러마다 다른 배율(scale_factor) 보정
            val = val * float(scale)

            if label not in series:
                series[label] = {"name": label, "unit": unit, "data": []}
            series[label]["data"].append(val)

    return {
        "categories": times,
        "series":     list(series.values())
    }

# =============================================
# ✅ 문맥 기반 조회 (키워드 매칭 없이, LLM 판단으로 호출됨)
# =============================================
def get_context_data(fac_code: int, need_temp: bool = False,
                     need_alarm: bool = False, hours: int = 24) -> dict:
    """
    사용자 질문에 '온도'/'알람' 같은 키워드가 없어도,
    매뉴얼 답변 문맥상 필요하다고 LLM이 판단했을 때 호출되는 조회 함수.
    (예: "히터 문제 있으면 뭘 확인해?" → 매뉴얼 답변에 "온도 체크"가 있으면 차트 첨부)
    """
    result = {
        "answer": None, "lot_no": None, "chart_type": None,
        "chart_data": None, "table_data": None, "components": []
    }

    if need_temp:
        temp_comments = get_temp_comments(fac_code)
        temp_rows     = get_temp_history(fac_code, hours=hours, limit=200)
        if temp_rows:
            chart_data = format_temp_for_chart(temp_rows, temp_comments)
            result["components"].append({
                "type": "temp_chart",
                "title": f"온도 추이 (최근 {hours}시간)",
                "data":  chart_data
            })
            result["chart_type"] = "temperature"
            result["chart_data"] = chart_data

    if need_alarm:
        alarm_rows = get_alarms(fac_code, limit=20)
        result["components"].append({
            "type": "alarm_table", "title": "알람 이력", "data": alarm_rows
        })
        result["table_data"] = alarm_rows

    # 첨부할 게 하나도 없으면 아예 None 반환 (chat.py에서 그대로 무시됨)
    if not result["components"]:
        return None
    return result

# =============================================
# ✅ 최근 로트 목록에서 사용자가 선택한 로트 1건의 상세정보 조회
#    (처리조건 + 온도추이(작업기간) + 알람이력을 한 번에 모아서 반환)
# =============================================
# ✅ 설정값(bot_adm_config) 캐시 — 매 요청마다 DB 조회하지 않도록 짧게 캐싱
_config_cache = {"data": None, "loaded_at": None}
CONFIG_CACHE_TTL = timedelta(minutes=1)

def get_bot_config(key: str, default: str = None) -> str:
    """bot_adm_config 테이블에서 설정값을 읽어온다. 테이블/값이 없으면 default 반환."""
    global _config_cache
    now = datetime.now()
    stale = (
        _config_cache["data"] is None
        or _config_cache["loaded_at"] is None
        or (now - _config_cache["loaded_at"]) > CONFIG_CACHE_TTL
    )
    if stale:
        try:
            rows = execute_query("SELECT config_key, config_value FROM ez_bot_mes.bot_adm_config", {})
            _config_cache["data"] = {r["config_key"]: r["config_value"] for r in rows}
            _config_cache["loaded_at"] = now
        except Exception as e:
            print(f"[get_bot_config] 설정 조회 실패, 기본값 사용: {e}")
            return default
    return _config_cache["data"].get(key, default)


_alarm_config_cache = {"data": None, "loaded_at": None}

def get_alarm_specific_config(fac_code, alarm_nm: str):
    """(fac_code, alarm_nm) 조합의 개별 설정(사용여부/기준건수)을 반환.
       ⚠️ alarm_cd는 발생마다 값이 달라지는 순번성 코드라 사용 안 함 — alarm_nm(알람명) 기준.
       개별 설정이 없으면 None(→전역 기본값 사용)."""
    global _alarm_config_cache
    now = datetime.now()
    stale = (
        _alarm_config_cache["data"] is None
        or _alarm_config_cache["loaded_at"] is None
        or (now - _alarm_config_cache["loaded_at"]) > CONFIG_CACHE_TTL
    )
    if stale:
        rows = execute_query(
            "SELECT fac_code, alarm_nm, use_yn, threshold FROM ez_bot_mes.bot_adm_alarm_config", {}
        )
        _alarm_config_cache["data"] = {
            (r["fac_code"], r["alarm_nm"]): r for r in rows
        }
        _alarm_config_cache["loaded_at"] = now
        print(f"[get_alarm_specific_config] 알람별 설정 {len(rows)}건 로드")

    if not alarm_nm:
        return None
    return _alarm_config_cache["data"].get((fac_code, alarm_nm))


def check_repeated_alarm_manual(alarm_rows: list, fac_code=None):
    """기준 발생건수 이상 반복된 알람들을 모아 '알람내용/발생건수' 요약 리스트로 반환한다.
       각 알람마다 매뉴얼 검색을 시도해 관련 내용이 있으면 함께 담아준다(없으면 manual=None).
       ⚠️ 여러 종류의 알람이 동시에 기준을 넘으면 하나만 고르지 않고 전부 담는다.
       ⚠️ "같은 알람"인지는 alarm_nm(알람명)으로 판단한다 — alarm_cd는 발생마다 값이
          달라지는 순번성 코드라 그룹핑 기준으로 쓸 수 없다 (실제 로그로 확인된 문제).

       설정 우선순위:
         1) bot_adm_alarm_config에 그 (fac_code, alarm_nm) 전용 설정이 있으면 그걸 그대로 씀
            (같은 이름의 알람이라도 설비마다 기준이 다를 수 있어 설비까지 같이 매칭)
         2) 없으면 bot_adm_config의 전역 기본값(사용:Y, 기준:3건)을 씀
         3) 전역 REPEATED_ALARM_MANUAL_ENABLED가 N이면, 알람별 설정과 무관하게 전체 다 꺼짐(마스터 스위치)"""
    if not alarm_rows:
        print("[check_repeated_alarm_manual] alarm_rows 없음 — 스킵")
        return None

    global_enabled = get_bot_config("REPEATED_ALARM_MANUAL_ENABLED", "Y") == "Y"
    if not global_enabled:
        print("[check_repeated_alarm_manual] 전역 스위치 OFF — 스킵")
        return None

    try:
        global_threshold = int(get_bot_config("REPEATED_ALARM_THRESHOLD", "3"))
    except (TypeError, ValueError):
        global_threshold = 3

    # ✅ alarm_nm(알람명) 기준으로 집계 — alarm_cd는 발생마다 달라지는 값이라 그룹핑에 못 씀
    #    ⚠️ 정규화 없이 그대로 묶으면, 눈에는 똑같아 보여도 공백/개행/유니코드 표현 차이로
    #       "같은 알람"이 여러 줄로 쪼개지는 문제가 있어서 (실제로 확인된 버그) 정규화 후 묶는다.
    import unicodedata

    def normalize_alarm_nm(nm: str) -> str:
        nm = unicodedata.normalize("NFKC", nm)   # 유니코드 표현 차이 통일 (예: 자모 분리 표현 등)
        nm = " ".join(nm.split())                # 연속 공백/탭/개행을 단일 스페이스로, 앞뒤 공백 제거
        return nm

    raw_names = [a.get("alarm_nm") for a in alarm_rows if a.get("alarm_nm")]
    normalized_names = [normalize_alarm_nm(n) for n in raw_names]

    # 혹시 정규화로 실제 이름이 달라지는 게 있었는지 로그로 남김 (원본 데이터 정제가 필요한지 확인용)
    distinct_raw = set(raw_names)
    distinct_norm = set(normalized_names)
    if len(distinct_raw) != len(distinct_norm):
        print(f"[check_repeated_alarm_manual] ⚠️ 정규화로 {len(distinct_raw)}종류 → {len(distinct_norm)}종류로 병합됨 "
              f"(원본 데이터에 공백/인코딩 차이가 있었던 것으로 보임)")

    counts = Counter(normalized_names)
    print(f"[check_repeated_alarm_manual] fac_code={fac_code}, 집계된 알람: {dict(counts)}")

    frequent = []
    for name, cnt in counts.items():
        specific = get_alarm_specific_config(fac_code, name)
        if specific:
            use_yn    = str(specific.get("use_yn", "Y")) == "Y"
            threshold = int(specific.get("threshold") or global_threshold)
        else:
            use_yn    = True
            threshold = global_threshold
        if use_yn and cnt >= threshold:
            frequent.append((name, cnt))

    if not frequent:
        print(f"[check_repeated_alarm_manual] 기준(기본 {global_threshold}건) 넘는 알람 없음 — 요약 생략")
        return None

    from app.core.rag import search_documents, rag_chat

    items = []
    for name, cnt in sorted(frequent, key=lambda x: -x[1]):
        docs = search_documents(f"{name} 알람 원인 조치")
        manual_text = None
        if docs:
            manual_text = rag_chat(f"{name} 알람의 원인과 조치방법", docs)
        else:
            print(f"[check_repeated_alarm_manual] '{name}' 관련 매뉴얼 없음(임계값 미달)")
        items.append({"alarm_nm": name, "count": cnt, "manual": manual_text})

    return {
        "type":  "repeated_alarm_summary",
        "title": "반복 알람 안내",
        "data":  items
    }


def get_lot_detail(fac_code: int, lot_no: str) -> dict:
    """선택된 로트 1건의 처리조건/온도추이/알람이력을 한 번에 조회"""
    work_comments = get_work_comments(fac_code)
    work_rows     = get_recent_work(fac_code, lot_no=lot_no, limit=1)
    if not work_rows:
        return None

    w = work_rows[0]
    formatted = format_work_data(work_rows, work_comments)

    result = {"answer": None, "lot_no": lot_no, "components": []}

    result["components"].append({
        "type":  "lot_info",
        "title": f"로트 정보 ({lot_no})",
        "data": {
            "lot_no":      w.get("lot_no"),
            "work_strt":   str(w.get("work_strt")) if w.get("work_strt") else None,
            "in_progress": w.get("work_end") is None
        }
    })

    if formatted[0]["conditions"]:
        result["components"].append({
            "type":  "work_table",
            "title": "작업 처리조건",
            "data":  formatted[0]["conditions"]
        })

    # 온도 추이 — 작업 시작 ~ 종료(진행중이면 현재까지) 구간
    start_dt = w.get("work_strt")
    end_dt   = w.get("work_end") or datetime.now()
    if start_dt:
        temp_comments = get_temp_comments(fac_code)
        temp_rows     = get_temp_history_range(fac_code, start_dt, end_dt, limit=500)
        if temp_rows:
            chart_data = format_temp_for_chart(temp_rows, temp_comments)
            result["components"].append({
                "type":  "temp_chart",
                "title": "온도 추이",
                "data":  chart_data
            })

    # 알람 이력 — lot_no 컬럼이 없어서 이 로트의 작업시간대로 필터링
    alarm_rows = get_alarms(fac_code, start_dt=start_dt, end_dt=end_dt, limit=50)
    result["components"].append({
        "type":  "alarm_table",
        "title": "알람 이력",
        "data":  alarm_rows
    })

    if alarm_rows:
        # ✅ 기준건수 이상 반복되는 알람 요약 (관리화면 설정에 따라 자동 매뉴얼 검색 포함)
        manual_component = check_repeated_alarm_manual(alarm_rows, fac_code)
        if manual_component:
            result["components"].append(manual_component)

    # ── bot_mst_* 기준정보 (설비 → 패턴 → 제품 → 거래처) ──
    fac_info = get_facility_info(fac_code)
    if fac_info:
        result["components"].append({
            "type": "master_info", "title": "설비 정보", "data": _row_to_display_list(fac_info)
        })

    ptrn_code = w.get("ptrn_code")
    if ptrn_code:
        pattern_rows = get_pattern(fac_code, ptrn_code=ptrn_code)
        if pattern_rows:
            result["components"].append({
                "type": "master_info", "title": "처리 패턴", "data": _row_to_display_list(pattern_rows[0])
            })

    prod_code    = w.get("prod_code")
    product_info = get_product_info(prod_code)
    if product_info:
        result["components"].append({
            "type": "master_info", "title": "제품 정보", "data": _row_to_display_list(product_info)
        })

    # 거래처 — 보통 product.corp_code 경유, 간혹 work/product에 corp_code가 직접 있는 경우도 대비
    corp_code = (product_info or {}).get("corp_code") or w.get("corp_code")
    corp_info = get_corp_info(corp_code)
    if corp_info:
        result["components"].append({
            "type": "master_info", "title": "거래처 정보", "data": _row_to_display_list(corp_info)
        })

    # 출고이력 (테이블/데이터가 있을 때만)
    out_rows = get_out_history(lot_no)
    if out_rows:
        result["components"].append({
            "type": "out_table", "title": "출고 이력", "data": out_rows
        })

    result["answer"] = generate_db_answer(f"{lot_no} 로트의 처리정보/온도/알람/기준정보 요약", w)
    return result

# =============================================
# LLM으로 답변 생성
# =============================================
def generate_db_answer(question: str, data: dict) -> str:
    from app.core.ollama import chat_with_ollama

    prompt = f"""반드시 한국어로만 답변하세요.
마크다운 기호(**,## 등)는 절대 사용하지 마세요.
수치 데이터는 정확하게 그대로 사용하세요.
work_end(종료시간) 값이 있으면 "예상", "추정" 같은 추측성 표현을 쓰지 말고
그냥 "종료 시간"이라고 사실 그대로 말하세요.

사용자 질문: {question}

조회 결과:
{data}

위 데이터를 보기 좋게 정리해서 한국어로 답변해주세요.
데이터가 여러 개면 가장 최근 1건을 기준으로 요약해주세요."""

    return chat_with_ollama(prompt)

# =============================================
# 메인 DB 조회 함수
# =============================================
def db_chat(question: str, fac_code: int = None) -> dict:
    lot_no     = extract_lot_no(question)
    query_types = detect_query_type(question)

    print(f"[DB] 질문: {question} / 유형: {query_types} / fac_code: {fac_code} / LOT: {lot_no}")

    result = {
        "answer":     None,
        "lot_no":     lot_no,
        "chart_type": None,
        "chart_data": None,
        "table_data": None,
        "components": []
    }

    if not fac_code:
        result["answer"] = "설비가 선택되지 않았습니다."
        return result

    # ── ✅ 최근 작업/로트 목록 (선택형) ──────
    #    "최근에 처리한 작업정보/로트정보/제품" 같은 질문은
    #    1건 상세를 바로 보여주지 않고, 최근 10건 목록을 보여준 뒤
    #    사용자가 선택하면 /chat/lot/select에서 상세정보를 보여준다.
    if is_recent_lot_list_query(question):
        lots = get_recent_lots(fac_code, limit=10)
        if lots:
            rows = [{
                "work_code": r.get("work_code"),
                "lot_no":    r.get("lot_no"),
                "prod_code": r.get("prod_code"),
                "work_strt": str(r.get("work_strt")) if r.get("work_strt") else None,
                "work_end":  str(r.get("work_end"))  if r.get("work_end")  else None,
                "status":    "진행중" if r.get("work_end") is None else "완료",
                "alarm_count": r.get("alarm_count") or 0
            } for r in lots]
            result["components"].append({
                "type":  "lot_select_table",
                "title": "최근 작업 이력 (선택하면 상세정보를 보여드려요)",
                "data":  rows
            })
            # 리스트 위에 별도 텍스트 답변 없이, 목록 컴포넌트만 바로 보여준다
            # (LLM으로 다듬으면 실제 목록 내용을 모른 채 지어낼 수 있어서 아예 비워둠)
            result["answer"] = ""
            return result

    # ── 작업이력 조회 ──────────────────────
    if "work" in query_types or lot_no:
        work_comments = get_work_comments(fac_code)
        work_rows     = get_recent_work(fac_code, lot_no=lot_no, limit=1)

        if work_rows:
            formatted = format_work_data(work_rows, work_comments)
            result["answer"]    = generate_db_answer(question, formatted)
            result["lot_no"]    = work_rows[0].get("lot_no") or lot_no
            result["work_code"] = work_rows[0].get("work_code")
            result["work_strt"] = work_rows[0].get("work_strt")
            result["work_end"]  = work_rows[0].get("work_end")

            # 작업 조건 테이블
            if formatted[0]["conditions"]:
                result["components"].append({
                    "type":  "work_table",
                    "title": "작업 처리조건",
                    "data":  formatted[0]["conditions"]
                })

    # ── 알람 조회 ──────────────────────────
    if "alarm" in query_types:
        alarm_rows = get_alarms(
            fac_code,
            start_dt=result.get("work_strt"),
            end_dt=result.get("work_end") or datetime.now(),
            limit=20
        )
        result["components"].append({
            "type":  "alarm_table",
            "title": "알람 이력",
            "data":  alarm_rows
        })
        result["chart_type"] = "alarm_table"
        result["table_data"] = alarm_rows
        if not result["answer"]:
            result["answer"] = generate_db_answer(question, alarm_rows) if alarm_rows else "해당 기간에 발생된 알람이 없습니다."

    # ── 온도 조회 ──────────────────────────
    if "temp" in query_types:
        temp_comments = get_temp_comments(fac_code)
        date_range = extract_date_range(question)

        if date_range:
            # ✅ 질문에서 날짜(+시간범위)가 특정된 경우 — 그 구간만 정확히 조회.
            #    데이터가 없으면 "최근 데이터로 대체" 하지 않고, 없다고 명확히 답한다.
            start_dt, end_dt = date_range
            temp_rows = get_temp_history_range(fac_code, start_dt, end_dt, limit=500)

            same_day = start_dt.date() == end_dt.date()
            range_label = (
                f"{start_dt.strftime('%Y-%m-%d %H:%M')} ~ {end_dt.strftime('%H:%M')}"
                if same_day else
                f"{start_dt.strftime('%Y-%m-%d %H:%M')} ~ {end_dt.strftime('%Y-%m-%d %H:%M')}"
            )

            if temp_rows:
                chart_data = format_temp_for_chart(temp_rows, temp_comments)
                result["components"].append({
                    "type":  "temp_chart",
                    "title": f"온도 추이 ({range_label})",
                    "data":  chart_data
                })
                result["chart_type"] = "temperature"
                result["chart_data"] = chart_data
                if not result["answer"]:
                    result["answer"] = f"{range_label} 온도 데이터 {len(temp_rows)}건을 조회했습니다."
            else:
                # ✅ 해당 구간에 데이터가 없으면 차트를 아예 붙이지 않는다
                if not result["answer"]:
                    result["answer"] = f"{range_label} 구간에는 온도 데이터가 없습니다."

        else:
            # 날짜가 특정되지 않은 일반적인 질문 ("온도 추이 보여줘") → 기존 방식 유지
            temp_rows = get_temp_history(fac_code, hours=24, limit=100)

            used_fallback = False
            if not temp_rows:
                temp_rows = get_recent_temp_any_time(fac_code, limit=100)
                used_fallback = True

            if temp_rows:
                chart_data = format_temp_for_chart(temp_rows, temp_comments)
                chart_title = "온도 추이 (최근 데이터 기준)" if used_fallback else "온도 추이"
                result["components"].append({
                    "type":  "temp_chart",
                    "title": chart_title,
                    "data":  chart_data
                })
                result["chart_type"] = "temperature"
                result["chart_data"] = chart_data
                if not result["answer"]:
                    note = " (24시간 이내 데이터가 없어 최신 데이터로 대체함)" if used_fallback else ""
                    result["answer"] = f"온도 데이터 {len(temp_rows)}건을 조회했습니다.{note}"

    # ── 패턴 조회 ──────────────────────────
    if "pattern" in query_types:
        work_rows = get_recent_work(fac_code, lot_no=lot_no, limit=1)
        ptrn_code = work_rows[0].get("ptrn_code") if work_rows else None

        pattern_rows = get_pattern(fac_code, ptrn_code=ptrn_code)
        if pattern_rows:
            result["components"].append({
                "type":  "pattern_table",
                "title": "처리 패턴",
                "data":  pattern_rows
            })
            if not result["answer"]:
                result["answer"] = generate_db_answer(question, pattern_rows)

    # ── ✅ 생산현황 질의 (예: "지금 어떤 제품 생산중이야?") ──────────
    # "온도"/"알람" 단어가 질문에 없어도, 진행중인 로트 기준으로
    # 로트정보 → 온도추이(로트 시작~현재) → 알람이력 → (반복알람 시) 매뉴얼 원인까지 자동으로 엮어서 보여준다.
    if is_production_status_query(question):
        current_lot = get_current_lot(fac_code)

        if current_lot:
            cur_lot_no  = current_lot.get("lot_no")
            work_code   = current_lot.get("work_code")
            lot_start   = current_lot.get("work_strt")
            lot_end     = current_lot.get("work_end")   # None이면 진행중

            result["lot_no"]    = cur_lot_no or result["lot_no"]
            result["work_code"] = work_code

            result["components"].append({
                "type":  "lot_info",
                "title": "진행중인 로트",
                "data": {
                    "lot_no":       cur_lot_no,
                    "prod_code":    current_lot.get("prod_code"),
                    "work_strt":    str(lot_start) if lot_start else None,
                    "in_progress":  lot_end is None
                }
            })

            # ① 로트 시작시간부터 현재까지 온도 추이
            if lot_start:
                elapsed_hours = int((datetime.now() - lot_start).total_seconds() // 3600) + 1
                hours_span = max(1, elapsed_hours)
            else:
                hours_span = 24

            temp_comments = get_temp_comments(fac_code)
            temp_rows     = get_temp_history(fac_code, hours=hours_span, limit=500)
            if temp_rows:
                chart_data = format_temp_for_chart(temp_rows, temp_comments)
                result["components"].append({
                    "type":  "temp_chart",
                    "title": "온도 추이 (로트 시작 ~ 현재)",
                    "data":  chart_data
                })
                result["chart_type"] = "temperature"
                result["chart_data"] = chart_data

            # ② 같은 로트 기간의 알람 이력
            alarm_rows = get_alarms(fac_code, start_dt=lot_start, end_dt=lot_end or datetime.now(), limit=50)
            result["components"].append({
                "type":  "alarm_table",
                "title": "알람 이력",
                "data":  alarm_rows
            })

            if alarm_rows:
                # ③ 기준건수 이상 반복되는 알람 요약 (관리화면 설정에 따라 자동 매뉴얼 검색 포함)
                manual_component = check_repeated_alarm_manual(alarm_rows, fac_code)
                if manual_component:
                    result["components"].append(manual_component)

            if not result["answer"]:
                result["answer"] = generate_db_answer(question, current_lot)

    # 답변 없으면 None 반환
    if not result["answer"]:
        return None

    return result