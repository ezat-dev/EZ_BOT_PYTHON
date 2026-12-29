"""
test_ai_value.py — 값 예측(경도) 파트 4 단계 5a·5b·5c 시험 (DB·수집기 없이 — 순수 함수만)
  ⚠️ 여기서 쓰는 배치 값은 시험 코드 안의 시험값이며 DB 에 넣지 않는다(사용자 결정 12-29: 합성 학습 데이터 금지는 DB 기준).
  실행: cd ez_bot && PYTHONPATH=. ../venv/Scripts/python.exe -m unittest app.core.test_ai_value
"""
import unittest
from datetime import datetime, timedelta

from app.core import ai_model_store as store
from app.core import ai_value_data as vd
from app.core import ai_value_runner as vr
from app.core import ai_value_status as vs
from app.core import ai_value_train as vt

T0 = datetime(2026, 12, 1, 8, 0)
CM = [{"col_name": "temp_val_001", "col_comment": "침탄 현재값", "col_unit": "℃"},
      {"col_name": "temp_val_002", "col_comment": "침탄 설정값", "col_unit": "℃"},
      {"col_name": "temp_val_005", "col_comment": "CP 현재값", "col_unit": "%C"},
      {"col_name": "bad;drop", "col_comment": "이상한 칸 현재값"}]
F_MEAN, F_DEV, F_REACH = "B_MEAN:TEMP_VAL_001", "B_DEV:TEMP_VAL_001", "B_REACH:TEMP_VAL_001"


def _batches(n, feats=(F_MEAN, vd.DUR)):
    """시험값 배치 n건 — 조건(침탄 평균)이 높을수록 경도가 높게(정해진 식 + 작은 흔들림)"""
    out = []
    for i in range(n):
        x = {F_MEAN: 850.0 + (i * 7) % 11, vd.DUR: 200.0 + (i * 3) % 5}
        y = 50.0 + 0.3 * (x[F_MEAN] - 850.0) + ((i * 13) % 7 - 3) * 0.05
        s = T0 + timedelta(hours=5 * i)
        out.append({"workCode": f"W{i:04d}", "lotNo": f"L{i}", "start": s, "end": s + timedelta(hours=4),
                    "y": round(y, 2), "x": {f: x[f] for f in feats}, "cover": 1.0})
    return out


def _model(feats=(F_MEAN, vd.DUR), min_rows=50):
    return {"features": list(feats), "trainScope": {"min_train_rows": min_rows},
            "params": store.clean_params("BOOSTING", {})[0], "value": {"measure": "SURF"}, "targetId": "BATCH-01:P1"}


SPEC = {"lo": 52.0, "hi": 58.0, "unit": "HRC", "text": "HRC 52~58"}


class CatalogTest(unittest.TestCase):
    def test_pairs_and_methods(self):
        cat = vd.catalog_of(CM, {"temp_val_001": True, "temp_val_005": False}, None)
        codes = {c["code"]: c for c in cat}
        self.assertIn(F_DEV, codes)                       # 설정값 칸이 있어 평균 편차·도달 시간 있음
        self.assertIn(F_REACH, codes)
        self.assertIn("B_MEAN:TEMP_VAL_005", codes)
        self.assertNotIn("B_DEV:TEMP_VAL_005", codes)     # CP 는 설정값 칸이 없음
        self.assertFalse(codes["B_MEAN:TEMP_VAL_005"]["hasData"])
        self.assertEqual(codes[F_MEAN]["name"], "침탄 평균")
        self.assertEqual(codes[F_REACH]["unit"], "분")
        self.assertIn(vd.DUR, codes)
        self.assertFalse(any("BAD" in c for c in codes))   # 형식이 틀린 칸 이름은 버린다(SQL 에 넣지 않음)
        self.assertTrue(codes[F_MEAN]["recommended"] and not codes["B_MAX:TEMP_VAL_001"]["recommended"])


class SummarizeTest(unittest.TestCase):
    def setUp(self):
        self.cat = {c["code"]: c for c in vd.catalog_of(CM)}
        self.b = {"start": T0, "end": T0 + timedelta(minutes=10)}
        self.ts, self.rows = [], []
        for k in range(11):        # 1분 간격 11점, 설정 850, 처음 4분은 낮게(승온)
            t = T0 + timedelta(minutes=k)
            pv = 800.0 + 15 * k if k < 4 else 851.0
            self.ts.append(t.timestamp())
            self.rows.append({"temp_val_001": pv, "temp_val_002": 850.0, "temp_val_005": None})

    def test_methods(self):
        feats = [F_MEAN, "B_MAX:TEMP_VAL_001", "B_MIN:TEMP_VAL_001", "B_STD:TEMP_VAL_001", F_DEV, F_REACH, vd.DUR,
                 "B_MEAN:TEMP_VAL_005"]
        s = vd.summarize(self.b, self.ts, self.rows, feats, self.cat)
        x = s["x"]
        pvs = [r["temp_val_001"] for r in self.rows]
        self.assertAlmostEqual(x[F_MEAN], round(sum(pvs) / len(pvs), 4))
        self.assertEqual(x["B_MAX:TEMP_VAL_001"], 851.0)
        self.assertEqual(x["B_MIN:TEMP_VAL_001"], 800.0)
        self.assertGreater(x["B_STD:TEMP_VAL_001"], 0)
        self.assertAlmostEqual(x[F_DEV], round(sum(p - 850 for p in pvs) / len(pvs), 4))
        self.assertEqual(x[F_REACH], 3.0)           # 3분째 845 → |845−850| ≤ 8.5 (설정값 1%)
        self.assertEqual(x[vd.DUR], 10.0)
        self.assertIsNone(x["B_MEAN:TEMP_VAL_005"])  # 값이 없는 칸
        self.assertEqual(s["cover"], 1.0)

    def test_scale_and_cover(self):
        s = vd.summarize(self.b, self.ts, self.rows, [F_MEAN], self.cat, {"temp_val_001": 2.0})
        self.assertGreater(s["x"][F_MEAN], 1600)     # 배율 적용
        few = vd.summarize(self.b, self.ts[:3], self.rows[:3], [F_MEAN, vd.DUR], self.cat)
        self.assertLess(few["cover"], vd.MIN_COVER)
        self.assertIsNone(few["x"][F_MEAN])          # 기록이 배치 시간의 절반이 안 되면 만들지 않음
        self.assertEqual(few["x"][vd.DUR], 10.0)     # 작업 시간은 온도 기록과 무관

    def test_never_reached(self):
        rows = [{"temp_val_001": 700.0, "temp_val_002": 850.0} for _ in self.rows]
        s = vd.summarize(self.b, self.ts, rows, [F_REACH], self.cat)
        self.assertEqual(s["x"][F_REACH], 10.0)       # 끝까지 못 들면 배치 시간 전체


class ClassifyTest(unittest.TestCase):
    def test_exclusions(self):
        bs = _batches(6)
        bs[0]["y"] = None                     # 정답 없음 (V5)
        bs[1]["cover"] = 0.1                  # 온도 기록 부족
        bs[2]["x"][F_MEAN] = None             # 고른 지표 값 없음
        bs.reverse()
        r = vd.classify(bs, [F_MEAN, vd.DUR])
        c = r["counts"]
        self.assertEqual((c["total"], c["labeled"], c["usable"], c["NO_LABEL"], c["NO_TEMP"], c["NO_VALUE"]), (6, 5, 3, 1, 1, 1))
        ends = [b["end"] for b in r["usable"]]
        self.assertEqual(ends, sorted(ends))  # 작업 종료 순서
        self.assertIn("정답(최종 경도) 없음 1건", vd.exclude_text(c))

    def test_dur_only_ignores_cover(self):
        bs = _batches(2, feats=(vd.DUR,))
        bs[0]["cover"] = 0.0
        self.assertEqual(vd.classify(bs, [vd.DUR])["counts"]["usable"], 2)


class SplitTrainTest(unittest.TestCase):
    def test_split_counts(self):
        self.assertEqual(vt.split_counts(200), (140, 30, 30))
        self.assertEqual(vt.split_counts(3), (1, 1, 1))
        with self.assertRaises(vt.NoEvalValue):
            vt.split_counts(2)

    def test_train_time_order_and_saved(self):
        data = vd.classify(_batches(80), [F_MEAN, vd.DUR])
        r = vt.train_rows(_model(), data, SPEC, {F_MEAN: "침탄 평균", vd.DUR: "작업 시간"})
        m = r["metrics"]
        self.assertEqual((m["trainRows"], m["validRows"], m["testRows"]), (56, 12, 12))
        # V7 시간순: 시험 구간이 가장 최근, 학습 끝 < 시험 시작
        self.assertLess(r["period"]["trainTo"], r["period"]["validFrom"])
        tested = [x["w"] for x in r["valid"]["rows"]]
        self.assertEqual(tested, [f"W{i:04d}" for i in range(68, 80)])
        # V4 함께 저장되는 것: 입력 항목 순서·범위, 사용 현황, 시험 결과, 규격
        self.assertEqual(r["input"]["features"], [F_MEAN, vd.DUR])
        self.assertIn(F_MEAN, r["input"]["ranges"])
        self.assertEqual(r["input"]["kind"], "VALUE")
        self.assertEqual(r["usage"]["kind"], "VALUE")
        self.assertEqual(r["usage"]["rowWord"], "배치")
        self.assertEqual(r["valid"]["spec"]["lo"], 52.0)
        self.assertLess(m["mae"], 1.0)                 # 식이 있는 시험값이라 맞힌다
        top = r["usage"]["features"][0]
        self.assertEqual(top["code"], F_MEAN)
        self.assertTrue(top["used"])
        self.assertIsNone(r["usage"]["events"])
        self.assertIn("시험 평균 오차", vt.note(m))

    def test_reproducible(self):
        """V8 같은 입력·같은 결과 고정값 → 같은 결과"""
        def run():
            r = vt.train_rows(_model(), vd.classify(_batches(80), [F_MEAN, vd.DUR]), SPEC, {})
            return r["valid"]["rows"], r["usage"], r["metrics"]
        self.assertEqual(run(), run())

    def test_too_few(self):
        """V6 최소 미만 → 평가 불가와 사유(제외 건수 포함)"""
        bs = _batches(30)
        bs[0]["y"] = None
        with self.assertRaises(vt.NoEvalValue) as cm:
            vt.train_rows(_model(min_rows=50), vd.classify(bs, [F_MEAN, vd.DUR]), SPEC, {})
        msg = str(cm.exception)
        self.assertIn("29건으로 최소 50건보다 적습니다", msg)
        self.assertIn("정답(최종 경도) 없음 1건", msg)

    def test_early_stop_uses_valid(self):
        data = vd.classify(_batches(80), [F_MEAN, vd.DUR])
        r = vt.train_rows(_model(), data, SPEC, {})
        self.assertGreater(r["metrics"]["iterations"], 0)
        self.assertIsNotNone(r["metrics"]["validMae"])


class ValidateTest(unittest.TestCase):
    CTX = {"targets": {"BATCH-01:P1": ["SURF", "CORE"]},
           "features": {"BATCH-01": {F_MEAN: True, vd.DUR: True, "B_MEAN:TEMP_VAL_005": False}}}

    def _v(self, body, mode="create", existing=None):
        b = {"modelName": "값 시험", "algoType": "BOOSTING", "predKind": "VALUE", "targetId": "BATCH-01:P1",
             "value": {"measure": "SURF"}, "features": [F_MEAN, vd.DUR], "params": {}, "trainScope": {}, **body}
        return store.validate(b, mode=mode, existing=existing, features={}, targets={}, name_taken=lambda *_: False,
                              value=self.CTX)

    def test_ok(self):
        clean, err = self._v({})
        self.assertEqual(err, {})
        self.assertEqual(clean["value"], {"measure": "SURF"})
        self.assertEqual((clean["stateCond"], clean["eventTypes"], clean["horizonDays"]), ("HOLD", [], None))
        self.assertEqual(clean["thresholds"], [])     # 여유선 없이 저장(학습 후 입력)

    def test_errors(self):
        self.assertIn("targetId", self._v({"targetId": "BATCH-01:NONE"})[1])
        self.assertIn("value.measure", self._v({"value": {}})[1])
        self.assertIn("value.measure", self._v({"value": {"measure": "ECD"}})[1])   # 이 제품은 재지 않음
        self.assertIn("features", self._v({"features": ["B_MEAN:TEMP_VAL_005"]})[1])  # 최근 기록 없는 칸
        self.assertIn("features", self._v({"features": ["DEV_MEAN"]})[1])           # 문제 발생 예측 지표는 안 됨
        self.assertIn("predKind", self._v({"algoType": "RANDOM"})[1])                # 부스팅만

    def test_margins(self):
        clean, err = self._v({"thresholds": [{"level": "OBSERVE", "margin": 1}, {"level": "CAUTION", "margin": 0.5},
                                             {"level": "WARNING", "margin": 0}]})
        self.assertEqual(err, {})
        self.assertEqual([t["margin"] for t in clean["thresholds"]], [1.0, 0.5, 0.0])
        _c, err = self._v({"thresholds": [{"level": "OBSERVE", "margin": 0.5}, {"level": "CAUTION", "margin": 0.5}]})
        self.assertIn("thresholds.CAUTION.margin", err)               # V13 순서 검증
        _c, err = self._v({"thresholds": [{"level": "OBSERVE", "margin": -1}]})
        self.assertIn("thresholds.OBSERVE.margin", err)
        _c, err = self._v({"thresholds": [{"level": "OBSERVE", "prob": 10}]})
        self.assertIn("thresholds.OBSERVE.prob", err)

    def test_kind_locked(self):
        existing = {"modelId": 1, "algoType": "BOOSTING", "predKind": "VALUE"}
        _c, err = self._v({"predKind": "EVENT"}, mode="update", existing=existing)
        self.assertIn("predKind", err)

    def test_retrain_on_measure_or_target(self):
        before = {"value": {"measure": "SURF"}, "targetId": "BATCH-01:P1", "features": [F_MEAN]}
        self.assertTrue(store.needs_retrain(before, {**before, "value": {"measure": "CORE"}}))
        self.assertTrue(store.needs_retrain(before, {**before, "targetId": "BATCH-01:P2"}))
        self.assertFalse(store.needs_retrain(before, dict(before)))


SPEC = {"lo": 52.0, "hi": 58.0}
MG = {"OBSERVE": 1.0, "CAUTION": 0.5, "WARNING": 0.0}
SAVED = [F_MEAN, vd.DUR]
RANGES = {F_MEAN: {"min": 920.0, "max": 930.0}, vd.DUR: {"min": 300.0, "max": 360.0}}
NAMES = {F_MEAN: "침탄 평균", vd.DUR: "작업 시간"}
CODES = {F_MEAN, vd.DUR, F_DEV}


def _const(v):
    return lambda X: [v for _x in X]


class OperateTest(unittest.TestCase):
    """5b 운영 예측 — 단계(규격 + 여유선), 학습 범위 밖(V10), 입력 항목 불일치(V11), 여유선 없음(V12), 자동 판정"""

    def _ev(self, pred, x=None, cover=1.0, saved=SAVED, codes=CODES, margins=MG, spec=SPEC):
        bt = {"x": x if x is not None else {F_MEAN: 925.0, vd.DUR: 330.0}, "cover": cover}
        return vr.evaluate(saved, RANGES, codes, bt, spec, margins, _const(pred), NAMES, "HRC")

    def test_level_by_margin(self):
        self.assertEqual(vr.level_of(55.0, SPEC, MG)[0], "NORMAL")      # 경계까지 3
        self.assertEqual(vr.level_of(52.8, SPEC, MG)[0], "OBSERVE")     # 0.8 < 1
        self.assertEqual(vr.level_of(57.7, SPEC, MG)[0], "CAUTION")     # 상한까지 0.3 < 0.5
        self.assertEqual(vr.level_of(52.0, SPEC, MG)[0], "CAUTION")     # 경계 위 = 규격 안(0 < 0.5)
        self.assertEqual(vr.level_of(51.9, SPEC, MG)[0], "WARNING")     # 규격 밖
        self.assertIn("하한 쪽", vr.level_of(51.9, SPEC, MG)[1])
        self.assertEqual(vr.level_of(51.0, {"lo": None, "hi": 58.0}, MG)[0], "NORMAL")   # 한쪽 규격만
        self.assertEqual(vr.level_of(51.0, {}, MG)[0], "NORMAL")

    def test_ok_and_detail(self):
        r = self._ev(52.8)
        self.assertEqual((r["status"], r["level"], r["value"]), ("OK", "OBSERVE", 52.8))
        self.assertIn("예측 52.8 HRC", r["detail"])
        self.assertIn("규격 52~58", r["detail"])

    def test_v10_out_of_range(self):
        r = self._ev(51.0, x={F_MEAN: 945.0, vd.DUR: 330.0})
        self.assertEqual(r["status"], "OUT_OF_RANGE")
        self.assertEqual(r["value"], 51.0)                              # 예측은 참고로 남김
        self.assertIn("학습 범위 밖: 침탄 평균 (학습 920~930, 현재 945)", r["detail"])
        self.assertIn("알림 없음", r["detail"])

    def test_v11_input_mismatch(self):
        r = self._ev(55.0, codes={vd.DUR})                              # 지금 설비에 침탄 칸이 없어짐
        self.assertEqual((r["status"], r["level"], r["value"]), ("INPUT_MISMATCH", "NODATA", None))
        self.assertEqual(r["mismatch"], [F_MEAN])
        self.assertIn("입력 항목 불일치", r["detail"])
        self.assertNotIn("TEMP_VAL", r["detail"])                       # 내부 칸 이름을 보이지 않음

    def test_v12_no_margin(self):
        r = self._ev(51.0, margins={})
        self.assertEqual((r["status"], r["level"]), ("OK", "NORMAL"))  # 예측은 계산, 단계 정상 → 알림 없음
        self.assertEqual(r["value"], 51.0)
        self.assertIn("여유선 없음", r["detail"])

    def test_nodata(self):
        self.assertEqual(self._ev(55.0, cover=0.2)["status"], "NODATA")
        self.assertIn("20%", self._ev(55.0, cover=0.2)["detail"])
        self.assertEqual(self._ev(55.0, x={F_MEAN: None, vd.DUR: 330.0})["status"], "NODATA")

    def test_input_order(self):
        seen = []
        bt = {"x": {vd.DUR: 330.0, F_MEAN: 925.0}, "cover": 1.0}
        vr.evaluate(SAVED, RANGES, CODES, bt, SPEC, MG, lambda X: seen.extend(X) or [55.0], NAMES)
        self.assertEqual(seen, [[925.0, 330.0]])                        # 저장된 순서 그대로

    def test_judge_actual(self):
        self.assertEqual(vr.judge_actual(51.5, 52, 58), "HIT")
        self.assertEqual(vr.judge_actual(58.1, 52, 58), "HIT")
        self.assertEqual(vr.judge_actual(55.0, 52, 58), "MISS")
        self.assertIsNone(vr.judge_actual(None, 52, 58))

    def test_margins_of(self):
        m = {"thresholds": [{"level": "OBSERVE", "margin": 1.0}, {"level": "CAUTION", "margin": None}]}
        self.assertEqual(vr.margins_of(m), {"OBSERVE": 1.0})


class StatusTest(unittest.TestCase):
    """5c 제품별 모델 현황 — 재학습 필요(최근 20건 오차 ≥ 시험 오차 × 2, 10건 미만 판정 안 함), 모델 없음, 쌓인 배치"""
    M = {"status": "ACTIVE", "useYn": "Y", "minRows": 200}
    V = {"status": "ACTIVE", "testMae": 0.3}

    def test_retrain_rule(self):
        self.assertTrue(vs.retrain_needed(0.6, 20, 0.3))
        self.assertFalse(vs.retrain_needed(0.59, 20, 0.3))
        self.assertFalse(vs.retrain_needed(0.9, 9, 0.3))          # 10건 미만
        self.assertFalse(vs.retrain_needed(0.9, 20, 0.0))         # 시험 오차 0 이면 판정 안 함
        self.assertFalse(vs.retrain_needed(None, 20, 0.3))

    def test_status(self):
        self.assertEqual(vs.status_of(None, None, {}, 40)[0], "NONE")
        self.assertIn("최소 200건, 지금 40건", vs.status_of(None, None, {}, 40)[1])
        self.assertIn("학습할 수 있습니다", vs.status_of(None, None, {}, 250)[1])
        self.assertEqual(vs.status_of(self.M, None, {}, 40)[0], "NONE")              # 평가 불가만 있음
        self.assertEqual(vs.status_of(self.M, {"status": "TRAINED", "testMae": 0.3}, {}, 0)[0], "TRAINED")
        self.assertEqual(vs.status_of(self.M, self.V, {"mae": 0.7, "n": 20}, 0)[0], "RETRAIN")
        self.assertIn("시험 0.3 → 최근 0.7", vs.status_of(self.M, self.V, {"mae": 0.7, "n": 20}, 0)[1])
        self.assertEqual(vs.status_of(self.M, self.V, {"mae": 0.7, "n": 5}, 0)[0], "ACTIVE")
        self.assertEqual(vs.status_of({**self.M, "status": "INPUT_MISMATCH"}, self.V, {}, 0)[0], "INPUT_MISMATCH")
        self.assertEqual(vs.status_of({**self.M, "useYn": "N"}, self.V, {}, 0)[0], "UNUSED")

    def test_cover(self):
        ts = [(T0 + timedelta(minutes=i)).timestamp() for i in range(0, 60, 2)]   # 60분 중 30개
        self.assertTrue(vs.cover_ok(T0, T0 + timedelta(minutes=60), ts))
        self.assertFalse(vs.cover_ok(T0, T0 + timedelta(minutes=120), ts))


if __name__ == "__main__":
    unittest.main()
