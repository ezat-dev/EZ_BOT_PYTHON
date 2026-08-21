from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import ChatLog, FAQ, Keyword
from app.core.ollama import chat_with_ollama, refine_answer
from app.core.rag import search_documents, rag_chat, get_embeddings, get_faq_collection
from app.core.db_query import is_db_query, db_chat, get_context_data, get_lot_detail, get_alarm_detail
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, timedelta
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor
import os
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
# 연관 질문 생성
# =============================================
def generate_suggestions(question: str, answer: str) -> list:
    try:
        prompt = f"""질문과 답변을 보고 사용자가 다음에 궁금해할 질문 3개를 생성해주세요.
JSON 배열 형식으로만 반환하세요. 다른 텍스트는 절대 포함하지 마세요.
예시: ["질문1", "질문2", "질문3"]

질문: {question}
답변: {answer}

JSON:"""
        result = chat_with_ollama(prompt)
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
def classify_context_needs(question: str, manual_answer: str) -> dict:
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
        result  = chat_with_ollama(prompt)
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
# 채팅 로그 저장
# =============================================
def save_chat_log(db: Session, session_id: str, question: str,
                  answer: str, source: str, faq_score=None) -> ChatLog:
    log = ChatLog(
        session_id=session_id,
        question=question,
        answer=answer,
        source=source,
        faq_score=faq_score
    )
    db.add(log)
    db.commit()
    return log

# =============================================
# ✅ 종합 답변 생성 (FAQ + RAG + DB)
# =============================================
def generate_combined_answer(question: str, answers: list) -> str:
    if len(answers) == 1:
        raw    = answers[0]["text"]
        source = answers[0]["source"]
        return refine_answer(question, raw, source)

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
    return chat_with_ollama(prompt)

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
    question = request.question

    # ── 1단계: 키워드 ──────────────────────────
    keyword = search_keyword(question, db)
    if keyword:
        answer = keyword.response
        log = save_chat_log(db, request.session_id, question, answer, "KEYWORD")
        return {
            "question": question, "answer": answer, "source": "KEYWORD",
            "chat_log_id": log.id, "show_feedback": check_show_feedback(),
            "components": [], "suggestions": []
        }

    # ── 2단계: FAQ 검색 (정규화 적용) ──────────
    faq = search_faq(question, db, fac_code=fac_code)

    # FAQ 다중 답변 테이블
    if faq and faq.type == "faq_table":
        return {
            "type": "faq_table", "intro": faq.intro,
            "rows": faq.rows, "question": question, "source": "FAQ"
        }

    # ── 3단계: FAQ + RAG + DB 병렬 처리 ────────
    db_result  = None
    rag_result = None

    def run_db():
        if is_db_query(question):
            return db_chat(question, fac_code=fac_code)
        return None

    def run_rag():
        docs = search_documents(question, request.file_id)
        if docs:
            return {"answer": rag_chat(question, docs), "docs": docs}
        return None

    # ✅ 항상 RAG + DB 병렬 검색
    with ThreadPoolExecutor(max_workers=2) as executor:
        db_future  = executor.submit(run_db)
        rag_future = executor.submit(run_rag)
        db_result  = db_future.result()
        rag_result = rag_future.result()

    # ✅ 키워드 매칭으로 DB 조회가 안 걸렸어도, 매뉴얼 답변 문맥상
    #    온도/알람 데이터가 필요하다고 LLM이 판단하면 보강한다.
    #    (예: "히터 문제 있으면 뭘 확인해?" → 질문엔 "온도"가 없지만
    #     매뉴얼 답변이 "온도를 확인하라"는 내용이면 차트를 붙여준다)
    if not db_result and rag_result and rag_result.get("answer"):
        context_needs = classify_context_needs(question, rag_result["answer"])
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
        final_answer = generate_combined_answer(question, answers)
        final_source = "+".join(sources)
        suggestions  = generate_suggestions(question, final_answer)

    faq_score = getattr(faq, "score", None) if faq and hasattr(faq, "score") else None
    log = save_chat_log(db, request.session_id, question,
                        final_answer, final_source, faq_score)

    return {
        "question":      question,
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
            rag_result = {"answer": rag_chat(request.question, docs), "docs": docs}
    except Exception as e:
        print(f"[FAQ SELECT] RAG 검색 오류: {e}")

    answers = [{"text": raw_answer, "source": "FAQ"}]
    if rag_result:
        answers.append({"text": rag_result["answer"], "source": "매뉴얼"})

    final_answer = generate_combined_answer(request.question, answers)
    final_source = "FAQ+매뉴얼" if rag_result else "FAQ"

    log = save_chat_log(db, request.session_id, request.question,
                        final_answer, final_source)

    return {
        "answer":        final_answer,
        "source":        final_source,
        "chat_log_id":   log.id,
        "show_feedback": check_show_feedback(),
        "suggestions":   generate_suggestions(request.question, final_answer)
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
    detail = get_lot_detail(fac_code, request.lot_no)

    if not detail:
        return {"error": "NOT_FOUND", "message": f"{request.lot_no} 로트 정보를 찾을 수 없습니다."}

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
# ✅ 챗봇 창 로드 시 "최근 로트 5개 / 많이 발생한 알람 5개"를 즉시 보여주기 위한
#    대시보드 조회 (10분마다 갱신되는 캐시를 그대로 반환 — DB를 직접 조회하지 않음)
# =============================================
@router.get("/chat/dashboard")
def get_dashboard(fac_code: str):
    from app.core.dashboard_cache import get_dashboard as get_cached_dashboard

    data = get_cached_dashboard(fac_code)
    if not data:
        # 서버 켜진 지 얼마 안 돼서 아직 첫 갱신 전인 경우
        return {"ready": False, "recent_lots": [], "top_alarms": []}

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
    detail = get_alarm_detail(fac_code, request.alarm_nm)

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