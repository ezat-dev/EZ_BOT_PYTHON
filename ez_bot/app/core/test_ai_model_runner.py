"""운영 예측(12-28 후속 3) — DB 없이 한 시간 판정·자동 판정·알림 횟수 검증"""
import unittest
from datetime import datetime, timedelta

import app.db.database  # noqa: F401
from app.core import ai_model_runner as air
from app.core import ai_model_store as store


class _Fake:
    classes_ = [0, 1]

    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        return [[1 - self.p, self.p] for _ in X]


def _m(ths=True, state="HOLD"):
    return {"modelId": 1, "stateCond": state, "horizonDays": 3, "status": "ACTIVE",
            "thresholds": [{"level": "OBSERVE", "prob": 30.0}, {"level": "CAUTION", "prob": 50.0},
                           {"level": "WARNING", "prob": 80.0}] if ths else []}


OBJ = {"algo": "BOOSTING", "model": _Fake(0.55), "predKind": "EVENT"}
SAVED = ["DEV_MEAN", "DEV_STD"]


def _row(**kw):
    r = {"hour": datetime(2026, 12, 28, 13), "state": "HOLD", "restart": False, "DEV_MEAN": 1.0, "DEV_STD": 0.5}
    r.update(kw)
    return r


class EvaluateRowTest(unittest.TestCase):
    def test_level(self):
        r = air.evaluate_row(_m(), SAVED, OBJ, _row())
        self.assertEqual(r["level"], "CAUTION")
        self.assertEqual(r["value"], 55.0)
        self.assertIn("앞으로 3일", r["detail"])

    def test_no_thresholds_normal(self):
        r = air.evaluate_row(_m(ths=False), SAVED, OBJ, _row())
        self.assertEqual(r["level"], "NORMAL")
        self.assertIn("알림 기준 없음", r["detail"])

    def test_no_row(self):
        self.assertEqual(air.evaluate_row(_m(), SAVED, OBJ, None)["level"], "NODATA")

    def test_other_state_skip(self):
        r = air.evaluate_row(_m(), SAVED, OBJ, _row(state="RISE"))
        self.assertEqual(r["level"], "SKIP")
        self.assertIn("승온", r["detail"])

    def test_restart_skip(self):
        self.assertEqual(air.evaluate_row(_m(), SAVED, OBJ, _row(restart=True))["level"], "SKIP")

    def test_mismatch(self):
        r = air.evaluate_row(_m(), SAVED + ["XX_GONE"], OBJ, _row())
        self.assertEqual(r["level"], "NODATA")
        self.assertEqual(r["mismatch"], ["XX_GONE"])
        self.assertIn("입력 항목 불일치", r["detail"])

    def test_empty_value_nodata_not_mismatch(self):
        r = air.evaluate_row(_m(), SAVED, OBJ, _row(DEV_STD=None))
        self.assertEqual(r["level"], "NODATA")
        self.assertNotIn("mismatch", r)


class JudgeAlertTest(unittest.TestCase):
    T = datetime(2026, 12, 20, 10)

    def test_hit_new_start(self):
        res = air.judge_alert(self.T, [self.T + timedelta(days=1, minutes=5)], self.T + timedelta(hours=2), 3)
        self.assertEqual(res[0], "HIT")

    def test_ongoing_is_not_new(self):
        # 9시부터 이어지던 알람(9·10·11시) → 새 기록 아님. 예측 기간이 지나면 미적중
        al = [self.T - timedelta(minutes=50), self.T + timedelta(minutes=10), self.T + timedelta(hours=1, minutes=10)]
        self.assertEqual(air.judge_alert(self.T, al, self.T + timedelta(days=4), 3), ("MISS",))

    def test_pending(self):
        self.assertIsNone(air.judge_alert(self.T, [], self.T + timedelta(days=1), 3))

    def test_after_horizon_not_hit(self):
        res = air.judge_alert(self.T, [self.T + timedelta(days=3, hours=2)], self.T + timedelta(days=5), 3)
        self.assertEqual(res, ("MISS",))


class AlertSettingTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(store.alert_of({}), {"persist": 2, "release": 3})
        self.assertEqual(store.alert_of({"alertPersist": 4, "alertRelease": 99}), {"persist": 4, "release": 3})

    def test_clean(self):
        self.assertEqual(store.clean_alert({"persist": "5", "release": ""}), ({"persist": 5, "release": 3}, {}))
        v, e = store.clean_alert({"persist": "0", "release": "2.5"})
        self.assertIn("alert.persist", e)
        self.assertIn("alert.release", e)

    def test_split_params_excludes_alert(self):
        params, _scope = store.split_params("BOOSTING", {"max_iter": 100, "alertPersist": 2, "alertRelease": 3})
        self.assertNotIn("alertPersist", params)
        self.assertNotIn("alertRelease", params)

    def test_validate_boost_only(self):
        body = {"modelName": "x", "algoType": "BOOSTING", "targetId": "T", "stateCond": "HOLD", "useYn": "Y",
                "eventTypes": ["PLC_ALARM"], "horizonDays": 3, "features": ["DEV_MEAN"], "params": {},
                "alert": {"persist": 30}}
        _c, e = store.validate(body, mode="create", existing=None, features={"DEV_MEAN": "Y"}, targets={"T": "t"},
                               name_taken=lambda n, i: False)
        self.assertIn("alert.persist", e)


if __name__ == "__main__":
    unittest.main()
