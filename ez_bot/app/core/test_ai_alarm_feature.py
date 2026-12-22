"""추론모델관리 › 알람별 지표 주소 — 검증 규칙 (DB·수집기 없이)
   python -m unittest app.core.test_ai_alarm_feature"""
import unittest

from app.core import ai_alarm_feature as af

ALARMS = {"M618", "M620"}
TAGS = {"M618": {"dataType": "BOOL"}, "M620": {"dataType": "BOOL"}, "D100": {"dataType": "WORD"},
        "D102": {"dataType": "INT"}, "X10": {"dataType": "BOOL"}, "W1A": {}}


def run(items, alarm="M618"):
    return af.validate({"alarmTag": alarm, "items": items}, alarms=ALARMS, tags=TAGS)


def it(addr, m="MEAN", w="1H", **kw):
    return {"address": addr, "aggMethod": m, "aggWindow": w, **kw}


class AlarmFeatureValidateTest(unittest.TestCase):
    def test_ok_word_and_bit(self):
        clean, err = run([it("d100"), it("X10", "ON_RATIO", "24H"), it("D100", "SLOPE", "10M")])
        self.assertEqual(err, {})
        self.assertEqual([(x["address"], x["kind"]) for x in clean["items"]],
                         [("D100", "WORD"), ("X10", "BIT"), ("D100", "WORD")])

    def test_empty_list_allowed(self):
        clean, err = run([])
        self.assertEqual(err, {})
        self.assertEqual(clean["items"], [])

    def test_alarm_required_and_known(self):
        self.assertIn("alarmTag", run([], alarm="")[1])
        self.assertIn("alarmTag", run([], alarm="M999")[1])

    def test_self_address_rejected(self):
        self.assertIn("items.0.address", run([it("M618", "ON_RATIO")])[1])

    def test_unregistered_address(self):
        self.assertIn("수집기", run([it("D999")])[1]["items.0.address"])

    def test_bad_format(self):
        self.assertIn("items.0.address", run([it("D100; DROP")])[1])

    def test_method_must_fit_kind(self):
        self.assertIn("items.0.aggMethod", run([it("X10", "MEAN")])[1])
        self.assertIn("items.0.aggMethod", run([it("D100", "ON_RATIO")])[1])

    def test_window(self):
        self.assertIn("items.0.aggWindow", run([it("D100", w="2H")])[1])

    def test_duplicate(self):
        err = run([it("D100"), it("D100")])[1]
        self.assertIn("items.1.address", err)
        self.assertNotIn("items.0.address", err)

    def test_max_items(self):
        err = run([it("D100", w="1H")] * (af.MAX_ITEMS + 1))[1]
        self.assertIn("items", err)

    def test_note_length(self):
        self.assertIn("items.0.note", run([it("D100", note="가" * 201)])[1])

    def test_kind_of(self):
        self.assertEqual(af.kind_of("D100", "BOOL"), "BIT")
        self.assertEqual(af.kind_of("M100"), "BIT")
        self.assertEqual(af.kind_of("D100", "WORD"), "WORD")

    def test_change_summary(self):
        b = [{"address": "D100", "aggMethod": "MEAN", "aggWindow": "1H", "note": None}]
        a = [{"address": "D100", "aggMethod": "MEAN", "aggWindow": "1H", "note": "메모"},
             {"address": "X10", "aggMethod": "ON_RATIO", "aggWindow": "1H", "note": None}]
        s = af.change_summary(b, a)
        self.assertIn("추가: X10 ON 비율·1시간", s)
        self.assertIn("수정: D100 메모", s)
        self.assertEqual(af.change_summary(b, b), "변경 없음")


if __name__ == "__main__":
    unittest.main()
