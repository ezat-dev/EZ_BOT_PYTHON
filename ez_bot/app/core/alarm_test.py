"""
alarm_test.py
=============
PLC관리 › 알람 관리 › 알람테스트 · 기타설정(범위 ↔ 온도 주소) (2026-12-07)

  패턴알람  생산 중 LOT(bot_prc_work: 시작 있음·종료 없음) → 제품·패턴 → 기준 범위(bot_mst_pattern_range + 패턴 줄 값)
            + 짝지은 수집기 온도 주소(temp_point)의 실시간 현재값(PV)·설정값(SV)·시뮬레이터 변경 상태
            조작: 시뮬레이터로 PV 주소 값을 바꾸고(app/core/sim_control.py) [지금 판정] → 온도·CP·속도 알림
  설비알람  시뮬레이터 알람 비트 ON/OFF (설비의 수집기 ALARM 태그만, 시뮬레이터 PLC 만)
  경도알람  예시 MES 스키마(BATCH-01 ez_bot_batch · MESH-01 ez_bot_mesh · CONT-01 ez_bot_cm)의 진행 중 LOT 과 제품 경도 기준,
            저장은 기준데이터관리와 같은 함수(app/core/base_data.insert_hardness) — 검사 종류 '공정순회'
  짝짓기    bot_mst_pattern_range.point_code ↔ 수집기 temp_point.code (DDL: ez_bot_web/docs/sql/bot_mst_pattern_range_point.sql)
            이름으로 자동 채우기(suggest_point_codes) — 미리 보기 후 저장

⚠️ 시뮬레이터 값만 바꾼다. 실제 PLC 에는 아무것도 쓰지 않는다.
  기준 변경(range_save, 2026-12-08): 생산 중 패턴의 하한·상한을 원본 MES 표(매핑) + bot_mst_pattern 에 같이 쓴다.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime

SCHEMA = "ez_bot_mes"
CODE_RE = re.compile(r"^[A-Za-z0-9_\-]{1,20}$")

# 이름이 달라 자동으로 못 맞추는 짝 (범위 항목 → 수집기 온도 주소 코드 후보 / 이름 후보)
CODE_ALIAS = {
    "침탄": ["CARB"], "침탄존": ["CARB"], "확산": ["DIFF"], "확산존": ["DIFF"], "소입유조": ["QUENCH"], "유조": ["QUENCH"],
    "템퍼링": ["TEMPER"], "가열존": ["HEAT"], "가열실": ["HEAT"], "세정조": ["WASH"], "벨트속도": ["BELT"], "CP": ["CP"],
}
NAME_ALIAS = {"소입유조": ["소입조"], "유조": ["소입조"]}


def _norm(s):
    return re.sub(r"\s+", "", str(s or "")).upper()


# =============================================
# 순수 함수 (test_alarm_test.py)
# =============================================
def suggest_point_codes(ranges, points):
    """범위 항목 [{item, point_code?}] + 설비 온도 주소 [{code, name}] → {항목: (코드, 이유)} (못 찾으면 넣지 않음)
       순서: 이름이 같음 → 코드 별칭(침탄→CARB …) → 이름 별칭(소입유조→소입조) → 한쪽 이름이 다른 쪽에 들어 있음(하나뿐일 때)"""
    by_name, by_code = {}, {}
    for p in points or []:
        code = str(p.get("code") or "").upper()
        if not code:
            continue
        by_code[code] = p
        by_name.setdefault(_norm(p.get("name")), code)
    out = {}
    for r in ranges or []:
        item = str(r.get("item") or "")
        n = _norm(item)
        if not n:
            continue
        if n in by_name:
            out[item] = (by_name[n], "이름 같음")
            continue
        if n in by_code:
            out[item] = (n, "코드 같음")
            continue
        hit = next((c for c in CODE_ALIAS.get(item.replace(" ", ""), []) if c in by_code), None)
        if hit:
            out[item] = (hit, "별칭")
            continue
        hit = next((by_name[_norm(a)] for a in NAME_ALIAS.get(item.replace(" ", ""), []) if _norm(a) in by_name), None)
        if hit:
            out[item] = (hit, "별칭")
            continue
        cands = sorted({c for nm, c in by_name.items() if nm and (nm in n or n in nm)})
        if len(cands) == 1:
            out[item] = (cands[0], "이름 일부")
    return out


def judge(value, lo, hi):
    """→ 'low' | 'high' | 'in' | None(값 없음)"""
    if value is None:
        return None
    if lo is not None and value < lo:
        return "low"
    if hi is not None and value > hi:
        return "high"
    return "in"


# =============================================
# DB
# =============================================
def _query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _execute(sql, params=None):
    from sqlalchemy import text
    from app.core.db_query import engine
    with engine.begin() as c:
        return c.execute(text(sql), params or {}).rowcount


def point_column_ready(query=None):
    from app.core import notice as nt
    return nt.has_point_column(query)


async def _points(fac_code, values=True):
    """설비의 수집기 온도 주소 → (points, 오류 문구|None)"""
    from app.core import temp_points as tp
    try:
        d = await tp.list_points(fac_code, None, values)
        return [p for p in d.get("points") or [] if p.get("facCode") == fac_code], None
    except tp.TempPointError as e:
        return [], e.message
    except Exception as e:  # noqa: BLE001
        return [], f"수집기 온도 주소를 읽지 못함 ({type(e).__name__})"


def _point_out(p):
    if not p:
        return None
    return {k: p.get(k) for k in ("pointId", "code", "name", "equipId", "plcName", "pvAddress", "svAddress", "scale",
                                  "unitLabel", "simMin", "simMax", "enabled", "pv", "sv",
                                  "kind", "svMin", "svMax")}         # 2026-12-07 설정값 쓰기 버튼용 (허용 범위)


# =============================================
# 패턴알람
# =============================================
async def pattern_overview(fac_code):
    """→ {facCode, prod, ptrnFound, columnReady, simConfigured, items:[…], points:[…], errors:[…], now}"""
    from app.core import notice as nt
    from app.core import sim_control as sc
    fac_code = str(fac_code or "").strip()
    if not fac_code:
        raise ValueError("설비를 골라 주세요.")
    errors = []
    prod = await asyncio.to_thread(nt.production_now, fac_code)
    ranges = await asyncio.to_thread(nt.range_rows, fac_code)
    specs = await asyncio.to_thread(nt.range_specs, fac_code, prod.get("ptrn_code")) if prod else []
    ptrn_found = bool(specs)
    if not prod:
        errors.append("생산 중인 작업(시작 있음·종료 없음)이 없어 기준 범위를 정할 수 없습니다.")
    elif not specs and ranges:
        errors.append(f"패턴 {prod.get('ptrn_code') or '(없음)'} 을(를) bot_mst_pattern 에서 찾지 못했습니다.")
    if not ranges:
        errors.append("이 설비의 기준 범위 항목(bot_mst_pattern_range)이 없습니다.")
    by_item = {s["item"]: s for s in specs}
    points, perr = await _points(fac_code, True)
    if perr:
        errors.append(perr)
    by_code = {str(p.get("code") or "").upper(): p for p in points}
    sug = suggest_point_codes(ranges, points)

    def code_of(r):
        """저장된 짝, 없으면 이름으로 찾은 후보 (후보는 판정에 쓰이지 않는다 — 화면에 '저장 안 됨')"""
        saved = str(r.get("point_code") or "").upper() or None
        return saved or (sug.get(str(r.get("item"))) or (None,))[0], bool(saved)

    sim_ok = (await sc.configured())
    sim_ids = set()
    if sim_ok:
        try:
            sim_ids = await sc.sim_equips()
        except sc.SimError as e:
            errors.append(str(e))
    # 짝지은 PV 주소의 시뮬레이터 변경 상태
    want = {}
    for r in ranges:
        p = by_code.get(code_of(r)[0] or "")
        if p and p.get("pvAddress") and p.get("equipId") in sim_ids:
            want.setdefault(int(p["equipId"]), set()).add(str(p["pvAddress"]).upper())
    ovs = {}
    for equip, addrs in want.items():
        try:
            for a, o in (await sc.overrides(equip, addrs)).items():
                ovs[(equip, a)] = o
        except Exception as e:  # noqa: BLE001
            errors.append(f"시뮬레이터 변경 상태를 읽지 못함 (PLC {equip}): {e}")

    items = []
    for r in sorted(ranges, key=lambda x: (x.get("sort_order") or 0, str(x.get("item")))):
        item = str(r.get("item") or "")
        s = by_item.get(item) or {}
        code, saved = code_of(r)
        p = by_code.get(code) if code else None
        pv = (p or {}).get("pv") or {}
        cur = pv.get("value") if pv.get("quality") in (None, 0) else None
        try:
            cur = None if cur is None else float(cur)
        except (TypeError, ValueError):
            cur = None
        equip = (p or {}).get("equipId")
        ov = ovs.get((int(equip), str((p or {}).get("pvAddress") or "").upper())) if equip is not None else None
        series = nt.live_series(fac_code, item)
        items.append({
            "item": item, "category": str(r.get("category") or "TEMP").upper(), "useYn": r.get("use_yn") or "Y",
            "tempCol": r.get("temp_col"), "loCol": r.get("lo_col"), "hiCol": r.get("hi_col"),
            "lo": s.get("lo"), "hi": s.get("hi"), "unit": s.get("unit") or (p or {}).get("unitLabel") or "",
            "active": bool(s.get("active")), "pointCode": code, "pointSaved": saved, "point": _point_out(p),
            "pointMissing": bool(code and not p),
            "current": cur, "setValue": ((p or {}).get("sv") or {}).get("value"),
            "judge": judge(cur, s.get("lo"), s.get("hi")),
            "simulator": bool(equip is not None and int(equip) in sim_ids),
            "override": ov,
            "series": [[t.isoformat(timespec="seconds"), v] for t, v in series],
        })
    prod_out = None
    if prod:
        prod_out = {"lotNo": prod.get("lot_no"), "prodCode": prod.get("prod_code"), "prodName": prod.get("prod_name"),
                    "ptrnCode": prod.get("ptrn_code"),
                    "workStrt": prod["work_strt"].isoformat(timespec="seconds") if isinstance(prod.get("work_strt"), datetime)
                    else prod.get("work_strt")}
    return {"facCode": fac_code, "prod": prod_out, "ptrnFound": ptrn_found,
            "columnReady": await asyncio.to_thread(point_column_ready), "simConfigured": sim_ok,
            "items": items, "points": [_point_out(p) for p in points], "errors": errors, "demo": demo_state(fac_code),
            "now": datetime.now().isoformat(timespec="seconds")}


async def _paired_point(fac_code, point_code):
    points, err = await _points(fac_code, False)
    if err:
        raise ValueError(err)
    code = str(point_code or "").strip().upper()
    p = next((x for x in points if str(x.get("code") or "").upper() == code), None)
    if not p:
        raise ValueError(f"설비 {fac_code} 에 온도 주소 {code or '(없음)'} 가 없습니다.")
    if not p.get("pvAddress"):
        raise ValueError(f"{p.get('name') or code}: 현재값(PV) 주소가 지정되지 않았습니다. 온도 주소 관리에서 넣어 주세요.")
    return p


async def sim_point(fac_code, point_code, action, target=None, rate=0):
    """패턴알람 조작 — 짝지은 온도 주소의 PV 주소 값을 시뮬레이터로 바꾸거나(action=value) 원래대로(release)"""
    from app.core import sim_control as sc
    p = await _paired_point(fac_code, point_code)
    equip = int(p["equipId"])
    try:
        if equip not in await sc.sim_equips():
            raise ValueError(f"{p.get('plcName') or equip} 은(는) 시뮬레이터 PLC 가 아니라 값을 바꿀 수 없습니다.")
        if action == "release":
            r = await sc.release(equip, p["pvAddress"])
            from app.core import notice as nt
            if nt.demo_items(fac_code):         # 시연 중이던 항목이면 완료까지 빠르게 보기
                for item in await asyncio.to_thread(_items_of_point, fac_code, point_code):
                    nt.demo_release(fac_code, item)
        elif action == "value":
            r = await sc.set_value(equip, p["pvAddress"], target, rate, p.get("scale") or 1.0)
        else:
            raise ValueError("action 은 value 또는 release 입니다.")
    except sc.SimError as e:
        raise ValueError(str(e))
    return {"point": {"code": p.get("code"), "name": p.get("name"), "equipId": equip, "pvAddress": p.get("pvAddress"),
                      "scale": p.get("scale")}, **r}


def _items_of_point(fac_code, point_code):
    from app.core import notice as nt
    code = str(point_code or "").strip().upper()
    return {str(r.get("item")) for r in nt.range_rows(fac_code) if str(r.get("point_code") or "").upper() == code}


DEMO_STEP = {"TEMP": 5.0, "CP": 0.02, "SPEED": 3.0}     # 기준 밖으로 벗어나는 정도 (화면 [하한]/[상한] 과 같다)


async def sim_demo(fac_code, item, side):
    """[테스트] 열 [미달]/[초과] (2026-12-08 시연용) — 지금 값에서 기준 밖(하한-STEP / 상한+STEP)까지
       notice.DEMO_RAMP_SEC 동안 고르게 옮기고, 그 항목을 빠른 판정(10초)으로 둔다 → 예상 → 발생"""
    from app.core import notice as nt
    from app.core import sim_control as sc
    if side not in ("low", "high"):
        raise ValueError("미달(low) 또는 초과(high)를 골라 주세요.")
    ov = await pattern_overview(fac_code)
    r = next((x for x in ov["items"] if x["item"] == str(item)), None)
    if not r:
        raise ValueError(f"{item}: 기준 범위 항목이 없습니다.")
    if not r.get("active"):
        raise ValueError(f"{item}: 이 패턴에서는 비교하지 않는 항목입니다.")
    if not r.get("pointCode") or not r.get("pointSaved"):
        raise ValueError(f"{item}: 온도 주소 짝이 저장되지 않아 실시간 판정을 하지 않습니다. 기타설정에서 저장해 주세요.")
    if not r.get("simulator"):
        raise ValueError(f"{item}: 시뮬레이터 PLC 가 아니라 값을 바꿀 수 없습니다.")
    lo, hi, cur = r.get("lo"), r.get("hi"), r.get("current")
    bound = lo if side == "low" else hi
    if bound is None:
        raise ValueError(f"{item}: {'하한' if side == 'low' else '상한'}이 없습니다.")
    if cur is None:
        raise ValueError(f"{item}: 지금 값을 읽지 못했습니다. 잠시 뒤 다시 눌러 주세요.")
    if (side == "low" and cur <= lo) or (side == "high" and cur >= hi):
        raise ValueError(f"{item}: 지금 값({cur:g})이 이미 기준 밖입니다. [원래대로]를 누르고 기준 안으로 돌아온 뒤 해 주세요.")
    step = DEMO_STEP.get(r.get("category"), 5.0)
    target = bound - step if side == "low" else bound + step
    rate = abs(target - cur) / (nt.DEMO_RAMP_SEC / 60.0)
    res = await sim_point(fac_code, r["pointCode"], "value", target, rate)
    nt.demo_start(fac_code, r["item"], side)
    reach = nt.DEMO_RAMP_SEC * abs(bound - cur) / abs(target - cur)
    return {**res, "item": r["item"], "side": side, "target": target, "ratePerMin": rate,
            "rampSec": nt.DEMO_RAMP_SEC, "reachSec": round(reach), "loopSec": nt.DEMO_LOOP_SEC}


def demo_state(fac_code):
    from app.core import notice as nt
    return {item: side for (_f, item), side in nt.demo_items(fac_code).items()}


def _bound(v, label):
    if v is None or str(v).strip() == "":
        return None
    try:
        f = float(str(v).strip())
    except ValueError:
        raise ValueError(f"{label}: 숫자를 넣어 주세요.")
    if f != f or abs(f) > 1e9:
        raise ValueError(f"{label}: 값이 올바르지 않습니다.")
    return f


def _plain(f):
    """920.0 → '920', 0.35 → '0.35' (부동소수 찌꺼기 없이)"""
    t = f"{round(f, 6):.6f}".rstrip("0").rstrip(".")
    return "0" if t in ("", "-0") else t


def range_save(fac_code, item, lo, hi, user=None, query=None, execute=None):
    """패턴알람 기준(하한·상한) 바꾸기 (2026-12-08 사용자 요청)
       생산 중 패턴 한 줄의 그 항목 하한·상한 칸을 고친다.
       ① 원본: 매핑(bot_adm_mapping, tgt_table=bot_mst_pattern)이 가리키는 MES 표(예시 MES mesh_mst_pattern 등) — 기준데이터관리와 같은 함수
       ② 판정용: ez_bot_mes.bot_mst_pattern 같은 칸 — 다음 동기화를 기다리지 않고 바로 판정에 쓰이게
       화면 값은 배율(bot_mst_pattern_comment.scale_factor) 적용 후라 저장할 때 나눈다.
       → {item, ptrnCode, lo, hi, before:{lo, hi}, source}"""
    from app.core import base_data as bd
    from app.core import notice as nt
    q = query or _query
    ex = execute or _execute
    fac_code, item = str(fac_code or "").strip(), str(item or "").strip()
    if not fac_code or not item:
        raise ValueError("설비와 항목을 골라 주세요.")
    prod = nt.production_now(fac_code, query=q)
    ptrn = (prod or {}).get("ptrn_code")
    if not ptrn:
        raise ValueError("생산 중인 작업의 패턴이 없어 기준을 바꿀 수 없습니다.")
    rr = next((r for r in nt.range_rows(fac_code, query=q) if str(r.get("item") or "") == item), None)
    if not rr:
        raise ValueError(f"기준 범위 항목 '{item}' 이(가) 없습니다.")
    cols = {"lo": str(rr.get("lo_col") or ""), "hi": str(rr.get("hi_col") or "")}
    vals = {"lo": _bound(lo, "하한"), "hi": _bound(hi, "상한")}
    want = {k: v for k, v in vals.items() if v is not None}
    for k in list(want):
        if not nt._COL_PTRN.match(cols[k]):
            raise ValueError(f"'{item}' 에 {'하한' if k == 'lo' else '상한'} 칸이 지정되지 않았습니다.")
    if not want:
        raise ValueError("하한이나 상한을 넣어 주세요.")
    spec = next((s for s in nt.range_specs(fac_code, ptrn, query=q) if s["item"] == item), {})
    before = {"lo": spec.get("lo"), "hi": spec.get("hi")}
    new_lo = want.get("lo", before["lo"])
    new_hi = want.get("hi", before["hi"])
    if new_lo is not None and new_hi is not None and new_lo > new_hi:
        raise ValueError("하한이 상한보다 큽니다.")
    scales = {str(r["col_name"]): nt._num(r.get("scale_factor")) or 1.0 for r in q(
        f"SELECT col_name, scale_factor FROM {SCHEMA}.bot_mst_pattern_comment WHERE fac_code = :f AND use_yn = 'Y'",
        {"f": fac_code})}
    stored = {cols[k]: _plain(v / scales.get(cols[k], 1.0)) for k, v in want.items()}

    # ① 원본 MES 표 (매핑이 있고 기준데이터관리가 다루는 스키마일 때)
    maps = q(f"""SELECT src_db, src_table, src_column, tgt_column FROM {SCHEMA}.bot_adm_mapping
                 WHERE fac_code = :f AND tgt_table = 'bot_mst_pattern' AND use_yn = 'Y'""", {"f": fac_code})
    by_tgt = {str(m["tgt_column"]): m for m in maps}
    source = None
    key = by_tgt.get("ptrn_code")
    src = [by_tgt.get(c) for c in stored]
    if key and all(src) and len({(m["src_db"], m["src_table"]) for m in src + [key]}) == 1 and key["src_db"] in bd.SCHEMAS:
        sdb, stb = key["src_db"], key["src_table"]
        pks = [c["name"] for c in bd.get_columns(sdb, stb) if c.get("pk")]
        if pks != [key["src_column"]]:
            raise ValueError(f"원본 표 {sdb}.{stb} 의 기본키가 패턴 코드 하나가 아니라 바꾸지 않았습니다.")
        try:
            r = bd.update_row(sdb, stb, {pks[0]: ptrn}, {by_tgt[c]["src_column"]: v for c, v in stored.items()}, user)
        except bd.BaseDataError as e:
            raise ValueError(str(e))
        if not r.get("affected"):
            raise ValueError(f"원본 표 {sdb}.{stb} 에 패턴 {ptrn} 이(가) 없습니다.")
        source = f"{sdb}.{stb}"

    # ② 판정용 bot_mst_pattern (칸 이름은 정규식으로 확인된 것만)
    sets = ", ".join(f"{c} = :{c}" for c in stored)
    n = ex(f"UPDATE {SCHEMA}.bot_mst_pattern SET {sets} WHERE fac_code = :f AND ptrn_code = :p",
           {**stored, "f": fac_code, "p": ptrn})
    if not n and not source:
        raise ValueError(f"패턴 {ptrn} 을(를) bot_mst_pattern 에서 찾지 못했습니다.")
    print(f"[ALARM_TEST] 기준 변경 {fac_code} {ptrn} {item} {before} → lo={new_lo} hi={new_hi} "
          f"src={source or '-'} user={user or '-'}")
    return {"item": item, "ptrnCode": ptrn, "lo": new_lo, "hi": new_hi, "before": before, "source": source}


# =============================================
# 설비알람 — 시뮬레이터 알람 비트
# =============================================
async def sim_alarm(fac_code, plc_code, device, mode):
    """mode on | off | release — 설비의 수집기 ALARM 태그이고 시뮬레이터 PLC 일 때만"""
    from app.core import alarm_plan as apn
    from app.core import sim_control as sc
    fac_code, plc_code = str(fac_code or "").strip(), str(plc_code or "").strip()
    device = str(device or "").strip().upper()
    if not (fac_code and plc_code and device):
        raise ValueError("설비·PLC·주소를 골라 주세요.")
    d = await apn.facility_alarms(fac_code)
    plc = next((p for p in d.get("plcs") or [] if p.get("plcCode") == plc_code), None)
    if not plc:
        raise ValueError(f"설비 {fac_code} 에 PLC {plc_code} 가 없습니다.")
    if not any(a.get("plcCode") == plc_code and a.get("device") == device for a in d.get("items") or []):
        raise ValueError(f"{device} 는 {plc_code} 의 수집기 알람(ALARM) 태그가 아닙니다.")
    if plc.get("equipId") is None or not plc.get("simulator"):
        raise ValueError(f"{plc.get('plcName') or plc_code} 은(는) 시뮬레이터 PLC 가 아니라 신호를 바꿀 수 없습니다.")
    try:
        if mode == "release":
            r = await sc.release(plc["equipId"], device)
        elif mode in ("on", "off"):
            r = await sc.set_bit(plc["equipId"], device, mode == "on")
        else:
            raise ValueError("mode 는 on / off / release 입니다.")
    except sc.SimError as e:
        raise ValueError(str(e))
    return {"plcCode": plc_code, "device": device, "equipId": plc["equipId"], "mode": mode, **r}


async def sim_alarm_state(fac_code, plc_code, device):
    """고른 알람 비트의 시뮬레이터 변경 상태 → {simulator, equipId, override}"""
    from app.core import alarm_plan as apn
    from app.core import sim_control as sc
    d = await apn.facility_alarms(str(fac_code))
    plc = next((p for p in d.get("plcs") or [] if p.get("plcCode") == plc_code), None)
    if not plc or plc.get("equipId") is None:
        return {"simulator": False, "equipId": None, "override": None}
    ov = None
    if plc.get("simulator") and device:
        try:
            ov = (await sc.overrides(plc["equipId"], [device])).get(str(device).upper())
        except Exception:  # noqa: BLE001
            ov = None
    return {"simulator": bool(plc.get("simulator")), "equipId": plc["equipId"], "override": ov}


# =============================================
# 경도알람
# =============================================
def hardness_schema(fac_code):
    from app.core.base_data import HARD_FAC
    inv = {v: k for k, v in HARD_FAC.items()}
    s = inv.get(str(fac_code or "").strip())
    if not s:
        raise ValueError(f"설비 {fac_code} 는 예시 MES 경도 표가 없습니다 (BATCH-01 · MESH-01 · CONT-01 만).")
    return s


def _running_lot(lots):
    return next((x for x in lots or [] if not x.get("endDt")), None)


def hardness_overview(fac_code):
    """→ {facCode, schema, running(진행 중 LOT + 기준), work(ez_bot_mes 생산 중 작업), inspTypes, recent(bot_prc_spc 최근), setting}"""
    from app.core import banner as bn
    from app.core import base_data as bd
    from app.core import notice as nt
    schema = hardness_schema(fac_code)
    d = bd.hardness_lots(schema, limit=30)
    run = _running_lot(d.get("lots"))
    work = nt.production_now(fac_code)
    settings = bn.load_settings()
    hs = settings.get("HARDNESS") or {}
    recent, rerr = [], None
    try:
        if bn.hardness_columns_ok(hs.get("options") or {}):
            recent = [{"lot": r.get("lot"), "value": r.get("value"), "min": r.get("min"), "max": r.get("max"),
                       "at": r["at"].isoformat(timespec="seconds") if isinstance(r.get("at"), datetime) else r.get("at")}
                      for r in bn.load_hardness_rows(fac_code, hs["options"], limit=5)]
    except Exception as e:  # noqa: BLE001
        rerr = str(e)
    return {
        "facCode": fac_code, "schema": schema, "running": run, "now": d.get("now"),
        "work": {"lotNo": work.get("lot_no"), "prodCode": work.get("prod_code"), "prodName": work.get("prod_name"),
                 "ptrnCode": work.get("ptrn_code")} if work else None,
        "inspTypes": d.get("inspTypes") or [],
        "recent": recent, "recentError": rerr,
        "setting": {"enabled": bool(hs.get("enabled")), "applies": bool(bn.applies_to(hs, fac_code)) if hs else False,
                    **{k: {**bn.HARDNESS_DEFAULT, **(hs.get("options") or {})}.get(k)
                       for k in ("recentHours", "watchN", "watchM", "bandPct")}},
    }


TEST_MEMO = "알람 테스트"      # 테스트로 넣은 경도 줄 표시 (ng_reason 앞머리) — [원래대로]가 이것만 지운다


def hardness_save(fac_code, body, user=None):
    """진행 중 LOT 에 '공정순회' 경도 한 줄 (기준데이터관리 경도 입력과 같은 함수) → {inspNo, judge, surfAvg, …, schema}
       2026-12-08 패턴알람처럼 (사용자 요청):
         body.series = [표면경도 평균, …] → 그 값들로 여러 줄을 차례로 (테스트 [미달]/[초과]의 '예상' 단계)
         body.action = 'restore' → 테스트로 넣은 줄(메모 '알람 테스트…')을 예시 MES·bot_prc_spc 에서 지우고 지금 판정"""
    from app.core import base_data as bd
    b = body or {}
    if b.get("action") == "restore":
        return hardness_restore(fac_code, user)
    if isinstance(b.get("series"), list) and b["series"]:
        out = None
        nos = []
        for v in b["series"][:10]:
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ValueError("표면경도 값이 숫자가 아닙니다.")
            one = {**b, "series": None, "surf1": round(v - 0.1, 1), "surf2": round(v, 1), "surf3": round(v + 0.1, 1)}
            out = hardness_save(fac_code, one, user)
            nos.append(out.get("inspNo"))
        return {**out, "inspNos": nos, "count": len(nos)}
    schema = hardness_schema(fac_code)
    run = _running_lot(bd.hardness_lots(schema, limit=30).get("lots"))
    if not run:
        raise ValueError("진행 중인 LOT(시작했고 끝나지 않음)이 없습니다.")
    if b.get("woNo") and str(b["woNo"]) != str(run["woNo"]):
        raise ValueError("진행 중 LOT 이 바뀌었습니다. 다시 읽어 주세요.")
    req = {"woNo": run["woNo"], "lotNo": run["lotNo"], "inspType": "공정순회",
           "surf1": b.get("surf1"), "surf2": b.get("surf2"), "surf3": b.get("surf3"),
           "core": b.get("core"), "ecd": b.get("ecd"),
           "memo": (str(b.get("memo") or "").strip() or TEST_MEMO)[:200]}
    try:
        r = bd.insert_hardness(schema, req, user)
    except bd.BaseDataError as e:
        raise ValueError(str(e))
    return {**(r or {}), "schema": schema, "woNo": run["woNo"], "lotNo": run["lotNo"]}


def hardness_restore(fac_code, user=None):
    """[원래대로] — 테스트로 넣은 경도 줄(최근 2일, 메모가 '알람 테스트'로 시작)을 예시 MES 와 bot_prc_spc 에서 지운다.
       경도 '발생'은 최근 24시간 안에 기준 밖 값이 있으면 이어지므로, 테스트 값을 지워야 바로 정상으로 돌아온다."""
    from sqlalchemy import bindparam, text
    from app.core import base_data as bd
    schema = hardness_schema(fac_code)
    like = TEST_MEMO + "%"
    from app.core import mes_tables as mt
    H = mt.name(schema, "tb_hardness_inspect")
    with bd._engine(schema).begin() as c:
        nos = [r[0] for r in c.execute(text(
            f"SELECT insp_no FROM {H} WHERE ng_reason LIKE :m AND insp_dt >= NOW() - INTERVAL 2 DAY"),
            {"m": like})]
        if nos:
            c.execute(text(f"DELETE FROM {H} WHERE insp_no IN :n").bindparams(
                bindparam("n", expanding=True)), {"n": nos})
    spc = 0
    if nos:
        from app.core.db_query import engine
        with engine.begin() as c:
            spc = c.execute(text(f"DELETE FROM {SCHEMA}.bot_prc_spc WHERE fac_code = :f AND spc_code IN :n").bindparams(
                bindparam("n", expanding=True)), {"f": str(fac_code), "n": nos}).rowcount
    print(f"[ALARM_TEST] 경도 원래대로 {fac_code} {schema} 예시MES {len(nos)}줄 · bot_prc_spc {spc}줄 user={user or '-'}")
    return {"schema": schema, "restored": len(nos), "spcDeleted": spc, "inspNos": nos}


# =============================================
# 범위 ↔ 온도 주소 짝짓기
# =============================================
async def pairing(fac_code):
    """→ {columnReady, items:[{item, category, pointCode, suggest, reason}], points:[…], errors}"""
    from app.core import notice as nt
    fac_code = str(fac_code or "").strip()
    if not fac_code:
        raise ValueError("설비를 골라 주세요.")
    ranges = await asyncio.to_thread(nt.range_rows, fac_code)
    points, err = await _points(fac_code, True)
    sug = suggest_point_codes(ranges, points)
    items = [{"item": r.get("item"), "category": r.get("category"), "tempCol": r.get("temp_col"),
              "useYn": r.get("use_yn") or "Y",
              "pointCode": (str(r.get("point_code") or "").upper() or None),
              "suggest": (sug.get(str(r.get("item"))) or (None, None))[0],
              "reason": (sug.get(str(r.get("item"))) or (None, None))[1]}
             for r in sorted(ranges, key=lambda x: (x.get("sort_order") or 0, str(x.get("item"))))]
    return {"facCode": fac_code, "columnReady": await asyncio.to_thread(point_column_ready), "items": items,
            "points": [_point_out(p) for p in points], "errors": [err] if err else []}


def _save_rows(fac_code, rows, user, execute=None):
    ex = execute or _execute
    n = 0
    for item, code in rows:
        n += ex(f"""UPDATE {SCHEMA}.bot_mst_pattern_range SET point_code = :c, updated_by = :u
                    WHERE fac_code = :f AND item = :i""",
                {"c": code, "u": (str(user or "") or "알람 관리")[:50], "f": fac_code, "i": item})
    return n


async def save_pairing(fac_code, items, user=None):
    """items [{item, pointCode(빈 값 = 짝 없음)}] → {updated}"""
    fac_code = str(fac_code or "").strip()
    if not fac_code:
        raise ValueError("설비를 골라 주세요.")
    if not await asyncio.to_thread(point_column_ready):
        raise ValueError("point_code 칸이 아직 없습니다. ez_bot_web/docs/sql/bot_mst_pattern_range_point.sql 을 먼저 적용하세요.")
    from app.core import notice as nt
    known_items = {str(r.get("item")) for r in await asyncio.to_thread(nt.range_rows, fac_code)}
    points, err = await _points(fac_code, False)
    if err:
        raise ValueError(err)
    codes = {str(p.get("code") or "").upper() for p in points}
    rows = []
    for it in items or []:
        item = str((it or {}).get("item") or "")
        if item not in known_items:
            raise ValueError(f"없는 항목입니다: {item}")
        code = str((it or {}).get("pointCode") or "").strip().upper() or None
        if code and (not CODE_RE.fullmatch(code) or code not in codes):
            raise ValueError(f"{item}: 설비 {fac_code} 에 온도 주소 {code} 가 없습니다.")
        rows.append((item, code))
    n = await asyncio.to_thread(_save_rows, fac_code, rows, user)
    return {"updated": n}


async def auto_pairing(fac_code, apply=False, overwrite=False, user=None):
    """이름으로 자동 짝짓기 — apply=False 면 미리 보기만. overwrite=False 면 비어 있는 항목만 채운다.
       → {changes:[{item, from, to, reason}], applied, updated}"""
    d = await pairing(fac_code)
    changes = []
    for it in d["items"]:
        if not it["suggest"] or it["suggest"] == it["pointCode"]:
            continue
        if it["pointCode"] and not overwrite:
            continue
        changes.append({"item": it["item"], "from": it["pointCode"], "to": it["suggest"], "reason": it["reason"]})
    updated = 0
    if apply and changes:
        r = await save_pairing(fac_code, [{"item": c["item"], "pointCode": c["to"]} for c in changes], user)
        updated = r["updated"]
    return {"facCode": d["facCode"], "columnReady": d["columnReady"], "changes": changes, "applied": bool(apply),
            "updated": updated, "errors": d["errors"]}
