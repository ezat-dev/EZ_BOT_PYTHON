"""alarm_forecast — 알람 예상 ① 반복 패턴 (python -m unittest app.core.test_alarm_forecast)"""
import unittest

from app.core import alarm_forecast as af

H = 3600


def bit_series(onset_times, on_min=5, start=0):
    """발생 시각마다 on_min 분 켜졌다 꺼지는 비트 이력"""
    pts = [(start, 0)]
    for t in onset_times:
        pts += [(t, 1), (t + on_min * 60, 0)]
    return pts


class OnsetsTest(unittest.TestCase):
    def test_bits(self):
        times, on = af.onsets(bit_series([100, 500]))
        self.assertEqual((times, on), ([100, 500], False))

    def test_alarm_events(self):
        times, on = af.onsets([(10, 3), (20, 2), (30, 1), (40, 2), (50, 1)], "ALARM")
        self.assertEqual((times, on), ([30, 50], True))


class ForecastTest(unittest.TestCase):
    def test_repeat_every_hour_due_soon(self):
        now = 10 * H
        pts = bit_series([now - 4 * H, now - 3 * H, now - 2 * H, now - 1 * H + 600])   # 마지막 발생 50분 전
        f = af.forecast_one(pts, now)
        self.assertIsNotNone(f)
        self.assertEqual(f["count"], 4)
        self.assertGreater(f["etaMin"], 0)
        self.assertIn("안에 다시 날 가능성", af.forecast_text(f))

    def test_currently_on_is_not_forecast(self):
        now = 10 * H
        pts = bit_series([now - 3 * H, now - 2 * H, now - 1 * H]) + [(now - 60, 1)]
        self.assertIsNone(af.forecast_one(pts, now))

    def test_chattering_ignored(self):
        now = 10 * H
        pts = bit_series([now - 300 * i for i in range(1, 8)][::-1], on_min=1)    # 5분마다 — 채터링
        self.assertIsNone(af.forecast_one(pts, now))

    def test_too_few(self):
        now = 10 * H
        self.assertIsNone(af.forecast_one(bit_series([now - 2 * H, now - H]), now))

    def test_overdue_text(self):
        self.assertIn("지났습니다", af.forecast_text({"etaMin": -8, "count": 3, "medianIntervalMin": 60, "sinceLastMin": 68}))


class HistorySafeTest(unittest.TestCase):
    def test_split_when_too_many_points(self):
        import asyncio
        from app.core.bigdata_client import BigDataError
        calls = []

        class C:
            async def history(self, equip, addrs, frm, to):
                calls.append(list(addrs))
                if len(addrs) > 2 or "BIG" in addrs:
                    raise BigDataError("bad_request", "more than 100000 points: shorten the range")
                return {"series": {a: {"points": []} for a in addrs}}

        out = asyncio.run(af.history_safe(C(), 1, ["M1", "M2", "M3", "M4", "BIG"]))
        self.assertEqual(sorted(out), ["M1", "M2", "M3", "M4"])      # 혼자서도 넘치는 BIG 은 뺀다


if __name__ == "__main__":
    unittest.main()
