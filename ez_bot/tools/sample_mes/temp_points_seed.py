"""
수집기 온도 주소 표(temp_point) 채우기 계획 — 챗봇 온도 항목을 모두 수집기 표에 올린다 (2026-12-03)
==============================================================================================
기본은 계획표만 출력(dry-run). --apply 를 붙이면 수집기 POST /api/v1/temp-points 로 추가·변경한다.

  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\temp_points_seed.py            # 계획표만
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\temp_points_seed.py --apply    # 수집기에 반영

규칙
  * 이미 있는 점(code 가 같은 것)은 그대로 둔다. 현재값(PV) 주소가 비어 있는 점만 PV 를 채운다(메시 Q1~Q4).
  * PV 주소: 래더 코멘트가 분명히 맞는 주소가 있으면 그것(예: 소려4존 PV*10 → D2301 옆 D2302, CP값 PV읽기 → D3030).
    없으면 그 설비의 알맞은 PLC 에서 관련 주소 근처의 "비어 있는" D 주소를 고르고 설명에 "시험용 임시 주소"라고 남긴다.
    비어 있음 = 수집기 태그(비트 태그의 워드 포함, 32비트 태그는 다음 워드까지)·래더 디바이스 코멘트·래더 출력/조건
    디바이스·다른 온도 점 어디에도 없는 주소.
  * SV 주소: 코멘트로 확인된 것만(메시 소입 R1171…, 소려 R1241…). 없으면 비워 두고 챗봇은 진행 LOT 패턴 값을 설정값으로 쓴다.
  * 샘플 범위: 그 설비 패턴 값의 평균 ± (온도 10℃ / CP 0.05 / 벨트속도 5)
  * PLC 에는 아무것도 쓰지 않는다. 바뀌는 것은 수집기의 temp_point 표와 수집 태그 목록뿐이다.
"""
import argparse
import asyncio
import pathlib
import random
import re
import sys
from statistics import mean

HERE = pathlib.Path(__file__).resolve().parent
EZ_BOT = HERE.parent.parent
if str(EZ_BOT) not in sys.path:
    sys.path.insert(0, str(EZ_BOT))

import app.core.db_query as dbq  # noqa: E402  (.env 로드)
from app.core import temp_points as tp  # noqa: E402
from sqlalchemy import text  # noqa: E402
from tools.sample_mes.build_sample_mes import SCHEMAS, make_patterns  # noqa: E402

WHO = "temp_points_seed"
TEMP_NOTE = "시험용 임시 주소"
TOL = {"℃": 10.0, "%C": 0.05, "Hz": 5.0}
WIDE32 = {"INT32", "UINT32", "FLOAT32", "DWORD", "REAL"}
WIDE64 = {"FLOAT64", "LREAL"}

FAC_SCHEMA = {cfg["fac"]: schema for schema, cfg in SCHEMAS.items()}

# 설비별 온도 항목 — (code, 이름, PLC 코드, 단위, 기준 패턴 컬럼, PV, SV, scale, 순서)
#   PV: ("D2302", "근거") 확정 주소 / ("auto", "D2301") 근처 빈 주소 / None
#   SV: 주소 또는 None
PLAN = {
    "MESH-01": [
        ("Q1", "소입1존", "MESH-01-MAIN", "℃", "heat_temp", ("auto", "D2301"), "R1171", 1.0, 1),
        ("Q2", "소입2존", "MESH-01-MAIN", "℃", "quench_temp", ("auto", "D2301"), "R1181", 1.0, 2),
        ("Q3", "소입3존", "MESH-01-MAIN", "℃", "quench_z3_temp", ("auto", "D2301"), "R1191", 1.0, 3),
        ("Q4", "소입4존", "MESH-01-MAIN", "℃", "quench_z4_temp", ("auto", "D2301"), "R1201", 1.0, 4),
        ("Q5", "소입5존", "MESH-01-MAIN", "℃", "quench_z5_temp", ("D2301", "코멘트 소입5존 PV*10"), "R1211", 0.1, 5),
        ("T1", "소려1존", "MESH-01-MAIN", "℃", "temper_temp", ("auto", "D2302"), "R1241", 0.1, 6),
        ("T2", "소려2존", "MESH-01-MAIN", "℃", "temper_z2_temp", ("auto", "D2302"), "R1251", 0.1, 7),
        ("T3", "소려3존", "MESH-01-MAIN", "℃", "temper_z3_temp", ("auto", "D2302"), "R1261", 0.1, 8),
        ("T4", "소려4존", "MESH-01-MAIN", "℃", "temper_z4_temp", ("D2302", "코멘트 소려4존 PV*10"), "R1271", 0.1, 9),
        ("T5", "소려5존", "MESH-01-MAIN", "℃", "temper_z5_temp", ("auto", "D2302"), None, 0.1, 10),
        ("CP", "CP", "MESH-01-MAIN", "%C", "atm_cp", ("auto", "D2302"), None, 0.001, 11),
        ("BELT", "벨트속도", "MESH-01-MAIN", "Hz", "belt_speed", ("auto", "D2302"), None, 1.0, 12),
    ],
    "BATCH-01": [
        ("HEAT", "가열실", "BATCH-01-ACF", "℃", None, ("D2", "코멘트 가열실온도값"), None, 1.0, 1),
        ("QUENCH", "소입조", "BATCH-01-ACF", "℃", "quench_oil_temp", ("D12", "코멘트 소입조온도"), "D5501", 1.0, 2),
        ("GEN", "발생기", "BATCH-01-ACF", "℃", None, ("D32", "코멘트 발생기온도값"), None, 1.0, 3),
        ("CARB", "침탄", "BATCH-01-ACF", "℃", "carb_temp", ("auto", "D2002"), None, 1.0, 4),
        ("DIFF", "확산", "BATCH-01-ACF", "℃", "diff_temp", ("auto", "D2002"), None, 1.0, 5),
        ("CP", "CP", "BATCH-01-ACF", "%C", "carb_cp", ("D3030", "코멘트 CP값 PV읽기 값"), None, 0.001, 6),
        ("TEMPER", "템퍼링", "BATCH-01-TF", "℃", "temper_temp", ("auto", "D3100"), None, 1.0, 7),
    ],
    "CONT-01": [
        ("HEAT", "가열존", "CONT-01-CCF", "℃", "heat_temp", ("auto", "D2300"), None, 1.0, 1),
        ("CARB", "침탄존", "CONT-01-CCF", "℃", "carb_temp", ("auto", "D2300"), None, 1.0, 2),
        ("DIFF", "확산존", "CONT-01-CCF", "℃", "diff_temp", ("auto", "D2300"), None, 1.0, 3),
        ("CP", "CP", "CONT-01-CCF", "%C", "carb_cp", ("auto", "D2300"), None, 0.001, 4),
        ("WASH", "세정조", "CONT-01-CM", "℃", "wash_temp", ("auto", "D2300"), None, 1.0, 5),
    ],
}


def _word(addr: str):
    """'D1004.0' → ('D', 1004) / 'R1171' → ('R', 1171) / 그 밖 None"""
    m = re.match(r"^([A-Z]{1,3})(\d+)(?:\.[0-9A-F])?$", str(addr or "").upper())
    return (m.group(1), int(m.group(2))) if m else None


def pattern_center(fac: str, col: str, unit: str):
    cfg = SCHEMAS[FAC_SCHEMA[fac]]
    vals = [float(p[col]) for p in make_patterns(cfg, random.Random(0)) if p.get(col) is not None]
    if not vals:
        return None
    m = mean(vals)
    return round(m, 2) if unit == "%C" else float(round(m))


def ladder_used(plc_codes) -> dict:
    """plc_code → {(접두, 번호)} — 래더 디바이스 코멘트·출력·조건 디바이스 (읽기 전용 SELECT)"""
    out = {c: set() for c in plc_codes}
    with dbq.engine.connect() as c:
        ids = {r[0]: r[1] for r in c.execute(text("SELECT id, plc_code FROM ez_bot_mes.bot_adm_plc"))}
        sqls = ["SELECT plc_id, device FROM ez_bot_mes.bot_adm_plc_device_comment",
                "SELECT plc_id, device FROM ez_bot_mes.bot_adm_plc_device_output",
                "SELECT o.plc_id, n.device FROM ez_bot_mes.bot_adm_plc_condition_node n "
                "JOIN ez_bot_mes.bot_adm_plc_device_output o ON o.id = n.output_id WHERE n.device IS NOT NULL"]
        for sql in sqls:
            for pid, dev in c.execute(text(sql)):
                code = ids.get(pid)
                w = _word(dev)
                if code in out and w:
                    out[code].add(w)
    return out


async def collector_used(equip_ids) -> dict:
    """equipId → {(접두, 번호)} — 수집기 태그 전부(비트 포함). 32/64비트 태그는 다음 워드까지."""
    out = {}
    for eq in equip_ids:
        data = await tp._call("GET", "/tags", {"equip": int(eq)})
        s = set()
        for t in data.get("tags") or []:
            w = _word(t.get("address"))
            if not w:
                continue
            s.add(w)
            dt = str(t.get("dataType") or "").upper()
            n = 2 if dt in WIDE32 else 4 if dt in WIDE64 else 1
            for k in range(1, n):
                s.add((w[0], w[1] + k))
        out[eq] = s
    return out


def pick_free(used: set, anchor: str, taken: set):
    """anchor 다음 주소부터 위로(최대 +300), 없으면 아래로 — 비어 있는 첫 D 주소"""
    pre, n0 = _word(anchor)
    for n in list(range(n0 + 1, n0 + 301)) + list(range(n0 - 1, max(n0 - 301, -1), -1)):
        w = (pre, n)
        if w not in used and w not in taken:
            taken.add(w)
            return f"{pre}{n}"
    return None


async def build_plan():
    facs = {f["facCode"]: f for f in await tp.facilities()}
    missing = [fc for fc in PLAN if fc not in facs]
    if missing:
        raise SystemExit(f"수집기에 설비가 없습니다: {missing}")
    plc_by_code = {p["code"]: p for f in facs.values() for p in f["plcs"]}
    current = (await tp.list_points(None, values=False))["points"]
    existing = {(p["facCode"], p["code"]): p for p in current}

    equip_ids = {plc_by_code[it[2]]["equipId"] for items in PLAN.values() for it in items}
    cused = await collector_used(sorted(equip_ids))
    lused = ladder_used([it[2] for items in PLAN.values() for it in items])
    taken = {}                              # equipId → 이번에 고른 주소 + 기존 온도 점 주소
    for p in current:
        for a in (p.get("pvAddress"), p.get("svAddress")):
            if a and _word(a):
                taken.setdefault(p["equipId"], set()).add(_word(a))

    rows = []
    for fac, items in PLAN.items():
        for code, name, plc_code, unit, pcol, pv, sv, scale, order in items:
            plc = plc_by_code.get(plc_code)
            if not plc:
                raise SystemExit(f"수집기에 PLC {plc_code} 가 없습니다.")
            eq = plc["equipId"]
            ex = existing.get((fac, code))
            center = pattern_center(fac, pcol, unit) if pcol else None
            rng = (round(center - TOL[unit], 3), round(center + TOL[unit], 3)) if center is not None else None
            row = dict(fac=fac, code=code, name=name, plc=plc_code, equipId=eq, unit=unit, scale=scale, order=order,
                       pcol=pcol, center=center, sim=rng, sv=sv, pv=None, why="", temp=False, action="", pointId=None,
                       warn=None)
            if ex:
                row["pointId"] = ex["pointId"]
                row["sv"] = ex.get("svAddress")
                row["scale"] = ex.get("scale")
                row["sim"] = (ex.get("simMin"), ex.get("simMax")) if ex.get("simMin") is not None else None
                if ex.get("pvAddress"):
                    row.update(pv=ex["pvAddress"], why="기존", action="유지")
                else:
                    row["action"] = "PV 지정"
                if center is not None and row["sim"] and not (row["sim"][0] <= center <= row["sim"][1]):
                    row["warn"] = f"패턴 평균 {center:g} 가 기존 샘플 범위 밖"
            else:
                row["action"] = "추가"
            if not row["pv"]:
                if pv and pv[0] != "auto":              # 코멘트로 확정한 주소 — 이미 수집 중이어도 된다
                    row.update(pv=pv[0], why=pv[1])
                    taken.setdefault(eq, set()).add(_word(pv[0]))
                elif pv:
                    used = cused.get(eq, set()) | lused.get(plc_code, set())
                    addr = pick_free(used, pv[1], taken.setdefault(eq, set()))
                    if not addr:
                        raise SystemExit(f"{fac} {code}: {pv[1]} 근처에 빈 주소가 없습니다.")
                    row.update(pv=addr, why=f"{pv[1]} 근처 빈 주소", temp=True)
            rows.append(row)
    return rows


def print_plan(rows):
    head = ["설비", "코드", "이름", "동작", "PLC", "PV", "근거", "SV", "배율", "샘플 범위", "패턴 평균"]
    data = []
    for r in rows:
        data.append([r["fac"], r["code"], r["name"], r["action"], r["plc"], r["pv"] or "-",
                     r["why"] + (" · " + TEMP_NOTE if r["temp"] else ""), r["sv"] or "- (패턴)",
                     f"{r['scale']:g}" if r["scale"] is not None else "-",
                     f"{r['sim'][0]:g}~{r['sim'][1]:g}" if r["sim"] else "-",
                     f"{r['center']:g} ({r['pcol']})" if r["center"] is not None else "-"])
    w = [max(len(str(x)) for x in col) for col in zip(head, *data)]
    line = lambda cells: " | ".join(str(c).ljust(w[i]) for i, c in enumerate(cells))  # noqa: E731
    print(line(head))
    print("-+-".join("-" * x for x in w))
    for d in data:
        print(line(d))
    warns = [r for r in rows if r["warn"]]
    for r in warns:
        print(f"  주의: {r['fac']} {r['code']} — {r['warn']} (기존 점은 바꾸지 않음. 필요하면 온도 주소 관리 화면에서 범위 수정)")
    n_add = sum(1 for r in rows if r["action"] == "추가")
    n_pv = sum(1 for r in rows if r["action"] == "PV 지정")
    print(f"\n추가 {n_add}건, PV 지정 {n_pv}건, 유지 {len(rows) - n_add - n_pv}건")


async def apply(rows):
    ok = fail = 0
    for r in rows:
        if r["action"] == "유지":
            continue
        desc = (f"{TEMP_NOTE} ({r['why']})" if r["temp"] else f"PV = {r['pv']} ({r['why']})")
        if r["action"] == "PV 지정":
            body = {"pointId": r["pointId"], "pvAddress": r["pv"], "description": desc}
        else:
            body = {"facCode": r["fac"], "code": r["code"], "name": r["name"], "plcCode": r["plc"],
                    "pvAddress": r["pv"], "svAddress": r["sv"], "dataType": "INT16", "scale": r["scale"],
                    "unitLabel": r["unit"], "sortOrder": r["order"], "enabled": True, "description": desc}
            if r["sim"]:
                body.update(simMin=r["sim"][0], simMax=r["sim"][1])
        try:
            res = await tp.save_point(body, WHO)
            tags = ", ".join(f"{t.get('role')} {t.get('address')} {t.get('action')}" for t in res.get("tags") or [])
            print(f"  OK   {r['fac']} {r['code']} {r['action']} — {tags or '-'} {res.get('note') or ''}")
            ok += 1
        except tp.TempPointError as e:
            print(f"  FAIL {r['fac']} {r['code']} {r['action']} — {e.message}")
            fail += 1
    print(f"\n반영 {ok}건, 실패 {fail}건")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="수집기에 POST (없으면 계획표만)")
    a = ap.parse_args()
    rows = asyncio.run(build_plan())
    print_plan(rows)
    if not a.apply:
        print("\n(dry-run — 반영하려면 --apply)")
        return
    asyncio.run(apply(rows))


if __name__ == "__main__":
    main()
