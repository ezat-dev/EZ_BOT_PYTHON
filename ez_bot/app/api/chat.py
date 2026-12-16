from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import ChatLog, FAQ, Keyword, UploadedFile, UploadedFileFacility
from app.core.ollama import chat_with_ollama, refine_answer
from app.core.rag import search_documents, rag_chat, rag_chat_or_clarify, get_embeddings, get_faq_collection
from app.core.db_query import is_db_query, db_chat, get_context_data, get_lot_detail, get_alarm_detail, search_lots_by_filter, is_remedy_query, extract_remedy_subject, search_products_by_filter, get_lots_by_product_like, is_possible_product_query, find_matching_product_code, extract_date_range, get_faq_candidates_from_logs, is_current_alarm_status_query, extract_alarm_keyword, is_repeated_alarm_query, is_alarm_frequency_query, is_lot_count_query, is_recent_lot_list_query, is_production_status_query, extract_lot_no, get_bot_config, execute_query, execute_write, clear_cached_alarm_manual, clear_all_alarm_manual_cache, list_alarm_manual_cache
from app.api.plc import _token_ok
from app.core.scada_status import answer_equipment_status, get_folder_tags_with_values, write_tag_value, can_write_scada, answer_tag_query, get_scada_source
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, timedelta
from dotenv import load_dotenv
import os
import re
import json

load_dotenv()

router = APIRouter()

# =============================================
# 요청/응답 모델
# =============================================
class ChatRequest(BaseModel):
    question: str
    session_id: str = "default"
    file_id: Optional[str] = None
    user_id: str = "guest"     # ✅ PLC 질문 권한 확인용 (위젯 URL의 userId — 나중에 MES 로그인 계정으로)

class FAQSelectRequest(BaseModel):
    faq_id: str
    question: str
    session_id: str

class LotSelectRequest(BaseModel):
    lot_no: str
    session_id: str

class AlarmSelectRequest(BaseModel):
    alarm_nm: str
    session_id: str

class LotSearchRequest(BaseModel):
    session_id: str
    date_from: str              # "YYYY-MM-DD"
    date_to: str                # "YYYY-MM-DD"
    product_like: Optional[str] = None
    lot_like: Optional[str] = None

class ProductSearchRequest(BaseModel):
    session_id: str
    date_from: str
    date_to: str
    corp_like: Optional[str] = None
    prod_like: Optional[str] = None

class ProductLotsRequest(BaseModel):
    session_id: str
    prod_code: str
    date_from: str
    date_to: str

# =============================================
# 환경변수
# =============================================
_faq_high      = os.getenv("FAQ_THRESHOLD_HIGH")
_faq_low       = os.getenv("FAQ_THRESHOLD_LOW")
_candidate_max = os.getenv("CANDIDATE_MAX")
_faq_threshold = os.getenv("FAQ_SCORE_THRESHOLD")

if not _faq_high or not _faq_low or not _candidate_max or not _faq_threshold:
    raise ValueError(".env에 FAQ_THRESHOLD_HIGH, FAQ_THRESHOLD_LOW, CANDIDATE_MAX, FAQ_SCORE_THRESHOLD 값이 없습니다.")

FAQ_THRESHOLD      = float(_faq_threshold)
FAQ_THRESHOLD_HIGH = float(_faq_high)
FAQ_THRESHOLD_LOW  = float(_faq_low)
CANDIDATE_MAX      = int(_candidate_max)

_rag_high = os.getenv("RAG_THRESHOLD_HIGH")
_rag_low  = os.getenv("RAG_THRESHOLD_LOW")

if not _rag_high or not _rag_low:
    raise ValueError(".env에 RAG_THRESHOLD_HIGH, RAG_THRESHOLD_LOW 값이 없습니다.")

RAG_THRESHOLD_HIGH = float(_rag_high)
RAG_THRESHOLD_LOW  = float(_rag_low)

# =============================================
# ✅ 질문 정규화 — 불필요한 표현 제거
# =============================================
def normalize_question(question: str) -> str:
    removes = [
        "에 대해서", "에 대해", "에대해서", "에대해",
        "가 뭐야", "이 뭐야", "는 뭐야", "은 뭐야",
        "가 뭔가요", "이 뭔가요", "는 뭔가요", "은 뭔가요",
        "설명해줘", "설명해주세요", "알려줘", "알려주세요",
        "가르쳐줘", "가르쳐주세요", "이란", "란", "이란?", "란?",
        "뭐야", "뭐야?", "뭔가요", "뭔가요?",
        "어떻게 돼", "어떻게 돼요", "어떻게 되나요",
    ]
    q = question.strip()
    for r in removes:
        q = q.replace(r, "")
    return q.strip()

# =============================================
# 피드백 표시 여부
# =============================================
def check_show_feedback() -> bool:
    try:
        start_date    = os.getenv("FEEDBACK_START_DATE")
        feedback_days = int(os.getenv("FEEDBACK_DAYS", 30))
        if not start_date:
            return False
        start = datetime.strptime(start_date, "%Y-%m-%d")
        end   = start + timedelta(days=feedback_days)
        return start <= datetime.now() <= end
    except:
        return False

# =============================================
# 키워드 검색
# =============================================
def search_keyword(question: str, db: Session):
    keywords = db.query(Keyword).filter(
        Keyword.use_yn == True
    ).order_by(Keyword.priority.desc()).all()

    question_clean = question.strip()\
        .replace("?","").replace("？","")\
        .replace("은","").replace("는","")\
        .replace("이","").replace("가","")

    for keyword in keywords:
        if keyword.keyword in question or keyword.keyword in question_clean:
            return keyword
    return None

# =============================================
# ✅ FAQ 검색 — 정규화 + 싱글톤
# =============================================
def search_faq(question: str, db: Session, fac_code: int = None):
    try:
        embeddings = get_embeddings()
        col        = get_faq_collection()

        # ✅ 정규화된 질문으로 검색
        normalized = normalize_question(question)
        query_vec  = embeddings.embed_query(normalized)

        where = None
        if fac_code is not None:
            where = {"$or": [
                {"fac_code": str(fac_code)},
                {"fac_code": "0"}
            ]}

        results = col.query(
            query_embeddings=[query_vec],
            n_results=50,
            where=where,
            include=["documents", "distances", "metadatas"]
        )

        if not results["ids"][0]:
            return None

        top_distance = results["distances"][0][0]
        top_score    = 1 - top_distance
        top_answer   = results["metadatas"][0][0]["answer"]
        top_document = results["documents"][0][0]

        print(f"[FAQ] 질문: {question} / 정규화: {normalized} / 매칭: {top_document} / 점수: {top_score:.4f}")

        # ✅ 임계값 이상이면 바로 답변 (후보 리스트 없음)
        if top_score >= FAQ_THRESHOLD_HIGH:
            high_results = []
            for i in range(len(results["documents"][0])):
                score = 1 - results["distances"][0][i]
                if score < FAQ_THRESHOLD_HIGH:
                    break
                high_results.append({
                    "id":       results["ids"][0][i],
                    "question": results["documents"][0][i],
                    "answer":   results["metadatas"][0][i]["answer"],
                    "score":    round(score, 4)
                })

            # 동일 질문 여러 개 → 테이블
            questions = [r["question"] for r in high_results]
            if len(high_results) > 1 and len(set(questions)) == 1:
                class FAQTable:
                    def __init__(self, rows, intro):
                        self.type   = "faq_table"
                        self.rows   = rows
                        self.intro  = intro
                        self.answer = None
                        self.score  = None
                return FAQTable(rows=high_results, intro=f"{top_document}에 대한 내용입니다.")

            class FAQResult:
                def __init__(self, answer, score):
                    self.type   = "answer"
                    self.answer = answer
                    self.score  = round(score, 4)
            return FAQResult(top_answer, top_score)

        # ✅ 임계값 미만 → None 반환 (후보 리스트 제거)
        return None

    except Exception as e:
        print(f"[FAQ] 검색 오류: {e}")
        return None

# =============================================
# ✅ 형식이 정해진 LLM 호출용 system 프롬프트 (계약서 §7 5단계, 2026-10-23)
#    기본 페르소나("네, 질문 주신 내용에 대한 답변입니다."로 시작 / 마크다운으로 작성)를 그대로 쓰면,
#    JSON만 받아야 하는 호출에 별표(**)가 섞이고, 질문 재작성은 매번 인사말+마크다운이 붙어
#    그 문장이 그대로 질문이 되는 문제가 실제로 있었다(같은 입력 54회 비교로 확인 — 재작성 9/9 인사말).
#    이런 호출만 중립 system 프롬프트로 바꾼다. 일반 답변의 페르소나는 그대로다.
# =============================================
JSON_ONLY_SYSTEM = ("당신은 요청받은 JSON만 출력하는 도우미입니다. "
                    "인사말, 설명, 마크다운 기호, 코드블록 없이 JSON 한 개만 출력하세요.")
ONE_LINE_SYSTEM = ("당신은 질문 문장 하나만 출력하는 도우미입니다. "
                   "인사말, 설명, 따옴표, 마크다운 기호 없이 다시 쓴 질문 한 줄만 출력하세요.")

# =============================================
# 연관 질문 생성
# =============================================
def generate_suggestions(question: str, answer: str, session_id: str = None) -> list:
    try:
        prompt = f"""질문과 답변을 보고 사용자가 다음에 궁금해할 질문 3개를 생성해주세요.
JSON 배열 형식으로만 반환하세요. 다른 텍스트는 절대 포함하지 마세요.
예시: ["질문1", "질문2", "질문3"]

질문: {question}
답변: {answer}

JSON:"""
        result = chat_with_ollama(prompt, session_id=session_id, system_prompt=JSON_ONLY_SYSTEM)
        result = result.strip().replace("```json","").replace("```","").strip()
        return json.loads(result)
    except Exception as e:
        print(f"[SUGGEST] 생성 실패: {e}")
        return []

# =============================================
# ✅ 매뉴얼 답변 문맥을 보고 온도/알람 데이터가 필요한지 LLM이 판단
#    (질문 자체엔 "온도"라는 단어가 없어도, 매뉴얼 답변 내용이
#     "온도를 확인하라"는 취지면 차트를 같이 보여준다)
# =============================================
def classify_context_needs(question: str, manual_answer: str, session_id: str = None) -> dict:
    if not manual_answer:
        return {"needs_temp_chart": False, "needs_alarm_list": False}

    prompt = f"""아래는 사용자 질문과 매뉴얼에서 찾은 답변입니다.
이 답변 내용상 온도 데이터를 차트로 보여주거나 알람 이력을 같이 보여주는 것이
사용자에게 도움이 되는지 판단해서 JSON으로만 답하세요. 다른 설명은 하지 마세요.

형식: {{"needs_temp_chart": true 또는 false, "needs_alarm_list": true 또는 false}}

질문: {question}
매뉴얼 답변: {manual_answer}

JSON:"""
    try:
        result  = chat_with_ollama(prompt, session_id=session_id, system_prompt=JSON_ONLY_SYSTEM)
        cleaned = result.strip().replace("```json", "").replace("```", "").strip()
        parsed  = json.loads(cleaned)
        return {
            "needs_temp_chart":  bool(parsed.get("needs_temp_chart", False)),
            "needs_alarm_list":  bool(parsed.get("needs_alarm_list", False)),
        }
    except Exception as e:
        print(f"[INTENT] 문맥 판단 실패: {e}")
        return {"needs_temp_chart": False, "needs_alarm_list": False}

# =============================================
# ✅ RAG(매뉴얼) 검색결과 docs에서 "어느 파일 몇 쪽/몇 시트를 참조했는지" 추출
#    PDF/텍스트는 metadata에 page가, 엑셀은 sheet가 들어있음 (rag.py의 process_file 참고)
# =============================================
# =============================================
# ✅ "업로드된 매뉴얼은 어떤게 있어?" 같은 매뉴얼 목록 질문 감지
# =============================================
MANUAL_LIST_WORDS = ["매뉴얼", "메뉴얼"]
LIST_HINT_WORDS   = ["목록", "리스트", "어떤", "뭐가", "뭐 있", "뭐있", "종류"]

# ✅ I/O 도면 질문(2026-11-01) — "메쉬벨트 인버터 이상 신호는 어느 입력이야?"가 "이상 신호" 때문에 알람 DB로 빠져
#    엉뚱한 알람 이력을 답했다. 입력/출력·단자·결선을 묻는 질문은 알람·온도 DB를 건너뛰고 문서(I/O 도면)로 간다.
_IO_DOC_RE = re.compile(
    r"(어느|어떤|무슨|몇\s*번)\s*(입력|출력|접점|단자|채널|슬롯|주소)|"
    r"(입력|출력|접점|I\s*/?\s*O|IO)\s*(주소|번호|신호|단자|할당|도면)|"
    r"단자\s*(번호|대)|결선|배선도|I\s*/\s*O\s*도면|IO\s*도면|전선\s*번호",
    re.IGNORECASE,
)


def is_io_doc_query(question: str) -> bool:
    return bool(_IO_DOC_RE.search(question or ""))


def is_manual_list_query(question: str) -> bool:
    """'매뉴얼'과 '목록/어떤/뭐있' 같은 힌트가 같이 있으면 매뉴얼 목록 질문으로 판단"""
    has_manual = any(w in question for w in MANUAL_LIST_WORDS)
    has_hint   = any(w in question for w in LIST_HINT_WORDS)
    return has_manual and has_hint


def build_manual_list(db: Session, fac_code) -> dict:
    """✅ 부품매뉴얼/사용자매뉴얼을 나눠서 조회. 부품매뉴얼은 분류(category)도 같이 붙임.
       ⚠️ scope_type='FACILITY'인 파일은, 지금 이 설비에 매핑된 것만 보여줌 (공통은 전체 노출)."""
    parts_rows = db.query(UploadedFile).filter(
        UploadedFile.doc_type == "부품매뉴얼", UploadedFile.status == "completed"
    ).order_by(UploadedFile.category, UploadedFile.filename).all()

    user_rows = db.query(UploadedFile).filter(
        UploadedFile.doc_type == "사용자매뉴얼", UploadedFile.status == "completed"
    ).order_by(UploadedFile.filename).all()

    file_ids = [f.id for f in parts_rows] + [f.id for f in user_rows]
    fac_map = {}
    if file_ids:
        rows = db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id.in_(file_ids)).all()
        for r in rows:
            fac_map.setdefault(r.file_id, []).append(r.fac_code)

    def visible(f):
        if f.scope_type != "FACILITY":
            return True
        return fac_code in fac_map.get(f.id, [])

    parts = [
        {"id": f.id, "filename": f.filename, "category": f.category or "미분류"}
        for f in parts_rows if visible(f)
    ]
    users = [
        {"id": f.id, "filename": f.filename}
        for f in user_rows if visible(f)
    ]

    # ✅ 그 밖의 문서종류(품질보고서 등) — 관리 화면 "매뉴얼관리 분류코드"(공통코드 DOC_TYPE)에 사용 중인 것만 (2026-10-24)
    #    부품매뉴얼·사용자매뉴얼은 위에서 따로, 보전이력은 매뉴얼이 아니라서 뺀다
    others = []
    try:
        doc_types = [r["code_value"] for r in execute_query(
            "SELECT code_value FROM ez_bot_mes.bot_mst_comm_code_comment "
            "WHERE group_code = 'DOC_TYPE' AND use_yn = 'Y' ORDER BY sort_order, id", {})]
    except Exception as e:
        print(f"[MANUAL_LIST] 문서종류 코드 조회 실패 — 부품/사용자매뉴얼만: {e}")
        doc_types = []
    extra = [d for d in doc_types if d and d not in ("부품매뉴얼", "사용자매뉴얼") and not d.startswith("보전이력")]
    if extra:
        rows = db.query(UploadedFile).filter(UploadedFile.doc_type.in_(extra), UploadedFile.status == "completed") \
                 .order_by(UploadedFile.filename).all()
        ids = [f.id for f in rows if f.scope_type == "FACILITY"]
        if ids:
            for r in db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id.in_(ids)).all():
                fac_map.setdefault(r.file_id, []).append(r.fac_code)
        order = {d: i for i, d in enumerate(extra)}
        others = [{"id": f.id, "filename": f.filename, "doc_type": f.doc_type}
                  for f in sorted(rows, key=lambda f: (order.get(f.doc_type, 99), f.filename)) if visible(f)]
    return {"parts": parts, "user": users, "others": others}


def extract_ref_manual(docs: list, db: Session) -> Optional[list]:
    """반환값: [{"file_id":.., "filename":.., "pages":[..]} 또는 "sheets":[..]}, ...] 또는 None
       ⚠️ 로그 저장용(JSON 문자열)과 화면 표시용(컴포넌트) 둘 다 이 리스트를 그대로 씀"""
    if not docs:
        return None

    file_pages = {}   # file_id -> set(page+1)
    file_sheets = {}  # file_id -> set(sheet명)

    for d in docs:
        meta = d.get("metadata", {})
        file_id = meta.get("file_id")
        if file_id is None:
            continue
        if meta.get("page") is not None:
            file_pages.setdefault(file_id, set()).add(meta["page"] + 1)  # 0-based → 1-based
        elif meta.get("sheet"):
            file_sheets.setdefault(file_id, set()).add(meta["sheet"])

    all_file_ids = set(file_pages.keys()) | set(file_sheets.keys())
    if not all_file_ids:
        return None

    # file_id(문자열) → 실제 파일명 매핑
    id_ints = [int(fid) for fid in all_file_ids if str(fid).isdigit()]
    files = db.query(UploadedFile).filter(UploadedFile.id.in_(id_ints)).all() if id_ints else []
    filename_map = {str(f.id): f.filename for f in files}

    result = []
    for fid in all_file_ids:
        entry = {"file_id": fid, "filename": filename_map.get(str(fid), fid)}
        if fid in file_pages:
            entry["pages"] = sorted(file_pages[fid])
        if fid in file_sheets:
            entry["sheets"] = sorted(file_sheets[fid])
        result.append(entry)

    return result

# =============================================
# 채팅 로그 저장
# ✅ ref_manual 파라미터 추가 — 참조한 매뉴얼 파일/페이지 정보를 JSON 문자열로 저장
#    (부품매뉴얼 검색에서 pages_by_file을 그대로 json.dumps해서 넘기면 됨)
#    다른 곳(files.py 등)에서도 그대로 가져다 쓸 수 있도록 이 함수를 그대로 재사용함
# =============================================
# =============================================
# ✅ 대화방 문맥 기억 — "그럼 2존은?"처럼 주어/맥락이 빠진 질문을 감지해서,
#    이 대화방의 최근 질문/답변을 참고해 "완결된 질문"으로 다시 씀.
#    ⚠️ 재작성한 질문은 FAQ/DB/RAG 검색에만 쓰고, 대화이력에는 사용자가 실제
#       입력한 원문 그대로 남긴다 (재작성본을 남기면 나중에 방을 다시 열었을 때
#       "내가 안 쓴 말"이 보여서 혼란스러움).
# =============================================
_CONTEXT_HINT_WORDS = ["그럼", "그거", "그건", "그것", "그리고", "그래서", "그러면", "이거", "이건", "저거", "그쪽", "거기"]

def needs_context_rewrite(question: str) -> bool:
    """짧거나 지시어로 시작하면 이전 대화 맥락에 의존하는 질문일 가능성이 높다고 판단
       ⚠️ 이 체크에 걸리면 LLM을 한 번 더 호출해서 그만큼 느려짐 — 너무 넓게 잡으면
          진짜 이어지는 질문이 아닌데도 자주 걸려서 전체적으로 느려지는 문제가 있었음.
          그래서 길이 기준을 8자→6자로, 아래 시간창도 5분→2분으로 좁혀서 빈도를 줄임.
       ✅ bot_adm_config의 CONTEXT_REWRITE_ENABLED가 'N'이면 이 기능 자체를 꺼서,
          질문마다 LLM을 한 번 더 호출하던 지연을 완전히 없앨 수 있음
          (관리화면에서 설정값만 바꾸면 즉시 반영 — 코드 배포 없이 껐다 켤 수 있음)."""
    if get_bot_config("CONTEXT_REWRITE_ENABLED", "Y") != "Y":
        return False
    q = question.strip()
    if not q:
        return False
    if len(q) <= 6:
        return True
    return any(q.startswith(w) for w in _CONTEXT_HINT_WORDS)


def has_clear_intent(question: str) -> bool:
    """짧거나 지시어로 시작해도, 이미 그 자체로 완결된 의도로 인식되는 질문이면
       문맥재작성을 건너뛰기 위한 체크.
       ⚠️ "반복 알람"이 직전 "조치방법" 질문 맥락과 섞여서 엉뚱하게 재작성된 문제가
          있었음 — 이런 문제가 다른 짧고 명확한 질문(오늘 로트, 지금 알람 등)에서도
          똑같이 생길 수 있어서, 개별로 하나씩 예외처리하는 대신 이미 있는 감지
          함수들을 한 번에 모아서 체크함."""
    return (
        is_repeated_alarm_query(question)
        or is_current_alarm_status_query(question)
        or is_alarm_frequency_query(question)
        or is_lot_count_query(question)
        or is_recent_lot_list_query(question)
        or is_production_status_query(question)
        or is_manual_list_query(question)
        or extract_lot_no(question) is not None
    )


def get_recent_history(db: Session, session_id: str, limit: int = 3, max_minutes: int = 2) -> list:
    """이 대화방의 최근 질문/답변 몇 개를 오래된 순서로 반환.
       ⚠️ 두 가지를 걸러냄 — 실제로 문제됐던 부분:
       1) 너무 오래된 대화(새로고침 후 한참 지나서 전혀 다른 주제로 질문한 경우 등)는 제외
       2) 부품매뉴얼/설비상태 등 "다른 모드"에서 나온 답변은 맥락에서 제외
          (전혀 다른 주제인데 억지로 조합해서 답하려던 문제가 실제로 있었음)"""
    cutoff = datetime.now() - timedelta(minutes=max_minutes)
    logs = db.query(ChatLog).filter(
        ChatLog.session_id == session_id,
        ChatLog.created_at >= cutoff,
        ChatLog.source.notin_(["부품매뉴얼", "매뉴얼목록", "SCADA", "PLC"])
    ).order_by(ChatLog.created_at.desc()).limit(limit).all()
    return list(reversed(logs))


def rewrite_question_with_context(question: str, history: list, session_id: str = None) -> str:
    """최근 대화 맥락을 참고해서 질문을 완결된 형태로 다시 씀. 실패/불필요 시 원본 그대로."""
    if not history:
        return question

    history_text = "\n".join(f"Q: {h.question}\nA: {h.answer[:150]}" for h in history)
    prompt = f"""아래는 최근 대화 기록과 사용자의 새 질문입니다.

[최근 대화]
{history_text}

[새 질문]
{question}

위 대화 맥락을 참고했을 때, 새 질문이 이전 대화의 주제(설비/알람/제품/존 번호 등)를
생략하고 물어본 것 같으면, 그 생략된 부분을 채워서 새 질문을 완전한 문장으로
다시 써주세요. 이미 완결된 질문이면 그대로 반환하세요.

⚠️ 매우 중요: 새 질문이 이전 대화와 전혀 관련 없는 새로운 주제라면(예: 이전 대화는
"기록계"에 대한 것인데 새 질문은 "설비구성"처럼 완전히 다른 내용), 절대 두 주제를
섞어서 재작성하지 마세요. 그런 경우엔 새 질문을 그대로(고치지 말고) 반환하세요.
⚠️ 새로운 정보를 지어내지 말고, 대화 기록에 있는 단어만 사용해서 채우세요.
⚠️ 다른 설명 없이 다시 쓴 질문 하나만 출력하세요.

다시 쓴 질문:"""
    try:
        raw = chat_with_ollama(prompt, session_id=session_id, system_prompt=ONE_LINE_SYSTEM).strip()
        # ✅ 첫 줄만, 앞뒤 따옴표는 벗긴다
        rewritten = (raw.splitlines() or [""])[0].strip().strip('"“”\'').strip()
        # ✅ 안전장치 — 설명이 길게 섞이거나(재작성 실패로 간주), 인사말·마크다운이 남아 있으면 원본을 그대로 씀
        #    (기본 페르소나를 쓰던 때 "네, 질문 주신 내용에 대한 답변입니다." 가 그대로 질문이 된 적이 있다)
        if rewritten.startswith(("네,", "네 ")) or any(m in rewritten for m in ("**", "##", "질문 주신")):
            print(f"[CONTEXT] 질문 재작성 결과를 버림(인사말·마크다운): {raw[:80]!r}")
            return question
        if rewritten and len(rewritten) < 200:
            return rewritten
    except Exception as e:
        print(f"[CONTEXT] 질문 재작성 실패: {e}")
    return question


def save_chat_log(db: Session, session_id: str, question: str,
                  answer: str, source: str, faq_score=None, ref_manual: str = None) -> ChatLog:
    log = ChatLog(
        session_id=session_id,
        question=question,
        answer=answer,
        source=source,
        faq_score=faq_score,
        ref_manual=ref_manual
    )
    db.add(log)
    db.commit()
    return log

# =============================================
# ✅ 종합 답변 생성 (FAQ + RAG + DB)
# =============================================
def generate_combined_answer(question: str, answers: list, session_id: str = None) -> str:
    if len(answers) == 1:
        raw    = answers[0]["text"]
        source = answers[0]["source"]
        return refine_answer(question, raw, source, session_id=session_id)

    context_parts = []
    for a in answers:
        context_parts.append(f"[{a['source']}]\n{a['text']}")
    context = "\n\n".join(context_parts)

    prompt = f"""아래 여러 출처의 내용을 종합해서 질문에 답변해주세요.

⚠️ 중요한 규칙 (반드시 지킬 것):
1. 답변은 아래 제공된 내용의 문장을 그대로 가져와 조합해서 구성하세요.
   새로운 표현으로 바꿔 쓰거나 의미를 재해석하지 마세요.
2. 여러 출처의 문장을 순서대로 정리하거나 자연스럽게 이어 붙이는 것은 괜찮지만,
   문장 자체의 단어나 수치, 표현은 원본 그대로 유지하세요.
3. 제공된 내용에 없는 정보는 당신의 일반 지식으로 채우지 말고, 추측하지 마세요.
4. ⚠️ 제공된 내용에 장비/부품의 "이름"만 나열되어 있고 기능/역할을 설명하는 문장이
   없다면, 절대로 기능을 추측해서 만들어내지 마세요. 이름만 나열하세요.
5. 마크다운 기호(**,## 등)는 사용하지 마세요. 한국어로 답변해주세요.
6. 항목이 여러 개면 줄바꿈으로 구분해서 읽기 쉽게 작성해주세요.
7. 출처 표시는 하지 마세요.

질문: {question}

{context}

답변 (위 내용의 문장을 그대로 조합, 재해석 금지):"""
    return chat_with_ollama(prompt, session_id=session_id)

# =============================================
# 메인 채팅 API
# =============================================
@router.post("/chat")
def chat(request: ChatRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    # 설비 미선택 시 차단
    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()

    if not session or session.fac_code is None:
        return {
            "error":   "FACILITY_NOT_SELECTED",
            "message": "설비를 먼저 선택해주세요."
        }

    fac_code = session.fac_code
    original_question = request.question
    question = original_question

    # ✅ "그럼 2존은?"처럼 맥락 의존적인 질문이면, 이 방의 최근 대화를 참고해서
    #    완결된 질문으로 다시 씀 — 이후 단계는 전부 이 재작성된 질문으로 처리됨
    #    ⚠️ 단, "반복 알람"처럼 그 자체로 이미 명확한 의도인 질문은 재작성하면 오히려
    #       망가짐 — 실제로 "반복 알람"이 직전 "조치방법" 질문 맥락과 섞이면서
    #       "해결방법"류 표현이 끼어들어 조치방법(RAG) 쪽으로 잘못 빠진 문제가 있었음.
    #       "오늘 로트", "지금 알람" 등 다른 짧고 명확한 질문에서도 같은 문제가
    #       생길 수 있어서, has_clear_intent()로 한 번에 예외처리함.
    if needs_context_rewrite(question) and not has_clear_intent(question):
        history = get_recent_history(db, request.session_id, limit=3)
        rewritten = rewrite_question_with_context(question, history, session_id=request.session_id)
        if rewritten != question:
            print(f"[CONTEXT] 질문 재작성: '{question}' → '{rewritten}'")
            question = rewritten

    # ── PLC 질문: "M132 왜 안 켜져?" — 주소 + 의도 낱말 + 이 설비 PLC 래더/코멘트에 있는 주소일 때만 래더 진단으로 ──
    #    (원래 질문 기준 — 문맥 재작성이 주소를 바꾸면 안 되므로). 아니면 None 이라 아래 단계로 그대로 간다.
    try:
        from app.core.plc_question import answer_plc_question
        plc_hit = answer_plc_question(fac_code, original_question, request.user_id, request.session_id)
    except Exception as e:
        print(f"[PLC_Q] PLC 질문 처리 실패 — 일반 채팅으로 계속: {e}")
        plc_hit = None
    if plc_hit:
        log = save_chat_log(db, request.session_id, original_question, plc_hit["answer"], "PLC")
        return {
            "question": original_question, "answer": plc_hit["answer"], "source": "PLC",
            "chat_log_id": log.id, "show_feedback": check_show_feedback(),
            "components": [], "suggestions": [], "plc": plc_hit["plc"],
            "plc_candidates": plc_hit.get("candidates"),      # 낱말 검색 후보 (2026-11-30)
            "plc_diag": plc_hit.get("diag"),                  # 확인할 실제 신호 체크리스트용 (2026-12-15)
        }

    # ── 0단계: "업로드된 매뉴얼은 어떤게 있어?" 같은 매뉴얼 목록 질문 ──
    if is_manual_list_query(question):
        manual_list = build_manual_list(db, fac_code)
        others = manual_list.get("others") or []
        total = len(manual_list["parts"]) + len(manual_list["user"]) + len(others)
        if total == 0:
            answer = "아직 업로드된 매뉴얼이 없습니다."
        else:
            other_counts = {}
            for o in others:
                other_counts[o["doc_type"]] = other_counts.get(o["doc_type"], 0) + 1
            extra_txt = "".join(f", {d} {n}건" for d, n in other_counts.items())
            answer = (f"업로드된 매뉴얼은 부품매뉴얼 {len(manual_list['parts'])}건, "
                      f"사용자매뉴얼 {len(manual_list['user'])}건{extra_txt}이 있습니다. "
                      f"원하시는 항목을 선택해주세요.")
        log = save_chat_log(db, request.session_id, original_question, answer, "부품매뉴얼")
        return {
            "question": original_question, "answer": answer, "source": "매뉴얼목록",
            "chat_log_id": log.id, "show_feedback": check_show_feedback(),
            "components": [{"type": "manual_list", "data": manual_list}] if total > 0 else [],
            "suggestions": []
        }

    # ── 1단계: 키워드 ──────────────────────────
    keyword = search_keyword(question, db)
    if keyword:
        answer = keyword.response
        log = save_chat_log(db, request.session_id, original_question, answer, "KEYWORD")
        return {
            "question": original_question, "answer": answer, "source": "KEYWORD",
            "chat_log_id": log.id, "show_feedback": check_show_feedback(),
            "components": [], "suggestions": []
        }

    # ── 2단계: FAQ 검색 (정규화 적용) ──────────
    faq = search_faq(question, db, fac_code=fac_code)

    # FAQ 다중 답변 테이블
    if faq and faq.type == "faq_table":
        return {
            "type": "faq_table", "intro": faq.intro,
            "rows": faq.rows, "question": original_question, "source": "FAQ"
        }

    # ── ✅ "제품명만 입력" — "알람"/"제품" 같은 힌트 단어 없이 그냥 제품명/코드만
    #    입력한 경우. 이미 다른 DB 질문으로 인식되면(is_db_query) 여기서 안 건드림.
    if not is_db_query(question) and is_possible_product_query(question):
        matched_code = find_matching_product_code(fac_code, question.strip())
        if matched_code:
            date_range = extract_date_range(question)
            if date_range:
                p_start, p_end = date_range
                label = p_start.strftime("%Y-%m-%d")
            else:
                today = datetime.now().date()
                p_start = datetime(today.year, today.month, today.day, 0, 0, 0)
                p_end   = datetime(today.year, today.month, today.day, 23, 59, 59)
                label = "오늘"

            matched_lots = get_lots_by_product_like(fac_code, matched_code, p_start, p_end, limit=9999, exact=True)
            cnt = len(matched_lots)
            answer = (
                f"({label} 기준) '{matched_code}' 제품의 생산 건수는 {cnt}건입니다.\n\n"
                f"과거이력 또는 상세이력을 조회하시려면 질문영역탭에서 LOT/제품조회를 선택해주세요~"
            )
            log = save_chat_log(db, request.session_id, original_question, answer, "DB")
            return {
                "question": original_question, "answer": answer, "source": "DB",
                "chat_log_id": log.id, "show_feedback": check_show_feedback(),
                "components": [], "suggestions": []
            }

    # ── ✅ "지금 발생한 알람은 뭐가 있어?" — SCADA 연동된 설비면 실시간 상태로 답변
    #    ⚠️ source를 "SCADA"가 아니라 "DB"로 남김 — 문맥기억(get_recent_history)이
    #       "SCADA" 라벨은 다른 모드(설비상태조회 칩)의 이력으로 보고 제외하는데,
    #       이건 일반 대화 흐름이라 "그 알람들 조치방법은?" 같은 후속 질문이
    #       이어지려면 문맥에 남아있어야 함.
    if is_current_alarm_status_query(question) and not is_io_doc_query(question) and get_scada_source(fac_code):
        answer = answer_equipment_status(fac_code, question)
        log = save_chat_log(db, request.session_id, original_question, answer, "DB")
        return {
            "question": original_question, "answer": answer, "source": "DB",
            "chat_log_id": log.id, "show_feedback": check_show_feedback(),
            "components": [], "suggestions": []
        }

    # ── 3단계: DB 먼저 확인 → 실데이터 찾으면 매뉴얼(RAG) 호출 자체를 생략 ────────
    #    ⚠️ 예전엔 DB/RAG를 "병렬"로 돌렸는데, GPU가 한 번에 하나씩만 처리하는
    #       환경이라 실제로는 아무 이득이 없었고, 오히려 DB가 실데이터를 이미
    #       찾아서 나중에 버려질 매뉴얼 답변까지 매번 만들고 있었음(GPU 낭비).
    #       그래서 DB부터 순서대로 확인하고, 실데이터가 없을 때만 매뉴얼을 검색함.
    db_result  = None
    rag_result = None

    # ✅ "조치방법" 질문은 온도/알람 등 실시간 DB가 아니라 매뉴얼(RAG)로 답해야 하므로,
    #    "온도"/"알람" 같은 단어가 섞여있어도 DB 조회 자체를 건너뛴다.
    #    (안 그러면 엉뚱한 온도차트/알람표가 붙어서 매뉴얼 답변이 밀려나는 문제가 있었음)
    #    I/O 도면 질문(어느 입력/출력·단자·결선)도 DB를 건너뛴다 — "이상 신호" 같은 낱말에 알람 DB가 걸리지 않게
    if not is_remedy_query(question) and not is_io_doc_query(question) and is_db_query(question):
        db_result = db_chat(question, fac_code=fac_code, session_id=request.session_id)

    db_has_real_data_early = bool(db_result and db_result.get("components"))

    if not db_has_real_data_early:
        # ✅ DB에서 실데이터를 못 찾았거나(또는 애초에 DB질문이 아니었거나, 조치방법
        #    질문이라 DB를 건너뛴 경우) — 이때만 매뉴얼(RAG)을 검색한다.
        #    "조치방법" 질문은 "조치방법 알려줘" 같은 군더더기 없이, 증상/알람명만으로
        #    문서를 검색해야 관련 매뉴얼을 더 잘 찾음 (실제로 이 문제 확인됨 — 원문 그대로
        #    검색하면 못 찾는 경우가 있었음). 답변 생성(rag_chat)은 원래 질문 그대로 넘겨서
        #    LLM이 사용자의 전체 의도(조치방법을 원한다는 것)를 알고 답하게 함.
        search_query = question
        if is_remedy_query(question):
            subject = extract_remedy_subject(question)
            # ✅ "침탄2실 온도 저하 알람이 자주 발생하는데 왜 그런거야?"처럼 "왜/원인" 앞에
            #    "이/가 자주 발생하는데" 같은 문구가 낀 경우, extract_remedy_subject()의
            #    정규식(조치방법 계열 전용)으로는 못 잡는 경우가 있어서, 실패하면
            #    "...알람" 앞부분을 잘 뽑아내는 extract_alarm_keyword()로 한 번 더 시도함
            if not subject:
                subject = extract_alarm_keyword(question)
            if subject:
                search_query = subject

        docs = search_documents(search_query, request.file_id)
        if docs:
            result = rag_chat_or_clarify(question, docs, session_id=request.session_id)
            rag_result = {"answer": result["answer"], "docs": docs, "is_clarifying": result["is_clarifying"]}

    # ✅ 매뉴얼이 "확신 없어서 되묻는" 상황이면, 다른 출처와 섞지 않고
    #    되묻는 질문만 바로 돌려준다 — DB/FAQ와 섞으면 "찾았다"와 "되묻는다"가
    #    한 답변 안에서 어색하게 공존하게 됨
    if rag_result and rag_result.get("is_clarifying"):
        log = save_chat_log(db, request.session_id, original_question, rag_result["answer"], "매뉴얼(확인필요)")
        return {
            "question": original_question, "answer": rag_result["answer"], "source": "매뉴얼(확인필요)",
            "chat_log_id": log.id, "show_feedback": check_show_feedback(),
            "components": [], "suggestions": []
        }

    # ✅ 키워드 매칭으로 DB 조회가 안 걸렸어도, 매뉴얼 답변 문맥상
    #    온도/알람 데이터가 필요하다고 LLM이 판단하면 보강한다.
    #    (예: "히터 문제 있으면 뭘 확인해?" → 질문엔 "온도"가 없지만
    #     매뉴얼 답변이 "온도를 확인하라"는 내용이면 차트를 붙여준다)
    #    ⚠️ "조치방법" 질문은 이 보강도 건너뜀 — 여기서 차트를 붙이면 아래
    #       db_has_real_data 판정 때문에 매뉴얼 답변 텍스트 자체가 다시 밀려남
    if (not db_result and rag_result and rag_result.get("answer") and not is_remedy_query(question)
            and not is_io_doc_query(question)):
        context_needs = classify_context_needs(question, rag_result["answer"], session_id=request.session_id)
        if context_needs["needs_temp_chart"] or context_needs["needs_alarm_list"]:
            db_result = get_context_data(
                fac_code,
                need_temp=context_needs["needs_temp_chart"],
                need_alarm=context_needs["needs_alarm_list"]
            )

    # ── 결과 종합 ──────────────────────────────
    sources    = []
    components = []
    answers    = []

    # FAQ 답변
    if faq and faq.type == "answer":
        answers.append({"text": faq.answer, "source": "FAQ"})
        sources.append("FAQ")

    # ✅ DB가 이미 실제 데이터(차트/표 등)를 확실하게 찾았으면,
    #    매뉴얼(RAG) 검색 결과는 답변에서 제외한다.
    #    매뉴얼엔 애초에 실시간 센서값이 없어서, 둘을 섞으면
    #    "데이터를 찾았다"와 "확인할 수 없다"가 한 답변 안에서 모순되게 나오는 문제가 있었음.
    db_has_real_data = bool(db_result and db_result.get("components"))

    # RAG 답변 (DB가 실데이터를 이미 못 찾았을 때만 보조로 사용)
    if rag_result and not db_has_real_data:
        answers.append({"text": rag_result["answer"], "source": "매뉴얼"})
        sources.append("매뉴얼")

    # DB 답변
    if db_result:
        # ✅ get_context_data()처럼 answer 없이 components만 오는 경우도 있음
        if db_result.get("answer"):
            answers.append({"text": db_result["answer"], "source": "DB"})
            sources.append("DB")

        # ✅ db_chat()/get_context_data() 안에서 이미 result["components"]에
        #    temp_chart/alarm_table 등을 다 채워서 반환하므로, 여기서는 그대로 이어붙이기만 한다.
        if db_result.get("components"):
            components.extend(db_result["components"])

    # ── 최종 답변 생성 ─────────────────────────
    if not answers:
        if components:
            # ✅ 텍스트 답변 없이 컴포넌트만 있는 경우 (예: 로트 선택 목록, get_context_data 보강 등)
            #    LLM에 다듬어달라고 넘기면 실제 데이터를 모른 채 내용을 지어낼 수 있어서,
            #    답변은 비워두고 컴포넌트만 그대로 보여준다.
            final_answer = ""
            final_source = "DB"
            suggestions  = []
        else:
            final_answer = "학습되지 않은 데이터입니다. 담당자에게 문의하세요."
            final_source = "FALLBACK"
            suggestions  = []
    else:
        # ✅ 종합 답변 생성
        final_answer = generate_combined_answer(question, answers, session_id=request.session_id)
        final_source = "+".join(sources)
        suggestions  = generate_suggestions(question, final_answer, session_id=request.session_id)

    faq_score = getattr(faq, "score", None) if faq and hasattr(faq, "score") else None

    # ✅ 매뉴얼(RAG)이 실제로 답변에 쓰였을 때만 참조 파일/페이지를 뽑음
    #    (FAQ/DB만으로 답변된 경우엔 매뉴얼 참조가 없으니 None)
    ref_manual_list = None
    if rag_result and not db_has_real_data:
        ref_manual_list = extract_ref_manual(rag_result.get("docs"), db)

    # ✅ 페이지 정보가 있는 파일만 추려서, 부품매뉴얼과 동일한 컴포넌트로 화면에도 보여줌
    #    (엑셀 출신이라 시트만 있고 페이지가 없는 건 페이지버튼 형태로 못 보여줘서 화면 표시는 제외 —
    #     로그(ref_manual)에는 그대로 남아서 관리자 화면에서는 확인 가능)
    if ref_manual_list:
        page_refs = [f for f in ref_manual_list if f.get("pages")]
        if page_refs:
            components.append({"type": "manual_page_refs", "data": page_refs})

    ref_manual_json = json.dumps(ref_manual_list, ensure_ascii=False) if ref_manual_list else None
    log = save_chat_log(db, request.session_id, original_question,
                        final_answer, final_source, faq_score, ref_manual=ref_manual_json)

    return {
        "question":      original_question,
        "answer":        final_answer,
        "source":        final_source,
        "chat_log_id":   log.id,
        "show_feedback": check_show_feedback(),
        "components":    components,
        "suggestions":   suggestions,
        "lot_no":        db_result.get("lot_no")     if db_result else None,
        "chart_type":    db_result.get("chart_type") if db_result else None,
        "table_data":    db_result.get("table_data") if db_result else None,
    }

# =============================================
# 채팅 로그 조회
# =============================================
@router.get("/chat/logs")
def get_logs(db: Session = Depends(get_db)):
    from app.db.models import Feedback
    logs   = db.query(ChatLog).all()
    result = []
    for log in logs:
        feedback = db.query(Feedback).filter(
            Feedback.chat_log_id == log.id
        ).first()
        result.append({
            "id":           log.id,
            "session_id":   log.session_id,
            "question":     log.question,
            "answer":       log.answer,
            "source":       log.source,
            "created_at":   log.created_at,
            "star":         feedback.star         if feedback else None,
            "is_satisfied": feedback.is_satisfied if feedback else None,
            "site":         feedback.site         if feedback else None
        })
    return result

# =============================================
# FAQ 선택 → RAG 종합 답변
# =============================================
@router.post("/chat/faq/select")
def select_faq(request: FAQSelectRequest, db: Session = Depends(get_db)):
    col = get_faq_collection()

    result = col.get(
        ids=[request.faq_id],
        include=["documents", "metadatas"]
    )

    if not result["ids"]:
        return {"error": "FAQ를 찾을 수 없습니다."}

    raw_answer   = result["metadatas"][0]["answer"]
    faq_question = result["documents"][0]

    # ✅ RAG도 병렬로 검색해서 종합
    rag_result = None
    try:
        docs = search_documents(request.question)
        if docs:
            rag_result = {"answer": rag_chat(request.question, docs, session_id=request.session_id), "docs": docs}
    except Exception as e:
        print(f"[FAQ SELECT] RAG 검색 오류: {e}")

    answers = [{"text": raw_answer, "source": "FAQ"}]
    if rag_result:
        answers.append({"text": rag_result["answer"], "source": "매뉴얼"})

    final_answer = generate_combined_answer(request.question, answers, session_id=request.session_id)
    final_source = "FAQ+매뉴얼" if rag_result else "FAQ"

    ref_manual_list = extract_ref_manual(rag_result.get("docs"), db) if rag_result else None

    components = []
    if ref_manual_list:
        page_refs = [f for f in ref_manual_list if f.get("pages")]
        if page_refs:
            components.append({"type": "manual_page_refs", "data": page_refs})

    ref_manual_json = json.dumps(ref_manual_list, ensure_ascii=False) if ref_manual_list else None
    log = save_chat_log(db, request.session_id, request.question,
                        final_answer, final_source, ref_manual=ref_manual_json)

    return {
        "answer":        final_answer,
        "source":        final_source,
        "chat_log_id":   log.id,
        "show_feedback": check_show_feedback(),
        "components":    components,
        "suggestions":   generate_suggestions(request.question, final_answer, session_id=request.session_id)
    }

# =============================================
# ✅ 최근 작업/로트 목록에서 하나를 선택했을 때 상세정보 반환
#    (처리조건 + 온도추이 + 알람이력을 한 번에 반환)
# =============================================
@router.post("/chat/lot/select")
def select_lot(request: LotSelectRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()

    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}

    fac_code = session.fac_code
    detail = get_lot_detail(fac_code, request.lot_no, session_id=request.session_id)

    if not detail:
        return {"error": "NOT_FOUND", "message": (
            f"'{request.lot_no}' 와(과) 일치하는 LOT가 없습니다.\n"
            f"(LOT정보는 오늘 07시 기준으로 계산해서 7일전 날짜의 07시 ~ 내일 날짜의 07시까지의 "
            f"데이터만 조회 가능합니다. 삭제는 7일로 진행됩니다.)"
        )}

    log = save_chat_log(db, request.session_id,
                        f"[로트 선택] {request.lot_no}",
                        detail["answer"], "DB")

    return {
        "question":      f"{request.lot_no} 상세정보",
        "answer":        detail["answer"],
        "source":        "DB",
        "chat_log_id":   log.id,
        "show_feedback": check_show_feedback(),
        "components":    detail["components"],
        "suggestions":   [],
        "lot_no":        request.lot_no,
    }

# =============================================
# ✅ "LOT/제품정보 조회" — 정확한 LOT를 모를 때, 기간 + 제품명/LOT 부분일치로 찾음.
#    ⚠️ 캘린더 날짜 그대로 사용 (07시 시프트나 7일전 제한 없음) —
#       로트는 work_strt 기준, [date_from 00:00, date_to+1일 00:00) 범위
# =============================================
@router.post("/chat/lot/search")
def search_lots(request: LotSearchRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()
    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}
    fac_code = session.fac_code

    try:
        date_from_dt = datetime.strptime(request.date_from, "%Y-%m-%d")
        date_to_dt = datetime.strptime(request.date_to, "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        return {"error": "INVALID_DATE", "message": "날짜 형식이 올바르지 않습니다."}

    lots = search_lots_by_filter(
        fac_code, date_from_dt, date_to_dt,
        product_like=request.product_like, lot_like=request.lot_like
    )

    summary_text = f"기간 {request.date_from}~{request.date_to} 조건으로 LOT {len(lots)}건을 조회했습니다."
    save_chat_log(db, request.session_id, "[LOT/제품정보 조회]", summary_text, "DB")

    return {"lots": lots}

# =============================================
# ✅ "제품/거래처 조회" — 정확한 제품명을 모를 때, 기간 + 거래처명/제품명
#    부분일치로 제품을 먼저 찾고, 그중 하나를 골라(더블클릭) 그 제품의
#    로트이력(생산이력)을 본다. 캘린더 날짜 그대로 사용(07시 시프트/제한 없음).
# =============================================
@router.post("/chat/product/search")
def search_products(request: ProductSearchRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()
    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}
    fac_code = session.fac_code

    try:
        date_from_dt = datetime.strptime(request.date_from, "%Y-%m-%d")
        date_to_dt = datetime.strptime(request.date_to, "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        return {"error": "INVALID_DATE", "message": "날짜 형식이 올바르지 않습니다."}

    products = search_products_by_filter(
        fac_code, date_from_dt, date_to_dt,
        corp_like=request.corp_like, prod_like=request.prod_like
    )
    return {"products": products}


@router.post("/chat/product/lots")
def get_product_lots(request: ProductLotsRequest, db: Session = Depends(get_db)):
    """✅ 제품 검색 결과에서 더블클릭했을 때 호출 — 검색폼에서 이미 정했던
       시작일~종료일을 그대로 재사용해서, 기간을 또 물어볼 필요 없게 함."""
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()
    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}
    fac_code = session.fac_code

    try:
        date_from_dt = datetime.strptime(request.date_from, "%Y-%m-%d")
        date_to_dt = datetime.strptime(request.date_to, "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        return {"error": "INVALID_DATE", "message": "날짜 형식이 올바르지 않습니다."}

    lots = get_lots_by_product_like(
        fac_code, request.prod_code, date_from_dt, date_to_dt, limit=50, exact=True
    )
    return {"lots": lots}

# =============================================
# ✅ 챗봇 창 로드 시 "최근 로트 5개 / 많이 발생한 알람 5개"를 즉시 보여주기 위한
#    대시보드 조회 (10분마다 갱신되는 캐시를 그대로 반환 — DB를 직접 조회하지 않음)
#    ✅ session_id를 주면 "생산현황 조회" 자체도 대화이력에 남김 (칩 클릭도 이력에 남기는 요구사항)
# =============================================
@router.get("/chat/dashboard")
def get_dashboard(fac_code: str, session_id: Optional[str] = None, db: Session = Depends(get_db)):
    from app.core.dashboard_cache import get_dashboard as get_cached_dashboard
    from app.core.user_facility import is_fac_allowed_for

    # 2026-12-07: 세션 주인이 볼 수 없는 설비(사용자별 설비 제한)면 빈 결과
    if not is_fac_allowed_for(fac_code, None, session_id):
        return {"ready": False, "recent_lots": [], "top_alarms": []}

    data = get_cached_dashboard(fac_code)
    if not data:
        # 서버 켜진 지 얼마 안 돼서 아직 첫 갱신 전인 경우
        return {"ready": False, "recent_lots": [], "top_alarms": []}

    if session_id:
        lot_cnt   = len(data.get("recent_lots") or [])
        alarm_cnt = len(data.get("top_alarms") or [])
        summary_text = f"오늘 생산 로트 {lot_cnt}건, 상위 알람 {alarm_cnt}종을 조회했습니다."
        save_chat_log(db, session_id, "[생산현황 조회]", summary_text, "DB")

    return {
        "ready":       True,
        "recent_lots": data["recent_lots"],
        "top_alarms":  data["top_alarms"],
        "updated_at":  data["updated_at"],
    }

# =============================================
# ✅ 대시보드에서 알람을 선택했을 때 상세정보 반환
#    (최근 발생이력 + 3건 이상 반복이면 매뉴얼 안내까지)
# =============================================
@router.post("/chat/alarm/select")
def select_alarm(request: AlarmSelectRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()

    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}

    fac_code = session.fac_code
    detail = get_alarm_detail(fac_code, request.alarm_nm, session_id=request.session_id)

    if not detail:
        return {"error": "NOT_FOUND", "message": f"'{request.alarm_nm}' 알람 이력을 찾을 수 없습니다."}

    log = save_chat_log(db, request.session_id,
                        f"[알람 선택] {request.alarm_nm}",
                        detail["answer"], "DB")

    return {
        "question":      f"{request.alarm_nm} 상세정보",
        "answer":        detail["answer"],
        "source":        "DB",
        "chat_log_id":   log.id,
        "show_feedback": check_show_feedback(),
        "components":    detail["components"],
        "suggestions":   [],
        "alarm_nm":      request.alarm_nm,
    }

# =============================================
# ✅ FAQ 후보 — 대화이력에서 정확히 같은 문구로 3건 이상 반복된 질문 유형 목록.
#    "[로트 선택]"처럼 실제 답변이 매번 다를 수 있는 유형도 있어서, 각 그룹은
#    "예시 답변"(가장 최근 것 1건)만 대표로 붙여서 반환함 — 관리자가 검토 후
#    필요하면 이걸 참고해서 정식 FAQ(bot_adm_faq)로 등록하는 용도.
# =============================================
@router.get("/adm/faq-candidates")
def get_faq_candidates(min_count: int = 3, limit: int = 30):
    candidates = get_faq_candidates_from_logs(min_count=min_count, limit=limit)
    return {"candidates": candidates}

# =============================================
# ✅ "설비상태조회" 칩 전용 — ez_scada 실시간 알람/온도 상태에 답함
# =============================================
class EquipmentStatusRequest(BaseModel):
    session_id: str
    question: str

@router.post("/chat/equipment-status")
def equipment_status(request: EquipmentStatusRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()
    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}

    answer = answer_equipment_status(session.fac_code, request.question)
    log = save_chat_log(db, request.session_id, request.question, answer, "SCADA")

    return {
        "question": request.question, "answer": answer, "source": "SCADA",
        "chat_log_id": log.id, "show_feedback": check_show_feedback(),
        "components": [], "suggestions": []
    }


# =============================================
# ✅ "예(주소/코멘트를 압니다)" — 프롬프트에 자유입력한 태그 조회/쓰기
# =============================================
class TagQueryRequest(BaseModel):
    session_id: str
    question: str
    user_id: str = "guest"

@router.post("/chat/equipment-status/tag-query")
def equipment_tag_query(request: TagQueryRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()
    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}

    answer = answer_tag_query(session.fac_code, request.question, request.user_id)
    log = save_chat_log(db, request.session_id, request.question, answer, "SCADA")

    return {
        "question": request.question, "answer": answer, "source": "SCADA",
        "chat_log_id": log.id, "show_feedback": check_show_feedback(),
        "components": [], "suggestions": []
    }


# =============================================
# ✅ "아니오(모릅니다)" — 확대 모달용. 폴더별(탭)로 태그목록+현재값을 반환
# =============================================
@router.get("/chat/equipment-status/folders")
def equipment_status_folders(session_id: str, user_id: str = "guest", db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    session = db.query(AdmSession).filter(AdmSession.session_id == session_id).first()
    if not session or session.fac_code is None:
        return {"error": "FACILITY_NOT_SELECTED", "message": "설비를 먼저 선택해주세요."}

    folders = get_folder_tags_with_values(session.fac_code)
    return {"folders": folders, "can_write": can_write_scada(user_id)}


# =============================================
# ✅ 모달에서 "적용" 버튼 — 권한 있는 계정만 값 쓰기 허용
# =============================================
class TagWriteRequest(BaseModel):
    session_id: str
    user_id: str
    tag_name: str
    value: float

@router.post("/chat/equipment-status/write")
def equipment_status_write(request: TagWriteRequest, db: Session = Depends(get_db)):
    from app.db.models import AdmSession

    if not can_write_scada(request.user_id):
        return {"success": False, "message": "값 쓰기(적용) 권한이 없습니다."}

    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()
    if not session or session.fac_code is None:
        return {"success": False, "message": "설비를 먼저 선택해주세요."}

    result = write_tag_value(session.fac_code, request.tag_name, request.value)
    if result.get("success"):
        save_chat_log(db, request.session_id,
                      f"[설비상태 - 값적용] {request.tag_name}",
                      f"{request.tag_name}에 {request.value} 적용", "SCADA")
    return result


# =============================================
# ✅ 메인화면 "EZ BOT" 로고 클릭 시 — 시연 테스트 시나리오 보기/수정
#    bot_adm_config에 텍스트 하나로 저장 (config_key='DEMO_SCRIPT')
#    ⚠️ config_value 컬럼이 짧은 VARCHAR라면 긴 시나리오가 잘릴 수 있음 —
#       TEXT 타입인지 확인 필요(아니면 ALTER TABLE로 늘려주세요)
# =============================================
@router.get("/demo-script")
def get_demo_script():
    rows = execute_query(
        "SELECT config_value FROM ez_bot_mes.bot_adm_config WHERE config_key = 'DEMO_SCRIPT'"
    )
    text = rows[0]["config_value"] if rows else ""
    return {"text": text or ""}


class DemoScriptSaveRequest(BaseModel):
    text: str


@router.post("/demo-script")
def save_demo_script(request: DemoScriptSaveRequest):
    existing = execute_query(
        "SELECT 1 FROM ez_bot_mes.bot_adm_config WHERE config_key = 'DEMO_SCRIPT'"
    )
    if existing:
        execute_write(
            "UPDATE ez_bot_mes.bot_adm_config SET config_value = :v WHERE config_key = 'DEMO_SCRIPT'",
            {"v": request.text}
        )
    else:
        execute_write(
            "INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value) VALUES ('DEMO_SCRIPT', :v)",
            {"v": request.text}
        )
    return {"success": True}


# =============================================
# ✅ 알람별 매뉴얼 요약 캐시 삭제 — 매뉴얼 파일이 새로 바뀌었거나, 캐시된 내용이
#    이상하게 생성됐을 때 관리자가 이걸로 지우면 다음 조회 시 새로 생성됨.
#    (관리화면 UI는 아직 없음 — 우선 API만 열어둠, 필요하면 화면도 만들 수 있음)
# =============================================
# ⚠️ 2026-10-25 E 보안 정리: 누가 부르는지 알 수 없어 삭제가 누구에게나 열려 있었다.
#    관리 화면은 이제 자바(/bot/adm/config/alarm/manualCache/...)로 권한을 확인한 뒤 DB에서 직접 지우고,
#    이 두 삭제 경로는 내부 토큰(X-EZBOT-Internal-Token = PLC_INTERNAL_TOKEN)이 있을 때만 받는다.
def _internal_only(request: Request):
    if _token_ok(request):
        return None
    client = request.client.host if request.client else "-"
    print(f"[SECURITY] {request.url.path} 거부 - 내부 토큰 없음 (from {client})")
    return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden", "message": "권한이 없습니다."})


@router.delete("/adm/alarm-manual-cache")
def delete_alarm_manual_cache(request: Request, fac_code: str, alarm_nm: str):
    denied = _internal_only(request)
    if denied:
        return denied
    deleted = clear_cached_alarm_manual(fac_code, alarm_nm)
    return {"deleted": deleted}


# ✅ 알람별 개별 설정 화면(sys_settings.jsp)에서 "이 설비에 캐시된 알람이 뭐가
#    있는지" 보여주기 위한 조회 — 화면은 이 목록과 알람 목록을 공백 제거해서
#    매칭시켜 "캐시됨/생성시각"을 표시함
@router.get("/adm/alarm-manual-cache")
def get_alarm_manual_cache_list(fac_code: str):
    return {"items": list_alarm_manual_cache(fac_code)}


# ✅ 수동 "전체 비우기" — 업로드/삭제 시 자동으로 비워지긴 하지만, 그 외 상황
#    (예: DB에서 매뉴얼 파일을 직접 손댔거나, 그냥 한번 새로 만들고 싶을 때)을 위한 수동 버튼용
@router.delete("/adm/alarm-manual-cache/all")
def delete_all_alarm_manual_cache(request: Request, fac_code: Optional[str] = None):
    denied = _internal_only(request)
    if denied:
        return denied
    deleted = clear_all_alarm_manual_cache(fac_code=fac_code)
    return {"deleted": deleted}