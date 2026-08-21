from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import FAQ
from app.core.rag import CHROMA_PATH
from pydantic import BaseModel
from typing import Optional
import chromadb
from langchain_ollama import OllamaEmbeddings

router = APIRouter()

def get_faq_collection_raw():
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    return client.get_or_create_collection(
        "faq_collection",
        metadata={"hnsw:space": "cosine"}
    )

class FAQCreate(BaseModel):
    question: str
    answer: str
    category: Optional[str] = None
    fac_code: Optional[str] = None

class FAQSyncRequest(BaseModel):
    action: str
    id: int
    question: Optional[str] = None
    answer: Optional[str] = None
    fac_code: Optional[str] = None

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

    embeddings = OllamaEmbeddings(model="bge-m3")
    vector = embeddings.embed_query(faq.question)

    col = get_faq_collection_raw()
    col.upsert(
        ids=[str(faq.id)],
        documents=[faq.question],
        embeddings=[vector],
        metadatas=[{
            "answer": faq.answer,
            "fac_code": str(faq.fac_code) if faq.fac_code is not None else ""
        }]
    )
    return faq

@router.get("/faq")
def get_faq_list(db: Session = Depends(get_db)):
    faqs = db.query(FAQ).filter(FAQ.use_yn == 'Y').all()
    return faqs

@router.put("/faq/{faq_id}")
def update_faq(faq_id: int, request: FAQCreate, db: Session = Depends(get_db)):
    faq = db.query(FAQ).filter(FAQ.id == faq_id).first()
    faq.question = request.question
    faq.answer = request.answer
    faq.category = request.category
    faq.fac_code = request.fac_code
    db.commit()
    db.refresh(faq)

    embeddings = OllamaEmbeddings(model="bge-m3")
    vector = embeddings.embed_query(faq.question)

    col = get_faq_collection_raw()
    col.upsert(
        ids=[str(faq_id)],
        documents=[faq.question],
        embeddings=[vector],
        metadatas=[{
            "answer": faq.answer,
            "fac_code": str(faq.fac_code) if faq.fac_code is not None else ""
        }]
    )
    return faq

@router.delete("/faq/{faq_id}")
def delete_faq(faq_id: int, db: Session = Depends(get_db)):
    faq = db.query(FAQ).filter(FAQ.id == faq_id).first()
    faq.use_yn = 'N'
    db.commit()

    col = get_faq_collection_raw()
    col.delete(ids=[str(faq_id)])
    return {"message": "삭제 완료"}

@router.post("/faq/sync")
def sync_faq(request: FAQSyncRequest):
    embeddings = OllamaEmbeddings(model="bge-m3")
    col = get_faq_collection_raw()

    if request.action in ("INSERT", "UPDATE"):
        vector = embeddings.embed_query(request.question)
        col.upsert(
            ids=[str(request.id)],
            documents=[request.question],
            embeddings=[vector],
            metadatas=[{
                "answer": request.answer or "",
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

    embeddings = OllamaEmbeddings(model="bge-m3")

    client = chromadb.PersistentClient(path=CHROMA_PATH)
    try:
        client.delete_collection("faq_collection")
    except:
        pass

    col = client.create_collection(
        name="faq_collection",
        metadata={"hnsw:space": "cosine"}
    )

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
            "answer": faq.answer,
            "fac_code": str(faq.fac_code) if faq.fac_code is not None else ""
        } for faq in faqs]
    )
    return {"message": f"{len(faqs)}건 동기화 완료"}

@router.delete("/faq/sync/reset")
def reset_faq_collection():
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    try:
        client.delete_collection("faq_collection")
    except:
        pass
    return {"message": "초기화 완료"}