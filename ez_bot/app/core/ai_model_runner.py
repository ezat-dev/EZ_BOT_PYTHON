"""
ai_model_runner.py — 추론모델(부스팅) 운영 적용과 운영 예측 자동 실행 (2026-12-28 사용자 요청: 후속 3)

  [운영 적용] 버전 하나를 운영 버전(ACTIVE)으로 — 모델마다 하나. 이전 운영 버전은 보관(ARCHIVED), 모델 상태 = 운영 중.
  [운영 해제] 운영 버전을 학습됨(TRAINED)으로 되돌리고 열린 알림을 닫는다.
  운영 예측 — 감지 판정 루프(det_runner.run_once, AUTO)가 정시 기준 시각에 run_hour 를 부른다.
    · 사용 중(use_yn Y) 부스팅 모델 중 운영 버전이 있는 것만. 직전 1시간(기준 시각 − 1시간 ~ 기준 시각)을 예측.
    · 결과 = 감지 판정 결과 표(bot_det_result), 알림 = 감지 알림 표(bot_det_alert) — 감지 화면의 알림 이력·판정 결과에 함께 보인다.
    · 알림: 연속 n시간 주의 이상이면 열고 연속 m시간 정상이면 닫는다(det_runner._update_alert 그대로, n·m = 모델의 알림 시작·해제).
    · 알림 기준이 비어 있으면 예측 값만 저장(단계 정상 → 알림 없음).
    · 상태 조건이 아니거나 재가동 직후 = 대상 외(SKIP), 기록·지표 값이 없음 = 데이터 부족(NODATA) — 알림 연속을 끊는다.
    · 저장된 입력 항목을 지금 만들 수 없으면 예측하지 않고 모델 상태 INPUT_MISMATCH, 결과는 데이터 부족 + 사유.
  자동 판정 — 부스팅 알림은 "알림이 열린 뒤 예측 기간(일) 안에 새 문제 기록이 시작됐는지"(정답 규칙 B와 같음)로 적중/미적중.
  ⚠️ 알람 기록(bot_prc_alarm)은 읽기만. PLC 에 쓰지 않는다. 사용자 문구에 경로·SQL·주소를 넣지 않는다.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Optional

from app.core import ai_feature_usage as fu
from app.core import ai_model_engine as eng
from app.core import ai_model_store as store
from app.core import ai_model_train as trainer

log = logging.getLogger("ai_models")
SCHEMA = "ez_bot_mes"
BACK_DAYS = 3                   # 예측할 시간의 지표(24시간 창 등)를 만들려고 앞쪽 기록을 함께 읽는다
_art_cache: dict = {}           # (model_id, version_no, hash) → 불러온 모델


# =============================================
# 운영 적용 / 해제
# =============================================
def _ok_status(conn, mid):
    """정상 상태로 되돌릴 때 — 운영 버전이 있으면 운영 중, 없으면 학습됨"""
    store._exec(conn, f"""UPDATE {SCHEMA}.bot_ai_model SET status = CASE WHEN EXISTS
                            (SELECT 1 FROM {SCHEMA}.bot_ai_model_version v WHERE v.model_id = :m AND v.status = 'ACTIVE')
                          THEN 'ACTIVE' ELSE 'TRAINED' END WHERE model_id = :m""", {"m": mid})


def activate(model_id, version_no, user) -> dict:
    m = store.get_model(model_id)
    if not m:
        raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    if m["algoType"] != "BOOSTING":
        raise store.AiModelError(400, "bad_request", "운영 적용은 부스팅 모델만 할 수 있습니다.")
    from app.core import ai_pred_kinds as _k
    if not getattr(_k.get(m.get("predKind")), "operable", False):
        raise store.AiModelError(400, "not_ready", "이 예측 종류는 아직 운영 적용을 지원하지 않습니다.")
    vr = store._q(f"SELECT * FROM {SCHEMA}.bot_ai_model_version WHERE model_id = :m AND version_no = :v",
                  {"m": m["modelId"], "v": store._to_int(version_no)})
    if not vr:
        raise store.AiModelError(404, "not_found", "버전을 찾을 수 없습니다.")
    r = vr[0]
    if r["status"] == trainer.NO_EVAL:
        raise store.AiModelError(400, "no_eval", "평가 불가 버전은 운영에 적용할 수 없습니다.")
    if r["status"] == "ACTIVE":
        raise store.AiModelError(400, "already", "이미 운영 중인 버전입니다.")
    if not _saved_features(r):
        raise store.AiModelError(400, "no_input", "이 버전에는 입력 항목 목록이 없습니다 — 다시 학습하세요.")
    trainer._load_artifact(r)            # 파일·해시 확인(없거나 바뀌었으면 거부)
    prev = store._q(f"SELECT version_no FROM {SCHEMA}.bot_ai_model_version WHERE model_id = :m AND status = 'ACTIVE'",
                    {"m": m["modelId"]})
    with store._tx() as conn:
        store._exec(conn, f"""UPDATE {SCHEMA}.bot_ai_model_version SET status = 'ARCHIVED'
                              WHERE model_id = :m AND status = 'ACTIVE'""", {"m": m["modelId"]})
        store._exec(conn, f"UPDATE {SCHEMA}.bot_ai_model_version SET status = 'ACTIVE' WHERE version_id = :i",
                    {"i": r["version_id"]})
        store._exec(conn, f"UPDATE {SCHEMA}.bot_ai_model SET status = 'ACTIVE', updated_at = NOW() WHERE model_id = :m",
                    {"m": m["modelId"]})
        note = f"v{r['version_no']} 운영 적용" + (f" (이전 v{prev[0]['version_no']} 보관)" if prev else "")
        store._audit(conn, m["modelId"], "ACTIVATE", note, user)
    warn = []
    if m["useYn"] != "Y":
        warn.append("사용 여부가 미사용이라 운영 예측을 하지 않습니다. 사용으로 바꾸면 운영 예측을 시작합니다.")
    if not any(t.get("prob") is not None or t.get("margin") is not None for t in m.get("thresholds") or []):
        warn.append("알림 기준이 비어 있어 예측 값만 저장하고 알림은 내지 않습니다.")
    return {"versionNo": r["version_no"], "message": note, "warnings": warn}


def deactivate(model_id, user) -> dict:
    m = store.get_model(model_id)
    if not m:
        raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    if m.get("activeVersion") is None:
        raise store.AiModelError(400, "not_active", "운영 중인 버전이 없습니다.")
    with store._tx() as conn:
        store._exec(conn, f"""UPDATE {SCHEMA}.bot_ai_model_version SET status = 'TRAINED'
                              WHERE model_id = :m AND status = 'ACTIVE'""", {"m": m["modelId"]})
        store._exec(conn, f"""UPDATE {SCHEMA}.bot_ai_model SET status = 'TRAINED', updated_at = NOW()
                              WHERE model_id = :m AND status = 'ACTIVE'""", {"m": m["modelId"]})
        n = store._exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET closed_at = NOW()
                                  WHERE model_id = :m AND closed_at IS NULL""", {"m": m["modelId"]}).rowcount
        store._audit(conn, m["modelId"], "DEACTIVATE",
                     f"v{m['activeVersion']} 운영 해제" + (f" · 열린 알림 {n}건 닫음" if n else ""), user)
    return {"versionNo": m["activeVersion"], "closedAlerts": n}


def _saved_features(r) -> list:
    try:
        return (json.loads(r.get("input_json") or "{}") or {}).get("features") or []
    except ValueError:
        return []


# =============================================
# 운영 예측 (정시)
# =============================================
def _kinds():
    from app.core import ai_pred_kinds as k
    return k


def operating() -> list:
    """정시 운영 예측 대상 — (모델, 운영 버전 행). 시간 행 예측 종류만(배치 단위 종류는 operate_tick)"""
    rows = store._q(f"""SELECT m.model_id, v.* FROM {SCHEMA}.bot_ai_model m
                        JOIN {SCHEMA}.bot_ai_model_version v ON v.model_id = m.model_id AND v.status = 'ACTIVE'
                        WHERE m.del_yn = 'N' AND m.use_yn = 'Y' AND m.algo_type = 'BOOSTING'
                        ORDER BY m.model_id""")
    out = []
    for r in rows:
        m = store.get_model(r["model_id"])
        if m and getattr(_kinds().get(m.get("predKind")), "hour_predict", True):
            out.append((m, r))
    return out


async def run_tick(now: datetime) -> dict:
    """감지 판정 루프마다 — 예측 종류별 운영 예측(배치 종료 때 예측하는 값 예측 등). → {종류: 결과}"""
    out = {}
    for code, kind in _kinds().KINDS.items():
        try:
            r = await kind.operate_tick(now)
        except Exception as e:  # noqa: BLE001 — 한 종류 실패가 다른 종류에 번지지 않게
            log.warning("운영 예측(%s) 실패: %s", code, type(e).__name__)
            r = {"error": type(e).__name__}
        if r is not None:
            out[code] = r
    return out


def _artifact(r):
    key = (r["model_id"], r["version_no"], r.get("artifact_hash"))
    if key not in _art_cache:
        obj = trainer._load_artifact(r)
        for k in [k for k in _art_cache if k[0] == r["model_id"]]:
            _art_cache.pop(k, None)
        _art_cache[key] = obj
    return _art_cache[key]


def evaluate_row(m: dict, saved: list, obj: dict, row: Optional[dict], names: Optional[dict] = None) -> dict:
    """한 시간 행 → {level, value, detail, mismatch}. DB 없이(시험 대상)."""
    if row is None:
        return {"level": "NODATA", "value": None, "detail": "이 시간의 기록이 없습니다."}
    if row.get("state") != m["stateCond"]:
        return {"level": "SKIP", "value": None,
                "detail": f"'{store.STATES.get(m['stateCond'], m['stateCond'])}' 상태가 아니어서 예측하지 않았습니다"
                          f"(이 시간: {store.STATES.get(row.get('state'), '판정 불가')})."}
    if row.get("restart"):
        return {"level": "SKIP", "value": None, "detail": "재가동 직후라 예측하지 않았습니다."}
    gone = [f for f in saved if f not in row]
    if gone or not saved:
        return {"level": "NODATA", "value": None, "mismatch": gone or ["-"],
                "detail": f"{fu.INPUT_MISMATCH_TEXT} — 학습 때 쓴 입력 항목을 지금 만들 수 없습니다. 다시 학습하세요."}
    empty = [f for f in saved if row.get(f) is None]
    if empty:
        nm = {**eng.FEATURE_NAMES, **(names or {})}
        names = ", ".join(nm.get(f, f) for f in empty[:3])
        return {"level": "NODATA", "value": None, "detail": f"지표 값이 없어 예측하지 않았습니다({names})."}
    v = round(trainer.predict_row(obj, saved, row), 2)
    ths = trainer._ths(m)
    lv = (eng.level_of(v, ths) or "NORMAL") if ths else "NORMAL"
    hz = int(m.get("horizonDays") or 7)
    return {"level": lv, "value": v,
            "detail": f"앞으로 {hz}일 안 새 문제 기록 시작 확률 {v:g}%" + ("" if ths else " (알림 기준 없음)")}


def _store(m, r, base, res):
    from app.core import det_runner as dr
    from app.core import det_store as ds
    with ds._tx() as conn:
        ds._exec(conn, dr._RESULT_SQL,
                 {"m": m["modelId"], "v": r["version_id"], "t": m["targetId"], "b": base, "c": datetime.now(),
                  "val": res.get("value"), "l": res["level"], "d": (res.get("detail") or "")[:500], "dir": None})


async def run_one(m: dict, r: dict, base: datetime, alert: bool = True) -> dict:
    hour = base - timedelta(hours=1)
    obj = await asyncio.to_thread(_artifact, r)
    saved = _saved_features(r)
    rows, _t, _a = await eng.load_rows(m["targetId"], base - timedelta(days=BACK_DAYS), base, feats=saved)
    eng.mark_restart(rows, eng.RESTART_HOURS_DEFAULT)
    row = next((x for x in rows if x["hour"] == hour), None)
    res = evaluate_row(m, saved, obj, row, (_t or {}).get("names"))
    await asyncio.to_thread(_store, m, r, base, res)
    if res.get("mismatch"):
        log.warning("운영 예측 입력 항목 불일치 model=%s v=%s missing=%s", m["modelId"], r["version_no"], res["mismatch"])
        if m["status"] != "INPUT_MISMATCH":
            trainer._set_status(m["modelId"], "INPUT_MISMATCH")
    elif res["level"] not in ("NODATA", "SKIP") and m["status"] == "INPUT_MISMATCH":
        def back():
            with store._tx() as conn:
                _ok_status(conn, m["modelId"])
        await asyncio.to_thread(back)
    if alert:
        from app.core import det_runner as dr
        al = m.get("alert") or store.ALERT_DEFAULTS
        await asyncio.to_thread(dr._update_alert, {"modelId": m["modelId"], "targetId": m["targetId"], "alert": al},
                                base, res.get("value"))
    return res


async def run_hour(base: datetime, now: Optional[datetime] = None) -> dict:
    """정시 기준 시각 → 운영 중 부스팅 모델마다 직전 1시간 예측·저장·알림, 그 뒤 부스팅 알림 자동 판정"""
    base = base.replace(minute=0, second=0, microsecond=0)
    try:
        await store.targets()           # 알림 목록의 대상 이름(캐시)
    except Exception:  # noqa: BLE001
        pass
    items = await asyncio.to_thread(operating)
    ok = fail = 0
    for m, r in items:
        try:
            await run_one(m, r, base)
            ok += 1
        except Exception as e:  # noqa: BLE001 — 한 모델 실패가 다른 모델에 번지지 않게
            fail += 1
            log.warning("운영 예측 실패 model=%s: %s", m["modelId"], type(e).__name__)
    judged = 0
    try:
        judged = await asyncio.to_thread(judge_pending, now or datetime.now())
    except Exception as e:  # noqa: BLE001
        log.warning("부스팅 알림 자동 판정 실패: %s", type(e).__name__)
    return {"models": len(items), "ok": ok, "fail": fail, "judged": judged}


# =============================================
# 자동 판정 (부스팅 알림)
# =============================================
def judge_alert(opened: datetime, alarms: list, now: datetime, horizon_days: int) -> Optional[tuple]:
    """알림이 열린 뒤 예측 기간 안에 새 문제 기록이 시작됐으면 적중. 이미 이어지던 알람은 새 기록이 아니다."""
    from app.core import det_calc as dc
    starts = [s for s in eng.alarm_starts(alarms) if s >= opened]
    return dc.judge(dc.ts(opened), [dc.ts(s) for s in starts], dc.ts(now), horizon_days * 24)


def judge_pending(now: datetime) -> int:
    rows = store._q(f"""SELECT x.alert_id, x.opened_at, m.target_id, m.horizon_days, m.pred_kind
                        FROM {SCHEMA}.bot_det_alert x JOIN {SCHEMA}.bot_ai_model m ON m.model_id = x.model_id
                        WHERE x.auto_judge = 'PENDING' AND m.algo_type = 'BOOSTING' ORDER BY x.alert_id LIMIT 2000""")
    n = 0
    for x in rows:
        if not getattr(_kinds().get(x.get("pred_kind")), "hour_predict", True):
            continue                     # 배치 단위 종류는 자기 판정(예: 값 예측 = 최종 검사와 비교)
        hz = int(x.get("horizon_days") or 7)
        fac = str(x["target_id"]).split(":", 1)[0]
        alarms = eng._alarms(fac, x["opened_at"] - timedelta(days=1), x["opened_at"] + timedelta(days=hz, hours=1))
        res = judge_alert(x["opened_at"], alarms, now, hz)
        if not res:
            continue
        with store._tx() as conn:
            store._exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET auto_judge = :j, auto_judged_at = NOW()
                                  WHERE alert_id = :i""", {"j": res[0], "i": x["alert_id"]})
        n += 1
    return n


# =============================================
# 화면 조회
# =============================================
def oper_view(model_id) -> dict:
    """모델 편집 창 — 최근 48시간 운영 예측 결과 + 열린 알림 + 최근 알림"""
    m = store.get_model(model_id)
    if not m:
        raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    kind = _kinds().get(m.get("predKind"))
    own = kind.oper_view(m) if kind else None
    if own is not None:
        return own
    from app.core import det_calc as dc
    res = store._q(f"""SELECT r.base_time, r.result_value, r.level_code, r.detail_text, v.version_no
                       FROM {SCHEMA}.bot_det_result r
                       LEFT JOIN {SCHEMA}.bot_ai_model_version v ON v.version_id = r.version_id
                       WHERE r.model_id = :m AND r.target_id = :t AND r.base_time >= NOW() - INTERVAL 2 DAY
                       ORDER BY r.base_time DESC LIMIT 48""", {"m": m["modelId"], "t": m["targetId"]})
    al = store._q(f"""SELECT alert_id, level_code, peak_level, opened_at, closed_at, last_value, auto_judge
                      FROM {SCHEMA}.bot_det_alert WHERE model_id = :m ORDER BY alert_id DESC LIMIT 10""", {"m": m["modelId"]})
    judge = {"HIT": "적중", "MISS": "미적중", "PENDING": "판정 전"}
    f = store._fmt_dt
    return {"activeVersion": m.get("activeVersion"), "useYn": m["useYn"], "alert": m.get("alert"),
            "results": [{"t": f(x["base_time"]), "value": x["result_value"], "level": x["level_code"],
                         "levelName": dc.LEVEL_NAMES.get(x["level_code"], x["level_code"]), "detail": x["detail_text"],
                         "versionNo": x.get("version_no")} for x in res],
            "alerts": [{"alertId": a["alert_id"], "level": a["level_code"], "levelName": dc.LEVEL_NAMES.get(a["level_code"]),
                        "peak": a["peak_level"], "peakName": dc.LEVEL_NAMES.get(a["peak_level"]),
                        "openedAt": f(a["opened_at"]), "closedAt": f(a.get("closed_at")), "lastValue": a.get("last_value"),
                        "judge": a["auto_judge"], "judgeName": judge.get(a["auto_judge"], a["auto_judge"])} for a in al]}


def latest_of(model_ids: list) -> dict:
    """목록용 — 모델별 마지막 운영 예측(2일 안)과 열린 알림 단계"""
    ids = [int(i) for i in model_ids if i is not None]
    if not ids:
        return {}
    names = ", ".join(f":i{k}" for k in range(len(ids)))
    p = {f"i{k}": v for k, v in enumerate(ids)}
    out = {i: {} for i in ids}
    for r in store._q(f"""SELECT r.model_id, r.base_time, r.result_value, r.level_code FROM {SCHEMA}.bot_det_result r
                          JOIN {SCHEMA}.bot_ai_model m ON m.model_id = r.model_id AND m.target_id = r.target_id
                          JOIN (SELECT model_id, MAX(base_time) bt FROM {SCHEMA}.bot_det_result
                                WHERE model_id IN ({names}) AND base_time >= NOW() - INTERVAL 2 DAY GROUP BY model_id) x
                            ON x.model_id = r.model_id AND x.bt = r.base_time""", p):
        out[r["model_id"]].update(lastBase=store._fmt_dt(r["base_time"]), lastValue=r["result_value"], lastLevel=r["level_code"])
    from app.core import det_calc as dc
    for r in store._q(f"""SELECT model_id, level_code FROM {SCHEMA}.bot_det_alert
                          WHERE model_id IN ({names}) AND closed_at IS NULL""", p):
        cur = out[r["model_id"]].get("alertLevel")
        if not cur or dc.RANK.get(r["level_code"], 0) > dc.RANK.get(cur, 0):
            out[r["model_id"]]["alertLevel"] = r["level_code"]
    for kind in _kinds().KINDS.values():       # 종류만의 결과(값 예측 = 마지막 배치 예측)
        for mid, d in (kind.latest(ids) or {}).items():
            out.setdefault(mid, {}).update(d)
    return out


__all__ = ["activate", "deactivate", "run_hour", "run_one", "run_tick", "evaluate_row", "judge_alert", "judge_pending",
           "oper_view", "latest_of", "operating"]
