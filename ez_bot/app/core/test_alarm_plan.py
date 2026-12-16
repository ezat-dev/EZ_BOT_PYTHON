import unittest
from datetime import date, datetime, timedelta

from app.core import alarm_plan as ap


def _row(plc, dev, cnt, dur=2):
    return {"plc_code": plc, "device": dev, "occur_count": cnt, "duration_min": dur}


class ScheduleTest(unittest.TestCase):
    def test_times_deterministic_and_in_window(self):
        s, e = ap.day_window("2026-12-03")
        a = ap.occurrence_times("CONT-01|2026-12-03|X|M601|1", 5, s, e)
        b = ap.occurrence_times("CONT-01|2026-12-03|X|M601|1", 5, s, e)
        c = ap.occurrence_times("CONT-01|2026-12-04|X|M601|1", 5, s, e)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len(a), 5)
        self.assertTrue(all(s <= t < e for t in a))
        self.assertEqual(a, sorted(a))
        self.assertEqual(len(set(a)), 5)  # 칸이 나뉘어 겹치지 않음

    def test_window_rest_of_today(self):
        now = datetime(2026, 12, 3, 14, 30, 20)
        s, e = ap.day_window(date(2026, 12, 3), now)
        self.assertEqual(s, datetime(2026, 12, 3, 14, 31))
        self.assertEqual(e, datetime(2026, 12, 4, 0, 0))          # 2026-12-16: 하루 종일
        s2, _ = ap.day_window(date(2026, 12, 3), datetime(2026, 12, 2, 6, 0))
        self.assertEqual(s2, datetime(2026, 12, 3, 0, 0))

    def test_diff_creates_then_idempotent(self):
        now = datetime(2026, 12, 3, 7, 0)
        plan = [_row("P", "M601", 3), _row("P", "M602", 1)]
        dels, ins = ap.plan_runs_diff("F", "2026-12-03", plan, [], now)
        self.assertEqual(dels, [])
        self.assertEqual(len(ins), 4)
        self.assertEqual(sorted(r["seq"] for r in ins if r["device"] == "M601"), [1, 2, 3])
        runs = [{**r, "id": i + 1} for i, r in enumerate(ins)]
        self.assertEqual(ap.plan_runs_diff("F", "2026-12-03", plan, runs, now), ([], []))
        # 같은 입력이면 같은 시각표
        _, ins2 = ap.plan_runs_diff("F", "2026-12-03", plan, [], now)
        self.assertEqual([r["on_at"] for r in ins], [r["on_at"] for r in ins2])

    def test_diff_count_change_keeps_done(self):
        now = datetime(2026, 12, 3, 12, 0)
        runs = [
            {"id": 1, "plc_code": "P", "device": "M601", "seq": 1, "status": "OFF", "on_at": datetime(2026, 12, 3, 9)},
            {"id": 2, "plc_code": "P", "device": "M601", "seq": 2, "status": "PLANNED", "on_at": datetime(2026, 12, 3, 15)},
            {"id": 3, "plc_code": "P", "device": "M602", "seq": 1, "status": "PLANNED", "on_at": datetime(2026, 12, 3, 16)},
        ]
        dels, ins = ap.plan_runs_diff("F", "2026-12-03", [_row("P", "M601", 4)], runs, now)
        self.assertEqual(sorted(dels), [2, 3])            # M601 다시 흩뿌림, M602 는 계획에서 빠짐
        self.assertEqual([r["seq"] for r in ins], [3, 4, 5])   # 이미 지난 1건 빼고 3건
        self.assertTrue(all(r["on_at"] > now and r["status"] == "PLANNED" for r in ins))

    def test_diff_after_end_records_skipped(self):
        now = datetime(2026, 12, 3, 23, 55)
        _, ins = ap.plan_runs_diff("F", "2026-12-03", [_row("P", "M601", 2)], [], now)
        self.assertEqual([r["status"] for r in ins], ["SKIPPED", "SKIPPED"])


class BurstTest(unittest.TestCase):
    """2026-12-16: 하루 발생을 LOT(약 10분) 하나에 들어가게 5~6건씩 묶고, 묶음마다 한 알람은 2~3번"""
    def _plan(self):
        wants = {("P", f"M{600 + i}"): 3 for i in range(8)}          # 반복용 8개 x 3
        wants.update({("P", f"M{700 + i}"): 1 for i in range(24)})  # 1번씩 24개 → 합계 48
        return wants

    def test_groups_sizes_and_repeats(self):
        wants = self._plan()
        g = ap.burst_groups("F|2026-12-17|0", wants)
        self.assertEqual(sum(len(x) for x in g), 48)
        self.assertTrue(all(5 <= len(x) <= 7 for x in g), [len(x) for x in g])
        self.assertTrue(all(x.count(x[0]) >= 2 for x in g))        # 묶음마다 반복 알람
        self.assertEqual(g, ap.burst_groups("F|2026-12-17|0", wants))

    def test_every_lot_slot_gets_a_burst(self):
        """배치로 3시간 칸 8개 / 메시 4시간 칸 6개 — 칸마다 묶음 하나, 모두 칸 안쪽(LOT 안), 같은 알람 3분 이상"""
        for fac, n_slot in (("BATCH-01", 8), ("MESH-01", 6)):
            plan = [_row("P", f"M{600 + i}", 3) for i in range(n_slot)] + [_row("P", f"M{700 + i}", 1) for i in range(30)]
            _, ins = ap.plan_runs_diff(fac, "2026-12-17", plan, [], datetime(2026, 12, 16, 12, 0))
            self.assertEqual(len(ins), n_slot * 3 + 30)
            L = ap.LOT_MIN[fac]
            day0 = datetime(2026, 12, 17)
            by_slot = {}
            for r in ins:
                m = (r["on_at"] - day0).total_seconds() / 60
                k = int(m // L)
                self.assertGreaterEqual(m - k * L, ap.LOT_HEAD_MIN)          # LOT 시작(칸+2~18분) 뒤
                self.assertLessEqual(m - k * L, L - ap.LOT_TAIL_MIN)
                by_slot.setdefault(k, []).append(r["device"])
            self.assertEqual(sorted(by_slot), list(range(n_slot)))          # 모든 칸(LOT)에 알람
            self.assertTrue(all(max(v.count(x) for x in v) >= 2 for v in by_slot.values()))   # 칸마다 반복 알람
            by = {}
            for r in ins:
                by.setdefault(r["device"], []).append(r["on_at"])
            for ts in by.values():
                ts.sort()
                self.assertTrue(all((y - x).total_seconds() >= 180 for x, y in zip(ts, ts[1:])))


class RulesTest(unittest.TestCase):
    def test_day_limit_50(self):
        ok = [{"plcCode": "P", "device": f"M{600 + i}", "occurCount": 5} for i in range(10)]
        self.assertEqual(sum(r["occur_count"] for r in ap.normalize_day_items(ok)), 50)
        with self.assertRaises(ValueError):
            ap.normalize_day_items(ok + [{"plcCode": "P", "device": "M700", "occurCount": 1}])

    def test_day_items_validation_and_duration(self):
        with self.assertRaises(ValueError):
            ap.normalize_day_items([{"plcCode": "P", "device": "M601"}, {"plcCode": "P", "device": "m601"}])
        with self.assertRaises(ValueError):
            ap.normalize_day_items([{"plcCode": "P", "device": "M601", "occurCount": 0}])
        rows = ap.normalize_day_items([
            {"plcCode": "P", "device": "m601", "occurCount": 2},
            {"plcCode": "P", "device": "M602", "durationMin": None},
            {"plcCode": "P", "device": "M603", "durationMin": "0"},
            {"plcCode": "", "device": ""},
        ], default_duration=2)
        self.assertEqual([r["device"] for r in rows], ["M601", "M602", "M603"])
        self.assertEqual([r["duration_min"] for r in rows], [2, None, 0])

    def test_policy_critical_forces_one(self):
        rows = ap.normalize_policy_items([{"plcCode": "P", "device": "M601", "priority": "CRITICAL", "notifyCount": 5},
                                          {"plcCode": "P", "device": "M602", "priority": "NORMAL", "notifyCount": "3"}])
        self.assertEqual([r["notify_count"] for r in rows], [1, 3])
        with self.assertRaises(ValueError):
            ap.normalize_policy_items([{"plcCode": "P", "device": "M601", "priority": "HIGH"}])

    def test_range_and_copy_dates(self):
        d = ap.dates_in_range("2026-12-01", "2026-12-05", exclude="2026-12-03")
        self.assertEqual([x.day for x in d], [1, 2, 4, 5])
        with self.assertRaises(ValueError):
            ap.dates_in_range("2026-12-05", "2026-12-01")
        with self.assertRaises(ValueError):
            ap.dates_in_range("2026-01-01", "2027-12-31")
        self.assertEqual(ap.month_bounds("2026-12"), (date(2026, 12, 1), date(2027, 1, 1)))

    def test_off_reason(self):
        on = datetime(2026, 12, 3, 10, 0)
        run = {"on_at": on}
        self.assertIsNone(ap.off_reason(run, 2, on + timedelta(minutes=1)))
        self.assertTrue(ap.off_reason(run, 2, on + timedelta(minutes=2)))
        self.assertIsNone(ap.off_reason(run, 0, on + timedelta(hours=5)))          # 0분 = 끄지 않음
        self.assertTrue(ap.off_reason(run, 0, on + timedelta(days=1)))             # 날짜가 바뀌면 기록만 끝
        self.assertIsNone(ap.off_reason(run, None, on + timedelta(minutes=30)))
        self.assertEqual(ap.off_reason(run, None, on + timedelta(minutes=5), acked=True), "조치완료")
        self.assertTrue(ap.off_reason(run, None, on + timedelta(minutes=60)))


if __name__ == "__main__":
    unittest.main()
