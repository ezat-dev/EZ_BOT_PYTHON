"""
alarm_series 단위 테스트 — 수집기 이벤트 변환·추세 요약·정의표 한 행 평가(가짜 수집기)
실행: python -m unittest app.core.test_alarm_series
"""
import asyncio
import unittest

from app.core import alarm_series as s
from app.core.bigdata_client import BigDataError


class FakeClient:
    def __init__(self, series=None, fail=False):
        self.series = series or {}
        self.fail = fail
        self.calls = []

    async def find_plc(self, code):
        return {"equipId": 7, "code": code}

    async def history(self, equip, addresses, frm, to="now", every=None):
        self.calls.append((equip, tuple(addresses), frm, every))
        if self.fail:
            raise BigDataError("unreachable", "x")
        return {"from": 0, "to": 0, "series": {a.upper(): {"name": a, "points": self.series.get(a.upper(), [])}
                                               for a in addresses}}


def run(c):
    return asyncio.run(c)


class EventTest(unittest.TestCase):
    def test_events_and_occurrences(self):
        pts = [(100, 3), (110, 2), (200, 1), (260, 2), (300, 1), (350, 1), (400, 2), (500, 1)]
        self.assertEqual(s.events_from_points(pts), [(100, 110), (200, 260), (300, 350), (350, 400), (500, None)])
        self.assertEqual(s.occur_times(pts), [200, 300, 350, 500])   # 3(시작 시 이미 켜짐)은 뺀다

    def test_summarize(self):
        r = s.summarize([(0, 10.0), (60, 11.0), (120, 12.0)])
        self.assertEqual((r["count"], r["min"], r["max"], r["last"]), (3, 10.0, 12.0, 12.0))
        self.assertAlmostEqual(r["slope_per_hour"], 60.0)
        self.assertEqual(s.summarize([]), {"count": 0})


class EvaluateRowTest(unittest.TestCase):
    def test_draft_rule_is_not_judged_and_reads_nothing(self):
        c = FakeClient()
        r = run(s.evaluate_rule_row({"id": 1, "status": "DRAFT", "rule_type": "UPPER", "plc_code": "P", "pv_tag": "D2"},
                                    now=1000, client=c))
        self.assertEqual(r["state"], "unknown")
        self.assertEqual(c.calls, [])

    def test_freq_rule_uses_alarm_tag_history(self):
        now = 10 * 3600
        pts = [(now - 3 * 3600 + i * 3600, 1) for i in range(3)]       # 1시간 간격 3회, 마지막 발생 1시간 전
        c = FakeClient({"M601": pts})
        rule = {"id": 2, "status": "CONFIRMED", "rule_type": "FREQ", "plc_code": "P", "alarm_tag": "m601",
                "freq_window_h": 24, "freq_threshold": 3}
        r = run(s.evaluate_rule_row(rule, now=now, client=c))
        self.assertEqual(r["state"], "watch")
        self.assertEqual(c.calls[0][1], ("m601",))

    def test_analog_rule_reads_pv_and_unreachable_is_unknown(self):
        now = 3600
        pv = [(now - 1800 + i * 60, 100 + i) for i in range(31)]        # 분당 +1
        rule = {"id": 3, "status": "CONFIRMED", "rule_type": "UPPER", "plc_code": "P", "pv_tag": "D2",
                "limit_value": 140}
        r = run(s.evaluate_rule_row(rule, now=now, client=FakeClient({"D2": pv})))
        self.assertEqual(r["state"], "warning")                       # 130 → 140 까지 약 10분
        r = run(s.evaluate_rule_row(rule, now=now, client=FakeClient(fail=True)))
        self.assertEqual(r["state"], "unknown")
        self.assertIn("시계열을 읽지 못했습니다", r["reasons"][0])


if __name__ == "__main__":
    unittest.main()
