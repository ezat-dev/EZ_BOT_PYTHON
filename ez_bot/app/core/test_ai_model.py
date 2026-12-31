"""추론모델관리 — 서버 검증·상태 규칙·지표 계산·테스트 실행 (DB·수집기 없이)
   python -m unittest app.core.test_ai_model"""
import random
import unittest
from datetime import datetime, timedelta

from app.core import ai_model_engine as eng
from app.core import ai_model_store as st

FEATS = {"DEV_MEAN": "Y", "DEV_STD": "Y", "DEV_SLOPE": "Y", "OUT_MEAN": "N", "ADJ_DIFF": "Y",
         "ALARM_7D": "Y", "BELT_SPEED": "Y", "DOOR_CLOSED": "N"}
TARGETS = {"MESH-01:Q1": "메쉬 · Q1"}


def body(**kw):
    b = {"modelName": "Q1 테스트", "algoType": "RANDOM", "targetId": "MESH-01:Q1", "stateCond": "HOLD",
         "eventTypes": ["PLC_ALARM"], "horizonDays": 7, "features": ["DEV_MEAN", "DEV_STD"],
         "params": {}, "thresholds": [], "useYn": "Y"}
    b.update(kw)
    return b


def check(b, mode="create", existing=None, taken=False):
    return st.validate(b, mode=mode, existing=existing, features=FEATS, targets=TARGETS,
                       name_taken=lambda n, ex: taken)


class ValidateTest(unittest.TestCase):
    def test_ok_defaults(self):
        clean, err = check(body())
        self.assertEqual(err, {})
        self.assertEqual(clean["params"]["n_estimators"], 300)
        self.assertEqual(clean["params"]["class_weight"], "balanced")

    def test_name_required_and_dup(self):
        self.assertIn("modelName", check(body(modelName=" "))[1])
        self.assertIn("modelName", check(body(), taken=True)[1])
        self.assertIn("modelName", check(body(modelName="가" * 101))[1])

    def test_algo_and_target(self):
        self.assertIn("algoType", check(body(algoType="XGB"))[1])
        self.assertIn("targetId", check(body(targetId="X:Y"))[1])

    def test_events_only_for_classifiers(self):
        self.assertIn("eventTypes", check(body(eventTypes=[]))[1])
        self.assertIn("eventTypes", check(body(eventTypes=["DOWNTIME_CONFIRMED"]))[1])
        clean, err = check(body(algoType="ISOLATION", eventTypes=[], horizonDays=None))
        self.assertEqual(err, {})
        self.assertIsNone(clean["horizonDays"])

    def test_horizon_range(self):
        self.assertIn("horizonDays", check(body(horizonDays=0))[1])
        self.assertIn("horizonDays", check(body(horizonDays=31))[1])
        self.assertIn("horizonDays", check(body(horizonDays="1.5"))[1])

    def test_features(self):
        self.assertIn("features", check(body(features=[]))[1])
        self.assertIn("features", check(body(features=["OUT_MEAN"]))[1])
        self.assertIn("features", check(body(features=["NOPE"]))[1])

    def test_params_range_and_unknown(self):
        self.assertIn("params.n_estimators", check(body(params={"n_estimators": 5}))[1])
        self.assertIn("params.n_estimators", check(body(params={"n_estimators": "abc"}))[1])
        self.assertIn("params.learning_rate", check(body(params={"learning_rate": 0.1}))[1])   # 랜덤에는 없는 키
        _, err = check(body(algoType="BOOSTING", params={"learning_rate": 2}))
        self.assertIn("params.learning_rate", err)
        clean, err = check(body(params={"max_depth": ""}))
        self.assertEqual(err, {})
        self.assertIsNone(clean["params"]["max_depth"])

    def test_thresholds(self):
        ok = [{"level": "OBSERVE", "prob": 10}, {"level": "CAUTION", "prob": 25}, {"level": "WARNING", "prob": 50}]
        clean, err = check(body(thresholds=ok))
        self.assertEqual(err, {})
        self.assertEqual([t["prob"] for t in clean["thresholds"]], [10, 25, 50])
        bad = [{"level": "OBSERVE", "prob": 30}, {"level": "CAUTION", "prob": 25}]
        self.assertIn("thresholds.CAUTION.prob", check(body(thresholds=bad))[1])
        self.assertIn("thresholds.OBSERVE.score", check(body(thresholds=[{"level": "OBSERVE", "score": 0.5}]))[1])
        _, err = check(body(algoType="ISOLATION", eventTypes=[], thresholds=[{"level": "OBSERVE", "score": 1.5}]))
        self.assertIn("thresholds.OBSERVE.score", err)

    def test_algo_locked_on_update(self):
        ex = {"modelId": 3, "algoType": "RANDOM"}
        _, err = check(body(algoType="BOOSTING"), mode="update", existing=ex)
        self.assertIn("algoType", err)

    def test_retrain_rules(self):
        a, _ = check(body())
        b = dict(a, thresholds=[{"level": "OBSERVE", "score": None, "prob": 5.0}], useYn="N", description="x")
        self.assertFalse(st.needs_retrain(a, b))                  # E·사용 여부는 즉시 적용
        self.assertTrue(st.needs_retrain(a, dict(a, horizonDays=3)))
        self.assertTrue(st.needs_retrain(a, dict(a, features=["DEV_MEAN"])))
        self.assertTrue(st.needs_retrain(a, dict(a, params=dict(a["params"], n_estimators=100))))

    def test_help_uses_no_tree_word(self):
        for algo in st.ALGOS:
            for p in st.param_spec(algo):
                self.assertNotIn("나무", p["label"] + p["help"])


class TrainScopeTest(unittest.TestCase):
    """학습 데이터 범위(영역 D-2, 요청서 v2 6번 11·시험 15~18)"""

    def test_defaults(self):
        clean, err = check(body())
        self.assertEqual(err, {})
        self.assertEqual(clean["trainScope"], {"train_window_type": "all", "train_window_days": None,
                                               "train_since_date": None, "min_train_rows": 200, "min_events": 5,
                                               "recency_weight": False, "recency_half_life_days": None,
                                               "out_of_range_flag": True})
        iso, err = check(body(algoType="ISOLATION", eventTypes=[], horizonDays=None))
        self.assertEqual(err, {})
        self.assertEqual(set(iso["trainScope"]), {"train_window_type", "train_window_days", "train_since_date",
                                                  "min_train_rows"})

    def test_15_recent_days_required(self):
        _, err = check(body(trainScope={"train_window_type": "recent_days"}))
        self.assertIn("trainScope.train_window_days", err)
        _, err = check(body(trainScope={"train_window_type": "recent_days", "train_window_days": 6}))
        self.assertIn("trainScope.train_window_days", err)
        clean, err = check(body(trainScope={"train_window_type": "recent_days", "train_window_days": 90}))
        self.assertEqual(err, {})
        self.assertEqual(clean["trainScope"]["train_window_days"], 90)

    def test_16_value_must_match_type(self):
        _, err = check(body(trainScope={"train_window_type": "all", "train_since_date": "2026-12-01"}))
        self.assertIn("trainScope.train_since_date", err)
        _, err = check(body(trainScope={"train_window_type": "since_date", "train_window_days": 30,
                                        "train_since_date": "2026-12-01"}))
        self.assertIn("trainScope.train_window_days", err)

    def test_since_date_rules(self):
        from datetime import date
        self.assertIn("trainScope.train_since_date", st.clean_scope("RANDOM", {"train_window_type": "since_date"})[1])
        _, err = st.clean_scope("RANDOM", {"train_window_type": "since_date", "train_since_date": "2026-12-23"},
                                today=date(2026, 12, 22))
        self.assertIn("trainScope.train_since_date", err)                         # 미래 날짜
        out, err = st.clean_scope("RANDOM", {"train_window_type": "since_date", "train_since_date": "2026-12-22"},
                                  today=date(2026, 12, 22))
        self.assertEqual(err, {})
        self.assertEqual(out["train_since_date"], "2026-12-22")

    def test_17_isolation_rejects_classifier_items(self):
        for k, v in (("min_events", 5), ("recency_weight", True), ("out_of_range_flag", False),
                     ("recency_half_life_days", 30)):
            _, err = check(body(algoType="ISOLATION", eventTypes=[], horizonDays=None, trainScope={k: v}))
            self.assertIn(f"trainScope.{k}", err, k)
        _, err = check(body(trainScope={"nope": 1}))
        self.assertIn("trainScope.nope", err)

    def test_half_life_only_with_weight(self):
        _, err = check(body(trainScope={"recency_weight": True}))
        self.assertIn("trainScope.recency_half_life_days", err)                   # 사용이면 필수
        _, err = check(body(trainScope={"recency_weight": False, "recency_half_life_days": 30}))
        self.assertIn("trainScope.recency_half_life_days", err)                   # 미사용인데 값
        clean, err = check(body(trainScope={"recency_weight": True, "recency_half_life_days": 60}))
        self.assertEqual(err, {})
        self.assertEqual(clean["trainScope"]["recency_half_life_days"], 60)

    def test_min_rows_range(self):
        self.assertIn("trainScope.min_train_rows", check(body(trainScope={"min_train_rows": 0}))[1])
        self.assertIn("trainScope.min_train_rows", check(body(trainScope={"min_train_rows": 1000001}))[1])
        self.assertIn("trainScope.min_events", check(body(trainScope={"min_events": "x"}))[1])

    def test_18_scope_change_needs_retrain(self):
        a, _ = check(body())
        b, _ = check(body(trainScope={"train_window_type": "recent_days", "train_window_days": 180}))
        self.assertTrue(st.needs_retrain(a, b))
        self.assertFalse(st.needs_retrain(a, dict(a)))

    def test_split_roundtrip(self):
        """저장(params_json 에 합침) → 불러오기(나눔) 뒤 같은 값이면 재학습 필요가 아니다"""
        a, _ = check(body(trainScope={"recency_weight": True, "recency_half_life_days": 45}))
        stored = {**a["params"], **a["trainScope"]}
        params, scope = st.split_params("RANDOM", stored)
        self.assertEqual(params, a["params"])
        self.assertEqual(scope, a["trainScope"])
        old_params, old_scope = st.split_params("RANDOM", dict(a["params"]))     # v1 때 저장된 모델(범위 키 없음)
        base, _ = check(body())
        self.assertEqual(old_scope, base["trainScope"])


class EngineTest(unittest.TestCase):
    def _series(self, hours=72, seed=1):
        rnd = random.Random(seed)
        t0 = datetime(2026, 12, 14).timestamp()
        pv, sv, adj, sp = [], [], [], []
        for i in range(hours * 12):
            t = t0 + i * 300
            bad = (i // 12) % 10 == 9                       # 열 시간마다 한 시간 흔들림
            pv.append((t, 850 + rnd.gauss(0, 3 if bad else 0.3)))
            sv.append((t, 850))
            adj.append((t, 865 + rnd.gauss(0, 0.3)))
            sp.append((t, 30 + rnd.gauss(0, 0.05)))
        alarms = [datetime(2026, 12, 14) + timedelta(hours=h + 1, minutes=10) for h in range(hours) if h % 10 == 9]
        return pv, sv, adj, sp, alarms

    def test_build_hourly(self):
        pv, sv, adj, sp, alarms = self._series(24)
        rows = eng.build_hourly(pv, sv, adj, sp, alarms)
        self.assertEqual(len(rows), 24)
        self.assertTrue(all(r["state"] == "HOLD" for r in rows))
        self.assertAlmostEqual(rows[0]["ADJ_DIFF"], -15, delta=1)
        self.assertGreater(rows[9]["DEV_STD"], rows[0]["DEV_STD"] * 3)
        self.assertEqual(rows[10]["alarmCount"], 1)

    def test_alarm_features_past_only(self):
        h = datetime(2026, 12, 14, 12)
        al = sorted([h - timedelta(minutes=30), h - timedelta(hours=24), h - timedelta(hours=30),
                     h + timedelta(minutes=5)])                                    # 마지막은 미래 → 빼야 함
        f = eng.alarm_features(al, h, 24)
        self.assertEqual(f["ALARM_1H"], 1)
        self.assertEqual(f["ALARM_24H"], 2)                                        # 30분 전 + 정확히 24시간 전
        self.assertEqual(f["ALARM_7D"], 3)
        self.assertAlmostEqual(f["ALARM_DECAY"], 0.5 ** (0.5 / 24) + 0.5 + 0.5 ** (30 / 24), places=6)
        self.assertAlmostEqual(f["SINCE_LAST_ALARM"], 0.5)
        none = eng.alarm_features([], h)
        self.assertEqual((none["ALARM_DECAY"], none["SINCE_LAST_ALARM"]), (0, 168.0))

    def test_state_and_slope(self):
        t0 = datetime(2026, 12, 14).timestamp()
        pv = [(t0 + i * 300, 800 + i) for i in range(12)]
        sv = [(t0 + i * 300, 800 + i * 2) for i in range(12)]
        r = eng.build_hourly(pv, sv)[0]
        self.assertEqual(r["state"], "RISE")
        self.assertAlmostEqual(eng._slope([(t0, 0), (t0 + 1800, 1)]), 2.0)

    def test_labels(self):
        rows = [{"hour": datetime(2026, 12, 14, h)} for h in range(3)]
        eng.add_labels(rows, [datetime(2026, 12, 14, 2, 30)], 1)
        self.assertEqual([r["label"] for r in rows], [0, 1, 0])

    def _run(self, algo):
        pv, sv, adj, sp, alarms = self._series(120)
        rows = eng.build_hourly(pv, sv, adj, sp, alarms)
        c = {"algo": algo, "params": st.clean_params(algo, {"n_estimators": 50} if algo != "BOOSTING" else {})[0],
             "thresholds": [], "features": ["DEV_MEAN", "DEV_STD", "ADJ_DIFF"], "state": "HOLD",
             "trainFrom": datetime(2026, 12, 14), "trainTo": datetime(2026, 12, 17),
             "testFrom": datetime(2026, 12, 17), "testTo": datetime(2026, 12, 19), "labelHours": 1, "minAlarms": 1}
        return eng.run_on_rows(c, rows, alarms)

    def test_isolation_flags_noisy_hours(self):
        r = self._run("ISOLATION")
        self.assertEqual(len(r["features"]), 3)
        t0 = datetime(2026, 12, 14)
        idx = lambda x: int((datetime.strptime(x["t"], "%Y-%m-%d %H:%M") - t0).total_seconds() // 3600)
        noisy = [x["v"] for x in r["timeline"] if idx(x) % 10 == 9]
        calm = [x["v"] for x in r["timeline"] if idx(x) % 10 != 9]
        self.assertTrue(r["exampleThresholds"])
        self.assertGreater(min(noisy), max(calm))
        std = next(f for f in r["features"] if f["code"] == "DEV_STD")
        self.assertGreater(std["importance"], 30)

    def test_classifiers_learn_label(self):
        for algo in ("RANDOM", "BOOSTING"):
            r = self._run(algo)
            self.assertIn("auc", r["metrics"], algo)
            self.assertGreater(r["metrics"]["auc"], 0.8, algo)

    def test_missing_speed_feature(self):
        pv, sv, adj, sp, alarms = self._series(48)
        rows = eng.build_hourly(pv, sv, adj, None, alarms)
        c = {"algo": "ISOLATION", "params": st.clean_params("ISOLATION", {})[0], "thresholds": [],
             "features": ["BELT_SPEED"], "state": "HOLD", "trainFrom": datetime(2026, 12, 14),
             "trainTo": datetime(2026, 12, 15), "testFrom": datetime(2026, 12, 15), "testTo": datetime(2026, 12, 16),
             "labelHours": 1, "minAlarms": 1}
        with self.assertRaises(st.AiModelError):
            eng.run_on_rows(c, rows, alarms)

    def test_stop_hours_marked(self):
        """벨트수리·버너교체처럼 값이 0인 시간은 STOP, 재가동 뒤 N시간은 restart"""
        pv, sv, adj, sp, alarms = self._series(12)
        stop_h = range(3 * 12, 5 * 12)                          # 3~4시: 현재값 0
        pv = [(t, 0.0) if i in stop_h else (t, v) for i, (t, v) in enumerate(pv)]
        sp = [(t, 0.0) if 8 * 12 <= i < 8 * 12 + 3 else (t, v) for i, (t, v) in enumerate(sp)]  # 8시 일부: 벨트 0
        rows = eng.build_hourly(pv, sv, adj, sp, alarms)
        self.assertEqual([r["hour"].hour for r in rows if r["state"] == "STOP"], [3, 4, 8])
        self.assertEqual(rows[3]["stopBy"], "현재값 0")
        self.assertEqual(rows[8]["stopBy"], "벨트 속도 0")
        self.assertNotIn("DEV_MEAN", rows[3])
        eng.mark_restart(rows, 2)
        self.assertEqual([r["hour"].hour for r in rows if r.get("restart")], [5, 6, 9, 10])
        eng.mark_restart(rows, 0)
        self.assertFalse(any(r.get("restart") for r in rows))

    def test_stop_hours_excluded_from_result(self):
        pv, sv, adj, sp, alarms = self._series(120)
        t0 = datetime(2026, 12, 14).timestamp()
        zero = lambda t: datetime(2026, 12, 17, 10) <= datetime.fromtimestamp(t) < datetime(2026, 12, 17, 14)
        pv = [(t, 0.0) if zero(t) else (t, v) for t, v in pv]
        rows = eng.build_hourly(pv, sv, adj, sp, alarms)
        c = {"algo": "ISOLATION", "params": st.clean_params("ISOLATION", {"n_estimators": 50})[0], "thresholds": [],
             "features": ["DEV_MEAN", "DEV_STD"], "state": "HOLD", "trainFrom": datetime(2026, 12, 14),
             "trainTo": datetime(2026, 12, 17), "testFrom": datetime(2026, 12, 17), "testTo": datetime(2026, 12, 19),
             "labelHours": 1, "minAlarms": 1, "restartHours": 2}
        r = eng.run_on_rows(c, rows, alarms)
        ts = {x["t"] for x in r["timeline"]}
        self.assertNotIn("2026-12-17 11:00", ts)
        self.assertNotIn("2026-12-17 15:00", ts)                # 재가동 직후
        self.assertIn("2026-12-17 16:00", ts)
        self.assertEqual(r["metrics"]["stopHoursTest"], 4)
        self.assertEqual(r["metrics"]["restartHoursTest"], 2)
        self.assertEqual([x["kind"] for x in r["excluded"]], ["STOP"] * 4 + ["RESTART"] * 2)

    def test_restart_hours_validation(self):
        body = {"algoType": "ISOLATION", "features": ["DEV_MEAN"], "stateCond": "HOLD",
                "test": {"trainFrom": "2026-12-14 00:00", "trainTo": "2026-12-16 00:00",
                         "testFrom": "2026-12-16 00:00", "testTo": "2026-12-17 00:00", "restartHours": 30}}
        with self.assertRaises(st.AiModelError) as cm:
            eng._clean_test(body)
        self.assertIn("test.restartHours", cm.exception.fields)

    def test_level_of(self):
        ths = [("OBSERVE", 10), ("CAUTION", 25), ("WARNING", 50)]
        self.assertIsNone(eng.level_of(5, ths))
        self.assertEqual(eng.level_of(25, ths), "CAUTION")
        self.assertEqual(eng.level_of(99, ths), "WARNING")


if __name__ == "__main__":
    unittest.main()


class PredKindTest(unittest.TestCase):
    """통합 요청서 2단계 A — 예측 종류 틀 (A2~A6)"""

    def test_registry(self):
        from app.core import ai_pred_kinds as K
        self.assertEqual(K.get(None).code, "EVENT")                       # 비어 있으면(예전 모델) 문제 발생 예측
        self.assertEqual(K.get(" event ").code, "EVENT")
        self.assertIsNone(K.get("NOPE"))
        self.assertTrue(K.get("VALUE").available)                         # 12-29 파트 4 — 값 예측 구현(부스팅만)
        self.assertEqual([(x["code"], x["available"], x["algos"]) for x in K.spec()],
                         [("EVENT", True, ["ISOLATION", "RANDOM", "BOOSTING"]), ("VALUE", True, ["BOOSTING"])])
        self.assertEqual(st.defaults("BOOSTING")["predKindDefault"], "EVENT")

    def test_validate_create(self):
        clean, err = check(body(algoType="BOOSTING"))
        self.assertEqual((err, clean["predKind"]), ({}, "EVENT"))           # 안 보내면 문제 발생 예측
        self.assertEqual(check(body(algoType="BOOSTING", predKind="EVENT"))[0]["predKind"], "EVENT")
        err = check(body(algoType="BOOSTING", predKind="VALUE"))[1]              # 값 예측: 제품 대상이라 온도 존은 거부
        self.assertNotIn("predKind", err)
        self.assertIn("targetId", err)
        self.assertIn("부스팅", check(body(algoType="RANDOM", predKind="VALUE"))[1]["predKind"])
        self.assertIn("predKind", check(body(algoType="BOOSTING", predKind="XX"))[1])

    def test_locked_on_update(self):                                         # A4
        ex = {"modelId": 3, "algoType": "BOOSTING", "predKind": "EVENT"}
        clean, err = check(body(algoType="BOOSTING"), mode="update", existing=ex)
        self.assertEqual((err, clean["predKind"]), ({}, "EVENT"))
        self.assertIn("predKind", check(body(algoType="BOOSTING", predKind="VALUE"), mode="update", existing=ex)[1])
        clean, err = check(body(algoType="BOOSTING"), mode="update", existing={"modelId": 4, "algoType": "BOOSTING"})
        self.assertEqual(clean["predKind"], "EVENT")                        # 컬럼 생기기 전 모델

    def test_engine_same_result_with_or_without_kind(self):                  # A5
        t = EngineTest()
        outs = []
        for pk in (None, "EVENT"):
            pv, sv, adj, sp, alarms = t._series(120)
            rows = eng.build_hourly(pv, sv, adj, sp, alarms)
            c = {"algo": "BOOSTING", "params": st.clean_params("BOOSTING", {})[0], "thresholds": [],
                 "features": ["DEV_MEAN", "DEV_STD", "ADJ_DIFF"], "state": "HOLD",
                 "trainFrom": datetime(2026, 12, 14), "trainTo": datetime(2026, 12, 17),
                 "testFrom": datetime(2026, 12, 17), "testTo": datetime(2026, 12, 19), "labelHours": 1, "minAlarms": 1}
            if pk:
                c["predKind"] = pk
            outs.append(eng.run_on_rows(c, rows, alarms))
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(outs[0]["predKind"], "EVENT")

    def test_engine_rejects_value_kind(self):
        with self.assertRaises(eng.EngineError) as cm:     # 값 예측은 시간 행 테스트 실행을 쓰지 않는다
            eng.run_on_rows({"algo": "BOOSTING", "features": ["DEV_MEAN"], "predKind": "VALUE"}, [], [])
        self.assertIn("값 예측", cm.exception.message)

    def test_kind_branches_stay_in_kind_module(self):                        # A6
        import inspect
        from app.core import ai_model_train as tr, ai_model_runner as rn
        for mod in (eng, st, tr, rn):
            src = inspect.getsource(mod)
            for bad in ('== "EVENT"', "== 'EVENT'", '== "VALUE"', "== 'VALUE'"):
                self.assertNotIn(bad, src, mod.__name__)


class CheckTrainableTest(unittest.TestCase):
    """통합 요청서 3단계 B-3 — 저장 전 학습 가능 여부 점검 (B11~B18 중 서버 쪽)
       12-31: 부스팅은 파라미터별 지표(대상 = 지표의 설비) — 지표 목록(apf.catalog)을 시험값으로 바꾼다."""
    PF = ["DEV_MEAN@F:Z1", "DEV_STD@F:Z1", "DEV_SLOPE@F:Z1"]

    def setUp(self):
        from unittest import mock
        from app.core import ai_param_features as apf
        cat = {"facilities": [{"facCode": "F", "items": []}, {"facCode": "G", "items": []}],
               "byCode": {c: {"collected": True, "facCode": c.split("@")[1].split(":")[0]}
                          for c in self.PF + ["DEV_MEAN@G:Z1"]}}
        async def catalog(*_a, **_k):
            return cat
        p = mock.patch.object(apf, "catalog", catalog)
        p.start()
        self.addCleanup(p.stop)

    @classmethod
    def _rows(cls, alarm_hours, n=240, state="HOLD"):
        t0 = datetime(2026, 12, 1)
        return [{"hour": t0 + timedelta(hours=i), "state": state, "DEV_MEAN": 0.1, "DEV_STD": 0.2, "DEV_SLOPE": 0.0,
                 **{c: v for c, v in zip(cls.PF, (0.1, 0.2, 0.0))},
                 "alarmCount": 1 if i in alarm_hours else 0} for i in range(n)]

    def _body(self, **kw):
        b = {"algoType": "BOOSTING", "predKind": "EVENT", "stateCond": "HOLD",
             "eventTypes": ["PLC_ALARM"], "horizonDays": 1, "features": list(self.PF),
             "trainScope": {"train_window_type": "all", "min_train_rows": 200, "min_events": 5}}
        b.update(kw)
        return b

    def _run(self, body, rows, delay=0.0):
        import asyncio
        from unittest import mock
        eng._check_cache.clear()
        master = [{"code": c, "collected": True} for c in ("DEV_MEAN", "DEV_STD", "DEV_SLOPE")]
        async def targets(*_a, **_k):
            return [{"targetId": "F:Z1"}]
        async def load(*_a, **_k):
            if delay:
                await asyncio.sleep(delay)
            return [dict(r) for r in rows], {}, []
        with mock.patch.object(st, "feature_master", return_value=master), \
             mock.patch.object(st, "targets", targets), mock.patch.object(eng, "load_rows", load):
            return asyncio.run(eng.check_trainable(body, now=datetime(2026, 12, 11)))

    def test_count_events_merges_consecutive_hours(self):                    # B14
        rows = self._rows({3, 4, 5, 10, 20, 21})
        self.assertEqual(eng.count_events(rows), 3)                          # 3~5시 = 1건, 10시, 20~21시 = 1건
        self.assertEqual(eng.count_events([]), 0)
        # 중간 시간이 빠져(정지 등) 두 시간 넘게 떨어지면 다른 건
        gap = [r for r in self._rows({3, 5}) if r["hour"].hour != 4]
        self.assertEqual(eng.count_events(gap), 2)

    def test_verdicts(self):                                                 # B11·B12·B13
        many = {i * 10 for i in range(8)}                                    # 떨어진 알람 8건
        r = self._run(self._body(), self._rows(many))
        # 12-28: 마지막 예측 기간(1일 = 24시간)은 정답을 몰라 학습과 같게 뺀다 → 240 - 24
        self.assertEqual((r["verdict"], r["rows"], r["events"], r["minRows"], r["minEvents"]), ("OK", 216, 8, 200, 5))
        r = self._run(self._body(), self._rows({1, 2, 3, 50}))
        self.assertEqual((r["verdict"], r["events"]), ("LACK_EVENTS", 2))
        r = self._run(self._body(), self._rows(many, n=120))
        self.assertEqual((r["verdict"], r["rows"], r["minRows"]), ("LACK_ROWS", 120, 200))
        # 기준 숫자는 화면 설정값을 따른다
        r = self._run(self._body(trainScope={"train_window_type": "all", "min_train_rows": 100, "min_events": 2}),
                      self._rows({1, 2, 3, 50}, n=120))
        self.assertEqual(r["verdict"], "OK")

    def test_usable_rows_same_as_training(self):
        rows = self._rows({1}, n=30) + self._rows(set(), n=5, state="RISE")
        rows[0]["state"] = "STOP"
        rows[1]["restart"] = True
        rows[2]["DEV_STD"] = None
        self.assertEqual(len(eng.usable_rows(rows, "HOLD", ["DEV_MEAN", "DEV_STD"])), 27)

    def test_timeout_is_unknown(self):                                       # B16
        from unittest import mock
        with mock.patch.object(eng, "CHECK_TIMEOUT_SEC", 0.05):
            r = self._run(self._body(), self._rows({1}), delay=0.5)
        self.assertEqual(r["verdict"], "UNKNOWN")
        self.assertNotIn("rows", r)

    def test_collector_error_is_unknown_without_details(self):               # B16
        import asyncio
        from unittest import mock
        eng._check_cache.clear()
        async def targets(*_a, **_k):
            return [{"targetId": "F:Z1"}]
        async def boom(*_a, **_k):
            raise RuntimeError("http://10.0.0.1/secret SELECT * FROM x")
        with mock.patch.object(st, "feature_master", return_value=[{"code": "DEV_MEAN", "collected": True}]), \
             mock.patch.object(st, "targets", targets), mock.patch.object(eng, "load_rows", boom), \
             self.assertLogs("ai_models", level="ERROR"):
            r = asyncio.run(eng.check_trainable(self._body(features=["DEV_MEAN@F:Z1"])))
        self.assertEqual(r, {"verdict": "UNKNOWN", "reason": "error"})

    def test_required_inputs(self):                                          # B17 (서버도 거부)
        for kw, field in (({"features": []}, "features"), ({"eventTypes": []}, "eventTypes")):
            with self.assertRaises(eng.EngineError) as cm:
                self._run(self._body(**kw), self._rows(set()))
            self.assertIn(field, cm.exception.fields)
        with self.assertRaises(eng.EngineError) as cm:       # 12-31 설비가 섞이면 거부
            self._run(self._body(features=["DEV_MEAN@F:Z1", "DEV_MEAN@G:Z1"]), self._rows(set()))
        self.assertIn("섞여", cm.exception.fields["features"])
        with self.assertRaises(eng.EngineError) as cm:       # 예전 방식(랜덤): 없는 대상
            self._run(self._body(algoType="RANDOM", targetId="X:Y", features=["DEV_MEAN"]), self._rows(set()))
        self.assertIn("targetId", cm.exception.fields)
        with self.assertRaises(eng.EngineError):
            self._run(self._body(predKind="VALUE"), self._rows(set()))

    def test_cache(self):
        import asyncio
        from unittest import mock
        calls = []
        async def targets(*_a, **_k):
            return [{"targetId": "F:Z1"}]
        async def load(*_a, **_k):
            calls.append(1)
            return self._rows({1}), {}, []
        eng._check_cache.clear()
        with mock.patch.object(st, "feature_master", return_value=[{"code": c, "collected": True} for c in ("DEV_MEAN", "DEV_STD", "DEV_SLOPE")]), \
             mock.patch.object(st, "targets", targets), mock.patch.object(eng, "load_rows", load):
            a = asyncio.run(eng.check_trainable(self._body()))
            b = asyncio.run(eng.check_trainable(self._body()))
            c = asyncio.run(eng.check_trainable(self._body(stateCond="RISE")))
        self.assertEqual((a["cached"], b["cached"], c["cached"], len(calls)), (False, True, False, 2))

    def test_range(self):
        now = datetime(2026, 12, 28, 13, 40)
        self.assertEqual(eng.check_range({"train_window_type": "all"}, now),
                         (datetime(2026, 9, 29, 13), datetime(2026, 12, 28, 13)))          # 전체 = 최근 90일까지
        self.assertEqual(eng.check_range({"train_window_type": "recent_days", "train_window_days": 7}, now)[0],
                         datetime(2026, 12, 21, 13))
        self.assertEqual(eng.check_range({"train_window_type": "since_date", "train_since_date": "2026-12-01"}, now)[0],
                         datetime(2026, 12, 1))
        self.assertEqual(eng.check_range({"train_window_type": "since_date", "train_since_date": "2020-01-01"}, now)[0],
                         datetime(2026, 9, 29, 13))

    def test_read_only(self):                                                # B18 — 점검 경로에 쓰기 없음
        import inspect
        src = "".join(inspect.getsource(f) for f in (eng.check_trainable, eng._check, eng._clean_check, eng.check_range,
                                                       eng.count_events, eng.usable_rows, eng.load_rows, eng._alarms))
        for word in ("INSERT", "UPDATE ", "DELETE", "execute_write", "_tx(", "commit"):
            self.assertNotIn(word, src)

    def test_value_kind_trainable(self):                # 12-29 파트 4 — 값 예측은 배치 수 기준
        from app.core import ai_pred_kinds as K
        self.assertEqual(K.get("VALUE").trainable({"minRows": 2}, [1])["verdict"], "LACK_ROWS")
        self.assertEqual(K.get("VALUE").trainable({"minRows": 2}, [1, 2])["verdict"], "OK")
