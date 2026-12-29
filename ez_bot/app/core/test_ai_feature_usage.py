"""통합 요청서 4단계 C — 지표 사용 현황·입력 항목 목록·학습 실행(파일·DB 없이) 시험"""
import random
import unittest
from datetime import datetime, timedelta

from app.core import ai_feature_usage as fu
from app.core import ai_model_engine as eng
from app.core import ai_model_store as st
from app.core import ai_model_train as tr


def _data(n=400, seed=3):
    """f1 이 정답을 정함, f2 = f1 복사(중복), f3 = 늘 같은 값, f4 = 잡음"""
    rnd = random.Random(seed)
    X, y = [], []
    for _ in range(n):
        a = rnd.random()
        X.append([a, a, 30.0, rnd.random()])
        y.append(1 if a > 0.6 else 0)
    return X, y


def _fit(X, y):
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_iter=30, random_state=1).fit(X, y)


NAMES = {"F1": "지표1", "F2": "지표2", "F3": "지표3", "F4": "지표4"}
FEATS = ["F1", "F2", "F3", "F4"]


def _usage(th=None):
    X, y = _data()
    m = _fit(X, y)
    pred = lambda xs: [float(p[1]) * 100 for p in m.predict_proba(xs)]
    return fu.compute(m, X, y, FEATS, NAMES, pred, 1, th), m


class UsageTest(unittest.TestCase):
    def test_used_importance_sort(self):                                     # C1·C2·C8
        u, _m = _usage()
        by = {f["code"]: f for f in u["features"]}
        self.assertTrue(by["F1"]["used"])
        self.assertFalse(by["F3"]["used"])
        self.assertEqual(by["F3"]["importance"], 0.0)
        self.assertGreater(by["F1"]["importance"], 50)
        used = [f["used"] for f in u["features"]]
        self.assertEqual(used, sorted(used, reverse=True))                   # 미사용은 맨 아래
        imps = [f["importance"] for f in u["features"] if f["used"]]
        self.assertEqual(imps, sorted(imps, reverse=True))                   # 중요도 내림차순
        self.assertAlmostEqual(sum(f["importance"] for f in u["features"]), 100, delta=0.5)
        self.assertEqual(u["rows"], 400)

    def test_no_change(self):                                                # C3
        by = {f["code"]: f for f in _usage()[0]["features"]}
        f3 = by["F3"]
        self.assertEqual((f3["min"], f3["max"], f3["distinct"], f3["changedRows"]), (30.0, 30.0, 1, 0))
        self.assertEqual(f3["reason"], "값 변화 없음")
        self.assertEqual(len(f3["bins"]), 1)                                  # C7 구간 1개, 오류 없음
        self.assertIsNone(by["F1"]["reason"])                                 # 사용 지표는 비움

    def test_duplicate_and_corr(self):                                       # C5
        by = {f["code"]: f for f in _usage()[0]["features"]}
        self.assertEqual(by["F1"]["corrWith"]["code"], "F2")
        self.assertEqual(by["F1"]["corrWith"]["rho"], 1.0)
        self.assertIsNone(by["F3"]["corrWith"])                               # 계산 불가 → "-"
        if not by["F2"]["used"]:
            self.assertEqual(by["F2"]["reason"], "다른 지표와 중복")
        # 이유 판정만 따로 — 사용 중인 지표와 |ρ| 0.95
        rho = [[None, 0.95], [0.95, None]]
        r = fu.reasons_for(1, ["A", "B"], {"A": "가"}, [True, False], rho, 100, 300, 400,
                           [{"rate": 10}, {"rate": 40}], fu.THRESHOLDS)
        self.assertEqual(r[0]["code"], "DUPLICATE")
        self.assertIn("가", r[0]["detail"])

    def test_few_records_and_small_effect(self):                             # C4
        th = fu.THRESHOLDS
        r = fu.reasons_for(0, ["A"], {}, [False], [[None]], 10, 25, 400, [{"rate": 10}, {"rate": 11}], th)
        self.assertEqual([x["code"] for x in r], ["FEW_RECORDS", "SMALL_EFFECT"])   # 6% ≥ 5% 라 값 변화 없음은 아님
        r = fu.reasons_for(0, ["A"], {}, [False], [[None]], 10, 10, 400, [{"rate": 10}, {"rate": 11}], th)
        self.assertEqual(r[0]["code"], "NO_CHANGE")
        r = fu.reasons_for(0, ["A"], {}, [False], [[None]], 300, 300, 400, [{"rate": 10}, {"rate": 30}], th)
        self.assertEqual([x["code"] for x in r], ["CHECK"])

    def test_threshold_change(self):                                         # C14
        th = {**fu.THRESHOLDS, "min_changed": 50}
        r = fu.reasons_for(0, ["A"], {}, [False], [[None]], 300, 40, 400, [{"rate": 10}, {"rate": 30}], th)
        self.assertEqual(r[0]["code"], "FEW_RECORDS")
        r = fu.reasons_for(0, ["A"], {}, [False], [[None]], 300, 40, 400, [{"rate": 10}, {"rate": 30}], fu.THRESHOLDS)
        self.assertEqual(r[0]["code"], "CHECK")
        u, _m = _usage({"corr_show": 1.01})
        self.assertTrue(all(f["corrWith"] is None for f in u["features"]))

    def test_bins(self):                                                     # C6
        col = list(range(90))
        y = [1 if v >= 60 else 0 for v in col]
        b = fu.bins_of(col, y, 3)
        self.assertEqual([x["rows"] for x in b], [30, 30, 30])
        self.assertEqual([x["rate"] for x in b], [0.0, 0.0, 100.0])
        self.assertEqual([x["last"] for x in b], [False, False, True])
        b = fu.bins_of([1, 1, 1, 1, 2], [0, 0, 1, 1, 1], 3)                   # 거의 고정 → 구간 줄임
        self.assertEqual(sum(x["rows"] for x in b), 5)
        self.assertLessEqual(len(b), 2)


class InputTest(unittest.TestCase):
    def test_build_input_order_and_mismatch(self):                           # C11·C12
        row = {"B": 2.0, "A": 1.0, "C": None}
        self.assertEqual(fu.build_input(["A", "B"], row), [1.0, 2.0])
        self.assertEqual(fu.build_input(["B", "A"], row), [2.0, 1.0])
        for saved in (["A", "X"], ["A", "C"], []):
            with self.assertRaises(fu.InputMismatch) as cm:
                fu.build_input(saved, row)
            self.assertEqual(str(cm.exception), "입력 항목 불일치")

    def test_predict_row_uses_saved_order(self):                             # C12
        X, y = _data(200)
        X2 = [[x[0], x[3]] for x in X]
        m = _fit(X2, y)
        obj = {"model": m, "algo": "BOOSTING", "predKind": "EVENT"}
        row = {"F4": 0.2, "F1": 0.9}                                         # 행의 키 순서와 무관
        want = float(m.predict_proba([[0.9, 0.2]])[0][1]) * 100
        self.assertAlmostEqual(tr.predict_row(obj, ["F1", "F4"], row), want)
        with self.assertRaises(fu.InputMismatch):
            tr.predict_row(obj, ["F1", "F4"], {"F1": 0.9})

    def test_input_info(self):                                               # C13
        info = fu.input_info(["A", "B"], [[1, 5], [3, 4]])
        self.assertEqual(info["features"], ["A", "B"])
        self.assertEqual(info["ranges"], {"A": {"min": 1.0, "max": 3.0}, "B": {"min": 4.0, "max": 5.0}})
        self.assertEqual(info["rows"], 2)


class TrainRowsTest(unittest.TestCase):
    def _rows(self, hours=600, seed=2):
        """72시간마다 알람 1건, 그 전 24시간 동안 편차 변동폭이 커짐(예측 기간 1일이면 맞힐 수 있게)"""
        rnd = random.Random(seed)
        t0 = datetime(2026, 11, 1)
        rows, alarms = [], []
        for h in range(hours):
            ph = h % 72
            rows.append({"hour": t0 + timedelta(hours=h), "state": "HOLD",
                         "DEV_MEAN": rnd.gauss(0, 0.3), "DEV_STD": (3 if ph >= 47 else 0.3) + rnd.random() * 0.1,
                         "DEV_SLOPE": 0.0, "alarmCount": 0})
            if ph == 71:
                alarms.append(t0 + timedelta(hours=h + 1, minutes=10))
        for r in rows:
            r["alarmCount"] = sum(1 for a in alarms if r["hour"] <= a < r["hour"] + timedelta(hours=1))
        return rows, alarms

    def _model(self, **scope):
        return {"modelId": 1, "algoType": "BOOSTING", "predKind": "EVENT", "stateCond": "HOLD", "horizonDays": 1,
                "features": ["DEV_MEAN", "DEV_STD", "DEV_SLOPE"], "params": st.clean_params("BOOSTING", {})[0],
                "trainScope": {"min_train_rows": 200, "min_events": 5, **scope},
                "thresholds": [{"level": "OBSERVE", "prob": 10.0}, {"level": "CAUTION", "prob": 25.0}]}

    def test_trained(self):
        rows, alarms = self._rows()
        res = tr.train_rows(self._model(), rows, alarms)
        self.assertEqual(res["input"]["features"], ["DEV_MEAN", "DEV_STD", "DEV_SLOPE"])   # C13
        self.assertEqual(set(res["input"]["ranges"]), {"DEV_MEAN", "DEV_STD", "DEV_SLOPE"})
        self.assertEqual(res["metrics"]["trainRows"] + res["metrics"]["validRows"], 600 - 24)   # 마지막 1일은 정답을 모름
        self.assertGreater(res["metrics"]["auc"], 0.8)
        v = res["valid"]                                                     # 시험 결과 표용(후속 2)
        self.assertEqual((v["horizonDays"], v["hours"], len(v["rows"])), (1, res["metrics"]["validRows"], res["metrics"]["validRows"]))
        self.assertEqual(set(v["rows"][0]), {"t", "p", "y"})
        by = {f["code"]: f for f in res["usage"]["features"]}
        self.assertTrue(by["DEV_STD"]["used"])
        self.assertEqual(by["DEV_SLOPE"]["reason"], "값 변화 없음")
        self.assertIsNotNone(res["metrics"]["falseAlarmPerWeek"])
        self.assertIsNotNone(res["metrics"]["missedEvents"])

    def test_no_eval(self):                                                  # C10
        rows, alarms = self._rows(150)
        with self.assertRaises(tr.NoEval) as cm:
            tr.train_rows(self._model(), rows, alarms)
        self.assertIn("최소 200건", str(cm.exception))
        rows, alarms = self._rows()
        with self.assertRaises(tr.NoEval) as cm:
            tr.train_rows(self._model(min_events=100), rows, alarms)
        self.assertIn("문제 기록", str(cm.exception))
        with self.assertRaises(tr.NoEval):
            tr.train_rows({**self._model(), "predKind": "VALUE"}, rows, alarms)

    def test_missed(self):
        t0 = datetime(2026, 12, 1)
        rows = [{"hour": t0 + timedelta(hours=i), "label": l} for i, l in enumerate([1, 1, 0, 1, 0, 1, 1])]
        self.assertEqual(tr._missed(rows, [False, True, False, False, False, False, False]), 2)
        self.assertEqual(tr._missed(rows, [True] * 7), 0)


if __name__ == "__main__":
    unittest.main()


class HorizonLabelTest(unittest.TestCase):
    """12-28 사용자 결정 B — 예측 기간 안에 새 문제 기록 시작 = 정답 1, 미래를 모르는 끝은 뺌"""

    def test_start_labels(self):
        t0 = datetime(2026, 12, 1)
        rows = [{"hour": t0 + timedelta(hours=h), "state": "HOLD", "DEV_MEAN": 0.0} for h in range(12)]
        # 3~5시 이어진 알람(1건, 시작 3시), 9시 알람(새 건)
        alarms = [t0 + timedelta(hours=h, minutes=10) for h in (3, 4, 5, 9)]
        self.assertEqual(eng.alarm_starts(alarms), [t0 + timedelta(hours=3), t0 + timedelta(hours=9)])
        eng.add_start_labels(rows, alarms, 2, t0 + timedelta(hours=12))
        # 창 = [h+1, h+3): 1·2시 → 3시 시작 포함, 3·4시 → 이어지는 알람이라 새 기록 아님, 7·8시 → 9시 포함
        self.assertEqual([r["label"] for r in rows[:9]], [0, 1, 1, 0, 0, 0, 0, 1, 1])
        # 창 끝이 12시를 넘는 10·11시는 정답을 모름 → 학습에서 빠짐
        self.assertEqual([h for h, r in enumerate(rows) if r.get("labelUnknown")], [10, 11])
        self.assertEqual(len(eng.usable_rows(rows, "HOLD", ["DEV_MEAN"])), 10)

    def test_clean_test_uses_horizon_for_boosting(self):
        from app.core import test_ai_model as T
        b = {**T.body(algoType="BOOSTING", horizonDays=3),
             "test": {"trainFrom": "2026-12-01 00:00", "trainTo": "2026-12-05 00:00", "testFrom": "2026-12-05 00:00",
                      "testTo": "2026-12-07 00:00", "labelHours": 999, "minAlarms": 999}}
        from unittest import mock
        with mock.patch.object(st, "feature_master", return_value=[{"code": c, "collected": True} for c in ("DEV_MEAN", "DEV_STD", "DEV_SLOPE")]):
            c = eng._clean_test(b)                                            # 판정 구간·최소 알람 수 입력은 무시(오류 아님)
            self.assertEqual(c["horizonHours"], 72)
            r = eng._clean_test({**b, "algoType": "RANDOM", "test": {**b["test"], "labelHours": 2, "minAlarms": ""}})
            self.assertNotIn("horizonHours", r)                               # 랜덤은 기존 그대로

    def test_train_rows_censors_last_horizon(self):
        t = TrainRowsTest()
        rows, alarms = t._rows(600)
        end = datetime(2026, 11, 1) + timedelta(hours=600)
        res = tr.train_rows({**t._model(), "horizonDays": 2}, rows, alarms, end)
        self.assertEqual(res["metrics"]["unknownHours"], 48)
        self.assertEqual(res["metrics"]["trainRows"] + res["metrics"]["validRows"], 552)
        self.assertEqual(res["input"]["labelRule"], "START")
        with self.assertRaises(tr.NoEval) as cm:                               # 예측 기간이 길면 남는 기록이 모자람
            tr.train_rows({**t._model(), "horizonDays": 20}, rows, alarms, end)
        self.assertIn("정답을 몰라", str(cm.exception))
