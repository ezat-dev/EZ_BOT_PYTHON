"""
수집기(EZ BigData) PLC → 이지봇 PLC 등록 · 설비 연결 · 디바이스 코멘트 가져오기 (2026-11-28)

  실행 (ez_bot 폴더):  python -m tools.import_bigdata_plcs            # 반영
                       python -m tools.import_bigdata_plcs --dry-run  # 무엇을 할지 보기만

하는 일 (여러 번 실행해도 결과가 같다)
  1. 수집기 hierarchy 의 MELSEC PLC(시뮬레이터 그룹 SIM 제외)를 bot_adm_plc 에 등록한다.
     plc_code = 수집기 PLC 코드(예: BATCH-01-ACF), value_source = 'BIGDATA', 명령 세트 MELSEC_Q.
     같은 plc_code 가 이미 있으면 이름만 맞추고, 값 출처가 BIGDATA 가 아니면 건드리지 않는다.
  2. 수집기 설비 코드(units.code, 예: BATCH-01)와 같은 이지봇 설비(bot_mst_facility.fac_code)가 있으면 연결한다.
  3. 수집기 태그 이름(= PLC 코멘트)을 디바이스 코멘트로 넣는다 — 코멘트가 비어 있는 디바이스만(INSERT IGNORE).
     TS/TN → T, CS/CN → C, STS/STN → ST (래더 표기). 이름이 주소와 같으면(코멘트 없음) 넣지 않는다.
⚠️ 수집기 API 키는 .env(BIGDATA_API_KEY)에서만 읽고 출력하지 않는다.
"""
import argparse
import asyncio
import re

from dotenv import load_dotenv

load_dotenv()

from sqlalchemy import text  # noqa: E402

from app.core.bigdata_client import BigDataClient  # noqa: E402
from app.core.db_query import engine, execute_query  # noqa: E402

USER = "bigdata"
_TIMER = re.compile(r"^(TS|TN|CS|CN|STS|STN)([0-9]+)$")


def ladder_device(address: str) -> str:
    m = _TIMER.match(address.upper())
    if m:
        return {"TS": "T", "TN": "T", "CS": "C", "CN": "C", "STS": "ST", "STN": "ST"}[m.group(1)] + m.group(2)
    return address.upper()


async def main(dry: bool):
    client = BigDataClient()
    h = await client.hierarchy(force=True)
    groups = {g["groupId"]: g for g in h.get("groups") or []}
    units = {u["unitId"]: u for u in h.get("units") or []}
    facs = {r["fac_code"] for r in execute_query("SELECT fac_code FROM ez_bot_mes.bot_mst_facility")}
    plcs = [p for p in h.get("plcs") or []
            if str(p.get("plcType") or "").upper() == "MELSEC"
            and str(groups.get(p.get("groupId"), {}).get("code") or "").upper() != "SIM"]
    print(f"수집기 {h.get('collectorId')} — MELSEC PLC {len(plcs)}대")

    for order, p in enumerate(sorted(plcs, key=lambda x: x["equipId"]), start=1):
        code, name = p["code"], p.get("name") or p["code"]
        unit = units.get(p.get("unitId"), {})
        fac = unit.get("code") if unit.get("code") in facs else None
        row = execute_query("SELECT id, value_source FROM ez_bot_mes.bot_adm_plc WHERE plc_code = :c", {"c": code})
        if row and row[0]["value_source"] != "BIGDATA":
            print(f"  {code}: 이미 다른 출처({row[0]['value_source']})로 등록됨 — 건너뜀")
            continue

        tags = await client.tags(p["equipId"])
        comments = {}
        for t in tags:
            addr, nm = str(t.get("address") or ""), str(t.get("name") or "").strip()
            if not addr or not nm or nm.upper() == addr.upper():
                continue
            comments.setdefault(ladder_device(addr), nm[:200])
        print(f"  {code} ({name}) equipId={p['equipId']} 설비={fac or '-'} 태그 {len(tags)}개, 코멘트 후보 {len(comments)}개"
              f"{' — 신규 등록' if not row else ''}")
        if dry:
            continue

        with engine.begin() as c:
            if row:
                plc_id = row[0]["id"]
                c.execute(text("UPDATE ez_bot_mes.bot_adm_plc SET plc_name = :n, updated_at = NOW(), updated_by = :u "
                               "WHERE id = :id"), {"n": name, "u": USER, "id": plc_id})
            else:
                plc_id = c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_adm_plc (plc_code, plc_name, instr_set, fac_code, value_source, "
                    "sort_order, use_yn, created_by) VALUES (:c, :n, 'MELSEC_Q', :f, 'BIGDATA', :o, 'Y', :u)"),
                    {"c": code, "n": name, "f": fac, "o": 100 + order, "u": USER}).lastrowid
            if fac:
                c.execute(text("INSERT IGNORE INTO ez_bot_mes.bot_adm_plc_facility (plc_id, fac_code, sort_order, use_yn, "
                               "created_by) VALUES (:p, :f, :o, 'Y', :u)"), {"p": plc_id, "f": fac, "o": order, "u": USER})
            added = 0
            items = list(comments.items())
            for i in range(0, len(items), 500):
                params = [{"p": plc_id, "d": d, "m": m, "u": USER} for d, m in items[i:i + 500]]
                res = c.execute(text("INSERT IGNORE INTO ez_bot_mes.bot_adm_plc_device_comment "
                                     "(plc_id, device, comment, updated_at, updated_by) VALUES (:p, :d, :m, NOW(), :u)"), params)
                added += res.rowcount
        print(f"    → plc_id={plc_id}, 코멘트 {added}개 추가 (이미 있던 디바이스는 그대로)")
    await client.aclose()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(main(ap.parse_args().dry_run))
