"""
ai_param_features.py — 부스팅 문제 발생 예측: 설비 파라미터별 지표 (2026-12-31, 사용자 승인 "추천대로")

  예전: 대상(온도 존 1개)을 고르고, 지표는 "그 대상의 편차 평균"처럼 대상에 붙는 공통 지표였다.
  지금: 대상 칸이 없다. 지표가 파라미터별로 있고(예: "BCF 로 내온도 · 편차 평균", "BCF CP · 편차 변동폭"),
        체크한 지표가 속한 설비가 모델의 대상 설비가 된다(target_id = 설비 코드, 예 "BATCH-01").
  · 파라미터 = 수집기 설비 파라미터 중 현재값·설정값 주소가 모두 있는 온도·CP·속도(주소를 코드에 적지 않는다).
  · 지표 코드 = "틀@설비:파라미터"(예 DEV_MEAN@BATCH-01:HEAT), 알람 지표 = "틀@설비"(예 ALARM_7D@BATCH-01).
    틀(DEV_MEAN 등)의 이름·설명·추천은 지표 정의(bot_ai_feature_master) 그대로 — 지표 정의 화면에서 관리.
  · 서로 다른 설비의 지표는 한 모델에 섞을 수 없다(정답 = 그 설비의 문제 기록).
  · 정지 시간: 고른 파라미터 중 하나라도 그 시간 현재값·설정값이 0 이면 정지(학습·판정에서 뺌, 기존 규칙과 같음).
  · 비교 상태: 고른 파라미터 설정값이 모두 STATE_DELTA 안이면 유지, 아니면 가장 크게 바뀐 파라미터 방향(승온/강온).
  · 격리·랜덤은 아직 예전 방식(온도 존 대상)을 쓴다 — 부스팅 확인 뒤 옮긴다.
⚠️ 수집기 읽기만 한다(PLC 쓰기 없음). 오류 문구에 주소·IP 를 넣지 않는다.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Optional

TPL_PARAM = ("DEV_MEAN", "DEV_STD", "DEV_SLOPE")
TPL_ALARM = ("ALARM_1H", "ALARM_24H", "ALARM_7D", "ALARM_DECAY", "SINCE_LAST_ALARM")
KINDS = {"TEMP": ("온도", "℃"), "CP": ("CP", "%"), "SPEED": ("속도", "")}
_CODE = re.compile(r"^([A-Z0-9_]+)@([A-Z0-9_\-]+)(?::([A-Z0-9_\-]+))?$")
_cache = {"at": 0.0, "data": None}


def code_of(tpl: str, fac: str, pcode: Optional[str] = None) -> str:
    return f"{tpl}@{fac}" + (f":{pcode}" if pcode else "")


def parse(code) -> Optional[tuple]:
    """지표 코드 → (틀, 설비, 파라미터|None). 형식이 아니면 None."""
    m = _CODE.match(str(code or "").strip().upper())
    return (m.group(1), m.group(2), m.group(3)) if m else None


def is_param_code(code) -> bool:
    return parse(code) is not None


def facility_of(codes) -> tuple:
    """→ (설비 코드|None, 오류 문구|None) — 섞이면 오류"""
    facs = sorted({p[1] for p in (parse(c) for c in codes or []) if p})
    if not facs:
        return None, "사용 지표를 1개 이상 선택하십시오."
    if len(facs) > 1:
        return None, "서로 다른 설비의 지표가 섞여 있습니다. 한 설비의 지표만 고르십시오."
    return facs[0], None


def _unit(tpl: str, kind: str) -> str:
    u = KINDS.get(kind, ("", ""))[1]
    if tpl == "DEV_SLOPE":
        return f"{u}/h" if u else "/h"
    return u


async def catalog(force: bool = False) -> dict:
    """설비별 지표 목록 → {facilities: [{facCode, facName, items: [...]}], byCode: {code: item}} (1분 캐시)
       item = {code, tpl, facCode, paramCode, paramName, kind, kindName, group, name, tplName, unit,
               description, recommended, collected}"""
    if not force and _cache["data"] is not None and time.monotonic() - _cache["at"] < 60:
        return _cache["data"]
    from app.core import ai_model_store as store
    from app.core import temp_points as tp
    data = await tp.list_points(values=False)
    master = {f["code"]: f for f in store.feature_master()}
    fac_names = {f.get("facCode"): f.get("facName") or f.get("facCode") for f in data.get("facilities") or []}
    facs, by_code = [], {}
    order = [f.get("facCode") for f in data.get("facilities") or []]
    pts = data.get("points") or []
    for p in pts:
        if p.get("facCode") not in order:
            order.append(p.get("facCode"))
    for fac in order:
        if not fac:
            continue
        items = []
        for p in pts:
            if p.get("facCode") != fac or p.get("kind") not in KINDS or not p.get("pvAddress") or not p.get("svAddress"):
                continue
            kname = KINDS[p["kind"]][0]
            pname = p.get("name") or p["code"]
            for tpl in TPL_PARAM:
                f = master.get(tpl)
                if not f:
                    continue
                items.append({"code": code_of(tpl, fac, str(p["code"]).upper()), "tpl": tpl, "facCode": fac,
                              "paramCode": p["code"], "paramName": pname, "kind": p["kind"], "kindName": kname,
                              "group": f"[{kname}] {pname}", "name": f"{pname} · {f['name']}", "tplName": f["name"],
                              "unit": _unit(tpl, p["kind"]), "description": f.get("description"),
                              "recommended": bool(f.get("recommended")), "collected": bool(f.get("collected"))})
        for tpl in TPL_ALARM:
            f = master.get(tpl)
            if not f:
                continue
            items.append({"code": code_of(tpl, fac), "tpl": tpl, "facCode": fac, "paramCode": None, "paramName": None,
                          "kind": "ALARM", "kindName": "알람", "group": "[알람] 설비 알람", "name": f["name"],
                          "tplName": f["name"], "unit": "", "description": f.get("description"),
                          "recommended": bool(f.get("recommended")), "collected": bool(f.get("collected"))})
        for it in items:
            by_code[it["code"]] = it
        facs.append({"facCode": fac, "facName": fac_names.get(fac, fac), "items": items})
    out = {"facilities": facs, "byCode": by_code}
    _cache.update(at=time.monotonic(), data=out)
    return out


def names_of(cat: dict, codes) -> dict:
    by = (cat or {}).get("byCode") or {}
    return {c: by[c]["name"] for c in codes or [] if c in by}


# =============================================
# 시간 행 (순수 함수 — 시험 대상)
# =============================================
def build_rows(series: dict, need: dict, alarm_tpls: list, fac: str, alarms: list,
               start: Optional[datetime] = None, end: Optional[datetime] = None, decay_half_life_h: float = 24) -> list:
    """series = {파라미터: (pv 5분 값, sv 5분 값)}, need = {파라미터: [틀...]}, alarm_tpls = 고른 알람 틀.
       → 시간 행 [{hour, state, 지표 코드: 값..., alarmCount}]. 파라미터를 하나도 안 골랐으면 start~end 매시간."""
    from app.core import ai_model_engine as eng
    alarms = sorted(a for a in (alarms or []) if isinstance(a, datetime))
    buckets = {pc: (eng._bucket(pv), eng._bucket(sv)) for pc, (pv, sv) in series.items() if pc in need}
    if need:
        hours = sorted({h for pvb, _s in buckets.values() for h in pvb})
    else:
        hours, h = [], (start.replace(minute=0, second=0, microsecond=0) if start else None)
        while h is not None and end is not None and h < end:
            hours.append(h)
            h += timedelta(hours=1)
    rows = []
    for hour in hours:
        if start and hour < start or end and hour >= end:
            continue
        cnt = eng._count_between(alarms, hour, hour + timedelta(hours=1))
        present, stop_by = {}, None
        for pc, (pvb, svb) in buckets.items():
            p, s = pvb.get(hour) or [], svb.get(hour) or []
            if len(p) < eng.MIN_POINTS_PER_HOUR or not s:
                continue
            if eng._has_zero(p) or eng._has_zero(s):
                stop_by = stop_by or f"{pc} {'현재값' if eng._has_zero(p) else '설정값'} 0"
                continue
            present[pc] = (p, s)
        if stop_by:
            rows.append({"hour": hour, "state": "STOP", "stopBy": stop_by, "alarmCount": cnt})
            continue
        if need and not present:
            continue
        row, best = {"hour": hour}, (0.0, 0.0)
        for pc, (p, s) in present.items():
            s_sorted = sorted(s)
            devs, j, cur = [], 0, s_sorted[0][1]
            for t, v in sorted(p):
                while j < len(s_sorted) and s_sorted[j][0] <= t:
                    cur = s_sorted[j][1]
                    j += 1
                devs.append((t, v - cur))
            dv = [d for _, d in devs]
            vals = {"DEV_MEAN": sum(dv) / len(dv), "DEV_STD": eng._std(dv), "DEV_SLOPE": eng._slope(devs)}
            for tpl in need.get(pc) or []:
                if tpl in vals:
                    row[code_of(tpl, fac, pc)] = vals[tpl]
            delta = s_sorted[-1][1] - s_sorted[0][1]
            if abs(delta) > abs(best[0]):
                best = (delta, abs(delta))
        row["state"] = "HOLD" if best[1] <= eng.STATE_DELTA else ("RISE" if best[0] > 0 else "FALL")
        if alarm_tpls:
            af = eng.alarm_features(alarms, hour, decay_half_life_h)
            for tpl in alarm_tpls:
                row[code_of(tpl, fac)] = af.get(tpl)
        row["alarmCount"] = cnt
        rows.append(row)
    return rows


async def load_rows(fac: str, feats: list, frm: datetime, to: datetime, decay_half_life_h: float,
                    alarm_until: Optional[datetime] = None) -> tuple:
    """설비 + 고른 지표 → (시간 행, 정보 {fac, names}, 알람 시각). 정답용 알람은 그 설비 전체."""
    import asyncio
    from app.core import ai_model_engine as eng
    from app.core import temp_points as tp
    need, alarm_tpls = {}, []
    for c in feats or []:
        p = parse(c)
        if not p or p[1] != fac:
            raise eng.EngineError(400, "validation", "지표를 확인하세요.", {"features": "이 설비의 지표가 아닙니다."})
        if p[2]:
            need.setdefault(p[2], []).append(p[0])
        else:
            alarm_tpls.append(p[0])
    data = await tp.list_points(fac, values=False)
    pts = {str(x.get("code")).upper(): x for x in data.get("points") or []
           if x.get("kind") in KINDS and x.get("pvAddress") and x.get("svAddress")}
    gone = [pc for pc in need if pc not in pts]
    if gone:
        msg = "수집기에 없는 파라미터의 지표가 있습니다. 다시 고르십시오."
        raise eng.EngineError(400, "validation", msg, {"features": msg})
    want = {}
    for pc in need:
        x = pts[pc]
        want.setdefault(x.get("equipId"), set()).update({str(x["pvAddress"]).upper(), str(x["svAddress"]).upper()})
    got = {}
    try:
        for eq, addrs in want.items():
            for a, v in (await eng._history_span(eq, addrs, frm, to)).items():
                got[(eq, a)] = v
    except Exception as e:  # noqa: BLE001 — 주소·IP 는 화면에 내보내지 않는다
        raise eng.EngineError(502, "collector", f"수집기 이력을 읽지 못했습니다({type(e).__name__}).")
    series = {pc: (got.get((pts[pc].get("equipId"), str(pts[pc]["pvAddress"]).upper())) or [],
                   got.get((pts[pc].get("equipId"), str(pts[pc]["svAddress"]).upper())) or []) for pc in need}
    alarm_to = max(to + timedelta(days=2), alarm_until) if alarm_until else to + timedelta(days=2)
    alarms = await asyncio.to_thread(eng._alarms, fac, frm - timedelta(days=7), alarm_to)
    rows = build_rows(series, need, alarm_tpls, fac, alarms, frm, to, decay_half_life_h)
    cat = await catalog()
    return rows, {"fac": fac, "names": names_of(cat, feats)}, alarms


__all__ = ["TPL_PARAM", "TPL_ALARM", "KINDS", "code_of", "parse", "is_param_code", "facility_of", "catalog", "names_of",
           "build_rows", "load_rows"]
