"""
alarm_master.py
================
설비별 알람코드(alarm_cd) ↔ 알람명(alarm_nm) 마스터 매핑 관리.

✅ 왜 필요한가 — 실제 SCADA에서는 alarm_cd(태그명) 하나에 alarm_nm(메시지)이
   고정되어 있어야 정상인데, 예시(테스트) 데이터를 여러 스크립트로 나눠 만들다보니
   같은 alarm_nm에 여러 alarm_cd가 붙는 등 불일치가 생겼음(실제로 확인됨).
   → 이 마스터 테이블을 "정답"으로 두고, 앞으로 테스트 데이터를 생성할 때는
     여기서 (alarm_cd, alarm_nm) 쌍을 세트로 가져다 쓰면 애초에 불일치가 안 생김.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional
import random
from app.core.db_query import execute_query, execute_write

router = APIRouter()


@router.get("/adm/alarm-master")
def list_alarm_master(fac_code: str, q: Optional[str] = None):
    """이 설비의 알람코드-알람명 마스터 목록. q를 주면 코드/이름 LIKE 검색."""
    sql = ("SELECT id, fac_code, alarm_cd, alarm_nm, use_yn, updated_at "
           "FROM ez_bot_mes.bot_mst_alarm WHERE fac_code = :fac_code")
    params = {"fac_code": fac_code}
    if q:
        sql += " AND (alarm_cd LIKE :kw OR alarm_nm LIKE :kw)"
        params["kw"] = f"%{q}%"
    sql += " ORDER BY alarm_cd"
    return {"items": execute_query(sql, params)}


class AlarmMasterSaveRequest(BaseModel):
    id: Optional[int] = None
    fac_code: str
    alarm_cd: str
    alarm_nm: str
    use_yn: str = "Y"
    user_id: str = "guest"


@router.post("/adm/alarm-master")
def save_alarm_master(request: AlarmMasterSaveRequest):
    """새로 추가(id 없음)하거나 기존 행 수정(id 있음). fac_code+alarm_cd 조합은 유일해야 함."""
    try:
        if request.id:
            execute_write("""
                UPDATE ez_bot_mes.bot_mst_alarm
                SET alarm_cd = :alarm_cd, alarm_nm = :alarm_nm, use_yn = :use_yn,
                    updated_by = :user_id
                WHERE id = :id
            """, request.dict())
            return {"success": True, "id": request.id}
        else:
            execute_write("""
                INSERT INTO ez_bot_mes.bot_mst_alarm
                    (fac_code, alarm_cd, alarm_nm, use_yn, created_by, updated_by)
                VALUES (:fac_code, :alarm_cd, :alarm_nm, :use_yn, :user_id, :user_id)
            """, request.dict())
            return {"success": True}
    except Exception as e:
        # ✅ UNIQUE KEY(fac_code, alarm_cd) 위반이면 이미 등록된 코드라는 뜻 — 친절한 메시지로 안내
        return {"success": False, "message": f"저장 실패(이미 등록된 알람코드일 수 있어요): {e}"}


@router.delete("/adm/alarm-master/{row_id}")
def delete_alarm_master(row_id: int):
    deleted = execute_write("DELETE FROM ez_bot_mes.bot_mst_alarm WHERE id = :id", {"id": row_id})
    return {"deleted": deleted}


@router.get("/adm/alarm-master/random")
def get_random_alarm_master(fac_code: str):
    """✅ 알람 예시(테스트) 데이터 생성 스크립트가 호출하는 용도 — 이 설비의 마스터 중
       하나를 무작위로 (alarm_cd, alarm_nm) 세트로 반환. 코드/이름을 각각 따로 뽑는
       실수를 원천 차단하기 위해, 항상 이 엔드포인트(또는 배치용 pick_random_alarm())를
       통해서만 가져오도록 함."""
    rows = execute_query(
        "SELECT alarm_cd, alarm_nm FROM ez_bot_mes.bot_mst_alarm "
        "WHERE fac_code = :fac_code AND use_yn = 'Y'",
        {"fac_code": fac_code}
    )
    if not rows:
        return {"error": "NO_MASTER_DATA",
                "message": f"'{fac_code}' 설비에 등록된 알람 마스터가 없습니다. 관리화면에서 먼저 등록해주세요."}
    return random.choice(rows)