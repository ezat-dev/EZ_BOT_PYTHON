"""
알람 사전 경고 — 계산 함수(alarm_risk)·백테스트 지표(alarm_backtest) 단위 테스트
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_alarm_risk
DB·시계열 DB 없이 가짜 시계열로만 본다.
"""
import math
import unittest

from app.core import alarm_backtest as bt
from app.core import alarm_risk as ar

NOW = 1_800_000_000          # 고정 시각 (epoch초)
MIN = 60


def series(fn, minutes=30, step=60, end=NOW):
    """fn(분, 0=창 시작) → 값. 창 끝이 end"""
    n = minutes * 60 // step
    return [(end - (n - i) * step, fn(i * step / 60.0)) for i in range(n + 1)]


def rule(**kw):
    r = {"status": "CONFIRMED", "rule_type": "UPPER", "limit_value": 100.0, "lookback_min": 30, "lead_min": 15}
    r.update(kw)
    return r


class GridTest(unittest.TestCase):
    def test_locf_fills_status_bits_until_gap(self):
        # 변할 때만 저장된 비트: 0분에 1, 그 뒤 값 없음 → max_gap(180초)까지만 이어 채운다
        g = ar.to_grid([(NOW - 600, 1)], NOW - 600, NOW, 60, 180)
        self.assertEqual([v for _, v in g[:4]], [1.0, 1.0, 1.0, 1.0])
        self.assertIsNone(g[4][1])                       # 240초 지남 → 결측
        self.assertAlmostEqual(ar.coverage(g), 4 / 11)

    def test_nan_breaks_fill(self):
        g = ar.to_grid([(NOW - 120, 5.0), (NOW - 60, float("nan"))], NOW - 120, NOW, 60, 600)
        self.assertEqual([v for _, v in g], [5.0, None, None])

    def test_smooth_suppresses_spike(self):
        vals = [10.0] * 10 + [500.0] + [10.0] * 5
        self.assertLess(max(v for v in ar.smooth(vals, 5) if v is not None), 20)

    def test_theil_sen_is_robust(self):
        ts = [i * 60 for i in range(20)]
        vs = [2.0 * i for i in range(20)]                # 분당 +2
        vs[7] = 999.0                                    # 튀는 점 하나
        self.assertAlmostEqual(ar.theil_sen_slope(ts, vs), 2.0, places=6)
        self.assertIsNone(ar.theil_sen_slope([0], [1.0]))


class RuleTest(unittest.TestCase):
    def test_rising_toward_upper_is_warning(self):
        pv = series(lambda m: 60 + 1.0 * m)              # 지금 90, 분당 +1 → 약 10분 뒤 100
        r = ar.evaluate(rule(), NOW, pv_points=pv)
        self.assertEqual(r["state"], "warning")
        self.assertAlmostEqual(r["metrics"]["slope_per_min"], 1.0, places=1)
        self.assertLess(r["metrics"]["minutes_to_limit"], 15)
        self.assertIn("가능성", r["reasons"][0])
        self.assertNotIn("반드시", r["reasons"][0])

    def test_states_by_minutes_to_limit(self):
        pv = series(lambda m: 60 + 0.5 * m)              # 지금 75, 분당 +0.5 → 약 50분 → normal
        self.assertEqual(ar.evaluate(rule(), NOW, pv_points=pv)["state"], "normal")
        pv = series(lambda m: 62 + 1.0 * m)              # 지금 92, 분당 +1 → 약 8분 → warning
        self.assertEqual(ar.evaluate(rule(), NOW, pv_points=pv)["state"], "warning")
        pv = series(lambda m: 50 + 1.0 * m)              # 지금 80, 분당 +1 → 약 20분 → watch(2×lead 이내)
        self.assertEqual(ar.evaluate(rule(), NOW, pv_points=pv)["state"], "watch")

    def test_flat_or_moving_away_is_normal(self):
        self.assertEqual(ar.evaluate(rule(), NOW, pv_points=series(lambda m: 80.0))["state"], "normal")
        self.assertEqual(ar.evaluate(rule(), NOW, pv_points=series(lambda m: 95 - m))["state"], "normal")

    def test_already_beyond_reports_hold(self):
        pv = series(lambda m: 90 + m)                    # 마지막 10분은 100 이상
        r = ar.evaluate(rule(hold_sec=600), NOW, pv_points=pv)
        self.assertEqual(r["state"], "warning")
        self.assertIn("이미 상한", r["reasons"][0])
        self.assertIn("600초", r["reasons"][0])
        self.assertGreater(r["metrics"]["beyond_sec"], 0)

    def test_dev_low_with_setpoint(self):
        sp = series(lambda m: 900.0)
        rl = rule(rule_type="DEV_LOW", limit_value=None, dev_limit=20.0)
        # 지금 888(편차 12 > 허용 20의 50%), 하강 분당 -0.2 → 한계 880까지 40분 → watch(편차)
        #  (잡음 완화로 1분쯤 늦게 따라오므로 경계값 10 에 딱 맞추지 않는다)
        r = ar.evaluate(rl, NOW, pv_points=series(lambda m: 894 - 0.2 * m), sp_points=sp)
        self.assertEqual(r["state"], "watch")
        self.assertEqual(r["metrics"]["limit"], 880.0)
        # 분당 -1 로 떨어지는 중, 지금 890 → 10분 → warning
        r = ar.evaluate(rl, NOW, pv_points=series(lambda m: 920 - 1.0 * m), sp_points=sp)
        self.assertEqual(r["state"], "warning")
        # SP 데이터가 없으면 추정하지 않는다
        self.assertEqual(ar.evaluate(rl, NOW, pv_points=series(lambda m: 890.0))["state"], "unknown")

    def test_unknown_when_data_missing_or_stale(self):
        self.assertEqual(ar.evaluate(rule(), NOW, pv_points=[])["state"], "unknown")
        stale = series(lambda m: 80.0, end=NOW - 600)    # 마지막 값이 10분 전 (max_gap 180초 초과)
        r = ar.evaluate(rule(), NOW, pv_points=stale)
        self.assertEqual(r["state"], "unknown")
        self.assertIn("통신", r["reasons"][0])
        holes = [p for i, p in enumerate(series(lambda m: 80.0)) if i % 3 == 0 or i > 28]   # 값이 드문드문
        r = ar.evaluate(rule(max_gap_sec=60), NOW, pv_points=holes)
        self.assertEqual(r["state"], "unknown")

    def test_unconfirmed_or_missing_limit_is_unknown(self):
        pv = series(lambda m: 99.0)
        self.assertEqual(ar.evaluate(rule(status="DRAFT"), NOW, pv_points=pv)["state"], "unknown")
        self.assertEqual(ar.evaluate(rule(limit_value=None), NOW, pv_points=pv)["state"], "unknown")


class FrequencyTest(unittest.TestCase):
    R = {"status": "CONFIRMED", "rule_type": "FREQ", "freq_window_h": 24, "freq_threshold": 3}

    def test_below_threshold_is_normal(self):
        r = ar.evaluate(self.R, NOW, occur_times=[NOW - 3600, NOW - 7200])
        self.assertEqual(r["state"], "normal")
        self.assertEqual(r["metrics"]["count"], 2)

    def test_in_usual_interval_is_watch(self):
        occ = [NOW - k * 60 * MIN for k in (1, 2, 3, 4)]   # 1시간 간격 4회, 마지막 60분 전
        r = ar.evaluate(self.R, NOW, occur_times=occ)
        self.assertEqual(r["state"], "watch")
        self.assertEqual(r["metrics"]["median_interval_min"], 60.0)
        self.assertIn("다시 날 수 있는 구간", r["reasons"][0])
        self.assertNotIn("반드시", r["reasons"][0])           # 단정 표현 없음

    def test_outside_interval_is_normal_and_future_ignored(self):
        occ = [NOW - k * 10 * MIN for k in (1, 2, 3, 4)]   # 10분 간격인데 마지막이 10분 전 → watch
        self.assertEqual(ar.evaluate(self.R, NOW, occur_times=occ)["state"], "watch")
        occ = [NOW - k * 10 * MIN - 3600 for k in (1, 2, 3, 4)]   # 마지막이 70분 전 → 간격 밖
        self.assertEqual(ar.evaluate(self.R, NOW, occur_times=occ + [NOW + 60])["state"], "normal")


class BacktestTest(unittest.TestCase):
    def test_hits_misses_lead_and_false_alarms(self):
        day = 86400
        start, end = NOW, NOW + day
        events = [(NOW + 3600, NOW + 4000), (NOW + 7200, NOW + 7500)]
        warns = [NOW + 3600 - 20 * MIN, NOW + 3600 - 10 * MIN,   # 1번 알람 20분 전부터 경고 → 적중, 선행 20분
                 NOW + 3700,                                     # 알람 켜진 동안 → 세지 않음
                 NOW + 50000]                                    # 뒤에 알람 없음 → 오경보
        m = bt.evaluate_warnings(events, warns, start, end, horizon_min=30, dedup_min=30)
        self.assertEqual((m["events"], m["hits"], m["misses"]), (2, 1, 1))
        self.assertEqual(m["hit_rate"], 0.5)
        self.assertEqual(m["lead_min_avg"], 20.0)
        self.assertEqual(m["false_alarms"], 1)
        self.assertEqual(m["false_per_day"], 1.0)
        self.assertEqual(m["warning_groups"], 2)

    def test_split_and_group(self):
        (a0, a1), (b0, b1) = bt.split_by_time(0, 100, 0.7)
        self.assertEqual((a0, a1, b0, b1), (0, 70, 70, 100))
        self.assertEqual(bt.group_warnings([0, 60, 120, 5000], dedup_min=5), [(0, 120), (5000, 5000)])

    def test_replay_collects_states(self):
        out = bt.replay(lambda t: "warning" if t % 120 == 0 else "normal", 0, 600, 60)
        self.assertEqual(out["warning"], [0, 120, 240, 360, 480])
        self.assertEqual(len(out["normal"]), 5)


if __name__ == "__main__":
    unittest.main()
