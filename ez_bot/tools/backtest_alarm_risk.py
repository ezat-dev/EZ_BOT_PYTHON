"""
backtest_alarm_risk.py
=======================
알람 사전 경고 백테스트 — 설계: ez_bot_master/md/alarm-early-warning.md §6

실행 (ez_bot 폴더에서, venv):
    python -m tools.backtest_alarm_risk                       # 정의표 전체 → md/reports/alarm-backtest-YYYYMMDD.md
    python -m tools.backtest_alarm_risk --fac 2420M011 --horizon 60 --out -   # 화면에만 출력

  · 알람 이력: ez_bot_mes.bot_prc_alarm (사용자 결정 2026-11-26). 알람명은 반복알람과 같은 규칙으로 정규화해 묶는다.
  · 정의표: ez_bot_mes.bot_adm_alarm_rule. 백테스트는 오프라인 검토라 초안(DRAFT) 행도 돌린다(보고서에 표시).
  · FREQ 규칙: 알람 이력만으로 재생한다. "주의(watch)"를 사전 경고로 본다(빈도 규칙은 경고를 내지 않으므로).
  · 아날로그 규칙(UPPER/LOWER/DEV_*): 시계열 DB 연결 전이라 "보류"로 표시한다 — SeriesSource 를 붙이면 같은 틀로 돈다.
  · 학습·검증은 시간 순서로 나눈다: 앞 구간에서 파라미터를 고르고, 뒤 구간 성적만 "검증"으로 보고한다.

⚠️ 읽기 전용(SELECT만). 접속 정보는 .env 의 DATABASE_URL — 출력·보고서에 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import unicodedata
from statistics import median

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from app.core import alarm_backtest as bt
from app.core import alarm_risk as ar

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # ez_bot
REPORT_DIR = os.path.join(os.path.dirname(ROOT), "md", "reports")

FREQ_GRID = [  # (freq_window_h, freq_threshold) 후보 — 학습 구간에서 고른다
    (h, k) for h in (6, 12, 24) for k in (2, 3, 4, 6)
]


def norm_name(nm):
    return " ".join(unicodedata.normalize("NFKC", nm or "").split())


def load_rules(conn, fac=None):
    sql = "SELECT * FROM ez_bot_mes.bot_adm_alarm_rule WHERE status <> 'OFF'"
    p = {}
    if fac:
        sql += " AND fac_code = :fac"
        p["fac"] = fac
    return [dict(r) for r in conn.execute(text(sql + " ORDER BY fac_code, id"), p).mappings()]


def load_events(conn, fac_code, alarm_nm):
    """→ [(발생 epoch, 해제 epoch)] — 해제 시각이 없는 건 그 알람의 지속시간 중앙값으로 채운다
       (해제 없음 = 계속 켜짐으로 두면 그 뒤 경고가 모두 "알람 중"으로 빠져 결과가 왜곡된다)"""
    rows = conn.execute(text(
        "SELECT alarm_nm, alarm_dt, clear_dt FROM ez_bot_mes.bot_prc_alarm "
        "WHERE fac_code = :f AND alarm_dt IS NOT NULL ORDER BY alarm_dt"), {"f": fac_code}).mappings()
    key = norm_name(alarm_nm)
    evs = [(r["alarm_dt"].timestamp(), r["clear_dt"].timestamp() if r["clear_dt"] else None)
           for r in rows if norm_name(r["alarm_nm"]) == key]
    durs = [c - o for o, c in evs if c is not None and c > o]
    fill = median(durs) if durs else 600
    return [(o, c if c is not None else o + fill) for o, c in evs], sum(1 for _, c in evs if c is None)


def run_freq(rule, events, start, end, horizon_min, dedup_min, window_h, threshold):
    r = dict(rule, status="CONFIRMED", freq_window_h=window_h, freq_threshold=threshold)
    occ = [o for o, _ in events]
    out = bt.replay(lambda t: ar.evaluate_frequency(r, occ, t)["state"], start, end, 60)
    return bt.evaluate_warnings(events, out["watch"] + out["warning"], start, end, horizon_min, dedup_min)


def score(m):
    """학습 구간 파라미터 고르기 — 적중 수에서 오경보 수를 뺀 값이 큰 것 (같으면 오경보 적은 것)"""
    return (m["hits"] - m["false_alarms"], -m["false_alarms"])


def backtest_rule(conn, rule, horizon_min, dedup_min, ratio):
    events, unclosed = load_events(conn, rule["fac_code"], rule["alarm_nm"])
    res = {"rule": rule, "events": len(events), "unclosed": unclosed}
    if rule["rule_type"] != "FREQ":
        res["skipped"] = "시계열 DB 연결 전 — 아날로그 규칙은 보류"
        return res
    if len(events) < 4:
        res["skipped"] = "발생 이력이 너무 적습니다(4건 미만)."
        return res
    warm = max(h for h, _ in FREQ_GRID) * 3600                      # 창이 가장 긴 후보만큼은 이력이 쌓인 뒤부터
    start, end = events[0][0] + warm, events[-1][0] + 60
    if end - start < 2 * 86400:
        res["skipped"] = "이력 기간이 너무 짧습니다(창 제외 2일 미만)."
        return res
    (tr0, tr1), (te0, te1) = bt.split_by_time(start, end, ratio)
    trials = []
    for h, k in FREQ_GRID:
        trials.append(((h, k), run_freq(rule, events, tr0, tr1, horizon_min, dedup_min, h, k)))
    (bh, bk), train = max(trials, key=lambda x: score(x[1]))
    test = run_freq(rule, events, te0, te1, horizon_min, dedup_min, bh, bk)
    res.update({"params": {"freq_window_h": bh, "freq_threshold": bk}, "train": train, "test": test,
                "train_range": (tr0, tr1), "test_range": (te0, te1)})
    return res


# =============================================
# 보고서
# =============================================
def _t(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")


def _pct(v):
    return "-" if v is None else f"{v:.0%}"


def render_report(results, args, data_range):
    lines = [
        f"# 알람 사전 경고 백테스트 — {dt.date.today():%Y-%m-%d}",
        "",
        "> 자동 생성: `python -m tools.backtest_alarm_risk` (ez_bot). 설계: [alarm-early-warning.md](../alarm-early-warning.md)",
        "",
        "## 조건",
        f"- 알람 이력: `ez_bot_mes.bot_prc_alarm` (기간 {data_range})",
        "- ⚠️ 이 테이블은 시연용으로 생성·복사(daily_rollover)된 데이터가 섞여 있다. 아래 숫자는 **틀(코드)이 도는지 확인용**이며,"
        " 실제 설비 성능으로 읽지 않는다. 사내 PLC 수집 시스템의 실제 이력이 쌓이면 같은 명령으로 다시 낸다.",
        f"- 사전 경고 창(horizon) {args.horizon}분: 알람 발생 전 {args.horizon}분 안에 경고가 있었으면 적중",
        f"- 경고 묶음 간격 {args.dedup}분 (같은 경고는 {args.dedup}분에 한 번으로 셈)",
        f"- 시간 순서 분리: 앞 {args.ratio:.0%} 학습(파라미터 고르기) → 뒤 {1 - args.ratio:.0%} 검증(아래 '검증' 칸)",
        "- 정의표가 초안(DRAFT)인 행도 돌렸다 — 판정(챗봇)에는 확정(CONFIRMED) 행만 쓴다.",
        "",
        "## 결과 (검증 구간)",
        "",
        "| 설비 | 알람 | 규칙 | 상태 | 이력 | 고른 파라미터 | 적중률 | 미탐 | 오경보/일 | 평균 선행(분) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        ru = r["rule"]
        head = f"| {ru['fac_code']} | {ru['alarm_nm']} | {ru['rule_type']} | {ru['status']} | {r['events']}건 |"
        if r.get("skipped"):
            lines.append(head + f" {r['skipped']} | - | - | - | - |")
            continue
        p, m = r["params"], r["test"]
        lines.append(head + f" 최근 {p['freq_window_h']}시간 {p['freq_threshold']}회 | {_pct(m['hit_rate'])} "
                            f"({m['hits']}/{m['events']}) | {m['misses']} | {m['false_per_day']} | {m['lead_min_avg'] or '-'} |")
    lines += ["", "## 상세", ""]
    for r in results:
        if r.get("skipped"):
            continue
        ru, tr, te = r["rule"], r["train"], r["test"]
        lines += [
            f"### {ru['fac_code']} · {ru['alarm_nm']}",
            f"- 학습 {_t(r['train_range'][0])} ~ {_t(r['train_range'][1])}: 적중률 {_pct(tr['hit_rate'])} "
            f"({tr['hits']}/{tr['events']}), 오경보/일 {tr['false_per_day']}, 경고 묶음 {tr['warning_groups']}",
            f"- 검증 {_t(r['test_range'][0])} ~ {_t(r['test_range'][1])}: 적중률 {_pct(te['hit_rate'])} "
            f"({te['hits']}/{te['events']}), 미탐 {te['misses']}, 오경보 {te['false_alarms']}건(일 {te['false_per_day']}), "
            f"선행 평균 {te['lead_min_avg'] or '-'}분 / 중앙값 {te['lead_min_median'] or '-'}분",
        ]
        if r["unclosed"]:
            lines.append(f"- 해제 시각 없는 발생 {r['unclosed']}건은 지속시간 중앙값으로 채워 계산했다.")
        lines.append("")
    lines += [
        "## 읽는 법",
        "- 빈도 규칙은 \"최근 N시간에 K회 이상 반복됐고, 마지막 발생 뒤 평소 간격의 0.5~1.5배가 지난 구간\"을 주의로 본다."
        " 추세 근거가 없어서 경고(warning)는 내지 않는다.",
        "- 아날로그 규칙(온도 저하·과열)은 시계열 DB 연결 후 같은 표에 채워진다.",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="알람 사전 경고 백테스트 (읽기 전용)")
    ap.add_argument("--fac", help="설비코드만")
    ap.add_argument("--horizon", type=int, default=30, help="사전 경고 창(분), 기본 30")
    ap.add_argument("--dedup", type=int, default=30, help="경고 묶음 간격(분), 기본 30")
    ap.add_argument("--ratio", type=float, default=0.7, help="학습 구간 비율, 기본 0.7")
    ap.add_argument("--out", help="보고서 경로 ('-' 이면 화면 출력). 기본 md/reports/alarm-backtest-YYYYMMDD.md")
    args = ap.parse_args(argv)

    load_dotenv(os.path.join(ROOT, ".env"))
    engine = create_engine(os.getenv("DATABASE_URL"), pool_pre_ping=True)
    with engine.connect() as conn:
        rules = load_rules(conn, args.fac)
        rng = conn.execute(text("SELECT MIN(alarm_dt) a, MAX(alarm_dt) b FROM ez_bot_mes.bot_prc_alarm")).mappings().one()
        results = [backtest_rule(conn, r, args.horizon, args.dedup, args.ratio) for r in rules]
    report = render_report(results, args, f"{rng['a']:%Y-%m-%d %H:%M} ~ {rng['b']:%Y-%m-%d %H:%M}" if rng["a"] else "없음")

    if args.out == "-":
        sys.stdout.write(report)
        return
    path = args.out or os.path.join(REPORT_DIR, f"alarm-backtest-{dt.date.today():%Y%m%d}.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"보고서: {path}  (규칙 {len(rules)}개, 실행 {sum(1 for r in results if not r.get('skipped'))}개)")


if __name__ == "__main__":
    main()
