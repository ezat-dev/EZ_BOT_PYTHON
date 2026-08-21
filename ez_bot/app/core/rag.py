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
                    "score":    None  # 유사도 검색이 아니라 규칙 기반으로 보강된 항목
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
            if score < RAG_SEARCH_THRESHOLD:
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
                "content":  results["documents"][0][i],
                "metadata": metadata,
                "score":    round(score, 4)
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
    """✅ 부품매뉴얼 모드 전용 검색 — 평소 질문(search_documents)과 달리 부품매뉴얼도 포함하되,
       '이미 찾은 특정 파일들'로만 스코프를 좁힌다 (엉뚱한 파일 내용이 섞이는 것 방지).
       ⚠️ OCR로 뽑은 청크는 이 경로에서도 제외 — 모델명/스펙 오인식 위험은 그대로 있기 때문."""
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
            if score < RAG_SEARCH_THRESHOLD:
                continue
            metadata = results["metadatas"][0][i]
            if metadata.get("ocr"):
                continue
            docs.append({
                "content":  results["documents"][0][i],
                "metadata": metadata,
                "score":    round(score, 4)
            })
        return docs or None

    except Exception as e:
        print(f"[RAG] 부품매뉴얼 검색 오류: {e}")
        return None


def rag_chat_with_pages(question: str, docs: list) -> dict:
    """✅ rag_chat과 동일하게 발췌 조합 방식으로 답하되, 참고한 페이지 번호도 같이 반환한다."""
    answer = rag_chat(question, docs)

    pages = sorted(set(
        d["metadata"].get("page") for d in docs
        if d["metadata"].get("page") is not None
    ))
    # ✅ PyPDFLoader의 page는 0부터 시작 → 사람이 보는 페이지 번호(1부터)로 보정
    pages = [p + 1 for p in pages if isinstance(p, int)]

    return {"answer": answer, "pages": pages}


def rag_chat(question: str, docs: list) -> str:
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
6. 마크다운 기호(**, ## 등)는 사용하지 마세요.
7. 반드시 한국어로 답변하세요.

[매뉴얼 내용]
{context}

[질문]
{question}

[답변 — 위 매뉴얼 문장을 그대로 조합해서 작성, 재해석 금지]:"""
    return chat_with_ollama(prompt)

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
def _parse_excel_to_chunks(file_path: str) -> list:
    """엑셀 파일을 시트별로 파싱해서 텍스트 청크 리스트 반환"""
    import openpyxl
    wb = openpyxl.load_workbook(file_path, data_only=True)
    chunks = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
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

    print(f"[EXCEL] 총 {len(chunks)}개 청크 생성")
    return chunks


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