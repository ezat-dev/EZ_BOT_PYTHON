from fastapi import APIRouter, UploadFile, File, Form, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel
from typing import Optional, List
from app.db.database import get_db
from app.db.models import UploadedFile, UploadedFileFacility
from app.core.rag import process_file, search_manual_content, rag_chat_with_pages
import shutil
import os
import json
import uuid
from urllib.parse import quote

router = APIRouter()

UPLOAD_DIR = "app/uploads"

@router.post("/files/upload")
async def upload_file(
    file: UploadFile = File(...),
    doc_type: str = Form(...),                 # 공통코드 DOC_TYPE의 code_value (예: "제품매뉴얼")
    scope_type: str = Form("COMMON"),           # "COMMON" 또는 "FACILITY"
    category: Optional[str] = Form(None),       # 제품매뉴얼일 때만: PROD_MANUAL_CAT의 code_value
    product_name: Optional[str] = Form(None),   # 제품명 (자유 텍스트)
    fac_codes: Optional[str] = Form(None),      # scope_type=FACILITY일 때: JSON 배열 문자열 예) '["2420M001","2420M002"]'
    db: Session = Depends(get_db)
):
    # 파일 저장
    # ✅ 파일명 그대로 저장하면, 같은 이름으로 여러 번 업로드했을 때
    #    실제 디스크 파일을 서로 공유(덮어씀)하게 돼서, 한쪽을 삭제하면
    #    다른 DB 행이 참조하는 파일도 같이 사라지는 문제가 있었음 (실제로 발생함)
    #    → 파일마다 고유 접두어를 붙여서 저장 경로 자체를 유일하게 만듦
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    unique_prefix = uuid.uuid4().hex[:12]
    safe_filename = f"{unique_prefix}_{file.filename}"
    file_path = f"{UPLOAD_DIR}/{safe_filename}"
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # DB에 파일 정보 저장
    db_file = UploadedFile(
        filename=file.filename,
        file_path=file_path,
        status="processing",
        doc_type=doc_type,
        scope_type=scope_type,
        category=category,
        product_name=product_name
    )
    db.add(db_file)
    db.commit()
    db.refresh(db_file)

    # ✅ 특정 설비 대상이면 매핑 저장 (다대다)
    fac_code_list = []
    if scope_type == "FACILITY" and fac_codes:
        try:
            fac_code_list = json.loads(fac_codes)
        except Exception:
            fac_code_list = [c.strip() for c in fac_codes.split(",") if c.strip()]
        for fc in fac_code_list:
            db.add(UploadedFileFacility(file_id=db_file.id, fac_code=fc))
        db.commit()

    # RAG 처리 (벡터화) — 메타데이터도 같이 심어서, 나중에 답변 검색 시 필터링에 사용
    chunk_count, ocr_used = process_file(
        file_path, str(db_file.id),
        metadata={
            "doc_type": doc_type,
            "scope_type": scope_type,
            "fac_codes": fac_code_list,   # 공통이면 빈 리스트
            "category": category or "",
        }
    )

    # 처리 완료 상태 업데이트
    db_file.status = "completed"
    db_file.chroma_id = f"file_{db_file.id}"
    db_file.ocr_used = ocr_used
    db.commit()

    return {
        "file_id": db_file.id,
        "filename": file.filename,
        "chunks": chunk_count,
        "ocr_used": ocr_used,
        "status": "completed"
    }

@router.get("/files")
def get_files(doc_type: Optional[str] = None, category: Optional[str] = None, db: Session = Depends(get_db)):
    """doc_type을 주면 그 유형만, category도 주면 그 분류까지 같이 필터링.
       각 파일에 매핑된 설비 목록(fac_codes)과 파일 용량도 같이 붙여서 반환."""
    q = db.query(UploadedFile)
    if doc_type:
        q = q.filter(UploadedFile.doc_type == doc_type)
    if category:
        q = q.filter(UploadedFile.category == category)
    files = q.order_by(UploadedFile.created_at.desc()).all()

    file_ids = [f.id for f in files]
    fac_map = {}
    if file_ids:
        rows = db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id.in_(file_ids)).all()
        for r in rows:
            fac_map.setdefault(r.file_id, []).append(r.fac_code)

    result = []
    for f in files:
        # ✅ 파일 용량은 별도 컬럼 없이, 디스크에서 그때그때 읽어옴 (파일이 없으면 None)
        file_size = None
        if f.file_path and os.path.exists(f.file_path):
            file_size = os.path.getsize(f.file_path)

        result.append({
            "id": f.id,
            "filename": f.filename,
            "status": f.status,
            "doc_type": f.doc_type,
            "scope_type": f.scope_type,
            "category": f.category,
            "product_name": f.product_name,
            "ocr_used": f.ocr_used,
            "fac_codes": fac_map.get(f.id, []),
            "file_size": file_size,
            "created_at": f.created_at,
        })
    return result

@router.delete("/files/{file_id}")
def delete_file(file_id: int, db: Session = Depends(get_db)):
    file = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not file:
        return {"message": "파일을 찾을 수 없습니다."}

    # 실제 파일 삭제
    if os.path.exists(file.file_path):
        os.remove(file.file_path)

    # ✅ 설비 매핑도 같이 정리
    db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id == file_id).delete()

    # ✅ ChromaDB에 저장된 청크도 같이 정리 (안 지우면 삭제된 파일 내용이 계속 검색에 잡힘)
    try:
        from app.core.rag import delete_file_from_chroma
        delete_file_from_chroma(str(file_id))
    except Exception as e:
        print(f"[files] ChromaDB 정리 실패(무시하고 계속 진행): {e}")

    # DB에서 삭제
    db.delete(file)
    db.commit()

    return {"message": "삭제 완료"}


@router.get("/files/categories")
def get_manual_categories(doc_type: str, db: Session = Depends(get_db)):
    """✅ 부품매뉴얼 모드에서 보여줄 분류 드롭다운용 — 실제로 파일이 하나라도 있는 분류만 반환"""
    rows = (
        db.query(UploadedFile.category)
        .filter(UploadedFile.doc_type == doc_type, UploadedFile.status == "completed",
                UploadedFile.category.isnot(None), UploadedFile.category != "")
        .distinct()
        .all()
    )
    return {"categories": sorted([r[0] for r in rows])}


@router.get("/files/search")
def search_manual_files(doc_type: str, q: str = "", category: Optional[str] = None,
                         fac_code: Optional[str] = None, db: Session = Depends(get_db)):
    """✅ '부품매뉴얼 모드'에서 쓰는 검색 — LLM 요약 없이, 조건에 맞는 파일 자체를 찾아서 반환한다.
       category를 주면 정확히 일치하는 것만(드롭다운 선택용, 가장 확실함).
       q만 주면 분류/제품명/파일명에 포함되는지로 느슨하게 매칭(자유 검색용).
       fac_code를 주면 "그 설비 대상 + 공통" 파일만, 안 주면 doc_type 전체에서 검색."""
    query = db.query(UploadedFile).filter(
        UploadedFile.doc_type == doc_type,
        UploadedFile.status == "completed"
    )
    if category:
        query = query.filter(UploadedFile.category == category)
    elif q:
        like = f"%{q}%"
        query = query.filter(
            (UploadedFile.category.like(like)) |
            (UploadedFile.product_name.like(like)) |
            (UploadedFile.filename.like(like)) |
            # ✅ 반대 방향도 확인 — "센서 스펙은 어디서 볼수있어?"처럼 긴 문장 안에
            #    "센서"(분류/제품명)라는 짧은 단어가 포함된 경우도 매칭되게
            (func.locate(UploadedFile.category, q) > 0) |
            (func.locate(UploadedFile.product_name, q) > 0)
        )
    files = query.order_by(UploadedFile.created_at.desc()).all()

    file_ids = [f.id for f in files]
    fac_map = {}
    if file_ids:
        rows = db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id.in_(file_ids)).all()
        for r in rows:
            fac_map.setdefault(r.file_id, []).append(r.fac_code)

    result = []
    for f in files:
        fcs = fac_map.get(f.id, [])
        # ✅ fac_code로 좁혀서 찾는 경우: 공통이거나, 이 설비가 매핑된 파일만
        if fac_code and f.scope_type == "FACILITY" and fac_code not in fcs:
            continue
        result.append({
            "id": f.id,
            "filename": f.filename,
            "category": f.category,
            "product_name": f.product_name,
            "scope_type": f.scope_type,
            "fac_codes": fcs,
        })
    return {"files": result}


class ManualAnswerRequest(BaseModel):
    query: str
    file_ids: List[int]


@router.post("/files/manual-answer")
def get_manual_answer(request: ManualAnswerRequest, db: Session = Depends(get_db)):
    """✅ 부품매뉴얼 모드 전용 — 이미 찾은 파일(들) 안에서만 내용을 조합해 답변 + 참고 페이지 반환.
       ⚠️ 평소 질문(search_documents)에서는 여전히 부품매뉴얼이 제외됨 — 이 경로로만 접근 가능."""
    if not request.file_ids:
        return {"answer": None, "pages_by_file": []}

    docs = search_manual_content(request.query, request.file_ids)
    if not docs:
        return {"answer": None, "pages_by_file": []}

    result = rag_chat_with_pages(request.query, docs)

    # ✅ file_id(문자열) → 실제 파일명으로 매핑해서 "어느 파일 몇 쪽인지" 알 수 있게 함
    files = db.query(UploadedFile).filter(UploadedFile.id.in_(request.file_ids)).all()
    filename_map = {str(f.id): f.filename for f in files}

    pages_by_file = [
        {"file_id": int(fid), "filename": filename_map.get(fid, fid), "pages": pages}
        for fid, pages in result.get("pages_by_file", {}).items()
    ]

    return {"answer": result["answer"], "pages_by_file": pages_by_file}


@router.get("/files/{file_id}/view")
def view_file(file_id: int, db: Session = Depends(get_db)):
    """파일 원본을 그대로 반환 (모달 뷰어에서 iframe/새창으로 열람) — LLM이 내용을 요약/가공하지 않음
       ⚠️ filename= 파라미터로 FileResponse를 만들면 브라우저가 기본적으로 다운로드(attachment) 처리해버려서,
          Content-Disposition을 inline으로 직접 지정해야 iframe 안에서 바로 보임
       ⚠️ 한글 파일명을 그대로 헤더에 넣으면 500 에러남 (HTTP 헤더는 latin-1만 허용) —
          RFC 5987 방식(filename*=UTF-8''퍼센트인코딩)으로 인코딩해서 넣어야 함"""
    file = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not file or not os.path.exists(file.file_path):
        return {"error": "파일을 찾을 수 없습니다."}

    ext = os.path.splitext(file.filename)[1].lower()
    media_type = "application/pdf" if ext == ".pdf" else "application/octet-stream"

    encoded_name = quote(file.filename)  # 한글/공백 등을 %EC%84%BC... 형태로 안전하게 변환

    return FileResponse(
        file.file_path,
        media_type=media_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"}
    )