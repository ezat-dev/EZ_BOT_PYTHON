from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Facility, AdmSession
from pydantic import BaseModel
from typing import Optional

router = APIRouter()


@router.get("/facility/list")
def get_facility_list(db: Session = Depends(get_db)):
    facilities = db.query(Facility).filter(Facility.use_yn == 'Y').all()
    return [
        {
            "fac_code": f.fac_code,
            "fac_name": f.fac_name,
            "fac_type": f.fac_type,
            "fac_no": f.fac_no
        } for f in facilities
    ]


class FacilitySelectRequest(BaseModel):
    session_id: str
    fac_code: Optional[str] = None
    remember: bool = False


@router.post("/facility/select")
def select_facility(request: FacilitySelectRequest, db: Session = Depends(get_db)):
    session = db.query(AdmSession).filter(
        AdmSession.session_id == request.session_id
    ).first()

    if session:
        session.fac_code = request.fac_code
        session.remember_yn = 'Y' if request.remember else 'N'
    else:
        session = AdmSession(
            session_id=request.session_id,
            fac_code=request.fac_code,
            remember_yn='Y' if request.remember else 'N'
        )
        db.add(session)

    db.commit()
    return {"message": "설비 선택 저장 완료", "fac_code": request.fac_code}


@router.get("/facility/current/{session_id}")
def get_current_facility(session_id: str, db: Session = Depends(get_db)):
    session = db.query(AdmSession).filter(
        AdmSession.session_id == session_id
    ).first()

    if not session or not session.fac_code:
        return {"fac_code": None, "fac_name": None}

    facility = db.query(Facility).filter(
        Facility.fac_code == session.fac_code
    ).first()

    return {
        "fac_code": session.fac_code,
        "fac_name": facility.fac_name if facility else None,
        "remember_yn": session.remember_yn
    }