"""plc_problem_history 순수 함수 테스트 — 수집기 없이 점 목록으로 판정"""
import asyncio
import unittest

from app.core import plc_problem_history as ph

H = 3600


def sig(device, need, blocked=False, via=None, comment=None):
    return {"device": device, "comment": comment, "need": need, "blocked": blocked, "via": via, "target": False}


TARGET = {"device": "Y40", "comment": "모터", "need": None, "blocked": False, "via": None, "target": True}


class BitPointTest(unittest.TestCase):
    def test_alarm_events(self):
        pts = ph.bit_points([(10, 1), (20, 2), (5, 3)], "ALARM")
        self.assertEqual(pts, [(5.0, True), (10.0, True), (20.0, False)])

    def test_on_change_and_state_at(self):
        pts = ph.bit_points([(10, 1.0), (20, 0.0)], "ON_CHANGE")
        self.assertIsNone(ph.state_at([], 5))
        self.assertEqual(ph.state_at(pts, 5), False)     # 첫 점 이전 = 첫 점의 반대
        self.assertEqual(ph.state_at(pts, 15), True)
        self.assertEqual(ph.state_at(pts, 20), False)

    def test_since(self):
        pts = [(10, True), (20, False), (30, True)]
        self.assertEqual(ph.since(pts, True, 100), 30)
        self.assertIsNone(ph.since(pts, False, 100))
        self.assertEqual(ph.since([], True, 100), "before")


class AnalyzeTest(unittest.TestCase):
    def setUp(self):
        self.now = 100 * H
        # Y40: 과거 OFF 구간 두 번(10~11h, 50~52h), 지금 OFF(90h~)
        self.y40 = [(0, True), (10 * H, False), (11 * H, True), (50 * H, False), (52 * H, True), (90 * H, False)]
        # X20: 지금 막는 신호(필요 ON, 지금 OFF). 10h 구간에도 OFF, 50h 구간엔 ON
        self.x20 = [(0, True), (10 * H - 60, False), (11 * H, True), (90 * H - 120, False)]
        # X31: 50h 구간에서만 필요값(OFF)과 다름
        self.x31 = [(0, False), (50 * H - 30, True), (52 * H, False)]
        self.signals = [TARGET, sig("X20", "on", blocked=True), sig("X31", "off")]
        self.values = {"X20": {"ok": True, "on": False}, "X31": {"ok": True, "on": False}}

    def test_problem_signals(self):
        p = ph.problem_signals(False, self.signals, self.values)
        self.assertEqual([x["device"] for x in p], ["X20"])
        self.assertEqual(p[0]["bad"], False)
        # 대상 ON 이면 켜 두고 있는 직접 조건
        p = ph.problem_signals(True, self.signals, self.values)
        self.assertEqual([x["device"] for x in p], ["X31"])

    def test_since_and_same_signal_episodes(self):
        series = {"Y40": self.y40, "X20": self.x20, "X31": self.x31}
        problems = ph.problem_signals(False, self.signals, self.values)
        a = ph.analyze("Y40", False, self.signals, problems, series, self.now)
        self.assertEqual(a["targetSince"], 90 * H)
        self.assertEqual(a["problemSince"][0]["since"], 90 * H - 120)
        # 50h 구간은 X20 이 ON 이라 같은 문제 아님 → 10h 구간 한 건
        self.assertEqual(a["count"], 1)
        e = a["episodes"][0]
        self.assertEqual((e["start"], e["end"]), (10 * H, 11 * H))
        self.assertEqual(e["signals"][0]["device"], "X20")
        self.assertEqual(e["signals"][0]["changedBefore"], 60)

        text = ph.render({"device": "Y40", "comment": "모터", "value": False}, a, self.now)
        self.assertIn("[이력", text)
        self.assertIn("10시간 0분째", text)
        self.assertIn("1회", text)
        self.assertIn("X20", text)

    def test_not_collected_target(self):
        problems = ph.problem_signals(False, self.signals, self.values)
        a = ph.analyze("Y40", False, self.signals, problems, {"X20": self.x20}, self.now)
        self.assertFalse(a["targetCollected"])
        self.assertEqual(a["episodes"], [])
        text = ph.render({"device": "Y40", "value": False}, a, self.now)
        self.assertIn("이력을 모으지 않는", text)
        self.assertIn("막고 있는 신호", text)

    def test_no_episode_message(self):
        series = {"Y40": [(90 * H, False)], "X20": self.x20}
        problems = ph.problem_signals(False, self.signals, self.values)
        a = ph.analyze("Y40", False, self.signals, problems, series, self.now)
        text = ph.render({"device": "Y40", "value": False}, a, self.now)
        self.assertIn("같은 상태가 된 적은 없습니다", text)


class FallbackTest(unittest.TestCase):
    def test_no_blocked_flag_uses_mismatched(self):
        signals = [TARGET, sig("X32", "off"), sig("SM400", "on")]
        values = {"X32": {"ok": True, "on": True}, "SM400": {"ok": True, "on": True}}
        self.assertEqual([p["device"] for p in ph.problem_signals(False, signals, values)], ["X32"])

    def test_target_state(self):
        self.assertIs(ph.target_state({"device": "M1", "value": 0}, {}), False)
        self.assertIs(ph.target_state({"device": "M1", "value": 0}, {"M1": {"ok": True, "on": True}}), True)
        self.assertIsNone(ph.target_state({"device": "D1", "value": 350}, {}))


class LookupTest(unittest.TestCase):
    def test_plc_not_in_collector(self):
        class C:
            async def find_plc(self, code):
                return None
        ph._cache.clear()
        r = asyncio.run(ph.safe_lookup("NOPE", {"device": "Y40", "value": False}, [], {}, client=C()))
        self.assertIsNone(r)

    def test_shrinks_window_on_point_limit(self):
        from app.core.bigdata_client import BigDataError
        calls = []

        class C:
            async def find_plc(self, code):
                return {"equipId": 1}

            async def tags(self, equip, addresses=None):
                return [{"address": "Y40", "dataType": "BOOL", "storeMode": "ON_CHANGE"}]

            async def history(self, equip, addrs, frm, to):
                calls.append(frm)
                if frm == "-30d":
                    raise BigDataError("bad_request", "more than 100000 points")
                return {"series": {"Y40": {"points": [(1000.0, 0.0)]}}}
        ph._cache.clear()
        r = asyncio.run(ph.safe_lookup("P", {"device": "Y40", "value": False}, [TARGET], {}, client=C(), now=1000 + 120))
        self.assertEqual(calls, ["-30d", "-7d"])
        self.assertIn("2분째", r)


if __name__ == "__main__":
    unittest.main()
