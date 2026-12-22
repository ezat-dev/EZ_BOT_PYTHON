"""
gbv2.py — 부스팅 오프라인 실험 v2 공통 분석 (2026-12-22)
요청서: ez_bot/fererence/추론모델/claude-code-prompt-gb-experiment-v2.md 5-A

  5-A-1 tag_type_check     태그 타입 점검(16비트로 잘못 읽힌 32비트·실수 의심)
  5-A-3 scope_variants     학습 데이터 범위 방식(전체 / 최근 N일 / 기준일 이후 / 최근 가중) — 시험 구간은 모두 같다
  5-A-4 range_table·out_of_range_flags  학습 범위(최소~최대) 밖 조건 — 범위 안/밖 오차를 따로
  5-A-5 contributions      건별 지표 기여도 — shap 이 되면 shap, 안 되면 "중앙값 바꿔 넣기" 근사
⚠️ 읽기 전용 실험. 계산은 data/*.parquet 로만 한다(DB 는 extract_mes 가 SELECT 로만 읽음).
"""
import numpy as np
import pandas as pd

from experiments.gb import gbx


# =============================================
# 5-A-1 태그 타입 점검
# =============================================
def tag_type_check(temp: pd.DataFrame, comment: pd.DataFrame, fac: str) -> list:
    """1분 온도 이력의 칸마다 — 16비트 범위 끝(±32767, 65535) 근처 값, 정수만 있는 칸, 값이 한 번에 크게 튀는 칸을 찾는다.
       ⚠️ 판정이 아니라 '의심' 표시다. 원본 태그 타입(16/32비트·실수)은 수집기 설정에서 확인해야 한다."""
    com = comment[comment.fac_code == fac].set_index("col_name")
    out = []
    for c in [c for c in temp.columns if c.startswith("temp_val_")]:
        v = pd.to_numeric(temp[c], errors="coerce").dropna()
        if not len(v):
            continue
        name = str(com.col_comment.get(c, c)).strip() if c in com.index else c
        flags = []
        if (v.abs() >= 32000).any() or (v >= 65000).any():
            flags.append("16비트 범위 끝 근처 값")
        if (v < 0).any() and ("현재값" in name or "설정값" in name) and v.min() < -1000:
            flags.append("큰 음수(부호 넘침 의심)")
        jump = v.diff().abs()
        if len(v) > 10 and jump.quantile(0.999) > max(10 * jump.median(), 1) and jump.max() > 1000:
            flags.append("값이 한 번에 1000 넘게 튐")
        out.append({"col": c, "name": name, "min": gbx.r(v.min(), 2), "max": gbx.r(v.max(), 2),
                    "integerOnly": bool((v == v.round()).all()), "scale": gbx.r(com.scale_factor.get(c), 4) if c in com.index else None,
                    "suspect": flags})
    return out


# =============================================
# 5-A-3 학습 데이터 범위 방식
# =============================================
def _maintenance():
    try:
        return gbx.load("maintenance")
    except FileNotFoundError:
        return None


def scope_variants(t: pd.Series, fit: np.ndarray, cfg: dict, fac: str) -> list:
    """학습에 쓸 행 고르기 — fit(학습+검증) 안에서만 고른다. 시험 구간은 건드리지 않는다.
       → [{key, label, mask, weight, note}] (mask None = 평가 불가로 계산 안 함)"""
    t = pd.to_datetime(t)
    tf = t[fit]
    end, start = tf.max(), tf.min()
    span = (end - start) / pd.Timedelta(days=1)
    out = [{"key": "all", "label": "전체", "mask": fit.copy(), "weight": None, "note": None}]
    for n in sorted(set(cfg["train_window_days"]) | set(cfg.get("train_window_days_extra") or [])):
        m = fit & (t >= end - pd.Timedelta(days=n)).to_numpy()
        note = f"학습 구간이 약 {span:.0f}일이라 전체와 같음" if m.sum() == fit.sum() else None
        out.append({"key": f"recent_{n}d", "label": f"최근 {n}일", "mask": m, "weight": None, "note": note})
    mh = _maintenance()
    since, cnt = cfg.get("train_since_date"), 0
    if since is None and mh is not None:
        mf = mh[(mh.fac_code == fac)]
        cnt = len(mf)
        inside = pd.to_datetime(mf.occurred_at)
        inside = inside[(inside > start) & (inside <= end)]
        since = inside.max() if len(inside) else None
    if since is not None:
        out.append({"key": "since_date", "label": f"기준일 이후({pd.Timestamp(since):%m-%d})",
                    "mask": fit & (t >= pd.Timestamp(since)).to_numpy(), "weight": None, "note": None})
    else:
        why = "보전이력 데이터를 추출하지 않음" if mh is None else f"보전이력 {cnt}건, 학습 구간 안 기록 없음"
        out.append({"key": "since_date", "label": "기준일 이후", "mask": None, "weight": None,
                    "note": f"변경 이력 확인 불가 — {why}"})
    for hl in [cfg["recency_half_life_days"]] + list(cfg.get("recency_half_life_days_extra") or []):
        age = ((end - t) / pd.Timedelta(days=1)).to_numpy()
        w = np.where(fit, 0.5 ** (np.clip(age, 0, None) / float(hl)), 0.0)
        out.append({"key": f"weighted_{hl}d", "label": f"최근 가중(반감기 {hl}일)", "mask": fit.copy(), "weight": w,
                    "note": None})
    return out


# =============================================
# 5-A-4 학습 범위 밖 조건
# =============================================
def range_table(X_fit: pd.DataFrame, cols: list) -> dict:
    return {c: (float(np.nanmin(X_fit[c])), float(np.nanmax(X_fit[c]))) for c in cols if X_fit[c].notna().any()}


def out_of_range_flags(X: pd.DataFrame, rng: dict, margin: float = 0.0) -> tuple:
    """→ (행별 범위 밖 여부, 행별 벗어난 지표 목록). margin = 학습 최소~최대 폭의 비율만큼 여유"""
    flags = np.zeros(len(X), bool)
    which = [[] for _ in range(len(X))]
    for c, (lo, hi) in rng.items():
        pad = (hi - lo) * margin
        v = X[c].to_numpy(float)
        bad = (v < lo - pad) | (v > hi + pad)
        bad &= ~np.isnan(v)
        flags |= bad
        for i in np.where(bad)[0]:
            which[i].append(c)
    return flags, which


def iso_catch(X_fit: pd.DataFrame, X_te: pd.DataFrame, out_flag: np.ndarray, cols: list, rs: int) -> dict:
    """격리 낯섦 점수가 범위 밖 건을 얼마나 잡는지 — 범위 밖 여부를 정답으로 본 AUC, 상위 5% 알림의 재현율"""
    from sklearn.ensemble import IsolationForest
    from sklearn.metrics import roc_auc_score
    if out_flag.sum() == 0 or out_flag.sum() == len(out_flag):
        return {"auc": None, "note": "범위 밖 건이 없거나 전부라 계산 안 함"}
    fill = X_fit[cols].median()
    iso = IsolationForest(n_estimators=200, random_state=rs).fit(X_fit[cols].fillna(fill))
    s_fit = -iso.score_samples(X_fit[cols].fillna(fill))
    s = -iso.score_samples(X_te[cols].fillna(fill))
    top = s >= np.quantile(s_fit, 0.95)
    return {"auc": gbx.r(roc_auc_score(out_flag, s), 3),
            "top5Recall": gbx.r((top & out_flag).sum() / out_flag.sum() * 100, 1),
            "top5Rows": int(top.sum())}


# =============================================
# 5-A-5 건별 지표 기여도
# =============================================
def contributions(model, X_bg: pd.DataFrame, X_rows: pd.DataFrame, predict, cat_cols=()) -> tuple:
    """→ (방식 이름, [행별 {지표: 기여도}], 기준값)
       ① shap.TreeExplainer — 회귀는 예측값 단위, 분류는 로그 오즈 단위
       ② 안 되면 근사: 그 지표만 학습 구간 중앙값(범주형은 최빈값)으로 바꿨을 때 예측이 얼마나 변하는지(원래 − 바꾼 값)"""
    try:
        import shap
        ex = shap.TreeExplainer(model)
        sv = ex.shap_values(X_rows)
        if isinstance(sv, list):
            sv = sv[-1]
        sv = np.asarray(sv)
        if sv.ndim == 3:
            sv = sv[:, :, -1]
        base = ex.expected_value
        base = float(np.ravel(base)[-1])
        rows = [{c: float(sv[i, j]) for j, c in enumerate(X_rows.columns)} for i in range(len(X_rows))]
        return "shap.TreeExplainer", rows, base
    except Exception as e:  # noqa: BLE001 — 근사로 대체(이유를 방식 이름에 남김)
        why = type(e).__name__
    ref = {}
    for c in X_rows.columns:
        ref[c] = X_bg[c].mode().iloc[0] if c in cat_cols else X_bg[c].median()
    base_pred = predict(X_rows)
    rows = [{} for _ in range(len(X_rows))]
    for c in X_rows.columns:
        Xa = X_rows.copy()
        Xa[c] = ref[c]
        d = base_pred - predict(Xa)
        for i in range(len(X_rows)):
            rows[i][c] = float(d[i])
    return f"근사(지표 하나를 학습 중앙값으로 바꿔 넣기 — shap 사용 불가: {why})", rows, None


def top_contrib(row: dict, k: int = 4) -> list:
    return [{"feature": c, "value": gbx.r(v, 4)} for c, v in sorted(row.items(), key=lambda x: -abs(x[1]))[:k]]
