"""
quick_chips.py
===============
"질문영역 선택"(챗봇 초기 안내 칩) 관리 API.

- 고정 3개(생산현황/부품매뉴얼/LOT제품조회)는 메인관리자(bot_mst_user 등급코드 3)만 수정 가능.
- 커스텀 칩(매뉴얼관리 doc_type 기반, 예: 품질보고서/작업보고서)은
  resource_key 'chat.quick_chip_manage' 권한이 있는 계정도 추가/삭제 가능
  (권한 부여는 자바 관리화면의 bot_adm_permission에서 함 — 여기선 조회만).
"""

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional
from sqlalchemy import create_engine, text
from app.core.permissions import is_main_admin, has_permission
import os

router = APIRouter()

DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

CHIP_MANAGE_RESOURCE = "chat.quick_chip_manage"


def _is_main_admin(user_id: str) -> bool:
    return is_main_admin(user_id)


def _can_manage_chips(user_id: str) -> bool:
    """메인관리자이거나, chat.quick_chip_manage 권한이 있으면 커스텀 칩 관리 가능"""
    if _is_main_admin(user_id):
        return True
    return has_permission(user_id, CHIP_MANAGE_RESOURCE, "can_update")


# =============================================
# ✅ 챗봇 위젯이 초기 로드 시 호출 — 활성화된 칩 전체를 순서대로 반환 (권한 체크 불필요, 조회만)
# =============================================
# ✅ 문서종류(매뉴얼관리 분류코드, 공통코드 DOC_TYPE) → 질문영역 칩 자동 생성 (2026-10-24, 결정 M1·M5)
#    관리 화면에서 문서종류를 추가·사용중지하면 칩도 바로 따라간다(칩 테이블에 따로 맞출 데이터가 없음).
#    · 부품매뉴얼은 고정 칩(parts_manual_mode)이 있어서 만들지 않는다
#    · 같은 doc_type 의 커스텀 칩이 칩 테이블에 이미 있으면 그 칩(관리자가 정한 이름·순서)을 쓰고 자동 칩은 만들지 않는다
#    · 보전이력 계열은 매뉴얼이 아니라서 뺀다
AUTO_CHIP_SKIP_DOC_TYPES = ("부품매뉴얼",)


def _clean_label(label):
    from app.core.text_clean import strip_emoji
    return strip_emoji(label or "")


def _i_ga(word):
    """받침이 있으면 "이", 없으면 "가" — "사용자매뉴얼이", "품질보고서가" (한글이 아니면 "이(가)")"""
    last = (word or "").strip()[-1:]
    if not last or not ("가" <= last <= "힣"):
        return "이(가)"
    return "이" if (ord(last) - ord("가")) % 28 else "가"


def _active_doc_types():
    """공통관리 DOC_TYPE 중 사용중인 분류코드 (순서대로)"""
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT code_value FROM ez_bot_mes.bot_mst_comm_code_comment
            WHERE group_code = 'DOC_TYPE' AND use_yn = 'Y'
            ORDER BY sort_order, id
        """)).mappings().all()
    return [r["code_value"] for r in rows if r["code_value"]]


def _auto_doc_type_chips(existing_doc_types, doc_types=None):
    """칩 테이블에 행이 없는 분류코드만 자동 칩으로 만든다.
       ⚠️ existing_doc_types 는 사용중지(use_yn='N') 행도 포함해야 한다 — 관리화면에서 숨긴 자동 칩이
          다시 살아나지 않게 하려고(숨김 = 그 doc_type 으로 use_yn='N' 행을 저장한 것)."""
    chips = []
    eligible = [d for d in (doc_types if doc_types is not None else _active_doc_types())
                if d not in AUTO_CHIP_SKIP_DOC_TYPES and not d.startswith("보전이력")]
    for i, d in enumerate(eligible):
        if d in existing_doc_types:
            continue
        # 순서값 = 분류코드 순서(고정 칩 뒤) — 다른 분류 칩을 저장해도 남은 자동 칩 순서가 흔들리지 않게
        chips.append({"chip_key": f"doc_{d}", "label": f"{d}{_i_ga(d)} 궁금하신가요?", "doc_type": d,
                      "is_fixed": "N", "auto": True, "_order": i})
    return chips


def _merge_auto(rows, autos):
    """테이블 칩 + 자동 칩을 순서값으로 한 줄로 정렬 (같은 순서값이면 테이블 칩 먼저)"""
    base = max([r["sort_order"] or 0 for r in rows if r["is_fixed"] == "Y"] + [0]) + 1
    for a in autos:
        a["sort_order"] = base + a.pop("_order")
    return sorted(rows + autos, key=lambda c: (c["sort_order"] or 0, 1 if c.get("auto") else 0))


def _all_chip_rows(conn):
    return [dict(r) for r in conn.execute(text("""
        SELECT id, chip_key, label, doc_type, is_fixed, sort_order, use_yn,
               created_by, created_at, updated_by, updated_at
        FROM ez_bot_mes.bot_adm_chip_quick
        ORDER BY sort_order, id
    """)).mappings().all()]


@router.get("/quick-chips")
def get_quick_chips():
    with engine.connect() as conn:
        rows = _all_chip_rows(conn)
    shown = [r for r in rows if r["use_yn"] == "Y"]
    try:
        merged = _merge_auto(shown, _auto_doc_type_chips({r["doc_type"] for r in rows if r.get("doc_type")}))
    except Exception as e:
        print(f"[QUICK_CHIP] 문서종류 칩 자동 생성 실패 — 칩 테이블 것만: {e}")
        merged = shown
    keys = ("chip_key", "label", "doc_type", "is_fixed")
    # 라벨의 이모지는 내보낼 때 뺀다 (UI 지침 — DB 값은 그대로)
    from app.core.text_clean import strip_emoji
    return {"chips": [{k: (strip_emoji(c[k]) if k == "label" else c[k]) for k in keys} | ({"auto": True} if c.get("auto") else {})
                      for c in merged]}


# =============================================
# ✅ 지금 로그인한 사용자가 칩 관리 화면에서 뭘 할 수 있는지 — 프론트엔드가
#    "고정칩 수정" / "커스텀 칩 추가·삭제" 버튼을 보여줄지 판단하는 데 씀.
#    ⚠️ 실제 CRUD 엔드포인트들도 이 로직으로 서버단에서 다시 한번 검증함(화면단속임 아님)
# =============================================
@router.get("/quick-chips/permission")
def get_chip_permission(user_id: str):
    return {
        "is_main_admin": _is_main_admin(user_id),
        "can_manage": _can_manage_chips(user_id)
    }


# =============================================
# ✅ 관리화면용 — 비활성 포함 전체 목록
# =============================================
@router.get("/adm/quick-chips")
def get_all_quick_chips(user_id: str):
    """관리화면용 — 칩 테이블 전체(비활성 포함) + 아직 테이블에 없는 분류코드 자동 칩(id 없음, auto=True).
       자동 칩을 고치면 프론트가 POST /adm/quick-chips 로 그 doc_type 행을 만들어 저장한다."""
    if not _can_manage_chips(user_id):
        return {"error": "FORBIDDEN", "message": "칩 관리 권한이 없습니다."}
    with engine.connect() as conn:
        rows = _all_chip_rows(conn)
    try:
        doc_types = _active_doc_types()
    except Exception as e:
        print(f"[QUICK_CHIP] 분류코드 조회 실패: {e}")
        doc_types = []
    active = set(doc_types)
    for r in rows:
        r["auto"] = False
        r["doc_active"] = bool(r.get("doc_type")) and r["doc_type"] in active
    autos = _auto_doc_type_chips({r["doc_type"] for r in rows if r.get("doc_type")}, doc_types)
    for a in autos:
        a.update({"id": None, "use_yn": "Y", "doc_active": True})
    from app.core.text_clean import strip_emoji
    return {"chips": [{**c, "label": strip_emoji(c.get("label"))} for c in _merge_auto(rows, autos)]}


class QuickChipCreateRequest(BaseModel):
    user_id: str
    label: str
    doc_type: str  # ✅ 커스텀 칩은 doc_type 필수 — 매뉴얼관리 등록된 값과 정확히 일치해야 함
    sort_order: Optional[int] = None  # 자동 칩을 저장할 때 화면에 보이던 순서를 그대로 넘긴다
    use_yn: Optional[str] = None      # 'N' 이면 그 분류코드 칩을 숨김


@router.post("/adm/quick-chips")
def create_quick_chip(request: QuickChipCreateRequest):
    """✅ 커스텀 칩만 이 경로로 생성 가능 — 고정 3개는 시드 데이터로 이미 있고 추가 생성 불가"""
    if not _can_manage_chips(request.user_id):
        return {"error": "FORBIDDEN", "message": "칩 관리 권한이 없습니다."}
    if not request.label.strip() or not request.doc_type.strip():
        return {"error": "INVALID_INPUT", "message": "문구와 매뉴얼 분류(doc_type)를 모두 입력해주세요."}

    use_yn = "N" if request.use_yn == "N" else "Y"
    with engine.begin() as conn:
        dup = conn.execute(text(
            "SELECT id FROM ez_bot_mes.bot_adm_chip_quick WHERE doc_type = :d LIMIT 1"
        ), {"d": request.doc_type.strip()}).fetchone()
        if dup:
            return {"error": "DUPLICATE", "message": "같은 매뉴얼 분류의 칩이 이미 있습니다. 목록에서 그 칩을 수정해주세요."}
        next_seq = conn.execute(text(
            "SELECT COALESCE(MAX(id), 0) + 1 AS n FROM ez_bot_mes.bot_adm_chip_quick"
        )).fetchone().n
        chip_key = f"custom_{next_seq}"
        sort_order = request.sort_order
        if sort_order is None:
            sort_order = conn.execute(text(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 AS n FROM ez_bot_mes.bot_adm_chip_quick"
            )).fetchone().n

        conn.execute(text("""
            INSERT INTO ez_bot_mes.bot_adm_chip_quick
                (chip_key, label, doc_type, is_fixed, sort_order, use_yn, created_by)
            VALUES (:chip_key, :label, :doc_type, 'N', :sort_order, :use_yn, :created_by)
        """), {
            "chip_key": chip_key, "label": _clean_label(request.label),
            "doc_type": request.doc_type.strip(), "sort_order": sort_order,
            "use_yn": use_yn, "created_by": request.user_id
        })
    return {"message": "칩이 추가되었습니다.", "chip_key": chip_key}


class QuickChipUpdateRequest(BaseModel):
    user_id: str
    label: Optional[str] = None
    doc_type: Optional[str] = None
    sort_order: Optional[int] = None
    use_yn: Optional[str] = None


@router.put("/adm/quick-chips/{chip_id}")
def update_quick_chip(chip_id: int, request: QuickChipUpdateRequest):
    """✅ 고정칩은 문구(label)/순서만 ez_bot이 수정 가능 (doc_type/use_yn 변경 불가 —
       고정칩은 항상 켜져있어야 하고 doc_type 개념이 없음).
       커스텀 칩은 칩 관리 권한이 있으면 전부 수정 가능."""
    with engine.begin() as conn:
        row = conn.execute(text(
            "SELECT is_fixed FROM ez_bot_mes.bot_adm_chip_quick WHERE id = :id"
        ), {"id": chip_id}).fetchone()
        if not row:
            return {"error": "NOT_FOUND", "message": "칩을 찾을 수 없습니다."}

        is_fixed = row.is_fixed == "Y"
        if is_fixed and not _is_main_admin(request.user_id):
            return {"error": "FORBIDDEN", "message": "고정칩은 메인관리자(ez_bot)만 수정할 수 있습니다."}
        if not is_fixed and not _can_manage_chips(request.user_id):
            return {"error": "FORBIDDEN", "message": "칩 관리 권한이 없습니다."}

        updates = []
        params = {"id": chip_id, "updated_by": request.user_id}
        if request.label is not None:
            updates.append("label = :label")
            params["label"] = _clean_label(request.label)
        if request.sort_order is not None:
            updates.append("sort_order = :sort_order")
            params["sort_order"] = request.sort_order
        if not is_fixed:
            # ✅ 고정칩은 doc_type/use_yn 변경을 아예 막음 — 커스텀만 허용
            if request.doc_type is not None:
                updates.append("doc_type = :doc_type")
                params["doc_type"] = request.doc_type.strip()
            if request.use_yn is not None:
                updates.append("use_yn = :use_yn")
                params["use_yn"] = request.use_yn

        if not updates:
            return {"message": "변경된 내용이 없습니다."}

        updates.append("updated_by = :updated_by")
        conn.execute(text(
            f"UPDATE ez_bot_mes.bot_adm_chip_quick SET {', '.join(updates)} WHERE id = :id"
        ), params)
    return {"message": "수정되었습니다."}


@router.delete("/adm/quick-chips/{chip_id}")
def delete_quick_chip(chip_id: int, user_id: str):
    """✅ 고정칩은 절대 삭제 불가(비활성화조차 안 됨) — 커스텀 칩만 삭제 가능"""
    with engine.begin() as conn:
        row = conn.execute(text(
            "SELECT is_fixed FROM ez_bot_mes.bot_adm_chip_quick WHERE id = :id"
        ), {"id": chip_id}).fetchone()
        if not row:
            return {"error": "NOT_FOUND", "message": "칩을 찾을 수 없습니다."}
        if row.is_fixed == "Y":
            return {"error": "FORBIDDEN", "message": "고정칩은 삭제할 수 없습니다."}
        if not _can_manage_chips(user_id):
            return {"error": "FORBIDDEN", "message": "칩 관리 권한이 없습니다."}

        conn.execute(text(
            "DELETE FROM ez_bot_mes.bot_adm_chip_quick WHERE id = :id"
        ), {"id": chip_id})
    return {"message": "삭제되었습니다."}


# ✅ 칩 관리 권한 부여/회수는 이제 자바 관리화면(bot_adm_permission,
#    resource_key='chat.quick_chip_manage')에서 하면 됩니다 — 여기 별도 API 불필요.