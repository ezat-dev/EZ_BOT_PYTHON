"""
backtest_bigdata_alarm.py
==========================
알람 사전 경고 백테스트 — 시계열 출처: EZ BigData 수집기 (2026-11-28)
설계: md/alarm-early-warning.md §6 · 같은 틀: tools/backtest_alarm_risk.py (bot_prc_alarm 이력)

실행 (ez_bot 폴더, venv):
    python -m tools.backtest_bigdata_alarm                  # 값 출처 BIGDATA PLC 전부 → md/reports/alarm-backtest-bigdata-YYYYMMDD.md
    python -m tools.backtest_bigdata_alarm --days 7 --out -  # 화면에만

  · 정답(실제 알람): 수집기 ALARM 태그 이력의 "발생"(event 1). 3(수집기 시작 때 이미 켜짐)은 발생 시각을 몰라 정답에서 뺀다.
  · 규칙: FREQ(빈도) — 학습 구간에서 (창 시간, 횟수)를 고르고 검증 구간 성적만 보고한다(시간 순서로 나눔).
  · 아날로그 규칙은 한계값이 확정되지 않아(정의표 DRAFT) 돌리지 않는다 — 값을 추정하지 않는다.
  · 계산량 때문에 PLC마다 발생이 많은 알람 태그 --top 개만, 재생 간격 --step 초로 돈다.
⚠️ 지금 수집기는 개발 PC + PLC 시뮬레이터다 — 결과는 "파이프라인 동작 확인"이며 실제 설비 성능이 아니다.
⚠️ 읽기 전용. 키는 .env 에서만 읽고 출력하지 않는다.
"""
from __future__ import annotations

import argparse
import asyncio
import bisect
import datetime as dt
import os
import sys

from dotenv import load_dotenv

load_dotenv()

from app.core import alarm_backtest as bt  # noqa: E402
from app.core import alarm_risk as ar  # noqa: E402
from app.core import alarm_series as series  # noqa: E402
from app.core.bigdata_client import BigDataClient  # noqa: E402
from app.core.db_query import execute_query  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(os.path.dirname(ROOT), "md", "reports")
THRESHOLDS = (2, 3, 4, 6)
KST = dt.timezone(dt.timedelta(hours=9))


def run_freq(occ, events, start, end, horizon, dedup, h, k, step):
    rule = {"status": "CONFIRMED", "rule_type": "FREQ", "freq_window_h": h, "freq_threshold": k}
    win = h * 3600

    def judge(t):
        lo, hi = bisect.bisect_left(occ, t - win), bisect.bisect_right(occ, t)
        return ar.evaluate_frequency(rule, occ[lo:hi], t)["state"]
    out = bt.replay(judge, start, end, step)
    return bt.evaluate_warnings(events, out["watch"] + out["warning"], start, end, horizon, dedup)


def backtest_tag(points, horizon, dedup, ratio, step, grid, min_days):
    occ = series.occur_times(points)
    occ_set = set(occ)
    events = [e for e in series.events_from_points(points) if e[0] in occ_set]
    if len(occ) < 4:
        return {"skipped": "발생 이력이 4건 미만"}
    warm = max(h for h, _ in grid) * 3600
    start, end = occ[0] + warm, occ[-1] + 60
    if end - start < min_days * 86400:
        return {"skipped": f"이력 기간이 짧음(창 제외 {min_days:g}일 미만)"}
    (tr0, tr1), (te0, te1) = bt.split_by_time(start, end, ratio)
    trials = [((h, k), run_freq(occ, events, tr0, tr1, horizon, dedup, h, k, step)) for h, k in grid]
    (bh, bk), train = max(trials, key=lambda x: (x[1]["hits"] - x[1]["false_alarms"], -x[1]["false_alarms"]))
    test = run_freq(occ, events, te0, te1, horizon, dedup, bh, bk, step)
    return {"events": len(events), "params": (bh, bk), "train": train, "test": test, "test_range": (te0, te1)}


def _t(ts):
    return dt.datetime.fromtimestamp(ts, KST).strftime("%m-%d %H:%M")


def _pct(v):
    return "-" if v is None else f"{v * 100:.0f}%"


async def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14, help="이력 기간(일), 최대 31")
    ap.add_argument("--top", type=int, default=5, help="PLC마다 발생이 많은 알람 태그 몇 개")
    ap.add_argument("--horizon", type=int, default=30)
    ap.add_argument("--dedup", type=int, default=30)
    ap.add_argument("--ratio", type=float, default=0.7)
    ap.add_argument("--step", type=int, default=300, help="재생 간격(초)")
    ap.add_argument("--hours", default="6,12,24", help="FREQ 창(시간) 후보, 쉼표 구분")
    ap.add_argument("--min-days", type=float, default=2.0, help="창을 뺀 이력이 이보다 짧으면 건너뜀")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    days = max(1, min(args.days, 31))
    grid = [(float(h), k) for h in args.hours.split(",") if h.strip() for k in THRESHOLDS]

    client = BigDataClient()
    plcs = execute_query("SELECT plc_code, plc_name FROM ez_bot_mes.bot_adm_plc "
                         "WHERE value_source = 'BIGDATA' AND use_yn = 'Y' ORDER BY sort_order, id")
    comments = {}
    lines = [f"# 알람 사전 경고 백테스트 — EZ BigData 수집기 ({dt.datetime.now(KST):%Y-%m-%d %H:%M})", "",
             "> ⚠️ 수집기가 **개발 PC + PLC 시뮬레이터** 상태라 알람이 일정 주기로 켜졌다 꺼진다. "
             "이 결과는 \"수집기 이력 → 이벤트 → FREQ 판정 → 백테스트\" 파이프라인 동작 확인이며, 실제 설비 성능이 아니다.", "",
             f"- 이력 {days}일, PLC마다 발생 상위 {args.top}개 알람 태그, 재생 간격 {args.step}초, "
             f"사전 경고 창 {args.horizon}분, FREQ 창 후보 {args.hours}시간, 학습:검증 = {args.ratio:.0%}:{1 - args.ratio:.0%} (시간 순서)",
             "- 정답 = event 1(발생). event 3(수집기 시작 시 이미 켜짐)은 발생 시각을 몰라 뺐다.",
             "- 아날로그 규칙은 한계값 미확정(DRAFT)이라 돌리지 않았다.", "",
             "| PLC | 알람 태그 | 코멘트 | 발생(전체) | 고른 규칙 | 검증 적중률 | 미탐 | 오경보/일 | 평균 선행(분) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for p in plcs:
        code = p["plc_code"]
        info = await client.find_plc(code)
        if not info:
            continue
        tags = [t for t in await client.tags(info["equipId"]) if t.get("storeMode") == "ALARM"]
        if not tags:
            continue
        pts = {}
        addrs = [t["address"] for t in tags]
        for i in range(0, len(addrs), 20):
            pts.update(await series.fetch_alarm_points(code, addrs[i:i + 20], f"-{days}d", client=client))
        names = {t["address"].upper(): t.get("name") for t in tags}
        cm = {r["device"]: r["comment"] for r in execute_query(
            "SELECT c.device, c.comment FROM ez_bot_mes.bot_adm_plc_device_comment c "
            "JOIN ez_bot_mes.bot_adm_plc p ON p.id = c.plc_id WHERE p.plc_code = :c", {"c": code})}
        comments[code] = cm
        ranked = sorted(pts.items(), key=lambda kv: -len(series.occur_times(kv[1])))[: args.top]
        print(f"{code}: 알람 태그 {len(tags)}개 → 상위 {len(ranked)}개 백테스트", file=sys.stderr)
        for addr, ps in ranked:
            r = backtest_tag(ps, args.horizon, args.dedup, args.ratio, args.step, grid, args.min_days)
            label = cm.get(addr) or (names.get(addr) if names.get(addr) != addr else "") or "-"
            n = len(series.occur_times(ps))
            if "skipped" in r:
                lines.append(f"| {code} | {addr} | {label} | {n} | — | {r['skipped']} | | | |")
                continue
            te = r["test"]
            h, k = r["params"]
            lines.append(f"| {code} | {addr} | {label} | {n} | 최근 {h:g}시간 {k}회 | {_pct(te['hit_rate'])} "
                         f"({te['hits']}/{te['events']}) | {te['misses']} | {te['false_per_day']} | {te['lead_min_avg'] or '-'} |")
    await client.aclose()
    lines += ["", "## 읽는 법", "- 적중: 알람 발생 전 사전 경고 창 안에 주의(watch)가 있었음. 오경보: 경고 뒤 창 안에 알람이 없었음.",
              "- 시뮬레이터처럼 알람이 규칙적으로 반복되면 FREQ 적중률이 높게 나온다 — 실제 설비 데이터로 다시 돌려야 의미가 있다."]
    text = "\n".join(lines) + "\n"
    if args.out == "-":
        print(text)
        return
    os.makedirs(REPORT_DIR, exist_ok=True)
    path = args.out or os.path.join(REPORT_DIR, f"alarm-backtest-bigdata-{dt.datetime.now(KST):%Y%m%d}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"보고서: {path}", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main())
