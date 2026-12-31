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
        d = ph.structure({"device": "Y40", "comment": "모터", "value": False}, a, self.now)
        self.assertEqual(d["target"]["state"], "OFF")
        self.assertEqual(d["target"]["duration"], "10시간 0분")
        self.assertEqual(d["count"], 1)
        self.assertEqual(d["episodes"][0]["signals"][0]["before"], "1분 전 바뀜")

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


class NoBlockerNoteTest(unittest.TestCase):
    def test_no_blocker_message(self):
        a = ph.analyze("Y40", False, [TARGET], [], {"Y40": [(10.0, False)]}, 100.0)
        d = ph.structure({"device": "Y40", "value": False}, a, 100.0)
        self.assertIn("막고 있는 신호가 없어", d["note"])
        self.assertIn("막고 있는 신호가 없어", ph.render({"device": "Y40", "value": False}, a, 100.0))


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
        self.assertIn("2분째", r["text"])
        self.assertEqual(r["data"]["target"]["duration"], "2분")


class TimelineTest(unittest.TestCase):
    """2026-12-22 시간 막대 — 같은 상태 구간 전부, 같은 신호로 막힌 구간 표시, 화면 위치(%)"""

    def test_spans_and_view(self):
        from app.core.plc_problem_history import timeline_spans, timeline_view
        now = 1_000_000.0
        frm = now - 30 * 86400
        # 대상: 처음 ON(→ 그 전은 OFF), 이후 OFF 구간 2개, 지금 OFF
        pts = [(frm + 100, True), (frm + 1000, False), (frm + 2000, True), (now - 500, False)]
        tl = timeline_spans(pts, False, now, "-30d")
        spans = tl["spans"]
        self.assertEqual(len(spans), 3)
        self.assertTrue(spans[0]["before"])
        self.assertEqual((spans[1]["start"], spans[1]["end"]), (frm + 1000, frm + 2000))
        self.assertTrue(spans[-1]["current"])
        spans[1]["match"] = True
        v = timeline_view(tl, False)
        self.assertEqual(len(v["spans"]), 3)
        self.assertTrue(v["spans"][1]["match"])
        self.assertIn("같은 신호로 막힘", v["spans"][1]["tip"])
        self.assertTrue(all(0 <= s["left"] <= 100 for s in v["spans"]))
        self.assertTrue(v["ticks"])
        self.assertIsNone(timeline_view(None, False))


class CompareHistoryTest(unittest.TestCase):
    """2026-12-31 워드 비교 조건도 이력에 — 비교 하나 = 성립/불성립 신호 하나"""

    CMP = {"type": "COMPARE", "device": "D102", "compareOp": "<=", "constValue": "D112", "comment": "현재", "constComment": "상한"}
    RES = {"device": "M10", "comment": "운전", "value": 0, "outputs": [
        {"control_type": "OUT", "tree": {"type": "AND", "children": [CMP, {"type": "CONTACT", "device": "X1"}]},
         "result": False, "blockers": [{"kind": "compare", "node": CMP}]}]}

    def test_compare_signals_and_points(self):
        values = {"D102": {"ok": True, "value": 50}, "D112": {"ok": True, "value": 40}}
        sigs, now = ph.compare_signals(self.RES, values)
        self.assertEqual(len(sigs), 1)
        k = sigs[0]["device"]
        self.assertEqual((sigs[0]["need"], sigs[0]["blocked"], now[k]["on"]), ("on", True, False))
        self.assertEqual(sigs[0]["comment"], "D102(현재) <= D112(상한)")
        pts = ph.compare_points(sigs[0]["cmp"], {"D102": [(10.0, 30.0), (30.0, 50.0)], "D112": [(20.0, 40.0)]})
        self.assertEqual(pts, [(20.0, True), (30.0, False)])                     # 양쪽 값을 다 안 뒤부터, 바뀐 때만
        self.assertIsNone(ph.compare_points(sigs[0]["cmp"], {"D102": [(10.0, 1.0)]}))   # 한쪽을 수집 안 하면 비교 안 함
        c = dict(sigs[0]["cmp"], b="K45")
        self.assertEqual(ph.compare_points(c, {"D102": [(10.0, 30.0), (30.0, 50.0)]}), [(10.0, True), (30.0, False)])
        # 값을 못 읽으면 신호로 만들지 않는다
        self.assertEqual(ph.compare_signals(self.RES, {"D102": {"ok": True, "value": 50}})[0], [])

    def test_lookup_includes_compare(self):
        class C:
            async def find_plc(self, code):
                return {"equipId": 1}

            async def tags(self, equip, addresses=None):
                return [{"address": "M10", "dataType": "BOOL", "storeMode": "ON_CHANGE"},
                        {"address": "D102", "dataType": "WORD"}, {"address": "D112", "dataType": "WORD"}]

            async def history(self, equip, addrs, frm, to, every=None):
                s = {"M10": [(100.0, 1.0), (200.0, 0.0), (300.0, 1.0), (400.0, 0.0)],
                     "D102": [(50.0, 30.0), (190.0, 50.0), (290.0, 30.0), (390.0, 50.0)], "D112": [(50.0, 40.0)]}
                return {"series": {a: {"points": s[a]} for a in addrs if a in s}}
        ph._cache.clear()
        values = {"M10": {"ok": True, "on": False}, "D102": {"ok": True, "value": 50}, "D112": {"ok": True, "value": 40}}
        r = asyncio.run(ph.safe_lookup("P", self.RES, [{"device": "M10", "target": True}], values, client=C(), now=460))
        d = r["data"]
        self.assertEqual(d["problems"][0]["label"], "D102(현재) <= D112(상한)")
        self.assertEqual(d["problems"][0]["state"], "불성립")
        self.assertEqual(d["count"], 1)                                          # 200~300 OFF 때도 같은 비교로 막힘
        self.assertEqual(d["episodes"][0]["signals"][0]["state"], "불성립")
        self.assertIn("D102(현재) <= D112(상한) 불성립", r["text"])

    def test_word_fetch_failure_keeps_bit_history(self):
        from app.core.bigdata_client import BigDataError
        everies = []

        class C:
            async def find_plc(self, code):
                return {"equipId": 1}

            async def tags(self, equip, addresses=None):
                return [{"address": "M10", "dataType": "BOOL", "storeMode": "ON_CHANGE"},
                        {"address": "D102", "dataType": "INT16"}, {"address": "D112", "dataType": "INT16"}]

            async def history(self, equip, addrs, frm, to, every=None):
                if every:
                    everies.append((frm, every))
                    raise BigDataError("bad_request", "more than 100000 points")
                return {"series": {"M10": {"points": [(100.0, 0.0)]}}}
        ph._cache.clear()
        values = {"M10": {"ok": True, "on": False}, "D102": {"ok": True, "value": 50}, "D112": {"ok": True, "value": 40}}
        r = asyncio.run(ph.safe_lookup("P", self.RES, [{"device": "M10", "target": True}], values, client=C(), now=220))
        self.assertEqual(everies, [("-30d", "5m")])                              # 워드는 묶음 간격으로 따로
        self.assertEqual(r["data"]["target"]["duration"], "2분")                 # 비트 이력은 그대로
        self.assertFalse(r["data"]["compared"])


class CollectorAddressTest(unittest.TestCase):
    """2026-12-31 이력 조회도 값 읽기와 같은 수집기 주소로 — X0BD → XBD, T49 → TS49(접점)·TN49(값)"""

    def test_mapping(self):
        self.assertEqual([ph.collector_address(x) for x in ("X0BD", "T49", "C190", "D0102", "M101", "K4M600")],
                         ["XBD", "TS49", "CS190", "D102", "M101", None])
        self.assertEqual(ph.collector_address("T49", word=True), "TN49")

    def test_lookup_uses_collector_names(self):
        asked = []

        class C:
            async def find_plc(self, code):
                return {"equipId": 1}

            async def tags(self, equip, addresses=None):
                asked.extend(addresses)
                return [{"address": "Y40", "dataType": "BOOL", "storeMode": "ON_CHANGE"},
                        {"address": "XBD", "dataType": "BOOL", "storeMode": "ON_CHANGE"},
                        {"address": "TS49", "dataType": "BOOL", "storeMode": "ON_CHANGE"}]

            async def history(self, equip, addrs, frm, to, every=None):
                s = {"Y40": [(100.0, 0.0)], "XBD": [(90.0, 1.0)], "TS49": [(95.0, 0.0)]}
                return {"series": {a: {"points": s[a]} for a in addrs if a in s}}
        sigs = [{"device": "Y40", "target": True},
                {"device": "X0BD", "comment": "인버터 이상", "need": "off", "blocked": True, "via": None},
                {"device": "T49", "comment": None, "need": "on", "blocked": True, "via": None}]
        values = {"Y40": {"ok": True, "on": False}, "X0BD": {"ok": True, "on": True}, "T49": {"ok": True, "on": False}}
        ph._cache.clear()
        r = asyncio.run(ph.safe_lookup("P", {"device": "Y40", "value": 0, "outputs": []}, sigs, values, client=C(), now=220))
        self.assertIn("XBD", asked)
        self.assertIn("TS49", asked)
        self.assertEqual(sorted(p["label"].split("(")[0].split(" ")[0] for p in r["data"]["problems"]), ["T49", "X0BD"])


if __name__ == "__main__":
    unittest.main()
