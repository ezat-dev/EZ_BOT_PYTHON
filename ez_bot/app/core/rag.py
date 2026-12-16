from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import FAQ
from pydantic import BaseModel
from typing import Optional
import chromadb
from langchain_ollama import OllamaEmbeddings
import os
import re

router = APIRouter()

# ✅ ChromaDB 경로
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma_db")

# ✅ RAG 검색 임계값 (.env에서 관리, 기존엔 0.3으로 하드코딩되어 있었음)
RAG_SEARCH_THRESHOLD = float(os.getenv("RAG_THRESHOLD_HIGH", "0.5"))
# ✅ "확신은 없지만 아예 무관하진 않은" 애매한 구간의 하한선 — 이 구간에 걸리면
#    억지로 답변을 만들지 않고 "혹시 이거 물어보신 건가요?" 되묻기로 감
RAG_SEARCH_THRESHOLD_LOW = float(os.getenv("RAG_THRESHOLD_LOW", "0.35"))
# ✅ 부품매뉴얼 모드 전용 — OCR로 뽑은 텍스트는 표/레이아웃이 흐트러져서 내용이 맞아도
#    임베딩 유사도 점수가 낮게 나오는 경우가 많음. 이미 사용자가 직접 들어온 경로고
#    경고 문구도 항상 붙으니, 기준을 조금 더 관대하게 잡음.
RAG_SEARCH_THRESHOLD_MANUAL = float(os.getenv("RAG_THRESHOLD_MANUAL", "0.25"))
# ✅ 매뉴얼 답변 근거 검사 기준(2026-10-25) — 답변이 발췌 문맥에서 나온 비율(answer_grounding)이 이보다 낮으면
#    "못 찾음"으로 돌린다. 검색 점수는 무관한 질문도 0.55까지 나와서(실측 "오늘 날씨 어때" 0.554) 점수로는 못 거른다.
#    실측 17건: 관련 질문 답 0.88 이상, 무관 질문 답 0.26 이하.
MANUAL_GROUNDING_MIN = float(os.getenv("RAG_MANUAL_GROUNDING_MIN", "0.5"))
MANUAL_NOT_FOUND = "매뉴얼에서 관련 내용을 찾지 못했습니다."

# ✅ 매뉴얼 모드 답변 전용 system — 기본 페르소나("네, 질문 주신…"으로 시작, 마크다운 사용)가 프롬프트의
#    "마크다운 금지·없으면 찾지 못했다고만" 규칙과 부딪혀, 못 찾은 답도 인사말로 시작해 화면이 못 알아봤다(2026-10-25 실측)
MANUAL_ANSWER_SYSTEM = ("당신은 제조 설비 매뉴얼에서 발췌한 문장만으로 답하는 도우미입니다. 반드시 한국어로만 답하세요. "
                        "인사말이나 \"네, 질문 주신 내용에 대한 답변입니다\" 같은 서두 없이 바로 답하세요. "
                        f"[매뉴얼 내용]에 질문에 대한 근거가 없으면 다른 말 없이 \"{MANUAL_NOT_FOUND}\"라고만 답하세요. "
                        "이모지는 쓰지 마세요.")


def answer_grounding(answer: str, context: str) -> float:
    """답변이 발췌 문맥에 근거한 정도(0~1) — 둘 중 큰 값:
       · 한글 2글자 묶음 중 문맥에 있는 비율(한글 매뉴얼을 그대로 옮긴 답)
       · 영문·숫자 토큰(모델명·수치·단위·영문 용어) 중 문맥에 있는 비율(영문 매뉴얼을 한국어로 옮긴 답은 한글이 안 겹친다)
       LLM이 지어낸 답(레시피·일반 상식)은 둘 다 0 가까이 나온다."""
    def hangul_bigrams(s):
        s = re.sub(r"[^가-힣]", "", s)
        return {s[i:i + 2] for i in range(len(s) - 1)}

    def tokens(s):
        # 두 글자 이상만 — 한 자리 숫자("1", 단계 번호)는 어느 매뉴얼에나 있어 지어낸 답도 통과시킨다
        return {t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/]*[A-Za-z0-9]", s)}

    a = (answer or "").replace(MANUAL_NOT_FOUND, "")
    ctx = context or ""
    hb = hangul_bigrams(a)
    hangul = len(hb & hangul_bigrams(ctx)) / len(hb) if hb else 0.0
    tk = tokens(a)
    ctx_lower = ctx.lower()
    ascii_ratio = sum(1 for t in tk if t in ctx_lower) / len(tk) if tk else 0.0
    return max(hangul, ascii_ratio)

# =============================================
# ✅ 싱글톤 — 앱 시작 시 한 번만 로드
# =============================================
_embeddings = None
_chroma_client = None
_faq_collection = None

def get_embeddings() -> OllamaEmbeddings:
    """bge-m3 임베딩 모델 싱글톤"""
    global _embeddings
    if _embeddings is None:
        print("[INIT] bge-m3 임베딩 모델 로드 중...")
        _embeddings = OllamaEmbeddings(model="bge-m3")
        print("[INIT] bge-m3 임베딩 모델 로드 완료")
    return _embeddings

def get_chroma_client() -> chromadb.PersistentClient:
    """ChromaDB 클라이언트 싱글톤"""
    global _chroma_client
    if _chroma_client is None:
        print("[INIT] ChromaDB 클라이언트 연결 중...")
        _chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
        print("[INIT] ChromaDB 클라이언트 연결 완료")
    return _chroma_client

def get_faq_collection():
    """FAQ 컬렉션 싱글톤"""
    global _faq_collection
    if _faq_collection is None:
        client = get_chroma_client()
        _faq_collection = client.get_or_create_collection(
            "faq_collection",
            metadata={"hnsw:space": "cosine"}
        )
    return _faq_collection

def reset_faq_collection_cache():
    """FAQ 컬렉션 캐시 초기화 (재생성 시 사용)"""
    global _faq_collection
    _faq_collection = None

# =============================================
# ✅ 구조화된 시트(엑셀) 청크 보강
#    "설비의 구성: A-B-C" 같은 짧은 목록 청크가 검색되면,
#    같은 시트 안에서 A/B/C 각각의 세부 스펙 행들을 추가로 모아온다.
#    (벡터 유사도만으론 짧은 스펙 문장이 top-N 밖으로 밀려서 누락되는 경우가 많음)
# =============================================
def _extract_candidate_terms(text: str) -> list:
    """콤마/하이픈으로 나열된 짧은 명사들을 후보 용어로 추출 (구성 목록 문장 대응)"""
    tail = text.split("내용:")[-1] if "내용:" in text else text
    parts = re.split(r"[-,/·]", tail)
    return [p.strip() for p in parts if 1 < len(p.strip()) <= 12]

def _expand_with_sheet_siblings(docs: list) -> list:
    """검색된 문서 중 구조화 시트 출신이 있으면, 같은 시트에서 관련 세부 행들을 추가로 모아 붙인다."""
    client = get_chroma_client()
    try:
        col = client.get_collection("rag_collection")
    except Exception:
        return docs

    existing_texts = {d["content"] for d in docs}
    extra_docs = []

    for d in docs:
        sheet = d.get("metadata", {}).get("sheet")
        if not sheet:
            continue

        terms = _extract_candidate_terms(d["content"])
        if not terms:
            continue

        try:
            sheet_all = col.get(where={"sheet": sheet}, include=["documents"])
        except Exception:
            continue

        for doc_text in sheet_all.get("documents", []):
            if doc_text in existing_texts:
                continue
            if any(term and term in doc_text for term in terms):
                existing_texts.add(doc_text)
                extra_docs.append({
                    "content":  doc_text,
                    "metadata": {"sheet": sheet},
                    "score":    None,  # 유사도 검색이 아니라 규칙 기반으로 보강된 항목
                    "confident": True  # ✅ 이미 확신 있는 문서에 딸려나온 보강 항목이라 확신으로 취급
                })

    return docs + extra_docs

# =============================================
# RAG 문서 검색
# =============================================
def search_documents(question: str, file_id: str = None):
    """RAG 문서 검색"""
    try:
        client = get_chroma_client()
        embeddings = get_embeddings()

        # RAG 컬렉션 조회
        try:
            col = client.get_collection("rag_collection")
        except:
            return None

        query_vec = embeddings.embed_query(question)
        results = col.query(
            query_embeddings=[query_vec],
            n_results=5,
            include=["documents", "distances", "metadatas"]
        )

        if not results["ids"][0]:
            return None

        docs = []
        for i in range(len(results["ids"][0])):
            score = 1 - results["distances"][0][i]
            # ✅ 예전엔 HIGH 미만이면 그냥 버렸는데, LOW~HIGH 구간("애매함")도
            #    일단 살려두고 confident=False로 표시함 — 이 구간만 있으면
            #    답변 대신 "혹시 이거 물어보신 건가요?" 되묻기로 유도하기 위함
            if score < RAG_SEARCH_THRESHOLD_LOW:
                continue
            metadata = results["metadatas"][0][i]
            # ✅ 부품매뉴얼은 OCR 여부와 상관없이 평소 질문 답변에서 항상 제외
            #    (부품매뉴얼 모드 — 칩으로 진입했을 때만 파일 자체를 찾아서 보여주는 방식으로만 접근)
            if metadata.get("doc_type") == "부품매뉴얼":
                continue
            # ✅ OCR로 뽑아낸 청크도 평소 질문 답변에 안 씀 (모델명/스펙 오인식 위험 — 실제로 확인된 문제)
            if metadata.get("ocr"):
                continue
            docs.append({
                "content":   results["documents"][0][i],
                "metadata":  metadata,
                "score":     round(score, 4),
                "confident": score >= RAG_SEARCH_THRESHOLD
            })
        if not docs:
            return None

        # ✅ 구조화 시트(엑셀) 출신 청크는 같은 시트의 관련 세부 행들을 추가로 모아준다
        docs = _expand_with_sheet_siblings(docs)
        return docs

    except Exception as e:
        print(f"[RAG] 검색 오류: {e}")
        return None

def search_manual_content(question: str, file_ids: list) -> list:
    """✅ 부품매뉴얼 모드 전용 검색 — 평소 질문(search_documents)과 달리 부품매뉴얼도 포함하고,
       OCR로 뽑은 청크도 포함한다 (사용자가 이미 이 모드에 직접 들어온 상태고,
       답변에 OCR 경고 문구가 항상 붙으므로 완전히 막기보다는 참고용으로 보여주는 게 나음).
       '이미 찾은 특정 파일들'로만 스코프를 좁힌다 (엉뚱한 파일 내용이 섞이는 것 방지)."""
    try:
        client = get_chroma_client()
        embeddings = get_embeddings()

        try:
            col = client.get_collection("rag_collection")
        except:
            return None

        query_vec = embeddings.embed_query(question)
        file_id_strs = [str(fid) for fid in file_ids]

        results = col.query(
            query_embeddings=[query_vec],
            n_results=8,
            where={"file_id": {"$in": file_id_strs}},
            include=["documents", "distances", "metadatas"]
        )

        if not results["ids"][0]:
            return None

        docs = []
        for i in range(len(results["ids"][0])):
            score = 1 - results["distances"][0][i]
            if score < RAG_SEARCH_THRESHOLD_MANUAL:
                continue
            metadata = results["metadatas"][0][i]
            docs.append({
                "content":  results["documents"][0][i],
                "metadata": metadata,
                "score":    round(score, 4)
            })
        return docs or None

    except Exception as e:
        print(f"[RAG] 부품매뉴얼 검색 오류: {e}")
        return None


def rag_chat_with_pages(question: str, docs: list, session_id: str = None) -> dict:
    """✅ rag_chat과 동일하게 발췌 조합 방식으로 답하되, 참고한 페이지 번호도 같이 반환한다.
       ⚠️ 부품매뉴얼은 표/도식/이미지가 많은 카탈로그류가 대부분이라, 텍스트로 안 뽑히는
          이미지 뒤에 이어지는 설명이 있을 수 있음 — 항상 주의 문구를 붙여서 안내한다.
       ✅ 페이지는 파일별로 구분해서 반환 (여러 파일이 매칭됐을 때 어느 파일 몇쪽인지 알 수 있게)
       ✅ 근거 검사(2026-10-25): LLM이 못 찾았다고 하거나 답이 발췌에 근거하지 않으면(answer_grounding 미달)
          answer=None, not_found=True 로 돌려준다 — 위젯은 "원본 파일을 직접 열람" 안내로 바꿔 보여준다."""
    answer = rag_chat(question, docs, session_id=session_id, system_prompt=MANUAL_ANSWER_SYSTEM)
    context = "\n\n".join(d["content"] for d in docs)
    grounding = answer_grounding(answer, context)
    if (answer or "").strip().startswith(MANUAL_NOT_FOUND) or grounding < MANUAL_GROUNDING_MIN:
        print(f"[RAG] 매뉴얼 답변 근거 부족 → 못 찾음 처리 (grounding={grounding:.2f}, 기준 {MANUAL_GROUNDING_MIN}) "
              f"q={question[:40]!r} 답={(answer or '')[:60]!r}")
        return {"answer": None, "pages_by_file": {}, "not_found": True, "grounding": round(grounding, 2)}

    # ✅ file_id별로 페이지를 묶어서 반환 — 어느 파일의 몇 쪽인지 나중에 files.py에서
    #    파일명과 매칭할 수 있게 (files.py가 file_id → filename을 알고 있음)
    pages_by_file = {}
    for d in docs:
        file_id = d["metadata"].get("file_id")
        page = d["metadata"].get("page")
        if file_id is None or page is None:
            continue
        pages_by_file.setdefault(file_id, set()).add(page + 1)  # 0-based → 1-based 보정

    pages_by_file = {fid: sorted(p) for fid, p in pages_by_file.items()}

    # ✅ 답변에 쓰인 청크 중 OCR로 뽑은 게 하나라도 있으면, 더 강한 경고로 교체
    #    (OCR은 특히 모델명/숫자 오인식 위험이 크므로 일반 경고보다 더 명확하게 안내)
    used_ocr = any(d["metadata"].get("ocr") for d in docs)

    if used_ocr:
        caution = ("\n\n<u><strong>주의: 이 답변은 OCR(광학문자인식)로 추출한 내용을 포함합니다. "
                   "스캔 품질에 따라 모델명·숫자·기호 등이 실제와 다르게 인식됐을 수 있으니, "
                   "반드시 원문 파일에서 다시 한 번 확인해주세요.</strong></u>")
    else:
        caution = ("\n\n<u><strong>주의: 파일 내 이미지·도식 등으로 표현된 내용은 이 요약에 반영되지 않았을 수 있습니다. "
                   "정확한 확인을 위해 원문 파일도 함께 참고해주세요.</strong></u>")

    return {"answer": answer + caution, "pages_by_file": pages_by_file, "not_found": False,
            "grounding": round(grounding, 2)}


def rag_chat(question: str, docs: list, session_id: str = None, system_prompt: str = None) -> str:
    """RAG 답변 생성 — 매뉴얼 문장을 그대로 조합(발췌)하는 방식, 재해석/창작 금지"""
    from app.core.ollama import chat_with_ollama
    context = "\n\n".join([d["content"] for d in docs])
    prompt = f"""아래는 매뉴얼 문서에서 발췌한 내용입니다.

⚠️ 매우 중요한 규칙 (반드시 지킬 것):
1. 답변은 [매뉴얼 내용]에 있는 문장을 그대로 가져와 조합해서 구성하세요.
   새로운 표현으로 바꿔 쓰거나(paraphrase), 의미를 재해석하지 마세요.
2. 여러 문장을 순서대로 정리하거나 이어 붙이는 것은 괜찮지만,
   문장 자체의 단어나 수치, 표현은 [매뉴얼 내용] 그대로 유지하세요.
3. 당신이 원래 알고 있는 일반 지식, 추측, 인터넷에서 봤을 법한 정보는 절대 추가하지 마세요.
4. ⚠️ [매뉴얼 내용]에 장비/부품의 "이름"만 나열되어 있고 그 기능이나 역할을 설명하는
   문장이 없다면, 절대로 기능을 추측해서 만들어내지 마세요.
   그런 경우엔 이름만 나열하고, "역할" 같은 문구는 붙이지 마세요.
5. [매뉴얼 내용]만으로는 질문에 답할 수 없다면, 다른 내용을 지어내지 말고
   "매뉴얼에서 관련 내용을 찾지 못했습니다."라고만 답변하세요.
   예: 질문이 "온도조절기 교체 방법"인데 [매뉴얼 내용]엔 "온도조절기 사양"만 있다면,
   사양 정보를 교체방법인 것처럼 답하지 말고 위 문구로만 답하세요.
6. ⚠️ [매뉴얼 내용]에 실제로 없는 원인/조치/수치를 "일반적으로", "보통", "예를 들어"
   같은 표현으로 그럴듯하게 지어내지 마세요. 실제로 자주 나오는 실수입니다 —
   매뉴얼에 없는 내용을 당신이 알고 있는 지식으로 채워서 답하면 절대 안 됩니다.
7. "전문가의 도움을 받으세요", "안전을 최우선으로 하세요" 같은 마무리 안내 문구도
   그 문장이 [매뉴얼 내용]에 실제로 있을 때만 쓰세요. 스스로 마무리 멘트를 지어내지 마세요.
8. 마크다운 기호(**, ## 등)는 사용하지 마세요.
9. 반드시 한국어로 답변하세요.

[매뉴얼 내용]
{context}

[질문]
{question}

[답변 — 위 매뉴얼 문장을 그대로 조합해서 작성, 재해석 금지]:"""
    # system_prompt 를 안 주면 기존과 같은 기본 페르소나(일반 RAG·반복알람 경로는 그대로)
    return chat_with_ollama(prompt, session_id=session_id, system_prompt=system_prompt)


# =============================================
# ⚠️ 현재 미사용 — 반복 알람 배치 요약 시도했다가 되돌림 (db_query.py의
#    check_repeated_alarm_manual()에서 더 이상 이 함수를 호출하지 않음).
#    실제 테스트에서 알람 여러개를 한 프롬프트에 묶으니, LLM이 @@마커@@ 형식도
#    자주 놓치고 매뉴얼에 없는 내용까지 지어내는 문제가 있어서(확인됨) 원래대로
#    알람마다 개별 호출(rag_chat)하는 방식으로 복귀함. 코드는 참고용으로 남겨둠.
# =============================================
def rag_chat_batch_alarms(alarm_docs: dict, session_id: str = None) -> dict:
    """alarm_docs: {알람명: docs리스트} — 알람마다 이미 검색된 매뉴얼 문서 묶음.
       반환: {알람명: 답변텍스트 또는 None}"""
    from app.core.ollama import chat_with_ollama

    names = list(alarm_docs.keys())
    if not names:
        return {}
    if len(names) == 1:
        # 하나뿐이면 굳이 배치(마커+파싱)로 안 가고 기존 단건 방식 그대로 사용 — 더 안정적
        name = names[0]
        return {name: rag_chat(f"{name} 알람의 원인과 조치방법", alarm_docs[name], session_id=session_id)}

    sections = []
    for name in names:
        context = "\n\n".join([d["content"] for d in alarm_docs[name]])
        sections.append(f"@@{name}@@\n{context}")
    manual_block = "\n\n".join(sections)

    alarm_name_list = "\n".join(f"- {n}" for n in names)
    prompt = f"""아래는 여러 알람 각각에 대해 매뉴얼 문서에서 발췌한 내용입니다.
알람마다 "원인과 조치방법"을 정리해서 답변해주세요.

[답변해야 할 알람 목록 — 정확히 이 {len(names)}개만, 순서도 이대로]
{alarm_name_list}

⚠️ 매우 중요한 규칙 (반드시 지킬 것):
1. 답변은 각 알람의 [매뉴얼 발췌]에 있는 문장을 그대로 가져와 조합해서 구성하세요.
   새로운 표현으로 바꿔 쓰거나(paraphrase), 의미를 재해석하지 마세요.
2. 당신이 원래 알고 있는 일반 지식, 추측은 절대 추가하지 마세요.
3. 특정 알람의 발췌 내용만으로는 원인/조치를 알 수 없다면, 그 알람은
   "매뉴얼에서 관련 내용을 찾지 못했습니다."라고만 답변하세요.
4. ⚠️ 절대로 위 [답변해야 할 알람 목록]에 없는 다른 알람이나 알람코드를 예시로
   만들어서 보여주지 마세요. [매뉴얼 발췌] 안에 다른 알람 사례(코드/번호 등)가
   섞여 있어도, 그건 참고만 하고 답변 대상은 반드시 위 목록의 알람명으로만 하세요.
5. 마크다운 기호(**, ##, ```, 이모지 등)는 절대 사용하지 마세요. 반드시 한국어로만 답변하세요.
   "네, 질문 주신..." 같은 인사말이나 다른 안내문 없이, 바로 아래 형식으로만 출력하세요.
6. ⚠️ 출력 형식을 반드시 정확히 지키세요 — 각 알람 답변 앞에 "@@알람명@@"을
   그대로(대괄호나 따옴표 없이) 붙이고, 그 알람명은 위 [답변해야 할 알람 목록]에 나온
   것과 정확히 똑같은 글자로 쓰세요.

[매뉴얼 발췌]
{manual_block}

[출력 형식 — 이 형태로만, 다른 텍스트 없이]
@@{names[0]}@@
(이 알람의 원인과 조치방법)
@@{names[1] if len(names) > 1 else names[0]}@@
(이 알람의 원인과 조치방법)

지금 바로 위 형식 그대로 출력하세요:"""

    # ✅ 이 호출은 "친절한 챗봇 페르소나" 시스템 프롬프트와 충돌하면 안 되므로
    #    (인사말/마크다운 강제 지시가 @@마커@@ 형식 요구와 부딪혀서, 실제로 LLM이
    #    엉뚱한 알람 예시를 만들어내는 문제가 있었음 — 확인됨) 중립적인 시스템
    #    프롬프트로 완전히 대체해서 호출한다.
    neutral_system = ("당신은 지시받은 출력 형식을 한 글자도 벗어나지 않고 정확히 지키는 "
                       "어시스턴트입니다. 인사말, 마크다운 기호, 추가 설명은 절대 붙이지 않고 "
                       "요청받은 형식 그대로만 출력하세요.")
    raw = chat_with_ollama(prompt, session_id=session_id, system_prompt=neutral_system)

    # ✅ "@@알람명@@" 마커 기준으로 잘라서 알람별로 분배
    result = {name: None for name in names}
    parts = raw.split("@@")
    # split 결과 예: ["", "알람A", "\n내용...\n", "알람B", "\n내용...\n"] 형태
    i = 1
    while i < len(parts) - 1:
        marker = parts[i].strip()
        body = parts[i + 1].lstrip("@").strip() if i + 1 < len(parts) else ""
        matched = next((n for n in names if n == marker or n in marker or marker in n), None)
        if matched and body:
            result[matched] = body
        i += 2

    # ✅ 혹시 파싱이 하나도 안 먹혔으면(형식을 완전히 안 지킨 경우), 안전하게
    #    단건 방식으로 하나씩 다시 시도 — 배치가 실패해도 결과 자체는 나오게 함
    if not any(result.values()):
        print("[RAG] 알람 배치 요약 파싱 실패 — LLM 원문(전체):")
        print("=" * 60)
        print(raw)
        print("=" * 60)
        print("[RAG] 단건 방식으로 재시도")
        for name in names:
            result[name] = rag_chat(f"{name} 알람의 원인과 조치방법", alarm_docs[name], session_id=session_id)

    return result


# =============================================
# ✅ 확신도 기반 분기 — 확신 있는(HIGH 이상) 문서가 하나도 없이 애매한(LOW~HIGH)
#    문서만 있으면, 억지로 답변을 지어내는 대신 "혹시 이거 물어보신 건가요?"로 되물음.
#    (실제로 매뉴얼에 없는 내용이 답변에 섞여 들어가던 문제 완화용)
# =============================================
def rag_chat_or_clarify(question: str, docs: list, session_id: str = None) -> dict:
    """반환: {"answer": str, "is_clarifying": bool}"""
    from app.core.ollama import chat_with_ollama

    has_confident = any(d.get("confident") for d in docs)
    if has_confident:
        # ✅ 애매한 문서가 섞여있으면 답변 재료로 안 씀 — 확신 있는 것만 골라서 답변
        confident_docs = [d for d in docs if d.get("confident")]
        return {"answer": rag_chat(question, confident_docs, session_id=session_id), "is_clarifying": False}

    # ✅ 확신 있는 문서가 하나도 없음 — 가장 점수 높은 애매한 문서를 힌트로 삼아 되물음
    top_doc = max(docs, key=lambda d: d.get("score") or 0)
    prompt = f"""사용자가 다음과 같이 질문했습니다: "{question}"

매뉴얼에서 관련성이 확실하지 않은 아래 내용만 찾았습니다:
{top_doc['content'][:200]}

이 내용이 사용자 질문과 정확히 일치하는지 확신할 수 없는 상황입니다.
답변을 만들어내지 말고, 사용자에게 무엇을 원하는지 정중하게 되묻는
한국어 문장을 1~2문장으로만 작성하세요. 위 내용을 인용하며 "혹시 OOO를
물어보신 건가요?" 같은 형태로 구체적으로 되물으세요. 마크다운 기호는 쓰지 마세요.

되묻는 질문:"""
    clarify_text = chat_with_ollama(prompt, session_id=session_id)
    return {"answer": clarify_text.strip(), "is_clarifying": True}

# =============================================
# API 라우터
# =============================================
class FAQCreate(BaseModel):
    question: str
    answer: str
    category: Optional[str] = None
    fac_code: Optional[int] = None

class FAQSyncRequest(BaseModel):
    action: str
    id: int
    question: Optional[str] = None
    answer: Optional[str] = None
    fac_code: Optional[int] = None

@router.post("/faq")
def create_faq(request: FAQCreate, db: Session = Depends(get_db)):
    faq = FAQ(
        question=request.question,
        answer=request.answer,
        category=request.category,
        fac_code=request.fac_code,
        use_yn='Y'
    )
    db.add(faq)
    db.commit()
    db.refresh(faq)

    embeddings = get_embeddings()  # ✅ 싱글톤
    vector = embeddings.embed_query(faq.question)

    col = get_faq_collection()  # ✅ 싱글톤
    col.upsert(
        ids=[str(faq.id)],
        documents=[faq.question],
        embeddings=[vector],
        metadatas=[{
            "answer":   faq.answer,
            "fac_code": str(faq.fac_code) if faq.fac_code is not None else ""
        }]
    )
    return faq

@router.get("/faq")
def get_faq_list(db: Session = Depends(get_db)):
    return db.query(FAQ).filter(FAQ.use_yn == 'Y').all()

@router.put("/faq/{faq_id}")
def update_faq(faq_id: int, request: FAQCreate, db: Session = Depends(get_db)):
    faq = db.query(FAQ).filter(FAQ.id == faq_id).first()
    faq.question = request.question
    faq.answer   = request.answer
    faq.category = request.category
    faq.fac_code = request.fac_code
    db.commit()
    db.refresh(faq)

    embeddings = get_embeddings()  # ✅ 싱글톤
    vector = embeddings.embed_query(faq.question)

    col = get_faq_collection()  # ✅ 싱글톤
    col.upsert(
        ids=[str(faq_id)],
        documents=[faq.question],
        embeddings=[vector],
        metadatas=[{
            "answer":   faq.answer,
            "fac_code": str(faq.fac_code) if faq.fac_code is not None else ""
        }]
    )
    return faq

@router.delete("/faq/{faq_id}")
def delete_faq(faq_id: int, db: Session = Depends(get_db)):
    faq = db.query(FAQ).filter(FAQ.id == faq_id).first()
    faq.use_yn = 'N'
    db.commit()

    col = get_faq_collection()  # ✅ 싱글톤
    col.delete(ids=[str(faq_id)])
    return {"message": "삭제 완료"}

@router.post("/faq/sync")
def sync_faq(request: FAQSyncRequest):
    embeddings = get_embeddings()  # ✅ 싱글톤
    col = get_faq_collection()     # ✅ 싱글톤

    if request.action in ("INSERT", "UPDATE"):
        vector = embeddings.embed_query(request.question)
        col.upsert(
            ids=[str(request.id)],
            documents=[request.question],
            embeddings=[vector],
            metadatas=[{
                "answer":   request.answer or "",
                "fac_code": str(request.fac_code) if request.fac_code is not None else ""
            }]
        )
    elif request.action == "DELETE":
        col.delete(ids=[str(request.id)])

    return {"message": "동기화 완료"}

@router.post("/faq/sync/all")
def sync_all_faq(db: Session = Depends(get_db)):
    faqs = db.query(FAQ).filter(FAQ.use_yn == 'Y').all()
    if not faqs:
        return {"message": "FAQ 없음"}

    embeddings = get_embeddings()  # ✅ 싱글톤

    # 컬렉션 재생성
    client = get_chroma_client()
    try:
        client.delete_collection("faq_collection")
    except:
        pass

    reset_faq_collection_cache()  # ✅ 캐시 초기화

    col = client.create_collection(
        name="faq_collection",
        metadata={"hnsw:space": "cosine"}
    )

    # ✅ 전역 캐시 갱신
    global _faq_collection
    _faq_collection = col

    questions = [faq.question for faq in faqs]
    vectors = []
    for i, q in enumerate(questions):
        vec = embeddings.embed_query(q)
        vectors.append(vec)
        if i % 10 == 0:
            print(f"[SYNC] 임베딩 진행: {i+1}/{len(questions)}")

    print(f"[SYNC] 임베딩 완료. 차원: {len(vectors[0])}")

    col.upsert(
        ids=[str(faq.id) for faq in faqs],
        documents=questions,
        embeddings=vectors,
        metadatas=[{
            "answer":   faq.answer,
            "fac_code": str(faq.fac_code) if faq.fac_code is not None else ""
        } for faq in faqs]
    )
    return {"message": f"{len(faqs)}건 동기화 완료"}

# =============================================
# 파일 처리 (PDF, TXT 등 → RAG 벡터화)
# =============================================
def _excel_shape_texts(file_path: str) -> dict:
    """✅ 2026-12-15: 엑셀 도형·텍스트 상자 안의 글자 → {시트 이름: [도형 글, …]} (위→아래, 왼→오른 순서)
       openpyxl은 도형 글자를 읽지 않는다 — 설명서류 엑셀은 순서도·설명을 도형으로 그린 경우가 많아 따로 읽는다.
       xlsx(zip)만. 그림(이미지) 속 글자는 읽지 못한다. 실패하면 빈 dict(셀 내용만으로 진행)."""
    import posixpath
    import re as _re
    import zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
          "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
          "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}

    def rels(z, path):
        """그 파일의 관계 {rId: 대상 경로(zip 안 절대경로)}"""
        d, b = posixpath.split(path)
        rp = posixpath.join(d, "_rels", b + ".rels")
        if rp not in z.namelist():
            return {}
        out = {}
        for r in ET.fromstring(z.read(rp)).findall("pr:Relationship", ns):
            t = r.get("Target") or ""
            out[r.get("Id")] = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(d, t))
        return out

    try:
        z = zipfile.ZipFile(file_path)
    except Exception:
        return {}
    result = {}
    try:
        wb_rels = rels(z, "xl/workbook.xml")
        for sh in ET.fromstring(z.read("xl/workbook.xml")).findall("m:sheets/m:sheet", ns):
            sheet_path = wb_rels.get(sh.get(f"{{{ns['r']}}}id"))
            if not sheet_path or not sheet_path.startswith("xl/worksheets/"):
                continue                                   # 차트 시트 등
            texts = []
            for target in rels(z, sheet_path).values():
                if "/drawings/" not in target or not target.endswith(".xml") or target not in z.namelist():
                    continue
                root = ET.fromstring(z.read(target))
                anchors = []
                for anc in list(root):                     # twoCellAnchor / oneCellAnchor / absoluteAnchor
                    paras = []
                    for p in anc.iter(f"{{{ns['a']}}}p"):
                        t = "".join(x.text or "" for x in p.iter(f"{{{ns['a']}}}t")).strip()
                        if t:
                            paras.append(_re.sub(r"\s+", " ", t))
                    if not paras:
                        continue
                    frm = anc.find("xdr:from", ns)
                    row = int(frm.findtext("xdr:row", "0", ns)) if frm is not None else 0
                    col = int(frm.findtext("xdr:col", "0", ns)) if frm is not None else 0
                    anchors.append((row, col, " ".join(paras)))
                texts += [t for _, _, t in sorted(anchors)]
            if texts:
                result[sh.get("name")] = texts
    except Exception as e:
        print(f"[EXCEL] 도형 글자 읽기 실패(셀 내용만으로 진행): {e}")
        return {}
    finally:
        z.close()
    return result


def _shape_chunks(sheet_name: str, texts: list, max_len: int = 600) -> list:
    """도형 글들을 순서대로 이어 max_len 안팎의 청크로 — 도형 하나하나는 너무 짧아 검색이 안 된다"""
    chunks, buf = [], []
    for t in texts:
        if buf and len(" / ".join(buf + [t])) > max_len:
            chunks.append({"sheet": sheet_name, "text": f"[{sheet_name} 도형] " + " / ".join(buf)})
            buf = []
        buf.append(t)
    if buf and len(" / ".join(buf)) > 10:
        chunks.append({"sheet": sheet_name, "text": f"[{sheet_name} 도형] " + " / ".join(buf)})
    return chunks


def _parse_excel_to_chunks(file_path: str) -> list:
    """엑셀 파일을 시트별로 파싱해서 텍스트 청크 리스트 반환 (셀 + 도형 글자)"""
    import openpyxl
    wb = openpyxl.load_workbook(file_path, data_only=True)
    chunks = []

    # ✅ 2026-12-15: wb.sheetnames 에는 차트 시트도 들어 있어 max_row 에서 오류가 나 파일 전체가 0건이 됐다 —
    #    셀이 있는 워크시트만 돈다
    for ws in wb.worksheets:
        sheet_name = ws.title
        if ws.max_row <= 1:
            continue

        rows = []
        for row in ws.iter_rows(values_only=True):
            values = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if values:
                rows.append(values)

        if not rows:
            continue

        if sheet_name == "설비의 구성과 사양":
            current_fac = ""
            for row in rows[2:]:
                if len(row) >= 4:
                    fac = row[0] if row[0] not in ["설비명"] else current_fac
                    if fac and fac != "설비명":
                        current_fac = fac
                    chunk = f"설비: {current_fac} / 항목: {row[2]} / 내용: {row[3]}"
                    chunks.append({"sheet": sheet_name, "text": chunk})
                elif len(row) >= 2:
                    chunks.append({"sheet": sheet_name, "text": " / ".join(row)})

        elif sheet_name == "설비운전방법":
            section = ""
            for row in rows:
                if len(row) == 1 and row[0].startswith("◆"):
                    section = row[0]
                    continue
                if len(row) >= 3:
                    chunk = f"운전방법 [{section}] 항목: {row[1] if len(row)>1 else ''} / 내용: {row[2] if len(row)>2 else ''}"
                    if len(row) > 3:
                        chunk += f" / 위치: {row[3]}"
                    chunks.append({"sheet": sheet_name, "text": chunk})

        elif sheet_name == "경보list 및 조치방법":
            for row in rows:
                if len(row) >= 4:
                    알람 = row[1] if len(row) > 1 else ""
                    원인 = row[3] if len(row) > 3 else ""
                    조치 = row[4] if len(row) > 4 else ""
                    if 알람 and not 알람.startswith("〔") and "알람 메시지" not in 알람:
                        chunk = f"알람: {알람} / 발생원인: {원인} / 조치요령: {조치}"
                        chunks.append({"sheet": sheet_name, "text": chunk})
                elif len(row) == 1 and len(row[0]) > 20:
                    chunks.append({"sheet": sheet_name, "text": row[0]})

        elif sheet_name == "추가 - 용어정리":
            current_term = ""
            current_meaning = []
            for row in rows[1:]:
                if len(row) >= 2 and row[0].isdigit():
                    if current_term and current_meaning:
                        chunks.append({"sheet": sheet_name,
                            "text": f"용어: {current_term} / 의미: {' '.join(current_meaning)}"})
                    current_term = row[1] if len(row) > 1 else ""
                    current_meaning = [row[2]] if len(row) > 2 else []
                elif len(row) == 1 and current_term:
                    current_meaning.append(row[0])
            if current_term and current_meaning:
                chunks.append({"sheet": sheet_name,
                    "text": f"용어: {current_term} / 의미: {' '.join(current_meaning)}"})
        else:
            for row in rows:
                text = " / ".join(row)
                if len(text) > 10:
                    chunks.append({"sheet": sheet_name, "text": text})

    # ✅ 2026-12-15: 도형·텍스트 상자 글자도 시트별로 붙인다 (그림 속 글자는 못 읽는다)
    shape_count = 0
    for sheet_name, texts in _excel_shape_texts(file_path).items():
        sc = _shape_chunks(sheet_name, texts)
        shape_count += len(sc)
        chunks.extend(sc)

    print(f"[EXCEL] 총 {len(chunks)}개 청크 생성 (도형 글자 {shape_count}개 포함)")
    return chunks


def _strip_invalid_unicode(text: str) -> str:
    """PDF 텍스트 추출이나 OCR 결과에 UTF-8로 인코딩 불가능한 문자(서로게이트 등)가
       섞여 나올 때가 있어서, 임베딩/저장 전에 그런 문자만 제거한다.
       (실제 문서 업로드 중 UnicodeEncodeError로 전체 처리가 중단되는 문제가 있었음)"""
    if not text:
        return text
    # 서로게이트(U+D800~U+DFFF) 범위 문자 제거
    text = re.sub(r"[\ud800-\udfff]", "", text)
    # 혹시 남아있는 인코딩 불가 문자까지 이중 안전장치로 제거
    return text.encode("utf-8", errors="ignore").decode("utf-8")


def _ocr_pdf_page(file_path: str, page_no: int) -> str:
    """텍스트 레이어가 없는 PDF 페이지 하나를 이미지로 렌더링해서 OCR로 텍스트를 뽑아낸다.
       ⚠️ 손글씨/사진은 정확도가 매우 낮음 — 타이핑된 텍스트 위주로만 신뢰할 것."""
    try:
        import pytesseract
        from pdf2image import convert_from_path
        pages = convert_from_path(file_path, dpi=200, first_page=page_no+1, last_page=page_no+1)
        if not pages:
            return ""
        text = pytesseract.image_to_string(pages[0], lang="kor+eng")
        return text
    except Exception as e:
        print(f"[FILE][OCR] {file_path} {page_no}페이지 OCR 실패: {e}")
        return ""


def process_file(file_path: str, file_id: str, metadata: dict = None):
    """파일을 청크로 분할하고 ChromaDB rag_collection에 저장.
       metadata: {"doc_type":..., "scope_type":..., "fac_codes":[...], "category":...}
                 → 답변 생성 시 검색 필터링에 쓰기 위해 청크마다 같이 저장해둔다.
       반환값: (저장된 청크 수, OCR을 하나라도 썼는지 여부)"""
    extra_meta = dict(metadata or {})
    # ✅ ChromaDB 메타데이터는 리스트를 못 받아서(문자열/숫자/불리언만 가능) fac_codes는 콤마구분 문자열로 변환
    if "fac_codes" in extra_meta and isinstance(extra_meta["fac_codes"], list):
        extra_meta["fac_codes"] = ",".join(extra_meta["fac_codes"])

    ocr_used = False
    try:
        ext = os.path.splitext(file_path)[1].lower()

        # ✅ 엑셀 파싱
        if ext in (".xlsx", ".xls"):
            raw_chunks = _parse_excel_to_chunks(file_path)
            texts    = [c["text"]  for c in raw_chunks]
            metadatas = [{**extra_meta, "file_id": file_id, "source": file_path,
                          "sheet": c["sheet"]} for c in raw_chunks]

        # ✅ PDF / 텍스트 파싱
        else:
            # ✅ langchain 버전에 따라 경로가 달라서(신버전은 별도 패키지로 분리됨) 둘 다 시도
            try:
                from langchain_text_splitters import RecursiveCharacterTextSplitter
            except ImportError:
                from langchain.text_splitter import RecursiveCharacterTextSplitter
            from langchain_community.document_loaders import (
                PyPDFLoader, TextLoader, Docx2txtLoader
            )
            if ext == ".pdf":
                loader = PyPDFLoader(file_path)
                documents = loader.load()

                # ✅ OCR 폴백 — 텍스트 추출이 거의 안 된 페이지(스캔/이미지 통짜 PDF)는
                #    이미지로 렌더링해서 OCR 시도. (타이핑 텍스트는 어느 정도 커버, 손글씨/사진은 여전히 부정확)
                MIN_TEXT_LEN = 20
                for doc in documents:
                    if len(doc.page_content.strip()) < MIN_TEXT_LEN:
                        page_no = doc.metadata.get("page", 0)
                        ocr_text = _ocr_pdf_page(file_path, page_no)
                        if len(ocr_text.strip()) > len(doc.page_content.strip()):
                            doc.page_content = ocr_text
                            doc.metadata["ocr"] = True
                            ocr_used = True
                            print(f"[FILE][OCR] {file_path} {page_no}페이지 OCR로 대체 ({len(ocr_text)}자)")
            elif ext == ".docx":
                loader = Docx2txtLoader(file_path)
                documents = loader.load()
            else:
                loader = TextLoader(file_path, encoding="utf-8")
                documents = loader.load()

            splitter  = RecursiveCharacterTextSplitter(
                chunk_size=500, chunk_overlap=50
            )
            chunks    = splitter.split_documents(documents)
            texts     = [c.page_content for c in chunks]
            metadatas = [{**extra_meta, "file_id": file_id, "source": file_path,
                          "page": c.metadata.get("page", 0),
                          "ocr": bool(c.metadata.get("ocr", False))} for c in chunks]

        if not texts:
            return 0, ocr_used

        # ✅ 일부 PDF의 특이한 폰트/글리프 매핑이나 OCR 결과에 UTF-8로 인코딩 불가능한
        #    "서로게이트" 문자가 섞여 나올 때가 있음 (실제로 확인된 문제) —
        #    그대로 임베딩 API에 보내면 UnicodeEncodeError로 전체 업로드가 중단되니
        #    미리 제거해서 안전하게 만듦
        texts = [_strip_invalid_unicode(t) for t in texts]

        # ✅ ChromaDB 저장
        embeddings = get_embeddings()   # 싱글톤
        client     = get_chroma_client()

        try:
            col = client.get_collection("rag_collection")
        except:
            col = client.create_collection(
                "rag_collection",
                metadata={"hnsw:space": "cosine"}
            )

        ids     = [f"{file_id}_chunk_{i}" for i in range(len(texts))]
        vectors = []
        for i, t in enumerate(texts):
            vec = embeddings.embed_query(t)
            vectors.append(vec)
            if i % 20 == 0:
                print(f"[FILE] 임베딩 진행: {i+1}/{len(texts)}")

        col.upsert(ids=ids, documents=texts,
                   embeddings=vectors, metadatas=metadatas)

        print(f"[FILE] 저장 완료: {file_path} / {len(texts)}청크 / OCR 사용: {ocr_used}")
        return len(texts), ocr_used

    except Exception as e:
        print(f"[FILE] 처리 오류: {e}")
        import traceback
        traceback.print_exc()
        return 0, ocr_used


def delete_file_from_chroma(file_id: str):
    """파일 삭제 시 ChromaDB에 저장된 그 파일의 청크들도 같이 정리"""
    try:
        client = get_chroma_client()
        col = client.get_collection("rag_collection")
        col.delete(where={"file_id": file_id})
        print(f"[FILE] ChromaDB에서 file_id={file_id} 청크 삭제 완료")
    except Exception as e:
        print(f"[FILE] ChromaDB 삭제 실패(무시): {e}")

@router.delete("/faq/sync/reset")
def reset_faq_collection_api():
    client = get_chroma_client()
    try:
        client.delete_collection("faq_collection")
    except:
        pass
    reset_faq_collection_cache()
    return {"message": "초기화 완료"}