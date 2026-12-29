"""
ai_value_runner.py — 값 예측(경도) 운영 예측과 결과 저장 (2026-12-29 파트 4 단계 5b, 요청서 3-5)

  언제: 감지 판정 루프(det_runner.run_once, AUTO, 10분마다)가 run_tick 을 부른다.
        운영 버전이 있는 사용 중 값 예측 모델마다, 최근 LOOKBACK_HOURS 안에 끝난 배치 중
        끝난 지 SETTLE_MIN 분이 지났고 아직 결과가 없는 배치를 예측한다(배치 종료 직후 온도 기록이 다 들어올 시간).
  어떻게: 저장된 입력 항목 목록·순서(input_json.features)로 입력을 만든다.
    · 항목이 지금 설비의 지표 목록에 없으면 예측하지 않고 INPUT_MISMATCH(입력 항목 불일치), 모델 상태도 INPUT_MISMATCH.
    · 온도 기록 부족·지표 값 없음이면 예측하지 않고 NODATA.
    · 지표 값이 학습 범위(input_json.ranges) 밖이면 예측값은 참고로만 저장하고 OUT_OF_RANGE, 알림 없음.
    · 단계 = 예측값과 규격(그 제품 최근 최종 검사 행의 상·하한) + 여유선. 규격 경계까지 남은 거리 < 여유선이면 그 단계
      (여유선 0 = 규격 밖). 여유선이 비어 있으면 단계는 정상, 알림 없음.
  저장: bot_ai_value_result — INSERT 전용(UNIQUE 모델+배치). 실제 경도는 쓰지 않는다(화면에서 최종 검사와 연결해 읽기만).
  알림: 감지 알림 표(bot_det_alert)에 배치마다 한 건(주의 이상, 범위 안일 때). 대상 = 모델 대상(설비:제품), 시각 = 배치 종료.
        최종 검사가 들어오면 닫고 자동 판정: 실제값이 규격 밖 = 적중, 규격 안 = 미적중.
        JUDGE_DAYS 일 안에 검사가 없으면 판정 전 그대로 닫는다.
  ⚠️ 배치·검사·온도·품번 표는 읽기만. 사용자 문구에 경로·SQL·주소를 넣지 않는다.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Optional

from app.core import ai_value_data as vd

log = logging.getLogger("ai_models")
SCHEMA = "ez_bot_mes"
LOOKBACK_HOURS = 24      # 이 시간 안에 끝난 배치만(운영 적용 직후 오래된 배치를 몰아 예측하지 않게)
SETTLE_MIN = 10          # 배치가 끝나고 이 시간(분)이 지나야 예측(온도 기록이 다 들어오도록)
MAX_PER_TICK = 50        # 한 번에 모델마다 최대 배치 수
JUDGE_DAYS = 7           # 알림을 연 뒤 이 기간 안에 최종 검사가 없으면 판정 전으로 닫는다
LEVEL_ORDER = ("WARNING", "CAUTION", "OBSERVE")       # 심각 → 경고 → 주의 (여유선이 작을수록 높은 단계)
STATUS_NAMES = {"OK": "정상 예측", "OUT_OF_RANGE": "학습 범위 밖", "INPUT_MISMATCH": "입력 항목 불일치", "NODATA": "기록 부족"}
_RESULT_SQL = f"""INSERT INTO {SCHEMA}.bot_ai_value_result
  (model_id, version_id, target_id, work_code, lot_no, work_end, measure_code, pred_at, pred_value, spec_lo, spec_hi,
   level_code, status_code, mismatch_yn, out_of_range_yn, detail_text, alert_id)
  VALUES (:m, :v, :t, :w, :lot, :we, :ms, :pa, :pv, :lo, :hi, :l, :s, :mm, :oor, :d, :a)"""


# =============================================
# 순수 계산 (시험 대상)
# =============================================
def _g(v):
    return f"{round(float(v), 2):g}"


def margins_of(model: dict) -> dict:
    """모델 알림 기준 → {단계: 여유선}. 비운 단계는 없음"""
    return {t["level"]: float(t["margin"]) for t in model.get("thresholds") or [] if t.get("margin") is not None}


def level_of(pred: float, spec: Optional[dict], margins: dict) -> tuple:
    """예측값 → (단계, 남은 거리 문구). 규격 경계까지 남은 거리(밖이면 음수) < 여유선 이면 그 단계, 가장 높은 단계부터.
       규격 숫자가 없거나 여유선이 없으면 정상."""
    lo, hi = (spec or {}).get("lo"), (spec or {}).get("hi")
    sides = []
    if lo is not None:
        sides.append((pred - lo, "하한"))
    if hi is not None:
        sides.append((hi - pred, "상한"))
    if not sides:
        return "NORMAL", "규격 숫자가 없어 단계를 정하지 않았습니다"
    dist, side = min(sides)
    near = f"규격 밖({side} 쪽 {_g(-dist)})" if dist < 0 else f"{side}까지 {_g(dist)}"
    for lv in LEVEL_ORDER:
        mg = margins.get(lv)
        if mg is not None and dist < mg:
            return lv, near
    return "NORMAL", near


def out_of_range(x: dict, ranges: dict, names: dict) -> list:
    """학습 범위 밖 지표 → ['침탄 평균 (학습 920~930, 현재 945)', ...]"""
    out = []
    for f, r in (ranges or {}).items():
        v, lo, hi = x.get(f), (r or {}).get("min"), (r or {}).get("max")
        if v is None or lo is None or hi is None:
            continue
        if v < lo or v > hi:
            out.append(f"{names.get(f, f)} (학습 {_g(lo)}~{_g(hi)}, 현재 {_g(v)})")
    return out


def evaluate(saved: list, ranges: dict, catalog: set, batch: dict, spec: Optional[dict], margins: dict,
             predict_fn, names: dict, unit: str = "") -> dict:
    """배치 한 건 → {level, status, value, detail, mismatch, oor}. DB 없이(시험 대상).
       saved = 저장된 입력 항목(순서), catalog = 지금 설비에서 만들 수 있는 지표 코드, batch = {x, cover}."""
    from app.core import ai_feature_usage as fu
    gone = [f for f in saved if f not in catalog]
    if gone or not saved:
        return {"level": "NODATA", "status": "INPUT_MISMATCH", "value": None, "mismatch": gone or ["-"], "oor": [],
                "detail": f"{fu.INPUT_MISMATCH_TEXT} — 학습 때 쓴 입력 항목을 지금 만들 수 없어 예측하지 않았습니다. 다시 학습하세요."}
    x = batch.get("x") or {}
    if batch.get("cover", 1.0) < vd.MIN_COVER and any(f != vd.DUR for f in saved):
        return {"level": "NODATA", "status": "NODATA", "value": None, "mismatch": [], "oor": [],
                "detail": f"온도 기록이 부족해 예측하지 않았습니다(배치 시간의 {round(batch.get('cover', 0) * 100)}%만 기록)."}
    empty = [f for f in saved if x.get(f) is None]
    if empty:
        nm = ", ".join(names.get(f, f) for f in empty[:3])
        return {"level": "NODATA", "status": "NODATA", "value": None, "mismatch": [], "oor": [],
                "detail": f"지표 값이 없어 예측하지 않았습니다({nm})."}
    v = round(float(predict_fn([[x[f] for f in saved]])[0]), 3)
    lv, near = level_of(v, spec, margins)
    lo, hi = (spec or {}).get("lo"), (spec or {}).get("hi")
    spec_txt = f"규격 {_g(lo) if lo is not None else ''}~{_g(hi) if hi is not None else ''}" if (lo is not None or hi is not None) else ""
    head = f"예측 {_g(v)}{(' ' + unit) if unit else ''}" + (f" · {spec_txt}" if spec_txt else "") + f" · {near}"
    oor = out_of_range(x, ranges, names)
    if oor:
        return {"level": lv, "status": "OUT_OF_RANGE", "value": v, "mismatch": [], "oor": oor,
                "detail": f"학습 범위 밖: {', '.join(oor[:3])}{' 외' if len(oor) > 3 else ''} — 예측값은 참고용, 알림 없음. {head}"}
    return {"level": lv, "status": "OK", "value": v, "mismatch": [], "oor": [],
            "detail": head + ("" if margins else " (여유선 없음 — 알림 없음)")}


def judge_actual(y: Optional[float], lo, hi) -> Optional[str]:
    """알림 자동 판정 — 실제값이 규격 밖이면 적중(HIT), 안이면 미적중(MISS), 실제값 없으면 None"""
    if y is None:
        return None
    if (lo is not None and y < lo) or (hi is not None and y > hi):
        return "HIT"
    return "MISS"


# =============================================
# DB
# =============================================
def _st():
    from app.core import ai_model_store as store
    return store


def operating() -> list:
    """운영 중 값 예측 모델 — (모델, 운영 버전 행). 예측 종류 구분은 버전 저장 내용(input_json.kind)으로"""
    store = _st()
    rows = store._q(f"""SELECT m.model_id, v.* FROM {SCHEMA}.bot_ai_model m
                        JOIN {SCHEMA}.bot_ai_model_version v ON v.model_id = m.model_id AND v.status = 'ACTIVE'
                        WHERE m.del_yn = 'N' AND m.use_yn = 'Y' AND m.algo_type = 'BOOSTING' AND m.pred_kind = 'VALUE'
                        ORDER BY m.model_id""")
    out = []
    for r in rows:
        m = store.get_model(r["model_id"])
        if m:
            out.append((m, r))
    return out


def _input(r) -> dict:
    try:
        return json.loads(r.get("input_json") or "{}") or {}
    except ValueError:
        return {}


def pending_batches(m: dict, now: datetime) -> list:
    """예측할 배치 — 최근 LOOKBACK_HOURS 안에 끝났고, 끝난 지 SETTLE_MIN 분 지났고, 아직 결과가 없는 배치"""
    store = _st()
    fac, prod = vd.parse_target(m["targetId"])
    return store._q(f"""SELECT w.work_code FROM {SCHEMA}.bot_prc_work w
                        WHERE w.fac_code = :f AND w.prod_code = :p AND w.work_end IS NOT NULL AND w.work_strt IS NOT NULL
                          AND w.work_end > w.work_strt AND w.work_end >= :a AND w.work_end <= :b
                          AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.bot_ai_value_result r
                                          WHERE r.model_id = :m AND r.work_code = w.work_code)
                        ORDER BY w.work_end LIMIT {MAX_PER_TICK}""",
                    {"f": fac, "p": prod, "a": now - timedelta(hours=LOOKBACK_HOURS), "b": now - timedelta(minutes=SETTLE_MIN),
                     "m": m["modelId"]})


def _save(m, r, bt, res, spec, measure, now) -> Optional[int]:
    """결과 한 줄 INSERT(+ 주의 이상·범위 안이면 알림 INSERT). 이미 있으면(동시 실행) 아무것도 안 함 → None"""
    store = _st()
    alert = res["status"] == "OK" and res["level"] in LEVEL_ORDER
    with store._tx() as conn:
        dup = store._exec(conn, f"SELECT 1 FROM {SCHEMA}.bot_ai_value_result WHERE model_id = :m AND work_code = :w FOR UPDATE",
                          {"m": m["modelId"], "w": bt["workCode"]}).first()
        if dup:
            return None
        aid = None
        if alert:
            aid = store._exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_alert (model_id, target_id, level_code, peak_level, opened_at, last_value)
                                        VALUES (:m, :t, :l, :l, :b, :v)""",
                              {"m": m["modelId"], "t": m["targetId"], "l": res["level"], "b": bt["end"], "v": res["value"]}).lastrowid
        store._exec(conn, _RESULT_SQL, {
            "m": m["modelId"], "v": r["version_id"], "t": m["targetId"], "w": bt["workCode"], "lot": bt.get("lotNo"),
            "we": bt["end"], "ms": measure, "pa": now, "pv": res["value"],
            "lo": (spec or {}).get("lo"), "hi": (spec or {}).get("hi"), "l": res["level"], "s": res["status"],
            "mm": "Y" if res["mismatch"] else "N", "oor": "Y" if res["oor"] else "N",
            "d": (res["detail"] or "")[:500], "a": aid})
    return aid or 0


def run_model(m: dict, r: dict, now: datetime) -> dict:
    """한 모델 — 예측할 배치마다 예측·저장. → {done, alerts, mismatch}"""
    from app.core import ai_model_runner as air
    from app.core import ai_model_train as trainer
    from app.core import ai_value_train as vt
    todo = pending_batches(m, now)
    if not todo:
        return {"done": 0, "alerts": 0, "mismatch": False}
    inp = _input(r)
    saved, ranges = list(inp.get("features") or []), inp.get("ranges") or {}
    measure = (m.get("value") or {}).get("measure") or inp.get("measure")
    unit = (vd.MEASURES.get(measure) or {}).get("unit", "")
    fac, _p = vd.parse_target(m["targetId"])
    cat = vd.feature_catalog(fac)
    names = {c["code"]: c["name"] for c in cat}
    codes = {c["code"] for c in cat}
    obj = air._artifact(r)
    spec = vd.spec_of(m["targetId"], measure)
    margins = margins_of(m)
    want = {x["work_code"] for x in todo}
    data = vd.load_batches(m["targetId"], measure, now - timedelta(hours=LOOKBACK_HOURS) - timedelta(minutes=1), now,
                           [f for f in saved if f in codes])
    done = alerts = 0
    mismatch = False
    for bt in data["batches"]:
        if bt["workCode"] not in want:
            continue
        res = evaluate(saved, ranges, codes, bt, spec, margins, lambda X: vt.predict(obj["model"], X), names, unit)
        aid = _save(m, r, bt, res, spec, measure, now)
        if aid is None:
            continue
        done += 1
        alerts += 1 if aid else 0
        mismatch = mismatch or bool(res["mismatch"])
    if mismatch:
        log.warning("값 예측 입력 항목 불일치 model=%s v=%s", m["modelId"], r["version_no"])
        if m["status"] != "INPUT_MISMATCH":
            trainer._set_status(m["modelId"], "INPUT_MISMATCH")
    elif done and m["status"] == "INPUT_MISMATCH":
        store = _st()
        with store._tx() as conn:
            air._ok_status(conn, m["modelId"])
    return {"done": done, "alerts": alerts, "mismatch": mismatch}


def judge_alerts(now: datetime) -> int:
    """값 예측 알림 — 최종 검사가 들어오면 닫고 자동 판정(규격 밖 = 적중). JUDGE_DAYS 일 지나도 없으면 판정 전으로 닫는다."""
    store = _st()
    rows = store._q(f"""SELECT x.alert_id, x.opened_at, x.closed_at, r.work_code, r.measure_code, r.spec_lo, r.spec_hi
                        FROM {SCHEMA}.bot_det_alert x JOIN {SCHEMA}.bot_ai_value_result r ON r.alert_id = x.alert_id
                        WHERE x.auto_judge = 'PENDING' AND (x.closed_at IS NULL OR x.opened_at >= :a)
                        ORDER BY x.alert_id LIMIT 2000""", {"a": now - timedelta(days=JUDGE_DAYS)})
    n = 0
    for x in rows:
        m = vd.MEASURES.get(x["measure_code"])
        if not m:
            continue
        sp = store._q(f"""SELECT s.{m['col']} AS y, s.insp_dt FROM {SCHEMA}.bot_prc_spc s
                          WHERE s.work_code = :w AND s.insp_type = :k AND s.use_yn = 'Y' ORDER BY s.insp_dt DESC LIMIT 1""",
                      {"w": x["work_code"], "k": vd.FINAL})
        y = vd._f(sp[0]["y"]) if sp else None
        j = judge_actual(y, x.get("spec_lo"), x.get("spec_hi"))
        with store._tx() as conn:
            if j:
                store._exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET auto_judge = :j, auto_judged_at = :n,
                                      closed_at = COALESCE(closed_at, :c) WHERE alert_id = :i""",
                            {"j": j, "n": now, "c": sp[0].get("insp_dt") or now, "i": x["alert_id"]})
                n += 1
            elif x.get("closed_at") is None and x["opened_at"] < now - timedelta(days=JUDGE_DAYS):
                store._exec(conn, f"UPDATE {SCHEMA}.bot_det_alert SET closed_at = :n WHERE alert_id = :i",
                            {"n": now, "i": x["alert_id"]})
    return n


async def run_tick(now: datetime) -> dict:
    """감지 판정 루프 한 번 — 운영 중 값 예측 모델마다 끝난 배치 예측, 그 뒤 알림 자동 판정"""
    items = await asyncio.to_thread(operating)
    ok = fail = done = alerts = 0
    for m, r in items:
        try:
            res = await asyncio.to_thread(run_model, m, r, now)
            ok += 1
            done += res["done"]
            alerts += res["alerts"]
        except Exception as e:  # noqa: BLE001 — 한 모델 실패가 다른 모델에 번지지 않게
            fail += 1
            log.warning("값 예측 운영 예측 실패 model=%s: %s", m["modelId"], type(e).__name__)
    judged = 0
    try:
        judged = await asyncio.to_thread(judge_alerts, now)
    except Exception as e:  # noqa: BLE001
        log.warning("값 예측 알림 자동 판정 실패: %s", type(e).__name__)
    return {"models": len(items), "ok": ok, "fail": fail, "batches": done, "alerts": alerts, "judged": judged}


# =============================================
# 화면 조회
# =============================================
def oper_view(m: dict) -> dict:
    """모델 편집 창 — 최근 배치 예측 결과(실제값은 최종 검사에서 읽어 붙임) + 최근 알림 + 아직 예측 안 한 최근 배치 수"""
    from app.core import det_calc as dc
    store = _st()
    measure = (m.get("value") or {}).get("measure")
    mi = vd.MEASURES.get(measure) or {}
    col = mi.get("col")
    act = m.get("activeVersion")
    res = store._q(f"""SELECT r.*, v.version_no,
                              (SELECT s.{col} FROM {SCHEMA}.bot_prc_spc s WHERE s.work_code = r.work_code AND s.insp_type = :k
                                 AND s.use_yn = 'Y' ORDER BY s.insp_dt DESC LIMIT 1) AS actual
                       FROM {SCHEMA}.bot_ai_value_result r
                       LEFT JOIN {SCHEMA}.bot_ai_model_version v ON v.version_id = r.version_id
                       WHERE r.model_id = :m ORDER BY r.work_end DESC, r.result_id DESC LIMIT 50""",
                   {"m": m["modelId"], "k": vd.FINAL}) if col else []
    al = store._q(f"""SELECT x.alert_id, x.level_code, x.opened_at, x.closed_at, x.last_value, x.auto_judge, r.work_code, r.lot_no
                      FROM {SCHEMA}.bot_det_alert x LEFT JOIN {SCHEMA}.bot_ai_value_result r ON r.alert_id = x.alert_id
                      WHERE x.model_id = :m ORDER BY x.alert_id DESC LIMIT 10""", {"m": m["modelId"]})
    waiting = 0
    if act is None:
        fac, prod = vd.parse_target(m["targetId"])
        w = store._q(f"""SELECT COUNT(*) c FROM {SCHEMA}.bot_prc_work WHERE fac_code = :f AND prod_code = :p
                         AND work_end IS NOT NULL AND work_end >= :a""", {"f": fac, "p": prod, "a": datetime.now() - timedelta(hours=LOOKBACK_HOURS)})
        waiting = int(w[0]["c"] or 0) if w else 0
    judge = {"HIT": "적중", "MISS": "미적중", "PENDING": "판정 전"}
    f = store._fmt_dt
    spec = vd.spec_of(m["targetId"], measure) if measure else None
    return {"kind": "VALUE", "activeVersion": act, "useYn": m["useYn"], "unit": mi.get("unit"), "measureName": mi.get("name"),
            "spec": spec, "margins": margins_of(m), "waiting": waiting,
            "lookbackHours": LOOKBACK_HOURS, "settleMin": SETTLE_MIN, "judgeDays": JUDGE_DAYS,
            "results": [{"w": x["work_code"], "lot": x.get("lot_no"), "end": f(x.get("work_end")), "predAt": f(x["pred_at"]),
                         "value": x.get("pred_value"), "actual": vd._f(x.get("actual")),
                         "level": x["level_code"], "levelName": dc.LEVEL_NAMES.get(x["level_code"], x["level_code"]),
                         "status": x["status_code"], "statusName": STATUS_NAMES.get(x["status_code"], x["status_code"]),
                         "detail": x.get("detail_text"), "versionNo": x.get("version_no"), "alertId": x.get("alert_id")}
                        for x in res],
            "alerts": [{"alertId": a["alert_id"], "level": a["level_code"], "levelName": dc.LEVEL_NAMES.get(a["level_code"]),
                        "openedAt": f(a["opened_at"]), "closedAt": f(a.get("closed_at")), "lastValue": a.get("last_value"),
                        "w": a.get("work_code"), "lot": a.get("lot_no"),
                        "judge": a["auto_judge"], "judgeName": judge.get(a["auto_judge"], a["auto_judge"])} for a in al]}


def latest(ids: list) -> dict:
    """목록 '최근 예측' — 모델별 마지막 배치 예측(2일 안). 값 예측 결과가 없는 모델은 빠진다"""
    store = _st()
    if not ids:
        return {}
    names = ", ".join(f":i{k}" for k in range(len(ids)))
    p = {f"i{k}": v for k, v in enumerate(ids)}
    out = {}
    try:
        rows = store._q(f"""SELECT r.model_id, r.work_end, r.pred_value, r.level_code, r.status_code, r.measure_code
                            FROM {SCHEMA}.bot_ai_value_result r
                            JOIN (SELECT model_id, MAX(result_id) mx FROM {SCHEMA}.bot_ai_value_result
                                  WHERE model_id IN ({names}) AND work_end >= NOW() - INTERVAL 2 DAY GROUP BY model_id) x
                              ON x.mx = r.result_id""", p)
    except Exception:  # noqa: BLE001 — 결과 표를 아직 만들지 않은 DB
        return {}
    for r in rows:
        out[r["model_id"]] = {"lastBase": store._fmt_dt(r["work_end"]), "lastValue": r["pred_value"], "lastLevel": r["level_code"],
                              "lastUnit": (vd.MEASURES.get(r["measure_code"]) or {}).get("unit"),
                              "lastStatus": r["status_code"]}
    return out


def alert_messages(alert_ids: list) -> dict:
    """감지 알림 이력의 '내용' — 값 예측 알림은 그 배치 결과의 근거 문구"""
    store = _st()
    ids = [int(i) for i in alert_ids if i is not None]
    if not ids:
        return {}
    names = ", ".join(f":i{k}" for k in range(len(ids)))
    try:
        rows = store._q(f"""SELECT alert_id, work_code, lot_no, detail_text FROM {SCHEMA}.bot_ai_value_result
                            WHERE alert_id IN ({names})""", {f"i{k}": v for k, v in enumerate(ids)})
    except Exception:  # noqa: BLE001
        return {}
    return {r["alert_id"]: f"배치 {r.get('lot_no') or r['work_code']}: {r.get('detail_text') or ''}" for r in rows}


__all__ = ["level_of", "out_of_range", "evaluate", "judge_actual", "margins_of", "run_tick", "run_model", "judge_alerts",
           "oper_view", "latest", "alert_messages", "operating"]
