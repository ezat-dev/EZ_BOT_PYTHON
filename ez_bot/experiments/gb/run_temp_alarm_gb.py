"""
run_temp_alarm_gb.py — 실험 B: 온도 기준 이탈 예측(분류), 설비별 (2026-12-21)

행: build_features_temp 의 유지(HOLD) 행만. 분할: 날짜 단위 시간순 학습 60 / 검증 20 / 테스트 20.
비교(같은 테스트 구간)
  기준1 항상 정상 · 기준2 기존 추세 규칙 재생(rule_alert) · 기준3 격리(IsolationForest 낯섦 점수) · 부스팅(HistGradientBoostingClassifier)
  부스팅: 사건 가중치(balanced/없음) × 학습률 후보 × 반복 횟수(staged_predict_proba)를 검증 구간 AP 로 고른 뒤
          학습+검증으로 다시 맞추고 테스트 구간을 한 번만 본다.
보고: 구간별 행·사건 행·서로 다른 사건 수 / 테스트 정밀도·재현율·AP / 알림 기준별 주당 오경보·놓친 사건·여유 시간 /
      지표 중요도(permutation, AP) / 존별 결과 / 누출 점검(정답 섞기, 학습·테스트 AP 차이)
출력: results/temp_<설비>.json, models/temp_<설비>_<H>h.joblib(+ .json)
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, precision_score, recall_score

from experiments.gb import gbx

NUM = ["dev_mean", "dev_std", "dev_slope", "lo_margin", "hi_margin", "adj_diff", "recent_alarms"]


def _X(d, zones):
    X = d[NUM].astype(float).copy()
    X["zone"] = d.zone.map({z: i for i, z in enumerate(zones)}).astype(float)
    return X


def _ap(y, s):
    return gbx.r(average_precision_score(y, s), 4) if y.sum() > 0 else None


def _alert_eval(d, alert, H, onsets, weeks):
    """행 단위 알림 → 주당 오경보(알림 묶음 뒤 H 시간 안 사건 없음), 놓친 사건, 여유 시간(시간)"""
    d = d.assign(a=alert)
    fa, groups = 0, 0
    lead, missed = [], 0
    for z, g in d.groupby("zone"):
        g = g.sort_values("t")
        on = onsets.get(z, np.array([], dtype="datetime64[ns]"))
        # 알림 묶음 — 연속(10분 간격) 알림을 하나로
        starts = g.t_end[g.a & ~(g.a.shift(1, fill_value=False) & ((g.t - g.t.shift(1)) <= pd.Timedelta(minutes=10)))]
        for s in starts.to_numpy():
            groups += 1
            if not ((on > s) & (on <= s + np.timedelta64(H, "h"))).any():
                fa += 1
        at = g.t_end[g.a].to_numpy()
        for o in on:
            w = at[(at < o) & (at >= o - np.timedelta64(H, "h"))]
            if len(w):
                lead.append((o - w.min()) / np.timedelta64(1, "h"))
            else:
                missed += 1
    return {"alertGroups": groups, "falseAlarmsPerWeek": gbx.r(fa / weeks, 1), "missedEvents": missed,
            "detectedEvents": len(lead), "leadHoursMedian": gbx.r(np.median(lead), 1) if lead else None}


def _row_metrics(y, alert):
    return {"precision": gbx.r(precision_score(y, alert, zero_division=0) * 100, 1),
            "recall": gbx.r(recall_score(y, alert, zero_division=0) * 100, 1), "alertRows": int(alert.sum())}


def run_fac(fac, R, E, cfg):
    tc, bc, rs = cfg["temp_alarm"], cfg["boosting"], cfg["random_state"]
    all_rows = R[R.fac_code == fac]
    d = all_rows[all_rows.state == "HOLD"].dropna(subset=["dev_mean", "lo_margin", "hi_margin"]).copy()
    d = d.sort_values("t").reset_index(drop=True)
    zones = sorted(d.zone.unique())
    d["day"] = d.t.dt.normalize()
    d["part"] = gbx.time_split(d.day, cfg["split"])
    res = {"facility": fac, "holdRows": len(d), "excludedRows": all_rows.state.value_counts().drop("HOLD", errors="ignore").to_dict(),
           "disturbRows": int(d.disturb.sum()), "zones": zones, "horizons": {}}
    if not len(d):
        res["verdictNote"] = "유지 상태 행이 없습니다 — 평가 불가"
        return res
    ev = E[E.fac_code == fac] if len(E) else E
    days = {p: (d.day[d.part == p].min(), d.day[d.part == p].max()) for p in ("train", "valid", "test")}
    res["split"] = {p: {"from": a, "to": b, "rows": int((d.part == p).sum())} for p, (a, b) in days.items()}
    X = _X(d, zones)
    tr, va, te = (d.part == "train").to_numpy(), (d.part == "valid").to_numpy(), (d.part == "test").to_numpy()
    trva = tr | va
    test_from, test_to = days["test"][0], days["test"][1] + pd.Timedelta(days=1)
    weeks = max((test_to - test_from) / pd.Timedelta(days=7), 1e-9)
    test_onsets = {}
    if len(ev):
        tev = ev[(ev.onset >= test_from) & (ev.onset < test_to)]
        test_onsets = {z: g.onset.to_numpy() for z, g in tev.groupby("zone")}
    for H in tc["horizons_h"]:
        y = d[f"label_{H}h"].astype(int).to_numpy()
        h = {"counts": {}}
        for p, m in (("train", tr), ("valid", va), ("test", te)):
            pe = ev[(ev.onset >= days[p][0]) & (ev.onset < days[p][1] + pd.Timedelta(days=1))] if len(ev) else ev
            h["counts"][p] = {"rows": int(m.sum()), "eventRows": int(y[m].sum()), "distinctEvents": int(len(pe))}
        n_test_ev = h["counts"]["test"]["distinctEvents"]
        h["evaluable"] = bool(n_test_ev >= tc["min_events"])
        h["note"] = None if h["evaluable"] else f"테스트 구간 서로 다른 사건 {n_test_ev}건 < 기준 {tc['min_events']}건 — 평가 불가, 참고용"
        yt = y[te]
        if y[tr].sum() == 0 or y[tr].sum() == tr.sum():
            h["skipped"] = "학습 구간 정답이 한쪽뿐이라 분류 모델을 만들 수 없습니다."
            res["horizons"][f"{H}h"] = h
            continue
        methods = {}
        # 기준1 항상 정상
        methods["기준1 항상 정상"] = {"ap": gbx.r(yt.mean(), 4), **_row_metrics(yt, np.zeros_like(yt)),
                                   **_alert_eval(d[te], np.zeros(te.sum(), bool), H, test_onsets, weeks)}
        # 기준2 기존 추세 규칙
        ra = d.rule_alert.to_numpy()[te].astype(bool)
        methods["기준2 기존 추세 규칙"] = {"ap": _ap(yt, ra.astype(float)), **_row_metrics(yt, ra),
                                     **_alert_eval(d[te], ra, H, test_onsets, weeks)}
        # 기준3 격리 — 학습 구간 전체로 맞춤, 알림 = 학습 점수 95% 이상
        iso = IsolationForest(n_estimators=200, random_state=rs).fit(X[NUM][trva].fillna(0))
        s_tr = -iso.score_samples(X[NUM][trva].fillna(0))
        s_te = -iso.score_samples(X[NUM][te].fillna(0))
        ia = s_te >= np.quantile(s_tr, 0.95)
        methods["기준3 격리"] = {"ap": _ap(yt, s_te), **_row_metrics(yt, ia), **_alert_eval(d[te], ia, H, test_onsets, weeks),
                              "alertRule": "학습 점수 상위 5%"}
        # 부스팅
        cat = [X.columns.get_loc("zone")]
        best = None
        if y[va].sum() > 0:
            for cw in ("balanced", None):
                for lr in bc["learning_rate_candidates"]:
                    g = HistGradientBoostingClassifier(learning_rate=lr, max_iter=bc["max_iter"], max_depth=bc["max_depth"],
                                                       early_stopping=False, class_weight=cw, categorical_features=cat,
                                                       random_state=rs).fit(X[tr], y[tr])
                    aps = [average_precision_score(y[va], p[:, 1]) for p in g.staged_predict_proba(X[va])]
                    i = int(np.argmax(aps))
                    if best is None or aps[i] > best[3]:
                        best = (cw, lr, i + 1, aps[i])
        else:
            best = ("balanced", bc["learning_rate"], 100, None)
            h["selectNote"] = "검증 구간에 사건이 없어 기본 설정(balanced, 0.05, 100회)을 썼습니다."
        cw, lr, iters, vap = best
        gb = HistGradientBoostingClassifier(learning_rate=lr, max_iter=iters, max_depth=bc["max_depth"], early_stopping=False,
                                            class_weight=cw, categorical_features=cat, random_state=rs).fit(X[trva], y[trva])
        pt = gb.predict_proba(X[te])[:, 1]
        h["boosting"] = {"class_weight": cw or "none", "learning_rate": lr, "iterations": iters, "validAP": gbx.r(vap, 4),
                         "trainAP": _ap(y[trva], gb.predict_proba(X[trva])[:, 1]), "testAP": _ap(yt, pt)}
        h["boostingByThreshold"] = [{"threshold": th, **_row_metrics(yt, pt >= th),
                                     **_alert_eval(d[te], pt >= th, H, test_onsets, weeks)} for th in tc["thresholds"]]
        methods["부스팅"] = {"ap": _ap(yt, pt), **_row_metrics(yt, pt >= 0.5), **_alert_eval(d[te], pt >= 0.5, H, test_onsets, weeks),
                           "alertRule": "확률 0.5 이상"}
        h["methods"] = methods
        # 누출 점검 — 학습 정답을 섞어 맞춘 모델의 테스트 AP(사건 비율 근처여야 정상)
        rng = np.random.default_rng(rs)
        ysh = y[trva].copy()
        rng.shuffle(ysh)
        gs = HistGradientBoostingClassifier(learning_rate=lr, max_iter=iters, max_depth=bc["max_depth"], early_stopping=False,
                                            class_weight=cw, categorical_features=cat, random_state=rs).fit(X[trva], ysh)
        h["leakCheck"] = {"shuffledLabelTestAP": _ap(yt, gs.predict_proba(X[te])[:, 1]), "testEventRate": gbx.r(yt.mean(), 4)}
        # 지표 중요도
        if yt.sum() > 0:
            pi = permutation_importance(gb, X[te], yt, scoring="average_precision", n_repeats=10, random_state=rs)
            h["importance"] = sorted([{"feature": c, "mean": gbx.r(pi.importances_mean[i], 4)} for i, c in enumerate(X.columns)],
                                     key=lambda x: -(x["mean"] or 0))
        # 존별 (부스팅 0.5 / 기존 규칙)
        zr = []
        dz = d[te].reset_index(drop=True)
        for z in zones:
            mk = (dz.zone == z).to_numpy()
            n_ev = len(test_onsets.get(z, []))
            one = {zz: v for zz, v in test_onsets.items() if zz == z}
            zr.append({"zone": z, "testEvents": n_ev, "ref": bool(n_ev >= tc["min_events_zone"]), "rows": int(mk.sum()),
                       "eventRows": int(yt[mk].sum()), "boostingAP": _ap(yt[mk], pt[mk]),
                       "boosting": _alert_eval(dz[mk], pt[mk] >= 0.5, H, one, weeks),
                       "rule": _alert_eval(dz[mk], ra[mk], H, one, weeks)})
        h["zones"] = zr
        res["horizons"][f"{H}h"] = h
        joblib.dump(gb, gbx.MODELS / f"temp_{fac}_{H}h.joblib")
        gbx.write_json({"facility": fac, "horizonH": H, "kind": "HistGradientBoostingClassifier", "fitOn": "train+valid",
                        "split": res["split"], "params": h["boosting"], "max_depth": bc["max_depth"], "features": list(X.columns),
                        "counts": h["counts"], "test": methods["부스팅"], "versions": gbx.versions()},
                       gbx.MODELS / f"temp_{fac}_{H}h.json")
        print(fac, f"{H}h", "test 사건", n_test_ev, "AP gb", methods["부스팅"]["ap"], "rule", methods["기준2 기존 추세 규칙"]["ap"],
              "base", methods["기준1 항상 정상"]["ap"])
    return res


def rolling_reference(fac, R, E, cfg, n_splits=4):
    """참고 평가 — 테스트 구간에 사건이 적을 때(요청서 4-2: 건수가 적으면 TimeSeriesSplit) 날짜 단위 시간순 확장 분할.
       설정은 고정(학습률 0.05, 반복 200, balanced)으로 두고 조정하지 않는다 — 접힌 구간마다 테스트를 한 번씩만 본다.
       ⚠️ 본 평가가 아니라 참고용. 사건이 몰린 기간만 쓰므로 운영 성능으로 읽으면 안 된다."""
    from sklearn.model_selection import TimeSeriesSplit
    tc, bc, rs = cfg["temp_alarm"], cfg["boosting"], cfg["random_state"]
    d = R[(R.fac_code == fac) & (R.state == "HOLD")].dropna(subset=["dev_mean", "lo_margin", "hi_margin"]).sort_values("t").reset_index(drop=True)
    ev = E[E.fac_code == fac] if len(E) else E
    if not len(d) or not len(ev):
        return {"note": "사건이 없어 참고 평가도 할 수 없습니다."}
    zones = sorted(d.zone.unique())
    X = _X(d, zones)
    days = np.array(sorted(d.t.dt.normalize().unique()))
    out = {"setting": "학습률 0.05, 반복 200, class_weight balanced (고정)", "folds": {}}
    for H in tc["horizons_h"]:
        y = d[f"label_{H}h"].astype(int).to_numpy()
        folds = []
        for k, (itr, ite) in enumerate(TimeSeriesSplit(n_splits=n_splits).split(days)):
            tr = d.t.dt.normalize().isin(days[itr]).to_numpy()
            te = d.t.dt.normalize().isin(days[ite]).to_numpy()
            yt = y[te]
            f0, f1 = pd.Timestamp(days[ite][0]), pd.Timestamp(days[ite][-1]) + pd.Timedelta(days=1)
            n_ev = int(((ev.onset >= f0) & (ev.onset < f1)).sum())
            row = {"fold": k + 1, "test": f"{f0:%m-%d}~{(f1 - pd.Timedelta(days=1)):%m-%d}", "testRows": int(te.sum()),
                   "eventRate": gbx.r(yt.mean() * 100, 1), "distinctEvents": n_ev}
            if y[tr].min() == y[tr].max() or yt.sum() == 0 or yt.sum() == len(yt):
                row["note"] = "정답이 한쪽뿐 — 계산 안 함"
                folds.append(row)
                continue
            g = HistGradientBoostingClassifier(learning_rate=0.05, max_iter=200, max_depth=bc["max_depth"], early_stopping=False,
                                               class_weight="balanced", categorical_features=[X.columns.get_loc("zone")],
                                               random_state=rs).fit(X[tr], y[tr])
            p = g.predict_proba(X[te])[:, 1]
            ra = d.rule_alert.to_numpy()[te].astype(bool)
            row.update({"boostingAP": _ap(yt, p), "ruleAP": _ap(yt, ra.astype(float)), "baseAP": gbx.r(yt.mean(), 4),
                        "boosting@0.5": _row_metrics(yt, p >= 0.5), "rule": _row_metrics(yt, ra)})
            folds.append(row)
        out["folds"][f"{H}h"] = folds
    return out


def main():
    cfg = gbx.config()
    gbx.MODELS.mkdir(exist_ok=True)
    R, E = gbx.load("temp_rows"), gbx.load("temp_events")
    for fac in gbx.FACS:
        res = run_fac(fac, R, E, cfg)
        res["rollingReference"] = rolling_reference(fac, R, E, cfg)
        gbx.write_json(res, gbx.RESULTS / f"temp_{fac}.json")


if __name__ == "__main__":
    main()
