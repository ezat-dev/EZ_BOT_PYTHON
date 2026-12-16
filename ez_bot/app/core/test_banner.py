import unittest
from datetime import datetime, timedelta

from app.core import banner as bn


def _settings(**over):
    s = {k: {"enabled": v["enabled"], "withinMin": v["withinMin"], "facCodes": [], "options": dict(v["options"])}
         for k, v in bn.DEFAULTS.items()}
    for k, v in over.items():
        s[k].update(v)
    return s


class HardnessTest(unittest.TestCase):
    NOW = datetime(2026, 12, 2, 12, 0)

    def rows(self, values, lo=58, hi=62, hours_ago=1):
        return [{"lot": f"L{i}", "value": v, "min": lo, "max": hi, "at": self.NOW - timedelta(hours=hours_ago)}
                for i, v in enumerate(values)]

    def test_out_of_spec_is_fault(self):
        items = bn.hardness_items(self.rows([63.1, 60]), {}, self.NOW)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["level"], "fault")
        self.assertEqual(items[0]["head"], "표면경도 기준 초과")
        self.assertEqual(items[0]["label"], "표면경도")
        self.assertIn("58~62", items[0]["text"])
        self.assertEqual(items[0]["content"], "기준 : 58~62HRC\n현재 : 63.1HRC (기준 초과 1.1HRC)")
        low = bn.hardness_items(self.rows([57.5]), {}, self.NOW)
        self.assertEqual(low[0]["content"], "기준 : 58~62HRC\n현재 : 57.5HRC (기준 미달 0.5HRC)")

    def test_old_out_of_spec_ignored(self):
        self.assertEqual(bn.hardness_items(self.rows([50], hours_ago=48), {}, self.NOW), [])

    def test_upper_drift_is_watch(self):
        # 기준 58~62, 위 25% = 61 이상 — 5로트 중 4로트
        items = bn.hardness_items(self.rows([61.5, 61.2, 61.8, 60, 61.1]), {}, self.NOW)
        self.assertEqual([i["level"] for i in items], ["watch"])
        self.assertEqual(items[0]["head"], "표면경도 기준 초과 예상")
        self.assertEqual(items[0]["content"], "기준 : 58~62HRC\n현재 : 61.5HRC (기준 초과 예상 — 최근 5회 중 4회 상한 가까이)")

    def test_fault_hides_same_side_watch(self):
        # 같은 쪽이 이미 기준 밖이면 예상은 내지 않는다 — 예상 → 발생이 한 알림으로 (2026-12-08)
        items = bn.hardness_items(self.rows([62.5, 61.5, 61.2, 61.8, 61.1]), {}, self.NOW)
        self.assertEqual([(i["level"], i["side"]) for i in items], [("fault", "high")])

    def test_no_drift_when_spread(self):
        self.assertEqual(bn.hardness_items(self.rows([61.5, 59, 60, 58.5, 61.1]), {}, self.NOW), [])

    def test_too_few_lots_no_drift(self):
        self.assertEqual(bn.hardness_items(self.rows([61.5, 61.6, 61.7]), {}, self.NOW), [])

    def test_bad_rows_skipped(self):
        rows = [{"lot": "x", "value": None, "min": 1, "max": 2}, {"lot": "y", "value": 5, "min": 3, "max": 3}]
        self.assertEqual(bn.hardness_items(rows, {}, self.NOW), [])


class SettingTest(unittest.TestCase):
    def test_defaults_when_no_rows(self):
        s = bn.load_settings(query=lambda *a: [])
        self.assertTrue(s["ACTIVE"]["enabled"])
        self.assertFalse(s["HARDNESS"]["enabled"])
        self.assertEqual(s["REPEAT"]["withinMin"], 60)

    def test_row_parsed(self):
        rows = [{"kind": "TREND", "enabled": "N", "within_min": 30, "fac_codes": "F1,F2", "options": "{}"}]
        s = bn.load_settings(query=lambda *a: rows)
        self.assertFalse(s["TREND"]["enabled"])
        self.assertEqual(s["TREND"]["facCodes"], ["F1", "F2"])

    def test_hardness_needs_columns_to_enable(self):
        with self.assertRaises(ValueError):
            bn.validate_setting("HARDNESS", {"enabled": True, "options": {"table": "t"}})
        ok = bn.validate_setting("HARDNESS", {"enabled": True, "options": {
            "table": "bot_lot_hardness", "colValue": "hv", "colMin": "hv_min", "colMax": "hv_max"}})
        self.assertTrue(ok["enabled"])

    def test_identifier_rejected(self):
        with self.assertRaises(ValueError):
            bn.validate_setting("HARDNESS", {"enabled": False, "options": {"table": "t; drop"}})

    def test_m_not_over_n(self):
        with self.assertRaises(ValueError):
            bn.validate_setting("HARDNESS", {"enabled": False, "options": {"watchN": 3, "watchM": 4}})

    def test_save_upsert(self):
        calls = []
        bn.save_setting("REPEAT", {"enabled": True, "withinMin": "30", "facCodes": "F1"}, "bot",
                        execute=lambda sql, p: calls.append(p))
        self.assertEqual(calls[0]["w"], 30)
        self.assertEqual(calls[0]["f"], "F1")


class MergeTest(unittest.TestCase):
    def test_kind_off_removed_and_test_kept(self):
        s = _settings(ACTIVE={"enabled": False})
        items = [{"kind": "ACTIVE", "level": "fault", "etaMin": 0},
                 {"kind": "ACTIVE", "level": "fault", "etaMin": 0, "test": True}]
        out = bn.merge(items, s, "F1")
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["test"])

    def test_within_minutes(self):
        s = _settings(REPEAT={"withinMin": 30})
        items = [{"kind": "REPEAT", "level": "watch", "etaMin": 20}, {"kind": "REPEAT", "level": "watch", "etaMin": 45}]
        out = bn.merge(items, s, "F1")
        self.assertEqual([i["etaMin"] for i in out], [20])
        self.assertEqual(out[0]["head"], "약 20분 뒤 알람 발생 예상")

    def test_facility_scope(self):
        s = _settings(TREND={"facCodes": ["F2"]})
        self.assertEqual(bn.merge([{"kind": "TREND", "level": "warning", "etaMin": 5}], s, "F1"), [])

    def test_order_and_summary(self):
        s = _settings()
        items = [{"kind": "REPEAT", "level": "watch", "etaMin": 5},
                 {"kind": "TREND", "level": "warning", "etaMin": 30},
                 {"kind": "ACTIVE", "level": "fault", "etaMin": 0}]
        out = bn.merge(items, s, "F1")
        self.assertEqual([i["kind"] for i in out], ["ACTIVE", "TREND", "REPEAT"])
        self.assertEqual(out[1]["head"], "약 30분 뒤 문제 발생 예상")
        self.assertEqual(bn.summary(out), "알람 발생 1 · 문제 예상 1 · 알람 예상 1")


class HeadTest(unittest.TestCase):
    def test_heads(self):
        self.assertEqual(bn.head_of("TREND", 0), "지금 한계 넘음")
        self.assertEqual(bn.head_of("TREND", 9999), "문제 발생 주의")
        self.assertEqual(bn.head_of("REPEAT", 90), "약 1시간 30분 뒤 알람 발생 예상")


class TestItemTest(unittest.TestCase):
    def test_add_validates(self):
        with self.assertRaises(ValueError):
            bn.add_test({"facCode": "", "kind": "ACTIVE"}, "bot", execute=lambda *a: 1)
        calls = []
        bn.add_test({"facCode": "F1", "kind": "REPEAT", "etaMin": 15, "minutes": 3}, "bot",
                    execute=lambda sql, p: calls.append(p))
        self.assertEqual(calls[0]["l"], "watch")
        self.assertEqual(calls[0]["e"], 15)

    def test_item_head(self):
        it = bn.test_item({"id": 1, "kind": "REPEAT", "level": "watch", "label": "히터 과열", "text": "", "eta_min": 15})
        self.assertEqual(it["head"], "약 15분 뒤 알람 발생 예상")
        self.assertTrue(it["test"])

    def test_item_counts_down(self):
        it = bn.test_item({"id": 1, "kind": "TREND", "level": "warning", "label": "x", "text": "", "eta_min": 15, "age_min": 4})
        self.assertEqual(it["head"], "약 11분 뒤 문제 발생 예상")


if __name__ == "__main__":
    unittest.main()
