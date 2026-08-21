from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Keyword
from pydantic import BaseModel
from typing import Optional

router = APIRouter()

class KeywordCreate(BaseModel):
    keyword: str
    response: str
    priority: Optional[int] = 0

@router.post("/keywords")
def create_keyword(request: KeywordCreate, db: Session = Depends(get_db)):
    keyword = Keyword(
        keyword=request.keyword,
        response=request.response,
        priority=request.priority,
        is_active=True
    )
    db.add(keyword)
    db.commit()
    db.refresh(keyword)
    return keyword

@router.get("/keywords")
def get_keywords(db: Session = Depends(get_db)):
    keywords = db.query(Keyword).filter(Keyword.is_active == True).order_by(Keyword.priority.desc()).all()
    return keywords

@router.put("/keywords/{keyword_id}")
def update_keyword(keyword_id: int, request: KeywordCreate, db: Session = Depends(get_db)):
    keyword = db.query(Keyword).filter(Keyword.id == keyword_id).first()
    keyword.keyword = request.keyword
    keyword.response = request.response
    keyword.priority = request.priority
    db.commit()
    db.refresh(keyword)
    return keyword

@router.delete("/keywords/{keyword_id}")
def delete_keyword(keyword_id: int, db: Session = Depends(get_db)):
    keyword = db.query(Keyword).filter(Keyword.id == keyword_id).first()
    keyword.is_active = False
    db.commit()
    return {"message": "삭제 완료"}