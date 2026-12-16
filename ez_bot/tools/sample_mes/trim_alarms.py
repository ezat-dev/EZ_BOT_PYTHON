"""
지난 알람 정리 (2026-12-03, 사용자 요청) — 설비별 하루 최대 30건만 남긴다.

대상
  1) 101 예시 스키마 tb_alarm_log (ez_bot_batch / ez_bot_mesh / ez_bot_cm)
  2) ez_bot_mes.bot_prc_alarm (BATCH-01 / MESH-01 / CONT-01)
  3) ez_bot_mes.bot_adm_notice 설비알람(EQUIP, 테스트 제외) — 발생 중(OPEN)인 것은 먼저 남긴다
남기는 방법: 하루 안에서 시간순으로, 알람 코드를 번갈아 하나씩(서로 다른 알람이 고르게 남게) 30건.

실행 (ez_bot 폴더에서)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\trim_alarms.py          ← 미리보기(지우지 않음)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\trim_alarms.py --apply  ← 실제로 지움
"""
import argparse
import os
import sys
from collections import OrderedDict, defaultdict

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

DAILY_MAX = 30
FACS = {"ez_bot_batch": "BATCH-01", "ez_bot_mesh": "MESH-01", "ez_bot_cm": "CONT-01"}


def pick_keep(rows, key_code, key_time, key_id, limit=DAILY_MAX, first=()):
    """하루치 행 → 남길 id 집합. first 는 반드시 먼저 남길 id(발생 중 알림)."""
    keep = [i for i in first][:limit]
    keep_set = set(keep)
    queues = OrderedDict()
    for r in sorted(rows, key=lambda r: (r[key_time], r[key_id])):
        if r[key_id] in keep_set:
            continue
        queues.setdefault(r[key_code], []).append(r[key_id])
    while len(keep) < limit and any(queues.values()):
        for code in list(queues):
            if len(keep) >= limit:
                break
            q = queues[code]
            if q:
                keep.append(q.pop(0))
    return set(keep)


def plan_deletes(rows, key_fac, key_code, key_time, key_id, open_ids=()):
    """전체 행 → 지울 id 목록 (설비·날짜별 DAILY_MAX 초과분)"""
    by_day = defaultdict(list)
    for r in rows:
        by_day[(r[key_fac], r[key_time].date())].append(r)
    open_ids = set(open_ids)
    drop = []
    for (_fac, _day), rs in by_day.items():
        if len(rs) <= DAILY_MAX:
            continue
        first = [r[key_id] for r in rs if r[key_id] in open_ids]
        keep = pick_keep(rs, key_code, key_time, key_id, DAILY_MAX, first)
        drop += [r[key_id] for r in rs if r[key_id] not in keep]
    return drop


def _delete_ids(conn, text, table, col, ids, batch=2000):
    n = 0
    for i in range(0, len(ids), batch):
        chunk = ids[i:i + batch]
        n += conn.execute(text(f"DELETE FROM {table} WHERE {col} IN ({','.join(str(int(x)) for x in chunk)})")).rowcount
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="실제로 지운다(없으면 미리보기)")
    args = ap.parse_args()
    from sqlalchemy import text
    import app.core.db_query  # noqa: F401  (.env 로드)
    from app.core.db_query import engine
    from tools.sample_mes.build_sample_mes import mes_engine

    total = {}
    # 1) 예시 스키마 원천 — 먼저 지워야 다음 동기화가 다시 넣지 않는다
    for schema, fac in FACS.items():
        eng = mes_engine(schema)
        with eng.begin() as c:
            rows = [dict(r) for r in c.execute(text(
                "SELECT alarm_seq, equip_cd, alarm_cd, occur_dt FROM tb_alarm_log")).mappings()]
            drop = plan_deletes(rows, "equip_cd", "alarm_cd", "occur_dt", "alarm_seq")
            n = _delete_ids(c, text, "tb_alarm_log", "alarm_seq", drop) if args.apply else len(drop)
            total[f"{schema}.tb_alarm_log"] = (len(rows), n)
    with engine.begin() as c:
        # 2) 챗봇 알람
        rows = [dict(r) for r in c.execute(text(
            "SELECT id, fac_code, alarm_cd, alarm_dt FROM ez_bot_mes.bot_prc_alarm WHERE fac_code IN :f"),
            {"f": tuple(FACS.values())}).mappings()]
        drop = plan_deletes(rows, "fac_code", "alarm_cd", "alarm_dt", "id")
        n = _delete_ids(c, text, "ez_bot_mes.bot_prc_alarm", "id", drop) if args.apply else len(drop)
        total["ez_bot_mes.bot_prc_alarm"] = (len(rows), n)
        # 3) 설비알람 알림 (테스트 제외, 발생 중 먼저)
        rows = [dict(r) for r in c.execute(text(
            "SELECT id, fac_code, source_key, occurred_at, status FROM ez_bot_mes.bot_adm_notice "
            "WHERE category = 'EQUIP' AND is_test = 0")).mappings()]
        open_ids = [r["id"] for r in rows if r["status"] == "OPEN"]
        drop = plan_deletes(rows, "fac_code", "source_key", "occurred_at", "id", open_ids)
        n = _delete_ids(c, text, "ez_bot_mes.bot_adm_notice", "id", drop) if args.apply else len(drop)
        total["ez_bot_mes.bot_adm_notice(EQUIP)"] = (len(rows), n)
    for k, (before, n) in total.items():
        print(f"[trim] {k}: {before}건 중 {'지움' if args.apply else '지울 예정'} {n}건 → 남음 {before - n}건")


if __name__ == "__main__":
    main()
