"""후속 F2·F3(2026-12-29) 자동 추천 지표 — 고르는 기준·항상 포함/제외·저장 키·쓰기 없음. DB 에 쓰지 않는다."""
import asyncio
import unittest
from unittest import mock

from app.core import ai_auto_pick as ap
from app.core import ai_model_store as st
from app.core import ai_model_train as tr


def row(code, used=True, imp=0.0, cw=None, rho=None):
    return {"code": code, "name": code, "used": used, "importance": imp,
            "corrWith": {"code": cw, "name": cw, "rho": rho} if cw else None}


class PickTest(unittest.TestCase):
    def test_threshold_and_unused(self):
        out = ap.pick([row("A", imp=60), row("B", imp=4.9), row("C", used=False), row("D", imp=5.0)])
        self.assertEqual(out["codes"], ["A", "D"])
        why = {r["code"]: r["why"] for r in out["rows"]}
        self.assertIn("미만", why["B"])
        self.assertIn("쓰지 않음", why["C"])

    def test_correlated_keeps_higher(self):
        out = ap.pick([row("B", imp=30, cw="A", rho=0.95), row("A", imp=50, cw="B", rho=0.95), row("C", imp=20, cw="A", rho=0.85)])
        self.assertEqual(out["codes"], ["A", "C"])        # B 는 A 와 같이 움직이고 중요도가 낮다, C 는 0.85 라 남김

    def test_pins(self):
        out = ap.pick([row("A", imp=60), row("B", imp=1), row("C", imp=39)], include=["B", "Z"], exclude=["C"])
        self.assertEqual(out["codes"], ["A", "B", "Z"])
        self.assertNotIn("C", [r["code"] for r in out["rows"]])

    def test_none_note(self):
        out = ap.pick([row("A", imp=1)])
        self.assertEqual(out["codes"], [])
        self.assertEqual(out["notes"][0], ap.NOTE_NONE)
        self.assertIn(ap.NOTE_FEW, out["notes"])


class PairAndStabilityTest(unittest.TestCase):
    """후속(12-30) — 모든 쌍(corrAll), 반복 선택 횟수"""

    def test_all_pairs(self):
        b = row("B", imp=40, cw="C", rho=0.97)
        b["corrAll"] = [{"code": "C", "name": "C", "rho": 0.97}, {"code": "A", "name": "A", "rho": 0.92}]
        out = ap.pick([row("A", imp=50), b, row("C", imp=10)])
        self.assertEqual(out["codes"], ["A", "C"])      # 예전(corrWith=C 만)이면 B 가 남았음
        self.assertIn("A와 같이 움직임", [r for r in out["rows"] if r["code"] == "B"][0]["why"])

    def test_blocks(self):
        parts = ap.blocks(list(range(10)), 5)
        self.assertEqual(len(parts), 5)
        self.assertEqual(parts[0], [2, 3, 4, 5, 6, 7, 8, 9])
        self.assertEqual(parts[4], [0, 1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(ap.blocks([1, 2], 5), [])

    def test_stability(self):
        main = ap.pick([row("A", imp=60), row("B", imp=40)], include=["Z"])
        reps = [[row("A", imp=90), row("B", imp=1)]] * 3 + [[row("A", imp=50), row("B", imp=50)], None]
        ap.stability(main, reps)
        hits = {r["code"]: r["hits"] for r in main["rows"]}
        self.assertEqual((hits["A"], hits["B"], hits["Z"]), (4, 1, 0))   # 항상 포함은 기준으로만 다시 고르므로 0
        self.assertEqual(main["repeat"], {"runs": 5, "trained": 4})
        self.assertTrue(any("4회만" in n for n in main["notes"]))
        self.assertTrue(any("잘 뽑히지 않는" in n and "B" in n for n in main["notes"]))

    def test_repeat_usages(self):
        calls = []

        def fn(m2, part):
            calls.append((m2["trainScope"]["min_train_rows"], len(part)))
            if len(calls) == 2:
                raise tr.NoEval("부족")
            return {"usage": {"features": [row("A", imp=100)]}}
        out = tr.repeat_usages({"autoRepeat": 5, "trainScope": {"min_train_rows": 100}}, [{"i": i} for i in range(20)], fn)
        self.assertEqual(len(out), 5)
        self.assertIsNone(out[1])
        self.assertEqual(calls[0], (80, 16))

    def test_repeat_real_rows(self):
        """실제 학습 코드로 반복 — 사용 현황에 corrAll 이 있고 5회 모두 학습"""
        from app.core import test_ai_feature_usage as tfu
        t = tfu.TrainRowsTest()
        rows, alarms = t._rows()
        m = {**t._model(), "autoRepeat": 5}
        main = tr.train_rows(m, rows, alarms)
        self.assertIn("corrAll", main["usage"]["features"][0])
        reps = tr.repeat_usages(m, sorted(rows, key=lambda r: r["hour"]), lambda m2, part: tr.train_rows(m2, part, alarms))
        self.assertEqual(len(reps), 5)
        self.assertTrue(all(r is not None for r in reps))


class StoreKeysTest(unittest.TestCase):
    def test_clean(self):
        v, e = st.clean_auto_pick({"include": ["a", "A", "B"], "exclude": ["c"]}, {"A", "B", "C"})
        self.assertEqual((v, e), ({"include": ["A", "B"], "exclude": ["C"]}, {}))
        _v, e = st.clean_auto_pick({"include": ["A"], "exclude": ["A"]}, {"A"})
        self.assertIn("함께", e["autoPick"])
        _v, e = st.clean_auto_pick({"include": ["X"]}, {"A"})
        self.assertIn("없는 지표", e["autoPick"])
        self.assertEqual(st.clean_auto_pick(None, set()), ({"include": [], "exclude": []}, {}))

    def test_split_and_retrain(self):
        stored = {"learning_rate": 0.1, "autoInclude": ["A"], "autoExclude": ["B"]}
        params, _scope = st.split_params("BOOSTING", stored)
        self.assertNotIn("autoInclude", params)
        self.assertEqual(st.auto_pick_of(stored), {"include": ["A"], "exclude": ["B"]})
        base = {"features": ["A"], "params": params, "trainScope": {}}
        self.assertFalse(st.needs_retrain({**base, "autoPick": {"include": []}}, {**base, "autoPick": {"include": ["A"]}}))


class RunAutoPickTest(unittest.TestCase):
    def _clean(self, feats):
        return {"algoType": "BOOSTING", "predKind": "EVENT", "targetId": "T1", "features": feats, "thresholds": [],
                "trainScope": {}, "stateCond": "HOLD", "horizonDays": 1, "params": {},
                "autoPick": {"include": ["DEV_MAX"], "exclude": ["DEV_SLOPE"]}}

    def test_exclude_removed_and_no_writes(self):
        seen = {}

        async def val(b):
            seen["features"] = list(b["features"])
            return self._clean(b["features"])

        usage = {"features": [row("DEV_MEAN", imp=70), row("DEV_STD", imp=30, cw="DEV_MEAN", rho=0.97)]}

        async def job(m, now):
            from datetime import datetime
            return {"usage": usage, "metrics": {}}, None, datetime(2026, 12, 1), datetime(2026, 12, 2)

        from app.core import ai_test_runs as runs
        with mock.patch.object(tr, "_validate_test", side_effect=val), \
                mock.patch("app.core.ai_pred_kinds.EventKind.train_job", side_effect=job), \
                mock.patch.object(runs, "save_run", side_effect=AssertionError("이력 저장 금지")), \
                mock.patch.object(st, "_tx", side_effect=AssertionError("모델 표 쓰기 금지")):
            out = asyncio.run(tr.run_auto_pick({"algoType": "BOOSTING", "features": ["DEV_MEAN", "DEV_STD", "DEV_SLOPE"],
                                                "autoPick": {"exclude": ["dev_slope"]}}))
        self.assertEqual(seen["features"], ["DEV_MEAN", "DEV_STD"])
        self.assertEqual(out["codes"], ["DEV_MEAN", "DEV_MAX"])
        self.assertEqual(out["tried"], 2)
        self.assertEqual(out["repeat"], {"runs": 0, "trained": 0})      # 가짜 학습은 반복 결과 없음
        self.assertFalse(tr._test_lock.locked())

    def test_empty_feature_dropped(self):
        """이 대상에서 값이 없는 지표(벨트 속도 주소 없음 등)는 자동 추천에서만 빼고 학습한다"""
        from app.core import test_ai_feature_usage as tfu
        t = tfu.TrainRowsTest()
        rows, alarms = t._rows()
        for r in rows:
            r["BELT_SPEED"] = None
        m = {**t._model(), "features": list(t._model()["features"]) + ["BELT_SPEED"]}
        with self.assertRaises(tr.NoEval):
            tr.train_rows(m, rows, alarms)
        out = tr.train_rows({**m, "autoDropEmpty": True}, rows, alarms)
        self.assertEqual(out["dropped"], ["BELT_SPEED"])
        self.assertNotIn("BELT_SPEED", out["feats"])

    def test_all_excluded(self):
        with self.assertRaises(st.AiModelError) as c:
            asyncio.run(tr.run_auto_pick({"features": ["A"], "autoPick": {"exclude": ["A"]}}))
        self.assertIn("features", c.exception.fields)


if __name__ == "__main__":
    unittest.main()
