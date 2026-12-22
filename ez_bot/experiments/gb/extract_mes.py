"""
extract_mes.py — 실험 데이터 추출 (읽기 전용, 2026-12-21)

ez_bot_mes(테스트 데이터)에서 SELECT 만 해서 data/*.parquet 로 저장한다. 이후 계산은 이 파일들로만 한다.
  temp_<설비>.parquet   1분 온도 이력(bot_prc_temp) — 칸 이름(bot_prc_temp_comment)이 있는 칸만
  temp_comment.parquet  칸 이름(“X 현재값” / “X 설정값”)
  work.parquet          작업(LOT) — 시작·종료·제품·패턴·중량
  spc.parquet           경도 측정(bot_prc_spc) — 최종검사만
  product.parquet       제품 이름·재질
  spec.parquet          설비×패턴×항목 기준 범위 — 기존 알람(notice.range_specs)과 같은 함수로 만든다
  extract_meta.json     추출 시각·건수·기존 규칙 상수
  maintenance.parquet   (v2) 보전이력 설비·발생일시·유형 — 학습 범위 "기준일 이후" 비교용
실행: ez_bot 폴더에서  ..\\venv\\Scripts\\python -X utf8 -m experiments.gb.extract_mes  [--maintenance-only]
"""
from datetime import datetime

import pandas as pd

from experiments.gb import gbx

SCHEMA = "ez_bot_mes"


def main():
    cfg = gbx.config()
    meta = {"extractedAt": datetime.now().strftime("%Y-%m-%d %H:%M"), "versions": gbx.versions(), "counts": {}}

    com = gbx.select_df(f"""SELECT fac_code, col_name, col_comment, col_unit, scale_factor
                            FROM {SCHEMA}.bot_prc_temp_comment WHERE use_yn = 'Y'""")
    gbx.save(com, "temp_comment")
    for fac in gbx.FACS:
        cols = sorted(com.loc[com.fac_code == fac, "col_name"].tolist())
        cols = [c for c in cols if c.startswith("temp_val_") and c[9:].isdigit()]   # 이름 검사(주입 방지)
        df = gbx.select_df(f"SELECT measured_dt, {', '.join(cols)} FROM {SCHEMA}.bot_prc_temp "
                           f"WHERE fac_code = :f ORDER BY measured_dt", {"f": fac})
        for c in cols:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        gbx.save(df, f"temp_{fac}")
        meta["counts"][f"temp_{fac}"] = {"rows": len(df), "from": df.measured_dt.min(), "to": df.measured_dt.max()}

    work = gbx.select_df(f"""SELECT fac_code, work_code, lot_no, prod_code, ptrn_code, work_strt, work_end, work_jung
                             FROM {SCHEMA}.bot_prc_work""")
    work["work_jung"] = pd.to_numeric(work["work_jung"], errors="coerce")
    gbx.save(work, "work")
    meta["counts"]["work"] = len(work)

    spc = gbx.select_df(f"""SELECT fac_code, work_code, lot_no, prod_code, insp_type, insp_dt,
                                   surf_hrc_1, surf_hrc_2, surf_hrc_3, surf_hrc_avg, core_hrc,
                                   surf_hrc_min, surf_hrc_max, judge
                            FROM {SCHEMA}.bot_prc_spc WHERE use_yn = 'Y' AND insp_type = :t""",
                        {"t": cfg["hardness"]["insp_type"]})
    for c in ("surf_hrc_1", "surf_hrc_2", "surf_hrc_3", "surf_hrc_avg", "core_hrc", "surf_hrc_min", "surf_hrc_max"):
        spc[c] = pd.to_numeric(spc[c], errors="coerce")
    gbx.save(spc, "spc")
    meta["counts"]["spc_final"] = len(spc)

    prod = gbx.select_df(f"SELECT prod_code, prd_val_001 AS prod_name, prd_val_005 AS material FROM {SCHEMA}.bot_mst_product")
    gbx.save(prod, "product")

    # 기준 범위 — 기존 알람과 같은 함수(notice.range_specs, 읽기 전용 SELECT)
    from app.core import notice
    rows = []
    for fac in gbx.FACS:
        for p in sorted(work.loc[work.fac_code == fac, "ptrn_code"].dropna().unique()):
            for s in notice.range_specs(fac, p):
                rows.append({"fac_code": fac, "ptrn_code": p, "item": s["item"], "category": s["category"],
                             "temp_col": s["temp_col"], "temp_scale": s["temp_scale"], "unit": s["unit"],
                             "lo": s["lo"], "hi": s["hi"], "active": s["active"]})
    spec = pd.DataFrame(rows)
    gbx.save(spec, "spec")
    meta["counts"]["spec"] = len(spec)

    # 기존 추세 규칙 상수(재생 기준) — 코드·설정에서 읽는다
    from app.core import banner
    st = banner.load_settings().get("STANDARD", {})
    meta["rule"] = {"points": notice.TREND_POINTS, "min_points": notice.TREND_MIN_POINTS, "min_move": notice.TREND_MIN_MOVE,
                    "within_min": st.get("withinMin"), "test_only": notice.TREND_TEST_ONLY}
    gbx.write_json(meta, gbx.DATA / "extract_meta.json")
    extract_maintenance()
    print("추출 완료:", {k: (v["rows"] if isinstance(v, dict) else v) for k, v in meta["counts"].items()})


def extract_maintenance():
    """v2(2026-12-22) 5-A-3 '기준일 이후' 비교용 — 보전이력에서 설비·발생일시·유형만(제목·내용은 읽지 않는다)"""
    mh = gbx.select_df(f"""SELECT fac_code, history_type, mh_val_001 AS occurred_at
                           FROM {SCHEMA}.bot_adm_maintenance_history
                           WHERE use_yn = 'Y' AND mh_val_001 IS NOT NULL""")
    gbx.save(mh, "maintenance")
    print("보전이력:", len(mh), "건")
    return mh


if __name__ == "__main__":
    import sys
    if "--maintenance-only" in sys.argv:
        extract_maintenance()          # v2: 12-21 추출 데이터는 그대로 두고 보전이력만 더한다
    else:
        main()
