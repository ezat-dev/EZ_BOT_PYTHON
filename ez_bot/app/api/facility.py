from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Facility, AdmSession
from pydantic import BaseModel
from typing import Optional
from app.core.user_facility import allowed_fac_codes, is_fac_allowed_for

router = APIRouter()


@router.get("/facility/list")
def get_facility_list(user_id: Optional[str] = None, db: Session = Depends(get_db)):
    # ✅ sort_order 기준으로 정렬 (자바 관리화면에서 설비별로 지정한 순서 그대로 반영)
    # 2026-12-07: user_id 를 주면 그 사람이 볼 수 있는 설비만(bot_adm_user_facility, 메인관리자·미지정은 전체)
    query = db.query(Facility).filter(Facility.use_yn == 'Y')
    allowed = allowed_fac_codes(user_id)
    if allowed is not None:
        query = query.filter(Facility.fac_code.in_(allowed))
    facilities = query.order_by(Facility.sort_order, Facility.fac_code).all()
    return [
        {
            "fac_code": f.fac_code,
            "fac_name": f.fac_name,
            "fac_type": f.fac_type,
            "fac_no": f.fac_no,
            "sort_order": f.sort_order
        } for f in facilities
    ]


class FacilitySelectRequest(BaseModel):
    session_id: str
    fac_code: Optional[str] = None
    remember: bool = False
    user_id: Optional[str] = None


@router.post("/facility/select")
def select_facility(request: FacilitySelectRequest, db: Session = Depends(get_db)):
    # 2026-12-07: 볼 수 없는 설비는 고를 수 없다 — 요청의 user_id 와 세션 주인 둘 다 본다
    if not is_fac_allowed_for(request.fac_code, request.user_id, request.session_id):
        raise HTTPException(status_code=403, detail="이 설비를 볼 수 있는 권한이 없습니다.")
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
def get_current_facility(session_id: str, user_id: Optional[str] = None, db: Session = Depends(get_db)):
    session = db.query(AdmSession).filter(
        AdmSession.session_id == session_id
    ).first()

    if not session or not session.fac_code:
        return {"fac_code": None, "fac_name": None}

    facility = db.query(Facility).filter(
        Facility.fac_code == session.fac_code
    ).first()

    # 2026-12-03: 사용 안 함(use_yn='N')이 된 설비(예: 침탄로 1~12호)는 챗봇에서 안 보이게 — 다시 고르게 한다
    # 2026-12-07: 이 사람이 볼 수 없는 설비도 같다(사용자별 설비 제한)
    if not facility or facility.use_yn != 'Y' or not is_fac_allowed_for(session.fac_code, user_id, session_id):
        return {"fac_code": None, "fac_name": None, "remember_yn": session.remember_yn}

    return {
        "fac_code": session.fac_code,
        "fac_name": facility.fac_name if facility else None,
        "remember_yn": session.remember_yn
    }