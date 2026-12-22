"""
build_features_temp.py — 온도 알람 실험 지표 (존별 10분 요약 행, 2026-12-21)

입력 data/{temp_<설비>, temp_comment, work, spec}.parquet → 출력 data/temp_rows.parquet, data/temp_events.parquet, data/temp_meta.json

사건(정답 재료) = 기준 이탈 — 생산 중(작업 시작~종료) 1분 현재값이 그 작업 패턴의 하한~상한 밖(기존 알람의 "발생"과 같은 기준).
                  이탈 분이 episode_gap_min 안이면 같은 사건 하나. 사건 시작 시각만 정답에 쓴다.
행(존 × 10분)의 지표 — 그 10분 안의 값과 그 이전 값만 쓴다(누출 방지)
  dev_mean, dev_std, dev_slope(℃/10분)   현재값-설정값
  lo_margin, hi_margin                   현재값과 하한·상한의 거리(요청서 표에는 없지만 기존 추세 규칙이 보는 값이라 추가)
  adj_diff                               이 존 평균 - 다음 존(없으면 앞 존) 평균
  recent_alarms                          (v1) 직전 alarm_lookback_h 시간 이 존의 사건 시작 수
  alarm_1h·alarm_24h·alarm_168h          (v2) 최근 1시간·24시간·7일 사건 수 — 어느 구간이 유효한지는 모델이 고른다
  alarm_decay                            (v2) 사건 감쇠 합(반감기 alarm_decay_half_life_hours)
  since_last_alarm_h                     (v2) 마지막 사건 이후 경과 시간(없으면 NaN)
  zone                                   존(범주형)
상태(유지만 학습·평가) — 제외 사유별 행 수를 meta 에 남긴다
  NOPROD 생산 중 아님/기준 없음 · STOP 현재값·설정값 0 · RESTART 정지 뒤 restart_hours · RAMP 설정값 변화 > state_delta
  IN_EVENT 이미 기준 밖 · RECOVERY 사건 끝난 뒤 recovery_h · FEW 10분 안 값 5개 미만
  disturb 표시: 유지인데 설정값 변화 없이 현재값 기울기 > disturb_slope (제외하지 않고 표시만)
정답 label_<H>h = 행 끝 시각 뒤 H 시간 안에 이 존의 사건이 시작되면 1
기존 규칙 rule_alert = notice.range_conditions 의 추세 판정을 행 끝 시각에 그대로 재생(최근 15분 값 기울기로 within_min 분 안 기준 도달)
"""
from datetime import timedelta

import numpy as np
import pandas as pd

from experiments.gb import gbx

MIN_PTS = 5


def _slope_per_min(ts, ys):
    if len(ys) < 2:
        return 0.0
    x = (ts - ts[0]) / np.timedelta64(1, "m")
    x = x.astype(float)
    mx, my = x.mean(), ys.mean()
    den = ((x - mx) ** 2).sum()
    return float(((x - mx) * (ys - my)).sum() / den) if den else 0.0


def _episodes(t, flag, gap_min):
    """1분 시각·이탈 여부 → [(시작, 끝)]"""
    ts = t[flag]
    if not len(ts):
        return []
    eps, s, e = [], ts[0], ts[0]
    for x in ts[1:]:
        if (x - e) <= np.timedelta64(gap_min, "m"):
            e = x
        else:
            eps.append((s, e))
            s = e = x
    eps.append((s, e))
    return eps


def build_fac(fac, cfg, meta_rule):
    tc = cfg["temp_alarm"]
    temp = gbx.load(f"temp_{fac}").sort_values("measured_dt").reset_index(drop=True)
    com, work, spec = gbx.load("temp_comment"), gbx.load("work"), gbx.load("spec")
    com = com[com.fac_code == fac]
    items = spec[(spec.fac_code == fac) & spec.category.isin(tc["categories"]) & spec.temp_col.notna()] \
        .drop_duplicates("item")[["item", "temp_col"]].reset_index(drop=True)
    sv_of = {r.col_comment.replace(" 설정값", "").strip(): r.col_name for r in com.itertuples() if r.col_comment.strip().endswith("설정값")}
    lim = spec[spec.fac_code == fac].set_index(["ptrn_code", "item"])[["lo", "hi"]]

    # 분마다 생산 중 작업(가장 최근 시작, 종료 전)
    w = work[(work.fac_code == fac) & work.work_strt.notna()].sort_values("work_strt")[["work_strt", "work_end", "ptrn_code"]]
    t = temp[["measured_dt"]].merge(pd.DataFrame(), how="cross") if False else temp[["measured_dt"]].copy()
    m = pd.merge_asof(t, w, left_on="measured_dt", right_on="work_strt", direction="backward")
    prod = m.ptrn_code.notna() & (m.work_end.isna() | (m.measured_dt < m.work_end))
    ptrn = m.ptrn_code.where(prod)

    tt = temp.measured_dt.to_numpy()
    bucket = temp.measured_dt.dt.floor(f"{tc['bucket_min']}min")
    within = meta_rule.get("within_min") or tc["rule"]["within_min"]
    rows, events = [], []
    pv_all = {it.item: temp[it.temp_col].to_numpy(float) for it in items.itertuples()}
    names = list(items.item)
    for k, it in enumerate(items.itertuples()):
        z = it.item
        pv = pv_all[z]
        svc = sv_of.get(z)
        sv = temp[svc].to_numpy(float) if svc else np.full(len(temp), np.nan)
        lo = np.array([lim.lo.get((p, z), np.nan) if isinstance(p, str) else np.nan for p in ptrn], float)
        hi = np.array([lim.hi.get((p, z), np.nan) if isinstance(p, str) else np.nan for p in ptrn], float)
        has_lim = prod.to_numpy() & (~np.isnan(lo) | ~np.isnan(hi))
        out = has_lim & ~np.isnan(pv) & ((pv < np.nan_to_num(lo, nan=-np.inf)) | (pv > np.nan_to_num(hi, nan=np.inf)))
        eps = _episodes(tt, out, tc["episode_gap_min"])
        on = np.array([s for s, _ in eps], dtype="datetime64[ns]")
        ends = np.array([e for _, e in eps], dtype="datetime64[ns]")
        for s, e in eps:
            events.append({"fac_code": fac, "zone": z, "onset": pd.Timestamp(s), "end": pd.Timestamp(e)})
        adj_name = names[k + 1] if k + 1 < len(names) else (names[k - 1] if k > 0 else None)
        adj = pv_all[adj_name] if adj_name else None
        df = pd.DataFrame({"t": tt, "b": bucket.to_numpy(), "pv": pv, "sv": sv, "lo": lo, "hi": hi,
                           "lim": has_lim, "out": out, "adj": adj if adj is not None else np.nan})
        last_stop = None
        for b, g in df.groupby("b", sort=True):
            b = pd.Timestamp(b)
            bend = b + timedelta(minutes=tc["bucket_min"])
            g = g[~np.isnan(g.pv.to_numpy())]
            row = {"fac_code": fac, "zone": z, "t": b, "t_end": bend, "state": "HOLD", "disturb": False}
            if len(g) < MIN_PTS:
                row["state"] = "FEW"
                rows.append(row)
                continue
            p, s = g.pv.to_numpy(), g.sv.to_numpy()
            if (np.abs(p) <= tc["zero_eps"]).any() or (np.abs(np.nan_to_num(s, nan=1e9)) <= tc["zero_eps"]).any():
                row["state"] = "STOP"
                last_stop = b
            elif not g.lim.all():
                row["state"] = "NOPROD"
            elif last_stop is not None and b - last_stop <= timedelta(hours=tc["restart_hours"]):
                row["state"] = "RESTART"
            elif not np.isnan(s).all() and np.nanmax(s) - np.nanmin(s) > tc["state_delta"]:
                row["state"] = "RAMP"
            elif g.out.any():
                row["state"] = "IN_EVENT"
            else:
                prev_end = ends[ends < np.datetime64(b)]
                if len(prev_end) and np.datetime64(b) - prev_end.max() <= np.timedelta64(int(tc["recovery_h"] * 60), "m"):
                    row["state"] = "RECOVERY"
            dev = p - s
            ts = g.t.to_numpy()
            slope10 = _slope_per_min(ts, dev) * 10 if not np.isnan(dev).all() else np.nan
            row.update({
                "dev_mean": float(np.nanmean(dev)) if not np.isnan(dev).all() else np.nan,
                "dev_std": float(np.nanstd(dev, ddof=1)) if np.sum(~np.isnan(dev)) > 1 else np.nan,
                "dev_slope": slope10,
                "lo_margin": float(np.nanmean(p - g.lo.to_numpy())) if not np.isnan(g.lo.to_numpy()).all() else np.nan,
                "hi_margin": float(np.nanmean(g.hi.to_numpy() - p)) if not np.isnan(g.hi.to_numpy()).all() else np.nan,
                "adj_diff": float(np.nanmean(p) - np.nanmean(g.adj.to_numpy())) if not np.isnan(g.adj.to_numpy()).all() else np.nan,
                "recent_alarms": int(((on > np.datetime64(bend - timedelta(hours=tc["alarm_lookback_h"])))
                                      & (on <= np.datetime64(bend))).sum()),
            })
            row.update(_alarm_feats(on, bend, tc["alarm_windows_h"], cfg["alarm_decay_half_life_hours"]))
            if row["state"] == "HOLD" and slope10 is not None and not np.isnan(slope10) and \
                    abs(_slope_per_min(ts, p) * 10) > tc["disturb_slope"] and (np.isnan(s).all() or np.nanmax(s) - np.nanmin(s) == 0):
                row["disturb"] = True
            # 정답 — 행 끝 뒤 H 시간 안 사건 시작
            for H in tc["horizons_h"]:
                row[f"label_{H}h"] = int(((on > np.datetime64(bend)) & (on <= np.datetime64(bend + timedelta(hours=H)))).any())
                nxt = on[on > np.datetime64(bend)]
                row["next_onset_h"] = float((nxt.min() - np.datetime64(bend)) / np.timedelta64(1, "h")) if len(nxt) else np.nan
            # 기존 추세 규칙 재생 — 행 끝 시각까지 최근 points 분
            row["rule_alert"] = _rule(df, bend, tc["rule"], within)
            rows.append(row)
    return rows, events


def _alarm_feats(on, bend, windows_h, half_life_h):
    """v2 5-A-2 — 행 끝 시각 이전(같거나 앞선) 사건 시작만으로
       alarm_<W>h  최근 W시간 사건 수 (여러 구간)
       alarm_decay 감쇠 합: 방금 1.0, 반감기(half_life_h)마다 절반 — 오래된 사건일수록 작게
       since_last_alarm_h 마지막 사건 이후 경과 시간(없으면 결측 NaN — HistGradientBoosting 은 결측을 그대로 다룬다)"""
    be = np.datetime64(bend)
    past = on[on <= be]
    out = {f"alarm_{w}h": int((past > be - np.timedelta64(int(w * 60), "m")).sum()) for w in windows_h}
    age_h = (be - past) / np.timedelta64(1, "h") if len(past) else np.array([])
    out["alarm_decay"] = float(np.sum(0.5 ** (age_h / float(half_life_h)))) if len(past) else 0.0
    out["since_last_alarm_h"] = float(age_h.min()) if len(past) else np.nan
    return out


def _rule(df, bend, rc, within):
    """notice.range_conditions 의 추세 판정(테스트 항목 제한 없이) — 범위 안인데 기울기로 within 분 안 기준 도달이면 1"""
    h = df[(df.t < np.datetime64(bend)) & (df.t >= np.datetime64(bend - timedelta(minutes=rc["points"] + 1)))]
    h = h[~np.isnan(h.pv.to_numpy())].tail(rc["points"])
    if len(h) < rc["min_points"]:
        return 0
    c, lo, hi = h.pv.iloc[-1], h.lo.iloc[-1], h.hi.iloc[-1]
    if (not np.isnan(lo) and c < lo) or (not np.isnan(hi) and c > hi):
        return 0          # 이미 발생 — 예상이 아님
    if not np.isnan(lo) and not np.isnan(hi) and hi > lo and h.pv.max() - h.pv.min() < (hi - lo) * rc["min_move"]:
        return 0
    rate = _slope_per_min(h.t.to_numpy(), h.pv.to_numpy())
    eta = None
    if rate > 0 and not np.isnan(hi):
        eta = (hi - c) / rate
    elif rate < 0 and not np.isnan(lo):
        eta = (c - lo) / -rate
    return int(eta is not None and 0 < eta <= float(within))


def main():
    cfg = gbx.config()
    meta_x = gbx.read_json(gbx.DATA / "extract_meta.json")
    rows, events = [], []
    for fac in gbx.FACS:
        r_, e_ = build_fac(fac, cfg, meta_x.get("rule", {}))
        rows += r_
        events += e_
        print(fac, "행", len(r_), "사건", len(e_))
    R, E = pd.DataFrame(rows), pd.DataFrame(events)
    gbx.save(R, "temp_rows")
    gbx.save(E, "temp_events")
    meta = {"rowsByState": R.groupby(["fac_code", "state"]).size().unstack(fill_value=0).to_dict("index"),
            "disturbRows": R.groupby("fac_code").disturb.sum().to_dict(),
            "eventsByZone": E.groupby(["fac_code", "zone"]).size().to_dict() if len(E) else {},
            "ruleWithinMin": meta_x.get("rule", {}).get("within_min")}
    meta["eventsByZone"] = {f"{k[0]}|{k[1]}": v for k, v in meta["eventsByZone"].items()}
    gbx.write_json(meta, gbx.DATA / "temp_meta.json")


if __name__ == "__main__":
    main()
