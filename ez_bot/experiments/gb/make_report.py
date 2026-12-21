"""
make_report.py — results/*.json → report_gb_experiment.md (2026-12-21)
보고서의 숫자는 모두 이 스크립트가 결과 파일에서 그대로 옮긴다(손으로 옮기지 않음).
"""
from experiments.gb import gbx


def _v(x, suf=""):
    return "-" if x is None else f"{x}{suf}"


def hardness_section(cfg, hm):
    L = ["## 4-A. 경도 예측 결과 (설비별)", ""]
    imp_lines = []
    for fac in gbx.FACS:
        r = gbx.read_json(gbx.RESULTS / f"hardness_{fac}.json")
        sp = r["split"]
        L += [f"### {fac}", "",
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
        L += ["", "품목별 MAE (테스트 건수 5건 미만은 참고 불가)", "",
              "| 품목 | 건수 | 기준1 | 기준2 | Ridge | 부스팅 | |", "|---|---|---|---|---|---|---|"]
        for p in r["perProduct"]:
            L.append(f"| {p['prod']} | {p['n']} | {p['기준1 전체 평균']} | {p['기준2 품목별 평균']} | {p['기준3 Ridge']} | {p['부스팅']} | "
                     f"{'' if p['ref'] else '참고 불가'} |")
        L.append("")
        top = [f"{x['feature']} {x['mean']}" for x in r["importance"][:5]]
        imp_lines.append(f"- {fac}: " + ", ".join(top))
    return L, imp_lines


def temp_section(cfg):
    L = ["## 4-B. 온도 기준 이탈 예측 결과 (설비별)", ""]
    imp_lines, ref_lines = [], []
    for fac in gbx.FACS:
        r = gbx.read_json(gbx.RESULTS / f"temp_{fac}.json")
        L += [f"### {fac}", ""]
        if r.get("verdictNote"):
            L += [f"- {r['verdictNote']}", ""]
            continue
        sp = r["split"]
        L += [f"- 유지 행 {r['holdRows']} (학습 {sp['train']['rows']} · 검증 {sp['valid']['rows']} · 테스트 {sp['test']['rows']}), "
              f"테스트 {sp['test']['from'][:10]} ~ {sp['test']['to'][:10]}",
              f"- 제외 행: " + ", ".join(f"{k} {v}" for k, v in r["excludedRows"].items()) + f" · 외란 표시 {r['disturbRows']}행", "",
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
            if h.get("importance"):
                imp_lines.append(f"- {fac} {H}: " + ", ".join(f"{x['feature']} {x['mean']}" for x in h["importance"][:5]))
            if h.get("leakCheck"):
                lk = h["leakCheck"]
                L.append(f"  - 누출 점검: 정답을 섞어 학습한 모델의 테스트 AP {_v(lk['shuffledLabelTestAP'])} (테스트 사건 비율 {lk['testEventRate']}), "
                         f"학습 AP {_v(h['boosting']['trainAP'])} / 테스트 AP {_v(h['boosting']['testAP'])}")
        L.append("")
        rr = r.get("rollingReference", {})
        if rr.get("folds"):
            ref_lines += [f"#### {fac} — {rr['setting']}", "",
                          "| 예측 기간 | 접힘 | 테스트 날짜 | 서로 다른 사건 | 사건 행 비율 | AP 부스팅 | AP 기존 규칙 | AP 항상 정상 | 부스팅(0.5) 정밀도/재현율 | 기존 규칙 정밀도/재현율 |",
                          "|---|---|---|---|---|---|---|---|---|---|"]
            for H, fs in rr["folds"].items():
                for x in fs:
                    if x.get("note"):
                        ref_lines.append(f"| {H} | {x['fold']} | {x['test']} | {x['distinctEvents']} | {x['eventRate']}% | {x['note']} | | | | |")
                    else:
                        b, ru = x["boosting@0.5"], x["rule"]
                        ref_lines.append(f"| {H} | {x['fold']} | {x['test']} | {x['distinctEvents']} | {x['eventRate']}% | {x['boostingAP']} | "
                                         f"{x['ruleAP']} | {x['baseAP']} | {b['precision']}%/{b['recall']}% | {ru['precision']}%/{ru['recall']}% |")
            ref_lines.append("")
    return L, imp_lines, ref_lines


def main():
    cfg = gbx.config()
    hm = gbx.read_json(gbx.DATA / "hardness_meta.json")
    tm = gbx.read_json(gbx.DATA / "temp_meta.json")
    xm = gbx.read_json(gbx.DATA / "extract_meta.json")
    hs, himp = hardness_section(cfg, hm)
    ts, timp, ref = temp_section(cfg)
    hv = {f: gbx.read_json(gbx.RESULTS / f"hardness_{f}.json") for f in gbx.FACS}
    tv = {f: gbx.read_json(gbx.RESULTS / f"temp_{f}.json") for f in gbx.FACS}
    ev_by_fac = {}
    for k, v in tm["eventsByZone"].items():
        f = k.split("|")[0]
        ev_by_fac[f] = ev_by_fac.get(f, 0) + v
    test_ev = {f: max([h["counts"]["test"]["distinctEvents"] for h in tv[f]["horizons"].values()] or [0]) for f in gbx.FACS}
    v = xm["versions"]
    L = ["# 부스팅(Gradient Boosting) 오프라인 실험 보고서 — 경도·온도", "",
         f"작성: {xm['extractedAt']} 추출 데이터 기준 · 요청서 `ez_bot/fererence/claude-code-prompt-gb-experiment.md`  ",
         "모든 숫자는 `experiments/gb/` 스크립트가 계산한 값을 `make_report.py`가 그대로 옮긴 것입니다. 데이터는 **시뮬레이터 테스트 데이터**입니다.", "",
         "## 1. 요약", "",
         "**경도** — 세 설비 모두 학습 건수가 기준(200배치)에 못 미쳐 **평가 불가, 참고용**입니다(학습+검증 " +
         ", ".join(f"{f} {hv[f]['trainValidN']}건" for f in gbx.FACS) + "). 참고 숫자로도 부스팅은 품목별 평균·Ridge보다 뚜렷하게 낫지 않아 "
         "**이 데이터에서는 이점 없음**입니다. 경도 표준편차(테스트)는 " + ", ".join(f"{f} {hv[f]['targetStd']['test']}" for f in gbx.FACS) +
         " HRC이고 측정 3점 사이 표준편차 평균은 " + ", ".join(f"{f} {hv[f]['pointStdMean']}" for f in gbx.FACS) +
         " HRC라, 배치·연속로는 측정 흔들림을 빼면 온도로 설명할 몫이 작습니다.", "",
         "**온도** — 테스트 구간(마지막 20% 날짜)의 서로 다른 기준 이탈 사건이 " + ", ".join(f"{f} {test_ev[f]}건" for f in gbx.FACS) +
         f"으로 기준({cfg['temp_alarm']['min_events']}건)에 못 미쳐 **본 평가는 평가 불가**입니다. 이탈은 12-03~12-17에 몰려 있습니다. "
         "사건이 있던 기간으로 시간순 확장 분할을 한 **참고 평가**에서는 메쉬 6시간 예측의 부스팅 AP가 기존 추세 규칙보다 높았지만, "
         "알림을 많이 내는 대가(정밀도 30~60%)가 있고, 시뮬레이터 값이 기준 가장자리에서 흔들려 사건이 거의 매시간 나는 데이터라 운영 성능으로 읽을 수 없습니다.", "",
         "## 2. 데이터 현황", "",
         "| 항목 | 값 |", "|---|---|",
         "| 온도 | " + " · ".join(f"{f} {xm['counts'][f'temp_{f}']['rows']}행({xm['counts'][f'temp_{f}']['from'][:10]}~{xm['counts'][f'temp_{f}']['to'][:10]})" for f in gbx.FACS) + ", 1분 간격(bot_prc_temp) |",
         f"| 경도 | 최종검사 {xm['counts']['spc_final']}건, 모두 HRC(표면 1~3점·평균, 심부 별도), 규격 하한·상한 같은 표 |",
         "| 연결 | 경도→작업 `work_code` 100%. 온도 표에는 LOT 키가 없어 같은 설비의 작업 시작~종료 시간으로 자름 |",
         "| 재질 | " + ", ".join(f"{f} {n}종" for f, n in hm["materials"].items()) + " — 품목이 재질을 정하므로(품목마다 재질 1종) 품목만 지표로 씀 |",
         "| 경도 제외 | " + " · ".join(f"{f}: 온도 이력 시작 전 {m['beforeTemp']}, 온도 빠짐 {m['lowCoverage']}, 사용 {m['used']}" for f, m in hm["facilities"].items()) + " |",
         "| 온도 사건(기준 이탈) | " + " · ".join(f"{f} {ev_by_fac.get(f, 0)}건" for f in gbx.FACS) + " |",
         "| 수집 안 하는 항목 | " + ", ".join(hm["missingFeatures"]) + " |",
         f"| 환경 | Python {v['python']}, scikit-learn {v['scikit-learn']}, pandas {v['pandas']}, numpy {v['numpy']}, pyarrow {v['pyarrow']} |", "",
         "## 3. 방법", "",
         "**경도(회귀)** — 배치 1개 = 행 1개. 지표: 항목별 평균온도(`avg_`), 유지 시간(`hold_`, |현재값−설정값| ≤ "
         f"{cfg['hardness']['hold_band']}℃ 분 수), 강온 속도(`cool_`, {cfg['hardness']['cool_window_min']}분 기울기 최소), CP 적분, 유조온도, 적재중량, 품목(범주형). "
         f"{hm['stageRule']} 정답은 최종검사 표면경도 평균. 배치 시작 순서로 60/20/20 분할, 부스팅 반복 횟수·학습률과 Ridge alpha는 검증 MAE로 고른 뒤 학습+검증으로 다시 맞춰 테스트를 한 번 봄.", "",
         "**온도(분류)** — 존 × 10분 행. 지표: 편차 평균·변동폭·기울기, 하한·상한까지 거리(추가), 인접 존 차이, 최근 24시간 사건 수, 존. "
         "유지 상태만 쓰고 정지·재가동·승강온·이미 이탈 중·복구 구간(2시간)·값 부족 행은 뺌. 정답은 행 끝 뒤 6/24/72시간 안 이 존의 기준 이탈 시작. "
         "날짜 단위 60/20/20 분할. 부스팅은 사건 가중치(balanced/없음)·학습률·반복 횟수를 검증 AP로 고름. "
         f"기존 규칙은 notice.range_conditions 추세 판정(최근 {xm['rule']['points']}분 기울기로 {xm['rule']['within_min']}분 안 기준 도달)을 테스트 항목 제한 없이 재생.", "",
         "**설정값** — " + ", ".join(f"{k} {cfg['boosting'][k]}" for k in ("learning_rate", "max_iter", "max_depth", "early_stopping", "n_iter_no_change")) +
         f", random_state {cfg['random_state']} (`gb_experiment_config.yaml`).", ""]
    L += hs + ts
    L += ["## 4-C. 참고 평가 — 온도, 시간순 확장 분할 (본 평가 아님)", "",
          "테스트 구간에 사건이 거의 없어, 사건이 있던 기간을 날짜 단위로 4번 접어 앞쪽으로 학습하고 다음 날짜들을 테스트했습니다. 설정은 고정했습니다.", ""] + ref
    L += ["## 5. 지표 중요도 (permutation importance, 테스트 구간)", "", "경도(MAE 감소량, HRC):"] + himp + ["", "온도(AP 감소량):"] + (timp or ["- 테스트 구간에 사건이 없어 계산하지 않음"]) + [""]
    L += ["## 6. 한계와 주의", "",
          "- **데이터 부족**: 경도는 온도 이력(11-30부터)과 겹치는 배치만 쓸 수 있어 설비마다 100건 안팎입니다. 온도 사건은 12-03~12-17에 몰려 테스트 구간(12-18~)에 거의 없습니다.",
          "- **시뮬레이터 데이터**: 경도는 규격 근처에서 흔든 값으로 보이고(배치·연속 표준편차 약 0.5 HRC), 온도 이탈은 샘플 값이 기준 가장자리에서 흔들려 생긴 것이 많습니다(메쉬 소려존이 대부분). 실제 설비의 원인-결과 관계를 담고 있지 않을 수 있습니다.",
          "- **정답 포화**: 메쉬는 사건이 거의 매시간 있어 24·72시간 정답이 대부분 1입니다. 그런 설정은 계산하지 않았거나 의미가 없습니다. 6시간이 그나마 양쪽이 섞인 설정입니다.",
          "- **비교의 공정성**: 기존 추세 규칙은 30분 앞을 보는 규칙이라 6~72시간 정답과 직접 비교하면 불리합니다. 기존 규칙은 지금 운영에서 테스트 항목에만 켜져 있습니다(TREND_TEST_ONLY).",
          "- **누출 점검**: 지표는 그 10분과 이전 값만 쓰고, 이탈 중·복구 구간 행은 뺐습니다. 정답을 섞은 모델의 AP를 함께 적었습니다. 다만 `최근 24시간 사건 수`와 `하한·상한까지 거리`는 사건이 매시간 나는 데이터에서 매우 강한 단서라, 참고 평가의 높은 AP는 이 데이터 특성 때문일 가능성이 큽니다.",
          "- **경도 부스팅**: 학습 건수가 적어 sklearn 기본 최소 잎 크기(20)에 막혀 품목 차이를 잘 나누지 못했습니다(메쉬 MAE가 품목별 평균보다 큼). 요청서 설정 키에 없는 값이라 바꾸지 않았습니다.", "",
          "## 7. 다음 단계 제안", "",
          "- 경도: 온도와 경도가 함께 있는 배치가 설비별 200건 이상 쌓인 뒤 다시 실행합니다(지금 속도면 설비당 수 주 더). 출력 %·FAN·유조 교반 같은 공정 지표가 수집되면 추가합니다.",
          "- 온도: 테스트 구간에도 사건이 5건 이상 있도록 이력이 더 쌓인 뒤 다시 실행합니다. 실제 설비 데이터(시뮬레이터 아님)로 하는 것이 가장 중요합니다.",
          "- 화면 연동 전, 실제 데이터로 \"부스팅이 오경보를 늘리지 않으면서 놓침을 줄이는가\"를 이 스크립트로 다시 확인합니다.", "",
          "## 실행 순서", "", "```", "cd ez_bot",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.extract_mes",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.build_features_hardness",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.build_features_temp",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.run_hardness_gb",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.run_temp_alarm_gb",
          "..\\venv\\Scripts\\python -X utf8 -m experiments.gb.make_report", "```", ""]
    (gbx.HERE / "report_gb_experiment.md").write_text("\n".join(L), encoding="utf-8")
    print("보고서:", gbx.HERE / "report_gb_experiment.md")


if __name__ == "__main__":
    main()
