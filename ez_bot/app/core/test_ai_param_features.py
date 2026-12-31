"""12-31 부스팅 문제 발생 예측 — 설비 파라미터별 지표(대상 칸 없음). DB·수집기 없이.
   python -m unittest app.core.test_ai_param_features"""
import asyncio
import unittest
from datetime import datetime, timedelta
from unittest import mock

from app.core import ai_model_engine as eng
from app.core import ai_model_store as st
from app.core import ai_param_features as apf

T0 = datetime(2026, 12, 1)


def pts(hour_off, vals):
    """그 시간 안 5분 간격 값 → [(epoch, 값)]"""
    base = (T0 + timedelta(hours=hour_off)).timestamp()
    return [(base + i * 300, v) for i, v in enumerate(vals)]


class CodeTest(unittest.TestCase):
    def test_parse_and_facility(self):
        self.assertEqual(apf.parse("dev_mean@batch-01:heat"), ("DEV_MEAN", "BATCH-01", "HEAT"))
        self.assertEqual(apf.parse("ALARM_7D@BATCH-01"), ("ALARM_7D", "BATCH-01", None))
        self.assertIsNone(apf.parse("DEV_MEAN"))
        self.assertEqual(apf.code_of("DEV_STD", "F", "CP"), "DEV_STD@F:CP")
        self.assertEqual(apf.facility_of(["DEV_MEAN@F:A", "ALARM_7D@F"]), ("F", None))
        fac, err = apf.facility_of(["DEV_MEAN@F:A", "DEV_MEAN@G:A"])
        self.assertIsNone(fac)
        self.assertIn("섞여", err)
        self.assertEqual(apf.facility_of([])[0], None)


class BuildRowsTest(unittest.TestCase):
    def test_values_state_stop(self):
        series = {
            "A": (pts(0, [101, 102, 103, 104]) + pts(1, [100, 100, 100]) + pts(2, [0, 100, 100]),
                  pts(0, [100]) + pts(1, [100, 110]) + pts(2, [100])),
            "B": (pts(0, [1.0, 1.0, 1.0]) + pts(1, [0.9, 0.9, 0.9]) + pts(2, [1, 1, 1]),
                  pts(0, [0.8]) + pts(1, [0.8]) + pts(2, [0.8])),
        }
        need = {"A": ["DEV_MEAN", "DEV_SLOPE"], "B": ["DEV_MEAN"]}
        alarms = [T0 + timedelta(minutes=30)]
        rows = apf.build_rows(series, need, ["ALARM_1H"], "F", alarms)
        self.assertEqual([r["state"] for r in rows], ["HOLD", "RISE", "STOP"])
        r0 = rows[0]
        self.assertAlmostEqual(r0["DEV_MEAN@F:A"], 2.5)
        self.assertGreater(r0["DEV_SLOPE@F:A"], 0)
        self.assertAlmostEqual(r0["DEV_MEAN@F:B"], 0.2)
        self.assertNotIn("DEV_STD@F:A", r0)                 # 고르지 않은 틀은 만들지 않음
        self.assertEqual(r0["alarmCount"], 1)
        self.assertIn("ALARM_1H@F", r0)
        self.assertIn("A 현재값 0", rows[2]["stopBy"])

    def test_missing_param_hour_is_none(self):
        series = {"A": (pts(0, [1, 1, 1]) + pts(1, [1, 1, 1]), pts(0, [1]) + pts(1, [1])),
                  "B": (pts(0, [2, 2, 2]), pts(0, [2]))}
        rows = apf.build_rows(series, {"A": ["DEV_MEAN"], "B": ["DEV_MEAN"]}, [], "F", [])
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[1].get("DEV_MEAN@F:B"))     # 그 시간 B 값 없음 → 학습에서 빠짐(usable_rows)
        self.assertEqual(len(eng.usable_rows(rows, "HOLD", ["DEV_MEAN@F:A", "DEV_MEAN@F:B"])), 1)

    def test_alarm_only_every_hour(self):
        rows = apf.build_rows({}, {}, ["ALARM_7D"], "F", [T0], T0, T0 + timedelta(hours=5))
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(r["state"] == "HOLD" and "ALARM_7D@F" in r for r in rows))


class DispatchTest(unittest.TestCase):
    def test_load_rows_facility_goes_to_param(self):
        called = {}

        async def fake(fac, feats, frm, to, decay, alarm_until):
            called.update(fac=fac, feats=feats)
            return [], {"fac": fac, "names": {}}, []
        with mock.patch.object(apf, "load_rows", fake):
            asyncio.run(eng.load_rows("BATCH-01", T0, T0 + timedelta(hours=1), feats=["ALARM_7D@BATCH-01"]))
        self.assertEqual(called, {"fac": "BATCH-01", "feats": ["ALARM_7D@BATCH-01"]})


class ValidateTest(unittest.TestCase):
    FEATS = {"DEV_MEAN@F:A": "Y", "DEV_STD@F:A": "Y", "ALARM_7D@F": "Y", "DEV_MEAN@G:A": "Y", "DEV_STD@F:B": "N"}
    PARAM = {c: c.split("@")[1].split(":")[0] for c in FEATS}

    def _check(self, mode="create", existing=None, **kw):
        b = {"modelName": "설비 시험", "algoType": "BOOSTING", "predKind": "EVENT", "stateCond": "HOLD",
             "eventTypes": ["PLC_ALARM"], "horizonDays": 7, "features": ["DEV_MEAN@F:A", "ALARM_7D@F"],
             "params": {}, "thresholds": [], "useYn": "Y"}
        b.update(kw)
        return st.validate(b, mode=mode, existing=existing, features=self.FEATS, targets={}, name_taken=lambda n, ex: False,
                           param=self.PARAM)

    def test_target_from_features(self):
        clean, err = self._check(targetId="무시됨")
        self.assertNotIn("targetId", err)
        self.assertNotIn("features", err)
        self.assertEqual(clean["targetId"], "F")

    def test_mixed_and_off(self):
        _c, err = self._check(features=["DEV_MEAN@F:A", "DEV_MEAN@G:A"])
        self.assertIn("섞여", err["features"])
        _c, err = self._check(features=["DEV_STD@F:B"])
        self.assertIn("수집하지 않는", err["features"])
        _c, err = self._check(features=[])
        self.assertIn("1개 이상", err["features"])

    def test_update_cannot_change_facility(self):
        ex = {"modelId": 1, "algoType": "BOOSTING", "predKind": "EVENT", "targetId": "G", "status": "DEFINED"}
        _c, err = self._check(mode="update", existing=ex)
        self.assertIn("바꿀 수 없습니다", err.get("features", ""))


if __name__ == "__main__":
    unittest.main()
