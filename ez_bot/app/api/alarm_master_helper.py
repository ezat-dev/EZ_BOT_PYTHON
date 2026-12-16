"""
alarm_master_helper.py
=======================
알람 예시(테스트) 데이터를 만드는 배치 스크립트들이 공통으로 가져다 쓰는 헬퍼.

✅ 사용법 — 새 알람 행을 만들 때는 이렇게 쓰세요:

    from alarm_master_helper import pick_random_alarm
    alarm_cd, alarm_nm = pick_random_alarm(engine, fac_code)

⚠️ alarm_cd/alarm_nm을 각각 따로 랜덤 생성하지 마세요. 그렇게 하면 같은 코드에
   다른 이름이 붙거나, 같은 이름에 여러 코드가 붙는 불일치가 다시 생깁니다
   (실제로 이 문제 때문에 alarm_cd별 매뉴얼 캐시가 서로 엉키는 문제가 있었음).
   항상 이 함수로 "세트"로 받아서 같이 넣으세요.
"""

from sqlalchemy import text
import random


def pick_random_alarm(engine, fac_code: str):
    """bot_mst_alarm에서 이 설비의 (alarm_cd, alarm_nm) 쌍을 무작위로 하나 뽑아 반환.
       마스터에 등록된 게 하나도 없으면 예외를 던짐 — 조용히 임의 생성하지 않는 이유는,
       마스터 없이 그냥 진행하면 예전과 똑같은 불일치가 재발하기 때문. 이 경우 먼저
       관리화면(adm_alarm_master.jsp)에서 그 설비의 알람 목록부터 등록해야 함."""
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT alarm_cd, alarm_nm FROM ez_bot_mes.bot_mst_alarm "
            "WHERE fac_code = :fac_code AND use_yn = 'Y'"
        ), {"fac_code": fac_code}).fetchall()

    if not rows:
        raise ValueError(
            f"[pick_random_alarm] '{fac_code}' 설비에 등록된 알람 마스터가 없습니다. "
            f"먼저 관리화면(adm_alarm_master.jsp)에서 이 설비의 알람 목록을 등록해주세요."
        )

    row = random.choice(rows)
    return row.alarm_cd, row.alarm_nm