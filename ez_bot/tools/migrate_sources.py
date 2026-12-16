"""
연동 출처 이관 (2026-11-28) — docs/sql/bot_adm_source_unify.sql 다음에 한 번 실행 (여러 번 실행해도 결과 같음)

  python -m tools.migrate_sources --dry-run   # 할 일만 보기
  python -m tools.migrate_sources

하는 일
  1. bot_adm_source 에 표로 저장돼 있던 계정·비밀번호를 ez_bot/.env 로 옮긴다
     ({KEY}_USERNAME / {KEY}_PASSWORD, KEY = SRC_<출처키 대문자>) → cred_env_key 를 채우고 표의 값은 비운다.
     .env 에 같은 키가 이미 있으면 .env 값을 그대로 둔다.
  2. db_schema 를 채운다 — 같은 서버 출처는 src_db, 별도 서버 MariaDB 는 db_name.
  3. 옛 설비상태조회 설정(bot_adm_scada_source: 설비 → poll URL + .env 의 DB URL)을
     SCADA_DB 출처 행 + bot_adm_fac_source(REALTIME) 로 옮긴다. 옛 표는 지우지 않는다.
  4. 수집기(BIGDATA_API) 출처 행을 만들고, 값 출처가 수집기인 PLC 가 연결된 설비의 REALTIME 을 수집기로 둔다.
⚠️ 비밀값은 출력하지 않는다. .env 는 .gitignore 에 있다.
"""
import argparse
import os
import pathlib
import re

from dotenv import dotenv_values, load_dotenv

ENV_PATH = pathlib.Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH)

from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.db_query import engine  # noqa: E402

USER = "migrate"


def env_key(src_db: str) -> str:
    return "SRC_" + re.sub(r"[^A-Z0-9]+", "_", src_db.upper()).strip("_")


def append_env(pairs: dict, dry: bool) -> list:
    """없는 키만 .env 끝에 붙인다 → 붙인 키 이름 목록"""
    cur = dotenv_values(ENV_PATH)
    add = {k: v for k, v in pairs.items() if k not in cur and v not in (None, "")}
    if add and not dry:
        raw = ENV_PATH.read_bytes()
        t = raw.decode("utf-8")
        nl = "\r\n" if "\r\n" in t else "\n"
        body = nl.join(f"{k}={v}" for k, v in add.items())
        ENV_PATH.write_bytes(raw + ((nl if not t.endswith("\n") else "") + nl + "# 연동 출처 계정 (tools.migrate_sources)" + nl + body + nl).encode("utf-8"))
    return list(add)


def main(dry: bool):
    with engine.begin() as c:
        rows = [dict(r) for r in c.execute(text("SELECT * FROM ez_bot_mes.bot_adm_source")).mappings()]
        print(f"출처 {len(rows)}개")
        for r in rows:
            src = r["src_db"]
            upd = {}
            if not r.get("db_schema"):
                if r.get("is_same_server") == "Y":
                    upd["db_schema"] = src
                elif r.get("db_name") and str(r.get("db_type") or "").upper().startswith("MARIADB"):
                    upd["db_schema"] = r["db_name"]
            if (r.get("db_username") or r.get("db_password")) and not r.get("cred_env_key"):
                k = env_key(src)
                added = append_env({f"{k}_USERNAME": r.get("db_username"), f"{k}_PASSWORD": r.get("db_password")}, dry)
                upd.update(cred_env_key=k, db_username=None, db_password=None)
                print(f"  {src}: 계정을 .env 로 옮김 → {k}_USERNAME/{k}_PASSWORD (새로 쓴 키 {len(added)}개)")
            if upd:
                print(f"  {src}: {', '.join(f'{a}={b!r}' for a, b in upd.items() if a not in ('db_username', 'db_password'))}")
                if not dry:
                    sets = ", ".join(f"{a} = :{a}" for a in upd)
                    c.execute(text(f"UPDATE ez_bot_mes.bot_adm_source SET {sets} WHERE src_db = :src"), upd | {"src": src})

        # ── 옛 설비상태조회 설정 → SCADA_DB 출처 + 설비 REALTIME
        old = [dict(r) for r in c.execute(text(
            "SELECT * FROM ez_bot_mes.bot_adm_scada_source WHERE use_yn = 'Y'")).mappings()]
        for o in old:
            url_text = os.getenv(o["db_env_key"] or "")
            if not url_text:
                print(f"  ⚠️ {o['fac_code']}: .env 에 {o['db_env_key']} 가 없어 SCADA 출처를 만들 수 없음 — 건너뜀")
                continue
            u = make_url(url_text)
            src = "scada_" + re.sub(r"[^a-z0-9]+", "_", (o.get("label") or o["fac_code"]).lower()).strip("_")
            if not re.fullmatch(r"scada_[a-z0-9_]{1,40}", src):
                src = "scada_" + o["fac_code"].lower()
            k = env_key(src)
            added = append_env({f"{k}_USERNAME": u.username, f"{k}_PASSWORD": u.password}, dry)
            print(f"  SCADA 출처 {src} ← {o['fac_code']} ({u.host}:{u.port or 3306}/{u.database}), "
                  f"poll {o['poll_base_url']}, 계정 {k}_* (새로 쓴 키 {len(added)}개)")
            if not dry:
                c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_adm_source (src_db, src_label, source_kind, access_type, is_same_server, "
                    " sort_order, use_yn, created_at, db_host, db_port, db_name, db_schema, db_type, cred_env_key, api_base_url) "
                    "VALUES (:s, :l, 'SCADA_DB', 'DIRECT_SELECT', 'N', 20, 'Y', NOW(), :h, :p, :d, :d, 'MARIADB_10', :k, :api) "
                    "ON DUPLICATE KEY UPDATE db_host = VALUES(db_host), db_port = VALUES(db_port), db_name = VALUES(db_name), "
                    " db_schema = VALUES(db_schema), cred_env_key = VALUES(cred_env_key), api_base_url = VALUES(api_base_url), "
                    " source_kind = 'SCADA_DB'"),
                    {"s": src, "l": f"{o.get('label') or o['fac_code']} SCADA", "h": u.host, "p": u.port or 3306,
                     "d": u.database, "k": k, "api": o["poll_base_url"]})
                c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_adm_fac_source (fac_code, func_code, src_db, use_yn, note, updated_by) "
                    "VALUES (:f, 'REALTIME', :s, 'Y', '옛 bot_adm_scada_source 에서 이관', :u) "
                    "ON DUPLICATE KEY UPDATE src_db = VALUES(src_db)"), {"f": o["fac_code"], "s": src, "u": USER})

        # ── 수집기
        base = os.getenv("BIGDATA_BASE_URL")
        if base:
            print(f"  수집기 출처 bigdata ← {base} (키는 .env BIGDATA_API_KEY)")
            if not dry:
                c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_adm_source (src_db, src_label, source_kind, access_type, is_same_server, "
                    " sort_order, use_yn, created_at, cred_env_key, api_base_url) "
                    "VALUES ('bigdata', 'EZ BigData 수집기', 'BIGDATA_API', 'API', 'N', 30, 'Y', NOW(), 'BIGDATA', :api) "
                    "ON DUPLICATE KEY UPDATE api_base_url = VALUES(api_base_url), source_kind = 'BIGDATA_API', "
                    " cred_env_key = 'BIGDATA'"), {"api": base})
            facs = [r[0] for r in c.execute(text(
                "SELECT DISTINCT pf.fac_code FROM ez_bot_mes.bot_adm_plc_facility pf "
                "JOIN ez_bot_mes.bot_adm_plc p ON p.id = pf.plc_id WHERE p.value_source = 'BIGDATA' AND pf.use_yn = 'Y'"))]
            for f in facs:
                print(f"  설비 {f}: 설비상태조회 출처 = bigdata")
                if not dry:
                    c.execute(text(
                        "INSERT IGNORE INTO ez_bot_mes.bot_adm_fac_source (fac_code, func_code, src_db, use_yn, note, updated_by) "
                        "VALUES (:f, 'REALTIME', 'bigdata', 'Y', '수집기 PLC 연결 설비', :u)"), {"f": f, "u": USER})

        # ── C# PLC 게이트웨이 목록(tb_plc) 출처 — 지금까지는 같은 서버 ez_scada 를 봤다
        has_scada = c.execute(text("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name = 'ez_scada'")).scalar()
        if has_scada:
            print("  C# PLC 목록 출처 plc_api ← 같은 서버 ez_scada.tb_plc (지금과 같음)")
            if not dry:
                c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_adm_source (src_db, src_label, source_kind, access_type, is_same_server, "
                    " sort_order, use_yn, created_at, db_schema, api_base_url) "
                    "VALUES ('plc_api', 'C# PLC 게이트웨이', 'PLC_API', 'DIRECT_SELECT', 'Y', 40, 'Y', NOW(), 'ez_scada', :api) "
                    "ON DUPLICATE KEY UPDATE source_kind = 'PLC_API'"), {"api": os.getenv("PLC_API_URL")})
        if dry:
            raise SystemExit("(dry-run — 아무것도 바꾸지 않음)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    main(ap.parse_args().dry_run)
