"""
rename_tables.py — 예시 MES 표 이름 바꾸기 (2026-12-22 사용자 요청)
  tb_pattern → mesh_mst_pattern / batch_mst_pattern / comm_mst_pattern …, vw_bot_hardness → mesh_vw_hardness …
  이름 규칙은 app/core/mes_tables.py 한 곳에서 정한다.

  하는 일 (스키마마다)
    1) 표 13개 RENAME TABLE — 한 문장이라 전부 바뀌거나 하나도 안 바뀐다. 데이터·코멘트·인덱스는 그대로.
    2) 뷰 4개 — 예전 정의를 읽어 표 이름을 바꿔 새 이름으로 만들고 예전 뷰를 지운다(MySQL 은 RENAME 때 뷰를 안 고친다).
    3) 챗봇 매핑(ez_bot_mes.bot_adm_mapping.src_table)을 새 이름으로. 12-08 백업 매핑 표는 건드리지 않는다.
  12-08 백업 표(*_bak_20261208)는 이름을 바꾸지 않는다(기준데이터관리 목록에서만 숨김).

  실행 (ez_bot 폴더에서)
    ..\\venv\\Scripts\\python.exe -X utf8 tools\\sample_mes\\rename_tables.py              확인만 (바꾸지 않음)
    ..\\venv\\Scripts\\python.exe -X utf8 tools\\sample_mes\\rename_tables.py --apply      바꾸기
    ..\\venv\\Scripts\\python.exe -X utf8 tools\\sample_mes\\rename_tables.py --rollback   예전 이름으로 되돌리기
⚠️ 예시 MES(101 서버)와 챗봇 DB 만 다룬다. PLC·수집기에는 쓰지 않는다. 접속 정보는 .env(base_data 와 같은 계정 키).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from sqlalchemy import text  # noqa: E402

import app.core.db_query as dbq  # noqa: E402  (.env 로드)
from app.core import base_data as bd  # noqa: E402
from app.core import mes_tables as mt  # noqa: E402

WHO = "rename_tables"


def _existing(c, schema):
    return {r[0]: r[1] for r in c.execute(text(
        "SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = :s"), {"s": schema})}


def _views(c, schema, names):
    rows = c.execute(text("SELECT table_name, view_definition FROM information_schema.views WHERE table_schema = :s"),
                     {"s": schema}).fetchall()
    return {r[0]: r[1] for r in rows if r[0] in names}


def plan(schema, back=False):
    """[(예전, 새)] 표·뷰 — back 이면 거꾸로"""
    tabs = mt.renames(schema)
    views = [(o, mt.name(schema, o)) for o in mt.VIEW_SUFFIX]
    if back:
        tabs = [(n, o) for o, n in tabs]
        views = [(n, o) for o, n in views]
    return tabs, views


def run(schema, apply, back):
    tabs, views = plan(schema, back)
    eng = bd._engine(schema)
    with eng.connect() as c:
        have = _existing(c, schema)
        vdef = _views(c, schema, {o for o, _ in views})
    todo_t = [(o, n) for o, n in tabs if o in have]
    done_t = [(o, n) for o, n in tabs if o not in have and n in have]
    clash = [n for o, n in todo_t if n in have]
    missing = [o for o, n in tabs if o not in have and n not in have]
    todo_v = [(o, n) for o, n in views if o in vdef]
    print(f"== {schema}: 표 바꿀 것 {len(todo_t)} · 이미 바뀜 {len(done_t)} · 뷰 {len(todo_v)}"
          + (f" · 없음 {missing}" if missing else ""))
    if clash:
        raise SystemExit(f"{schema}: 새 이름이 이미 있습니다 — {clash}")
    for o, n in todo_t:
        print(f"   {o:24s} → {n}")
    for o, n in todo_v:
        print(f"   {o:24s} → {n} (뷰 다시 만들기)")
    if not apply:
        return 0
    with eng.begin() as c:
        if todo_t:
            c.execute(text("RENAME TABLE " + ", ".join(f"`{o}` TO `{n}`" for o, n in todo_t)))
        for o, n in todo_v:
            body = vdef[o]
            body = mt.translate(schema, body) if not back else _untranslate(schema, body)
            c.execute(text(f"CREATE OR REPLACE VIEW `{n}` AS {body}"))
            c.execute(text(f"DROP VIEW IF EXISTS `{o}`"))
    # 챗봇 매핑 — 표·뷰 둘 다
    n_map = 0
    with dbq.engine.begin() as c:
        for o, n in tabs + views:
            n_map += c.execute(text("UPDATE ez_bot_mes.bot_adm_mapping SET src_table = :n, updated_by = :w "
                                    "WHERE src_db = :s AND src_table = :o"),
                               {"n": n, "o": o, "s": schema, "w": WHO}).rowcount
    print(f"   챗봇 매핑 {n_map}행 갱신")
    return n_map


def _untranslate(schema, body):
    """되돌리기 — 뷰 정의 안의 새 표 이름을 예전 이름으로"""
    for o, n in mt.renames(schema):
        body = body.replace(f"`{n}`", f"`{o}`")
    return body


def main():
    ap = argparse.ArgumentParser(description="예시 MES 표 이름 바꾸기")
    ap.add_argument("--apply", action="store_true", help="실제로 바꾼다(없으면 확인만)")
    ap.add_argument("--rollback", action="store_true", help="예전 이름(tb_*, vw_bot_*)으로 되돌린다")
    ap.add_argument("--schema", choices=list(mt.PREFIX), help="스키마 하나만")
    a = ap.parse_args()
    for s in ([a.schema] if a.schema else list(mt.PREFIX)):
        run(s, a.apply or False, a.rollback)
    if not a.apply:
        print("(확인만 했습니다. 바꾸려면 --apply)")


if __name__ == "__main__":
    main()
