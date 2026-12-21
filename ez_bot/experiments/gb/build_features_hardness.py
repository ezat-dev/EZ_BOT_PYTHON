"""
build_features_hardness.py — 경도 실험 지표 (배치 1개 = 행 1개, 2026-12-21)

입력 data/{spc, work, product, spec, temp_<설비>, temp_comment}.parquet → 출력 data/hardness_rows.parquet, data/hardness_meta.json

배치 시간 = 작업 시작~종료(bot_prc_work). 온도는 같은 설비의 1분 이력을 그 시간으로 자른다(온도 표에 LOT 키가 없음 — ilbo_code 비어 있음).
지표 (가능한 것만)
  avg_<항목>      항목(기준 범위의 TEMP·CP)별 현재값 평균 — 배치로는 단계마다 칸이 따로 있어(침탄·확산·소입유조·템퍼링)
                  설정값 변화로 단계를 나눌 필요가 없다. 연속로(메쉬·연속)는 존별 평균.
  hold_<항목>     |현재값-설정값| ≤ hold_band 인 분 수 (유지 시간)
  cool_<항목>     cool_window_min 분 이동 기울기 중 가장 빠른 하강(℃/분, 음수일수록 빠른 강온) — TEMP 항목만
  cp_integral     CP 현재값 × 시간(%·h)
  oil_temp        "유조" 칸 현재값 평균(있는 설비만)
  weight          작업 중량(work_jung)
  prod_code       품목(범주형)
정답: 최종검사 표면경도 평균(HRC). 측정 점수(1~3점)와 점 간 표준편차도 기록. 규격 하한·상한도 같이 둔다.
제외: 온도 기록이 배치 시간의 min_coverage 미만 / 작업 종료 없음 / 온도 이력 시작 전 배치 — 건수를 meta 에 남긴다.
"""
import numpy as np
import pandas as pd

from experiments.gb import gbx


def _col_of(com, fac, name):
    m = com[(com.fac_code == fac) & (com.col_comment.str.strip() == name)]
    return m.col_name.iloc[0] if len(m) else None


def main():
    cfg = gbx.config()
    hc = cfg["hardness"]
    spc, work, prod = gbx.load("spc"), gbx.load("work"), gbx.load("product")
    spec, com = gbx.load("spec"), gbx.load("temp_comment")
    df = spc.merge(work[["work_code", "work_strt", "work_end", "ptrn_code", "work_jung"]], on="work_code", how="left")
    df = df.merge(prod[["prod_code", "material"]], on="prod_code", how="left")
    meta = {"facilities": {}, "missingFeatures": ["출력 %(수집 안 함)", "FAN 상태(수집 안 함)"],
            "stageRule": "배치로는 단계(침탄·확산·소입유조·템퍼링)마다 온도 칸이 따로 있어 칸별 평균으로 단계 평균을 쓴다. "
                         "연속로는 존별 평균. 설정값 변화로 나누는 방식은 쓰지 않았다."}
    out = []
    for fac in gbx.FACS:
        temp = gbx.load(f"temp_{fac}").set_index("measured_dt").sort_index()
        t0 = temp.index.min()
        d = df[df.fac_code == fac].copy()
        m = {"final": len(d), "noEnd": int(d.work_end.isna().sum()), "beforeTemp": 0, "lowCoverage": 0, "used": 0}
        items = spec[(spec.fac_code == fac) & spec.category.isin(["TEMP", "CP"]) & spec.temp_col.notna()][
            ["item", "category", "temp_col"]].drop_duplicates("item")
        sv_cols = {it: _col_of(com, fac, f"{it} 설정값") for it in items.item}
        oil = com[(com.fac_code == fac) & com.col_comment.str.contains("유조") & com.col_comment.str.contains("현재값")]
        oil_col = oil.col_name.iloc[0] if len(oil) else None
        for _, b in d.iterrows():
            if pd.isna(b.work_end):
                continue
            if b.work_strt < t0:
                m["beforeTemp"] += 1
                continue
            w = temp.loc[b.work_strt:b.work_end]
            minutes = max((b.work_end - b.work_strt).total_seconds() / 60.0, 1.0)
            cov = len(w) / minutes
            if cov < hc["min_coverage"]:
                m["lowCoverage"] += 1
                continue
            row = {"fac_code": fac, "work_code": b.work_code, "lot_no": b.lot_no, "work_strt": b.work_strt,
                   "work_end": b.work_end, "minutes": round(minutes, 1), "coverage": round(min(cov, 1.0), 3),
                   "prod_code": b.prod_code, "material": b.material, "weight": b.work_jung,
                   "y": b.surf_hrc_avg, "y_min": b.surf_hrc_min, "y_max": b.surf_hrc_max, "judge": b.judge,
                   "n_points": int(pd.notna(b[["surf_hrc_1", "surf_hrc_2", "surf_hrc_3"]]).sum()),
                   "point_std": float(np.nanstd(b[["surf_hrc_1", "surf_hrc_2", "surf_hrc_3"]].astype(float), ddof=1))
                   if pd.notna(b[["surf_hrc_1", "surf_hrc_2", "surf_hrc_3"]]).sum() > 1 else np.nan}
            for _, it in items.iterrows():
                pv = w[it.temp_col].dropna()
                key = it["item"]
                row[f"avg_{key}"] = pv.mean() if len(pv) else np.nan
                sv = w[sv_cols[key]].dropna() if sv_cols.get(key) else None
                if sv is not None and len(sv):
                    dev = (w[it.temp_col] - w[sv_cols[key]]).abs().dropna()
                    row[f"hold_{key}"] = float((dev <= hc["hold_band"]).sum())
                if it.category == "CP":
                    row["cp_integral"] = float(pv.sum() / 60.0) if len(pv) else np.nan
                elif len(pv) > hc["cool_window_min"]:
                    k = hc["cool_window_min"]
                    row[f"cool_{key}"] = float(((pv.shift(-k) - pv) / k).min())
            if oil_col and oil_col not in set(items.temp_col):
                row["oil_temp"] = w[oil_col].mean()
            out.append(row)
            m["used"] += 1
        meta["facilities"][fac] = m
    rows = pd.DataFrame(out)
    gbx.save(rows, "hardness_rows")
    meta["materials"] = rows.groupby("fac_code").material.nunique().to_dict()
    gbx.write_json(meta, gbx.DATA / "hardness_meta.json")
    print("경도 행:", meta["facilities"])


if __name__ == "__main__":
    main()
