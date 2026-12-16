"""alarm_pairing — 알람 ↔ 감시 값 추천 (python -m unittest app.core.test_alarm_pairing)"""
import unittest

from app.core import alarm_forecast as af
from app.core import alarm_pairing as ap


class ConstTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(ap.parse_const("K850"), ("num", 850.0))
        self.assertEqual(ap.parse_const("E30"), ("num", 30.0))
        self.assertEqual(ap.parse_const("H10"), ("num", 16.0))
        self.assertEqual(ap.parse_const("D1292"), ("dev", "D1292"))
        self.assertIsNone(ap.parse_const("K4M601"))          # 비트 묶음 — 한계로 못 씀

    def test_rule_from_compare(self):
        self.assertEqual(ap.rule_from_compare("D100", ">", "K850"), {"rule_type": "UPPER", "pv_tag": "D100", "limit_value": 850.0})
        self.assertEqual(ap.rule_from_compare("D100", "<=", "K10")["rule_type"], "LOWER")
        r = ap.rule_from_compare("D5000", "<=", "D1292")
        self.assertEqual((r["rule_type"], r["sp_tag"]), ("DEV_LOW", "D1292"))
        self.assertIsNone(ap.rule_from_compare("D100", "=", "K1"))
        self.assertIsNone(ap.rule_from_compare("K0", "<", "D4"))     # 왼쪽이 상수 — 감시 값이 아님


class NameTest(unittest.TestCase):
    def test_korean_zone_and_kind(self):
        good = ap.name_score("혼(부져)정지후 소려로4존온도저하", "소려로4존온도 PV")
        other_zone = ap.name_score("혼(부져)정지후 소려로4존온도저하", "소려로3존온도 PV")
        self.assertGreater(good, other_zone)
        self.assertGreaterEqual(good, 2.5)

    def test_area_mismatch_penalty(self):
        self.assertLess(ap.name_score("Carb-2Z OverHeat", "Hard-2Z Temp"), 1)

    def test_timer_values_pushed_down(self):
        self.assertLess(ap.name_score("가열실온도저하", "가열실 설정시간"), ap.name_score("가열실온도저하", "가열실온도값"))

    def test_direction(self):
        self.assertEqual(ap.direction_hint("Carb-2Z OverHeat"), "UPPER")
        self.assertEqual(ap.direction_hint("소려로4존온도저하"), "LOWER")
        self.assertIsNone(ap.direction_hint("장입ERR"))


class OnsetTest(unittest.TestCase):
    def test_values_before_onset(self):
        pv = [(0, 10), (60, 20), (120, 30), (1000, 99)]
        self.assertEqual(ap.onset_values(pv, [125, 900]), [30])     # 900 앞 값은 600초보다 오래됨
        self.assertEqual(ap.onset_stats([1, 3, 2]), {"count": 3, "median": 2, "min": 1, "max": 3})


class TrendItemTest(unittest.TestCase):
    PLC = {"plc_code": "P", "plc_name": "P1"}

    def test_warning(self):
        it = af.trend_item({"id": 1, "alarm_tag": "m618", "alarm_nm": "x", "pv_tag": "D100", "unit": "℃"},
                           {"state": "warning", "reasons": ["약 9분 뒤 상한(850)에 닿을 가능성"],
                            "metrics": {"minutes_to_limit": 9.2, "margin": 11, "smoothed": 839}}, self.PLC)
        self.assertEqual((it["kind"], it["level"], it["device"], it["etaMin"]), ("TREND", "warning", "M618", 9.2))
        self.assertIn("D100 지금 839℃", it["text"])

    def test_beyond_limit_eta_zero(self):
        it = af.trend_item({"alarm_tag": "M1", "pv_tag": "D1"}, {"state": "warning", "reasons": ["이미"],
                                                               "metrics": {"margin": -2, "smoothed": 5}}, self.PLC)
        self.assertEqual(it["etaMin"], 0)

    def test_normal_none(self):
        self.assertIsNone(af.trend_item({"alarm_tag": "M1"}, {"state": "normal", "metrics": {}}, self.PLC))


class SaveRuleTest(unittest.TestCase):
    PLC = {"id": 1, "plc_code": "P"}

    def _q(self, existing=None):
        def q(sql, params=None):
            if "bot_adm_plc_facility" in sql:
                return [{"fac_code": "F1"}]
            return [{"id": existing}] if existing else []
        return q

    def test_confirm_needs_limit(self):
        with self.assertRaises(ValueError):
            ap.save_rule(self.PLC, "M1", {"rule_type": "UPPER", "pv_tag": "D1", "status": "CONFIRMED"}, "bot",
                         query=self._q(), execute=lambda s, p: 1)

    def test_insert_then_update(self):
        calls = []
        rid = ap.save_rule(self.PLC, "m1", {"rule_type": "UPPER", "pv_tag": "d1", "limit_value": "850", "status": "CONFIRMED"},
                           "bot", query=self._q(), execute=lambda s, p: calls.append((s, p)) or 7)
        self.assertEqual(rid, 7)
        self.assertIn("INSERT", calls[0][0])
        self.assertEqual((calls[0][1]["tag"], calls[0][1]["pv"], calls[0][1]["lim"]), ("M1", "D1", 850.0))
        ap.save_rule(self.PLC, "M1", {"rule_type": "LOWER", "status": "DRAFT"}, "bot",
                     query=self._q(existing=7), execute=lambda s, p: calls.append((s, p)))
        self.assertIn("UPDATE", calls[1][0])


if __name__ == "__main__":
    unittest.main()
