from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Feedback
from pydantic import BaseModel
from typing import Optional

router = APIRouter()

class FeedbackCreate(BaseModel):
    chat_log_id: int
    star: int = 3
    is_satisfied: bool = True
    correct_answer: Optional[str] = None
    site: Optional[str] = None

class FeedbackUpdate(BaseModel):
    correct_answer: str
    status: str = "완료"

@router.post("/feedback")
def create_feedback(request: FeedbackCreate, db: Session = Depends(get_db)):
    feedback = Feedback(
        chat_log_id=request.chat_log_id,
        star=request.star,
        is_satisfied=request.is_satisfied,
        correct_answer=request.correct_answer,
        site=request.site,
        status="대기중"
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)
    return feedback

@router.get("/feedback")
def get_feedback_list(db: Session = Depends(get_db)):
    feedbacks = db.query(Feedback).order_by(
        Feedback.star.asc(),
        Feedback.created_at.desc()
    ).all()
    return feedbacks

@router.get("/feedback/stats")
def get_feedback_stats(db: Session = Depends(get_db)):
    feedbacks = db.query(Feedback).all()
    
    if not feedbacks:
        return {"total": 0, "avg_star": 0, "by_site": {}}

    total = len(feedbacks)
    avg_star = sum(f.star for f in feedbacks) / total

    by_site = {}
    for f in feedbacks:
        site = f.site or "미지정"
        if site not in by_site:
            by_site[site] = {"count": 0, "total_star": 0}
        by_site[site]["count"] += 1
        by_site[site]["total_star"] += f.star

    for site in by_site:
        by_site[site]["avg_star"] = round(
            by_site[site]["total_star"] / by_site[site]["count"], 1
        )

    return {
        "total": total,
        "avg_star": round(avg_star, 1),
        "by_site": by_site
    }

@router.put("/feedback/{feedback_id}")
def update_feedback(feedback_id: int, request: FeedbackUpdate, db: Session = Depends(get_db)):
    feedback = db.query(Feedback).filter(Feedback.id == feedback_id).first()
    feedback.correct_answer = request.correct_answer
    feedback.status = request.status
    db.commit()
    db.refresh(feedback)
    return feedback