"""시뮬레이터 샘플 범위를 기준 가운데로 (sim_range_align, 2026-12-08) — 수집기 없이"""
import asyncio
import unittest
from unittest import mock

from app.core import sim_range_align as sra


class TargetRangeTest(unittest.TestCase):
    def test_middle_band(self):
        self.assertEqual(sra.target_range(920, 940, 1.0), (929.0, 931.0))      # 폭 20/15≈1.3 → 해상도 1 로 ±1
        self.assertEqual(sra.target_range(835, 855, 0.1), (844.3, 845.7))
        self.assertEqual(sra.target_range(0.35, 0.45, 0.001), (0.397, 0.403))

    def test_inside_and_skips(self):
        a, b = sra.target_range(128.25, 141.75, 1.0)
        self.assertTrue(128.25 < a < b < 141.75)
        self.assertIsNone(sra.target_range(None, 940, 1))
        self.assertIsNone(sra.target_range(940, 940, 1))
        self.assertIsNone(sra.target_range(1.0, 1.1, 1.0))                     # 해상도 1 에 폭 0.1 — 못 맞춤

    def test_band_too_narrow_for_trend(self):
        # 띠 끝에서 15분 동안 띠 폭만큼 곧게 움직여도 30분 안에 기준에 닿지 않는다
        lo, hi = 920, 940
        a, b = sra.target_range(lo, hi, 0.1)
        rate = (b - a) / 14.0
        self.assertGreater((hi - b) / rate, 30)


class AlignTest(unittest.TestCase):
    SPECS = [{"item": "침탄", "point_code": "CARB", "active": True, "lo": 920.0, "hi": 940.0},
             {"item": "확산", "point_code": "DIFF", "active": True, "lo": 870.0, "hi": 890.0},
             {"item": "CP", "point_code": None, "active": True, "lo": 1.0, "hi": 1.1}]
    POINTS = [{"pointId": 16, "code": "CARB", "equipId": 3, "scale": 1.0, "simMin": 920.0, "simMax": 940.0},
              {"pointId": 17, "code": "DIFF", "equipId": 9, "scale": 1.0, "simMin": 870.0, "simMax": 890.0}]

    def run_align(self, specs, points, applied):
        saved = []

        async def save(body):
            saved.append(body)

        # 개발 DB 의 SIM_VALUES_FROZEN 과 상관없이 정렬 동작만 본다
        with mock.patch.object(sra, "enabled", return_value=True):
            out = asyncio.run(sra.align("BATCH-01", specs, points=points, sim_ids={3}, save=save, applied=applied))
        return out, saved

    def test_only_simulator_points_and_once(self):
        applied = {}
        out, saved = self.run_align(self.SPECS, self.POINTS, applied)
        self.assertEqual(saved, [{"pointId": 16, "simMin": 929.0, "simMax": 931.0}])   # DIFF 는 시뮬레이터 아님
        self.assertEqual([c["item"] for c in out], ["침탄"])
        out, saved = self.run_align(self.SPECS, self.POINTS, applied)                  # 같은 기준 — 다시 안 보냄
        self.assertEqual(saved, [])

    def test_already_matching_not_sent(self):
        pts = [{**self.POINTS[0], "simMin": 929.0, "simMax": 931.0}]
        out, saved = self.run_align(self.SPECS, pts, {})
        self.assertEqual(saved, [])

    def test_standard_change_realigns(self):
        applied = {}
        self.run_align(self.SPECS, self.POINTS, applied)
        specs = [{**self.SPECS[0], "lo": 900.0, "hi": 930.0}]
        out, saved = self.run_align(specs, self.POINTS, applied)
        self.assertEqual(saved, [{"pointId": 16, "simMin": 914.0, "simMax": 916.0}])


if __name__ == "__main__":
    unittest.main()


class FrozenTest(unittest.TestCase):
    def test_frozen_config_disables(self):
        with mock.patch("app.core.alarm_plan.get_config", return_value="Y"):
            self.assertFalse(sra.enabled())
        with mock.patch("app.core.alarm_plan.get_config", return_value="N"):
            self.assertTrue(sra.enabled())
