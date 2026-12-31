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
        self.assertEqual(items[0]["section"], "normal")

    def test_fault_section(self):
        """2026-12-31 [이상신호] 칸 — 정상 칸에서 빼던 알람 태그·"ON이면 이상" 신호(입력 X 제외)"""
        collected = {"X10": {"storeMode": "ALARM"}, "Y20": {}, "M200": {"storeMode": "ALARM", "name": "FAN TRIP"},
                     "M300": {}, "D100": {}}
        table = {"M300": {"meaning": pa.sm.FAULT, "comment": "모터 이상"}}
        self.assertEqual(pa.on_io_fault_targets(table, collected), ["M200", "M300"])
        # 확인 필요인 자동 판정은 이상 칸이 아니라 정상 칸
        unsure = {"M300": {"meaning": pa.sm.FAULT, "check": True, "comment": "PLC RUN"}}
        self.assertEqual(pa.on_io_fault_targets(unsure, collected), ["M200"])
        self.assertIn("M300", pa.on_io_targets(unsure, collected))
        items = pa._on_items({"plc_code": "P1"}, ["M200", "M300"], table, collected, {}, "fault")
        self.assertEqual([(i["device"], i["comment"], i["section"], i["status"]["mark"]) for i in items],
                         [("M200", "FAN TRIP", "fault", "이상"), ("M300", "모터 이상", "fault", "이상")])


class OnIoSectionFlowTest(unittest.TestCase):
    """2026-12-31 PLC 입출력 첫 목록 전체 흐름 — 이상신호 칸(알람·ON이면 이상) 먼저, 의미가 정상·판정 안 함이면 정상 칸"""

    def test_sections(self):
        import asyncio
        from unittest import mock
        tags = [{"address": "Y20", "dataType": "BOOL"}, {"address": "Y21", "dataType": "BOOL", "storeMode": "ALARM", "name": "ALARM HORN"},
                {"address": "Y22", "dataType": "BOOL"}, {"address": "M5", "dataType": "BOOL"}, {"address": "M9", "dataType": "BOOL"}]
        table = {"Y20": {"comment": "컨베어 ON", "meaning": sm.NORMAL}, "Y21": {"comment": "ALARM HORN", "meaning": sm.FAULT},
                 "Y22": {"comment": "PLC RUN", "meaning": sm.NORMAL}, "M5": {"comment": "운전중"},
                 "M9": {"comment": "ALARM RESET", "meaning": sm.NONE}}

        class C:
            async def find_plc(self, code):
                return {"equipId": 1}

            async def values(self, equip, addrs):
                return {"values": {a: {"value": 1, "quality": 0, "ts": 1} for a in addrs}}

        async def table_for(pid):
            return table

        async def tags_of(client, equip):
            return tags
        with mock.patch.object(pa.sm, "table_for", table_for), \
             mock.patch("app.core.bigdata_status._tags", tags_of), \
             mock.patch.object(pa, "alarm_program_devices", lambda pid: {"Y22"}), \
             mock.patch.object(pa, "output_counts", lambda pid, devs: {}):
            r = asyncio.run(pa.active_faults_for_plc({"id": 1, "plc_code": "P1", "value_source": "BIGDATA"}, client=C(), kind="on_io"))
        got = [(i["device"], i["section"]) for i in r["items"]]
        self.assertEqual(got[0], ("Y21", "fault"))                                  # 알람 태그 → 이상 칸 맨 위
        self.assertEqual(dict(got), {"Y21": "fault", "Y20": "normal", "Y22": "normal", "M5": "normal", "M9": "normal"})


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
