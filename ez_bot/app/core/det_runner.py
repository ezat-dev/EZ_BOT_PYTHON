"""
det_runner.py — 감지 모델 판정 실행기 (10분 주기) · 격리 학습 · 수집기 알람 사건 가져오기 · 자동 판정 (2026-12-23)
요청서: ez_bot/fererence/추론모델/claude-code-prompt-detection-model.md (3·7·8·9번)

  실행 위치: 챗봇 서버(Python) — 기존 알림 판정 루프(notice_loop)와 같은 방식(시작할 때 asyncio 작업 하나).
  기준 시각 base = 10분 단위 내림, 기준 시각 + DET_RUN_DELAY_SEC(기본 60초) 뒤에 실행. 구간 (base − 구간 길이, base].
  중복 실행 방지: 프로세스 안 asyncio.Lock + MariaDB GET_LOCK('ez_bot_det_run') (서버가 두 벌 떠도 한 번만).
  놓친 구간 따라잡기 없음 — 수동 재계산(recalc, 최대 24시간)만.

  원본 값 = EZ BigData 수집기 /history (읽기 전용 키). 워드는 1분 묶음 평균(every=1m), 비트는 바뀔 때만 저장된 점 + 지금 값.
  사건 = 수집기 ALARM 태그 전부(사용자 결정 12-23) — 1(발생)→2(해제)를 한 사건으로. 3(수집 시작 때 이미 켜짐)은 발생 시각을 몰라 뺀다.
  자동 판정 = 알림이 열린 뒤 DET_JUDGE_HOURS(기본 24) 안에 같은 대상(PLC) 사건 → HIT, 지나도록 없으면 MISS.
  알람별 판정(12-23) = 규칙 모델의 '알람 전체' 지표는 알람 태그마다 따로 계산·판정 — 대상 'PLC:알람주소', 적중도 그 알람 사건만.

⚠️ PLC 에 쓰지 않는다. 기존 표(알람·태그)는 읽기만, 쓰는 표는 bot_det_* · bot_ai_model_version · bot_ai_model(상태)뿐.
⚠️ 오류 문구에 경로·SQL·IP 를 넣지 않는다. 로그에 원본 값을 많이 남기지 않는다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import time
from datetime import datetime, timedelta
from typing import Optional

from app.core import det_calc as dc
from app.core import det_store as ds
from app.core.det_store import DetError

SCHEMA = "ez_bot_mes"
CFG_ENABLED, CFG_DELAY, CFG_JUDGE_H = "DET_ENABLED", "DET_RUN_DELAY_SEC", "DET_JUDGE_HOURS"
RECALC_MAX_H = 24
BIT_LOOKBACK_D = 7
EVENT_FIRST_D = 7
MAX_POINTS = 90000            # 수집기 한 번 10만 점 한도 아래로
ARTIFACT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "det_models"))
_lock = asyncio.Lock()
_errors: dict = {}            # model_id → (시각, 문구) 최근 오류 (모델 현황 화면)
_last_run: dict = {"base": None, "at": None}
_artifacts: dict = {}         # version_id → 로드한 산출물


def _cfg(key, default):
    from app.core.alarm_plan import get_config
    return get_config(key, default)


def judge_hours() -> float:
    try:
        return max(1.0, min(24 * 30, float(_cfg(CFG_JUDGE_H, "24"))))
    except (TypeError, ValueError):
        return 24.0


CFG_EVENT_SKIP = "DET_EVENT_SKIP"


def event_skip_ranges(text=None) -> list:
    """사건으로 치지 않을 구간 — 'YYYY-MM-DD HH:MM~YYYY-MM-DD HH:MM' 를 쉼표로 여러 개.
    시뮬레이터 값 고정·시험처럼 사람이 만든 알람 깜빡임을 사건에서 뺀다(지워도 다음 가져오기에 다시 들어오므로)."""
    if text is None:
        text = _cfg(CFG_EVENT_SKIP, "") or ""
    out = []
    for part in str(text).split(","):
        if "~" not in part:
            continue
        a, b = (x.strip() for x in part.split("~", 1))
        try:
            out.append((datetime.strptime(a, "%Y-%m-%d %H:%M"), datetime.strptime(b, "%Y-%m-%d %H:%M")))
        except ValueError:
            continue
    return out


def in_skip(t: datetime, ranges: list) -> bool:
    return any(a <= t < b for a, b in ranges)


# =============================================
# 수집기 읽기
# =============================================
def _client():
    from app.core.bigdata_status import _client as c
    return c()


def _tfmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


async def _history_chunks(client, equip, addrs, frm: datetime, to: datetime, every=None) -> dict:
    """주소를 나눠 읽기 — 1분 묶음이면 (분 × 주소) 가 10만 점 아래가 되게"""
    out = {}
    if not addrs:
        return out
    minutes = max(1, int((to - frm).total_seconds() // 60))
    per = max(1, MAX_POINTS // minutes) if every else 10
    for i in range(0, len(addrs), per):
        h = await client.history(equip, addrs[i:i + per], _tfmt(frm), _tfmt(to), every)
        for a, s in (h.get("series") or {}).items():
            out[a.upper()] = sorted((float(t), v) for t, v in s.get("points") or [] if v is not None)
    return out


async def fetch(model: dict, bases: list, now: Optional[datetime] = None) -> dict:
    """모델 하나 × 기준 시각들에 필요한 원본을 한 번에 → indicator_value 의 data + 상태"""
    from app.core.bigdata_client import BigDataError
    now = now or datetime.now()
    words, bits, maxw = set(), set(), dc.STEP_MIN
    for d in model["indicators"]:
        if d["sourceType"] == "WORD":
            words.add(d["address"])
            if d.get("refAddress"):
                words.add(d["refAddress"])
            maxw = max(maxw, int(d["aggWindowMin"]))
        elif d["sourceType"] == "BIT":
            bits.add(d["address"])
    st = model["state"]
    if st.get("cond") == "HOLD":
        words |= {st["pv"], st["sv"]}
    elif st.get("cond") == "HOLD_BIT":      # 2026-12-24 유지 구간 = 자동운전 비트·온도변경 비트
        bits |= {a for a in (st.get("autoBit"), st.get("changeBit")) if a}
    rl = model.get("rule") or {}
    if rl.get("ruleType") == "SETPOINT" and rl.get("setAddr"):      # 12-28 파트 3 R1 — 설정값 태그 + 안정 대기 구간
        words.add(rl["setAddr"])
        maxw = max(maxw, int(rl.get("stableMin") or 0) + dc.SV_FRESH_MIN + 1)
    if rl.get("ruleType") == "PATTERN":                               # 12-28 파트 3 R3 — 항목별 PLC 설정값 태그
        words |= {it["svAddr"] for it in rl.get("items") or [] if it.get("svAddr")}
    if rl.get("ruleType") == "PROGRESS":                              # 12-28 파트 3 R2 — 설정시간·도달 확인 워드
        words |= {a for a in (rl.get("setTimeAddr"), rl.get("arrivePv"), rl.get("arriveSv")) if a}
        maxw = max(maxw, dc.STEP_MIN + int(rl.get("gapMin") or 0) + dc.SV_FRESH_MIN + 2)
    tr = model.get("trend")
    if tr:
        maxw = max(maxw, int(tr.get("windowMin") or 0) if tr.get("windowType") != "COUNT" else 1440)
        if tr.get("basis") == "SETPOINT" and tr.get("setAddr"):
            words.add(tr["setAddr"])
    data = {"word": {}, "bit": {}, "bitNow": {}, "events": [], "db": {}, "basis": []}
    if rl.get("ruleType") == "PATTERN":     # 그 시각 작업(LOT)·패턴 값 — ez_bot_mes 읽기만
        import asyncio
        fac = await asyncio.to_thread(ds.plc_fac, model["plcCode"])
        data["works"] = await asyncio.to_thread(ds.works_between, fac, min(bases) - timedelta(minutes=dc.STEP_MIN), max(bases))
        data["ptrn"] = await asyncio.to_thread(ds.pattern_values, fac, [w["ptrnCode"] for w in data["works"]])
    # 2026-12-23 추세 기준(패턴·제품) — 그 시각 작업 LOT 의 패턴·제품 기준을 계단으로
    if tr and tr.get("basis") in ("PATTERN", "PRODUCT"):
        import asyncio
        fac = await asyncio.to_thread(ds.plc_fac, model["plcCode"])
        back = DB_COUNT_BACK_MIN if tr.get("windowType") == "COUNT" else int(tr.get("windowMin") or 0)
        data["basis"] = await asyncio.to_thread(ds.basis_steps, fac, tr, min(bases) - timedelta(minutes=back + dc.STEP_MIN),
                                                max(bases), model["indicators"][0] if model["indicators"] else None)
    # 2026-12-23 DB 지표(경도 검사·온도 이력) — 수집기가 아니라 ez_bot_mes 에서 이 PLC 설비 값만
    dbs = [d for d in model["indicators"] if d["sourceType"] == "DB"]
    if dbs:
        import asyncio
        fac = await asyncio.to_thread(ds.plc_fac, model["plcCode"])
        back = max(int(d["aggWindowMin"]) for d in dbs)
        if tr:
            back = max(back, DB_COUNT_BACK_MIN if tr.get("windowType") == "COUNT" else int(tr.get("windowMin") or 0))
        frm = min(bases) - timedelta(minutes=back)
        for d in dbs:
            data["db"][dc.db_key(d["refAddress"], d["address"])] = await asyncio.to_thread(
                ds.db_series, fac, d["refAddress"], d["address"], frm, max(bases))
    client = _client()
    try:
        if not words and not bits:
            return await _with_events(model, bases, data)
        info = await client.find_plc(model["plcCode"])
        if not info:
            raise DetError(400, "collector", "수집기에 등록되지 않은 PLC입니다.")
        eq = info["equipId"]
        b0, b1 = min(bases), max(bases)
        if words:
            frm = b0 - timedelta(minutes=maxw)
            if (b1 - frm) > timedelta(days=31):
                raise DetError(400, "validation", "한 번에 읽을 수 있는 기간(31일)을 넘었습니다.")
            data["word"] = await _history_chunks(client, eq, sorted(words), frm, b1 + timedelta(minutes=1), "1m")
        if bits:
            got = None
            for back in (BIT_LOOKBACK_D, 1, 0):
                try:
                    got = await _history_chunks(client, eq, sorted(bits),
                                                b0 - timedelta(minutes=maxw) - timedelta(days=back), now + timedelta(minutes=1))
                    break
                except BigDataError as e:
                    if e.kind != "bad_request":
                        raise
            data["bit"] = got or {}
            vals = (await client.values(eq, sorted(bits))).get("values") or {}
            for a, v in vals.items():
                try:
                    data["bitNow"][a.upper()] = bool(float(v.get("value")))
                except (TypeError, ValueError):
                    pass
    finally:
        await client.aclose()
    return await _with_events(model, bases, data)


DB_COUNT_BACK_MIN = dc.DB_LOOKBACK_D * 1440


async def alarm_tags(plc_code) -> list:
    """알람별 판정 대상 — 수집기 저장 방식 ALARM 태그 전부 [(주소, 이름)]"""
    client = _client()
    try:
        info = await client.find_plc(plc_code)
        if not info:
            raise DetError(400, "collector", "수집기에 등록되지 않은 PLC입니다.")
        tags = [t for t in await client.tags(info["equipId"]) if str(t.get("storeMode") or "").upper() == "ALARM"]
    finally:
        await client.aclose()
    return sorted({str(t["address"]).upper(): str(t.get("description") or t.get("name") or "")[:60] for t in tags}.items())


async def _with_events(model, bases, data) -> dict:
    if dc.split_alarm(model):
        data["alarms"] = await alarm_tags(model["plcCode"])
    if any(d["sourceType"] == "ALARM" for d in model["indicators"]):
        rows = ds._q(f"""SELECT started_at, address FROM {SCHEMA}.bot_det_event
                         WHERE target_id = :t AND event_type = 'PLC_ALARM' AND started_at >= :a AND started_at <= :b""",
                     {"t": model["targetId"], "a": min(bases) - timedelta(days=8), "b": max(bases)})
        data["events"] = [(dc.ts(r["started_at"]), r.get("address")) for r in rows]
    return data


# =============================================
# 판정 (모델 하나 × 기준 시각 하나)
# =============================================
def _series(data, d) -> list:
    if d.get("sourceType") == "DB":
        return list((data.get("db") or {}).get(dc.db_key(d.get("refAddress"), d.get("address"))) or [])
    pts = (data["word"] or {}).get((d.get("address") or "").upper()) or []
    if d.get("aggMethod") == "DEV_MEAN" and d.get("refAddress"):
        ref = dict((data["word"] or {}).get(d["refAddress"].upper()) or [])
        return [(t, float(v) - float(ref[t])) for t, v in pts if t in ref and ref[t] is not None]
    return [(t, float(v)) for t, v in pts]


def _trend_steps(tr: dict, data: dict):
    """추세 기준 계단 — 직접 입력이면 None(예전 계산), 설정값 기준은 설정값 주소 값 ± 허용폭"""
    b = (tr or {}).get("basis") or "FIXED"
    if b == "FIXED":
        return None
    if b == "SETPOINT":
        return dc.setpoint_steps((data.get("word") or {}).get(str(tr.get("setAddr") or "").upper()), tr.get("tolLo"), tr.get("tolHi"))
    return list(data.get("basis") or [])


def evaluate(model: dict, data: dict, base: datetime, artifact: Optional[dict] = None) -> dict:
    """→ {value, level, detail, versionId, values{iid: (값, 건수)}}"""
    b = dc.ts(base)
    values = {d["indicatorId"]: dc.indicator_value(d, data, b) for d in model["indicators"]}
    out = {"values": values, "versionId": None, "value": None, "direction": None, "trend": None}
    st = model["state"]
    hold_from = None
    if st.get("cond") == "HOLD":
        h = dc.hold_state(data["word"].get(st["pv"].upper()), data["word"].get(st["sv"].upper()), b,
                          dc.STEP_MIN, float(st.get("band") or 2), float(st.get("slopeMax") or 10))
        if h is None:
            return {**out, "level": "NODATA", "detail": "유지 판정에 쓸 PV·설정값이 없습니다."}
        if h is False:
            return {**out, "level": "SKIP", "detail": "승온·강온 중 — 1차는 유지 구간만 판정합니다."}
    elif st.get("cond") == "HOLD_BIT":
        ab, cb = str(st.get("autoBit") or "").upper(), str(st.get("changeBit") or "").upper()
        hold_from, why = dc.hold_since((data.get("bit") or {}).get(ab), (data.get("bit") or {}).get(cb), b,
                                       float(st.get("stableMin") if st.get("stableMin") is not None else 10),
                                       (data.get("bitNow") or {}).get(ab), (data.get("bitNow") or {}).get(cb))
        # 12-28 파트 2 수정 2 — Limit Approach(최근 N분)는 유지 구간 진입 후 (안정 대기 + 변화 구간)분이 지나야 첫 판정
        tr0 = model.get("trend") or {}
        if model["method"] == "TREND" and (tr0.get("windowType") or "MINUTES") == "MINUTES" and (
                hold_from is not None or "안정 대기" in (why or "")):
            start = dc.hold_start_at((data.get("bit") or {}).get(ab), (data.get("bit") or {}).get(cb), b,
                                     float(st.get("stableMin") if st.get("stableMin") is not None else 10))
            wait = dc.first_judge_wait_min(start, b, tr0.get("windowMin"))
            if wait:
                return {**out, "level": "SKIP", "detail": f"대상 외 — 유지 구간 진입 후 {wait}분 뒤에 판정합니다."}
        if hold_from is None:
            return {**out, "level": "SKIP", "detail": f"대상 외 — {why}"}
    vals = {k: v for k, (v, _n) in values.items()}
    m = model["method"]
    if m == "RULE" and (model.get("rule") or {}).get("ruleType") == "DOWNTIME":
        # 12-29 파트 5 — 비가동 감지는 10분 판정 단계가 아니라 비가동 이력 기록(3단계)에서 처리한다
        return {**out, "level": "SKIP", "detail": "대상 외 — 비가동 감지는 비가동 이력으로 기록합니다."}
    if m == "RULE" and (model.get("rule") or {}).get("ruleType") == "SETPOINT":
        rl, d0 = model["rule"], model["indicators"][0]
        sv_pts = (data.get("word") or {}).get(str(rl.get("setAddr") or "").upper())
        v, hint, det, info = dc.eval_setpoint(vals.get(d0["indicatorId"]), sv_pts, b, rl, d0.get("label") or d0.get("address") or "")
        out["direction"] = info.get("dir")
        if hint == "STABLE":
            return {**out, "level": "SKIP", "detail": f"대상 외 — {det}"}
        if v is None:
            return {**out, "level": "NODATA", "detail": det}
        if hint == "IN_TOL":
            return {**out, "value": v, "level": "NORMAL", "detail": det[:500]}
    elif m == "RULE" and (model.get("rule") or {}).get("ruleType") == "PATTERN":
        rl = model["rule"]
        w = dc.work_at(data.get("works"), b)
        if not w:
            return {**out, "level": "SKIP", "detail": "대상 외 — 작업(LOT) 진행 중이 아님"}
        wait = int(rl.get("waitMin") or 0)
        if b < w["strt"] + wait * 60:
            left = int(math.ceil((w["strt"] + wait * 60 - b) / 60))
            return {**out, "level": "SKIP", "detail": f"대상 외 — LOT {w['lotNo']} 작업 시작 후 대기 중 ({left}분 뒤 판정)"}
        pv_ = (data.get("ptrn") or {}).get(w["ptrnCode"])
        if pv_ is None:
            return {**out, "level": "SKIP", "detail": f"대상 외 — 알 수 없는 패턴({w['ptrnCode'] or '-'}) · 평가하지 않습니다"}
        its, inds = rl.get("items") or [], model["indicators"]
        pvs = [vals.get(inds[i]["indicatorId"]) if i < len(inds) else None for i in range(len(its))]
        tgs = [pv_.get(it["col"]) if it.get("source") == "PATTERN"
               else dc.sv_at((data.get("word") or {}).get(str(it.get("svAddr") or "").upper()), b) for it in its]
        lv, v, det, per = dc.eval_pattern(its, pvs, tgs, f"LOT {w['lotNo']} · 패턴 {w['ptrnCode']}")
        if lv is None:
            return {**out, "level": "NODATA", "detail": ("평가 불가 — " + det)[:500]}
        return {**out, "value": v, "level": lv, "detail": det[:500]}
    elif m == "RULE" and (model.get("rule") or {}).get("ruleType") == "PROGRESS":
        rl, d0 = model["rule"], model["indicators"][0]
        w = data.get("word") or {}
        a = str(d0.get("address") or "").upper()
        bits = (data.get("bit") or {}).get(a) or []
        pr = dc.eval_progress(bits, (data.get("bitNow") or {}).get(a), w.get(str(rl.get("setTimeAddr") or "").upper()), b, rl,
                              [{**t, "op": ">"} for t in model["thresholds"]], dc.STEP_MIN,
                              w.get(str(rl.get("arrivePv") or "").upper()), w.get(str(rl.get("arriveSv") or "").upper()),
                              bits[0][0] - 1 if bits else None, d0.get("label") or a)
        if pr["hint"] == "NOSET":
            return {**out, "level": "NODATA", "detail": pr["detail"]}
        return {**out, "value": pr["value"], "level": pr["level"], "detail": pr["detail"][:500], "oneShot": bool(pr.get("oneShot"))}
    elif m == "RULE":
        v, det = dc.eval_rule(model["conds"], vals)
        if v is None:
            return {**out, "level": "NODATA", "detail": det}
    elif m == "TREND":
        d = model["indicators"][0]
        tr = model["trend"]
        steps = _trend_steps(tr, data)
        pts = _series(data, d)
        if hold_from is not None and hold_from > -math.inf:
            # 유지 조건이 마지막으로 깨진 뒤(수동 전환·온도변경·안정화 대기 포함) 값만 쓴다
            pts = [x for x in pts if x[0] >= hold_from]
        nm = d.get("label") or d.get("address") or ""
        if steps is None:
            v, hint, det, info = dc.eval_trend(pts, b, tr, name=nm, unit=tr.get("unit") or "")
        else:
            v, hint, det, info = dc.eval_trend_range(pts, steps, b, tr, name=nm, unit=tr.get("unit") or "",
                                                     basis=tr.get("basisLabel") or dc.BASIS.get(tr.get("basis")) or "")
        out["trend"], out["direction"] = info, info.get("dir")
        if hint == "NODATA":
            if hold_from is not None and hold_from > -math.inf:
                return {**out, "level": "SKIP", "detail": f"대상 외 — 유지 구간 안 {det}"}
            return {**out, "level": "NODATA", "detail": det}
        if v is None:
            return {**out, "level": "NORMAL", "detail": det}
    elif m == "ISOLATION":
        if not artifact:
            return {**out, "level": "NODATA", "detail": "학습한 모델이 없습니다 — 평소 기간을 정하고 [학습 실행]을 누르세요."}
        by = {d["indicatorId"]: d for d in model["indicators"]}
        x, missing = [], []
        for iid in artifact["features"]:
            v_ = vals.get(iid)
            if v_ is None:
                missing.append(by[iid]["label"] if iid in by else str(iid))
            x.append(v_)
        if missing:
            return {**out, "versionId": artifact["versionId"], "level": "NODATA", "detail": "값 없음: " + ", ".join(missing[:3])}
        v = dc.iso_score(artifact["model"], x)
        labels = [by[i]["label"] if i in by else str(i) for i in artifact["features"]]
        det = "평소와 다른 지표: " + ", ".join(dc.contributions(x, artifact["med"], artifact["spread"], labels))
        if any(a <= b <= c for a, c in artifact.get("periods") or []):
            det = "학습 구간 · " + det
        out["versionId"] = artifact["versionId"]
    else:
        return {**out, "level": "NODATA", "detail": "알 수 없는 방식"}
    lvl = dc.level_of(v, model["thresholds"])
    return {**out, "value": v, "level": lvl, "detail": det[:500]}


async def preview(body: dict) -> dict:
    """2026-12-24 추세 "현재 판정 미리보기" — 저장하지 않고 지금 입력으로 지금 시각 한 번만 계산(읽기 전용, 결과·알림 저장 없음)"""
    ds.sync_step()
    existing, c, plc_code = await ds.prepare(body)
    if c["method"] != "TREND":
        raise DetError(400, "bad_request", "미리보기는 Limit Approach 모델만 됩니다.")
    inds = [{**d, "indicatorId": d.get("indicatorId") or -(i + 1)} for i, d in enumerate(c["indicators"])]
    model = {"modelId": existing["modelId"] if existing else 0, "method": "TREND", "plcCode": plc_code, "targetId": plc_code,
             "indicators": inds, "state": c["state"], "trend": c["trend"], "thresholds": c["thresholds"],
             "alert": c["alert"], "conds": []}
    now = datetime.now()
    base = dc.floor_base(now)
    data = await fetch(model, [base], now)
    r = evaluate(model, data, base)
    info = r.get("trend") or {}
    d0 = inds[0]
    vc = (r.get("values") or {}).get(d0["indicatorId"])
    return {"baseTime": base.strftime(ds.FMT), "stepMin": dc.STEP_MIN, "level": r["level"],
            "levelName": dc.LEVEL_NAMES.get(r["level"], r["level"]), "detail": r.get("detail"),
            "value": r.get("value"), "direction": r.get("direction"), "directionName": dc.DIR_NAMES.get(r.get("direction") or ""),
            "n": info.get("n"), "slope": info.get("slope"), "now": info.get("value"), "lo": info.get("lo"), "hi": info.get("hi"),
            "hours": info.get("hours"), "label": d0.get("label"), "aggValue": vc[0] if vc else None}


def evaluate_split(model: dict, data: dict, base: datetime) -> tuple:
    """알람별 판정 — 알람 전체 지표를 알람 하나의 사건만으로 계산해 알람마다 규칙을 본다.
       → (대표 결과 — 모델 대상 행, [(주소, 이름, 결과)])"""
    alarms = data.get("alarms") or []
    by_addr = {}
    for t, a in data.get("events") or []:
        by_addr.setdefault(str(a or "").upper(), []).append((t, a))
    first = evaluate(model, {**data, "events": []}, base)
    if first["level"] in ("SKIP",) or (first["level"] == "NODATA" and "PV" in (first.get("detail") or "")):
        return first, []        # 상태 조건(유지 구간)은 알람과 상관없이 같다
    split_ids = {d["indicatorId"] for d in model["indicators"] if d["sourceType"] == "ALARM" and not d.get("address")}
    per = []
    for addr, name in alarms:
        r = evaluate(model, {**data, "events": by_addr.get(addr, [])}, base)
        lab = f"{addr}{('(' + name + ')') if name else ''}"
        r["detail"] = (lab + " · " + (r.get("detail") or ""))[:500]
        per.append((addr, name, r))
    v, lvl, det = dc.rule_summary([(a, n, r.get("value"), r["level"], r.get("detail")) for a, n, r in per], len(alarms))
    # 알람 전체 지표 요약값은 알람마다 달라 한 값으로 남기지 않는다(알람별 값은 알람별 결과 근거에 있다)
    vals = {k: x for k, x in first["values"].items() if k not in split_ids}
    return {"values": vals, "versionId": None, "value": v, "level": lvl, "detail": det[:500]}, per


# =============================================
# 학습 산출물 (격리)
# =============================================
def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_artifact(model_id) -> Optional[dict]:
    """운영 버전 산출물 — 지정 디렉터리 안 파일만, 해시가 맞을 때만 로드(임의 파일 로드 방지)"""
    rows = ds._q(f"""SELECT version_id, file_path, artifact_hash FROM {SCHEMA}.bot_ai_model_version
                     WHERE model_id = :m AND status = 'ACTIVE' ORDER BY version_no DESC LIMIT 1""", {"m": model_id})
    if not rows:
        return None
    r = rows[0]
    hit = _artifacts.get(r["version_id"])
    if hit:
        return hit
    path = os.path.abspath(os.path.join(ARTIFACT_DIR, os.path.basename(str(r.get("file_path") or ""))))
    if os.path.dirname(path) != ARTIFACT_DIR or not os.path.isfile(path):
        raise DetError(500, "artifact", "학습 산출물 파일이 없습니다 — 다시 학습하세요.")
    if _sha256(path) != (r.get("artifact_hash") or ""):
        raise DetError(500, "artifact", "학습 산출물 파일이 바뀌어 불러오지 않았습니다(해시 불일치) — 다시 학습하세요.")
    import joblib
    obj = joblib.load(path)
    obj["versionId"] = r["version_id"]
    _artifacts[r["version_id"]] = obj
    return obj


async def train(model_id, user) -> dict:
    """격리 학습 — 사용자가 버튼을 눌렀을 때만. 정상 구간(사용)의 10분 기준 시각마다 지표를 수집기에서 다시 계산해 학습한다"""
    model = await asyncio.to_thread(ds.get_model, int(model_id))
    if model["method"] != "ISOLATION":
        raise DetError(400, "bad_request", "학습은 격리 모델만 합니다.")
    periods = [p for p in await asyncio.to_thread(ds.periods_of, model["modelId"]) if p["useYn"] == "Y"]
    if not periods:
        raise DetError(400, "train", "학습 불가 — 사용하는 평소 기간이 없습니다. 평소 기간을 먼저 추가하세요.")
    if _lock.locked():
        raise DetError(409, "busy", "판정 실행 중입니다. 잠시 후 다시 누르세요.")
    feats = [d for d in model["indicators"] if d["sourceType"] in ("WORD", "BIT")]
    rows, skipped = [], {"nodata": 0, "skip": 0}
    pranges = []
    async with _lock:
        for p in periods:
            a, b = datetime.strptime(p["startAt"], ds.FMT), datetime.strptime(p["endAt"], ds.FMT)
            pranges.append((dc.ts(a), dc.ts(b)))
            bases = dc.base_times(a, b)
            if not bases:
                continue
            data = await fetch(model, bases)
            for base in bases:
                r = evaluate({**model, "method": "_TRAIN"}, data, base)     # 상태 판정·지표 값만
                if r["level"] == "SKIP":
                    skipped["skip"] += 1
                    continue
                if r["level"] == "NODATA" and model["state"].get("cond") == "HOLD" and "PV" in (r.get("detail") or ""):
                    skipped["nodata"] += 1
                    continue
                x = [r["values"][d["indicatorId"]][0] for d in feats]
                if any(v is None for v in x):
                    skipped["nodata"] += 1
                    continue
                rows.append(x)
    iso = model["iso"]
    need = int(iso.get("min_train_rows") or 200)
    if len(rows) < need:
        raise DetError(400, "train", f"학습 불가 — 학습 데이터 부족: {len(rows)}행 (최소 {need}행). "
                                     f"값 없음 {skipped['nodata']}행, 대상 외(승온·강온) {skipped['skip']}행은 뺐습니다.")
    const = set(dc.constant_columns(rows))
    used = [i for i in range(len(feats)) if i not in const]
    if not used:
        raise DetError(400, "train", "학습 불가 — 모든 지표가 평소 기간 내내 같은 값(상수)입니다. 값이 움직인 기간을 평소 기간으로 정하세요.")
    X = [[r[i] for i in used] for r in rows]
    med, spread = dc.robust_stats(X)

    def fit():
        from sklearn.ensemble import IsolationForest
        m = IsolationForest(n_estimators=int(iso["n_estimators"]), max_samples=min(int(iso["max_samples"]), len(X)),
                            random_state=int(iso["random_state"]), n_jobs=1)
        m.fit(X)
        return m, [max(0.0, min(1.0, -float(s))) for s in m.score_samples(X)]
    est, scores = await asyncio.to_thread(fit)
    dist = dc.iso_dist(scores)     # 12-24 학습 기간 점수 분포 — 0.05 구간표·상위 % 점수·세밀 건수(점수 원본은 남기지 않는다)
    vrow = ds._q(f"SELECT COALESCE(MAX(version_no), 0) + 1 AS n FROM {SCHEMA}.bot_ai_model_version WHERE model_id = :m",
                 {"m": model["modelId"]})
    ver = int(vrow[0]["n"])
    os.makedirs(ARTIFACT_DIR, exist_ok=True)
    fname = f"det_{model['modelId']}_v{ver}.joblib"
    path = os.path.join(ARTIFACT_DIR, fname)
    import joblib
    joblib.dump({"model": est, "features": [feats[i]["indicatorId"] for i in used], "med": med, "spread": spread,
                 "periods": pranges}, path)
    digest = _sha256(path)
    feat_info = {"used": [feats[i]["label"] for i in used], "excluded": [feats[i]["label"] for i in sorted(const)],
                 "dist": dist, "skipped": skipped}
    t_from = min(datetime.strptime(p["startAt"], ds.FMT) for p in periods)
    t_to = max(datetime.strptime(p["endAt"], ds.FMT) for p in periods)
    with ds._tx() as conn:
        ds._exec(conn, f"UPDATE {SCHEMA}.bot_ai_model_version SET status = 'ARCHIVED' WHERE model_id = :m AND status = 'ACTIVE'",
                 {"m": model["modelId"]})
        ds._exec(conn, f"""INSERT INTO {SCHEMA}.bot_ai_model_version
                 (model_id, version_no, train_from, train_to, file_path, status, created_at, trained_rows, normal_period_ids,
                  artifact_hash, params_text, features_text)
                 VALUES (:m, :v, :a, :b, :f, 'ACTIVE', NOW(), :n, :pids, :h, :pt, :ft)""",
                 {"m": model["modelId"], "v": ver, "a": t_from, "b": t_to, "f": fname, "n": len(X),
                  "pids": ",".join(str(p["periodId"]) for p in periods)[:500], "h": digest,
                  "pt": json.dumps(iso), "ft": json.dumps(feat_info, ensure_ascii=False)})
        ds._exec(conn, f"UPDATE {SCHEMA}.bot_ai_model SET status = 'ACTIVE', updated_at = NOW() WHERE model_id = :m",
                 {"m": model["modelId"]})
        ds._audit(conn, model["modelId"], "TRAIN", f"학습 v{ver}: {len(X)}행, 지표 {len(used)}개"
                  + (f", 상수라 뺀 지표 {len(const)}개" if const else ""), user)
    _errors.pop(model["modelId"], None)
    return {"versionNo": ver, "trainedRows": len(X), "used": feat_info["used"], "excluded": feat_info["excluded"],
            "dist": dist, "skipped": skipped}


# =============================================
# 실행 (10분 / 재계산)
# =============================================
_RESULT_SQL = f"""INSERT INTO {SCHEMA}.bot_det_result (model_id, version_id, target_id, base_time, calc_time, result_value,
                   level_code, detail_text, direction) VALUES (:m, :v, :t, :b, :c, :val, :l, :d, :dir)
                   ON DUPLICATE KEY UPDATE version_id = VALUES(version_id), calc_time = VALUES(calc_time),
                     result_value = VALUES(result_value), level_code = VALUES(level_code), detail_text = VALUES(detail_text),
                     direction = VALUES(direction)"""


def _store_results(model, base, r, calc_time, per_rows=()):
    """per_rows: 알람별 결과 [(대상, 결과)] — 같은 트랜잭션에 넣는다"""
    with ds._tx() as conn:
        ds._exec(conn, _RESULT_SQL,
                 {"m": model["modelId"], "v": r.get("versionId"), "t": model["targetId"], "b": base, "c": calc_time,
                  "val": r.get("value"), "l": r["level"], "d": (r.get("detail") or "")[:500], "dir": r.get("direction")})
        for tgt, x in per_rows:
            ds._exec(conn, _RESULT_SQL, {"m": model["modelId"], "v": None, "t": tgt, "b": base, "c": calc_time,
                                         "val": x.get("value"), "l": x["level"], "d": (x.get("detail") or "")[:500], "dir": None})
        for iid, (v, n) in (r.get("values") or {}).items():
            ds._exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_indicator_value (indicator_id, base_time, value, sample_cnt)
                               VALUES (:i, :b, :v, :n) ON DUPLICATE KEY UPDATE value = VALUES(value), sample_cnt = VALUES(sample_cnt)""",
                     {"i": iid, "b": base, "v": v, "n": int(n or 0)})


def _update_alert(model, base, value, target=None, direction=None, persist_now=None):
    """알림 — 연속 n회 주의 이상이면 열고, 연속 m회 정상이면 닫는다. 열려 있으면 최고 단계만 갱신(중복 억제)
       target 을 주면 알람별 대상 — 정상인 시각은 행이 없으므로 빠진 10분 = 정상으로 센다"""
    persist, release = int(model["alert"]["persist"]), int(model["alert"]["release"])
    if persist_now:     # 12-28 파트 3 R2 — 도달 실패처럼 한 번만 판정하는 결과는 바로 연다(연속 횟수 없음)
        persist = int(persist_now)
    tgt = target or model["targetId"]
    n = max(persist, release)
    if target:
        bases = [base - timedelta(minutes=dc.STEP_MIN * i) for i in range(n - 1, -1, -1)]
        got = ds._q(f"""SELECT base_time, level_code FROM {SCHEMA}.bot_det_result WHERE model_id = :m AND target_id = :t
                        AND base_time >= :a AND base_time <= :b""", {"m": model["modelId"], "t": tgt, "a": bases[0], "b": base})
        levels = dc.alert_levels({r["base_time"]: r["level_code"] for r in got}, bases, True)
    else:
        rows = ds._q(f"""SELECT level_code FROM {SCHEMA}.bot_det_result WHERE model_id = :m AND target_id = :t AND base_time <= :b
                         ORDER BY base_time DESC LIMIT {n}""", {"m": model["modelId"], "t": tgt, "b": base})
        levels = [r["level_code"] for r in reversed(rows)]
    op = ds._q(f"""SELECT alert_id, level_code, peak_level FROM {SCHEMA}.bot_det_alert
                   WHERE model_id = :m AND target_id = :t AND closed_at IS NULL ORDER BY alert_id DESC LIMIT 1""",
               {"m": model["modelId"], "t": tgt})
    cur = {"alertId": op[0]["alert_id"], "level": op[0]["level_code"], "peakLevel": op[0]["peak_level"]} if op else None
    act = dc.alert_step(levels, cur, persist, release)
    if not act:
        if cur and direction:   # 추세: 열린 알림의 마지막 값·도달 방향을 최근 판정으로 맞춘다(알림 목록 "상한 쪽 6.5시간 뒤")
            with ds._tx() as conn:
                ds._exec(conn, f"UPDATE {SCHEMA}.bot_det_alert SET last_value = :v, last_direction = :d WHERE alert_id = :i",
                         {"v": value, "d": direction, "i": cur["alertId"]})
        return None
    with ds._tx() as conn:
        if act[0] == "open":
            ds._exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_alert (model_id, target_id, level_code, peak_level, opened_at, last_value, last_direction)
                               VALUES (:m, :t, :l, :l, :b, :v, :dir)""",
                     {"m": model["modelId"], "t": tgt, "l": act[1], "b": base, "v": value, "dir": direction})
        elif act[0] == "update":
            ds._exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET level_code = :l, peak_level = :p, last_value = :v,
                               last_direction = COALESCE(:dir, last_direction) WHERE alert_id = :i""",
                     {"l": act[1], "p": act[2], "v": value, "dir": direction, "i": cur["alertId"]})
        elif act[0] == "close":
            ds._exec(conn, f"UPDATE {SCHEMA}.bot_det_alert SET closed_at = :b WHERE alert_id = :i", {"b": base, "i": cur["alertId"]})
    return act[0]


def _split_state(model, first_base) -> tuple:
    """알람별 대상의 직전 단계(하루 안 마지막 행)와 열린 알림 대상"""
    p = {"m": model["modelId"], "t": model["targetId"], "a": first_base - timedelta(days=1), "b": first_base}
    last = {r["target_id"]: r["level_code"] for r in ds._q(
        f"""SELECT r.target_id, r.level_code FROM {SCHEMA}.bot_det_result r
            JOIN (SELECT target_id, MAX(base_time) bt FROM {SCHEMA}.bot_det_result
                  WHERE model_id = :m AND target_id <> :t AND base_time >= :a AND base_time < :b GROUP BY target_id) x
              ON x.target_id = r.target_id AND x.bt = r.base_time
            WHERE r.model_id = :m""", p)}
    opened = {r["target_id"] for r in ds._q(
        f"SELECT target_id FROM {SCHEMA}.bot_det_alert WHERE model_id = :m AND target_id <> :t AND closed_at IS NULL", p)}
    return last, opened


async def _run_split(model, data, bases, kind):
    """알람별 판정 — 모델 대상 행(대표)은 매번, 알람별 행은 정상이 아닐 때와 정상으로 돌아온 첫 10분만 저장.
       알림은 알람마다(정상이 아니거나 알림이 열린 알람만 본다). 공통 지표 값이 없거나(데이터 부족) 대상 외면 알람별 행·알림을 건드리지 않는다."""
    last, opened = await asyncio.to_thread(_split_state, model, min(bases))
    if kind == "RECALC":
        def clear():
            with ds._tx() as conn:
                ds._exec(conn, f"""DELETE FROM {SCHEMA}.bot_det_result WHERE model_id = :m AND target_id <> :t
                                   AND base_time >= :a AND base_time <= :b""",
                         {"m": model["modelId"], "t": model["targetId"], "a": min(bases), "b": max(bases)})
        await asyncio.to_thread(clear)
    for base in bases:
        r, per = evaluate_split(model, data, base)
        shared_gap = r["level"] in ("NODATA", "SKIP") and not any(x["level"] not in ("NODATA", "SKIP") for _a, _n, x in per)
        rows = []
        if not shared_gap:
            for addr, _name, x in per:
                tgt = dc.alarm_target(model["plcCode"], addr)
                prev = last.get(tgt)
                if x["level"] != "NORMAL" or (prev is not None and prev != "NORMAL"):
                    rows.append((tgt, x))
                    last[tgt] = x["level"]
        await asyncio.to_thread(_store_results, model, base, r, datetime.now(), rows)
        if kind != "AUTO" or shared_gap:
            continue
        for addr, _name, x in per:
            tgt = dc.alarm_target(model["plcCode"], addr)
            if x["level"] == "NORMAL" and tgt not in opened:
                continue
            act = await asyncio.to_thread(_update_alert, model, base, x.get("value"), tgt)
            if act == "open":
                opened.add(tgt)
            elif act == "close":
                opened.discard(tgt)


async def _run_models(models, bases, kind, now) -> tuple:
    ok = fail = 0
    for model in models:
        try:
            art = None
            if model["method"] == "ISOLATION":
                try:
                    art = await asyncio.to_thread(load_artifact, model["modelId"])
                except DetError as e:
                    _errors[model["modelId"]] = (now, e.message)
                    print(f"[DET] 모델 {model['modelId']} 산출물 로드 실패: {e.kind}")
            if (model.get("rule") or {}).get("ruleType") == "DOWNTIME":
                # 12-29 파트 5 — 비가동 감지는 10분 실행에서만 비가동 이력을 쓴다(재계산은 건너뜀)
                if kind == "AUTO":
                    await downtime_run(model, now, max(bases))
                ok += 1
                _errors.pop(model["modelId"], None)
                continue
            data = await fetch(model, bases, now)
            if dc.split_alarm(model):
                await _run_split(model, data, bases, kind)
                ok += 1
                _errors.pop(model["modelId"], None)
                continue
            for base in bases:
                r = evaluate(model, data, base, art)
                await asyncio.to_thread(_store_results, model, base, r, datetime.now())
                if kind == "AUTO":
                    await asyncio.to_thread(_update_alert, model, base, r.get("value"), None, r.get("direction"),
                                            1 if r.get("oneShot") else None)
            if kind == "AUTO" and (model.get("rule") or {}).get("ruleType") == "PATTERN":
                try:
                    await pattern_close_runs(model, now)
                except Exception as e:  # noqa: BLE001 — 운전 결과 정리 실패가 판정을 막지 않게
                    print(f"[DET] 모델 {model['modelId']} 운전 결과 정리 실패: {type(e).__name__}")
            ok += 1
            if not (model["method"] == "ISOLATION" and model["modelId"] in _errors and art is None):
                _errors.pop(model["modelId"], None)
        except Exception as e:  # noqa: BLE001 — 한 모델 실패가 다른 모델에 번지지 않게
            fail += 1
            msg = e.message if isinstance(e, DetError) else f"판정 실패({type(e).__name__})"
            _errors[model["modelId"]] = (now, msg)
            print(f"[DET] 모델 {model['modelId']} 판정 실패: {type(e).__name__}")
    return ok, fail


def _db_lock():
    from sqlalchemy import text
    from app.core.db_query import engine
    conn = engine.connect()
    got = conn.execute(text("SELECT GET_LOCK('ez_bot_det_run', 0) AS g")).scalar()
    if not got:
        conn.close()
        return None
    return conn


def _db_unlock(conn):
    from sqlalchemy import text
    try:
        conn.execute(text("SELECT RELEASE_LOCK('ez_bot_det_run')"))
    finally:
        conn.close()


async def pattern_close_runs(model: dict, now: datetime, history=None) -> int:
    """12-28 파트 3 R3 — 끝난 운전(LOT)마다 한 줄 결과 INSERT (최근 PATTERN_RECOVER_H 시간, 모델 등록 뒤 끝난 운전만)
       · 종합 판정 = 운전 중 10분 판정의 가장 높은 단계(판정된 게 없으면 평가 불가, 패턴이 없으면 알 수 없는 패턴)
       · 항목 요약 = 1분 값으로 최대 편차·허용폭 밖 시간(분)
       · 알림: 운전 중 열린 알림이 있으면 그 알림에 묶고(열려 있으면 운전 끝 시각에 닫음), 없고 정상이 아니면 종합 알림 1건(열고 바로 닫음)
       history: 시험용 주입 {주소: [(epoch, 값)]}"""
    rl = model.get("rule") or {}
    fac = await asyncio.to_thread(ds.plc_fac, model["plcCode"])
    created = ds.parse_dt(model.get("createdAt"), "createdAt", {}) if model.get("createdAt") else None
    frm = now - timedelta(hours=ds.PATTERN_RECOVER_H)
    if created and created > frm:
        frm = created
    ends = await asyncio.to_thread(ds.ended_works, fac, frm, now)
    done = 0
    for w in ends:
        if await asyncio.to_thread(ds.pattern_run_exists, model["modelId"], w["lot_no"], w["work_strt"]):
            continue
        a, z = w["work_strt"], w["work_end"]
        ta, tz = dc.ts(a), dc.ts(z)
        wait_to = ta + int(rl.get("waitMin") or 0) * 60
        pvals = (await asyncio.to_thread(ds.pattern_values, fac, [w["ptrn_code"]])).get(w["ptrn_code"])
        its, inds = rl.get("items") or [], model["indicators"]
        items, note = [], None
        if pvals is None:
            overall, note = "UNKNOWN", "패턴 DB에서 이 패턴을 찾지 못해 평가하지 않았습니다."
        else:
            hist = history
            if hist is None:
                addrs = sorted({d["address"] for d in inds} | {it["svAddr"] for it in its if it.get("svAddr")})
                client = _client()
                try:
                    info = await client.find_plc(model["plcCode"])
                    hist = await _history_chunks(client, info["equipId"], addrs, a, z + timedelta(minutes=1), "1m") if info else {}
                finally:
                    await client.aclose()
            for i, it in enumerate(its):
                addr = inds[i]["address"] if i < len(inds) else None
                if it.get("source") == "PATTERN":
                    tv = pvals.get(it["col"])
                    tg_of = (lambda t, tv=tv: tv)
                else:
                    svp = hist.get(str(it.get("svAddr") or "").upper())
                    tg_of = (lambda t, svp=svp: dc.sv_at(svp, t, 3))
                sm = dc.summarize_item(hist.get(str(addr or "").upper()), tg_of, it.get("tol"), wait_to, tz)
                items.append({"label": it["label"], "unit": it.get("unit"), "tol": it.get("tol"),
                              "target": pvals.get(it["col"]) if it.get("source") == "PATTERN" else None, **sm})
            rows = await asyncio.to_thread(ds._q, f"""SELECT level_code FROM {SCHEMA}.bot_det_result WHERE model_id = :m AND target_id = :t
                                                      AND base_time > :a AND base_time <= :b""",
                                           {"m": model["modelId"], "t": model["targetId"], "a": a, "b": z + timedelta(minutes=dc.STEP_MIN)})
            overall = dc.run_overall([r["level_code"] for r in rows])
            if overall == "NOEVAL":
                note = "운전 중 판정된 값이 없어 평가하지 못했습니다(작업 시작 후 대기·값 없음)."
        ok_items = [x for x in items if x.get("maxDev") is not None]
        worst = max(ok_items, key=lambda x: abs(x["maxDev"])) if ok_items else None
        alert_id = await asyncio.to_thread(_bind_run_alert, model, a, z, overall)
        rid = await asyncio.to_thread(ds.save_pattern_run, {
            "m": model["modelId"], "t": model["targetId"], "f": fac, "l": w["lot_no"], "p": w["ptrn_code"], "s": a, "e": z,
            "o": overall, "wi": worst["label"] if worst else None, "wd": worst["maxDev"] if worst else None,
            "j": json.dumps(items, ensure_ascii=False), "n": note, "a": alert_id})
        done += 1 if rid else 0
    return done


def _hm(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%m-%d %H:%M")


async def downtime_run(model: dict, now: datetime, base: Optional[datetime] = None, data: Optional[dict] = None) -> dict:
    """12-29 파트 5 3단계 — 비가동 감지 → 비가동 이력(bot_prc_downtime) 자동 기록
       · 최근 BIT_LOOKBACK_D 일 비트 변화로 비가동 건을 다시 계산하고 DB 와 맞춘다(같은 구간을 다시 돌려도 중복 없음)
       · 새 건: 최소 지속을 넘긴 건만 INSERT(상태 자동 감지). 이미 있는 건은 종료 시각만 갱신
       · 지금 신호 값을 하나라도 못 읽으면(수집 끊김) 이번은 판정 불가 — 새로 기록하지도, 끝내지도 않는다
       · 알림은 만들지 않는다. 판정 결과 표에 한 줄(진행 중/가동 중/판정 불가)
       data: 시험용 주입 {"bit": {주소: [(epoch, 값)]}, "bitNow": {주소: bool}}"""
    rl = model.get("rule") or {}
    base = base or now
    sigs = [{"address": str(s.get("address") or (model["indicators"][i]["address"] if i < len(model["indicators"]) else "")).upper(),
             "label": s.get("label") or (model["indicators"][i].get("label") if i < len(model["indicators"]) else None),
             "when": s.get("when")} for i, s in enumerate(rl.get("signals") or [])]
    if data is None:
        data = await fetch(model, [base], now)
    out = {"inserted": 0, "ended": 0, "reopened": 0, "unknownStart": 0, "level": "NORMAL"}
    missing = [s["address"] for s in sigs if (data.get("bitNow") or {}).get(s["address"]) is None]
    if not sigs or missing:
        r = {"level": "NODATA", "value": None, "values": {},
             "detail": "판정 불가 — 지금 신호 값을 읽지 못했습니다(수집 끊김). 이 구간은 비가동으로 기록하지 않습니다."}
        await asyncio.to_thread(_store_results, model, base, r, datetime.now())
        return {**out, "level": "NODATA"}
    t1 = dc.ts(now)
    series = dict(data.get("bit") or {})
    for s in sigs:      # 지금 값이 마지막 변화와 다르면(아직 저장 전) 지금 시각에 한 점 더한다
        pts = sorted(series.get(s["address"]) or [])
        cur = bool(data["bitNow"][s["address"]])
        if not pts or bool(float(pts[-1][1])) != cur:
            pts.append((t1, 1.0 if cur else 0.0))
        series[s["address"]] = pts
    t0 = t1 - BIT_LOOKBACK_D * 86400
    segs = dc.dt_segments(series, sigs, rl.get("combine") or "OR", t0, t1)
    eps = dc.dt_episodes(segs, t1, rl.get("minMin"), rl.get("mergeMin"), rl.get("endMin"))
    created = ds.parse_dt(model.get("createdAt"), "createdAt", {}) if model.get("createdAt") else None
    low = now - timedelta(hours=ds.DT_RECOVER_H)
    if created and created > low:
        low = created
    lo = dc.ts(low)
    eps = [e for e in eps if e["end"] is None or e["end"] >= lo]
    rows = await asyncio.to_thread(ds.downtime_rows, model["targetId"], now - timedelta(days=BIT_LOOKBACK_D + 1))
    by_start = {r["started_at"].replace(microsecond=0): r for r in rows}
    fac = None
    for e in eps:
        s_dt = datetime.fromtimestamp(int(e["start"]))
        e_dt = datetime.fromtimestamp(int(e["end"])) if e["end"] is not None else None
        r = by_start.get(s_dt)
        if r is None and e["start"] <= t0 + 1:
            # 읽은 범위 처음부터 비가동 — 실제 시작을 모른다. 이미 기록된(겹치는) 건이면 그 건에 잇고, 없으면 기록하지 않는다(가짜 시작 시각 금지)
            cand = [x for x in rows if x["started_at"] <= s_dt and (x["ended_at"] is None or x["ended_at"] >= s_dt)]
            if not cand:
                out["unknownStart"] += 1
                e["unknown"] = True
                continue
            r = cand[-1]
        if r:
            cur_end = r["ended_at"].replace(microsecond=0) if r["ended_at"] else None
            if cur_end != e_dt:
                await asyncio.to_thread(ds.set_downtime_end, r["dt_id"], e_dt)
                out["ended" if e_dt else "reopened"] += 1
            continue
        if fac is None:
            fac = await asyncio.to_thread(ds.plc_fac, model["plcCode"])
        sj = [{"address": s["address"], "label": s["label"], "when": s["when"], "value": dc._bit_at(series.get(s["address"]), e["start"])}
              for s in sigs]
        rid = await asyncio.to_thread(ds.insert_downtime, {
            "m": model["modelId"], "t": model["targetId"], "f": fac, "s": s_dt, "e": e_dt,
            "j": json.dumps(sj, ensure_ascii=False), "p": "Y" if dc.plan_hit(s_dt, rl.get("plans")) else "N"})
        out["inserted"] += 1 if rid else 0
    open_ep = next((e for e in reversed(eps) if e["end"] is None), None)
    if open_ep:
        mins = round((t1 - open_ep["start"]) / 60)
        det = (f"비가동 진행 중 — {BIT_LOOKBACK_D}일 넘게 이어져 시작 시각을 몰라 기록하지 않았습니다." if open_ep.get("unknown")
               else f"비가동 진행 중 — {_hm(open_ep['start'])}부터 {mins}분")
        val = float(mins)
    else:
        last = eps[-1] if eps else None
        det = "가동 중" + (f" — 최근 비가동 {_hm(last['start'])} ~ {_hm(last['end'])}" if last else "")
        val = 0.0
    await asyncio.to_thread(_store_results, model, base, {"level": "NORMAL", "value": val, "values": {}, "detail": det}, datetime.now())
    return {**out, "detail": det}


def _bind_run_alert(model, a, z, overall) -> Optional[int]:
    """운전 중 열린 알림이 있으면 그 알림(열려 있으면 운전 끝에 닫음), 없고 정상이 아니면 종합 알림 1건(바로 닫힘)"""
    got = ds._q(f"""SELECT alert_id, closed_at FROM {SCHEMA}.bot_det_alert WHERE model_id = :m AND target_id = :t
                    AND opened_at <= :z AND (closed_at IS NULL OR closed_at > :a) ORDER BY alert_id DESC LIMIT 1""",
                {"m": model["modelId"], "t": model["targetId"], "a": a, "z": z})
    if got:
        if got[0]["closed_at"] is None:
            with ds._tx() as conn:
                ds._exec(conn, f"UPDATE {SCHEMA}.bot_det_alert SET closed_at = :z WHERE alert_id = :i", {"z": z, "i": got[0]["alert_id"]})
        return got[0]["alert_id"]
    if overall not in ("OBSERVE", "CAUTION", "WARNING"):
        return None
    with ds._tx() as conn:
        return ds._exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_alert (model_id, target_id, level_code, peak_level, opened_at, closed_at)
                                  VALUES (:m, :t, :l, :l, :z, :z)""",
                        {"m": model["modelId"], "t": model["targetId"], "l": overall, "z": z}).lastrowid


async def run_once(base: datetime, kind="AUTO", models=None, bases=None) -> dict:
    """한 번 실행 — 사건 가져오기 → 모델별 판정·저장 → 알림 → 자동 판정 → 실행 로그"""
    ds.sync_step()
    if _lock.locked():
        raise DetError(409, "busy", "이미 실행 중입니다.")
    async with _lock:
        conn = await asyncio.to_thread(_db_lock)
        if conn is None:
            raise DetError(409, "busy", "다른 서버에서 실행 중입니다.")
        started, now = datetime.now(), datetime.now()
        msgs = []
        try:
            if kind == "AUTO":
                try:
                    n = await import_alarm_events(now)
                    if n:
                        msgs.append(f"문제 발생 {n}건")
                except Exception as e:  # noqa: BLE001
                    msgs.append(f"문제 발생 가져오기 실패({type(e).__name__})")
            models = models if models is not None else await asyncio.to_thread(ds.active_models)
            ok, fail = await _run_models(models, bases or [base], kind, now)
            if kind == "AUTO" and base.minute == 0:
                # 12-28 후속 3 — 추론모델(부스팅) 운영 예측: 정시마다 직전 1시간. 결과·알림은 같은 표(감지 화면에 함께 보임)
                try:
                    from app.core import ai_model_runner as air
                    br = await air.run_hour(base, now)
                    if br["models"]:
                        msgs.append(f"부스팅 예측 {br['ok']}/{br['models']}" + (f" · 실패 {br['fail']}" if br["fail"] else "")
                                    + (f" · 부스팅 자동 판정 {br['judged']}건" if br["judged"] else ""))
                except Exception as e:  # noqa: BLE001
                    msgs.append(f"부스팅 예측 실패({type(e).__name__})")
            if kind == "AUTO":
                # 12-29 파트 4 5b — 배치 단위 운영 예측(값 예측: 끝난 배치마다 경도 예측·알림·최종 검사로 자동 판정)
                try:
                    from app.core import ai_model_runner as air
                    for code, tr in (await air.run_tick(now)).items():
                        if tr.get("error"):
                            msgs.append(f"{code} 운영 예측 실패({tr['error']})")
                        elif tr.get("batches") or tr.get("judged") or tr.get("fail"):
                            msgs.append(f"값 예측 배치 {tr.get('batches', 0)}건" + (f" · 알림 {tr['alerts']}건" if tr.get("alerts") else "")
                                        + (f" · 자동 판정 {tr['judged']}건" if tr.get("judged") else "")
                                        + (f" · 실패 {tr['fail']}" if tr.get("fail") else ""))
                except Exception as e:  # noqa: BLE001
                    msgs.append(f"배치 운영 예측 실패({type(e).__name__})")
            if kind == "AUTO":
                try:
                    j = await asyncio.to_thread(judge_pending, now)
                    if j:
                        msgs.append(f"자동 판정 {j}건")
                except Exception as e:  # noqa: BLE001
                    msgs.append(f"자동 판정 실패({type(e).__name__})")
            if fail:
                msgs.append("실패: " + ", ".join(f"{m['modelName']}" for m in models if m["modelId"] in _errors)[:300])
            with ds._tx() as c:
                ds._exec(c, f"""INSERT INTO {SCHEMA}.bot_det_run_log (base_time, run_kind, started_at, ended_at, model_cnt, ok_cnt, fail_cnt, message)
                                VALUES (:b, :k, :s, NOW(), :n, :o, :f, :msg)""",
                         {"b": base, "k": kind, "s": started, "n": len(models), "o": ok, "f": fail, "msg": " · ".join(msgs)[:500] or None})
            if kind == "AUTO":
                _last_run.update(base=base, at=datetime.now())
            return {"baseTime": ds._s(base), "models": len(models), "ok": ok, "fail": fail, "message": " · ".join(msgs)}
        finally:
            await asyncio.to_thread(_db_unlock, conn)


async def recalc(body: dict, user) -> dict:
    """수동 재계산 — 기간 최대 24시간. 결과·지표 값만 다시 쓴다(알림은 10분 실행에서만 만든다)"""
    e = {}
    a, b = ds.parse_dt(body.get("from"), "from", e), ds.parse_dt(body.get("to"), "to", e)
    if e:
        raise DetError(400, "validation", "재계산 기간을 입력하세요.", e)
    if a >= b:
        raise DetError(400, "validation", "시작은 끝보다 앞이어야 합니다.", {"from": "시작은 끝보다 앞이어야 합니다."})
    if b - a > timedelta(hours=RECALC_MAX_H):
        raise DetError(400, "validation", f"재계산은 최대 {RECALC_MAX_H}시간입니다.", {"to": f"최대 {RECALC_MAX_H}시간"})
    if b > datetime.now():
        b = dc.floor_base(datetime.now())
    bases = dc.base_times(a, b)
    if not bases:
        raise DetError(400, "validation", "기간 안에 10분 기준 시각이 없습니다.")
    mid = body.get("modelId")
    models = [await asyncio.to_thread(ds.get_model, int(mid))] if mid else await asyncio.to_thread(ds.active_models)
    r = await run_once(bases[-1], "RECALC", models, bases)
    return {**r, "bases": len(bases), "from": ds._s(bases[0]), "to": ds._s(bases[-1])}


# =============================================
# 사건 — 수집기 ALARM 태그 전부
# =============================================
def alarm_events(points) -> list:
    """수집기 ALARM 점 [(epoch, 1|2|3)] → [(시작, 끝|None)] — 1 발생 → 2 해제. 3(시작 때 이미 켜짐)은 시작 시각을 몰라 뺀다"""
    out, open_at = [], None
    for t, v in sorted(points or []):
        try:
            v = int(float(v))
        except (TypeError, ValueError):
            continue
        if v == 1 and open_at is None:
            open_at = t
        elif v == 2 and open_at is not None:
            out.append((open_at, t))
            open_at = None
        elif v == 3:
            open_at = None
    if open_at is not None:
        out.append((open_at, None))
    return out


async def import_alarm_events(now: Optional[datetime] = None) -> int:
    from app.core.bigdata_client import BigDataError
    now = now or datetime.now()
    plcs = ds._q(f"""SELECT plc_code, plc_name FROM {SCHEMA}.bot_adm_plc WHERE use_yn = 'Y' AND UPPER(value_source) = 'BIGDATA'""")
    client = _client()
    total = 0
    skip = event_skip_ranges()
    try:
        for p in plcs:
            info = await client.find_plc(p["plc_code"])
            if not info:
                continue
            tags = [t for t in await client.tags(info["equipId"]) if str(t.get("storeMode") or "").upper() == "ALARM"]
            if not tags:
                continue
            last = ds._q(f"""SELECT MAX(started_at) AS t FROM {SCHEMA}.bot_det_event WHERE target_id = :t AND source = 'COLLECTOR'""",
                         {"t": p["plc_code"]})[0]["t"]
            # 열려 있던 사건이 닫히도록 마지막 발생보다 하루 앞부터 다시 읽는다(중복은 유일 키가 막는다)
            frm = max(now - timedelta(days=EVENT_FIRST_D), (last - timedelta(days=1)) if last else now - timedelta(days=EVENT_FIRST_D))
            names = {str(t["address"]).upper(): (t.get("description") or t.get("name") or "") for t in tags}
            series = {}
            for back_from in (frm, max(frm, now - timedelta(days=1)), now - timedelta(hours=2)):
                try:
                    series = await _history_chunks(client, info["equipId"], sorted(names), back_from, now + timedelta(minutes=1))
                    break
                except BigDataError as e:
                    if e.kind != "bad_request":
                        raise
            rows = []
            for a, pts in series.items():
                for s, e_ in alarm_events(pts):
                    if in_skip(datetime.fromtimestamp(s), skip):
                        continue
                    rows.append({"t": p["plc_code"], "a": datetime.fromtimestamp(s), "b": datetime.fromtimestamp(e_) if e_ else None,
                                 "r": f"{p['plc_code']}:{a}:{int(s * 1000)}", "addr": a, "title": str(names.get(a) or a)[:200]})
            if rows:
                # 이미 있는 사건은 끝 시각만 채운다 — 드라이버가 바뀐 행이 없어도 1을 돌려줄 수 있어
                # rowcount 로 세지 않고, 미리 읽은 출처 키로 "새로 들어온 건"만 센다.
                have = {x["source_ref"] for x in ds._q(
                    f"SELECT source_ref FROM {SCHEMA}.bot_det_event WHERE source = 'COLLECTOR' AND target_id = :t AND started_at >= :a",
                    {"t": p["plc_code"], "a": min(r["a"] for r in rows).replace(microsecond=0) - timedelta(seconds=1)})}
                with ds._tx() as conn:
                    for r in rows:
                        ds._exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_event (target_id, event_type, started_at, ended_at, source,
                                     source_ref, address, title, confirmed_yn, created_at)
                                     VALUES (:t, 'PLC_ALARM', :a, :b, 'COLLECTOR', :r, :addr, :title, 'Y', NOW())
                                     ON DUPLICATE KEY UPDATE ended_at = COALESCE(VALUES(ended_at), ended_at)""", r)
                        total += 0 if r["r"] in have else 1
    finally:
        await client.aclose()
    return total


def judge_pending(now: Optional[datetime] = None) -> int:
    """자동 판정 — 판정 전(PENDING) 알림마다 같은 대상 사건을 본다"""
    now = now or datetime.now()
    hours = judge_hours()
    rows = ds._q(f"""SELECT alert_id, target_id, opened_at FROM {SCHEMA}.bot_det_alert x WHERE auto_judge = 'PENDING'
                     AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.bot_ai_model m WHERE m.model_id = x.model_id AND m.algo_type = 'BOOSTING')
                     ORDER BY alert_id LIMIT 2000""")    # 부스팅 알림은 ai_model_runner.judge_pending(예측 기간 규칙)
    n = 0
    for r in rows:
        plc, addr = dc.parse_target(r["target_id"])      # 알람별 알림은 그 알람 사건만 적중으로 본다
        evs = ds._q(f"""SELECT event_id, started_at FROM {SCHEMA}.bot_det_event WHERE target_id = :t
                        {'AND UPPER(address) = :ad' if addr else ''}
                        AND started_at >= :a AND started_at <= :b ORDER BY started_at LIMIT 1""",
                    {"t": plc, "ad": addr, "a": r["opened_at"], "b": r["opened_at"] + timedelta(hours=hours)})
        res = dc.judge(dc.ts(r["opened_at"]), [dc.ts(e["started_at"]) for e in evs], dc.ts(now), hours)
        if not res:
            continue
        with ds._tx() as conn:
            ds._exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET auto_judge = :j, auto_judged_at = NOW(), hit_event_id = :e
                               WHERE alert_id = :i""", {"j": res[0], "e": evs[0]["event_id"] if res[0] == "HIT" else None,
                                                         "i": r["alert_id"]})
        n += 1
    return n


# =============================================
# 현황 · 루프
# =============================================
def status() -> dict:
    lst = ds.list_models()["items"]
    for it in lst:
        er = _errors.get(it["modelId"])
        it["lastError"] = er[1] if er else None
        it["lastErrorAt"] = ds._s(er[0]) if er else None
        it["nodata"] = it.get("lastLevel") == "NODATA"
    return {"items": lst, "enabled": (_cfg(CFG_ENABLED, "Y") or "Y").upper() == "Y", "judgeHours": judge_hours(),
            "stepMin": ds.sync_step(), "stepChoices": list(dc.STEP_CHOICES), "delaySec": _delay(),
            "lastBase": ds._s(_last_run["base"]), "lastRunAt": _last_run["at"].strftime("%Y-%m-%d %H:%M:%S") if _last_run["at"] else None,
            "runs": ds.run_logs(20)}


def _delay() -> int:
    try:
        return max(0, min(300, int(_cfg(CFG_DELAY, "60"))))
    except (TypeError, ValueError):
        return 60


_wake = None     # 2026-12-24 판정 주기를 바꾸면 기다리던 잠을 깨워 새 주기로 다시 잡는다


def wake():
    if _wake is not None:
        _wake.set()


async def det_loop():
    global _wake
    _wake = asyncio.Event()
    """10분마다 — 기준 시각 + 지연(기본 60초)에 실행. 서버가 멈췄던 구간은 따라잡지 않는다"""
    print("[DET] 감지 모델 판정 루프 시작")
    while True:
        ds.sync_step()          # 2026-12-24 판정 주기 = 설정 DET_STEP_MIN (5·10·15·30분, 기본 10)
        now = datetime.now()
        base = dc.floor_base(now)
        run_at = base + timedelta(seconds=_delay())
        if run_at <= now:
            base += timedelta(minutes=dc.STEP_MIN)
            run_at = base + timedelta(seconds=_delay())
        try:
            await asyncio.wait_for(_wake.wait(), timeout=max(1.0, (run_at - datetime.now()).total_seconds()))
            _wake.clear()
            continue        # 주기가 바뀜 → 기준 시각을 새로 잡는다
        except asyncio.TimeoutError:
            pass
        try:
            if (_cfg(CFG_ENABLED, "Y") or "Y").upper() != "Y":
                continue
            r = await run_once(base)
            print(f"[DET] {r['baseTime']} 모델 {r['models']}개 · 성공 {r['ok']} · 실패 {r['fail']}" + (f" · {r['message']}" if r["message"] else ""))
        except DetError as e:
            print(f"[DET] 실행 건너뜀: {e.message}")
        except Exception as e:  # noqa: BLE001
            print(f"[DET] 실행 실패: {type(e).__name__}")
