"""
run_hardness_gb.py — 실험 A: 경도 예측(회귀), 설비별 (2026-12-21)

분할: 배치 시작 시각 순서로 학습 60 / 검증 20 / 테스트 20 (무작위 분할 안 씀, 배치 단위).
비교(같은 테스트 구간): 기준1 전체 평균 · 기준2 품목별 평균 · 기준3 Ridge · 부스팅(HistGradientBoostingRegressor)
  - Ridge alpha, 부스팅 학습률·반복 횟수는 검증 구간 MAE 로 고른다. 부스팅 반복 횟수는 staged_predict 로 직접 고른다
    (sklearn 자동 조기 종료는 검증을 무작위로 떼서 쓰지 않음).
  - 고른 설정으로 학습+검증 구간에 다시 맞춘 뒤 테스트 구간을 한 번만 본다.
출력: results/hardness_<설비>.json, results/hardness_scatter_<설비>.csv, models/hardness_<설비>.joblib(+ .json 메타)
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from experiments.gb import gbx

FEATURE_PREFIX = ("avg_", "hold_", "cool_")
EXTRA = ("cp_integral", "oil_temp", "weight")


def _features(d: pd.DataFrame) -> list:
    cols = [c for c in d.columns if c.startswith(FEATURE_PREFIX) or c in EXTRA]
    return [c for c in cols if d[c].notna().mean() >= 0.9 and d[c].nunique() > 1]


def _design(d, feats, prods):
    """수치 지표 + 품목 번호(부스팅 범주형) / Ridge 는 품목 원핫"""
    X = d[feats].astype(float).copy()
    X["prod"] = d.prod_code.map({p: i for i, p in enumerate(prods)}).fillna(-1).astype(float)
    return X


def _ridge_X(X, prods):
    R = X.drop(columns=["prod"]).copy()
    for i, p in enumerate(prods):
        R[f"prod_{p}"] = (X["prod"] == i).astype(float)
    return R.fillna(R.median())


def _metrics(y, p, lo, hi):
    out = {"MAE": gbx.r(mean_absolute_error(y, p)), "RMSE": gbx.r(np.sqrt(mean_squared_error(y, p)))}
    ok = lo.notna() & hi.notna()
    if ok.any():
        act = (y[ok] >= lo[ok]) & (y[ok] <= hi[ok])
        pre = (p[ok] >= lo[ok]) & (p[ok] <= hi[ok])
        out.update({"judgeAccuracy": gbx.r((act == pre).mean() * 100, 1),
                    "passPredFail": int((act & ~pre).sum()), "failPredPass": int((~act & pre).sum()),
                    "actualFail": int((~act).sum())})
    return out


def run_fac(fac, rows, cfg):
    hc, bc, rs = cfg["hardness"], cfg["boosting"], cfg["random_state"]
    d = rows[rows.fac_code == fac].sort_values("work_strt").reset_index(drop=True)
    d["part"] = gbx.time_split(d.work_strt, cfg["split"])
    feats = _features(d)
    prods = sorted(d.prod_code.dropna().unique())
    X, y = _design(d, feats, prods), d.y.astype(float)
    tr, va, te = (d.part == "train"), (d.part == "valid"), (d.part == "test")
    trva = tr | va
    res = {"facility": fac, "rows": len(d), "features": feats + ["prod(범주형)"],
           "split": {k: {"n": int(m.sum()), "from": d.work_strt[m].min(), "to": d.work_strt[m].max()}
                     for k, m in (("train", tr), ("valid", va), ("test", te))},
           "trainN": int(tr.sum()), "trainValidN": int(trva.sum())}
    res["evaluable"] = bool(trva.sum() >= hc["min_batches"])
    res["verdictNote"] = None if res["evaluable"] else f"학습 건수 {int(trva.sum())}건 < 기준 {hc['min_batches']}건 — 평가 불가, 참고용"

    lo, hi = d.y_min.astype(float), d.y_max.astype(float)
    preds = {}
    # 기준1 전체 평균
    preds["기준1 전체 평균"] = np.full(te.sum(), y[trva].mean())
    # 기준2 품목별 평균(없는 품목은 전체 평균)
    pm = d[trva].groupby("prod_code").y.mean()
    preds["기준2 품목별 평균"] = d.prod_code[te].map(pm).fillna(y[trva].mean()).to_numpy()
    # 기준3 Ridge — alpha 는 검증 MAE
    RX = _ridge_X(X, prods)
    best_a, best = None, None
    for a in hc["ridge_alphas"]:
        m = make_pipeline(StandardScaler(), Ridge(alpha=a)).fit(RX[tr], y[tr])
        e = mean_absolute_error(y[va], m.predict(RX[va]))
        if best is None or e < best:
            best_a, best = a, e
    ridge = make_pipeline(StandardScaler(), Ridge(alpha=best_a)).fit(RX[trva], y[trva])
    preds["기준3 Ridge"] = ridge.predict(RX[te])
    res["ridgeAlpha"] = best_a
    # 부스팅 — 학습률 후보 × 반복 횟수(staged_predict)를 검증 MAE 로
    cat = [X.columns.get_loc("prod")]
    choice = None
    for lr in bc["learning_rate_candidates"]:
        g = HistGradientBoostingRegressor(learning_rate=lr, max_iter=bc["max_iter"], max_depth=bc["max_depth"],
                                          early_stopping=False, categorical_features=cat, random_state=rs)
        g.fit(X[tr], y[tr])
        errs = [mean_absolute_error(y[va], p) for p in g.staged_predict(X[va])]
        i = int(np.argmin(errs))
        if choice is None or errs[i] < choice[2]:
            choice = (lr, i + 1, errs[i])
    lr, iters, verr = choice
    gb = HistGradientBoostingRegressor(learning_rate=lr, max_iter=iters, max_depth=bc["max_depth"], early_stopping=False,
                                       categorical_features=cat, random_state=rs).fit(X[trva], y[trva])
    preds["부스팅"] = gb.predict(X[te])
    res["boosting"] = {"learning_rate": lr, "iterations": iters, "validMAE": gbx.r(verr)}

    yt = y[te].reset_index(drop=True)
    lot, hit = lo[te].reset_index(drop=True), hi[te].reset_index(drop=True)
    res["results"] = {k: _metrics(yt, pd.Series(v), lot, hit) for k, v in preds.items()}
    # 품목별 MAE
    pt = d.prod_code[te].reset_index(drop=True)
    per = []
    for p in sorted(pt.unique()):
        mk = (pt == p).to_numpy()
        per.append({"prod": p, "n": int(mk.sum()), "ref": bool(mk.sum() >= hc["min_per_product"]),
                    **{k: gbx.r(mean_absolute_error(yt[mk], np.asarray(v)[mk])) for k, v in preds.items()}})
    res["perProduct"] = per
    # 지표 중요도 — 테스트 구간 permutation importance
    pi = permutation_importance(gb, X[te], y[te], scoring="neg_mean_absolute_error", n_repeats=20, random_state=rs)
    res["importance"] = sorted([{"feature": c, "mean": gbx.r(pi.importances_mean[i], 4), "std": gbx.r(pi.importances_std[i], 4)}
                                for i, c in enumerate(X.columns)], key=lambda x: -(x["mean"] or 0))
    # 판단
    b = res["results"]
    best_base = min(b["기준2 품목별 평균"]["MAE"], b["기준3 Ridge"]["MAE"])
    gain = (best_base - b["부스팅"]["MAE"]) / best_base if best_base else 0
    res["gainVsBest"] = gbx.r(gain * 100, 1)
    res["verdict"] = ("이점 있음" if gain >= hc["clear_gain"] else "이 데이터에서는 이점 없음")
    res["targetStd"] = {"train+valid": gbx.r(y[trva].std()), "test": gbx.r(yt.std())}
    res["pointStdMean"] = gbx.r(d.point_std.mean())
    res["ngInTest"] = int((d.judge[te] == "NG").sum())
    # 산점도 데이터
    sc = pd.DataFrame({"work_code": d.work_code[te].values, "work_strt": d.work_strt[te].values, "prod_code": pt,
                       "actual": yt, **{k: np.asarray(v) for k, v in preds.items()}})
    sc.to_csv(gbx.RESULTS / f"hardness_scatter_{fac}.csv", index=False, encoding="utf-8-sig")
    # v2 공통 실험 항목(5-A-3·4·5)
    res["v2"] = hardness_v2(fac, d, X, y, trva.to_numpy(), te.to_numpy(), feats, cat, lr, iters, gb, ridge, RX, lo, hi, cfg)
    # 모델 저장 + 메타
    gbx.MODELS.mkdir(exist_ok=True)
    joblib.dump(gb, gbx.MODELS / f"hardness_{fac}.joblib")
    gbx.write_json({"facility": fac, "kind": "HistGradientBoostingRegressor", "train": res["split"]["train"],
                    "valid": res["split"]["valid"], "fitOn": "train+valid", "params": res["boosting"],
                    "max_depth": bc["max_depth"], "features": list(X.columns), "counts": res["split"],
                    "test": b["부스팅"], "versions": gbx.versions()}, gbx.MODELS / f"hardness_{fac}.json")
    return res


def _mae(a, b):
    return gbx.r(mean_absolute_error(a, b)) if len(a) else None


def hardness_v2(fac, d, X, y, trva, te, feats, cat, lr, iters, gb, ridge, RX, lo, hi, cfg):
    """v2 — 학습 데이터 범위 비교(5-A-3), 학습 범위 밖 분석(5-A-4), 건별 기여도(5-A-5). 시험 구간은 본 실험과 같다."""
    from experiments.gb import gbv2
    bc, rs = cfg["boosting"], cfg["random_state"]
    min_rows = cfg["min_train_rows"]["hardness"]
    yt = y[te].to_numpy()
    out = {}
    # 5-A-3 — 부스팅 설정(학습률·반복)은 본 실험에서 고른 값 고정, 학습에 쓰는 행만 바꾼다
    sc = []
    for v in gbv2.scope_variants(d.work_strt, trva, cfg, fac):
        row = {"key": v["key"], "label": v["label"], "note": v["note"]}
        if v["mask"] is None:
            row["status"] = "평가 불가"
            sc.append(row)
            continue
        m = v["mask"]
        row.update({"rows": int(m.sum()), "measured": int(y[m].notna().sum()),
                    "from": d.work_strt[m].min(), "to": d.work_strt[m].max()})
        if v["weight"] is not None:
            w = v["weight"][m]
            row["effectiveRows"] = gbx.r(w.sum() ** 2 / (w ** 2).sum(), 1)       # 가중 후 실질 건수
        if m.sum() < min_rows:
            row["status"] = "평가 불가"
            row["note"] = ((row["note"] + " / ") if row["note"] else "") + f"학습 {int(m.sum())}건 < 최소 {min_rows}건 — 학습하지 않음"
            sc.append(row)
            continue
        g = HistGradientBoostingRegressor(learning_rate=lr, max_iter=iters, max_depth=bc["max_depth"], early_stopping=False,
                                          categorical_features=cat, random_state=rs)
        g.fit(X[m], y[m], sample_weight=None if v["weight"] is None else v["weight"][m])
        row.update({"status": "평가", "testMAE": _mae(yt, g.predict(X[te]))})
        sc.append(row)
    out["trainScope"] = {"minTrainRows": min_rows, "variants": sc}
    # 5-A-4 — 학습(학습+검증) 구간의 지표별 최소·최대, 시험 구간 행 중 벗어난 비율, 범위 안/밖 MAE
    rng = gbv2.range_table(X[trva], feats)
    Xte = X[te].reset_index(drop=True)
    p_gb, p_rd = gb.predict(X[te]), ridge.predict(RX[te])
    new_prod = ~np.isin(Xte["prod"].to_numpy(), np.unique(X["prod"][trva]))
    levels = []
    for mg in cfg["out_of_range"]["margins"]:
        f, _w = gbv2.out_of_range_flags(Xte, rng, mg)
        f = f | new_prod
        levels.append({"margin": mg, "outRows": int(f.sum()), "outShare": gbx.r(f.mean() * 100, 1),
                       "inMAE": _mae(yt[~f], p_gb[~f]), "outMAE": _mae(yt[f], p_gb[f]),
                       "ridgeInMAE": _mae(yt[~f], p_rd[~f]), "ridgeOutMAE": _mae(yt[f], p_rd[f])})
    f0, which0 = gbv2.out_of_range_flags(Xte, rng, 0.0)
    cnt = pd.Series([c for w in which0 for c in w]).value_counts().head(8)
    out["outOfRange"] = {"testRows": int(te.sum()), "newProductRows": int(new_prod.sum()), "levels": levels,
                         "topFeatures": [{"feature": k, "rows": int(v)} for k, v in cnt.items()],
                         "isolation": gbv2.iso_catch(X[trva], Xte, f0 | new_prod, feats, rs),
                         "proposal": _range_proposal(levels, cfg)}
    # 5-A-5 — 예측이 규격 경계에 가까운 건 + 합부를 틀린 건
    lot, hit = lo[te].to_numpy(), hi[te].to_numpy()
    dist = np.nanmin(np.vstack([np.abs(p_gb - lot), np.abs(p_gb - hit)]), axis=0)
    act = (yt >= lot) & (yt <= hit)
    pre = (p_gb >= lot) & (p_gb <= hit)
    wrong = np.where((act != pre) & ~np.isnan(lot) & ~np.isnan(hit))[0].tolist()
    k = cfg["contrib"]["examples"]
    order = [i for i in np.argsort(np.nan_to_num(dist, nan=1e9)) if i not in wrong]
    idx = (wrong + order)[:k]
    method, contrib, base = gbv2.contributions(gb, X[trva], Xte.iloc[idx], gb.predict, cat_cols=("prod",))
    ex, rows_csv = [], []
    for n, (i, cdict) in enumerate(zip(idx, contrib), 1):
        ex.append({"no": n, "pred": gbx.r(p_gb[i], 2), "actual": gbx.r(yt[i], 2), "lo": gbx.r(lot[i], 2), "hi": gbx.r(hit[i], 2),
                   "distToSpec": gbx.r(dist[i], 2), "judgeWrong": bool(i in wrong), "outOfRange": bool(f0[i] or new_prod[i]),
                   "top": gbv2.top_contrib(cdict)})
        rows_csv.append({"no": n, "work_code": d.work_code[te].iloc[i], "prod_code": d.prod_code[te].iloc[i],
                         "pred": p_gb[i], "actual": yt[i], **{f"c_{c}": v for c, v in cdict.items()}})
    pd.DataFrame(rows_csv).to_csv(gbx.RESULTS / f"contributions_hardness_{fac}.csv", index=False, encoding="utf-8-sig")
    out["contributions"] = {"method": method, "base": gbx.r(base, 3) if base is not None else None,
                            "unit": "HRC", "examples": ex}
    return out


def _range_proposal(levels, cfg):
    oc = cfg["out_of_range"]
    for lv in levels:
        if lv["outRows"] >= oc["min_out_rows"] and lv["inMAE"] and lv["outMAE"] and lv["outMAE"] >= lv["inMAE"] * oc["error_ratio"]:
            return (f"지표 하나라도 학습 최소~최대 폭의 {int(lv['margin'] * 100)}%를 넘게 벗어나거나 새 품목이면 '학습 범위 밖(참고용)'으로 표시 — "
                    f"이때 범위 밖 MAE {lv['outMAE']}가 범위 안 {lv['inMAE']}의 {oc['error_ratio']}배 이상")
    return "범위 밖 건의 오차가 범위 안보다 뚜렷하게 크지 않거나 건수가 적어 표시 규칙을 제안하지 않음"


def main():
    cfg = gbx.config()
    gbx.RESULTS.mkdir(exist_ok=True)
    rows = gbx.load("hardness_rows")
    for fac in gbx.FACS:
        res = run_fac(fac, rows, cfg)
        gbx.write_json(res, gbx.RESULTS / f"hardness_{fac}.json")
        print(fac, res["verdict"], "|", res["verdictNote"] or "평가 가능",
              {k: v["MAE"] for k, v in res["results"].items()})


if __name__ == "__main__":
    main()
