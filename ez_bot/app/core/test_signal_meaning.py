"""signal_meaning — 신호 "ON일 때 의미" 판정·상태 (python -m unittest app.core.test_signal_meaning)"""
import asyncio
import unittest
from unittest import mock

from app.core import signal_meaning as sm


class CommentTest(unittest.TestCase):
    def test_fault_words(self):
        for c in ("FAN MOTOR TRIP", "#1 교반기 모터 이상", "EOCR 동작", "쿨링펌프 과부하", "ALM-01"):
            self.assertEqual(sm.from_comment(c)[0], sm.FAULT, c)

    def test_normal_words(self):
        for c in ("FAN MOTOR ON", "#1 교반기 RUN", "컨베이어 운전"):
            self.assertEqual(sm.from_comment(c)[0], sm.NORMAL, c)

    def test_operator_and_ambiguous_are_none(self):
        for c in ("운전 PB", "알람 RESET", "모드 셀렉터", "브레이크 해제", "컨베이어 인터록", "LINE STOP"):
            self.assertEqual(sm.from_comment(c)[0], sm.NONE, c)

    def test_english_word_boundary(self):
        # ONE·MONITOR 안의 ON 은 낱말이 아니다
        self.assertIsNone(sm.from_comment("MONITOR")[0])

    def test_bit_device_only(self):
        self.assertTrue(sm.is_bit_device("M100"))
        self.assertTrue(sm.is_bit_device("Y0F3"))
        self.assertFalse(sm.is_bit_device("D100"))


class JudgeTest(unittest.TestCase):
    def test_priority(self):
        j = sm.judge("M1", "모터 운전", admin=sm.FAULT, alarm_tag=True)
        self.assertEqual((j["meaning"], j["source"]), (sm.FAULT, "ADMIN"))
        j = sm.judge("M1", "모터 운전", alarm_tag=True)
        self.assertEqual((j["meaning"], j["source"]), (sm.FAULT, "ALARM_TAG"))
        j = sm.judge("M1", "모터 운전")
        self.assertEqual((j["meaning"], j["source"], j["check"]), (sm.NORMAL, "COMMENT", False))

    def test_conflict_with_ladder_needs_check(self):
        j = sm.judge("M1", "모터 운전", usage={"nc": 2, "no": 0})
        self.assertTrue(j["check"])

    def test_aux_word_needs_check(self):
        j = sm.judge("M190", "장입이상체크시작")
        self.assertEqual(j["meaning"], sm.FAULT)
        self.assertTrue(j["check"])

    def test_ladder_only_is_suggestion(self):
        j = sm.judge("M5", "", usage={"nc": 3, "no": 0})
        self.assertEqual((j["meaning"], j["source"], j["check"]), (sm.FAULT, "LADDER", True))
        self.assertIsNone(sm.judge("M5", "", usage={"nc": 1, "no": 1})["meaning"])


class StatusTest(unittest.TestCase):
    def _mi(self, meaning, check=False, source="COMMENT"):
        return {"meaning": meaning, "check": check, "source": source}

    def test_levels(self):
        on, off = {"ok": True, "on": True}, {"ok": True, "on": False}
        self.assertEqual(sm.status_of(self._mi(sm.FAULT), on)["level"], "fault")
        self.assertEqual(sm.status_of(self._mi(sm.FAULT), off)["level"], "ok")
        self.assertEqual(sm.status_of(self._mi(sm.NORMAL), on)["level"], "run")
        self.assertEqual(sm.status_of(self._mi(sm.NORMAL), off)["level"], "off")
        self.assertEqual(sm.status_of(self._mi(sm.NONE), on)["level"], "unknown")
        self.assertEqual(sm.status_of(self._mi(sm.FAULT), {"ok": False})["level"], "unknown")

    def test_check_not_used_unless_admin(self):
        on = {"ok": True, "on": True}
        self.assertEqual(sm.status_of(self._mi(sm.FAULT, check=True), on)["level"], "unknown")
        self.assertEqual(sm.status_of(self._mi(sm.FAULT, check=True, source="ADMIN"), on)["level"], "fault")

    def test_attach_status_orders_fault_first(self):
        table = {"M1": self._mi(sm.NORMAL), "M2": self._mi(sm.FAULT)}

        class R:
            body = {"values": {"M1": {"ok": True, "on": True}, "M2": {"ok": True, "on": True}}}

        async def read(code, devs):
            return R()

        async def table_for(pid, force=False):
            return table

        items = [{"plcCode": "P", "device": "M1"}, {"plcCode": "P", "device": "M2"}]
        with mock.patch.object(sm, "_plc_row", return_value={"id": 1}), mock.patch.object(sm, "table_for", table_for):
            out = asyncio.run(sm.attach_status(items, read=read))
        self.assertEqual([i["device"] for i in out], ["M2", "M1"])
        self.assertEqual(out[0]["status"]["mark"], "이상")
        self.assertEqual(sm.status_summary(out), "이상 1 · 동작 중 1")


class SaveTest(unittest.TestCase):
    def test_save_filters_and_invalidates(self):
        calls = []
        sm._table_cache[3] = ({}, 0)
        n = sm.save_admin(3, [{"device": "m1", "meaning": "FAULT"}, {"device": "D100", "meaning": "FAULT"},
                              {"device": "M2", "meaning": "BAD"}, {"device": "M3", "meaning": None}],
                          "bot", execute=lambda sql, p: calls.append((sql, p)) or 1)
        self.assertEqual(n, 2)
        self.assertEqual(calls[0][1]["d"], "M1")
        self.assertIn("NULL", calls[1][0])
        self.assertNotIn(3, sm._table_cache)


if __name__ == "__main__":
    unittest.main()
