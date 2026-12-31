"""
ai_model_train.py — 추론모델(부스팅) 학습 실행과 버전 저장 (2026-12-28 사용자 요청: 통합 요청서 4단계 C)

  [학습] → 저장된 모델 설정으로 학습 데이터 범위의 기록을 읽어(최근 90일까지, 점검과 같은 범위)
           앞 80% 시간으로 학습, 뒤 20%로 검증 → 버전(bot_ai_model_version) 1건 + 모델 파일(data/ai_models, git 제외).
    · 학습 기록·문제 기록이 최소 기준에 못 미치거나 정답이 한 종류뿐이면 → 상태 NO_EVAL('평가 불가') 버전에 사유만 남긴다(파일 없음).
    · 정답 = 테스트 실행과 같은 규칙(그 시간 뒤 1시간 안 알람, 최소 알람 수 자동) — 예측 기간(일)은 아직 정답에 쓰지 않는다(기존과 같음).
    · 입력 항목 목록(순서)·지표별 최솟값/최댓값(input_json), 지표 사용 현황(usage_json), 평가 메모(eval_note)를 함께 저장.
  [다시 예측] → 저장된 버전 파일로 최근 시간 1개를 예측(운영 예측 전 확인용). 저장된 입력 항목 순서로 입력을 만들고,
           만들 수 없으면 예측하지 않고 모델 상태를 INPUT_MISMATCH('입력 항목 불일치')로 기록한다.
  ⚠️ 사용자 문구에 경로·SQL·주소를 넣지 않는다 — 자세한 내용은 서버 로그.
  ⚠️ 부스팅만(격리·랜덤의 학습은 이번 범위 아님). 기존 알고리즘 동작(make_model/_fit/_predict)은 그대로 쓴다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Optional

from app.core import ai_eval_table as evt
from app.core import ai_feature_usage as fu
from app.core import ai_model_engine as eng
from app.core import ai_model_store as store
from app.core import ai_pred_kinds as kinds

log = logging.getLogger("ai_models")
ARTIFACT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "ai_models"))
VALID_SHARE = 0.2               # 뒤 20% 시간은 검증
NO_EVAL = "NO_EVAL"             # 평가 불가(버전 status 는 VARCHAR(10))
_lock = asyncio.Lock()


class NoEval(Exception):
    """학습할 수 없는 사유(평가 불가) — 버전에 사유만 남긴다"""


def _ths(model) -> list:
    return [(t["level"], t["prob"]) for t in model.get("thresholds") or [] if t.get("prob") is not None]


def _missed(rows, alerts) -> int:
    """정답 1 이 한 시간 간격으로 이어진 구간 중 한 시간도 알림이 없었던 구간 수"""
    n, in_run, hit, prev = 0, False, False, None
    for r, a in zip(rows, alerts):
        if r.get("label"):
            if not (in_run and prev is not None and r["hour"] - prev <= timedelta(hours=1)):
                if in_run and not hit:
                    n += 1
                in_run, hit = True, False
            hit = hit or bool(a)
            prev = r["hour"]
        else:
            if in_run and not hit:
                n += 1
            in_run = False
    return n + (1 if in_run and not hit else 0)


def train_rows(model: dict, rows: list, alarms: list, known_until: Optional[datetime] = None) -> dict:
    """시간 행으로 학습(DB·파일 없이 — 시험 대상). NoEval 이면 사유. → {est, feats, input, usage, metrics, period, c}"""
    algo, feats = model["algoType"], list(model["features"])
    kind = kinds.get(model.get("predKind"))
    if kind is None or not kind.available or kind.row_unit != "HOUR":
        raise NoEval("이 예측 종류는 시간 단위 학습을 쓰지 않습니다.")
    scope = model.get("trainScope") or {}
    min_rows, min_ev = int(scope.get("min_train_rows") or 200), int(scope.get("min_events") or 5)
    eng.mark_restart(rows, eng.RESTART_HOURS_DEFAULT)
    dropped = []
    if model.get("autoDropEmpty"):      # 후속 F2 자동 추천만: 이 대상에서 값이 하나도 없는 지표는 오류 대신 빼고 학습
        dropped = [f for f in feats if all(r.get(f) is None for r in rows)]
        feats = [f for f in feats if f not in dropped]
        if not feats:
            raise NoEval("이 대상에서 값을 만들 수 있는 지표가 없습니다.")
    for f in feats:
        if f in ("ADJ_DIFF", "BELT_SPEED") and all(r.get(f) is None for r in rows):
            raise NoEval({"ADJ_DIFF": "옆 존 값이 없어 '인접 존 차이'를 만들 수 없습니다.",
                          "BELT_SPEED": "이 설비에는 벨트 속도 주소가 없어 '벨트 속도'를 쓸 수 없습니다."}[f])
    # 정답 = 예측 기간(일) 안에 새 문제 기록 시작(12-28 사용자 결정 B). 마지막 예측 기간은 미래를 몰라 뺀다.
    hz = int(model.get("horizonDays") or 7)
    known = known_until or (max(r["hour"] for r in rows) + timedelta(hours=1) if rows else None)
    c = {"algo": algo, "horizonHours": hz * 24, "labelKnownUntil": known}
    kind.make_labels(c, rows, alarms)
    unk = sum(1 for r in rows if r.get("labelUnknown"))
    unk_msg = f" (예측 기간 {hz}일 뒤의 기록이 아직 없어 마지막 {unk}시간은 정답을 몰라 뺐습니다)" if unk else ""
    usable = sorted(eng.usable_rows(rows, model["stateCond"], feats), key=lambda r: r["hour"])
    if len(usable) < min_rows:
        raise NoEval(f"학습 기록이 {len(usable)}건으로 최소 {min_rows}건보다 적습니다.{unk_msg}")
    ev = eng.count_events(usable)
    if ev < min_ev:
        raise NoEval(f"문제 기록이 {ev}건으로 최소 {min_ev}건보다 적습니다.{unk_msg}")
    cut = max(1, int(len(usable) * (1 - VALID_SHARE)))
    train, valid = usable[:cut], usable[cut:]
    X = [[r[f] for f in feats] for r in train]
    y = [r.get("label", 0) for r in train]
    try:
        kind.check_train(algo, y)
    except eng.EngineError as e:
        raise NoEval(e.message) from None
    est = kind.fit(algo, model["params"], X, y)
    names = {**eng.FEATURE_NAMES, **(model.get("featureNames") or {})}
    usage = fu.compute(est, X, y, feats, names, lambda xs: kind.predict(algo, est, xs),
                       random_state=model["params"].get("random_state", 1))
    metrics = {"trainRows": len(train), "validRows": len(valid), "events": ev, "horizonDays": hz, "unknownHours": unk,
               "trainEventRate": round(sum(y) / len(y) * 100, 1), "falseAlarmPerWeek": None, "missedEvents": None, "auc": None}
    valid_out = None
    if valid:
        Xv = [[r[f] for f in feats] for r in valid]
        yv = [r.get("label", 0) for r in valid]
        vals = kind.predict(algo, est, Xv)
        # 시험 결과 표(12-28 후속 2) — 검증 구간 시간별 예측값·정답을 저장해 화면이 기준마다 오경보·놓침을 계산한다
        valid_out = {"horizonDays": hz, "hours": len(valid),
                     "rows": [{"t": r["hour"].strftime("%Y-%m-%d %H:%M"), "p": round(v, 2), "y": int(l)}
                              for r, v, l in zip(valid, vals, yv)]}
        # 6단계 B(12-29): 기준 확률별 결과 표를 학습 때 계산해 함께 저장 — 화면은 다시 계산하지 않는다(테스트 실행도 이 코드)
        valid_out.update(_eval_out(model, rows, alarms, train, valid, vals, usage, hz))
        if len(set(yv)) > 1:
            from sklearn.metrics import roc_auc_score
            metrics["auc"] = round(float(roc_auc_score(yv, vals)), 3)
            valid_out["summary"]["auc"] = metrics["auc"]
        ths = _ths(model)
        if ths:
            alerts = [eng.level_of(v, ths) is not None for v in vals]
            weeks = max(len(valid) / 168.0, 1e-9)
            metrics["falseAlarmPerWeek"] = round(sum(1 for a, t in zip(alerts, yv) if a and not t) / weeks, 2)
            metrics["missedEvents"] = _missed(valid, alerts)
    info = fu.input_info(feats, X)
    info.update({"labelRule": "START", "horizonDays": hz, "state": model["stateCond"]})
    return {"est": est, "feats": feats, "dropped": dropped, "input": info, "usage": usage, "metrics": metrics, "valid": valid_out,
            "period": {"trainFrom": train[0]["hour"], "trainTo": train[-1]["hour"] + timedelta(hours=1),
                       "validFrom": valid[0]["hour"] if valid else None,
                       "validTo": valid[-1]["hour"] + timedelta(hours=1) if valid else None}}


def _eval_out(model, rows, alarms, train, valid, vals, usage, hz) -> dict:
    """시험 결과(종류 공통 틀 {kind, summary, table, notes}) — 문제 발생 예측 몫"""
    feats = list(model["features"])
    frm, to = valid[0]["hour"], valid[-1]["hour"] + timedelta(hours=1)
    tab = evt.event_table([(r["hour"], v) for r, v in zip(valid, vals)], eng.alarm_starts(alarms), hz * 24)
    # 학습 때 쓴 지표가 시험 기간(같은 비교 상태 시간)에 값이 없는 시간 — 그 시간은 평가에서 빠지므로 이름과 시간 수를 알린다
    span = [r for r in rows if frm <= r["hour"] < to and r["state"] == model["stateCond"] and not r.get("restart")
            and not r.get("labelUnknown")]
    empty = []
    for f in feats:
        miss = sum(1 for r in span if r.get(f) is None)
        if miss:
            empty.append(f"{({**eng.FEATURE_NAMES, **(model.get('featureNames') or {})}).get(f, f)}: 시험 기간 {miss}시간 값 없음(그 시간은 평가에서 뺌)")
    used = sum(1 for f in (usage or {}).get("features") or [] if f.get("used"))
    summary = {"trainRows": len(train), "testRows": len(valid), "testFrom": frm.strftime("%Y-%m-%d %H:%M"),
               "testTo": to.strftime("%Y-%m-%d %H:%M"), "testDays": round((to - frm).total_seconds() / 86400, 1),
               "events": tab["events"], "usedFeatures": used, "selectedFeatures": len(feats), "auc": None}
    return {"kind": kinds.get(model.get("predKind")).code, "summary": summary, "table": tab["table"], "eventStarts": tab["eventStarts"],
            "notes": tab["notes"] + empty}


def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _note(m: dict) -> str:
    parts = [f"학습 {m['trainRows']}시간 · 검증 {m['validRows']}시간 · 문제 기록 {m['events']}건",
             f"정답: 앞으로 {m['horizonDays']}일 안에 새 문제 기록 시작(학습 중 비율 {m['trainEventRate']}%)"]
    if m.get("unknownHours"):
        parts.append(f"마지막 {m['unknownHours']}시간은 미래를 몰라 뺌")
    if m.get("auc") is not None:
        parts.append(f"검증 구분력(AUC) {m['auc']}")
    if m.get("falseAlarmPerWeek") is None:
        parts.append("알림 기준이 없어 오경보·놓침은 계산하지 않음")
    return " · ".join(parts)


async def train(model_id, user: Optional[str], now: Optional[datetime] = None) -> dict:
    m = store.get_model(model_id)
    if not m:
        raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    if m["algoType"] != "BOOSTING":
        raise store.AiModelError(400, "bad_request", "학습 실행은 부스팅 모델만 됩니다.")
    if _lock.locked():
        raise store.AiModelError(409, "busy", "다른 학습이 진행 중입니다. 잠시 뒤 다시 누르세요.")
    kind = kinds.get(m.get("predKind"))
    if kind is None or not kind.available:
        raise store.AiModelError(400, "bad_request", "이 예측 종류는 아직 학습할 수 없습니다.")
    async with _lock:
        now = now or datetime.now()
        try:
            res, reason, frm, to = await kind.train_job(m, now)      # 종류별: 기록 읽기 → 학습(못 하면 사유)
        except (eng.EngineError, store.AiModelError):
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("학습 기록 읽기 실패 model=%s", m["modelId"])
            raise store.AiModelError(502, "read", f"학습 기록을 읽지 못했습니다({type(e).__name__}).") from None
        return await asyncio.to_thread(_save_version, m, res, reason, frm, to, user, kind)


async def event_train_job(m: dict, now: datetime) -> tuple:
    """문제 발생 예측 — 수집기 시간 행으로 학습(기존 동작 그대로). → (결과|None, 사유|None, 시작, 끝)"""
    frm, to = eng.check_range(m["trainScope"] or {}, now)
    master = store.feature_master()
    decay = next((f.get("decayHalfLifeHr") for f in master if f["code"] == "ALARM_DECAY"), None) \
        or eng.ALARM_DECAY_HALF_LIFE_H
    try:
        rows, _t, alarms = await eng.load_rows(m["targetId"], frm, to, decay, feats=m["features"])
        if (_t or {}).get("names"):
            m = {**m, "featureNames": _t["names"]}      # 12-31 파라미터별 지표 이름(사용 현황·안내 문구)
    except eng.EngineError:
        raise
    except Exception as e:  # noqa: BLE001
        log.exception("학습 기록 읽기 실패 model=%s", m["modelId"])
        raise store.AiModelError(502, "collector", f"학습 기록을 읽지 못했습니다({type(e).__name__}).") from None
    try:
        res = await asyncio.to_thread(train_rows, m, rows, alarms, to)
    except NoEval as e:
        return None, str(e), frm, to
    if m.get("autoRepeat"):
        res["repeatUsages"] = await asyncio.to_thread(
            repeat_usages, m, sorted(rows, key=lambda r: r["hour"]), lambda m2, part: train_rows(m2, part, alarms, to))
    return res, None, frm, to


REPEAT_BUDGET_SEC = 35     # 안정성 반복 학습은 이 시간 안에서만(테스트 제한 60초 안)


def repeat_usages(m: dict, items: list, train_fn) -> list:
    """후속(12-30) 자동 추천 안정성 — 기록을 등분해 한 덩어리씩 뺀 기록으로 다시 학습 → [사용 현황 features | None].
       최소 학습 건수는 뺀 만큼(×(k-1)/k) 낮춘다. 시간이 REPEAT_BUDGET_SEC 넘으면 남은 반복은 None."""
    import time
    from app.core import ai_auto_pick as ap
    k = int(m.get("autoRepeat") or ap.REPEAT)
    scope = dict(m.get("trainScope") or {})
    scope["min_train_rows"] = max(1, int(int(scope.get("min_train_rows") or 200) * (k - 1) / k))  # 비어 있으면 학습 기본 200 기준
    m2 = {**m, "trainScope": scope}
    out, t0 = [], time.monotonic()
    for part in ap.blocks(items, k):
        if time.monotonic() - t0 > REPEAT_BUDGET_SEC:
            out.append(None)
            continue
        try:
            r = train_fn(m2, [dict(x) for x in part])
            out.append((r.get("usage") or {}).get("features") or [])
        except Exception as e:  # noqa: BLE001 — 평가 불가(NoEval 류)는 그 반복만 빠진다
            log.info("자동 추천 반복 학습 건너뜀: %s", e)
            out.append(None)
    return out


TEST_TIMEOUT_SEC = 60          # 넘으면 "확인할 수 없습니다"(실측 후 조정 — 6단계 B 보고)
_test_lock = asyncio.Lock()     # 테스트 실행은 서버 전체에서 동시에 1건


async def _validate_test(body: dict) -> dict:
    """저장과 같은 검증으로 모델 설정을 만든다 — 모델명·알림 기준은 테스트에 쓰지 않으므로 그 칸의 오류는 무시"""
    b = dict(body or {})
    b["modelName"] = "테스트 실행"
    try:
        clean = await store._validate(b, "create", None)
    except store.AiModelError as e:
        errs = {k: v for k, v in (e.fields or {}).items() if not k.startswith(("thresholds", "alert.")) and k != "modelName"}
        if errs:
            raise store.AiModelError(400, "validation", "입력값을 확인하세요.", errs) from None
        b["thresholds"] = {}
        clean = await store._validate(b, "create", None)
    if clean["algoType"] != "BOOSTING":
        raise store.AiModelError(400, "bad_request", "이 테스트 실행은 부스팅 모델만 됩니다.")
    clean.update({"modelId": None, "thresholds": clean.get("thresholds") or []})
    return clean


def _test_view(m: dict, res: Optional[dict], reason: Optional[str], frm, to, ms: int) -> dict:
    """테스트 결과(저장 안 함) — 버전 조회와 같은 이름(valid·usage)으로 돌려 화면 부품을 같이 쓴다"""
    out = {"kind": m.get("predKind") or kinds.DEFAULT_KIND, "trained": bool(res), "reason": reason, "elapsedMs": ms,
           "range": {"from": frm.strftime("%Y-%m-%d %H:%M") if frm else None, "to": to.strftime("%Y-%m-%d %H:%M") if to else None}}
    if res:
        kind = kinds.get(m.get("predKind"))
        out.update({"valid": res.get("valid"), "usage": res.get("usage"), "evalNote": kind.note(res["metrics"]),
                    "metrics": {k: v for k, v in res["metrics"].items() if isinstance(v, (int, float, str)) or v is None}})
    return out


async def _train_once(m: dict, now: Optional[datetime]) -> tuple:
    """테스트 실행·자동 추천 공통 — 같은 학습 코드로 한 번 학습. 동시에 1건, 제한 시간 TEST_TIMEOUT_SEC.
       → (res, reason, frm, to, ms)"""
    import time
    kind = kinds.get(m.get("predKind"))
    if kind is None or not kind.available:
        raise store.AiModelError(400, "bad_request", "이 예측 종류는 아직 학습할 수 없습니다.")
    if _test_lock.locked():
        raise store.AiModelError(409, "busy", "다른 테스트가 실행 중입니다. 잠시 후 다시 시도하십시오.")
    await _test_lock.acquire()
    started = time.monotonic()
    task = asyncio.ensure_future(kind.train_job(m, (now or datetime.now())))
    try:
        res, reason, frm, to = await asyncio.wait_for(asyncio.shield(task), TEST_TIMEOUT_SEC)
    except asyncio.TimeoutError:
        log.warning("테스트 실행 제한 시간 초과 target=%s (%ss)", m.get("targetId"), TEST_TIMEOUT_SEC)
        task.add_done_callback(lambda _t: _test_lock.release())     # 하던 계산이 끝나야 다음 테스트를 받는다
        raise store.AiModelError(504, "timeout", "확인할 수 없습니다. 시간이 오래 걸려 중단했습니다.") from None
    except (eng.EngineError, store.AiModelError):
        _test_lock.release()
        raise
    except Exception:  # noqa: BLE001
        _test_lock.release()
        log.exception("테스트 실행 실패 target=%s", m.get("targetId"))
        raise store.AiModelError(502, "test", "확인할 수 없습니다.") from None
    _test_lock.release()
    ms = int((time.monotonic() - started) * 1000)
    log.info("테스트 실행 target=%s %sms %s", m.get("targetId"), ms, "학습" if res else "평가 불가")
    return res, reason, frm, to, ms


async def run_test(body: dict, now: Optional[datetime] = None, user: Optional[str] = None) -> dict:
    """[테스트 실행] — 저장 학습과 같은 학습 코드(kind.train_job → train_rows)로 학습하고 결과만 돌려준다.
       모델·버전·결과·알림 테이블과 모델 파일에 쓰지 않는다. 동시에 1건, 제한 시간 TEST_TIMEOUT_SEC."""
    m = await _validate_test(body)
    res, reason, frm, to, ms = await _train_once(m, now)
    view = _test_view(m, res, reason, frm, to, ms)
    # 후속 F1(12-29): 테스트 이력 표(bot_ai_model_test_run)에만 1건 추가 — 실패해도 결과는 돌려준다
    from app.core import ai_test_runs as runs
    view["settings"] = runs.settings_of(m)
    view["runId"] = await asyncio.to_thread(runs.save_run, m, view, user, (body or {}).get("modelId"))
    view["runAt"] = (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    view["runBy"] = user
    return view


async def run_auto_pick(body: dict, now: Optional[datetime] = None) -> dict:
    """후속 F2·F3 [자동 추천] — body.features = 고를 수 있는 지표 전체(화면에서 보냄). 항상 제외는 학습에서도 뺀다.
       테스트 실행과 같은 학습을 한 번 하고 지표 사용 현황으로 고른다. 어떤 테이블·파일에도 쓰지 않는다(이력도 안 남김)."""
    from app.core import ai_auto_pick as ap
    b = dict(body or {})
    pins = b.get("autoPick") if isinstance(b.get("autoPick"), dict) else {}
    exclude = {str(c).strip().upper() for c in pins.get("exclude") or [] if str(c).strip()}
    b["features"] = [c for c in (b.get("features") or []) if str(c).strip().upper() not in exclude]
    if not b["features"]:
        raise store.AiModelError(400, "validation", "입력값을 확인하세요.",
                                 {"features": "항상 제외를 빼면 남는 지표가 없습니다."})
    m = await _validate_test(b)
    m["autoDropEmpty"] = True
    m["autoRepeat"] = ap.REPEAT
    res, reason, frm, to, ms = await _train_once(m, now)
    dropped = list((res or {}).get("dropped") or [])
    out = {"trained": bool(res), "reason": reason, "elapsedMs": ms, "tried": len(m["features"]) - len(dropped),
           "range": {"from": frm.strftime("%Y-%m-%d %H:%M") if frm else None, "to": to.strftime("%Y-%m-%d %H:%M") if to else None}}
    if not res:
        return out
    feats = (res.get("usage") or {}).get("features") or []
    out.update(ap.pick(feats, [c for c in (m.get("autoPick") or {}).get("include") or [] if c not in dropped], exclude))
    inc = set((m.get("autoPick") or {}).get("include") or [])
    out["rows"] += [{"code": c, "name": c, "importance": None, "used": False, "pick": False,
                     "why": ("항상 포함이지만 " if c in inc else "") + "이 대상에서 값을 만들 수 없어 뺌"} for c in dropped]
    ap.stability(out, res.get("repeatUsages") or [], exclude)
    return out


def _save_version(m: dict, res: Optional[dict], reason: Optional[str], frm, to, user, kind=None) -> dict:
    mid = m["modelId"]
    ver = (store._q("SELECT COALESCE(MAX(version_no), 0) + 1 n FROM ez_bot_mes.bot_ai_model_version WHERE model_id = :m",
                    {"m": mid}) or [{"n": 1}])[0]["n"]
    path = digest = None
    if res:
        os.makedirs(ARTIFACT_DIR, exist_ok=True)
        fname = f"ai_{mid}_v{ver}.joblib"
        path = os.path.join(ARTIFACT_DIR, fname)
        import joblib
        joblib.dump({"model": res["est"], "features": res["feats"], "algo": m["algoType"],
                     "predKind": m.get("predKind") or kinds.DEFAULT_KIND, "value": m.get("value")}, path)
        digest = _sha256(path)
    met = res["metrics"] if res else {}
    per = res["period"] if res else {"trainFrom": frm, "trainTo": to, "validFrom": None, "validTo": None}
    status = "TRAINED" if res else NO_EVAL
    note = ((kind.note(met) if kind else _note(met)) if res else reason)
    with store._tx() as conn:
        store._exec(conn, """INSERT INTO ez_bot_mes.bot_ai_model_version
              (model_id, version_no, train_from, train_to, valid_from, valid_to, false_alarm_per_week, missed_events,
               file_path, status, created_at, trained_rows, artifact_hash, params_text, features_text,
               input_json, usage_json, eval_note, valid_json)
              VALUES (:m, :v, :tf, :tt, :vf, :vt, :fa, :me, :fp, :st, NOW(), :rows, :h, :pt, :ft, :ij, :uj, :note, :vj)""",
                    {"m": mid, "v": ver, "tf": per["trainFrom"], "tt": per["trainTo"], "vf": per["validFrom"],
                     "vt": per["validTo"], "fa": met.get("falseAlarmPerWeek"), "me": met.get("missedEvents"),
                     "fp": os.path.basename(path) if path else None, "st": status, "rows": met.get("trainRows"),
                     "h": digest, "pt": json.dumps(m["params"], ensure_ascii=False),
                     "ft": ",".join(m["features"]),
                     "ij": json.dumps(res["input"], ensure_ascii=False, default=str) if res else None,
                     "uj": json.dumps(res["usage"], ensure_ascii=False, default=str) if res else None,
                     "vj": json.dumps(res["valid"], ensure_ascii=False) if res and res.get("valid") else None,
                     "note": (note or "")[:500]})
        if res:
            # 12-28 후속 3 — 운영 버전이 있으면 새 버전을 학습해도 모델은 계속 운영 중(새 버전은 [운영 적용] 해야 바뀜)
            store._exec(conn, """UPDATE ez_bot_mes.bot_ai_model SET updated_at = NOW(), status = CASE WHEN EXISTS
                                   (SELECT 1 FROM ez_bot_mes.bot_ai_model_version v WHERE v.model_id = :m AND v.status = 'ACTIVE')
                                 THEN 'ACTIVE' ELSE 'TRAINED' END WHERE model_id = :m""", {"m": mid})
        store._audit(conn, mid, "TRAIN", f"v{ver} {'학습' if res else '평가 불가'} — {note}", user)
    return {"versionNo": ver, "status": status, "statusName": store.VERSION_STATUS.get(status, status),
            "evalNote": note, "trained": bool(res)}


def _load_artifact(r: dict) -> dict:
    path = os.path.abspath(os.path.join(ARTIFACT_DIR, os.path.basename(str(r.get("file_path") or ""))))
    if not r.get("file_path") or os.path.dirname(path) != ARTIFACT_DIR or not os.path.isfile(path):
        raise store.AiModelError(409, "artifact", "학습한 모델 파일이 없습니다 — 다시 학습하세요.")
    if _sha256(path) != (r.get("artifact_hash") or ""):
        raise store.AiModelError(409, "artifact", "모델 파일이 바뀌어 불러오지 않았습니다 — 다시 학습하세요.")
    import joblib
    return joblib.load(path)


def predict_row(obj: dict, saved: list, row: dict) -> float:
    """저장된 입력 항목 순서로 한 행 예측 — 만들 수 없으면 fu.InputMismatch"""
    x = fu.build_input(saved, row)
    kind = kinds.get(obj.get("predKind"))
    return kind.predict(obj["algo"], obj["model"], [x])[0]


async def predict_version(model_id, version_no, now: Optional[datetime] = None) -> dict:
    """저장된 버전으로 최근 시간 1개 예측(저장 안 함, 상태만 기록). 입력을 만들 수 없으면 INPUT_MISMATCH."""
    m = store.get_model(model_id)
    if not m:
        raise store.AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    vr = store._q("SELECT * FROM ez_bot_mes.bot_ai_model_version WHERE model_id = :m AND version_no = :v",
                  {"m": m["modelId"], "v": store._to_int(version_no)})
    if not vr:
        raise store.AiModelError(404, "not_found", "버전을 찾을 수 없습니다.")
    r = vr[0]
    if r["status"] == NO_EVAL:
        raise store.AiModelError(400, "no_eval", "평가 불가 버전은 예측할 수 없습니다.")
    if not getattr(kinds.get(m.get("predKind")), "hour_predict", True):
        raise store.AiModelError(400, "not_ready", "이 예측 종류는 시간 단위 다시 예측을 쓰지 않습니다(배치가 끝날 때 운영 예측).")
    try:
        saved = (json.loads(r.get("input_json") or "{}") or {}).get("features") or []
    except ValueError:
        saved = []
    if not saved:
        raise store.AiModelError(400, "no_input", "이 버전에는 입력 항목 목록이 없습니다 — 다시 학습하세요.")
    obj = await asyncio.to_thread(_load_artifact, r)
    now = (now or datetime.now()).replace(minute=0, second=0, microsecond=0)
    rows, _t, _a = await eng.load_rows(m["targetId"], now - timedelta(days=3), now, feats=saved)
    eng.mark_restart(rows, eng.RESTART_HOURS_DEFAULT)
    cand = [x for x in rows if x["state"] == m["stateCond"] and not x.get("restart")]
    if not cand:
        return {"status": "NO_ROW", "message": f"최근 3일에 '{store.STATES[m['stateCond']]}' 상태 시간이 없어 예측하지 않았습니다."}
    row = max(cand, key=lambda x: x["hour"])
    try:
        v = predict_row(obj, saved, row)
    except fu.InputMismatch as e:
        log.warning("입력 항목 불일치 model=%s v=%s missing=%s", m["modelId"], version_no, e.missing)
        _set_status(m["modelId"], "INPUT_MISMATCH")
        return {"status": "INPUT_MISMATCH", "message": f"{fu.INPUT_MISMATCH_TEXT} — 학습 때 쓴 입력 항목을 지금 만들 수 없어 예측하지 않았습니다. 다시 학습하세요."}
    if m["status"] == "INPUT_MISMATCH":
        _set_status(m["modelId"], "ACTIVE" if m.get("activeVersion") is not None else "TRAINED")
    lv = eng.level_of(v, _ths(m))
    return {"status": "OK", "t": row["hour"].strftime("%Y-%m-%d %H:%M"), "value": round(v, 2), "level": lv,
            "levelName": dict(store.LEVELS).get(lv, "정상") if _ths(m) else "알림 기준 없음"}


def _set_status(mid, status):
    with store._tx() as conn:
        store._exec(conn, "UPDATE ez_bot_mes.bot_ai_model SET status = :s WHERE model_id = :m", {"s": status, "m": mid})


__all__ = ["train", "run_test", "train_rows", "predict_version", "predict_row", "NoEval", "ARTIFACT_DIR"]
