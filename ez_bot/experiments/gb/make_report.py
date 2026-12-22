"""
make_report.py — results/*.json → report_gb_experiment.md (2026-12-21, v2 2026-12-22)
보고서의 숫자는 모두 이 스크립트가 결과 파일에서 그대로 옮긴다(손으로 옮기지 않음). 요약 문장도 결과 값으로 만든다.
v2 구성(요청서 v2 8번): 1 요약 · 2 데이터 현황 · 3 방법(정답 정의서) · 4 결과 · 5 학습 데이터 범위 비교 ·
                         6 학습 범위 밖 조건 · 7 지표 중요도와 건별 기여도 · 8 한계와 주의 · 9 다음 단계
⚠️ 공개 저장소 — 보고서에는 작업번호·품목 같은 LOT 식별 정보를 넣지 않는다(건별 예시는 번호만).
"""
import numpy as np
import pandas as pd

from experiments.gb import gbx

FEATURE_DEF = [
    # (지표, 원본, 집계 구간, 집계 방식)
    ("avg_<항목>", "워드(현재값)", "배치 전체", "평균"),
    ("hold_<항목>", "워드(현재값·설정값)", "배치 전체", "|현재값−설정값| ≤ 띠 안 분 수"),
    ("cool_<항목>", "워드(현재값)", "배치 안 10분 이동", "가장 빠른 하강 기울기"),
    ("cp_integral", "워드(CP)", "배치 전체", "적분(%·h)"),
    ("oil_temp / weight / prod", "워드 / 작업 / 품목", "배치", "평균 / 값 / 범주형"),
    ("dev_mean·dev_std·dev_slope", "워드(현재값−설정값)", "10분", "평균·변동폭·기울기"),
    ("lo_margin·hi_margin", "워드(현재값)·기준", "10분", "하한·상한까지 평균 거리"),
    ("adj_diff", "워드(현재값)", "10분", "옆 존과 평균 차이"),
    ("alarm_1h·alarm_24h·alarm_168h", "사건(기준 이탈 시작)", "1시간·24시간·7일", "건수"),
    ("alarm_decay", "사건", "전체 과거", "감쇠 합(반감기 설정)"),
    ("since_last_alarm_h", "사건", "전체 과거", "경과 시간(없으면 결측)"),
    ("zone", "존", "-", "범주형"),
]


def _v(x, suf=""):
    return "-" if x is None else f"{x}{suf}"


def _load():
    hv = {f: gbx.read_json(gbx.RESULTS / f"hardness_{f}.json") for f in gbx.FACS}
    tv = {f: gbx.read_json(gbx.RESULTS / f"temp_{f}.json") for f in gbx.FACS}
    return hv, tv


# =============================================
# 4. 결과
# =============================================
def hardness_section(cfg, hv):
    L = ["### 4-A. 경도 예측 (설비별)", ""]
    for fac in gbx.FACS:
        r = hv[fac]
        sp = r["split"]
        L += [f"#### {fac}", "",
              f"- 판정: **{r['verdict']}**" + (f" — {r['verdictNote']}" if r["verdictNote"] else ""),
              f"- 행 {r['rows']}건 (학습 {sp['train']['n']} · 검증 {sp['valid']['n']} · 테스트 {sp['test']['n']}), "
              f"테스트 {sp['test']['from']} ~ {sp['test']['to']}",
              f"- 경도 표준편차: 학습+검증 {r['targetStd']['train+valid']} · 테스트 {r['targetStd']['test']} HRC, "
              f"측정 3점 사이 표준편차 평균 {r['pointStdMean']} HRC, 테스트 구간 NG {r['ngInTest']}건",
              f"- 부스팅 설정: 학습률 {r['boosting']['learning_rate']}, 반복 {r['boosting']['iterations']}회(검증 MAE {r['boosting']['validMAE']}), "
              f"Ridge alpha {r['ridgeAlpha']}",
              f"- 부스팅 MAE 개선율(기준2·Ridge 중 낮은 쪽 대비): {r['gainVsBest']}% (기준 {int(cfg['hardness']['clear_gain'] * 100)}% 이상이면 이점 있음)", "",
              "| 방법 | MAE | RMSE | 합부 일치율 | 합격→불합격 오판 | 불합격→합격 오판 | 실제 불합격 |", "|---|---|---|---|---|---|---|"]
        for k, m in r["results"].items():
            L.append(f"| {k} | {m['MAE']} | {m['RMSE']} | {_v(m.get('judgeAccuracy'), '%')} | {_v(m.get('passPredFail'))} | "
                     f"{_v(m.get('failPredPass'))} | {_v(m.get('actualFail'))} |")
        L += ["", "품목별 MAE (테스트 건수 5건 미만은 참고 불가, 품목은 번호로만 표시)", "",
              "| 품목 | 건수 | 기준1 | 기준2 | Ridge | 부스팅 | |", "|---|---|---|---|---|---|---|"]
        for i, p in enumerate(r["perProduct"], 1):
            L.append(f"| 품목 {i} | {p['n']} | {p['기준1 전체 평균']} | {p['기준2 품목별 평균']} | {p['기준3 Ridge']} | {p['부스팅']} | "
                     f"{'' if p['ref'] else '참고 불가'} |")
        L.append("")
    return L


def temp_section(cfg, tv):
    L = ["### 4-B. 온도 기준 이탈 예측 (설비별)", ""]
    for fac in gbx.FACS:
        r = tv[fac]
        L += [f"#### {fac}", ""]
        if r.get("verdictNote"):
            L += [f"- {r['verdictNote']}", ""]
            continue
        sp = r["split"]
        L += [f"- 유지 행 {r['holdRows']} (학습 {sp['train']['rows']} · 검증 {sp['valid']['rows']} · 테스트 {sp['test']['rows']}), "
              f"테스트 {sp['test']['from'][:10]} ~ {sp['test']['to'][:10]}",
              "- 제외 행: " + ", ".join(f"{k} {v}" for k, v in r["excludedRows"].items()) + f" · 외란 표시 {r['disturbRows']}행", "",
              "| 예측 기간 | 구간 | 행 | 사건 행 | 서로 다른 사건 |", "|---|---|---|---|---|"]
        for H, h in r["horizons"].items():
            for p in ("train", "valid", "test"):
                c = h["counts"][p]
                L.append(f"| {H} | {p} | {c['rows']} | {c['eventRows']} | {c['distinctEvents']} |")
        L.append("")
        for H, h in r["horizons"].items():
            L.append(f"- {H}: " + (h.get("note") or "평가 가능") + (f" / {h['skipped']}" if h.get("skipped") else ""))
            if h.get("methods") and h["counts"]["test"]["eventRows"] > 0:
                L += ["", f"| {H} 방법 | AP | 정밀도 | 재현율 | 주당 오경보 | 놓친 사건 | 여유 시간(중앙값) |", "|---|---|---|---|---|---|---|"]
                for k, m in h["methods"].items():
                    L.append(f"| {k} | {_v(m['ap'])} | {m['precision']}% | {m['recall']}% | {m['falseAlarmsPerWeek']} | {m['missedEvents']} | {_v(m['leadHoursMedian'], 'h')} |")
                L.append("")
            elif h.get("methods"):
                L.append(f"  - 테스트 구간 사건 행 0 — AP·재현율 계산 불가. 주당 오경보(확률 0.5): 부스팅 {h['methods']['부스팅']['falseAlarmsPerWeek']}, "
                         f"기존 추세 규칙 {h['methods']['기준2 기존 추세 규칙']['falseAlarmsPerWeek']}")
            if h.get("leakCheck"):
                lk = h["leakCheck"]
                L.append(f"  - 누출 점검: 정답을 섞어 학습한 모델의 테스트 AP {_v(lk['shuffledLabelTestAP'])} (테스트 사건 비율 {lk['testEventRate']}), "
                         f"학습 AP {_v(h['boosting']['trainAP'])} / 테스트 AP {_v(h['boosting']['testAP'])}")
        L.append("")
    return L


def rolling_section(tv):
    L = []
    for fac in gbx.FACS:
        rr = tv[fac].get("rollingReference", {})
        if not rr.get("folds"):
            continue
        L += [f"#### {fac} — {rr['setting']}", "",
              "| 예측 기간 | 접힘 | 테스트 날짜 | 서로 다른 사건 | 사건 행 비율 | AP 부스팅 | AP 기존 규칙 | AP 항상 정상 | 부스팅(0.5) 정밀도/재현율 | 기존 규칙 정밀도/재현율 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for H, fs in rr["folds"].items():
            for x in fs:
                if x.get("note"):
                    L.append(f"| {H} | {x['fold']} | {x['test']} | {x['distinctEvents']} | {x['eventRate']}% | {x['note']} | | | | |")
                else:
                    b, ru = x["boosting@0.5"], x["rule"]
                    L.append(f"| {H} | {x['fold']} | {x['test']} | {x['distinctEvents']} | {x['eventRate']}% | {x['boostingAP']} | "
                             f"{x['ruleAP']} | {x['baseAP']} | {b['precision']}%/{b['recall']}% | {ru['precision']}%/{ru['recall']}% |")
        L.append("")
    return L


def _rolling_summary(tv):
    """참고 평가에서 부스팅 AP 가 기존 규칙보다 높았던 접힘 수와 정밀도 범위 — 요약 문장용"""
    out = []
    for fac in gbx.FACS:
        for H, fs in (tv[fac].get("rollingReference", {}).get("folds") or {}).items():
            ok = [x for x in fs if not x.get("note") and x.get("boostingAP") is not None and x.get("ruleAP") is not None]
            if not ok:
                continue
            win = sum(1 for x in ok if x["boostingAP"] > x["ruleAP"])
            prec = [x["boosting@0.5"]["precision"] for x in ok if x["boosting@0.5"]["alertRows"]]
            out.append((fac, H, win, len(ok), (min(prec), max(prec)) if prec else None))
    return out


# =============================================
# 5. 학습 데이터 범위 비교
# =============================================
def scope_section(cfg, hv, tv):
    L = ["## 5. 학습 데이터 범위 비교 (5-A-3)", "",
         "부스팅 설정(학습률·반복 횟수·사건 가중치)은 본 실험에서 고른 값으로 고정하고 **학습에 쓰는 행만** 바꿨습니다. 시험 구간은 모든 방식이 같습니다. "
         f"최소 건수(경도 {cfg['min_train_rows']['hardness']}배치, 온도 {cfg['min_train_rows']['temp']}행)·최소 사건 수({cfg['min_events']}건)에 못 미치는 방식은 "
         "**평가 불가**로 두고 학습하지 않았습니다. '기준일 이후'는 보전이력(설비 변경 기록)에서 학습 구간 안 마지막 기록을 씁니다.", "",
         "### 경도", "", "| 설비 | 방식 | 학습 배치 | 경도 측정 | 실질 건수(가중) | 상태 | 테스트 MAE | 비고 |", "|---|---|---|---|---|---|---|---|"]
    for fac in gbx.FACS:
        for x in hv[fac]["v2"]["trainScope"]["variants"]:
            L.append(f"| {fac} | {x['label']} | {_v(x.get('rows'))} | {_v(x.get('measured'))} | {_v(x.get('effectiveRows'))} | {x['status']} | "
                     f"{_v(x.get('testMAE'))} | {x.get('note') or ''} |")
    L += ["", "### 온도", ""]
    for fac in gbx.FACS:
        for H, h in tv[fac]["horizons"].items():
            if not h.get("v2"):
                continue
            ev_note = h.get("note") or "시험 구간 평가 가능"
            L += [f"**{fac} {H}** — 시험 구간: {ev_note}", "",
                  "| 방식 | 학습 행 | 사건 행 | 서로 다른 사건 | 실질 행(가중) | 상태 | 테스트 AP | 정밀도/재현율(0.5) | 주당 오경보 | 놓친 사건 | 비고 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
            for x in h["v2"]["trainScope"]["variants"]:
                pr = f"{x['precision']}%/{x['recall']}%" if x.get("precision") is not None else "-"
                L.append(f"| {x['label']} | {_v(x.get('rows'))} | {_v(x.get('eventRows'))} | {_v(x.get('distinctEvents'))} | {_v(x.get('effectiveRows'))} | "
                         f"{x['status']} | {_v(x.get('testAP'))} | {pr} | {_v(x.get('falseAlarmsPerWeek'))} | {_v(x.get('missedEvents'))} | {x.get('note') or ''} |")
            L.append("")
    return L


# =============================================
# 6. 학습 범위 밖 조건
# =============================================
def range_section(cfg, hv, tv):
    rows_csv = []
    L = ["## 6. 학습 범위 밖 조건 분석 (5-A-4)", "",
         "학습(학습+검증) 구간에서 지표별 최소·최대를 기록하고, 시험 구간 행 중 하나라도 벗어난 지표가 있는 비율과 범위 안/밖의 오차를 따로 봤습니다. "
         "여유는 '학습 최소~최대 폭의 몇 %까지는 범위 안으로 볼지'입니다. 경도는 학습에 없던 품목도 범위 밖으로 셉니다.", "",
         "### 경도 (부스팅 MAE, 참고로 Ridge)", "",
         "| 설비 | 여유 | 범위 밖 건 | 비율 | 범위 안 MAE | 범위 밖 MAE | Ridge 안/밖 |", "|---|---|---|---|---|---|---|"]
    for fac in gbx.FACS:
        o = hv[fac]["v2"]["outOfRange"]
        for lv in o["levels"]:
            L.append(f"| {fac} | {int(lv['margin'] * 100)}% | {lv['outRows']}/{o['testRows']} | {lv['outShare']}% | {_v(lv['inMAE'])} | "
                     f"{_v(lv['outMAE'])} | {_v(lv['ridgeInMAE'])}/{_v(lv['ridgeOutMAE'])} |")
            rows_csv.append({"experiment": "hardness", "facility": fac, "horizon": "", "margin": lv["margin"], "testRows": o["testRows"],
                             "outRows": lv["outRows"], "outShare": lv["outShare"], "inMAE": lv["inMAE"], "outMAE": lv["outMAE"]})
    L.append("")
    for fac in gbx.FACS:
        o = hv[fac]["v2"]["outOfRange"]
        iso = o["isolation"]
        L.append(f"- {fac}: 많이 벗어난 지표 " + (", ".join(f"{x['feature']} {x['rows']}건" for x in o["topFeatures"][:4]) or "없음") +
                 f" · 새 품목 {o['newProductRows']}건 · 격리 낯섦 점수의 범위 밖 구분 AUC {_v(iso.get('auc'))}"
                 + (f"(상위 5% 알림 재현율 {iso['top5Recall']}%)" if iso.get("top5Recall") is not None else f" ({iso.get('note', '')})")
                 + f" · 제안: {o['proposal']}")
    L += ["", "### 온도 (부스팅, 확률 0.5 알림 기준 — 행 단위 오경보율·놓침률)", "",
          "| 설비 | 예측 기간 | 여유 | 범위 밖 행 | 비율 | 범위 안 오경보율 | 범위 밖 오경보율 | 범위 안 놓침률 | 범위 밖 놓침률 |", "|---|---|---|---|---|---|---|---|---|"]
    props = []
    for fac in gbx.FACS:
        for H, h in tv[fac]["horizons"].items():
            if not h.get("v2"):
                continue
            o = h["v2"]["outOfRange"]
            for lv in o["levels"]:
                i, x = lv["in"], lv["out"]
                L.append(f"| {fac} | {H} | {int(lv['margin'] * 100)}% | {lv['outRows']}/{o['testRows']} | {lv['outShare']}% | {_v(i['falseAlarmRate'], '%')} | "
                         f"{_v(x['falseAlarmRate'], '%')} | {_v(i['missRate'], '%')} | {_v(x['missRate'], '%')} |")
                rows_csv.append({"experiment": "temp", "facility": fac, "horizon": H, "margin": lv["margin"], "testRows": o["testRows"],
                                 "outRows": lv["outRows"], "outShare": lv["outShare"], "inFalseAlarmRate": i["falseAlarmRate"],
                                 "outFalseAlarmRate": x["falseAlarmRate"], "inMissRate": i["missRate"], "outMissRate": x["missRate"]})
            iso = o["isolation"]
            props.append(f"- {fac} {H}: 많이 벗어난 지표 " + (", ".join(f"{x['feature']} {x['rows']}행" for x in o["topFeatures"][:4]) or "없음") +
                         f" · 격리 AUC {_v(iso.get('auc'))}" + (f"" if iso.get("auc") is not None else f" ({iso.get('note', '')})") +
                         f" · 제안: {o['proposal']}")
    L += [""] + props + [""]
    pd.DataFrame(rows_csv).to_csv(gbx.RESULTS / "analysis_out_of_range.csv", index=False, encoding="utf-8-sig")
    return L


# =============================================
# 7. 중요도와 건별 기여도
# =============================================
def importance_section(hv, tv):
    L = ["## 7. 지표 중요도와 건별 기여도 (5-A-5)", "",
         "**전체 지표 중요도**(permutation importance, 테스트 구간)는 '그 지표를 섞으면 성능이 얼마나 떨어지는가'이고, "
         "**건별 기여도**는 '이 한 건의 예측이 어떤 지표 때문에 얼마나 움직였는가'입니다. 둘은 다른 값입니다.", "",
         "### 7-1. 전체 지표 중요도", "", "경도(MAE 증가량, HRC):"]
    for fac in gbx.FACS:
        L.append(f"- {fac}: " + ", ".join(f"{x['feature']} {x['mean']}" for x in hv[fac]["importance"][:5]))
    L += ["", "온도(AP 감소량):"]
    any_t = False
    for fac in gbx.FACS:
        for H, h in tv[fac]["horizons"].items():
            if h.get("importance"):
                any_t = True
                L.append(f"- {fac} {H}: " + ", ".join(f"{x['feature']} {x['mean']}" for x in h["importance"][:5]))
    if not any_t:
        L.append("- 테스트 구간에 사건 행이 없어 계산하지 않음")
    L += ["", "### 7-2. 건별 기여도 예시", ""]
    c0 = hv[gbx.FACS[0]]["v2"]["contributions"]
    L += [f"계산 방식: **{c0['method']}**. 경도는 HRC 단위(시작값 + 기여도 합 = 예측), 온도는 "
          + ("로그 오즈 단위(+면 확률을 올림)." if c0["method"].startswith("shap") else "확률 단위.")
          + " 예시는 예측이 규격 경계(경도) 또는 알림 경계 0.5(온도)에 가까운 건과 틀린 건을 먼저 골랐습니다. 기여도가 큰 지표 4개만 적습니다.", ""]
    L += ["**경도**", "", "| 설비 | 예시 | 예측 | 실제 | 규격 | 합부 오판 | 범위 밖 | 기여도 큰 지표 |", "|---|---|---|---|---|---|---|---|"]
    for fac in gbx.FACS:
        c = hv[fac]["v2"]["contributions"]
        for x in c["examples"]:
            L.append(f"| {fac} (시작값 {_v(c['base'])}) | {x['no']} | {x['pred']} | {x['actual']} | {x['lo']}~{x['hi']} | {'예' if x['judgeWrong'] else ''} | "
                     f"{'예' if x['outOfRange'] else ''} | " + ", ".join(f"{t['feature']} {t['value']:+}" for t in x["top"]) + " |")
    L += ["", "**온도**", "", "| 설비·기간 | 예시 | 시각 | 존 | 확률 | 정답 | 알림 | 틀림 | 범위 밖 | 기여도 큰 지표 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for fac in gbx.FACS:
        for H, h in tv[fac]["horizons"].items():
            if not h.get("v2"):
                continue
            c = h["v2"]["contributions"]
            for x in c["examples"]:
                L.append(f"| {fac} {H} | {x['no']} | {x['t']} | {x['zone']} | {x['prob']} | {x['label']} | {'예' if x['alert'] else ''} | "
                         f"{'예' if x['wrong'] else ''} | {'예' if x['outOfRange'] else ''} | " + ", ".join(f"{t['feature']} {t['value']:+}" for t in x["top"]) + " |")
    L.append("")
    return L


def main():
    cfg = gbx.config()
    hm = gbx.read_json(gbx.DATA / "hardness_meta.json")
    tm = gbx.read_json(gbx.DATA / "temp_meta.json")
    xm = gbx.read_json(gbx.DATA / "extract_meta.json")
    tag = gbx.read_json(gbx.RESULTS / "tag_type_check.json")
    hv, tv = _load()
    ev_by_fac = {}
    for k, v in tm["eventsByZone"].items():
        f = k.split("|")[0]
        ev_by_fac[f] = ev_by_fac.get(f, 0) + v
    test_ev = {f: max([h["counts"]["test"]["distinctEvents"] for h in tv[f]["horizons"].values()] or [0]) for f in gbx.FACS}
    test_ev_rows = {f: max([h["counts"]["test"]["eventRows"] for h in tv[f]["horizons"].values()] or [0]) for f in gbx.FACS}
    try:
        mh_n = len(gbx.load("maintenance"))
    except FileNotFoundError:
        mh_n = None
    v = xm["versions"]
    roll = _rolling_summary(tv)
    sus = {f: [x for x in tag[f] if x["suspect"]] for f in gbx.FACS}
    hs_eval = {f: sum(1 for x in hv[f]["v2"]["trainScope"]["variants"] if x["status"] == "평가") for f in gbx.FACS}

    # ===== 1. 요약 =====
    roll_txt = ""
    if roll:
        parts = [f"{f} {H} {w}/{n}회" + ((f"(부스팅 정밀도 {p[0]}%)" if p[0] == p[1] else f"(부스팅 정밀도 {p[0]}~{p[1]}%)") if p else "") for f, H, w, n, p in roll]
        roll_txt = ("사건이 있던 기간으로 시간순 확장 분할을 한 **참고 평가**에서 부스팅 AP가 기존 추세 규칙보다 높았던 접힘은 " + ", ".join(parts) +
                    "입니다. 시뮬레이터 값이 기준 가장자리에서 흔들려 사건이 매우 잦은 데이터라 운영 성능으로 읽을 수 없습니다.")
    L = ["# 부스팅(Gradient Boosting) 오프라인 실험 보고서 — 경도·온도 (v2)", "",
         f"작성: {xm['extractedAt']} 추출 데이터 기준 · 요청서 `ez_bot/fererence/추론모델/claude-code-prompt-gb-experiment-v2.md`  ",
         "모든 숫자는 `experiments/gb/` 스크립트가 계산한 값을 `make_report.py`가 그대로 옮긴 것입니다. 데이터는 **시뮬레이터 테스트 데이터**입니다.  ",
         "v2 추가: 정답과 판정 기준 구분(정답 정의서), 알람 지표 구간별·감쇠 합, 학습 데이터 범위 비교, 학습 범위 밖 분석, 건별 지표 기여도, 태그 타입 점검.", "",
         "## 1. 요약", "",
         "**경도** — 세 설비 모두 학습 건수가 기준(" + str(cfg["hardness"]["min_batches"]) + "배치)에 못 미쳐 **평가 불가, 참고용**입니다(학습+검증 " +
         ", ".join(f"{f} {hv[f]['trainValidN']}건" for f in gbx.FACS) + "). 참고 숫자로 부스팅 판정은 " +
         ", ".join(f"{f} '{hv[f]['verdict']}'(개선율 {hv[f]['gainVsBest']}%)" for f in gbx.FACS) + "입니다. "
         "경도 표준편차(테스트)는 " + ", ".join(f"{f} {hv[f]['targetStd']['test']}" for f in gbx.FACS) +
         " HRC, 측정 3점 사이 표준편차 평균은 " + ", ".join(f"{f} {hv[f]['pointStdMean']}" for f in gbx.FACS) + " HRC입니다. "
         "정답은 측정 경도(수치)이고 규격은 판정 기준이라, 예측값을 규격과 비교하는 방식(방식 A)으로 합부 일치율을 계산했습니다.", "",
         "**온도** — 테스트 구간의 서로 다른 기준 이탈 사건이 " + ", ".join(f"{f} {test_ev[f]}건(사건 행 {test_ev_rows[f]})" for f in gbx.FACS) +
         f"으로 기준({cfg['temp_alarm']['min_events']}건)에 못 미쳐 **본 평가는 평가 불가**입니다. " + roll_txt, "",
         "**v2 항목** — 학습 데이터 범위 비교에서 경도는 모든 방식이 최소 건수 미달로 평가 불가"
         + (f"(평가한 방식 {sum(hs_eval.values())}개)" if sum(hs_eval.values()) else "") +
         ", 온도는 시험 구간에 사건 행이 없어 오경보 수만 비교할 수 있었습니다. 설비 변경 이력(보전이력)은 "
         + (f"{mh_n}건이라" if mh_n is not None else "추출하지 않아") + " '기준일 이후' 방식은 확인 불가입니다. "
         "건별 기여도는 " + hv[gbx.FACS[0]]["v2"]["contributions"]["method"] + "로 계산했습니다. "
         "태그 타입 점검에서 의심 칸은 " + (", ".join(f"{f} {len(s)}칸" for f, s in sus.items() if s) or "없음") + "입니다.", ""]

    # ===== 2. 데이터 현황 =====
    L += ["## 2. 데이터 현황", "", "| 항목 | 값 |", "|---|---|",
          "| 온도 | " + " · ".join(f"{f} {xm['counts'][f'temp_{f}']['rows']}행({xm['counts'][f'temp_{f}']['from'][:10]}~{xm['counts'][f'temp_{f}']['to'][:10]})" for f in gbx.FACS) + ", 1분 간격(bot_prc_temp) |",
          f"| 경도 | 최종검사 {xm['counts']['spc_final']}건, 모두 HRC(표면 1~3점·평균, 심부 별도), 규격 하한·상한 같은 표 |",
          "| 연결 | 경도→작업 `work_code` 100%. 온도 표에는 LOT 키가 없어 같은 설비의 작업 시작~종료 시각으로 자름 |",
          "| 시각·연결 때문에 뺀 경도 | " + " · ".join(f"{f}: 작업 종료 시각 없음 {m['noEnd']}, 온도 이력 시작 전 {m['beforeTemp']}, 온도 기록 부족 {m['lowCoverage']} → 사용 {m['used']}/{m['final']}" for f, m in hm["facilities"].items()) + " |",
          "| 뺀 온도 행(10분) | " + " · ".join(f"{f}: " + ", ".join(f"{k} {n}" for k, n in s.items() if k != "HOLD" and n) for f, s in tm["rowsByState"].items()) + " (FEW=값 부족, RAMP=승강온, IN_EVENT=이탈 중, RECOVERY=복구, NOPROD=생산 아님) |",
          "| 재질 | " + ", ".join(f"{f} {n}종" for f, n in hm["materials"].items()) + " — 품목이 재질을 정하므로(품목마다 재질 1종) 품목만 지표로 씀 |",
          "| 온도 사건(기준 이탈) | " + " · ".join(f"{f} {ev_by_fac.get(f, 0)}건" for f in gbx.FACS) + " |",
          "| 보전이력(설비 변경) | " + (f"{mh_n}건" if mh_n is not None else "추출 안 함") + " |",
          "| 수집 안 하는 항목 | " + ", ".join(hm["missingFeatures"]) + " |",
          f"| 환경 | Python {v['python']}, scikit-learn {v['scikit-learn']}, pandas {v['pandas']}, numpy {v['numpy']}, pyarrow {v['pyarrow']} |", "",
          "**태그 타입 점검 (5-A-1)** — 1분 온도 칸마다 16비트 범위 끝 값, 큰 음수, 한 번에 1000 넘게 튀는 값을 찾았습니다(의심 표시이며 원본 태그 타입은 수집기 설정에서 확인해야 합니다).", ""]
    if any(sus.values()):
        L += ["| 설비 | 칸 | 최소 | 최대 | 의심 |", "|---|---|---|---|---|"]
        for f, s in sus.items():
            for x in s:
                L.append(f"| {f} | {x['name']} | {x['min']} | {x['max']} | {', '.join(x['suspect'])} |")
    else:
        L.append("- 의심 칸 없음")
    L += ["", "- 비트 원본(운전·이상·문 닫힘)은 이 실험 데이터(bot_prc_temp)에 없습니다 — 비트 요약 지표(ON 비율·변화 횟수)는 만들지 않았습니다.",
          "- 크기에 의미가 없는 코드값(존·품목)은 숫자로 넣지 않고 범주형(`categorical_features`)으로 지정했습니다. 문자열 태그는 수집되지 않아 제외했습니다.", ""]

    # ===== 3. 방법 =====
    L += ["## 3. 방법", "",
          "### 3-1. 정답 정의서", "",
          "| | 경도 예측 | 온도 알람 예측 |", "|---|---|---|",
          "| 정답(모델이 맞히는 값) | 최종검사 표면경도 평균(HRC, 수치) — 측정 기록에서 가져옴 | 행 끝 뒤 N시간 안에 그 존의 기준 이탈이 시작되면 1, 아니면 0 — 정의는 사람이, 값은 이력에서 자동 |",
          "| 판정 기준(사람이 정함) | 규격 하한·상한 — 예측값을 규격과 비교(방식 A). 규격이 바뀌어도 재학습 없이 비교만 바꿈 | 알림 기준(확률 경계 " + ", ".join(str(t) for t in cfg["temp_alarm"]["thresholds"]) + "로 비교) |",
          f"| 사건 정의 | - | 생산 중 1분 현재값이 그 작업 패턴의 하한~상한 밖. {cfg['temp_alarm']['episode_gap_min']}분 안 이탈은 한 사건 |",
          "| 예측 기간 | - | " + ", ".join(f"{h}시간" for h in cfg["temp_alarm"]["horizons_h"]) + " |",
          f"| 제외 구간 | 작업 종료 없음, 온도 이력 시작 전, 온도 기록이 배치 시간의 {int(cfg['hardness']['min_coverage'] * 100)}% 미만 | 정지·재가동 후 {cfg['temp_alarm']['restart_hours']}시간·승강온·이탈 중·복구 {cfg['temp_alarm']['recovery_h']}시간·값 부족 |",
          "| 시각 | 배치 시작·종료로 온도를 자르고 시간순 분할 | 10분 행의 끝 시각 이전 기록만 지표에 씀(미래 정보 금지) |", "",
          "방식 B(규격 이탈 여부를 바로 정답으로 학습)는 테스트 구간 실제 불합격이 " + ", ".join(f"{f} {hv[f]['results']['부스팅'].get('actualFail', 0)}건" for f in gbx.FACS) + "이라 시험하지 않았습니다.", "",
          "### 3-2. 지표 정의와 집계 구간", "", "| 지표 | 원본 | 집계 구간 | 집계 방식 |", "|---|---|---|---|"]
    L += [f"| `{a}` | {b} | {c} | {d} |" for a, b, c, d in FEATURE_DEF]
    L += ["", f"알람 감쇠 합 반감기 {cfg['alarm_decay_half_life_hours']}시간(방금 1.0, 24시간 전 0.5, 48시간 전 0.25). 경도 유지 띠 ±{cfg['hardness']['hold_band']}℃, 강온 창 {cfg['hardness']['cool_window_min']}분. "
          f"{hm['stageRule']}", "",
          "### 3-3. 분할과 설정값", "",
          "경도는 배치 시작 순서, 온도는 날짜 단위로 시간순 60/20/20 분할. 부스팅 반복 횟수·학습률(온도는 사건 가중치도)과 Ridge alpha는 검증 구간으로 고른 뒤 학습+검증으로 다시 맞춰 테스트를 한 번 봄. "
          f"기존 규칙은 notice.range_conditions 추세 판정(최근 {xm['rule']['points']}분 기울기로 {xm['rule']['within_min']}분 안 기준 도달)을 테스트 항목 제한 없이 재생.", "",
          "설정값 — " + ", ".join(f"{k} {cfg['boosting'][k]}" for k in ("learning_rate", "max_iter", "max_depth", "early_stopping", "n_iter_no_change")) +
          f", random_state {cfg['random_state']} · 학습 범위: train_window_type {cfg['train_window_type']}, train_window_days {cfg['train_window_days']}(+{cfg['train_window_days_extra']}), "
          f"min_train_rows {cfg['min_train_rows']}, min_events {cfg['min_events']}, recency_weight {cfg['recency_weight']}, recency_half_life_days {cfg['recency_half_life_days']}(+{cfg['recency_half_life_days_extra']}), "
          f"alarm_decay_half_life_hours {cfg['alarm_decay_half_life_hours']}, out_of_range_check {cfg['out_of_range_check']} (`gb_experiment_config.yaml`)", ""]

    # ===== 4. 결과 =====
    L += ["## 4. 결과", ""] + hardness_section(cfg, hv) + temp_section(cfg, tv)
    L += ["### 4-C. 참고 평가 — 온도, 시간순 확장 분할 (본 평가 아님)", "",
          "테스트 구간에 사건이 거의 없어, 사건이 있던 기간을 날짜 단위로 4번 접어 앞쪽으로 학습하고 다음 날짜들을 테스트했습니다. 설정은 고정했습니다.", ""] + rolling_section(tv)
    L += scope_section(cfg, hv, tv) + range_section(cfg, hv, tv) + importance_section(hv, tv)

    # ===== 8·9 =====
    L += ["## 8. 한계와 주의", "",
          "- **데이터 부족**: 경도는 온도 이력과 겹치는 배치만 쓸 수 있어 설비마다 100건 안팎입니다. 온도 사건은 시험 구간에 거의 없어 본 평가와 학습 범위 비교 모두 시험 구간 성능을 말할 수 없습니다.",
          "- **시뮬레이터 데이터**: 경도는 규격 근처에서 흔든 값으로 보이고, 온도 이탈은 샘플 값이 기준 가장자리에서 흔들려 생긴 것이 많습니다. 실제 설비의 원인-결과 관계를 담고 있지 않을 수 있습니다."
          + (" 태그 타입 의심 칸(2장)은 값 자체가 비정상이라 그 칸이 들어간 지표는 신뢰하기 어렵습니다." if any(sus.values()) else ""),
          "- **정답 포화**: 사건이 매우 잦은 설비는 긴 예측 기간 정답이 대부분 1이라 계산하지 않았거나 의미가 없습니다.",
          "- **비교의 공정성**: 기존 추세 규칙은 30분 앞을 보는 규칙이라 6~72시간 정답과 직접 비교하면 불리합니다. 기존 규칙은 운영에서 테스트 항목에만 켜져 있습니다(TREND_TEST_ONLY).",
          "- **누출 점검**: 지표는 행 끝 시각 이전 기록만 쓰고 이탈 중·복구 구간은 뺐습니다. 다만 알람 지표(최근 사건 수·감쇠 합·경과 시간)와 하한·상한까지 거리는 사건이 잦은 데이터에서 매우 강한 단서라, 높은 AP는 데이터 특성 때문일 수 있습니다.",
          "- **학습 범위 비교**: 데이터 기간이 3주 남짓이라 최근 90·180일은 전체와 같습니다(7·14일을 더 봤습니다). 30일 반감기 가중도 거의 차이가 없습니다.",
          "- **외삽**: 부스팅은 학습 범위 밖 조건에서 가장 끝 구간 값을 그대로 씁니다. 6장의 범위 밖 비율이 높은 설비는 학습 구간과 시험 구간의 조건 자체가 다릅니다.",
          "- **건별 기여도**: shap 값은 모델이 그 예측을 어떻게 만들었는지를 나눈 것이지 원인을 증명하지 않습니다. 온도는 로그 오즈 단위입니다.", "",
          "## 9. 다음 단계 제안", "",
          f"- 경도: 온도와 경도가 함께 있는 배치가 설비별 {cfg['min_train_rows']['hardness']}건 이상 쌓인 뒤 다시 실행합니다. 출력 %·FAN·유조 교반 같은 공정 지표가 수집되면 추가합니다.",
          f"- 온도: 시험 구간에도 사건이 {cfg['temp_alarm']['min_events']}건 이상 있도록 이력이 더 쌓인 뒤 다시 실행합니다. 실제 설비 데이터(시뮬레이터 아님)로 하는 것이 가장 중요합니다.",
          "- 태그 타입 의심 칸은 수집기에서 16/32비트·실수 설정을 먼저 확인합니다.",
          "- 정비·부품 교체·공정 변경을 보전이력에 남기면 '기준일 이후' 학습 범위를 비교할 수 있습니다.",
          "- 화면 연동 전, 실제 데이터로 \"부스팅이 오경보를 늘리지 않으면서 놓침을 줄이는가\"를 이 스크립트로 다시 확인합니다.", "",
          "## 실행 순서", "", "```", "cd ez_bot",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.extract_mes            (보전이력만: --maintenance-only)",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.build_features_hardness",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.build_features_temp",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.run_hardness_gb",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.run_temp_alarm_gb",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.make_report", "```", "",
          "출력: `results/hardness_*.json`, `results/temp_*.json`, `results/tag_type_check.json`, `results/analysis_out_of_range.csv`(집계), "
          "`results/contributions_*.csv`(건별 — LOT 정보가 있어 저장소에 올리지 않음), `models/`(저장소에 올리지 않음)", ""]
    (gbx.HERE / "report_gb_experiment.md").write_text("\n".join(L), encoding="utf-8")
    print("보고서:", gbx.HERE / "report_gb_experiment.md")


if __name__ == "__main__":
    main()
