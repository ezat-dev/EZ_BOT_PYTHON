"""
migrate_source_secret.py — .env 의 출처 계정을 암호화해 bot_adm_source 로 옮긴다 (2026-12-22)

  ez_bot> python -m tools.migrate_source_secret            # 미리 보기 (바꾸지 않음)
  ez_bot> python -m tools.migrate_source_secret --apply    # 실제로 옮김

  대상: DB 출처(API 출처 제외) 중 cred_env_key 가 있고, 표에 계정이 아직 없고, .env 에 {KEY}_USERNAME 이 있는 것.
  .env 의 기존 줄은 지우지 않는다(표에 계정이 있으면 표가 먼저라 쓰이지 않는다).
⚠️ 계정·비밀번호 값은 출력하지 않는다. 키는 .env SOURCE_SECRET_KEY (app/core/source_secret.py).
"""
import os
import sys

from sqlalchemy import text

from app.db.database import engine
from app.core import source_secret

API_KINDS = ("BIGDATA_API", "PLC_API")


def main(apply=False):
    source_secret._key()        # 키가 없으면 여기서 멈춘다
    with engine.begin() as cn:
        rows = cn.execute(text("""
            SELECT src_db, source_kind, cred_env_key, db_username FROM ez_bot_mes.bot_adm_source ORDER BY src_db
        """)).mappings().all()
        moved = 0
        for r in rows:
            key = r["cred_env_key"]
            if r["source_kind"] in API_KINDS or not key:
                continue
            if r["db_username"]:
                print(f"  {r['src_db']}: 표에 계정이 이미 있음 — 건너뜀")
                continue
            user, pw = os.getenv(f"{key}_USERNAME"), os.getenv(f"{key}_PASSWORD")
            if not user:
                print(f"  {r['src_db']}: .env 에 {key}_USERNAME 없음 — 건너뜀")
                continue
            print(f"  {r['src_db']}: {key}_USERNAME/_PASSWORD → 암호화해 표에 저장" + ("" if apply else " (미리 보기)"))
            if apply:
                cn.execute(text("""
                    UPDATE ez_bot_mes.bot_adm_source SET db_username = :u, db_password = :p WHERE src_db = :s
                """), {"u": source_secret.encrypt(user), "p": source_secret.encrypt(pw or ""), "s": r["src_db"]})
                # 다시 풀어서 같은지 확인 (값은 출력하지 않음)
                back = cn.execute(text("SELECT db_username, db_password FROM ez_bot_mes.bot_adm_source WHERE src_db = :s"),
                                  {"s": r["src_db"]}).mappings().first()
                assert source_secret.decrypt(back["db_username"]) == user and (source_secret.decrypt(back["db_password"]) or "") == (pw or "")
            moved += 1
    print(f"대상 {moved}개" + (" 옮김" if apply else " — 옮기려면 --apply"))


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
