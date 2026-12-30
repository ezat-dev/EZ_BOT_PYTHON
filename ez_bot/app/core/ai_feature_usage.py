"""
ai_feature_usage.py — 학습한 모델의 "지표 사용 현황" 계산과 운영 입력 만들기
(2026-12-28 사용자 요청: claude-code-prompt-boosting-unified.md 4단계 C)

  학습이 끝날 때 한 번 계산해 버전과 함께 저장한다(usage_json). 화면을 열 때 다시 계산하지 않는다.
  · 사용 / 미사용  — 그 지표만 학습 중앙값으로 바꿔 예측했을 때 결과가 하나라도 달라지면 '사용'.
                     ⚠️ HistGradientBoosting 은 분할 횟수(사용 횟수)를 공식 API 로 주지 않아 '사용 횟수' 열은 두지 않는다(사용자 승인 12-28).
  · 중요도         — sklearn permutation_importance(학습 기록, 구분력 AUC 기준, 음수는 0) → 합이 100%가 되게 비율.
  · 값 범위, 값이 바뀐 시간(가장 흔한 값과 다른 행 수), 같이 움직이는 지표(스피어만 |ρ| 최대 1개, 0.7 이상만)
  · 구간별 문제 발생 비율 — 분위수로 3구간(값이 거의 고정이면 줄임)
  · 미사용 이유 후보(자동 추정, 확정 아님) — 아래 THRESHOLDS 한 곳에서 기준을 관리한다(사용자 승인 12-28).

  운영 입력(C-4): build_input(저장된 입력 항목 목록, 행) — 저장된 순서대로 만든다. 하나라도 없으면 InputMismatch
  ("입력 항목 불일치"). 지표 등록 순서(sort_no)에는 의존하지 않는다.
  ✅ 순수 계산 — DB·파일·수집기를 부르지 않는다(시험은 이 파일 함수로).
"""
from __future__ import annotations

from collections import Counter

# 미사용 이유 판정 기준 — 바꾸면 다음 학습부터 반영(이미 저장된 버전은 그때 기준 그대로 usage_json 에 남는다)
THRESHOLDS = {
    "no_change_rate": 0.05,   # 값이 바뀐 행 비율이 이보다 작으면 '값 변화 없음'
    "min_changed": 30,        # 값이 바뀐 행 수가 이보다 적으면 '기록 부족'
    "dup_rho": 0.9,           # 사용 중인 지표와 |ρ| 이 이 이상이면 '다른 지표와 중복'
    "corr_show": 0.7,         # '같이 움직이는 지표' 표시 기준
    "small_effect_pp": 5.0,   # 구간별 문제 발생 비율의 최대 차이(%p)가 이보다 작으면 '영향 작음'
    "min_corr_rows": 10,      # 상관을 계산할 최소 행 수
    "bins": 3,                # 구간 수(분위수)
    "small_effect_sd": 0.25,  # 값 예측: 구간별 실제값 평균의 최대 차이가 (실제값 표준편차 × 이 값)보다 작으면 '영향 작음'
}
REASONS = (("NO_CHANGE", "값 변화 없음"), ("FEW_RECORDS", "기록 부족"), ("DUPLICATE", "다른 지표와 중복"),
           ("SMALL_EFFECT", "영향 작음"), ("CHECK", "확인 필요"))
INPUT_MISMATCH_TEXT = "입력 항목 불일치"


class InputMismatch(Exception):
    """저장된 입력 항목 목록과 지금 만들 수 있는 입력이 다름 — 예측하지 않는다"""
    def __init__(self, missing):
        super().__init__(INPUT_MISMATCH_TEXT)
        self.missing = list(missing)


def build_input(saved: list, row: dict) -> list:
    """저장된 입력 항목 순서대로 값 목록. 목록이 비었거나 하나라도 없으면(None 포함) InputMismatch."""
    if not saved:
        raise InputMismatch([])
    missing = [f for f in saved if row.get(f) is None]
    if missing:
        raise InputMismatch(missing)
    return [float(row[f]) for f in saved]


def input_info(feats: list, X: list) -> dict:
    """입력 항목 목록(순서 포함) + 지표별 최솟값·최댓값 + 행 수 (input_json)"""
    ranges = {}
    for i, f in enumerate(feats):
        col = [x[i] for x in X]
        ranges[f] = {"min": _r(min(col)) if col else None, "max": _r(max(col)) if col else None}
    return {"features": list(feats), "ranges": ranges, "rows": len(X)}


def _r(v, d=4):
    return None if v is None else round(float(v), d)


def _changed_rows(col: list) -> tuple:
    """(서로 다른 값 수, 가장 흔한 값과 다른 행 수) — 부동소수는 6자리로 맞춰 센다"""
    c = Counter(round(float(v), 6) for v in col)
    if not c:
        return 0, 0
    return len(c), len(col) - c.most_common(1)[0][1]


def _spearman(X: list, n_feat: int, min_rows: int) -> list:
    """지표 쌍 |ρ| 행렬(계산할 수 없으면 None)"""
    import numpy as np
    from scipy.stats import rankdata
    out = [[None] * n_feat for _ in range(n_feat)]
    if len(X) < min_rows:
        return out
    a = np.asarray(X, dtype=float)
    ranks = [rankdata(a[:, i]) for i in range(n_feat)]
    ok = [float(np.std(r)) > 0 for r in ranks]
    for i in range(n_feat):
        for j in range(i + 1, n_feat):
            if ok[i] and ok[j]:
                rho = abs(float(np.corrcoef(ranks[i], ranks[j])[0, 1]))
                out[i][j] = out[j][i] = rho
    return out


def bins_of(col: list, y: list, n_bins: int = 3, agg=None) -> list:
    """분위수 구간 → [{from, to, last, rows, rate}]. rate = 문제 발생 비율(%), agg 를 주면(값 예측) 실제값 평균.
       값이 하나뿐이면 구간 1개."""
    import numpy as np
    agg = agg or _rate
    if not col:
        return []
    vals = np.asarray(col, dtype=float)
    lo, hi = float(vals.min()), float(vals.max())
    if lo == hi:
        return [{"from": _r(lo), "to": _r(hi), "last": True, "rows": len(col), "rate": agg(y)}]
    edges = sorted({float(e) for e in np.quantile(vals, [k / n_bins for k in range(n_bins + 1)])})
    out = []
    for k in range(len(edges) - 1):
        a, b = edges[k], edges[k + 1]
        last = k == len(edges) - 2
        idx = [i for i, v in enumerate(col) if (a <= v <= b if last else a <= v < b)]
        if idx:
            out.append({"from": _r(a), "to": _r(b), "last": last, "rows": len(idx), "rate": agg([y[i] for i in idx])})
    return out


def _rate(ys) -> float:
    return round(sum(1 for v in ys if v) / len(ys) * 100.0, 1) if ys else 0.0


def _mean(ys):
    return round(sum(ys) / len(ys), 3) if ys else None


def compute(model, X: list, y: list, feats: list, names: dict, predict_fn, random_state=1, th: dict = None,
            mode: str = "EVENT", unit: str = None) -> dict:
    """학습 기록(X, y)과 학습한 모델로 지표 사용 현황. predict_fn(X) → 값 목록(고장 확률 % 또는 예측값).
       mode="VALUE"(값 예측, 12-29 파트 4): 중요도 = 평균 절대 오차 기준 순열 중요도, 구간별 값 = 실제값 평균, 한 행 = 배치."""
    import numpy as np
    th = {**THRESHOLDS, **(th or {})}
    is_val = mode == "VALUE"
    n, k = len(X), len(feats)
    base = predict_fn(X)
    # 사용 / 미사용 — 중앙값으로 바꿔도 예측이 같으면 모델이 쓰지 않은 지표
    used = []
    for i in range(k):
        med = float(np.median([x[i] for x in X]))
        va = predict_fn([row[:i] + [med] + row[i + 1:] for row in X])
        used.append(max(abs(a - b) for a, b in zip(base, va)) > 1e-9)
    # 중요도 — 순열 중요도(구분력 기준). 정답이 한 종류면 0
    imp = [0.0] * k
    if len(set(y)) > 1 and any(used):
        from sklearn.inspection import permutation_importance
        pi = permutation_importance(model, np.asarray(X, dtype=float), np.asarray(y),
                                    scoring="neg_mean_absolute_error" if is_val else "roc_auc",
                                    n_repeats=5, random_state=random_state)
        imp = [max(0.0, float(v)) if used[i] else 0.0 for i, v in enumerate(pi.importances_mean)]
    tot = sum(imp)
    share = [round(v / tot * 100.0, 1) if tot > 0 else 0.0 for v in imp]
    rho = _spearman(X, k, th["min_corr_rows"])
    rows = []
    for i, f in enumerate(feats):
        col = [x[i] for x in X]
        distinct, changed = _changed_rows(col)
        best = None
        for j in range(k):
            if j != i and rho[i][j] is not None and (best is None or rho[i][j] > best[1]):
                best = (j, rho[i][j])
        corr = ({"code": feats[best[0]], "name": names.get(feats[best[0]], feats[best[0]]), "rho": round(best[1], 2)}
                if best and best[1] >= th["corr_show"] else None)
        # 후속(12-30): 기준 이상 같이 움직이는 지표 전부(높은 순) — 자동 추천이 모든 쌍을 본다. corrWith 는 그중 첫째
        corr_all = sorted(({"code": feats[j], "name": names.get(feats[j], feats[j]), "rho": round(rho[i][j], 2)}
                           for j in range(k) if j != i and rho[i][j] is not None and rho[i][j] >= th["corr_show"]),
                          key=lambda c: -c["rho"])
        bins = bins_of(col, y, th["bins"], _mean if is_val else None)
        item = {"code": f, "name": names.get(f, f), "used": used[i], "importance": share[i],
                "min": _r(min(col)) if col else None, "max": _r(max(col)) if col else None,
                "distinct": distinct, "changedRows": changed, "corrWith": corr, "corrAll": corr_all, "bins": bins,
                "reasons": [], "reason": None}
        if not used[i]:
            item["reasons"] = reasons_for(i, feats, names, used, rho, distinct, changed, n, bins, th,
                                          float(np.std(y)) if is_val and y else None, unit)
            item["reason"] = item["reasons"][0]["text"]
        rows.append(item)
    rows.sort(key=lambda r: (not r["used"], -r["importance"]))
    if is_val:
        return {"rows": n, "events": None, "kind": "VALUE", "valueLabel": f"실제값 평균({unit})" if unit else "실제값 평균",
                "valueUnit": "", "rowWord": "배치", "thresholds": th, "features": rows}
    return {"rows": n, "events": int(sum(1 for v in y if v)), "valueLabel": "문제 발생 비율(%)",
            "valueUnit": "%", "rowWord": "시간", "thresholds": th, "features": rows}


def reasons_for(i, feats, names, used, rho, distinct, changed, n, bins, th, y_sd=None, unit=None) -> list:
    """미사용 이유 후보 — 해당하는 것을 우선순위 순서로 모두. 없으면 '확인 필요'.
       y_sd 를 주면(값 예측) '영향 작음' = 구간별 실제값 평균 차이 < 실제값 표준편차 × small_effect_sd."""
    out = []
    text = dict(REASONS)
    if distinct <= 1 or (n and changed / n < th["no_change_rate"]):
        out.append({"code": "NO_CHANGE", "text": text["NO_CHANGE"],
                    "detail": f"값이 바뀐 행 {changed}건 / {n}건"})
    if changed < th["min_changed"]:
        out.append({"code": "FEW_RECORDS", "text": text["FEW_RECORDS"],
                    "detail": f"값이 바뀐 행 {changed}건(기준 {th['min_changed']}건)"})
    dup = [(j, rho[i][j]) for j in range(len(feats)) if j != i and used[j] and rho[i][j] is not None
           and rho[i][j] >= th["dup_rho"]]
    if dup:
        j, r = max(dup, key=lambda x: x[1])
        out.append({"code": "DUPLICATE", "text": text["DUPLICATE"],
                    "detail": f"{names.get(feats[j], feats[j])}와 같이 움직임({r:.2f})"})
    if len(bins) >= 2 and y_sd is not None:
        vals = [b["rate"] for b in bins if b["rate"] is not None]
        gap = (max(vals) - min(vals)) if vals else 0.0
        lim = y_sd * th["small_effect_sd"]
        if gap < lim:
            out.append({"code": "SMALL_EFFECT", "text": text["SMALL_EFFECT"],
                        "detail": f"구간별 실제값 평균 차이 {gap:.2f}{unit or ''}(기준 {lim:.2f})"})
    elif len(bins) >= 2:
        rates = [b["rate"] for b in bins]
        gap = max(rates) - min(rates)
        if gap < th["small_effect_pp"]:
            out.append({"code": "SMALL_EFFECT", "text": text["SMALL_EFFECT"],
                        "detail": f"구간별 문제 발생 비율 차이 {gap:.1f}%p(기준 {th['small_effect_pp']}%p)"})
    if not out:
        out.append({"code": "CHECK", "text": text["CHECK"], "detail": "설비와 함께 확인이 필요합니다."})
    return out


__all__ = ["THRESHOLDS", "REASONS", "InputMismatch", "INPUT_MISMATCH_TEXT", "build_input", "input_info",
           "bins_of", "compute", "reasons_for"]
