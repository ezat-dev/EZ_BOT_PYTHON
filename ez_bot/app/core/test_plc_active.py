"""plc_active — 지금 발생 중인 이상·간단 요약 (python -m unittest app.core.test_plc_active)"""
import unittest

from app.core import plc_active as pa
from app.core import signal_meaning as sm

OK = {"ts": 1, "quality": 0}


class IsOnTest(unittest.TestCase):
    def test_bits(self):
        self.assertTrue(pa.is_on({**OK, "value": 1}))
        self.assertFalse(pa.is_on({**OK, "value": 0}))
        self.assertIsNone(pa.is_on(None))
        self.assertIsNone(pa.is_on({"ts": 1, "quality": 3, "value": 1}))

    def test_alarm_event_codes(self):
        self.assertTrue(pa.is_on({**OK, "value": 1}, "ALARM"))
        self.assertTrue(pa.is_on({**OK, "value": 3}, "ALARM"))
        self.assertFalse(pa.is_on({**OK, "value": 2}, "ALARM"))     # 2 = 해제


class SinceTest(unittest.TestCase):
    def test_bit_last_rise(self):
        self.assertEqual(pa.on_since([(10, 0), (20, 1), (30, 0), (40, 1), (50, 1)]), 40)

    def test_bit_on_all_window(self):
        self.assertIsNone(pa.on_since([(10, 1), (20, 1)]))

    def test_alarm_events(self):
        self.assertEqual(pa.on_since([(10, 1), (20, 2), (30, 1)], "ALARM"), 30)
        self.assertIsNone(pa.on_since([(10, 3)], "ALARM"))          # 시작 때 이미 켜짐 — 발생 시각 모름

    def test_ago(self):
        self.assertEqual(pa.ago_text(None), "24시간 넘게 ON")
        self.assertEqual(pa.ago_text(1000 - 300, now=1000), "5분 전부터")
        self.assertEqual(pa.ago_text(1000 - 7500, now=1000), "2시간 5분 전부터")


class BriefTest(unittest.TestCase):
    def test_fault_on_with_blocks(self):
        t = pa.brief_text({"label": "B0E0(FAN TRIP)", "meaning": sm.FAULT, "on": True, "since": None,
                           "blocks": [{"label": "Y40(FAN)"}]})
        self.assertIn("[이상 발생 중]", t)
        self.assertIn("ON되면 멈추는 출력: Y40(FAN)", t)

    def test_none_meaning_empty(self):
        self.assertEqual(pa.brief_text({"label": "X", "meaning": sm.NONE, "on": True}), "")

    def test_buzzer_off_is_operator(self):
        self.assertEqual(sm.from_comment("이상부져 OFF")[0], sm.NONE)
        self.assertEqual(sm.from_comment("혼정지후소입조  오일레벨이상")[0], sm.FAULT)



class OnIoTargetsTest(unittest.TestCase):
    """PLC 입출력 첫 목록 — 켜진 출력·비트 중 알람이 아닌 것 (2026-12-08)"""

    def test_picks_outputs_and_bits_only(self):
        collected = {"X10": {}, "Y20": {}, "M100": {}, "M200": {"storeMode": "ALARM"}, "M300": {}, "D100": {}}
        table = {"M300": {"meaning": pa.sm.FAULT, "comment": "모터 이상"}, "Y20": {"meaning": pa.sm.NORMAL}}
        self.assertEqual(pa.on_io_targets(table, collected), ["M100", "Y20"])

    def test_items_skip_uncommented_and_sort_outputs_first(self):
        plc = {"plc_code": "P1", "plc_name": "메인"}
        table = {"Y2": {"comment": "컨베어 ON", "meaning": pa.sm.NORMAL}, "M5": {"comment": "운전중"}, "M6": {}}
        collected = {"Y2": {}, "M5": {}, "M6": {}}
        items = pa._on_items(plc, ["M5", "M6", "Y2"], table, collected, {"Y2": 1})
        self.assertEqual([i["device"] for i in items], ["Y2", "M5"])
        self.assertEqual(items[0]["kindText"], "출력")
        self.assertEqual(items[1]["kindText"], "비트")
        self.assertTrue(items[0]["hasLadder"])


class AlarmFilterTest(unittest.TestCase):
    """2026-12-16 PLC 입출력 첫 목록에서 알람 빼기 — 래더 ALARM 프로그램 + 이름"""
    def test_alarm_names(self):
        for c in ("ALARM   RESET", "경보정지GOT PB", "대차운전 오버런(?) HS", "진공펌프OIL 교환HS", "UC24 CH-1 ERROR RESET"):
            self.assertTrue(pa.is_alarm_name(c), c)
        for c in ("PATTERN READ    FINISH  TL", "T-F'CE BLOWER ON TB", "OT extDRCURTAIN FLAME   ON LED", None, ""):
            self.assertFalse(pa.is_alarm_name(c), c)

    def test_alarm_program_devices(self):
        seen = {}

        def q(sql, params):
            seen["sql"], seen["p"] = sql, params
            return [{"device": "b829"}, {"device": "Y10C"}]
        self.assertEqual(pa.alarm_program_devices(7, query=q), {"B829", "Y10C"})
        self.assertIn("LIKE '%ALARM%'", seen["sql"])
        self.assertEqual(seen["p"], {"p": 7})


if __name__ == "__main__":
    unittest.main()
