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


def extract_month_range(question: str, now: datetime = None):
    """'9월에 생산한 로트는 몇건?'처럼 특정 일자 없이 '월'만 언급된 질문에서
       (그 달의 시작, 다음달 시작) 튜플을 반환. 실패 시 None.
       ⚠️ extract_date_range()가 먼저 "9월 3일"같은 특정일자를 잡아내므로,
          이 함수는 그게 실패했을 때(=일자가 없을 때)만 호출해야 함."""
    if now is None:
        now = datetime.now()

    m = re.search(r'(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월', question)
    if not m:
        return None

    year  = int(m.group(1)) if m.group(1) else now.year
    month = int(m.group(2))
    try:
        start_dt = datetime(year, month, 1)
    except ValueError:
        return None

    if month == 12:
        end_dt = datetime(year + 1, 1, 1)
    else:
        end_dt = datetime(year, month + 1, 1)
    return (start_dt, end_dt)

# =============================================
# ✅ "9월에 생산한 로트는 몇건?"처럼 개수/건수를 묻는 로트 질문인지 감지
# =============================================
LOT_COUNT_HINTS = ["몇 건", "몇건", "몇 개", "몇개", "건수", "개수"]
LOT_COUNT_CONTEXT_WORDS = ["로트", "생산", "작업"]

def is_lot_count_query(question: str) -> bool:
    """'로트/생산' 문맥이 같이 있어야 함 — 안 그러면 '알람 몇 건이야?' 같은
       알람 개수 질문까지 로트 개수로 잘못 잡아채는 문제가 있어서 방어함"""
    has_count_hint = any(h in question for h in LOT_COUNT_HINTS)
    has_lot_context = any(w in question for w in LOT_COUNT_CONTEXT_WORDS)
    has_alarm_word = "알람" in question
    return has_count_hint and has_lot_context and not has_alarm_word


def get_lot_count(fac_code, start_dt: datetime, end_dt: datetime) -> int:
    """지정된 기간(work_strt 기준) 안의 로트 총 건수"""
    rows = execute_query(
        "SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_prc_work "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' AND work_strt >= :start_dt AND work_strt < :end_dt",
        {"fac_code": fac_code, "start_dt": start_dt, "end_dt": end_dt}
    )
    return rows[0]["cnt"] if rows else 0


def get_lot_count_by_date(fac_code, start_dt: datetime, end_dt: datetime) -> list:
    """지정된 기간 안에서 날짜별 로트 건수 (work_strt 날짜 기준 집계)"""
    return execute_query(
        "SELECT DATE(work_strt) AS d, COUNT(*) AS cnt FROM ez_bot_mes.bot_prc_work "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' AND work_strt >= :start_dt AND work_strt < :end_dt "
        "GROUP BY DATE(work_strt) ORDER BY d ASC",
        {"fac_code": fac_code, "start_dt": start_dt, "end_dt": end_dt}
    )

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
   - fac_code: 설비코드
   - lot_no: LOT번호
   - in_date: 입고일자
   - in_name: 담당자
   - in_amnt: 수량
   - in_danw: 단위
   - in_jung: 중량

7. bot_prc_out: 출고이력
   - out_code: 출고코드 (PK)
   - fac_code: 설비코드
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

10. bot_prc_spc: 경도 검사 (SPC)
   - spc_code: 검사코드 / fac_code: 설비코드 / work_code, lot_no, prod_code
   - insp_type: 검사구분 / insp_dt: 측정일시
   - surf_hrc_1~3, surf_hrc_avg: 표면경도(HRC) / core_hrc: 심부경도 / ecd_mm: 유효경화깊이
   - judge: OK/NG / ng_reason / inspector
   - surf_hrc_min·max, core_hrc_min·max, ecd_min·max: 제품 경도 기준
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
# ✅ "제품명만 입력" 감지 — "알람"/"제품" 같은 힌트 단어 없이, 그냥 제품명/코드만
#    프롬프트에 입력한 경우를 위함. 짧은 텍스트인지 먼저 걸러내고(오탐 방지),
#    실제로 그 텍스트가 존재하는 제품과 일치하는지는 DB로 확인한다.
# =============================================
_PRODUCT_QUERY_EXCLUDE_HINTS = ["알람", "온도", "조치", "해결", "대응", "대처", "매뉴얼", "faq", "FAQ"]

def is_possible_product_query(question: str) -> bool:
    """다른 명확한 의도(알람/온도/조치방법 등)가 없고, 길이도 제품명/코드 수준으로
       짧은 입력인지 1차로 걸러냄 — 진짜 매칭 여부는 find_matching_product_code로 확인."""
    q = question.strip()
    if not q or len(q) > 30:
        return False
    if any(h in q for h in _PRODUCT_QUERY_EXCLUDE_HINTS):
        return False
    return True


def find_matching_product_code(fac_code, keyword: str):
    """제품명/코드(keyword)로 LIKE 매칭되는 게 하나라도 있으면 그 대표 prod_code를 반환.
       없으면 None — 이 경우 제품 질문이 아니라고 보고 평소 로직(RAG 등)으로 넘어간다."""
    rows = execute_query(
        "SELECT DISTINCT prod_code FROM ez_bot_mes.bot_prc_work "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' AND prod_code LIKE :kw LIMIT 1",
        {"fac_code": fac_code, "kw": f"%{keyword}%"}
    )
    return rows[0]["prod_code"] if rows else None

# =============================================
# ✅ "유조 온도 저하 조치방법 알려줘"처럼 알람/증상에 대한 조치방법을 묻는 질문 감지
#    → 실시간 DB(온도/알람 등) 조회가 아니라, 사용자매뉴얼 문서 검색(RAG)으로 가야 함.
#    ⚠️ 이런 질문에 "온도"/"알람" 같은 단어가 섞여있으면 is_db_query()가 True를
#       반환해서 엉뚱하게 온도차트/알람표를 만들어버리고, 그 컴포넌트 때문에
#       진짜 필요한 매뉴얼 답변이 통째로 밀려나는 문제가 있었음(실제로 확인됨).
#    이 질문으로 판별되면 DB 조회 자체를 건너뛰어서, 매뉴얼 검색 결과만 쓰이게 함.
#    ✅ "왜/원인/이유" 계열도 여기 포함 — "자주 발생하는데 왜 그런거야?"도 매뉴얼(RAG)로
#       가야 하는데, 원래는 "조치방법" 계열 표현만 잡고 있어서 놓치고 있었음(실제로 확인됨).
# =============================================
REMEDY_HINTS = [
    "조치방법", "조치 방법", "조치사항", "조치", "대응방법", "대응 방법",
    "해결방법", "해결 방법", "어떻게 조치", "어떻게 대응", "어떻게 해결",
    "어떻게 대처", "대처방법", "대처 방법",
    "왜 그런", "왜그런", "왜 그래", "왜그래", "원인", "이유가", "이유는"
]

def is_remedy_query(question: str) -> bool:
    return any(h in question for h in REMEDY_HINTS)


def extract_remedy_subject(question: str) -> str:
    """'중간문 LS 이상 조치방법 알려줘'에서 '중간문 LS 이상'을 추출.
       ⚠️ "조치방법" 질문엔 "알람"이라는 단어 자체가 없는 경우가 많아서
          (알람명 뒤에 바로 "조치방법"이 오지, "알람"이 안 붙는 경우가 흔함),
          extract_alarm_keyword()가 못 잡는 케이스가 있었음(실제로 확인됨).
          이 함수는 "조치방법/해결방법/대응방법" 같은 표현 앞의 어구를 직접 잡는다.
       매뉴얼(RAG) 검색 시, "조치방법 알려줘"까지 통째로 검색어에 들어가면 관련
       문서를 못 찾는 경우가 있어서, 이걸로 순수 증상/알람명만 뽑아 검색어로 씀.
       ✅ "침탄2실 온도 저하 알람이 자주 발생하는데 왜 그런거야?"처럼 "왜/원인" 앞에
          "이/가 자주 발생하는데" 같은 문구가 낀 경우, 이 정규식(조치방법 계열 전용)으로는
          못 잡으므로 실패하면 None을 반환 — 호출부(chat.py)에서 extract_alarm_keyword()로
          다시 시도하도록 되어있음."""
    q = _strip_date_phrases(question)
    m = re.search(
        r'([\S ]+?)\s*(?:에\s*대한|에\s*대해|의)?\s*'
        r'(?:조치방법|조치\s*방법|조치사항|대응방법|대응\s*방법|'
        r'해결방법|해결\s*방법|대처방법|대처\s*방법|조치|대응|해결|대처)',
        q
    )
    if m:
        kw = m.group(1).strip()
        if kw and kw not in _KEYWORD_EXCLUDE:
            return kw
    return None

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
# ✅ "많이 발생한 알람은?"처럼 횟수/빈도를 묻는 알람 질문인지 감지
#    → 개별 발생이력 대신, 알람명별 발생건수를 집계해서 보여줌
# =============================================
ALARM_FREQUENCY_HINTS = ["많이", "자주", "횟수", "몇 번", "몇번", "몇 회", "몇회", "몇 건", "몇건", "빈도"]

def is_alarm_frequency_query(question: str) -> bool:
    return any(h in question for h in ALARM_FREQUENCY_HINTS)

# =============================================
# ✅ "반복 알람이력", "반복된 알람" 같은 질문 감지
#    → 로트선택 상세화면에서 쓰던 것과 동일한 repeated_alarm_summary 컴포넌트로 답변
#    (리스트로 보여주고, 확대(모달)에서 행을 누르면 매뉴얼 원인/조치가 펼쳐짐 —
#     프론트엔드(RepeatedAlarmList)는 이미 이 형태를 지원하고 있어서 그대로 재사용)
# =============================================
REPEATED_ALARM_HINTS = ["반복 알람", "반복알람", "반복된 알람", "반복되는 알람"]

def is_repeated_alarm_query(question: str) -> bool:
    return any(h in question for h in REPEATED_ALARM_HINTS)

# =============================================
# ✅ "지금 발생한 알람은 뭐가 있어?" 같은, SCADA 실시간 알람상태 질문 감지
#    (일반 프롬프트에서 물어봐도 answer_equipment_status()로 라우팅하기 위함 — chat.py에서 씀)
# =============================================
CURRENT_ALARM_STATUS_HINTS = ["지금", "현재", "실시간"]

def is_current_alarm_status_query(question: str) -> bool:
    """'지금/현재/실시간' + '알람'이 같이 있고, 조치방법/원인 질문은 아닐 때만 True.
       ⚠️ is_remedy_query와 겹치면 안 됨 — "지금 알람 조치방법"처럼 섞인 질문은
          조치방법(RAG)이 우선이어야 하므로, 그쪽에서 먼저 걸러진 뒤에도 남는 것만 여기로 옴."""
    if is_remedy_query(question):
        return False
    has_time_hint = any(h in question for h in CURRENT_ALARM_STATUS_HINTS)
    has_alarm_word = "알람" in question or "경보" in question
    return has_time_hint and has_alarm_word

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
          AND w.work_strt <= NOW()          -- 2026-12-07: 시작 시각이 지금보다 뒤인(계획) 로트는 빼기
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
# ✅ 메인화면용 — 오늘 로트 "총" 건수 (top-5 샘플이 아니라 진짜 개수)
# =============================================
def get_today_lot_count(fac_code) -> int:
    """오늘(work_strt 날짜 기준) 생산된 로트의 총 건수"""
    rows = execute_query(
        "SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_prc_work "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' AND DATE(work_strt) = CURDATE() AND work_strt <= NOW()",
        {"fac_code": fac_code}
    )
    return rows[0]["cnt"] if rows else 0

# =============================================
# ✅ 메인화면용 — 지금 이 순간 "진행중"(종료 안 된)인 로트 개수
# =============================================
def get_active_lot_count(fac_code) -> int:
    """현재 진행중(work_end가 NULL인) 로트 개수"""
    rows = execute_query(
        "SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_prc_work "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' AND work_end IS NULL",
        {"fac_code": fac_code}
    )
    return rows[0]["cnt"] if rows else 0

# =============================================
# ✅ 메인화면용 — 지금 발생중(해제 안 된)인 알람 개수
#    status='Y'가 곧 미해제 상태 (clear_dt가 없는 것과 사실상 동일한 의미로 씀)
# =============================================
def get_active_alarm_count(fac_code) -> int:
    """현재 발생중(해제되지 않은) 알람 개수
       ⚠️ status 컬럼은 MES 매핑이 안 됐거나 값이 안 정확할 수 있어서,
          발생시각(alarm_dt)은 있고 해제시각(clear_dt)은 없는 것으로 직접 판단함"""
    rows = execute_query(
        "SELECT COUNT(*) AS cnt FROM ez_bot_mes.bot_prc_alarm "
        "WHERE fac_code = :fac_code AND use_yn = 'Y' "
        "AND alarm_dt IS NOT NULL AND clear_dt IS NULL",
        {"fac_code": fac_code}
    )
    return rows[0]["cnt"] if rows else 0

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


def get_top_alarms_in_range(fac_code, start_dt: datetime, end_dt: datetime, limit: int = 10) -> list:
    """지정된 기간 안에서 발생건수가 가장 많은 알람 top N (alarm_nm 기준 집계) —
       "9월 2일 많이 발생한 알람은?"처럼 질문에 날짜가 특정된 경우에 씀"""
    sql = """
        SELECT alarm_nm, COUNT(*) AS cnt, MAX(alarm_dt) AS last_dt
        FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND alarm_dt BETWEEN :start_dt AND :end_dt
          AND use_yn = 'Y' AND alarm_nm IS NOT NULL
        GROUP BY alarm_nm
        ORDER BY cnt DESC
        LIMIT :limit
    """
    return execute_query(sql, {"fac_code": fac_code, "start_dt": start_dt, "end_dt": end_dt, "limit": limit})

# =============================================
# ✅ 대시보드에서 특정 알람을 선택했을 때 상세정보 조회
#    (최근 발생이력 + 반복되면 매뉴얼 안내까지)
# =============================================
def get_alarm_detail(fac_code, alarm_nm: str, days: int = 7, limit: int = 50, session_id: str = None):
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
            manual_text = rag_chat(f"{alarm_nm} 알람의 원인과 조치방법", docs, session_id=session_id)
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
#    ✅ today_lot_count/active_alarm_count는 메인화면 설비 카드용 (top-5 샘플이 아니라 진짜 집계값)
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
        "today_lot_count":    get_today_lot_count(fac_code),
        "active_lot_count":   get_active_lot_count(fac_code),
        "active_alarm_count": get_active_alarm_count(fac_code),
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
# =============================================
# ✅ "M744알람이 발생한 이력", "침탄관련 알람", "처리품이상알람",
#    "본실 FAN 이상알람" 같은 질문에서 알람명 키워드를 추출 — 부분일치(LIKE)로
#    그 알람만 필터링해서 보여주기 위함
# =============================================
_KEYWORD_EXCLUDE = {"이", "그", "저", "무슨", "어떤", "발생한", "발생된", "발생하는", "발생", "생긴"}

def _strip_date_phrases(question: str) -> str:
    """알람/제품 키워드 추출 전에, 질문에서 날짜/기간을 나타내는 부분과, 실제 알람명이
       아닌 필러(설명용) 표현을 미리 제거함.
       ⚠️ 이게 없으면 "9월 2일부터 5일까지 본실 FAN 이상알람"에서 "본실 FAN"이
          날짜 문구 뒤에 붙어있다는 이유로 통째로 놓치고, "이상"만 잘못 잡히는
          문제가 있었음(실제로 확인됨 — "본실 FAN 이상" 대신 "이상"만 추출됨).
       ⚠️ "9월 2일부터 5일까지의 알람내용 중 본실 FAN 이상 알람이력"처럼 "알람"이
          문장에 두 번(필러+실제알람명) 나오는 경우, 앞쪽 필러("알람내용 중")에
          걸려서 "의"만 잘못 잡히는 문제도 있었음(실제로 확인됨) — 필러 표현도 같이 제거."""
    q = question
    # "N월 N일부터 N일까지" / "N월 N일부터 N월 N일까지" 같은 기간 표현 (뒤에 붙는 조사도 같이 제거)
    q = re.sub(r'\d{1,2}\s*월\s*\d{1,2}\s*일\s*부터\s*(?:\d{1,2}\s*월\s*)?\d{1,2}\s*일\s*까지\s*(?:의|에는|에서|에)?', ' ', q)
    # 단일 날짜 "N월 N일", "N년 N월 N일" (뒤에 붙는 조사도 같이 제거 — "9월 3일에" 등)
    q = re.sub(r'(?:\d{4}\s*년\s*)?\d{1,2}\s*월\s*\d{1,2}\s*일\s*(?:의|에는|에서|에)?', ' ', q)
    # "N월에" (월 단위)
    q = re.sub(r'(?:\d{4}\s*년\s*)?\d{1,2}\s*월(?:에는|에서|에)?(?!\s*\d)', ' ', q)
    # 상대적 날짜 (뒤에 붙는 조사도 같이 제거)
    q = re.sub(r'(?:그저께|그제|어제|오늘|내일)\s*(?:에는|에서|에)?', ' ', q)
    # ✅ "알람내용 중", "알람 목록 중"처럼 실제 알람명이 아닌 필러(설명용) 표현 제거
    q = re.sub(r'알람\s*(?:내용|목록|리스트)?\s*중', ' ', q)
    return q


def extract_alarm_keyword(question: str) -> str:
    """'관련' 연결어가 있으면(침탄관련 알람) 그 앞 어구, 없으면 '알람'에 바로 붙는
       어구(M744알람, 처리품이상알람, 본실 FAN 이상알람)를 키워드로 추출.
       날짜 문구는 미리 걷어내고 찾아서, "본실 FAN 이상"처럼 공백이 섞인 여러 단어도
       제대로 캡처됨. 못 찾으면 None."""
    q = _strip_date_phrases(question)
    m = re.search(r'([\S ]+?)\s*관련\s*알람', q)
    if m:
        kw = m.group(1).strip()
        if kw and kw not in _KEYWORD_EXCLUDE:
            return kw
    m = re.search(r'([\S ]+?)알람', q)
    if m:
        kw = m.group(1).strip()
        if kw and kw not in _KEYWORD_EXCLUDE:
            return kw
    return None


def extract_product_keyword(question: str) -> str:
    """알람과 동일한 방식 — '관련 제품' 또는 '제품'에 바로 붙는 어구(공백 포함)를 추출"""
    q = _strip_date_phrases(question)
    m = re.search(r'([\S ]+?)\s*관련\s*제품', q)
    if m:
        kw = m.group(1).strip()
        if kw and kw not in _KEYWORD_EXCLUDE:
            return kw
    m = re.search(r'([\S ]+?)제품', q)
    if m:
        kw = m.group(1).strip()
        if kw and kw not in _KEYWORD_EXCLUDE:
            return kw
    return None


def get_alarms_by_name_like(fac_code, keyword: str, start_dt: datetime = None,
                             end_dt: datetime = None, limit: int = 50) -> list:
    """알람명(alarm_nm)에 keyword가 포함된 이력을 기간 내에서 조회 (부분일치)"""
    sql = """
        SELECT alarm_code, alarm_dt, alarm_cd, alarm_nm,
               CASE WHEN status = 'Y' THEN '발생중' ELSE '해제' END AS status,
               clear_dt
        FROM ez_bot_mes.bot_prc_alarm
        WHERE fac_code = :fac_code AND use_yn = 'Y' AND alarm_nm LIKE :keyword
    """
    params = {"fac_code": fac_code, "keyword": f"%{keyword}%", "limit": limit}
    if start_dt and end_dt:
        sql += " AND alarm_dt BETWEEN :start_dt AND :end_dt"
        params["start_dt"] = start_dt
        params["end_dt"] = end_dt
    sql += " ORDER BY alarm_dt DESC LIMIT :limit"
    return execute_query(sql, params)


def get_lots_by_product_like(fac_code, keyword: str, start_dt: datetime = None,
                              end_dt: datetime = None, limit: int = 50, exact: bool = False) -> list:
    """제품명(prod_code)에 keyword가 포함된 로트를 기간 내에서 조회.
       ⚠️ exact=True면 정확히 일치(=)하는 것만 — "정확한 제품명을 압니다"라고
          답한 경우엔 LIKE로 느슨하게 찾으면 엉뚱한 제품까지 섞여서, 대신 정확히
          일치하는지만 확인하고 없으면 "다시 확인해주세요"로 안내하기 위함."""
    if exact:
        cond = "prod_code = :keyword"
        kw_param = keyword
    else:
        cond = "prod_code LIKE :keyword"
        kw_param = f"%{keyword}%"

    sql = f"""
        SELECT work_code, lot_no, prod_code, work_strt, work_end
        FROM ez_bot_mes.bot_prc_work
        WHERE fac_code = :fac_code AND use_yn = 'Y' AND {cond}
    """
    params = {"fac_code": fac_code, "keyword": kw_param, "limit": limit}
    if start_dt and end_dt:
        sql += " AND work_strt BETWEEN :start_dt AND :end_dt"
        params["start_dt"] = start_dt
        params["end_dt"] = end_dt
    sql += " ORDER BY work_strt DESC LIMIT :limit"
    return execute_query(sql, params)


def search_products_by_filter(fac_code, start_dt: datetime, end_dt: datetime,
                               corp_like: str = None, prod_like: str = None, limit: int = 50) -> list:
    """기간(work_strt 기준) 안에 실제로 로트가 있었던 제품을, 거래처명/제품명
       LIKE 조건으로 검색 — 결과는 제품 단위로 묶어서 반환(거래처명 포함).
       bot_mst_product/bot_mst_corp를 조인해서 거래처명을 붙임.
       ⚠️ 실제 컬럼명은 라벨 없는 범용 컬럼(prd_val_001=제품명, corp_val_001=거래처명) —
          결과 키는 그대로 prod_name/corp_name으로 별칭 붙여서 프론트엔드는 안 건드림."""
    conditions = ["w.fac_code = :fac_code", "w.use_yn = 'Y'",
                  "w.work_strt >= :start_dt", "w.work_strt < :end_dt"]
    params = {"fac_code": fac_code, "start_dt": start_dt, "end_dt": end_dt, "limit": limit}

    if corp_like:
        conditions.append("c.corp_val_001 LIKE :corp_like")
        params["corp_like"] = f"%{corp_like}%"
    if prod_like:
        conditions.append("(p.prd_val_001 LIKE :prod_like OR w.prod_code LIKE :prod_like)")
        params["prod_like"] = f"%{prod_like}%"

    where_clause = " AND ".join(conditions)
    sql = f"""
        SELECT DISTINCT w.prod_code, p.prd_val_001 AS prod_name, c.corp_val_001 AS corp_name
        FROM ez_bot_mes.bot_prc_work w
        LEFT JOIN ez_bot_mes.bot_mst_product p ON w.prod_code = p.prod_code
        LEFT JOIN ez_bot_mes.bot_mst_corp c ON p.corp_code = c.corp_code
        WHERE {where_clause}
        ORDER BY p.prd_val_001, w.prod_code
        LIMIT :limit
    """
    return execute_query(sql, params)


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

# 온도 표의 값 칸 (temp_val_001 ~ 050) — 설비마다 쓰는 칸 수가 다르다(메시벨트로 24칸)
TEMP_COL_NAMES = [f"temp_val_{i:03d}" for i in range(1, 51)]
TEMP_COLS_SQL = ", ".join(TEMP_COL_NAMES)

# =============================================
# 온도 이력 조회
# =============================================
def get_temp_history(fac_code: int, work_code: int = None,
                     hours: int = 24, limit: int = 100) -> list:
    """설비별 온도이력 조회 — 최근 hours 시간 중 가장 최근 limit 건을 오래된 순으로.
    2026-12-07: 지금 이후(미래) 행 제외, temp_val_001~050 전부 (메시벨트로는 24칸까지 씀)."""
    sql = f"""
        SELECT * FROM (
            SELECT id, measured_dt, {TEMP_COLS_SQL}
            FROM ez_bot_mes.bot_prc_temp
            WHERE fac_code    = :fac_code
              AND use_yn      = 'Y'
              AND measured_dt >= DATE_SUB(NOW(), INTERVAL :hours HOUR)
              AND measured_dt <= NOW()
            ORDER BY measured_dt DESC, id DESC
            LIMIT :limit
        ) t
        ORDER BY measured_dt ASC, id ASC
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
    """시간 제한 없이 최신 온도이력 N건을 조회 (오래된 순으로 정렬해서 반환 → 차트용). 미래 행 제외."""
    sql = f"""
        SELECT * FROM (
            SELECT id, measured_dt, {TEMP_COLS_SQL}
            FROM ez_bot_mes.bot_prc_temp
            WHERE fac_code = :fac_code AND use_yn = 'Y' AND measured_dt <= NOW()
            ORDER BY measured_dt DESC, id DESC
            LIMIT :limit
        ) t
        ORDER BY measured_dt ASC, id ASC
    """
    return execute_query(sql, {"fac_code": fac_code, "limit": limit})

# =============================================
# ✅ 특정 날짜/시간 범위로 온도 조회 (질문에서 파싱된 날짜 사용)
# =============================================
def get_temp_history_range(fac_code: int, start_dt: datetime, end_dt: datetime, limit: int = 500) -> list:
    """지정된 시작~종료 시각 사이의 온도이력 조회 (시간 범위를 벗어나면 폴백 없이 빈 결과 반환). 미래 행 제외."""
    sql = f"""
        SELECT id, measured_dt, {TEMP_COLS_SQL}
        FROM ez_bot_mes.bot_prc_temp
        WHERE fac_code = :fac_code AND use_yn = 'Y'
          AND measured_dt BETWEEN :start_dt AND :end_dt
          AND measured_dt <= NOW()
        ORDER BY measured_dt ASC, id ASC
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
_SETPOINT_LABEL = re.compile(r"설정값|설정 값|(?<![A-Za-z])(SV|SP)(?![A-Za-z])")


def format_temp_for_chart(temp_rows: list, comments: dict) -> dict:
    """온도 데이터를 차트 형식으로 변환 (컨트롤러별 scale_factor 보정 적용)

    2026-12-07 수정 — 선이 차트 밖(오른쪽)으로 나가던 문제:
      예전엔 같은 시각 행이 여러 개거나 칸이 비면 선마다 점 개수가 시각 개수와 달라져
      x 위치가 밀렸다. 이제 시각마다 한 칸 — 같은 시각 여러 행은 먼저 들어온 행(id 작은 쪽) 값을 쓰고,
      값이 없는 시각은 null 로 채워 모든 선의 길이를 categories 와 같게 맞춘다.
      지금 이후(미래) 시각은 뺀다. 칸은 코멘트에 등록된 칸(정렬 순서) + 코멘트 없이 값만 있는 칸."""
    now = datetime.now()
    by_dt = {}
    order = []
    for row in sorted(temp_rows, key=lambda r: (str(r.get("measured_dt", "")), r.get("id") or 0)):
        mdt = row.get("measured_dt")
        if isinstance(mdt, datetime) and mdt > now:
            continue
        dt = str(mdt or "")
        if dt not in by_dt:
            by_dt[dt] = {}
            order.append(dt)
        slot = by_dt[dt]
        for k, v in row.items():
            if k.startswith("temp_val_") and v is not None and k not in slot:
                slot[k] = v

    used = {k for slot in by_dt.values() for k in slot}
    cols = [c for c in comments if c in used] + sorted(c for c in used if c not in comments)
    # ✅ 2026-12-08 사용자 요청 "챗봇 온도추이는 현재값만": 설정값(SV·SP) 칸은 선으로 그리지 않는다
    cols = [c for c in cols if not _SETPOINT_LABEL.search(str((comments.get(c) or {}).get("col_comment") or ""))]

    series = {}
    for col in cols:
        c = comments.get(col) or {}
        label = c.get("col_comment") or col
        unit = c.get("col_unit") or "℃"
        scale = float(c.get("scale_factor") or 1)
        if label in series:                       # 같은 이름이 두 칸이면 칸 이름을 붙여 구분
            label = f"{label} ({col})"
        data = []
        for dt in order:
            v = by_dt[dt].get(col)
            try:
                data.append(None if v is None else round(float(v) * scale, 4))
            except (TypeError, ValueError):
                data.append(None)
        series[label] = {"name": label, "unit": unit, "data": data}

    return {
        "categories": order,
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


# =============================================
# ✅ 알람별 매뉴얼 요약 캐시 — 알람 목록/매뉴얼은 한 번 세팅되면 거의 안 바뀌므로,
#    (fac_code, alarm_nm) 조합마다 LLM으로 딱 한 번만 생성해서 저장해두고 재사용한다.
#    같은 알람이 반복될 때마다 LLM을 새로 호출하지 않아도 되어 GPU 부담이 크게 줄고,
#    한 번 생성된 내용이 이상하면 그때 한 번만 손보면(재생성/직접수정) 계속 정상으로 나감.
# =============================================
def _alarm_cache_key(alarm_nm: str) -> str:
    """✅ 캐시 키 전용 — 화면에 보여줄 이름(alarm_nm)은 그대로 두고, 캐시를 찾을 때만
       공백을 전부 없앤 값으로 비교한다. "온도상한 이상"과 "온도 상한이상"처럼 같은
       알람인데 띄어쓰기 위치만 다른 경우를 같은 캐시로 묶기 위함.
       ⚠️ "온도상한이상"과 "온도하한이상"처럼 실제로 다른 단어면 공백을 없애도 여전히
          다른 문자열이라 안전하게 구분됨 — 상한/하한처럼 알람 자체가 다른 경우는 안 섞임."""
    return "".join(alarm_nm.split())


def get_cached_alarm_manual(fac_code, alarm_nm: str):
    """캐시된 요약이 있으면 반환, 없으면 None"""
    rows = execute_query(
        "SELECT manual_summary FROM ez_bot_mes.bot_adm_alarm_manual_cache "
        "WHERE fac_code = :fac_code AND cache_key = :cache_key",
        {"fac_code": fac_code, "cache_key": _alarm_cache_key(alarm_nm)}
    )
    return rows[0]["manual_summary"] if rows and rows[0]["manual_summary"] else None


def save_alarm_manual_cache(fac_code, alarm_nm: str, summary: str):
    """생성된 요약을 캐시에 저장(있으면 갱신) — 실패해도 이번 답변엔 영향 없게 예외를 삼킴"""
    try:
        execute_write("""
            INSERT INTO ez_bot_mes.bot_adm_alarm_manual_cache (fac_code, cache_key, alarm_nm, manual_summary)
            VALUES (:fac_code, :cache_key, :alarm_nm, :summary)
            ON DUPLICATE KEY UPDATE manual_summary = VALUES(manual_summary),
                                    alarm_nm = VALUES(alarm_nm), updated_at = NOW()
        """, {"fac_code": fac_code, "cache_key": _alarm_cache_key(alarm_nm),
              "alarm_nm": alarm_nm, "summary": summary})
    except Exception as e:
        print(f"[ALARM_CACHE] 저장 실패(무시하고 계속 진행): {e}")


def clear_cached_alarm_manual(fac_code, alarm_nm: str) -> int:
    """✅ 매뉴얼이 갱신됐거나 캐시된 내용이 잘못 생성됐을 때, 관리자가 이걸 지워서
       다음 조회 시 새로 생성되게 만드는 용도"""
    return execute_write(
        "DELETE FROM ez_bot_mes.bot_adm_alarm_manual_cache WHERE fac_code = :fac_code AND cache_key = :cache_key",
        {"fac_code": fac_code, "cache_key": _alarm_cache_key(alarm_nm)}
    )


def clear_all_alarm_manual_cache(fac_code=None) -> int:
    """✅ 매뉴얼 파일이 새로 업로드/삭제됐을 때 자동으로 호출됨(files.py) — 어떤 매뉴얼이
       어떤 알람과 연결되는지 명확히 추적할 방법이 없어서, 안전하게 캐시 전체(또는 그
       설비분)를 비우고 다음 조회 때 전부 새로 생성되게 한다. 매뉴얼 변경 자체가 자주
       있는 일이 아니라서, 이렇게 통째로 비워도 실질적인 부담은 크지 않음."""
    if fac_code:
        return execute_write(
            "DELETE FROM ez_bot_mes.bot_adm_alarm_manual_cache WHERE fac_code = :fac_code",
            {"fac_code": fac_code}
        )
    return execute_write("DELETE FROM ez_bot_mes.bot_adm_alarm_manual_cache")


def list_alarm_manual_cache(fac_code) -> list:
    """✅ 관리화면(알람별 개별 설정)에서 "이 설비에 캐시된 알람이 뭐가 있는지" 보여주고,
       더블클릭 시 그 내용을 바로 볼 수 있게 manual_summary까지 같이 반환.
       화면 쪽에서는 alarm_nm의 공백을 똑같이 제거한 값으로 cache_key와 매칭해서
       "캐시됨/안됨"을 표시하면 됨."""
    return execute_query(
        "SELECT cache_key, alarm_nm, manual_summary, updated_at FROM ez_bot_mes.bot_adm_alarm_manual_cache "
        "WHERE fac_code = :fac_code ORDER BY updated_at DESC",
        {"fac_code": fac_code}
    )


def check_repeated_alarm_manual(alarm_rows: list, fac_code=None, session_id: str = None):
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

    # ⚠️ 배치(여러 알람을 한 번에 묶어서 LLM 1번 호출) 시도했었는데, 지시가 많아지니
    #    LLM이 마커 형식도 놓치고 매뉴얼에 없는 내용까지 지어내는 문제가 실제로
    #    확인돼서 되돌림 — 알람마다 개별 호출하는 원래 방식으로 복귀.
    #    대신 확신도(confident) 낮은 문서만 있을 땐 LLM 호출 자체를 생략해서,
    #    "관련 없는 내용으로 그럴듯하게 답변 지어내기"를 원천 차단함.
    #    ✅ + 알람목록/매뉴얼은 한 번 세팅되면 거의 안 바뀌므로, (설비+알람명)마다
    #       한 번만 생성해서 캐시해두고 재사용 — 같은 알람이 반복돼도 LLM을 또 안 부름.
    items = []
    for name, cnt in sorted(frequent, key=lambda x: -x[1]):
        manual_text = get_cached_alarm_manual(fac_code, name)
        if manual_text is not None:
            print(f"[check_repeated_alarm_manual] '{name}' 캐시된 요약 사용 (LLM 호출 생략)")
        else:
            docs = search_documents(f"{name} 알람 원인 조치")
            if docs:
                confident_docs = [d for d in docs if d.get("confident")]
                if confident_docs:
                    manual_text = rag_chat(f"{name} 알람의 원인과 조치방법", confident_docs, session_id=session_id)
                    if manual_text:
                        save_alarm_manual_cache(fac_code, name, manual_text)
                else:
                    print(f"[check_repeated_alarm_manual] '{name}' 확신도 낮은 문서뿐 — LLM 호출 생략(지어내기 방지)")
            else:
                print(f"[check_repeated_alarm_manual] '{name}' 관련 매뉴얼 없음(임계값 미달)")
        items.append({"alarm_nm": name, "count": cnt, "manual": manual_text})

    return {
        "type":  "repeated_alarm_summary",
        "title": "반복 알람 안내",
        "data":  items
    }


# =============================================
# ✅ "LOT/제품정보 조회" — 정확한 LOT를 모를 때, 기간 + 제품명/LOT 부분일치로 찾음
# =============================================
def search_lots_by_filter(fac_code, date_from: datetime, date_to: datetime,
                           product_like: str = None, lot_like: str = None, limit: int = 50) -> list:
    """기간(work_strt 기준) + 제품명/LOT LIKE 조건으로 로트를 검색한다.
       date_from/date_to는 이미 "생산일 07:00" 경계로 계산되어 들어온다고 가정."""
    conditions = ["fac_code = :fac_code", "use_yn = 'Y'", "work_strt >= :date_from", "work_strt < :date_to"]
    params = {"fac_code": fac_code, "date_from": date_from, "date_to": date_to, "limit": limit}

    if product_like:
        conditions.append("prod_code LIKE :product_like")
        params["product_like"] = f"%{product_like}%"
    if lot_like:
        conditions.append("lot_no LIKE :lot_like")
        params["lot_like"] = f"%{lot_like}%"

    where_clause = " AND ".join(conditions)
    rows = execute_query(f"""
        SELECT lot_no, prod_code, work_strt, work_end
        FROM ez_bot_mes.bot_prc_work
        WHERE {where_clause}
        ORDER BY work_strt DESC
        LIMIT :limit
    """, params)
    return rows


def get_lot_detail(fac_code: int, lot_no: str, session_id: str = None) -> dict:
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
        manual_component = check_repeated_alarm_manual(alarm_rows, fac_code, session_id=session_id)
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

    result["answer"] = generate_db_answer(f"{lot_no} 로트의 처리정보/온도/알람/기준정보 요약", w, session_id=session_id)
    return result

# =============================================
# LLM으로 답변 생성
# =============================================
def generate_db_answer(question: str, data: dict, session_id: str = None) -> str:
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

    return chat_with_ollama(prompt, session_id=session_id)

# =============================================
# 메인 DB 조회 함수
# =============================================
def db_chat(question: str, fac_code: int = None, session_id: str = None) -> dict:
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

    # ── ✅ "9월에 생산한 로트는 몇건?" / "9월 3일 생산한 로트는 몇건?" ──────
    #    목록이 아니라 개수 자체를 물어보는 질문 — 일자가 특정되면 그 날짜 딱 하나의
    #    건수를, 월만 언급되면 그 달을 날짜별로 집계해서 보여줌.
    if is_lot_count_query(question):
        count_date_range = extract_date_range(question)
        if count_date_range:
            start_dt, end_dt = count_date_range
            cnt = get_lot_count(fac_code, start_dt, end_dt)
            label = start_dt.strftime("%Y-%m-%d")
            result["answer"] = f"{label}에 생산한 로트는 {cnt}건입니다."
            return result

        month_range = extract_month_range(question)
        if month_range:
            m_start, m_end = month_range
            by_date = get_lot_count_by_date(fac_code, m_start, m_end)
            total = sum(r["cnt"] for r in by_date)
            label = m_start.strftime("%Y년 %m월")
            if by_date:
                lines = "\n".join(f"- {str(r['d'])}: {r['cnt']}건" for r in by_date)
                result["answer"] = f"{label}에 생산한 로트는 총 {total}건입니다.\n\n날짜별 건수:\n{lines}"
            else:
                result["answer"] = f"{label}에 생산한 로트 데이터가 없습니다."
            return result
        # 날짜/월이 전혀 특정되지 않았으면, 아래 일반 로직(목록 등)으로 계속 진행

    # ── ✅ 제품명 키워드 조회 — 알람과 동일한 패턴 ──────
    #    "YCOA 관련 제품 이력 보여줘", "온도조절계제품 이력" 처럼 제품명을 콕 집은 질문.
    #    ⚠️ is_recent_lot_list_query보다 먼저 체크해야 함 — "제품"이라는 단어가
    #       LOT_LIST_WORDS에도 포함돼있어서, 순서가 바뀌면 이 키워드 로직이 아니라
    #       그냥 "최근 작업 이력" 목록으로 먼저 채가는 문제가 있었음.
    #    기간이 없으면 "오늘"로 기본 조회하고 안내문구를 붙인다. 결과는 선택 가능한
    #    로트 목록(lot_select_table)으로 보여준다 — 알람은 이력 자체가 목적이라 alarm_table을
    #    쓰지만, 로트는 클릭해서 상세를 더 볼 수 있는 게 자연스러워서 선택형으로 통일.
    product_keyword = extract_product_keyword(question)
    if product_keyword:
        prod_date_range = extract_date_range(question)
        prod_period_note = ""
        if prod_date_range:
            p_start, p_end = prod_date_range
        else:
            prod_month_range = extract_month_range(question)
            if prod_month_range:
                p_start, p_end = prod_month_range
            else:
                today = datetime.now().date()
                p_start = datetime(today.year, today.month, today.day, 0, 0, 0)
                p_end   = datetime(today.year, today.month, today.day, 23, 59, 59)
                prod_period_note = (
                    "\n\n(기간에 대한 지정이 없으면 오늘 생산로트가 조회됩니다. "
                    "기간을 추가하시면 기간 내의 로트가 보여집니다.)"
                )

        product_lots = get_lots_by_product_like(fac_code, product_keyword, p_start, p_end, limit=50)
        if product_lots:
            rows = [{
                "work_code": r.get("work_code"),
                "lot_no":    r.get("lot_no"),
                "prod_code": r.get("prod_code"),
                "work_strt": str(r.get("work_strt")) if r.get("work_strt") else None,
                "work_end":  str(r.get("work_end"))  if r.get("work_end")  else None,
                "status":    "진행중" if r.get("work_end") is None else "완료",
            } for r in product_lots]
            result["components"].append({
                "type":  "lot_select_table",
                "title": f"'{product_keyword}' 관련 로트 이력 (선택하면 상세정보를 보여드려요)",
                "data":  rows
            })
            result["answer"] = f"'{product_keyword}' 관련 로트 {len(rows)}건을 조회했습니다.{prod_period_note}"
        else:
            result["answer"] = (
                f"'{product_keyword}' 와(과) 일치하는 로트 이력이 없습니다.{prod_period_note}\n\n"
                f"(제품명은 정확히 일치가 아니라 일부 포함으로 찾고 있어서, 실제로는 있는데 "
                f"이름을 조금 다르게 입력하셨으면 못 찾을 수 있어요. 제품명을 다시 확인해주세요~)"
            )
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
            result["answer"]    = generate_db_answer(question, formatted, session_id=session_id)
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
        # ✅ 예전엔 이 부분에 extract_date_range()가 빠져있어서, "9월 2일 알람이력
        #    보여줘"처럼 질문에 날짜가 있어도 무시하고 그냥 최근 알람만 나오는
        #    버그가 있었음(실제로 확인됨). 온도 조회와 동일하게 질문 속 날짜를
        #    최우선으로 반영하도록 수정.
        alarm_date_range = extract_date_range(question)
        if alarm_date_range:
            alarm_start_dt, alarm_end_dt = alarm_date_range
        elif result.get("work_strt"):
            # 로트가 잡혀있으면(특정 로트 질문과 같이 왔으면) 그 로트 작업시간대로
            alarm_start_dt = result.get("work_strt")
            alarm_end_dt   = result.get("work_end") or datetime.now()
        else:
            # ✅ 날짜/로트가 전혀 특정 안 됐으면 "오늘"로 기본 조회
            #    (예전엔 start_dt가 None이면 get_alarms()가 날짜 필터를 아예 건너뛰어서
            #     "최근 알람 20건"이 날짜 무관하게 나오는 문제가 있었음 — 실제로 확인됨)
            today = datetime.now().date()
            alarm_start_dt = datetime(today.year, today.month, today.day, 0, 0, 0)
            alarm_end_dt   = datetime(today.year, today.month, today.day, 23, 59, 59)

        # ✅ "반복 알람이력", "반복된 알람" — alarm_keyword 추출보다 먼저 체크해야 함
        #    (안 그러면 "반복 알람이력"에서 "반복"이 알람명 키워드로 잘못 추출됨)
        if is_repeated_alarm_query(question):
            period_alarms = get_alarms(fac_code, start_dt=alarm_start_dt, end_dt=alarm_end_dt, limit=200)
            repeated_component = check_repeated_alarm_manual(period_alarms, fac_code, session_id=session_id)
            if repeated_component:
                result["components"].append(repeated_component)
                names = ", ".join(f"{d['alarm_nm']}({d['count']}건)" for d in repeated_component["data"])
                result["answer"] = f"반복해서 발생한 알람입니다: {names}"
            else:
                result["answer"] = "해당 기간에 반복 기준을 넘는 알람이 없습니다."
            return result

        alarm_keyword = extract_alarm_keyword(question)

        if alarm_keyword:
            # ✅ "M744알람 발생이력", "침탄관련 알람", "처리품이상알람"처럼 특정 알람명을
            #    콕 집은 질문 — 기간이 없으면 "오늘"로 기본 조회하고, 안내문구를 붙여줌
            period_note = ""
            if alarm_date_range:
                kw_start, kw_end = alarm_date_range
            else:
                month_range = extract_month_range(question)
                if month_range:
                    kw_start, kw_end = month_range
                else:
                    today = datetime.now().date()
                    kw_start = datetime(today.year, today.month, today.day, 0, 0, 0)
                    kw_end   = datetime(today.year, today.month, today.day, 23, 59, 59)
                    period_note = (
                        "\n\n(기간에 대한 지정이 없으면 오늘 발생한 알람이 조회됩니다. "
                        "기간을 추가하시면 기간 내의 알람이 보여집니다.)"
                    )

            keyword_rows = get_alarms_by_name_like(fac_code, alarm_keyword, kw_start, kw_end, limit=50)
            result["components"].append({
                "type":  "alarm_table",
                "title": f"'{alarm_keyword}' 관련 알람 이력",
                "data":  keyword_rows
            })
            result["chart_type"] = "alarm_table"
            result["table_data"] = keyword_rows
            if keyword_rows:
                base_answer = generate_db_answer(question, keyword_rows, session_id=session_id) or ""
                result["answer"] = base_answer + period_note
            else:
                result["answer"] = (
                    f"'{alarm_keyword}' 와(과) 일치하는 알람 이력이 없습니다.{period_note}\n\n"
                    f"(알람명은 정확히 일치가 아니라 일부 포함으로 찾고 있어서, 실제로는 있는데 "
                    f"이름을 조금 다르게 입력하셨으면 못 찾을 수 있어요. 알람내용을 다시 확인해주세요~)"
                )

        elif is_alarm_frequency_query(question):
            # ✅ "많이 발생한 알람은?"처럼 횟수를 묻는 질문 — 개별 이력이 아니라
            #    알람명별 발생건수를 집계해서 보여줌 (대시보드의 top_alarms와 동일한 형식)
            if alarm_date_range:
                top_rows = get_top_alarms_in_range(fac_code, alarm_start_dt, alarm_end_dt, limit=10)
            else:
                top_rows = get_top_alarms(fac_code, limit=10, days=7)

            top_alarms = [{
                "alarm_nm": r.get("alarm_nm"),
                "count":    r.get("cnt"),
                "last_dt":  str(r.get("last_dt")) if r.get("last_dt") else None
            } for r in top_rows]

            result["components"].append({
                "type":  "top_alarms_list",
                "title": "많이 발생한 알람",
                "data":  top_alarms
            })
            if not result["answer"]:
                if top_alarms:
                    lines = "\n".join(f"- {a['alarm_nm']}: {a['count']}회" for a in top_alarms)
                    result["answer"] = f"발생 건수가 많은 알람은 다음과 같습니다.\n{lines}"
                else:
                    result["answer"] = "집계할 알람 데이터가 없습니다."
        else:
            # ✅ 기간/로트가 특정 안 돼서 "오늘"로 기본 조회한 경우, 그 사실을 안내
            no_period_note = ""
            if not alarm_date_range and not result.get("work_strt"):
                no_period_note = (
                    "\n\n(기간에 대한 지정이 없으면 오늘 발생한 알람이 조회됩니다. "
                    "기간을 추가하시면 기간 내의 알람이 보여집니다.)"
                )

            alarm_rows = get_alarms(
                fac_code,
                start_dt=alarm_start_dt,
                end_dt=alarm_end_dt,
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
                if alarm_rows:
                    result["answer"] = (generate_db_answer(question, alarm_rows, session_id=session_id) or "") + no_period_note
                else:
                    result["answer"] = f"해당 기간에 발생된 알람이 없습니다.{no_period_note}"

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
                result["answer"] = generate_db_answer(question, pattern_rows, session_id=session_id)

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
                manual_component = check_repeated_alarm_manual(alarm_rows, fac_code, session_id=session_id)
                if manual_component:
                    result["components"].append(manual_component)

            if not result["answer"]:
                result["answer"] = generate_db_answer(question, current_lot, session_id=session_id)

    # 답변 없으면 None 반환
    if not result["answer"]:
        return None

    return result

# =============================================
# ✅ FAQ 클러스터링 — "[로트 선택]"처럼 대화이력에서 정확히 같은 문구로 3건 이상
#    반복된 질문 유형을 찾아서, 관리자에게 "이런 질문이 자주 있어요" 형태로 보여줌.
#    ⚠️ 개별 발생마다 실제 답변(로트/알람 등)이 다 다를 수 있어서, 문자 그대로의
#    답변을 "고정된 FAQ 답변"인 것처럼 보여주면 오해를 살 수 있음 — 그래서 항상
#    "예시 답변"이라는 걸 명확히 하고, 그중 가장 최근 것 하나만 대표로 보여줌.
# =============================================
def get_faq_candidates_from_logs(min_count: int = 3, limit: int = 30) -> list:
    """정확히 같은 질문 문구가 min_count건 이상 반복된 그룹을, 발생건수 많은 순으로 반환.
       각 그룹에는 그 문구로 가장 최근에 실제 오갔던 (답변, source, 시각)을 예시로 붙여서 줌."""
    groups = execute_query("""
        SELECT question, COUNT(*) AS cnt, MAX(created_at) AS latest_at
        FROM ez_bot_mes.bot_adm_chat_log
        WHERE question IS NOT NULL AND CHAR_LENGTH(TRIM(question)) >= 2
        GROUP BY question
        HAVING COUNT(*) >= :min_count
        ORDER BY cnt DESC
        LIMIT :limit
    """, {"min_count": min_count, "limit": limit})

    candidates = []
    for g in groups:
        latest = execute_query("""
            SELECT answer, source, created_at
            FROM ez_bot_mes.bot_adm_chat_log
            WHERE question = :q
            ORDER BY created_at DESC
            LIMIT 1
        """, {"q": g["question"]})
        latest_row = latest[0] if latest else {}
        candidates.append({
            "question":     g["question"],
            "count":        g["cnt"],
            "example_answer": latest_row.get("answer"),
            "example_source": latest_row.get("source"),
            "example_at":     str(latest_row.get("created_at")) if latest_row.get("created_at") else None
        })
    return candidates