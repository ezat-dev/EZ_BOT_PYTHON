"""
ai_value_train.py — 값 예측(경도) 학습과 학습 가능 점검 (2026-12-29 파트 4 단계 5a)

  학습: 배치 기록(ai_value_data.load_batches)을 작업 종료 시각 순서로 앞 70% 학습 / 다음 15% 검증(조기 멈춤) /
        가장 최근 15% 시험으로 나눈다(배치를 쪼개거나 섞지 않음).
        모델 = HistGradientBoostingRegressor(설정값은 부스팅 설정 그대로, 결과 고정값 random_state).
        조기 멈춤은 검증 배치(X_val, y_val)로 한다 — 학습 기록 안에서 무작위로 떼지 않는다.
  저장: 입력 항목 목록(순서)·지표별 학습 범위, 지표 사용 현황(오차 기준), 시험 결과(배치별 예측·실제), 규격.
  최소 학습 배치 수(학습 데이터 범위의 최소 학습 건수, 기본 200)에 못 미치면 NoEval('평가 불가') — 사유에 제외 건수.
  ✅ 순수 계산(train_rows)은 DB 없이 시험한다. 합성 학습 데이터는 만들지 않는다.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from app.core import ai_value_data as vd

SPLIT = (0.70, 0.15, 0.15)       # 학습 / 검증 / 시험 (시간순)


class NoEvalValue(Exception):
    pass


def split_counts(n: int) -> tuple:
    """배치 수 → (학습, 검증, 시험). 셋 다 1건 이상(3건 미만이면 나눌 수 없음)"""
    if n < 3:
        raise NoEvalValue(f"배치 기록이 {n}건이라 학습·검증·시험으로 나눌 수 없습니다.")
    va = max(1, int(round(n * SPLIT[1])))
    te = max(1, int(round(n * SPLIT[2])))
    tr = n - va - te
    if tr < 1:
        raise NoEvalValue(f"배치 기록이 {n}건이라 학습·검증·시험으로 나눌 수 없습니다.")
    return tr, va, te


def make_regressor(params: dict, use_val: bool):
    from sklearn.ensemble import HistGradientBoostingRegressor
    return HistGradientBoostingRegressor(learning_rate=params["learning_rate"], max_iter=params["max_iter"],
                                         max_depth=params["max_depth"],
                                         early_stopping=bool(use_val),
                                         n_iter_no_change=params["n_iter_no_change"],
                                         random_state=params["random_state"])


def fit(params: dict, X, y, X_val=None, y_val=None):
    """조기 멈춤(설정값 early_stopping)이 켜져 있으면 검증 배치로 멈춘다"""
    use_val = bool(params.get("early_stopping")) and X_val is not None and len(X_val) > 0
    m = make_regressor(params, use_val)
    if use_val:
        m.fit(X, y, X_val=X_val, y_val=y_val)
    else:
        m.fit(X, y)
    return m


def predict(model, X) -> list:
    return [float(v) for v in model.predict(X)]


def _mae(p, y):
    return sum(abs(a - b) for a, b in zip(p, y)) / len(y) if y else None


def train_rows(model: dict, data: dict, spec: Optional[dict], names: dict) -> dict:
    """classify 결과(data) → {est, feats, input, usage, metrics, valid, period}. 못 하면 NoEvalValue(사유)."""
    from app.core import ai_feature_usage as fu
    feats = list(model["features"])
    cnt = data["counts"]
    usable = data["usable"]
    scope = model.get("trainScope") or {}
    min_rows = int(scope.get("min_train_rows") or 200)
    excl = vd.exclude_text(cnt)
    tail = f" ({excl})" if excl else ""
    if len(usable) < min_rows:
        raise NoEvalValue(f"배치 기록이 {len(usable)}건으로 최소 {min_rows}건보다 적습니다.{tail}")
    tr, va, te = split_counts(len(usable))
    train, valid, test = usable[:tr], usable[tr:tr + va], usable[tr + va:]
    X = [[b["x"][f] for f in feats] for b in train]
    y = [b["y"] for b in train]
    Xv = [[b["x"][f] for f in feats] for b in valid]
    yv = [b["y"] for b in valid]
    Xt = [[b["x"][f] for f in feats] for b in test]
    yt = [b["y"] for b in test]
    params = model["params"]
    est = fit(params, X, y, Xv, yv)
    pt = predict(est, Xt)
    pv = predict(est, Xv)
    errs = [abs(a - b) for a, b in zip(pt, yt)]
    mae, mx = _mae(pt, yt), max(errs) if errs else None
    usage = fu.compute(est, X, y, feats, names, lambda xs: predict(est, xs),
                       random_state=params.get("random_state", 1), mode="VALUE", unit=(spec or {}).get("unit"))
    m = vd.MEASURES[model["value"]["measure"]]
    info = fu.input_info(feats, X)
    info.update({"kind": "VALUE", "measure": model["value"]["measure"], "unit": m["unit"]})
    lo, hi = (spec or {}).get("lo"), (spec or {}).get("hi")
    out_real = sum(1 for v in yt if (lo is not None and v < lo) or (hi is not None and v > hi))
    metrics = {"trainRows": tr, "validRows": va, "testRows": te, "excluded": {k: cnt[k] for k in ("NO_LABEL", "NO_TEMP", "NO_VALUE")},
               "total": cnt["total"], "labeled": cnt["labeled"],
               "mae": round(mae, 3) if mae is not None else None, "maxErr": round(mx, 3) if mx is not None else None,
               "validMae": round(_mae(pv, yv), 3) if yv else None,
               "iterations": int(getattr(est, "n_iter_", 0) or 0), "unit": m["unit"], "measureName": m["name"],
               "testOutOfSpec": out_real}
    fmt = lambda d: d.strftime("%Y-%m-%d %H:%M")
    valid_out = {"kind": "VALUE", "measure": model["value"]["measure"], "measureName": m["name"], "unit": m["unit"],
                 "spec": {"lo": lo, "hi": hi, "text": (spec or {}).get("text")},
                 "mae": metrics["mae"], "maxErr": metrics["maxErr"], "trainRows": tr, "validRows": va, "testRows": te,
                 "testOutOfSpec": out_real,
                 "testFrom": fmt(test[0]["end"]), "testTo": fmt(test[-1]["end"]),
                 "rows": [{"w": b["workCode"], "lot": b.get("lotNo"), "t": fmt(b["end"]), "p": round(p, 3), "y": round(b["y"], 3)}
                          for b, p in zip(test, pt)]}
    return {"est": est, "feats": feats, "input": info, "usage": usage, "metrics": metrics, "valid": valid_out,
            "period": {"trainFrom": train[0]["start"], "trainTo": train[-1]["end"],
                       "validFrom": test[0]["start"], "validTo": test[-1]["end"]}}


def note(m: dict) -> str:
    """평가 메모(버전 목록) — 값 예측"""
    ex = vd.exclude_text(m.get("excluded") or {})
    parts = [f"학습 {m['trainRows']}배치 · 검증 {m['validRows']}배치 · 시험 {m['testRows']}배치",
             f"맞힐 값: {m['measureName']}({m['unit']})"]
    if m.get("mae") is not None:
        parts.append(f"시험 평균 오차 {m['mae']} · 가장 큰 오차 {m['maxErr']}")
    if ex:
        parts.append(ex)
    return " · ".join(parts)


def feature_names(fac) -> dict:
    return {c["code"]: c["name"] for c in vd.feature_catalog(fac)}


async def train_job(model: dict, now: datetime) -> tuple:
    """→ (결과|None, 평가 불가 사유|None, 시작, 끝) — ai_model_train 공통 흐름이 버전을 저장한다"""
    frm, to = vd.value_range(model.get("trainScope") or {}, now)
    fac, _p = vd.parse_target(model["targetId"])
    measure = (model.get("value") or {}).get("measure")
    data = await asyncio.to_thread(vd.load_batches, model["targetId"], measure, frm, to, model["features"])
    spec = await asyncio.to_thread(vd.spec_of, model["targetId"], measure)
    names = await asyncio.to_thread(feature_names, fac)
    try:
        res = await asyncio.to_thread(train_rows, model, data, spec, names)
    except NoEvalValue as e:
        return None, str(e), frm, to
    if model.get("autoRepeat"):        # 후속(12-30) 자동 추천 안정성 — 배치 순서대로 등분해 한 덩어리씩 빼고 다시 학습
        from app.core import ai_model_train as tr
        res["repeatUsages"] = await asyncio.to_thread(
            tr.repeat_usages, model, data["usable"],
            lambda m2, part: train_rows(m2, {**data, "usable": part}, spec, names))
    return res, None, frm, to


async def check(c: dict, now: datetime) -> dict:
    """학습 가능 여부(값 예측) — 이 설정으로 조회된 배치 수, 정답 연결 배치 수, 학습에 쓸 수 있는 배치 수"""
    frm, to = vd.value_range(c["scope"], now)
    data = await asyncio.to_thread(vd.load_batches, c["target"], c["measure"], frm, to, c["features"])
    cnt = data["counts"]
    return {"kind": "VALUE", "verdict": "OK" if cnt["usable"] >= c["minRows"] else "LACK_ROWS",
            "rows": cnt["total"], "labeled": cnt["labeled"], "usable": cnt["usable"], "minRows": c["minRows"],
            "excluded": {k: cnt[k] for k in ("NO_LABEL", "NO_TEMP", "NO_VALUE")},
            "range": {"from": frm.strftime("%Y-%m-%d %H:%M"), "to": to.strftime("%Y-%m-%d %H:%M")}}


__all__ = ["SPLIT", "NoEvalValue", "split_counts", "fit", "predict", "train_rows", "note", "train_job", "check"]
