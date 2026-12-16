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
import re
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
    ref_id: Optional[str] = Form(None),         # ✅ 추가 — 연결된 대상의 id (예: 보전이력.id)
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
        product_name=product_name,
        ref_id=ref_id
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

    # ✅ "보전이력" 파일은 RAG 임베딩을 건너뜀 — 실제 촬영사진/캡처/자필 등
    #    원본 품질이 제각각이라 검색 정확도가 낮음. 검색은 별도의 "요약" 텍스트로
    #    하고, 이 파일 자체는 열람(모달)용으로만 저장한다.
    if doc_type in ("보전이력", "보전이력인덱스"):
        chunk_count, ocr_used = 0, False
    else:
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

    # ✅ 이 매뉴얼 내용이 바뀌었으니, 알람별 매뉴얼 요약 캐시를 비워서 다음 조회 때
    #    새로 생성되게 함 — 어떤 매뉴얼이 어떤 알람과 관련있는지 정확히 추적할 방법이
    #    없어서, 안전하게 "관련 있을 수 있는 범위"를 통째로 비움. 부품매뉴얼/보전이력은
    #    애초에 이 알람 검색 대상이 아니라서 건드릴 필요 없음.
    if doc_type not in ("부품매뉴얼", "보전이력", "보전이력인덱스"):
        from app.core.db_query import clear_all_alarm_manual_cache
        if scope_type == "FACILITY" and fac_code_list:
            for fc in fac_code_list:
                clear_all_alarm_manual_cache(fac_code=fc)
        else:
            # COMMON(전체 공통) 매뉴얼이면 어느 설비에 영향줄지 알 수 없어 전체를 비움
            clear_all_alarm_manual_cache()

    return {
        "file_id": db_file.id,
        "filename": file.filename,
        "chunks": chunk_count,
        "ocr_used": ocr_used,
        "status": "completed"
    }

@router.get("/files")
def get_files(doc_type: Optional[str] = None, category: Optional[str] = None,
              ref_id: Optional[str] = None, db: Session = Depends(get_db)):
    """doc_type을 주면 그 유형만, category/ref_id도 주면 거기까지 같이 필터링.
       (ref_id는 보전이력 등 특정 레코드에 붙은 파일만 뽑아올 때 씀)
       각 파일에 매핑된 설비 목록(fac_codes)과 파일 용량도 같이 붙여서 반환."""
    q = db.query(UploadedFile)
    if doc_type:
        q = q.filter(UploadedFile.doc_type == doc_type)
    if category:
        q = q.filter(UploadedFile.category == category)
    if ref_id:
        q = q.filter(UploadedFile.ref_id == ref_id)
    files = q.order_by(UploadedFile.created_at.desc()).all()

    file_ids = [f.id for f in files]
    fac_map = {}
    if file_ids:
        rows = db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id.in_(file_ids)).all()
        for r in rows:
            fac_map.setdefault(r.file_id, []).append(r.fac_code)

    # 2026-12-08 사용자 요청 "설비관리에 있는 설비만": 연결 설비가 모두 미사용(또는 설비관리에 없음)인 설비 문서는 뺀다
    from sqlalchemy import text as _text
    active = {r[0] for r in db.execute(_text("SELECT fac_code FROM ez_bot_mes.bot_mst_facility WHERE use_yn = 'Y'"))}
    files = [f for f in files if not fac_map.get(f.id) or any(c in active for c in fac_map[f.id])]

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
            "ref_id": f.ref_id,
            "ocr_used": f.ocr_used,
            "fac_codes": fac_map.get(f.id, []),
            "file_size": file_size,
            "created_at": f.created_at,
        })
    return result

class UpdateCategoryRequest(BaseModel):
    category: str


@router.put("/files/{file_id}/category")
def update_file_category(file_id: int, request: UpdateCategoryRequest, db: Session = Depends(get_db)):
    """✅ 이미 올라간 파일의 분류만 수정 — 주로 "미분류"로 남아있던 부품매뉴얼 파일에 나중에
       분류를 지정해줄 때 씀. 재업로드/재학습 없이 DB의 category 값만 바꾼다.
       ⚠️ ChromaDB에 이미 심어둔 메타데이터(category)는 그대로 남지만, 부품매뉴얼 모드의
          파일찾기(/files/search)는 이 DB값을 기준으로 하기 때문에 실질적으로는 문제없음."""
    file = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not file:
        return {"error": "파일을 찾을 수 없습니다."}

    file.category = request.category
    db.commit()
    return {"message": "분류가 수정되었습니다.", "category": request.category}


class RenameRequest(BaseModel):
    filename: str


_BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


@router.put("/files/{file_id}/name")
def rename_file(file_id: int, request: RenameRequest, db: Session = Depends(get_db)):
    """✅ 2026-12-15: 올린 파일의 이름(화면·챗봇에 보이는 이름)만 바꾼다.
       부품매뉴얼은 파일 이름 "분류_모델명_종류.pdf" 의 모델명으로 I/O도면 부품과 연결하므로(plc_part_manual),
       이미 올린 파일을 그 형식으로 고칠 수 있게 한다.
       · 디스크의 실제 파일(file_path)과 ChromaDB 조각(source=file_path)은 그대로 — 재학습 없음
       · 확장자는 바꿀 수 없다(보기·미리보기가 확장자로 정해진다) — 빠지거나 다르면 원래 확장자를 붙인다"""
    file = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not file:
        return {"error": "파일을 찾을 수 없습니다."}
    old = file.filename or ""
    ext = os.path.splitext(old)[1]
    stem = (request.filename or "").strip()
    if ext and stem.lower().endswith(ext.lower()):
        stem = stem[: -len(ext)].rstrip()
    if not stem:
        return {"error": "파일 이름을 입력해주세요."}
    if _BAD_NAME_CHARS.search(stem):
        return {"error": '파일 이름에 \\ / : * ? " < > | 는 쓸 수 없습니다.'}
    new = stem + ext
    if len(new) > 255:
        return {"error": "파일 이름이 너무 깁니다(255자 이하)."}
    if new == old:
        return {"message": "바뀐 내용이 없습니다.", "filename": new}
    file.filename = new
    db.commit()
    # 이름을 들고 있는 캐시 비우기 — 부품매뉴얼 모델명(진단 조치), I/O도면 파일 이름(진단 도면 줄)
    try:
        from app.core import plc_part_manual, plc_io_doc
        plc_part_manual.clear_cache()
        plc_io_doc.clear_cache()
    except Exception as e:
        print(f"[files] 이름 캐시 비우기 실패(무시, 5분 뒤 반영): {e}")
    print(f"[files] 이름 변경 id={file_id} '{old}' → '{new}'")
    return {"message": "이름을 바꿨습니다.", "filename": new}


@router.delete("/files/{file_id}")
def delete_file(file_id: int, db: Session = Depends(get_db)):
    file = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not file:
        return {"message": "파일을 찾을 수 없습니다."}

    # ✅ 매핑/파일을 지우기 전에, 캐시 무효화 범위를 먼저 파악해둠
    doc_type = file.doc_type
    scope_type = file.scope_type
    fac_codes_before_delete = []
    if scope_type == "FACILITY":
        fac_codes_before_delete = [
            r.fac_code for r in
            db.query(UploadedFileFacility).filter(UploadedFileFacility.file_id == file_id).all()
        ]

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

    # ✅ 이 매뉴얼이 없어졌으니, 업로드 때와 동일하게 알람별 매뉴얼 요약 캐시를 비움
    if doc_type not in ("부품매뉴얼", "보전이력", "보전이력인덱스"):
        from app.core.db_query import clear_all_alarm_manual_cache
        if scope_type == "FACILITY" and fac_codes_before_delete:
            for fc in fac_codes_before_delete:
                clear_all_alarm_manual_cache(fac_code=fc)
        else:
            clear_all_alarm_manual_cache()

    return {"message": "삭제 완료"}


# ✅ 문서종류별 2단계 분류코드 그룹(공통코드 bot_mst_comm_code_comment.group_code) — 지금은 부품매뉴얼만 (2026-10-24 결정 M2).
#    다른 문서종류는 분류 없이 그 종류의 파일 전체에서 검색한다.
CATEGORY_GROUP_BY_DOC_TYPE = {"부품매뉴얼": "PROD_MANUAL_CAT"}
UNCATEGORIZED = "미분류"


def _category_master(group_code):
    """관리 화면 "분류코드"(공통코드)에 등록된 사용 중인 분류 — 정렬 순서대로"""
    from app.core.db_query import execute_query
    rows = execute_query(
        "SELECT code_value FROM ez_bot_mes.bot_mst_comm_code_comment "
        "WHERE group_code = :g AND use_yn = 'Y' ORDER BY sort_order, id", {"g": group_code})
    return [r["code_value"] for r in rows if r.get("code_value")]


def _visible_files(db, doc_type, fac_code=None):
    """완료된 그 문서종류 파일 — fac_code 가 있으면 "공통 + 그 설비에 매핑된" 파일만 (search_manual_files 와 같은 규칙)"""
    files = db.query(UploadedFile).filter(UploadedFile.doc_type == doc_type, UploadedFile.status == "completed").all()
    if not fac_code:
        return files
    ids = [f.id for f in files if f.scope_type == "FACILITY"]
    mapped = set()
    if ids:
        mapped = {r.file_id for r in db.query(UploadedFileFacility)
                  .filter(UploadedFileFacility.file_id.in_(ids), UploadedFileFacility.fac_code == fac_code).all()}
    return [f for f in files if f.scope_type != "FACILITY" or f.id in mapped]


@router.get("/files/categories")
def get_manual_categories(doc_type: str, fac_code: Optional[str] = None, db: Session = Depends(get_db)):
    """✅ 질문영역(매뉴얼 모드)에서 보여줄 분류 — **관리 화면 분류코드 기준** (2026-10-24, 결정 M4).
       관리에서 분류를 추가하면 파일이 아직 없어도 바로 보이고(파일 수 0 → 위젯이 흐리게 표시), 순서·사용여부를 따른다.
       분류코드에 없는 옛 분류가 파일에 남아 있으면 숨기지 않고 뒤에 붙인다. 분류가 비어 있는 파일이 있으면 "미분류".
       2단계 분류가 없는 문서종류(부품매뉴얼 외)는 빈 목록 — 위젯은 그 종류 전체에서 검색한다.
       → {"categories": [이름…] (예전 화면 호환), "items": [{"name", "count", "legacy"?}]}
       (예전에는 실제 파일이 있는 분류만 DISTINCT 로 모아서, 관리에서 추가한 분류가 질문영역에 안 보였다)"""
    group = CATEGORY_GROUP_BY_DOC_TYPE.get(doc_type)
    if not group:
        return {"categories": [], "items": []}

    counts, uncategorized = {}, 0
    for f in _visible_files(db, doc_type, fac_code):
        if f.category:
            counts[f.category] = counts.get(f.category, 0) + 1
        else:
            uncategorized += 1

    master = _category_master(group)
    items = [{"name": c, "count": counts.get(c, 0)} for c in master]
    items += [{"name": c, "count": n, "legacy": True} for c, n in sorted(counts.items()) if c not in master]
    if uncategorized:
        items.append({"name": UNCATEGORIZED, "count": uncategorized})
    return {"categories": [i["name"] for i in items], "items": items}


@router.get("/files/search")
def search_manual_files(doc_type: str, q: str = "", category: Optional[str] = None,
                         fac_code: Optional[str] = None, db: Session = Depends(get_db)):
    """✅ '부품매뉴얼 모드'에서 쓰는 검색 — LLM 요약 없이, 조건에 맞는 파일 자체를 찾아서 반환한다.
       category를 주면 정확히 일치하는 것만(드롭다운 선택용, 가장 확실함).
       ⚠️ category="미분류"는 실제 DB값이 아니라 특수값 — category가 비어있는 파일들을 가리킴.
       q만 주면 분류/제품명/파일명에 포함되는지로 느슨하게 매칭(자유 검색용).
       fac_code를 주면 "그 설비 대상 + 공통" 파일만, 안 주면 doc_type 전체에서 검색."""
    query = db.query(UploadedFile).filter(
        UploadedFile.doc_type == doc_type,
        UploadedFile.status == "completed"
    )
    if category == "미분류":
        query = query.filter(
            (UploadedFile.category.is_(None)) | (UploadedFile.category == "")
        )
    elif category:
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


class CategoryViewedRequest(BaseModel):
    session_id: str
    category: str
    filenames: List[str] = []


@router.post("/files/category-viewed")
def log_category_viewed(request: CategoryViewedRequest, db: Session = Depends(get_db)):
    """✅ 부품매뉴얼 모드에서 '분류' 칩만 클릭하고 아직 질문(manual-answer)까지는
       안 간 경우 — 그래도 대화이력에는 남겨야 해서 만든 전용 엔드포인트.
       (manual-answer를 거치는 검색은 그쪽에서 이미 로그를 남기므로 여기서 중복 안 됨)"""
    from app.api.chat import save_chat_log

    if request.filenames:
        answer = f"{len(request.filenames)}건의 파일을 찾았습니다: " + ", ".join(request.filenames)
    else:
        answer = "해당 분류에 등록된 파일이 없습니다."

    save_chat_log(db, request.session_id, f"[분류] {request.category}", answer, "부품매뉴얼")
    return {"success": True}


class ManualAnswerRequest(BaseModel):
    query: str
    file_ids: List[int]
    session_id: Optional[str] = None  # ✅ 주면 이 검색도 대화이력에 남김
    # ✅ strict — 확신 기준점(RAG_THRESHOLD_HIGH) 이상인 근거만 쓴다. 파일 이름이 안 맞아 "그 문서종류 전체"에서
    #    내용 검색할 때 위젯이 켠다 (2026-10-24 실측: 무관한 질문도 0.25 기준점을 넘어 LLM이 "김치찌개 레시피"를 지어냈다)
    strict: bool = False


@router.post("/files/manual-answer")
def get_manual_answer(request: ManualAnswerRequest, db: Session = Depends(get_db)):
    """✅ 부품매뉴얼 모드 전용 — 이미 찾은 파일(들) 안에서만 내용을 조합해 답변 + 참고 페이지 반환.
       ⚠️ 평소 질문(search_documents)에서는 여전히 부품매뉴얼이 제외됨 — 이 경로로만 접근 가능."""
    if not request.file_ids:
        return {"answer": None, "pages_by_file": []}

    docs = search_manual_content(request.query, request.file_ids)
    if docs and request.strict:
        from app.core.rag import RAG_SEARCH_THRESHOLD
        docs = [d for d in docs if (d.get("score") or 0) >= RAG_SEARCH_THRESHOLD] or None
    if not docs:
        return {"answer": None, "pages_by_file": []}

    # ✅ session_id를 넘겨야 이 LLM 호출의 토큰 사용량이 그 대화방에 누적됨
    #    (예전엔 이 인자가 빠져있어서, 부품매뉴얼 질문만 항상 토큰 사용량 0으로
    #     보이는 문제가 있었음 — 실제로 확인됨)
    result = rag_chat_with_pages(request.query, docs, session_id=request.session_id)

    # ✅ 근거 검사에서 걸린 답(LLM이 지어낸 답·못 찾았다는 답) — 내용 없이 "못 찾음"으로 돌려준다.
    #    대화이력에는 남긴다(관리자가 어떤 질문이 매뉴얼에서 안 풀렸는지 볼 수 있게).
    if result.get("not_found"):
        if request.session_id:
            from app.api.chat import save_chat_log
            from app.core.rag import MANUAL_NOT_FOUND
            save_chat_log(db, request.session_id, request.query, MANUAL_NOT_FOUND, "부품매뉴얼")
        return {"answer": None, "pages_by_file": [], "used_file_ids": [], "not_found": True}

    # ✅ file_id(문자열) → 실제 파일명으로 매핑해서 "어느 파일 몇 쪽인지" 알 수 있게 함
    files = db.query(UploadedFile).filter(UploadedFile.id.in_(request.file_ids)).all()
    filename_map = {str(f.id): f.filename for f in files}

    pages_by_file = [
        {"file_id": int(fid), "filename": filename_map.get(fid, fid), "pages": pages}
        for fid, pages in result.get("pages_by_file", {}).items()
    ]

    # ✅ 대화이력에 남김 — source="부품매뉴얼", ref_manual엔 "어느 파일 몇 쪽"을 JSON으로 저장
    if request.session_id and result.get("answer"):
        from app.api.chat import save_chat_log
        save_chat_log(
            db, request.session_id, request.query,
            result["answer"], "부품매뉴얼",
            ref_manual=json.dumps(pages_by_file, ensure_ascii=False)
        )

    # ✅ 답에 쓰인 파일 — 엑셀처럼 페이지가 없는 근거는 pages_by_file 에 빠지므로 따로 알려준다
    #    (위젯이 "종류 전체에서 내용 검색"했을 때 실제로 쓰인 파일만 목록에 보여주는 데 쓴다)
    used_file_ids = sorted({int(d["metadata"]["file_id"]) for d in docs
                            if str(d.get("metadata", {}).get("file_id", "")).isdigit()})
    return {"answer": result["answer"], "pages_by_file": pages_by_file, "used_file_ids": used_file_ids}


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