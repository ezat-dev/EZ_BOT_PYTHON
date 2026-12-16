import unittest

from app.core import alarm_test as at
from app.core import sim_control as sc


def pt(code, name):
    return {"code": code, "name": name}


BATCH_POINTS = [pt("HEAT", "가열실"), pt("QUENCH", "소입조"), pt("GEN", "발생기"), pt("CARB", "침탄"), pt("DIFF", "확산"),
                pt("CP", "CP"), pt("TEMPER", "템퍼링")]
CONT_POINTS = [pt("HEAT", "가열존"), pt("CARB", "침탄존"), pt("DIFF", "확산존"), pt("CP", "CP"), pt("WASH", "세정조")]
MESH_POINTS = [pt("Q1", "소입1존"), pt("Q2", "소입2존"), pt("Q5", "소입5존"), pt("T1", "소려1존"), pt("CP", "CP"),
               pt("BELT", "벨트속도")]


def items(*names):
    return [{"item": n} for n in names]


class SuggestTest(unittest.TestCase):
    def codes(self, ranges, points):
        return {k: v[0] for k, v in at.suggest_point_codes(ranges, points).items()}

    def test_batch(self):
        got = self.codes(items("침탄", "확산", "CP", "소입유조", "템퍼링"), BATCH_POINTS)
        self.assertEqual(got, {"침탄": "CARB", "확산": "DIFF", "CP": "CP", "소입유조": "QUENCH", "템퍼링": "TEMPER"})

    def test_cont(self):
        got = self.codes(items("가열존", "침탄존", "확산존", "CP", "세정조"), CONT_POINTS)
        self.assertEqual(got, {"가열존": "HEAT", "침탄존": "CARB", "확산존": "DIFF", "CP": "CP", "세정조": "WASH"})

    def test_mesh(self):
        got = self.codes(items("소입1존", "소입2존", "CP", "벨트속도", "소려1존", "소입3존"), MESH_POINTS)
        self.assertEqual(got, {"소입1존": "Q1", "소입2존": "Q2", "CP": "CP", "벨트속도": "BELT", "소려1존": "T1"})
        self.assertNotIn("소입3존", got)              # 수집기에 없는 존은 비워 둔다

    def test_space_insensitive_and_reason(self):
        r = at.suggest_point_codes(items("소입 1존"), MESH_POINTS)
        self.assertEqual(r["소입 1존"], ("Q1", "이름 같음"))

    def test_alias_needs_existing_code(self):
        self.assertEqual(self.codes(items("세정조"), BATCH_POINTS), {})

    def test_partial_only_if_unique(self):
        pts = [pt("A", "가열존"), pt("B", "가열실")]
        self.assertEqual(self.codes(items("가열"), pts), {})            # 둘 다 맞음 → 비워 둠
        self.assertEqual(self.codes(items("가열존 1"), pts), {"가열존 1": "A"})


class JudgeTest(unittest.TestCase):
    def test_judge(self):
        self.assertEqual(at.judge(None, 1, 2), None)
        self.assertEqual(at.judge(0.5, 1, 2), "low")
        self.assertEqual(at.judge(3, 1, 2), "high")
        self.assertEqual(at.judge(1.5, 1, 2), "in")
        self.assertEqual(at.judge(99, 1, None), "in")


class SimScaleTest(unittest.TestCase):
    def test_engineering_ok(self):
        # 수집기 값 873.1 (배율 0.1) → 시뮬레이터가 원시값 8731 로 바꿈 → 다시 보낼 필요 없음
        self.assertFalse(sc.needs_raw_resend({"raw": 8731.0, "target": 873.1}, 873.1, 0.1))

    def test_raw_detected(self):
        self.assertTrue(sc.needs_raw_resend({"raw": 873.1, "target": 873.1}, 873.1, 0.1))

    def test_scale_one_never(self):
        self.assertFalse(sc.needs_raw_resend({"raw": 850.0}, 850.0, 1.0))
        self.assertFalse(sc.needs_raw_resend(None, 850.0, 0.1))

    def test_find_override(self):
        self.assertEqual(sc.find_override([{"address": "d2301", "x": 1}], "D2301"), {"address": "d2301", "x": 1})
        self.assertIsNone(sc.find_override([], "D1"))

    def test_bad_address(self):
        with self.assertRaises(sc.SimError):
            sc._addr("D23;01")


class HardnessSchemaTest(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(at.hardness_schema("BATCH-01"), "ez_bot_batch")
        self.assertEqual(at.hardness_schema("MESH-01"), "ez_bot_mesh")
        self.assertEqual(at.hardness_schema("CONT-01"), "ez_bot_cm")
        with self.assertRaises(ValueError):
            at.hardness_schema("2420M001")

    def test_running_lot(self):
        lots = [{"woNo": "1", "endDt": "2026-12-07"}, {"woNo": "2", "endDt": None}]
        self.assertEqual(at._running_lot(lots)["woNo"], "2")
        self.assertIsNone(at._running_lot([{"woNo": "1", "endDt": "x"}]))


if __name__ == "__main__":
    unittest.main()
