"""
test_det_calc.py — 감지 모델 계산(순수 함수) 시험 (2026-12-23)
  실행: ez_bot 폴더에서  python -m unittest app.core.test_det_calc
  요청서 13번 시나리오 중 DB·수집기 없이 확인할 수 있는 것(9·10·11·12·13·16·17·18 의 계산 부분)
"""
import json
import os
import tempfile
import unittest
from datetime import datetime

from app.core import det_calc as dc
from app.core import det_runner as dr
from app.core import det_store as ds

TH3 = [{"level": "OBSERVE", "op": "<=", "value": 24}, {"level": "CAUTION", "op": "<=", "value": 8},
       {"level": "WARNING", "op": "<=", "value": 2}]     # 2026-12-24 추세 알림 기준(도달 예상 N시간 이하)
BASE = datetime(2026, 12, 23, 10, 10)
B = BASE.timestamp()


def minutes(vals, end=B):
    """끝(base)까지 1분 묶음 점 — vals 마지막이 base"""
    n = len(vals)
    return [(end - (n - 1 - i) * 60, v) for i, v in enumerate(vals)]


class IndicatorTest(unittest.TestCase):
    def test_word_methods(self):
        data = {"word": {"D1": minutes([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])}}
        f = lambda m: dc.indicator_value({"sourceType": "WORD", "address": "D1", "aggMethod": m, "aggWindowMin": 10}, data, B)
        self.assertEqual(f("MEAN"), (5.5, 10))
        self.assertEqual(f("MIN")[0], 1)
        self.assertEqual(f("MAX")[0], 10)
        self.assertEqual(f("LAST")[0], 10)
        self.assertAlmostEqual(f("SLOPE")[0], 60.0)      # 분당 1 → 시간당 60
        self.assertAlmostEqual(f("STD")[0], 2.8722813, places=5)

    def test_sample_shortage_is_null(self):
        """9: 구간 안 데이터가 기대치의 50% 미만이면 값 없음"""
        data = {"word": {"D1": minutes([1, 2, 3, 4])}}
        v, n = dc.indicator_value({"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}, data, B)
        self.assertIsNone(v)
        self.assertEqual(n, 4)

    def test_dev_mean(self):
        data = {"word": {"PV": minutes([101] * 10), "SV": minutes([100] * 10)}}
        v, _ = dc.indicator_value({"sourceType": "WORD", "address": "PV", "refAddress": "SV", "aggMethod": "DEV_MEAN",
                                   "aggWindowMin": 10}, data, B)
        self.assertEqual(v, 1.0)

    def test_bit_carry_and_ratio(self):
        """비트는 바뀔 때만 저장 — 구간 앞 값을 이어 붙인다. 점이 없으면 지금 값"""
        ind = {"sourceType": "BIT", "address": "M1", "aggMethod": "ON_RATIO", "aggWindowMin": 10}
        data = {"bit": {"M1": [(B - 3600, True), (B - 300, False)]}, "bitNow": {"M1": False}}
        self.assertAlmostEqual(dc.indicator_value(ind, data, B)[0], 0.5)
        data = {"bit": {}, "bitNow": {"M1": True}}
        self.assertEqual(dc.indicator_value(ind, data, B)[0], 1.0)
        data = {"bit": {"M1": [(B - 120, True)]}, "bitNow": {}}     # 앞 점 없음 → 첫 점의 반대
        self.assertAlmostEqual(dc.indicator_value(ind, data, B)[0], 0.2)
        cc = dict(ind, aggMethod="CHANGE_COUNT")
        self.assertEqual(dc.indicator_value(cc, {"bit": {"M1": [(B - 500, True), (B - 400, False), (B - 300, True)]}}, B)[0], 3.0)

    def test_alarm(self):
        evs = [(B - 600, "M600"), (B - 7200, "M601")]
        c = {"sourceType": "ALARM", "address": None, "aggMethod": "COUNT", "aggWindowMin": 60}
        self.assertEqual(dc.indicator_value(c, {"events": evs}, B)[0], 1.0)
        self.assertEqual(dc.indicator_value(dict(c, aggWindowMin=1440), {"events": evs}, B)[0], 2.0)
        self.assertEqual(dc.indicator_value(dict(c, address="M601", aggWindowMin=1440), {"events": evs}, B)[0], 1.0)
        s = dict(c, aggMethod="SINCE_LAST")
        self.assertAlmostEqual(dc.indicator_value(s, {"events": evs}, B)[0], 600 / 3600)
        self.assertEqual(dc.indicator_value(s, {"events": []}, B)[0], dc.SINCE_LAST_CAP_H)


class StateTest(unittest.TestCase):
    def test_hold(self):
        """10: 승온·강온은 대상 외(False), 유지는 True, 값 없으면 None"""
        sv = minutes([850] * 10)
        self.assertTrue(dc.hold_state(minutes([849, 850, 851, 850, 849, 850, 851, 850, 849, 850]), sv, B))
        self.assertFalse(dc.hold_state(minutes([800 + i * 5 for i in range(10)]), sv, B))       # 시간당 300도 상승
        self.assertFalse(dc.hold_state(minutes([850] * 10), minutes([800 + i * 10 for i in range(10)]), B))
        self.assertIsNone(dc.hold_state([], sv, B))


class RuleTrendTest(unittest.TestCase):
    def test_rule_ratio(self):
        """11: 알람 근접 조건표의 성립 비율"""
        conds = [{"indicatorId": 1, "op": ">", "value": 10, "label": "a"}, {"indicatorId": 2, "op": "<=", "value": 5, "label": "b"},
                 {"indicatorId": 3, "op": "!=", "value": 0, "label": "c"}]
        v, det = dc.eval_rule(conds, {1: 11, 2: 6, 3: 1})
        self.assertAlmostEqual(v, 2 / 3)
        self.assertIn("성립 2/3", det)
        self.assertIsNone(dc.eval_rule(conds, {1: 11, 2: None, 3: 1})[0])

    def test_trend(self):
        """12: 한계로 향하면 예상 시간, 멀어지면 도달 없음, 데이터 부족은 NODATA"""
        p = {"windowType": "MINUTES", "windowMin": 60, "minPoints": 5, "limitHi": 5, "limitLo": -5}
        up = minutes([i * (1 / 60) for i in range(60)])      # 시간당 1 상승, 지금 약 0.98
        h, hint, _, info = dc.eval_trend(up, B, p)
        self.assertEqual(info["dir"], "UP")
        self.assertEqual(hint, "OK")
        self.assertAlmostEqual(h, 5 - 59 / 60, places=3)
        flat_away = minutes([-i * 0.001 for i in range(60)])
        self.assertEqual(dc.eval_trend(flat_away, B, dict(p, limitLo=None))[1], "NONE")
        self.assertEqual(dc.eval_trend(up[-3:], B, p)[1], "NODATA")
        over = minutes([6] * 10)
        self.assertEqual(dc.eval_trend(over, B, p)[0], 0.0)
        cnt = dc.eval_trend(up, B, {"windowType": "COUNT", "windowCount": 10, "minPoints": 5, "limitHi": 5})
        self.assertEqual(cnt[1], "OK")


class LevelAlertTest(unittest.TestCase):
    TH = [{"level": "OBSERVE", "op": ">=", "value": 0.33}, {"level": "CAUTION", "op": ">=", "value": 0.66},
          {"level": "WARNING", "op": "=", "value": 1}]

    def test_level(self):
        self.assertEqual(dc.level_of(0.5, self.TH), "OBSERVE")
        self.assertEqual(dc.level_of(0.7, self.TH), "CAUTION")
        self.assertEqual(dc.level_of(1.0, self.TH), "WARNING")
        self.assertEqual(dc.level_of(0.1, self.TH), "NORMAL")
        self.assertEqual(dc.level_of(None, self.TH), "NORMAL")
        self.assertEqual(dc.level_of(0.9, []), "NORMAL")          # 격리 초기 — 기준 비워 둠

    def test_threshold_order(self):
        """4: 임계값 순서 오류 거부"""
        self.assertIsNone(dc.threshold_order_error(self.TH))
        self.assertIsNotNone(dc.threshold_order_error([{"level": "OBSERVE", "op": ">=", "value": 5},
                                                       {"level": "CAUTION", "op": ">=", "value": 3}]))
        self.assertIsNone(dc.threshold_order_error([{"level": "CAUTION", "op": "<=", "value": 8},
                                                    {"level": "WARNING", "op": "<=", "value": 2}]))
        self.assertIsNotNone(dc.threshold_order_error([{"level": "CAUTION", "op": "<=", "value": 2},
                                                       {"level": "WARNING", "op": "<=", "value": 8}]))

    def test_alert_persist_release(self):
        """11·17: 연속 n회일 때만 열리고, 열려 있으면 새로 만들지 않고 최고 단계만 갱신, 연속 m회 정상이면 닫힘"""
        self.assertIsNone(dc.alert_step(["NORMAL", "CAUTION", "CAUTION"], None, 3, 3))
        self.assertEqual(dc.alert_step(["OBSERVE", "CAUTION", "WARNING"], None, 3, 3), ("open", "OBSERVE"))
        self.assertIsNone(dc.alert_step(["CAUTION", "NODATA", "CAUTION"], None, 3, 3))       # 데이터 부족은 끊김
        cur = {"level": "OBSERVE", "peakLevel": "OBSERVE"}
        self.assertEqual(dc.alert_step(["CAUTION", "CAUTION", "CAUTION"], cur, 3, 3), ("update", "CAUTION", "CAUTION"))
        cur = {"level": "CAUTION", "peakLevel": "WARNING"}
        self.assertEqual(dc.alert_step(["OBSERVE", "OBSERVE", "OBSERVE"], cur, 3, 3), ("update", "OBSERVE", "WARNING"))
        self.assertIsNone(dc.alert_step(["NORMAL", "NORMAL", "CAUTION"], cur, 3, 3))
        self.assertEqual(dc.alert_step(["NORMAL", "NORMAL", "NORMAL"], cur, 3, 3), ("close",))

    def test_judge(self):
        """18: 24시간 안 사건 → HIT, 없이 지나면 MISS, 그 전엔 판정 전"""
        self.assertEqual(dc.judge(B, [B + 3600], B + 7200, 24), ("HIT", B + 3600))
        self.assertEqual(dc.judge(B, [B + 25 * 3600], B + 26 * 3600, 24), ("MISS",))
        self.assertIsNone(dc.judge(B, [], B + 3600, 24))
        self.assertEqual(dc.judge(B, [B - 60], B + 25 * 3600, 24), ("MISS",))


class IsolationTest(unittest.TestCase):
    def _rows(self):
        import random
        rnd = random.Random(7)
        return [[850 + rnd.gauss(0, 1), 0.5 + rnd.gauss(0, 0.05), 3.0] for _ in range(300)]

    def test_score_range_and_reproducible(self):
        """13·16: 같은 random_state 로 다시 학습하면 같은 결과, 점수는 0~1 이고 클수록 평소와 다름"""
        from sklearn.ensemble import IsolationForest
        rows = self._rows()
        const = dc.constant_columns(rows)
        self.assertEqual(const, [2])                       # 상수 지표는 뺀다
        X = [[r[0], r[1]] for r in rows]
        m1 = IsolationForest(n_estimators=100, max_samples=256, random_state=1).fit(X)
        m2 = IsolationForest(n_estimators=100, max_samples=256, random_state=1).fit(X)
        normal, odd = [850.2, 0.5], [870, 0.9]
        self.assertEqual(dc.iso_score(m1, normal), dc.iso_score(m2, normal))
        for x in (normal, odd, [1e9, -1e9]):
            self.assertTrue(0.0 <= dc.iso_score(m1, x) <= 1.0)
        self.assertGreater(dc.iso_score(m1, odd), dc.iso_score(m1, normal))
        med, spread = dc.robust_stats(X)
        top = dc.contributions(odd, med, spread, ["온도", "비율"], 1)
        self.assertTrue(top[0].startswith("온도"))

    def test_artifact_hash_check(self):
        """15: 산출물 해시가 다르면 로드하지 않는다"""
        import joblib
        from unittest import mock
        d = tempfile.mkdtemp()
        path = os.path.join(d, "det_1_v1.joblib")
        joblib.dump({"x": 1}, path)
        good = dr._sha256(path)
        rows = [{"version_id": 99, "file_path": "det_1_v1.joblib", "artifact_hash": good}]
        with mock.patch.object(dr, "ARTIFACT_DIR", d), mock.patch.object(ds, "_q", return_value=rows):
            dr._artifacts.clear()
            self.assertEqual(dr.load_artifact(1)["x"], 1)
            dr._artifacts.clear()
            with open(path, "ab") as f:
                f.write(b"tampered")
            with self.assertRaises(ds.DetError):
                dr.load_artifact(1)
            dr._artifacts.clear()
            rows[0]["file_path"] = "../../etc/passwd"
            with self.assertRaises(ds.DetError):         # 지정 디렉터리 밖 파일은 이름만 보고 디렉터리 안에서 찾는다
                dr.load_artifact(1)


class EventTest(unittest.TestCase):
    def test_alarm_events(self):
        """수집기 ALARM 1 → 2 를 한 사건으로, 3(시작 때 켜짐)은 뺀다"""
        pts = [(100, 3), (150, 2), (200, 1), (260, 2), (300, 1)]
        self.assertEqual(dr.alarm_events(pts), [(200, 260), (300, None)])


class ValidateTest(unittest.TestCase):
    TAGS = {"D1": {"dataType": "INT16", "storeMode": "PERIODIC"}, "D2": {"dataType": "INT16", "storeMode": "PERIODIC"},
            "M1": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}, "M600": {"dataType": "BOOL", "storeMode": "ALARM"},
            "S1": {"dataType": "STRING", "storeMode": "PERIODIC"}}

    def body(self, **kw):
        b = {"method": "RULE", "modelName": "시험", "indicators": [
            {"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
             "conds": [{"indicatorNo": 0, "op": ">", "value": 1}], "alert": {"persist": 3, "release": 3}}
        b.update(kw)
        return b

    def fields(self, body, existing=None):
        try:
            ds.validate(body, self.TAGS, existing)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_ok(self):
        self.assertEqual(self.fields(self.body()), {})

    def test_uncollected_and_string_blocked(self):
        """2·3: 미수집 지표·문자열 태그 거부, 격리에 알람 지표 거부"""
        f = self.fields(self.body(indicators=[{"sourceType": "WORD", "address": "D9", "aggMethod": "MEAN", "aggWindowMin": 10}]))
        self.assertIn("indicators.0.address", f)
        f = self.fields(self.body(indicators=[{"sourceType": "WORD", "address": "S1", "aggMethod": "MEAN", "aggWindowMin": 10}]))
        self.assertIn("문자열", f["indicators.0.address"])
        f = self.fields(self.body(method="ISOLATION", indicators=[
            {"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10},
            {"sourceType": "ALARM", "address": None, "aggMethod": "COUNT", "aggWindowMin": 60}]))
        self.assertIn("indicators.1.sourceType", f)

    def test_method_locked_and_counts(self):
        """2(11번): method 변경 불가, 지속·해제 횟수 1 이상"""
        f = self.fields(self.body(method="TREND"), existing={"method": "RULE"})
        self.assertIn("method", f)
        f = self.fields(self.body(alert={"persist": 0, "release": 3}))
        self.assertIn("alert.persist", f)

    def test_trend_requires_limit(self):
        """8(11번): 추세는 한계값·관찰 구간 필수"""
        f = self.fields(self.body(method="TREND", conds=[], trend={"windowType": "MINUTES", "windowMin": 60}, thresholds=TH3))
        self.assertIn("trend.limitHi", f)
        f = self.fields(self.body(method="TREND", conds=[], trend={"windowType": "MINUTES", "windowMin": 0, "limitHi": 5}))
        self.assertIn("trend.windowMin", f)

    def test_threshold_order(self):
        f = self.fields(self.body(thresholds=[{"level": "OBSERVE", "op": ">=", "value": 0.9},
                                              {"level": "WARNING", "op": ">=", "value": 0.5}]))
        self.assertIn("thresholds", f)




class EventSkipTest(unittest.TestCase):
    def test_ranges(self):
        from datetime import datetime
        from app.core import det_runner as dr
        r = dr.event_skip_ranges("2026-12-22 16:45~2026-12-22 16:47, 잘못된값, 2026-12-01 00:00~2026-12-01 01:00")
        self.assertEqual(len(r), 2)
        self.assertTrue(dr.in_skip(datetime(2026, 12, 22, 16, 45, 30), r))
        self.assertFalse(dr.in_skip(datetime(2026, 12, 22, 16, 47), r))
        self.assertEqual(dr.event_skip_ranges(""), [])


class DbIndicatorTest(unittest.TestCase):
    """2026-12-23 추세 모델 DB 지표(경도 검사·온도 이력)"""
    DBCOLS = {"bot_prc_spc": {"surf_hrc_avg", "core_hrc"}}

    def trend(self, ind):
        return {"method": "TREND", "modelName": "경도 추세", "indicators": [ind], "alert": {"persist": 3, "release": 3},
                "trend": {"windowType": "COUNT", "windowCount": 10, "minPoints": 3, "limitLo": 52, "limitHi": 58}, "thresholds": TH3}

    def fields(self, body, dbcols=DBCOLS):
        try:
            ds.validate(body, {}, None, dbcols)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_value_and_trend(self):
        ind = {"sourceType": "DB", "address": "surf_hrc_avg", "refAddress": "bot_prc_spc", "aggMethod": "LAST", "aggWindowMin": 1440}
        base = 100000.0
        pts = [(base - 3600 * k, 55.0 + 0.5 * k) for k in (5, 4, 3, 2, 1)]   # 시간이 갈수록 내려감
        data = {"db": {dc.db_key("bot_prc_spc", "surf_hrc_avg"): sorted(pts)}}
        v, n = dc.indicator_value(ind, data, base)
        self.assertEqual((v, n), (55.5, 5))
        self.assertEqual(dc.indicator_value(ind, {"db": {}}, base), (None, 0))
        h, hint, _, _i = dc.eval_trend(sorted(pts), base, {"windowType": "COUNT", "windowCount": 10, "minPoints": 3, "limitLo": 52})
        self.assertEqual(hint, "OK")
        self.assertIsNone(dc.eval_trend(sorted(pts), base, {"windowType": "COUNT", "minPoints": 3, "limitHi": 58})[0])

    def test_validate(self):
        ok = {"sourceType": "DB", "address": "SURF_HRC_AVG", "refAddress": "bot_prc_spc", "aggMethod": "LAST", "aggWindowMin": 1440}
        self.assertEqual(self.fields(self.trend(ok)), {})
        self.assertIn("indicators.0.address", self.fields(self.trend({**ok, "address": "judge"})))
        self.assertIn("indicators.0.address", self.fields(self.trend({**ok, "refAddress": "bot_adm_user"})))
        self.assertIn("indicators.0.address", self.fields(self.trend(ok), dbcols=None))
        rule = {**self.trend(ok), "method": "RULE", "conds": [{"indicatorNo": 0, "op": "<", "value": 52}]}
        self.assertIn("indicators.0.sourceType", self.fields(rule))


class SplitAlarmTest(unittest.TestCase):
    """알람 전체 지표 — 알람마다 따로 세고 판정한다(합쳐서 한 값으로 세지 않는다)"""

    def model(self, op="=", val=1):
        return {"modelId": 1, "method": "RULE", "plcCode": "P1", "targetId": "P1", "state": {"cond": "ALL"},
                "indicators": [{"indicatorId": 11, "sourceType": "ALARM", "address": None, "aggMethod": "COUNT",
                                "aggWindowMin": 60, "label": "알람 전체"}],
                "conds": [{"indicatorId": 11, "op": op, "value": val, "label": "알람 전체"}],
                "thresholds": [{"level": "WARNING", "op": "=", "value": 1}]}

    def test_split_flag_and_target(self):
        self.assertTrue(dc.split_alarm(self.model()))
        m = self.model()
        m["indicators"][0]["address"] = "B100"
        self.assertFalse(dc.split_alarm(m))
        self.assertEqual(dc.parse_target(dc.alarm_target("P1", "b100")), ("P1", "B100"))
        self.assertEqual(dc.parse_target("P1"), ("P1", None))

    def test_each_alarm_separately(self):
        base = datetime(2026, 12, 23, 10, 0)
        b = dc.ts(base)
        # A 1번, B 1번 → 합치면 2라 '= 1' 이 안 맞지만 알람별로는 둘 다 성립. C 2번은 불성립
        data = {"word": {}, "bit": {}, "bitNow": {}, "db": {}, "alarms": [("A", "알람A"), ("B", ""), ("C", ""), ("D", "")],
                "events": [(b - 600, "A"), (b - 900, "B"), (b - 300, "C"), (b - 200, "C")]}
        r, per = dr.evaluate_split(self.model(), data, base)
        lv = {a: x["level"] for a, _n, x in per}
        self.assertEqual(lv, {"A": "WARNING", "B": "WARNING", "C": "NORMAL", "D": "NORMAL"})
        self.assertEqual(r["level"], "WARNING")
        self.assertIn("성립 2개", r["detail"])
        self.assertNotIn(11, r["values"])          # 알람 전체 요약값은 한 값으로 남기지 않음

    def test_alert_levels_missing_is_normal(self):
        bs = [1, 2, 3]
        self.assertEqual(dc.alert_levels({1: "WARNING", 3: "WARNING"}, bs, True), ["WARNING", "NORMAL", "WARNING"])
        self.assertEqual(dc.alert_levels({1: "WARNING", 3: "WARNING"}, bs, False), ["WARNING", "WARNING"])
        # 사이에 정상이 끼면 연속 3회가 아니므로 열리지 않는다
        self.assertIsNone(dc.alert_step(dc.alert_levels({1: "WARNING", 3: "WARNING"}, bs, True), None, 3, 3))

    def test_summary_nodata(self):
        self.assertEqual(dc.rule_summary([], 0)[1], "NODATA")


class TrendBasisTest(unittest.TestCase):
    """2026-12-23 추세 기준 — 감시 값이 그 시각 기준 범위 안 어디쯤인지(0~100%)로 추세를 본다"""
    P = {"windowType": "MINUTES", "windowMin": 600, "minPoints": 3}

    def test_range_at_and_work_steps(self):
        steps = dc.work_steps([(100, 200, "A"), (300, None, "B")], {"A": (920, 940), "B": (900, 960)})
        self.assertEqual(steps, [(100, 920, 940), (200, None, None), (300, 900, 960)])
        self.assertEqual(dc.range_at(steps, 50), (None, None))
        self.assertEqual(dc.range_at(steps, 150), (920, 940))
        self.assertEqual(dc.range_at(steps, 250), (None, None))
        self.assertEqual(dc.range_at(steps, 999), (900, 960))

    def test_rising_to_upper(self):
        base = 36000.0
        pts = [(base - 3600 * k, 930.0 + (5 - k)) for k in (5, 4, 3, 2, 1, 0)]   # 930 → 935, 시간당 +1℃
        h, hint, det, _i = dc.eval_trend_range(pts, [(0, 920, 940)], base, self.P, "℃")
        self.assertEqual(hint, "OK")
        self.assertAlmostEqual(h, 5.0, places=6)          # 935 → 940 까지 5시간
        self.assertIn("상한(940", det)

    def test_basis_change_same_scale(self):
        """LOT 이 바뀌어 기준이 넓어져도 범위 안 위치로 이어 본다 — 값이 그대로여도 위치는 바뀐다"""
        base = 36000.0
        steps = [(0, 920, 940), (base - 3600 * 2.5, 900, 960)]
        pts = [(base - 3600 * k, 935.0) for k in (5, 4, 3, 2, 1, 0)]
        h, hint, det, _i = dc.eval_trend_range(pts, steps, base, self.P)
        self.assertIn("상·하한 바뀜", det)
        self.assertIn("하한(900)", det)

    def test_nodata_without_basis(self):
        base = 36000.0
        pts = [(base - 3600 * k, 930.0) for k in (5, 4, 3, 2, 1, 0)]
        h, hint, det, _i = dc.eval_trend_range(pts, [(base - 1800, 920, 940)], base, self.P)
        self.assertEqual(hint, "NODATA")
        self.assertIn("제외", det)

    def test_already_out_and_flat(self):
        base = 36000.0
        h, hint, det, _i = dc.eval_trend_range([(base - 3600 * k, 945.0) for k in (3, 2, 1, 0)], [(0, 920, 940)], base, self.P)
        self.assertEqual((h, hint), (0.0, "OK"))
        h, hint, det, _i = dc.eval_trend_range([(base - 3600 * k, 930.0) for k in (3, 2, 1, 0)], [(0, 920, 940)], base, self.P)
        self.assertEqual((h, hint), (None, "NONE"))

    def test_setpoint_steps(self):
        self.assertEqual(dc.setpoint_steps([(10, 930.0), (20, None)], 5, 10), [(10, 925.0, 940.0)])

    def test_runner_uses_setpoint(self):
        base = datetime(2026, 12, 23, 10, 0)
        b = dc.ts(base)
        words = {"D1": [(b - 60 * k, 930.0 + (10 - k) * 0.1) for k in range(10, -1, -1)],
                 "D2": [(b - 60 * k, 930.0) for k in range(10, -1, -1)]}
        model = {"method": "TREND", "state": {"cond": "ALL"}, "thresholds": [],
                 "indicators": [{"indicatorId": 1, "sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
                 "trend": {"windowType": "MINUTES", "windowMin": 10, "minPoints": 3, "basis": "SETPOINT", "setAddr": "D2",
                           "tolLo": 5, "tolHi": 5, "basisLabel": "설정값 D2 −5 / +5"}}
        r = dr.evaluate(model, {"word": words, "bit": {}, "bitNow": {}, "events": [], "db": {}, "basis": []}, base)
        self.assertIsNotNone(r["value"])
        self.assertIn("설정값 D2", r["detail"])
        self.assertAlmostEqual(r["value"], 4 / 6, places=3)     # 931(범위 925~935 안 60%) → 상한까지 시간당 6℃ → 약 0.667시간

    def test_validate_basis(self):
        tags = {"D1": {"dataType": "INT16", "storeMode": "PERIODIC"}, "D2": {"dataType": "INT16", "storeMode": "PERIODIC"},
                "M1": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}, "M7": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}}
        basis = {"patterns": [{"key": "RANGE:ptrn_val_012:ptrn_val_013", "patternType": "RANGE", "patternLo": "ptrn_val_012",
                               "patternHi": "ptrn_val_013", "patternCol": None, "label": "침탄"}],
                 "products": [{"specKey": "surf_hrc", "name": "표면경도"}]}

        def f(tr, ind=None):
            body = {"method": "TREND", "modelName": "t", "alert": {"persist": 3, "release": 3}, "thresholds": TH3,
                    "state": {"cond": "HOLD_BIT", "autoBit": "M1", "changeBit": "M7"}, "indicators": [ind or {"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
                    "trend": {"windowType": "MINUTES", "windowMin": 60, "minPoints": 5, **tr}}
            try:
                return ds.validate(body, tags, None, None, basis)["trend"], {}
            except ds.DetError as e:
                return None, e.fields
        t, e = f({"basis": "PATTERN", "patternType": "RANGE", "patternLo": "PTRN_VAL_012", "patternHi": "ptrn_val_013"})
        self.assertEqual(e, {})
        self.assertEqual((t["patternLo"], t["limitHi"]), ("ptrn_val_012", None))
        self.assertIn("trend.basis", f({"basis": "PATTERN", "patternType": "RANGE", "patternLo": "ptrn_val_001", "patternHi": "x"})[1])
        self.assertEqual(f({"basis": "PRODUCT", "specKey": "surf_hrc"})[1], {})
        self.assertIn("trend.basis", f({"basis": "PRODUCT", "specKey": "ecd"})[1])
        self.assertEqual(f({"basis": "SETPOINT", "setAddr": "d2", "tolLo": 5, "tolHi": 5})[1], {})
        self.assertIn("trend.setAddr", f({"basis": "SETPOINT", "setAddr": "D9", "tolLo": 5, "tolHi": 5})[1])
        self.assertIn("trend.tolHi", f({"basis": "SETPOINT", "setAddr": "D2", "tolLo": 0, "tolHi": 0})[1])
        dev = {"sourceType": "WORD", "address": "D1", "refAddress": "D2", "aggMethod": "DEV_MEAN", "aggWindowMin": 10}
        self.assertIn("indicators.0.aggMethod", f({"basis": "PRODUCT", "specKey": "surf_hrc"}, dev)[1])
        self.assertIn("trend.limitHi", f({"basis": "FIXED"})[1])

class TrendThresholdTest(unittest.TestCase):
    """2026-12-24 추세 알림 기준 — 단계마다 "도달 예상 N시간 이하" 하나, 3단계 필수, 0 < 심각 < 경고 < 주의"""

    def test_level(self):
        self.assertEqual(dc.level_of(30, TH3), "NORMAL")
        self.assertEqual(dc.level_of(24, TH3), "OBSERVE")
        self.assertEqual(dc.level_of(8.01, TH3), "OBSERVE")
        self.assertEqual(dc.level_of(8, TH3), "CAUTION")
        self.assertEqual(dc.level_of(2, TH3), "WARNING")
        self.assertEqual(dc.level_of(0, TH3), "WARNING")       # 이미 벗어남(T=0) = 심각
        self.assertEqual(dc.level_of(None, TH3), "NORMAL")     # 도달 없음 = 정상

    def test_error(self):
        self.assertIsNone(dc.trend_threshold_error(TH3))
        self.assertIn("모두", dc.trend_threshold_error(TH3[:2]))
        self.assertIn("순서", dc.trend_threshold_error([TH3[0], dict(TH3[1], value=30), TH3[2]]))
        self.assertIn("순서", dc.trend_threshold_error([TH3[0], TH3[1], dict(TH3[2], value=8)]))
        self.assertIn("0보다", dc.trend_threshold_error([TH3[0], TH3[1], dict(TH3[2], value=0)]))
        self.assertIn("이내", dc.trend_threshold_error([TH3[0], TH3[1], dict(TH3[2], op=">=")]))

    def _body(self, **kw):
        b = {"method": "TREND", "modelName": "t", "alert": {"persist": 3, "release": 3}, "thresholds": TH3,
             "state": {"cond": "HOLD_BIT", "autoBit": "M1", "changeBit": "M7"}, "indicators": [{"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
             "trend": {"windowType": "MINUTES", "windowMin": 60, "minPoints": 5, "limitLo": 0, "limitHi": 100}}
        b.update(kw)
        return b

    TAGS = {"D1": {"dataType": "INT16", "storeMode": "PERIODIC"}, "M1": {"dataType": "BOOL", "storeMode": "ON_CHANGE"},
            "M7": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}}

    def fields(self, body):
        try:
            ds.validate(body, self.TAGS)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_validate_server(self):
        """시나리오 6·7·10: 3단계 필수·순서, 최소 값 개수 상한, 최소 기울기 0 이상, 지속·해제 1 이상"""
        self.assertEqual(self.fields(self._body()), {})
        self.assertIn("thresholds", self.fields(self._body(thresholds=TH3[1:])))
        self.assertIn("thresholds", self.fields(self._body(thresholds=[TH3[0], dict(TH3[1], value=1), TH3[2]])))
        self.assertIn("trend.minPoints", self.fields(self._body(trend={"windowType": "MINUTES", "windowMin": 30, "minPoints": 31,
                                                                       "limitHi": 100})))
        self.assertIn("trend.minPoints", self.fields(self._body(trend={"windowType": "COUNT", "windowCount": 5, "minPoints": 6,
                                                                       "limitHi": 100}, state={})))
        self.assertIn("trend.minSlope", self.fields(self._body(trend={"windowType": "MINUTES", "windowMin": 60, "minPoints": 5,
                                                                      "limitHi": 100, "minSlope": -1})))
        self.assertIn("alert.release", self.fields(self._body(alert={"persist": 1, "release": 0})))

    def test_validate_state(self):
        """시나리오 2: 추세는 상태 비트 유지 구간, 옛 HOLD(PV) 불가, 비트 주소 필수"""
        ok = self.fields(self._body(state={"cond": "HOLD_BIT", "autoBit": "m1", "changeBit": "M7"}))
        self.assertEqual(ok, {})
        out = ds.validate(self._body(state={"cond": "HOLD_BIT", "autoBit": "M1", "changeBit": "M7", "stableMin": ""}), self.TAGS)
        self.assertEqual(out["state"]["stableMin"], 10)
        # 12-28 파트 2: 대상 구간은 서버가 정한다 — 최근 N분은 항상 유지 구간만(옛 HOLD·ALL 을 보내도 HOLD_BIT, 비트 필수)
        self.assertIn("state.autoBit", self.fields(self._body(state={"cond": "HOLD", "pv": "D1", "sv": "D1"})))
        self.assertIn("state.autoBit", self.fields(self._body(state={"cond": "ALL"})))
        # 최근 N개 값(검사 값)은 해당 없음 = 전체
        cnt = ds.validate(self._body(state={"cond": "HOLD_BIT"}, trend={"windowType": "COUNT", "windowCount": 5, "minPoints": 3,
                                                                       "limitHi": 100, "unit": " HRC "}), self.TAGS)
        self.assertEqual((cnt["state"]["cond"], cnt["trend"]["unit"]), ("ALL", "HRC"))
        self.assertIsNone(ds.validate(self._body(), self.TAGS)["trend"]["unit"])
        self.assertIn("state.changeBit", self.fields(self._body(state={"cond": "HOLD_BIT", "autoBit": "M1"})))
        self.assertIn("state.autoBit", self.fields(self._body(state={"cond": "HOLD_BIT", "autoBit": "D1", "changeBit": "M7"})))
        self.assertIn("state.stableMin", self.fields(self._body(state={"cond": "HOLD_BIT", "autoBit": "M1", "changeBit": "M7",
                                                                       "stableMin": 500})))
        # 규칙 모델은 HOLD_BIT 불가(규칙·격리는 옛 방식 그대로)
        rule = {"method": "RULE", "modelName": "r", "alert": {"persist": 3, "release": 3},
                "indicators": [{"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
                "conds": [{"indicatorNo": 0, "op": ">", "value": 1}], "state": {"cond": "HOLD_BIT", "autoBit": "M1", "changeBit": "M7"}}
        self.assertIn("state.cond", self.fields(rule))


class TrendSpecTest(unittest.TestCase):
    """2026-12-24 요청서(추세 화면 수정) 3번 계산 규칙 — 시나리오 계산 부분"""
    P = {"windowType": "MINUTES", "windowMin": 600, "minPoints": 3}

    def pts(self, start, slope_h, hours=5, base=36000.0):
        return [(base - 3600 * k, start + slope_h * (hours - k)) for k in range(hours, -1, -1)]

    def test_scenario5_upper(self):
        """5: v=845, 상한 855, 기울기 +2/시간 → T=5 → 경고(주의 24·경고 8·심각 2)"""
        h, hint, det, info = dc.eval_trend_range(self.pts(835.0, 2.0), [(0, 800, 855)], 36000.0, self.P, "℃")
        self.assertAlmostEqual(h, 5.0, places=6)
        self.assertEqual((info["dir"], info["value"]), ("UP", 845.0))
        self.assertEqual(dc.level_of(h, TH3), "CAUTION")
        self.assertIn("현재 변화 속도로 약 5시간 뒤 상한(855", det)
        self.assertIn("1시간당 +2", det)

    def test_lower_and_away(self):
        """하한 쪽 도달 / 한계에서 멀어져도 다른 쪽 한계로 가면 그쪽, 한쪽 기준만 있으면 반대쪽은 도달 없음"""
        h, _, _, info = dc.eval_trend_range(self.pts(830.0, -2.0), [(0, 810, 855)], 36000.0, self.P)
        self.assertAlmostEqual(h, 5.0, places=6)        # 820 → 810 까지 5시간
        self.assertEqual(info["dir"], "DOWN")
        h, hint, _, info = dc.eval_trend_range(self.pts(830.0, -2.0), [(0, None, 855)], 36000.0, self.P)
        self.assertEqual((h, hint, info["dir"]), (None, "NONE", None))

    def test_min_slope(self):
        """4: |기울기| < 최소 기울기 → 도달 없음(정상)"""
        p = dict(self.P, minSlope=0.5)
        h, hint, det, _ = dc.eval_trend_range(self.pts(830.0, 0.3), [(0, 800, 855)], 36000.0, p)
        self.assertEqual((h, hint), (None, "NONE"))
        self.assertIn("최소 변화", det)
        h, hint, _, _ = dc.eval_trend_range(self.pts(830.0, 0.6), [(0, 800, 855)], 36000.0, p)
        self.assertEqual(hint, "OK")

    def test_already_out_is_zero(self):
        """이미 범위 밖 → T=0 → 심각, 방향도 남긴다"""
        h, _, _, info = dc.eval_trend_range(self.pts(856.0, -0.1, 3), [(0, 800, 855)], 36000.0, self.P)
        self.assertEqual((h, info["dir"]), (0.0, "UP"))
        self.assertEqual(dc.level_of(h, TH3), "WARNING")

    def test_last_value_used(self):
        """v 는 구간의 마지막 값(평균 아님)"""
        pts = self.pts(830.0, 2.0)
        _h, _x, _d, info = dc.eval_trend_range(pts, [(0, 800, 855)], 36000.0, self.P)
        self.assertEqual(info["value"], pts[-1][1])


class HoldBitTest(unittest.TestCase):
    """2026-12-24 유지 구간(상태 비트) — 자동운전 ON·온도변경 OFF·안정화 대기 지남"""
    BASE = 100000.0

    def test_hold_reasons(self):
        b = self.BASE
        self.assertEqual(dc.hold_since(None, None, b, 10)[0], None)
        self.assertIn("수동", dc.hold_since([(b - 600, 0)], [(b - 9000, 0)], b, 10)[1])
        self.assertIn("진행", dc.hold_since([(b - 9000, 1)], [(b - 300, 1)], b, 10)[1])
        start, why = dc.hold_since([(b - 9000, 1)], [(b - 3000, 1), (b - 300, 0)], b, 10)   # 5분 전 끝남 < 10분
        self.assertIsNone(start)
        self.assertIn("안정 대기", why)
        start, _ = dc.hold_since([(b - 9000, 1)], [(b - 3000, 1), (b - 1200, 0)], b, 10)    # 20분 전 끝 + 10분 = 10분 전부터
        self.assertEqual(start, b - 600)
        start, _ = dc.hold_since([], [], b, 10, auto_now=True, chg_now=False)               # 기록 안에서 바뀐 적 없음 = 계속 유지
        self.assertEqual(start, float("-inf"))

    def _model(self, stable=10, minpts=3):
        return {"method": "TREND", "thresholds": TH3,
                "state": {"cond": "HOLD_BIT", "autoBit": "M1", "changeBit": "M7", "stableMin": stable},
                "indicators": [{"indicatorId": 1, "sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
                "trend": {"windowType": "MINUTES", "windowMin": 60, "minPoints": minpts, "limitLo": 800, "limitHi": 855, "basis": "FIXED"}}

    def test_runner_filters_after_break(self):
        """시나리오 3: 온도변경이 끝나고 안정화 뒤 값만 쓴다 — 남은 값이 적으면 대상 외(SKIP)"""
        base = datetime(2026, 12, 24, 10, 0)
        b = dc.ts(base)
        words = {"D1": [(b - 60 * k, 840.0 + (60 - k) * 0.05) for k in range(60, -1, -1)]}
        data = {"word": words, "bit": {"M1": [(b - 86400, 1)], "M7": [(b - 3600, 1), (b - 1800, 0)]},
                "bitNow": {}, "events": [], "db": {}, "basis": []}
        r = dr.evaluate(self._model(), data, base)                 # 12-28 파트 2: 30분 전 끝 + 10분 = 20분 전 진입 → 60분 구간이 다 차려면 40분 더
        self.assertEqual(r["level"], "SKIP")
        self.assertIn("유지 구간 진입 후 40분 뒤에 판정", r["detail"])
        data["bit"]["M7"] = [(b - 7200, 1), (b - 4200, 0)]         # 70분 전 끝 + 10분 = 60분 전 진입 → 첫 판정
        r = dr.evaluate(self._model(), data, base)
        self.assertEqual(r["trend"]["n"], 60)                      # 진입 시각 값은 빼고 그 뒤 60개
        self.assertTrue(r["detail"].startswith("D1이 현재 변화 속도로"))
        self.assertEqual(r["direction"], "UP")
        r = dr.evaluate(self._model(minpts=70), data, base)
        self.assertEqual(r["level"], "SKIP")
        data["bit"]["M7"] = [(b - 3600, 1)]                        # 온도변경 진행 중
        r = dr.evaluate(self._model(), data, base)
        self.assertEqual(r["level"], "SKIP")
        self.assertIn("온도변경", r["detail"])
        data["bit"] = {"M1": [(b - 86400, 1), (b - 120, 0)], "M7": [(b - 86400, 0)]}   # 수동 전환
        self.assertIn("수동", dr.evaluate(self._model(), data, base)["detail"])


class FirstJudgeTest(unittest.TestCase):
    """12-28 파트 2 수정 2 — 첫 판정 시점 = 유지 구간 진입 + 변화 구간"""
    B = 100000.0

    def test_start(self):
        b = self.B
        self.assertEqual(dc.hold_start_at([(b - 9000, 1)], [(b - 3000, 1), (b - 1200, 0)], b, 10), b - 600)
        self.assertEqual(dc.hold_start_at([(b - 300, 1)], [(b - 9000, 0)], b, 10), b - 300)   # 자동운전 켠 시각이 늦으면 그때부터
        self.assertEqual(dc.hold_start_at([], [], b, 10), float("-inf"))

    def test_wait(self):
        b = self.B
        self.assertEqual(dc.first_judge_wait_min(b - 600, b, 60), 50)
        self.assertEqual(dc.first_judge_wait_min(b - 630, b, 60), 50)     # 49.5분 → 올림 50
        self.assertIsNone(dc.first_judge_wait_min(b - 3600, b, 60))
        self.assertIsNone(dc.first_judge_wait_min(float("-inf"), b, 60))
        self.assertIsNone(dc.first_judge_wait_min(None, b, 60))


class DirectionStoreTest(unittest.TestCase):
    """2026-12-24 시나리오 6: 도달 방향이 판정 결과·알림에 저장된다 (DB 대신 실행 SQL 인자를 본다)"""

    def setUp(self):
        self.calls = []
        self._orig = (ds._tx, ds._exec, ds._q)

        class _Tx:
            def __enter__(s):
                return "conn"

            def __exit__(s, *a):
                return False
        ds._tx = lambda: _Tx()
        ds._exec = lambda conn, sql, p=None: self.calls.append((sql, p))

    def tearDown(self):
        ds._tx, ds._exec, ds._q = self._orig

    def test_result_and_alert_direction(self):
        model = {"modelId": 1, "targetId": "P1", "alert": {"persist": 1, "release": 3}}
        base = datetime(2026, 12, 24, 10, 0)
        dr._store_results(model, base, {"value": 6.5, "level": "OBSERVE", "detail": "d", "direction": "UP", "values": {}}, base)
        self.assertIn("direction", self.calls[0][0])
        self.assertEqual(self.calls[0][1]["dir"], "UP")
        # 알림 열기 — 방향 같이
        ds._q = lambda sql, p=None: [{"level_code": "OBSERVE"}] if "bot_det_result" in sql else []
        self.calls.clear()
        self.assertEqual(dr._update_alert(model, base, 6.5, None, "DOWN"), "open")
        self.assertEqual(self.calls[0][1]["dir"], "DOWN")
        # 열린 알림이 그대로면 마지막 값·방향만 갱신
        ds._q = lambda sql, p=None: ([{"level_code": "OBSERVE"}] if "bot_det_result" in sql
                                     else [{"alert_id": 9, "level_code": "OBSERVE", "peak_level": "OBSERVE"}])
        self.calls.clear()
        self.assertIsNone(dr._update_alert(model, base, 5.0, None, "UP"))
        self.assertEqual(self.calls[0][1], {"v": 5.0, "d": "UP", "i": 9})


class StepConfigTest(unittest.TestCase):
    """2026-12-24 시나리오 14: 판정 주기 설정(DET_STEP_MIN) 하나로 판정과 화면이 같이 바뀐다"""

    def test_step(self):
        import app.core.alarm_plan as ap
        orig, orig_step = ap.get_config, dc.STEP_MIN
        try:
            for raw, want in (("30", 30), ("15", 15), ("7", 10), ("abc", 10), (None, 10)):
                ap.get_config = lambda k, d=None, raw=raw: raw if raw is not None else d
                self.assertEqual(ds.sync_step(), want)
                self.assertEqual(dc.STEP_MIN, want)
        finally:
            ap.get_config, dc.STEP_MIN = orig, orig_step

    def test_set_step(self):
        """판정 주기 설정 화면 — 5·10·15·30 만 저장, 그 밖은 입력 오류"""
        import app.core.alarm_plan as ap
        store = {}
        orig = (ap.get_config, ap.set_config, dc.STEP_MIN)
        try:
            ap.get_config = lambda k, d=None: store.get(k, d)
            ap.set_config = lambda k, v, desc: store.__setitem__(k, str(v))
            r = ds.set_step({"stepMin": "15"}, "tester")
            self.assertEqual((r["before"], r["stepMin"], dc.STEP_MIN, store[ds.CFG_STEP]), (10, 15, 15, "15"))
            for bad in ("7", "", None, "abc", 60):
                with self.assertRaises(ds.DetError) as cm:
                    ds.set_step({"stepMin": bad})
                self.assertIn("stepMin", cm.exception.fields)
            self.assertEqual(store[ds.CFG_STEP], "15")
        finally:
            ap.get_config, ap.set_config, dc.STEP_MIN = orig


class HoursTextTest(unittest.TestCase):
    """2026-12-24 알림 기준 시간·분 — 도달 예상 문구도 'N시간 M분'"""

    def test_fmt_hours(self):
        for h, want in ((5, "5시간"), (1.5, "1시간 30분"), (0.25, "15분"), (0, "0분"), (2 + 1 / 60, "2시간 1분"), (None, "-")):
            self.assertEqual(dc.fmt_hours(h), want)

    def test_minute_threshold(self):
        """분 단위 임계값(시간 소수)도 3단계 순서 검사를 통과하고 단계가 맞게 나온다"""
        th = [{"level": "OBSERVE", "op": "<=", "value": 2}, {"level": "CAUTION", "op": "<=", "value": 1},
              {"level": "WARNING", "op": "<=", "value": 0.5}]
        self.assertIsNone(dc.trend_threshold_error(th))
        self.assertIsNotNone(dc.trend_threshold_error([dict(t, value=0.5) if t["level"] == "CAUTION" else t for t in th]))


class NamingTest(unittest.TestCase):
    """2026-12-24 명명 규칙 — 조사, 정상 문장"""

    def test_josa(self):
        for w, want in (("온도", "가"), ("소입1존 온도", "가"), ("침탄 현재값", "이"), ("D1", "이"), ("D2", "가"), ("PV", "이(가)")):
            self.assertEqual(dc.josa(w), want)

    def test_normal_sentence(self):
        b = 1_000_000.0
        pts = [(b - 3600 + 60 * k, 840.0) for k in range(61)]
        _v, hint, det, _i = dc.eval_trend(pts, b, {"windowType": "MINUTES", "windowMin": 60, "minPoints": 5, "limitHi": 855, "limitLo": 800}, name="로 내 온도")
        self.assertEqual(hint, "NONE")
        self.assertTrue(det.startswith("로 내 온도가 움직이지 않아 정상입니다."))
        self.assertNotIn("도달", det)



class IsoDistTest(unittest.TestCase):
    """2026-12-24 격리 알림 기준 화면 — 분포표·백분위·검증·기여 지표 방향 (요청서 9장)"""

    def vals(self, n=20000):
        import random
        rnd = random.Random(7)
        return [min(1.0, max(0.0, rnd.betavariate(8, 10))) for _ in range(n)]

    def test_bins_sum_and_tops(self):
        """1·2: 구간 건수 합 = 총 건수, 상위 % 점수 = 직접 계산, 9: 수만 건도 바로"""
        import time
        v = self.vals(50000)
        t0 = time.time()
        d = dc.iso_dist(v)
        self.assertLess(time.time() - t0, 2.0)
        self.assertEqual(sum(b["count"] for b in d["bins"]), len(v))
        self.assertEqual(sum(c for _, c in d["fine"]), len(v))
        s = sorted(v)
        for key, p in dc.ISO_TOPS:
            x = dc.top_score(s, p)
            self.assertAlmostEqual(d["tops"][key], x, places=4)   # 화면 표시는 소수 4자리
            share = sum(1 for y in s if y >= x) / len(s)
            self.assertGreaterEqual(share, p - 1e-9)                      # 이 점수 이상이 p 이상
            self.assertLess(sum(1 for y in s if y > x) / len(s), p + 1e-9)  # 이 점수 초과는 p 미만
        self.assertEqual(d["bins"][0]["topCum"], 100.0)
        self.assertEqual(dc.iso_dist([]), {"count": 0, "bins": [], "tops": {}, "fine": []})

    def test_boundary_bin(self):
        """3: 경계값 0.55 는 0.55~0.60 구간·세밀 칸 550"""
        d = dc.iso_dist([0.55, 0.5499, 0.7])
        self.assertEqual([(b["from"], b["count"]) for b in d["bins"]][:3], [(0.5, 1), (0.55, 1), (0.6, 0)])
        self.assertIn([550, 1], d["fine"])

    def test_iso_threshold_range_and_order(self):
        """6: 순서 틀리면 거부, 0~1 밖 거부, 비운 단계는 허용"""
        V = ValidateTest()
        base = dict(method="ISOLATION", conds=[])
        f = V.fields(V.body(**base, thresholds=[{"level": "OBSERVE", "op": ">=", "value": 0.7}, {"level": "CAUTION", "op": ">=", "value": 0.6}]))
        self.assertIn("thresholds", f)
        f = V.fields(V.body(**base, thresholds=[{"level": "WARNING", "op": ">=", "value": 1.2}]))
        self.assertIn("0 이상 1 이하", f["thresholds.WARNING.value"])
        f = V.fields(V.body(**base, thresholds=[{"level": "OBSERVE", "op": ">=", "value": 0.55}, {"level": "WARNING", "op": ">=", "value": 0.7}]))
        self.assertEqual(f, {})

    def test_contrib_direction(self):
        """3-6: 기여 지표에 평소보다 높음/낮음"""
        top = dc.contributions([12, 3, 5], [10, 5, 5], [1, 1, 1], ["가", "나", "다"], 3)
        self.assertEqual(top, ["가 12(평소 10보다 높음)", "나 3(평소 5보다 낮음)", "다 5(평소 5)"])


if __name__ == "__main__":
    unittest.main()


class RuleSetpointTest(unittest.TestCase):
    """12-28 파트 3 R1 — Rule 설정값 ± 허용폭 (시나리오 R1-1 ~ R1-9)"""
    TH = [{"level": "OBSERVE", "op": ">=", "value": 5}, {"level": "CAUTION", "op": ">=", "value": 10},
          {"level": "WARNING", "op": ">=", "value": 20}]
    TAGS = {"D1": {"dataType": "INT16", "storeMode": "PERIODIC"}, "D2": {"dataType": "INT16", "storeMode": "PERIODIC"},
            "D3": {"dataType": "INT16", "storeMode": "PERIODIC"}, "M1": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}}

    def _model(self, tol=0, stable=10, th=None):
        return {"method": "RULE", "state": {"cond": "ALL"}, "thresholds": th or self.TH, "conds": [],
                "indicators": [{"indicatorId": 1, "sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10,
                                "label": "소입 온도"}],
                "rule": {"ruleType": "SETPOINT", "setAddr": "D2", "tol": tol, "stableMin": stable, "unit": "℃"}}

    def _run(self, pv, sv, model, sv_hist=None):
        base = datetime(2026, 12, 28, 10, 0)
        b = dc.ts(base)
        words = {"D1": [(b - 60 * k, pv) for k in range(30, -1, -1)],
                 "D2": sv_hist(b) if sv_hist else [(b - 60 * k, sv) for k in range(30, -1, -1)]}
        return dr.evaluate(model, {"word": words, "bit": {}, "bitNow": {}, "events": [], "db": {}, "basis": []}, base)

    def test_tolerance(self):
        """R1-2: 설정값 870 허용폭 10 → 875 정상, 885 이탈"""
        th = [{"level": "OBSERVE", "op": ">=", "value": 10}]
        r = self._run(875.0, 870.0, self._model(tol=10, th=th))
        self.assertEqual((r["level"], r["value"]), ("NORMAL", 5.0))
        self.assertIn("허용폭 안", r["detail"])
        r = self._run(885.0, 870.0, self._model(tol=10, th=th))
        self.assertEqual((r["level"], r["value"], r["direction"]), ("OBSERVE", 15.0, "UP"))
        self.assertIn("설정값 870 ± 10 ℃ → 차이 +15 ℃", r["detail"])

    def test_sv_follows(self):
        """R1-3: 설정값이 460 으로 바뀌면 기준도 460 ± 허용폭"""
        r = self._run(465.0, 460.0, self._model(tol=10, th=[{"level": "OBSERVE", "op": ">=", "value": 10}]))
        self.assertEqual(r["level"], "NORMAL")
        r = self._run(875.0, 460.0, self._model(tol=10))
        self.assertEqual(r["level"], "WARNING")

    def test_stable_wait(self):
        """R1-4: 설정값이 바뀐 직후 안정 대기 동안 판정하지 않음(대상 외)"""
        hist = lambda b: [(b - 60 * k, 870.0 if k > 4 else 460.0) for k in range(30, -1, -1)]   # 4분 전에 바뀜
        r = self._run(860.0, None, self._model(stable=10), hist)
        self.assertEqual(r["level"], "SKIP")
        self.assertIn("6분 뒤", r["detail"])
        r = self._run(860.0, None, self._model(stable=0), hist)
        self.assertNotEqual(r["level"], "SKIP")

    def test_levels(self):
        """R1-5: 단계 5/10/20 → 차이 6 주의, 12 경고, 25 심각 (아래로 벗어나도 같음)"""
        self.assertEqual(self._run(876.0, 870.0, self._model())["level"], "OBSERVE")
        self.assertEqual(self._run(858.0, 870.0, self._model())["level"], "CAUTION")
        self.assertEqual(self._run(895.0, 870.0, self._model())["level"], "WARNING")

    def test_no_sv(self):
        """R1-7: 설정값을 읽을 수 없으면 판정하지 않음(NODATA → 알림 안 만듦)"""
        r = self._run(900.0, None, self._model(), lambda b: [])
        self.assertEqual(r["level"], "NODATA")
        self.assertIn("설정값을 읽을 수 없음", r["detail"])
        r = self._run(900.0, None, self._model(), lambda b: [(b - 60 * 20, 870.0)])   # 20분 전 값뿐 = 오래됨
        self.assertEqual(r["level"], "NODATA")

    def _body(self, **rule):
        return {"method": "RULE", "modelName": "r", "alert": {"persist": 3, "release": 3}, "thresholds": self.TH,
                "state": {"cond": "HOLD", "pv": "D1", "sv": "D2"},
                "indicators": [{"sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10}],
                "rule": {"ruleType": "SETPOINT", "setAddr": "D2", "tol": 0, **rule}}

    def fields(self, body, units=None):
        try:
            ds.validate(body, self.TAGS, units=units)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_validate(self):
        out = ds.validate(self._body(tol=3), self.TAGS)
        self.assertEqual((out["state"]["cond"], out["rule"]["setAddr"], out["rule"]["stableMin"], out["conds"]), ("ALL", "D2", 10, []))
        self.assertTrue(all(t["op"] == ">=" for t in out["thresholds"]))
        # R1-8: 주의 ≥ 경고 거부 / 허용폭보다 작은 단계 거부 / 단계 없음 거부
        self.assertIn("thresholds", self.fields(dict(self._body(), thresholds=[dict(self.TH[0], value=12), self.TH[1]])))
        self.assertIn("허용폭", self.fields(self._body(tol=8))["thresholds"])
        self.assertIn("thresholds", self.fields(dict(self._body(), thresholds=[])))
        self.assertIn("rule.setAddr", self.fields(self._body(setAddr="D9")))
        self.assertIn("rule.setAddr", self.fields(self._body(setAddr="D1")))
        self.assertIn("rule.setAddr", self.fields(self._body(setAddr="M1")))
        self.assertIn("indicators.0.aggMethod",
                      self.fields(dict(self._body(), indicators=[{"sourceType": "WORD", "address": "D1", "aggMethod": "SLOPE", "aggWindowMin": 10}])))
        two = dict(self._body(), indicators=[{"sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10},
                                             {"sourceType": "WORD", "address": "D3", "aggMethod": "LAST", "aggWindowMin": 10}])
        self.assertIn("indicators", self.fields(two))

    def test_units(self):
        """R1-6: 단위가 다르면 저장 막음, 모르면 통과(단위 확인 불가)"""
        bad = {"D1": {"unit": "℃", "kind": "TEMP"}, "D2": {"unit": "%", "kind": "CP"}}
        self.assertIn("단위가 달라", self.fields(self._body(), bad)["rule.setAddr"])
        ok = ds.validate(self._body(), self.TAGS, units={"D1": {"unit": "℃", "kind": "TEMP"}, "D2": {"unit": "℃", "kind": "TEMP"}})
        self.assertEqual((ok["rule"]["unit"], ok["rule"]["unitKnown"]), ("℃", True))
        self.assertEqual(self.fields(self._body(), {"D1": {"unit": "℃", "kind": "TEMP"}}), {})

    def test_cond_unchanged(self):
        """R1-1: 조건표 규칙은 예전 그대로(rule 없으면 COND, 대상 구간 HOLD 유지)"""
        body = {"method": "RULE", "modelName": "r", "alert": {"persist": 3, "release": 3},
                "thresholds": [{"level": "OBSERVE", "op": ">=", "value": 0.5}],
                "state": {"cond": "HOLD", "pv": "D1", "sv": "D2", "band": 2, "slopeMax": 10},
                "indicators": [{"sourceType": "WORD", "address": "D1", "aggMethod": "MEAN", "aggWindowMin": 10}],
                "conds": [{"indicatorNo": 0, "op": ">", "value": 1}]}
        out = ds.validate(body, self.TAGS)
        self.assertEqual((out["state"]["cond"], out["rule"], len(out["conds"])), ("HOLD", {"ruleType": "COND"}, 1))
        self.assertEqual(out["thresholds"][0]["op"], ">=")


class RuleProgressTest(unittest.TestCase):
    """12-28 파트 3 R2 — 진행 비트 조건 (시나리오 R2-1 ~ R2-8)"""
    TH = [{"level": "OBSERVE", "op": ">", "value": 10}, {"level": "CAUTION", "op": ">", "value": 30},
          {"level": "WARNING", "op": ">", "value": 60}]
    TAGS = {"M1": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}, "D1": {"dataType": "INT16", "storeMode": "PERIODIC"},
            "D2": {"dataType": "INT16", "storeMode": "PERIODIC"}, "D3": {"dataType": "INT16", "storeMode": "PERIODIC"}}

    def _model(self, **rule):
        return {"method": "RULE", "state": {"cond": "ALL"}, "thresholds": self.TH, "conds": [],
                "indicators": [{"indicatorId": 1, "sourceType": "BIT", "address": "M1", "aggMethod": "ON_RATIO", "aggWindowMin": 10,
                                "label": "승온 진행"}],
                "rule": {"ruleType": "PROGRESS", "setTimeAddr": "D1", "gapMin": 2, "arrivePv": "D2", "arriveSv": "D3", "tol": 10,
                         "arriveLevel": "CAUTION", "unit": "℃", **rule}}

    def _run(self, bit, model=None, settime=60.0, pv=870.0, sv=870.0, base_min=0):
        base = datetime(2026, 12, 28, 12, base_min)
        b = dc.ts(base)
        mins = range(240, -1, -1)
        words = {"D1": [(b - 60 * k, settime) for k in mins] if settime is not None else [],
                 "D2": [(b - 60 * k, pv) for k in mins], "D3": [(b - 60 * k, sv) for k in mins]}
        data = {"word": words, "bit": {"M1": [(b - 60 * m, v) for m, v in bit]}, "bitNow": {}, "events": [], "db": {}, "basis": []}
        return dr.evaluate(model or self._model(), data, base)

    def test_delay_levels(self):
        """R2-1·2: 설정 60분, ON 75분 → 주의 / 95분 → 경고 / 125분 → 심각 / 50분 → 정상"""
        for on_min, lv in ((75, "OBSERVE"), (95, "CAUTION"), (125, "WARNING"), (50, "NORMAL")):
            r = self._run([(200, 0), (on_min, 1)])
            self.assertEqual(r["level"], lv, on_min)
        r = self._run([(200, 0), (75, 1)])
        self.assertAlmostEqual(r["value"], 15.0)
        self.assertIn("진행 75분 / 설정시간 60분 → 지연 15분", r["detail"])

    def test_off_in_time(self):
        """R2-3·4: 설정시간 안에 OFF, 끝 값이 목표 ± 허용폭 안 → 도달 기록, 알림 없음"""
        r = self._run([(70, 1), (15, 0)])        # 55분 걸림, 15분 전 OFF → 이번 판정 구간(끝+2분이 최근 10분 안) 아님
        self.assertEqual(r["level"], "NORMAL")
        self.assertIn("진행 중 아님", r["detail"])
        r = self._run([(60, 1), (5, 0)], pv=875.0)    # 5분 전 OFF + 2분 = 3분 전 → 이번 판정에서 끝남
        self.assertEqual(r["level"], "NORMAL")
        self.assertIn("걸린 55분", r["detail"])
        self.assertIn("도달 (875", r["detail"])
        self.assertFalse(r["oneShot"])

    def test_arrive_fail_once(self):
        """R2-5: 끝 값이 허용폭 밖 → 도달 실패 한 번(다음 판정에서는 다시 안 나옴)"""
        r = self._run([(60, 1), (5, 0)], pv=850.0)
        self.assertEqual((r["level"], r["oneShot"]), ("CAUTION", True))
        self.assertIn("도달 실패 (850", r["detail"])
        r = self._run([(70, 1), (15, 0)], pv=850.0)   # 10분 뒤 판정
        self.assertEqual(r["level"], "NORMAL")

    def test_no_settime(self):
        """R2-6: 설정시간을 읽을 수 없음 → 판정하지 않음"""
        r = self._run([(200, 0), (75, 1)], settime=None)
        self.assertEqual(r["level"], "NODATA")
        self.assertIn("설정시간을 읽을 수 없음", r["detail"])

    def test_gap_merge(self):
        """R2-8: 1분 끊겼다 다시 ON 이면 이어 붙임(처음 ON 부터), 5분 끊기면 새 진행"""
        r = self._run([(200, 0), (80, 1), (40, 0), (39, 1)])
        self.assertAlmostEqual(r["value"], 20.0)
        r = self._run([(200, 0), (80, 1), (40, 0), (35, 1)])
        self.assertAlmostEqual(r["value"], -25.0)
        r = self._run([(200, 0), (80, 1), (1, 0)])    # 1분 전 OFF — 아직 끊김 대기(진행 중으로 봄)
        self.assertIn("진행 80분", r["detail"])

    def _body(self, ths=None, **rule):
        return {"method": "RULE", "modelName": "p", "alert": {"persist": 2, "release": 2}, "thresholds": ths or self.TH,
                "indicators": [{"sourceType": "BIT", "address": "M1", "aggMethod": "ON_RATIO", "aggWindowMin": 10}],
                "rule": {"ruleType": "PROGRESS", "setTimeAddr": "D1", **rule}}

    def fields(self, body):
        try:
            ds.validate(body, self.TAGS)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_validate(self):
        out = ds.validate(self._body(), self.TAGS)
        self.assertEqual((out["state"]["cond"], out["rule"]["gapMin"], out["rule"]["arrivePv"]), ("ALL", 2, None))
        self.assertTrue(all(t["op"] == ">" for t in out["thresholds"]))
        self.assertIn("rule.setTimeAddr", self.fields(self._body(setTimeAddr="M1")))
        self.assertIn("rule.arriveSv", self.fields(self._body(arrivePv="D2")))
        self.assertEqual(self.fields(self._body(arrivePv="D2", arriveSv="D3", tol=10)), {})
        self.assertIn("thresholds", self.fields(self._body(ths=[dict(self.TH[0], value=40), self.TH[1]])))
        word = dict(self._body(), indicators=[{"sourceType": "WORD", "address": "D2", "aggMethod": "MEAN", "aggWindowMin": 10}])
        self.assertIn("indicators.0.sourceType", self.fields(word))

    def test_alert_one_shot(self):
        """도달 실패는 연속 횟수 없이 바로 연다(persist_now=1)"""
        self.assertEqual(dc.alert_step(["NORMAL", "CAUTION"], None, 1, 2), ("open", "CAUTION"))


class RulePatternTest(unittest.TestCase):
    """12-28 파트 3 R3 — 패턴 규칙(LOT 단위)"""
    ITEMS = [{"label": "소입 온도", "source": "PATTERN", "col": "ptrn_val_001", "tol": 10, "unit": "℃",
              "th": {"OBSERVE": 10, "CAUTION": 20, "WARNING": 30}},
             {"label": "CP", "source": "TAG", "svAddr": "D9", "tol": 0.05, "unit": "%C",
              "th": {"OBSERVE": 0.05, "CAUTION": 0.1}}]
    TAGS = {"D1": {"dataType": "INT16", "storeMode": "PERIODIC"}, "D2": {"dataType": "INT16", "storeMode": "PERIODIC"},
            "D9": {"dataType": "INT16", "storeMode": "PERIODIC"}}

    def _model(self, wait=30):
        return {"method": "RULE", "state": {"cond": "ALL"}, "thresholds": [], "conds": [],
                "indicators": [{"indicatorId": 1, "sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10},
                               {"indicatorId": 2, "sourceType": "WORD", "address": "D2", "aggMethod": "LAST", "aggWindowMin": 10}],
                "rule": {"ruleType": "PATTERN", "items": self.ITEMS, "waitMin": wait}}

    def _run(self, t1, cp, cp_sv=0.65, ptrn="P1", start_min=120, wait=30, ptrn_vals=None):
        base = datetime(2026, 12, 28, 12, 0)
        b = dc.ts(base)
        k = range(30, -1, -1)
        data = {"word": {"D1": [(b - 60 * i, t1) for i in k], "D2": [(b - 60 * i, cp) for i in k], "D9": [(b - 60 * i, cp_sv) for i in k]},
                "bit": {}, "bitNow": {}, "events": [], "db": {}, "basis": [],
                "works": [{"lotNo": "L1", "ptrnCode": ptrn, "strt": b - start_min * 60, "end": None}],
                "ptrn": {"P1": ptrn_vals or {"ptrn_val_001": 870.0}}}
        return dr.evaluate(self._model(wait), data, base)

    def test_normal_and_levels(self):
        """R3-3·5: 정상 / 소입 온도 허용폭 밖 → 단계, 가장 높은 항목 단계가 모델 단계"""
        r = self._run(875.0, 0.66)
        self.assertEqual(r["level"], "NORMAL")
        self.assertIn("LOT L1 · 패턴 P1", r["detail"])
        r = self._run(892.0, 0.66)
        self.assertEqual((r["level"], r["value"]), ("CAUTION", 22.0))
        self.assertIn("소입 온도 892/870±10 ℃ (+22) 경고", r["detail"])
        r = self._run(875.0, 0.80)          # CP 차이 0.15 → 경고
        self.assertEqual(r["level"], "CAUTION")

    def test_skip_cases(self):
        """작업 없음 / 시작 후 대기 / 알 수 없는 패턴(R3-7) → 대상 외(알림 없음)"""
        base = datetime(2026, 12, 28, 12, 0)
        r = dr.evaluate(self._model(), {"word": {}, "bit": {}, "bitNow": {}, "events": [], "db": {}, "basis": [], "works": [], "ptrn": {}}, base)
        self.assertIn("작업(LOT) 진행 중이 아님", r["detail"])
        r = self._run(875.0, 0.66, start_min=10)
        self.assertEqual(r["level"], "SKIP")
        self.assertIn("20분 뒤 판정", r["detail"])
        r = self._run(875.0, 0.66, ptrn="P9")
        self.assertEqual(r["level"], "SKIP")
        self.assertIn("알 수 없는 패턴(P9)", r["detail"])

    def test_no_target(self):
        """R3-8: 설정값을 읽을 수 없으면 그 항목 평가 불가, 전부 없으면 평가 불가(NODATA)"""
        r = self._run(875.0, 0.66, ptrn_vals={"ptrn_val_002": 1.0}, cp_sv=None)
        self.assertEqual(r["level"], "NODATA")
        self.assertIn("평가 불가", r["detail"])

    def test_summary_helpers(self):
        s = dc.summarize_item([(60, 875.0), (120, 885.0), (180, 862.0)], lambda t: 870.0, 10, 0, 180)
        self.assertEqual(s, {"maxDev": 15.0, "outMin": 1, "n": 3})
        self.assertEqual(dc.run_overall(["SKIP", "NORMAL", "CAUTION", "NODATA"]), "CAUTION")
        self.assertEqual(dc.run_overall(["SKIP", "NODATA"]), "NOEVAL")
        self.assertEqual(dc.item_level(-25, 10, {"OBSERVE": 10, "CAUTION": 20}), "CAUTION")
        self.assertEqual(dc.item_level(8, 10, {"OBSERVE": 5}), "NORMAL")

    def _body(self, items=None, inds=None):
        return {"method": "RULE", "modelName": "p", "alert": {"persist": 2, "release": 2}, "thresholds": [],
                "indicators": inds or [{"sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10},
                                       {"sourceType": "WORD", "address": "D2", "aggMethod": "LAST", "aggWindowMin": 10}],
                "rule": {"ruleType": "PATTERN", "items": items or self.ITEMS, "waitMin": ""}}

    def fields(self, body, units=None):
        try:
            ds.validate(body, self.TAGS, units=units, pcols={"ptrn_val_001": {"col_unit": "℃"}})
        except ds.DetError as e:
            return e.fields
        return {}

    def test_validate(self):
        """R3-1: 저장됨(패턴 정보는 입력하지 않음), 항목별 검증"""
        out = ds.validate(self._body(), self.TAGS, pcols={"ptrn_val_001": {"col_unit": "℃"}})
        self.assertEqual((out["state"]["cond"], out["rule"]["waitMin"], out["thresholds"], len(out["rule"]["items"])), ("ALL", 60, [], 2))
        self.assertEqual(out["rule"]["items"][0]["watch"], "D1")
        bad = [dict(self.ITEMS[0], col="ptrn_val_099"), dict(self.ITEMS[1], svAddr="")]
        f = self.fields(self._body(bad))
        self.assertIn("rule.items.0.col", f)
        self.assertIn("rule.items.1.svAddr", f)
        self.assertIn("rule.items.0.th", self.fields(self._body([dict(self.ITEMS[0], th={"OBSERVE": 30, "CAUTION": 20}), self.ITEMS[1]])))
        self.assertIn("rule.items.0.th", self.fields(self._body([dict(self.ITEMS[0], th={}), self.ITEMS[1]])))
        self.assertIn("rule.items", self.fields(self._body(inds=[{"sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10}])))
        self.assertIn("단위가 달라", self.fields(self._body(), {"D1": {"unit": "%C"}})["rule.items.0.col"])


class PatternRunCloseTest(unittest.TestCase):
    """R3-3·6·9·10 — 끝난 운전 결과 한 줄, 알림 묶기, 중복 없음 (DB 대신 가짜 함수)"""

    def setUp(self):
        self.saved, self.alerts, self.exists = [], [], set()
        self.orig = {k: getattr(ds, k) for k in ("plc_fac", "ended_works", "pattern_run_exists", "pattern_values", "save_pattern_run", "_q")}
        self.orig_bind = dr._bind_run_alert
        a, z = datetime(2026, 12, 28, 8, 0), datetime(2026, 12, 28, 12, 0)
        self.levels = ["NORMAL", "CAUTION", "NORMAL"]
        ds.plc_fac = lambda p: "F1"
        ds.ended_works = lambda f, x, y: [{"lot_no": "L1", "ptrn_code": "P1", "work_strt": a, "work_end": z}]
        ds.pattern_run_exists = lambda m, l, s: (m, l, s) in self.exists
        ds.pattern_values = lambda f, c: {"P1": {"ptrn_val_001": 870.0}} if "P1" in c else {}
        ds._q = lambda sql, p=None: [{"level_code": x} for x in self.levels]

        def save(row):
            key = (row["m"], row["l"], row["s"])
            if key in self.exists:
                return None
            self.exists.add(key)
            self.saved.append(row)
            return len(self.saved)
        ds.save_pattern_run = save
        dr._bind_run_alert = lambda model, a, z, overall: (self.alerts.append(overall) or 77) if overall in ("OBSERVE", "CAUTION", "WARNING") else None
        b = dc.ts(z)
        self.hist = {"D1": [(b - 60 * i, 870.0 + (15 if i == 30 else 0)) for i in range(200, -1, -1)]}
        self.model = {"modelId": 5, "targetId": "PLC", "plcCode": "PLC", "createdAt": "2026-12-01 00:00",
                      "indicators": [{"indicatorId": 1, "sourceType": "WORD", "address": "D1", "aggMethod": "LAST", "aggWindowMin": 10}],
                      "rule": {"ruleType": "PATTERN", "waitMin": 30, "items": [RulePatternTest.ITEMS[0]]}}

    def tearDown(self):
        for k, v in self.orig.items():
            setattr(ds, k, v)
        dr._bind_run_alert = self.orig_bind

    def test_close_once(self):
        import asyncio
        now = datetime(2026, 12, 28, 12, 5)
        n = asyncio.run(dr.pattern_close_runs(self.model, now, self.hist))
        self.assertEqual(n, 1)
        row = self.saved[0]
        self.assertEqual((row["o"], row["wi"], row["wd"], row["a"]), ("CAUTION", "소입 온도", 15.0, 77))
        items = json.loads(row["j"])
        self.assertEqual((items[0]["maxDev"], items[0]["outMin"], items[0]["target"]), (15.0, 1, 870.0))
        # 재시작 뒤 다시 돌아도 같은 운전은 다시 저장하지 않음
        self.assertEqual(asyncio.run(dr.pattern_close_runs(self.model, now, self.hist)), 0)
        self.assertEqual(len(self.saved), 1)

    def test_unknown_and_noeval(self):
        import asyncio
        ds.pattern_values = lambda f, c: {}
        asyncio.run(dr.pattern_close_runs(self.model, datetime(2026, 12, 28, 12, 5), self.hist))
        self.assertEqual((self.saved[0]["o"], self.alerts), ("UNKNOWN", []))
        self.exists.clear()
        self.saved.clear()
        ds.pattern_values = lambda f, c: {"P1": {"ptrn_val_001": 870.0}}
        self.levels = ["SKIP", "NODATA"]
        asyncio.run(dr.pattern_close_runs(self.model, datetime(2026, 12, 28, 12, 5), self.hist))
        self.assertEqual(self.saved[0]["o"], "NOEVAL")
        self.assertIn("평가하지 못했습니다", self.saved[0]["n"])


class DowntimeRuleTest(unittest.TestCase):
    """12-29 파트 5 2단계 — 비가동 감지 설정 검증 · 비교 방식 고정 · 계획 정지 시간대"""
    TAGS = {"M1": {"dataType": "BOOL", "storeMode": "ON_CHANGE"}, "M2": {"dataType": "BOOL", "storeMode": "ON_CHANGE"},
            "D1": {"dataType": "INT16", "storeMode": "PERIODIC"}}

    def _body(self, inds=("M1",), **rule):
        r = {"ruleType": "DOWNTIME", "signals": [{"when": "OFF"} for _ in inds], **rule}
        return {"method": "RULE", "modelName": "dt", "alert": {"persist": 2, "release": 2},
                "thresholds": [{"level": "OBSERVE", "op": ">=", "value": 1}],
                "indicators": [{"sourceType": "WORD" if a.startswith("D") else "BIT", "address": a,
                                "aggMethod": "MEAN" if a.startswith("D") else "ON_RATIO", "aggWindowMin": 10} for a in inds],
                "rule": r}

    def fields(self, body, existing=None):
        try:
            ds.validate(body, self.TAGS, existing)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_defaults(self):
        out = ds.validate(self._body(inds=("M1", "M2")), self.TAGS)
        r = out["rule"]
        self.assertEqual((r["combine"], r["minMin"], r["mergeMin"], r["endMin"], r["plans"]), ("OR", 5, 10, 3, []))
        self.assertEqual([s["when"] for s in r["signals"]], ["OFF", "OFF"])
        self.assertEqual(out["state"]["cond"], "ALL")
        self.assertEqual(out["thresholds"], [])      # 비가동 감지는 단계 기준 없음

    def test_invalid(self):
        self.assertIn("indicators", self.fields(self._body(inds=("D1",))))           # 워드 불가 — 비트만
        self.assertIn("rule.signals.0.when", self.fields(self._body(signals=[{"when": ""}])))
        self.assertIn("rule.combine", self.fields(self._body(combine="XOR")))
        self.assertIn("rule.minMin", self.fields(self._body(minMin=0)))
        self.assertIn("rule.minMin", self.fields(self._body(minMin=241)))
        self.assertIn("rule.endMin", self.fields(self._body(endMin=61)))
        self.assertIn("rule.mergeMin", self.fields(self._body(mergeMin=-1)))
        self.assertEqual(self.fields(self._body(combine="AND", minMin=1, mergeMin=0, endMin=0)), {})

    def test_plans(self):
        ok = [{"days": [0, 1, 2, 3, 4], "from": "12:00", "to": "13:00"}, {"days": [6], "from": "00:00", "to": "24:00"},
              {"days": [4], "from": "22:00", "to": "06:00"}]
        self.assertEqual(len(ds.validate(self._body(plans=ok), self.TAGS)["rule"]["plans"]), 3)
        self.assertIn("rule.plans.0.days", self.fields(self._body(plans=[{"days": [], "from": "12:00", "to": "13:00"}])))
        self.assertIn("rule.plans.0.days", self.fields(self._body(plans=[{"days": [7], "from": "12:00", "to": "13:00"}])))
        self.assertIn("rule.plans.0.from", self.fields(self._body(plans=[{"days": [1], "from": "25:00", "to": "13:00"}])))
        self.assertIn("rule.plans.0.to", self.fields(self._body(plans=[{"days": [1], "from": "12:00", "to": "12:00"}])))
        self.assertIn("rule.plans", self.fields(self._body(plans=ok * 4)))

    def test_plan_hit(self):
        P = [{"days": [0], "from": "12:00", "to": "13:00"}, {"days": [4], "from": "22:00", "to": "06:00"}]
        mon = datetime(2026, 12, 28)       # 월요일
        self.assertTrue(dc.plan_hit(mon.replace(hour=12, minute=30), P))
        self.assertFalse(dc.plan_hit(mon.replace(hour=13), P))                  # 끝 시각은 포함 안 함
        self.assertFalse(dc.plan_hit(mon.replace(hour=11, minute=59), P))
        fri = datetime(2027, 1, 1, 23)    # 금요일 밤 → 토요일 새벽까지
        self.assertTrue(dc.plan_hit(fri, P))
        self.assertTrue(dc.plan_hit(datetime(2027, 1, 2, 5, 59), P))
        self.assertFalse(dc.plan_hit(datetime(2027, 1, 2, 6, 0), P))
        self.assertFalse(dc.plan_hit(datetime(2027, 1, 3, 5), P))               # 일요일 새벽은 아님
        self.assertTrue(dc.plan_hit(datetime(2027, 1, 3, 23, 59), [{"days": [6], "from": "00:00", "to": "24:00"}]))
        self.assertEqual((dc.hm_min("24:00"), dc.hm_min("24:01"), dc.hm_min("7:05"), dc.hm_min("x")), (1440, None, 425, None))

    def test_rule_type_locked(self):
        """비교 방식은 만든 뒤 바꿀 수 없다 — 다섯 가지 모두"""
        cond = {"method": "RULE", "rule": {"ruleType": "COND"}, "indicators": [], "conds": []}
        self.assertIn("rule.ruleType", self.fields(self._body(), existing=cond))
        dt = {"method": "RULE", "rule": {"ruleType": "DOWNTIME"}, "indicators": [], "conds": []}
        self.assertNotIn("rule.ruleType", self.fields(self._body(), existing=dt))
        b = {"method": "RULE", "modelName": "c", "alert": {"persist": 2, "release": 2}, "rule": {"ruleType": "COND"},
             "indicators": [{"sourceType": "BIT", "address": "M1", "aggMethod": "ON_RATIO", "aggWindowMin": 10}],
             "conds": [{"indicatorNo": 0, "op": ">=", "value": 1}]}
        self.assertIn("rule.ruleType", self.fields(b, existing=dt))

    def test_runner_skips(self):
        m = {"method": "RULE", "state": {"cond": "ALL"}, "thresholds": [], "conds": [],
             "indicators": [{"indicatorId": 1, "sourceType": "BIT", "address": "M1", "aggMethod": "ON_RATIO", "aggWindowMin": 10}],
             "rule": {"ruleType": "DOWNTIME", "signals": [{"address": "M1", "when": "OFF"}]}}
        r = dr.evaluate(m, {"word": {}, "bit": {}, "bitNow": {}, "events": [], "db": {}, "basis": []}, datetime(2026, 12, 29, 10))
        self.assertEqual(r["level"], "SKIP")


class DowntimeRecordTest(unittest.TestCase):
    """12-29 파트 5 3단계 — 비가동 감지 → 비가동 이력 자동 기록 (요청서 7장 감지 시험 1~8)"""
    NOW = datetime(2026, 12, 29, 12, 0)

    def setUp(self):
        self.rows, self.results, self.next = [], [], 1
        self.saved = {k: getattr(ds, k) for k in ("downtime_rows", "insert_downtime", "set_downtime_end", "plc_fac")}
        self.saved_store = dr._store_results

        def rows(target, since):
            return [dict(r) for r in self.rows if r["target_id"] == target]

        def insert(row):
            if any(r["target_id"] == row["t"] and r["started_at"] == row["s"] for r in self.rows):
                return None
            r = {"dt_id": self.next, "model_id": row["m"], "target_id": row["t"], "started_at": row["s"], "ended_at": row["e"],
                 "status": "AUTO", "plan": row["p"], "signals": json.loads(row["j"]), "cause_code": None}
            self.next += 1
            self.rows.append(r)
            return r["dt_id"]

        def set_end(i, e):
            next(r for r in self.rows if r["dt_id"] == i)["ended_at"] = e
        ds.downtime_rows, ds.insert_downtime, ds.set_downtime_end = rows, insert, set_end
        ds.plc_fac = lambda p: "BATCH-01"
        dr._store_results = lambda model, base, r, t, per_rows=(): self.results.append(r)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(ds, k, v)
        dr._store_results = self.saved_store

    def model(self, signals=(("M1", "OFF"),), combine="OR", **rule):
        r = {"ruleType": "DOWNTIME", "signals": [{"address": a, "label": a, "when": w} for a, w in signals], "combine": combine,
             "minMin": 5, "mergeMin": 10, "endMin": 3, "plans": [], **rule}
        return {"modelId": 9, "method": "RULE", "plcCode": "BATCH-01-BCF", "targetId": "BATCH-01-BCF", "createdAt": "2026-12-28 00:00:00",
                "indicators": [{"address": a, "label": a} for a, _ in signals], "rule": r}

    def run_at(self, model, bits, now_vals, now=None):
        """bits: {주소: [(분 전, 값)]} (NOW 기준), now_vals: {주소: bool 또는 None}"""
        import asyncio
        now = now or self.NOW
        b = dc.ts(self.NOW)
        data = {"bit": {a: [(b - 60 * m, float(v)) for m, v in pts] for a, pts in bits.items()},
                "bitNow": {a: v for a, v in now_vals.items() if v is not None}}
        return asyncio.run(dr.downtime_run(model, now, now, data))

    def test_1_short_not_recorded(self):
        """1: 최소 지속(5분) 미만은 기록하지 않는다"""
        r = self.run_at(self.model(), {"M1": [(200, 1), (60, 0), (57, 1)]}, {"M1": True})
        self.assertEqual((r["inserted"], len(self.rows)), (0, 0))
        r = self.run_at(self.model(), {"M1": [(200, 1), (3, 0)]}, {"M1": False})     # 진행 중이지만 3분째
        self.assertEqual(len(self.rows), 0)

    def test_2_3_insert_then_end(self):
        """2: 5분 이상 → 1건(자동 감지, 종료 비어 있음) / 3: 복귀 후 종료 유지(3분) 지나면 종료 시각"""
        m = self.model()
        r = self.run_at(m, {"M1": [(200, 1), (30, 0)]}, {"M1": False})
        self.assertEqual(r["inserted"], 1)
        self.assertEqual((self.rows[0]["status"], self.rows[0]["ended_at"]), ("AUTO", None))
        self.assertEqual(self.rows[0]["started_at"], datetime(2026, 12, 29, 11, 30))
        self.assertIn("비가동 진행 중 — 12-29 11:30부터 30분", self.results[-1]["detail"])
        self.assertEqual(self.rows[0]["signals"][0]["value"], False)
        # 2분 전 복귀 → 아직 종료 아님(종료 유지 3분)
        self.run_at(m, {"M1": [(200, 1), (30, 0), (2, 1)]}, {"M1": True})
        self.assertIsNone(self.rows[0]["ended_at"])
        # 10분 뒤 실행 → 복귀 시각으로 종료
        later = datetime(2026, 12, 29, 12, 10)
        self.run_at(m, {"M1": [(200, 1), (30, 0), (2, 1)]}, {"M1": True}, now=later)
        self.assertEqual(self.rows[0]["ended_at"], datetime(2026, 12, 29, 11, 58))
        self.assertEqual(len(self.rows), 1)
        self.assertIn("가동 중", self.results[-1]["detail"])

    def test_4_merge(self):
        """4: 병합 간격(10분) 안에 다시 시작 → 새 행 없이 한 건, 종료 시각 다시 비움"""
        m = self.model()
        self.run_at(m, {"M1": [(200, 1), (60, 0), (40, 1)]}, {"M1": True})        # 11:00~11:20 비가동, 종료됨
        self.assertEqual((len(self.rows), self.rows[0]["ended_at"]), (1, datetime(2026, 12, 29, 11, 20)))
        r = self.run_at(m, {"M1": [(200, 1), (60, 0), (40, 1), (33, 0)]}, {"M1": False})   # 7분 뒤 다시 멈춤
        self.assertEqual((len(self.rows), r["reopened"], self.rows[0]["ended_at"]), (1, 1, None))
        # 병합 간격보다 길게 쉬었다 멈추면 새 건
        self.rows.clear()
        self.run_at(m, {"M1": [(200, 1), (90, 0), (70, 1), (40, 0)]}, {"M1": False})
        self.assertEqual(len(self.rows), 2)

    def test_5_rerun_no_duplicate(self):
        """5: 같은 구간을 두 번 실행해도 중복 행 없음"""
        m = self.model()
        bits = {"M1": [(300, 1), (200, 0), (150, 1), (100, 0), (80, 1)]}
        self.run_at(m, bits, {"M1": True})
        n = len(self.rows)
        r = self.run_at(m, bits, {"M1": True})
        self.assertEqual((n, len(self.rows), r["inserted"], r["ended"]), (2, 2, 0, 0))

    def test_6_and_or(self):
        """6: AND / OR 결합 — 자동운전 OFF(M1) · 비상정지 ON(M2)"""
        sig = (("M1", "OFF"), ("M2", "ON"))
        bits = {"M1": [(200, 1), (60, 0)], "M2": [(200, 0), (30, 1)]}
        self.run_at(self.model(sig, "OR"), bits, {"M1": False, "M2": True})
        self.assertEqual(self.rows[0]["started_at"], datetime(2026, 12, 29, 11, 0))     # M1 이 먼저 → 11:00
        self.rows.clear()
        self.run_at(self.model(sig, "AND"), bits, {"M1": False, "M2": True})
        self.assertEqual(self.rows[0]["started_at"], datetime(2026, 12, 29, 11, 30))    # 둘 다 → 11:30
        self.rows.clear()
        self.run_at(self.model(sig, "AND"), {"M1": [(200, 1), (60, 0)], "M2": [(200, 0)]}, {"M1": False, "M2": False})
        self.assertEqual(len(self.rows), 0)

    def test_7_nodata(self):
        """7: 지금 신호 값을 못 읽으면(수집 끊김) 기록하지 않고 '판정 불가', 열린 건도 끝내지 않음"""
        m = self.model()
        self.run_at(m, {"M1": [(200, 1), (30, 0)]}, {"M1": False})
        r = self.run_at(m, {"M1": [(200, 1), (30, 0), (5, 1)]}, {"M1": None}, now=datetime(2026, 12, 29, 12, 30))
        self.assertEqual(r["level"], "NODATA")
        self.assertIsNone(self.rows[0]["ended_at"])
        self.assertIn("판정 불가", self.results[-1]["detail"])
        self.assertEqual(self.results[-1]["level"], "NODATA")
        # 값을 한 번도 모르는 신호는 비가동으로 치지 않는다
        self.rows.clear()
        self.run_at(self.model((("M1", "OFF"), ("M3", "OFF")), "OR"), {"M1": [(200, 1)]}, {"M1": True, "M3": False})
        self.assertEqual(len(self.rows), 0)   # M3 은 지금 막 OFF 를 읽음 — 시작 시각을 모르므로 0분

    def test_8_plan_candidate(self):
        """8: 계획 정지 시간대(월 11:00~12:00)에 시작한 건은 후보 표시"""
        plans = [{"days": [1], "from": "11:00", "to": "12:00"}]       # 12-29 = 화요일
        self.run_at(self.model(plans=plans), {"M1": [(200, 1), (40, 0)]}, {"M1": False})
        self.assertEqual(self.rows[0]["plan"], "Y")
        self.rows.clear()
        self.run_at(self.model(plans=[{"days": [0], "from": "11:00", "to": "12:00"}]), {"M1": [(200, 1), (40, 0)]}, {"M1": False})
        self.assertEqual(self.rows[0]["plan"], "N")

    def test_old_episode_ignored(self):
        """모델 등록 전·24시간 전에 끝난 비가동은 기록하지 않는다(진행 중인 건은 시작이 더 앞이어도 기록)"""
        m = dict(self.model(), createdAt="2026-12-29 11:00:00")
        self.run_at(m, {"M1": [(300, 1), (240, 0), (200, 1), (100, 0)]}, {"M1": False})
        self.assertEqual([r["started_at"] for r in self.rows], [datetime(2026, 12, 29, 10, 20)])

    def test_segments(self):
        b = 1000.0
        segs = dc.dt_segments({"M1": [(0, 1), (b + 60, 0), (b + 120, 1)]}, [{"address": "M1", "when": "OFF"}], "OR", b, b + 600)
        self.assertEqual(segs, [(b, b + 60, False), (b + 60, b + 120, True), (b + 120, b + 600, False)])

    def test_sql_only_new_table(self):
        """14: 비가동 기록이 쓰는 SQL 은 새 표(bot_prc_downtime)뿐 — 기존 비가동·알람·경도·패턴 표에 쓰지 않는다"""
        import inspect
        for f in (self.saved["insert_downtime"], self.saved["set_downtime_end"]):
            src = inspect.getsource(f)
            self.assertIn("bot_prc_downtime", src)
            for bad in ("bot_prc_alarm", "bot_prc_spc", "bot_mst_pattern", "bot_prc_work"):
                self.assertNotIn(bad, src)

    def test_unknown_start(self):
        """읽은 범위(7일) 처음부터 비가동이면 시작 시각을 모른다 — 기록 안 함, 이미 기록된 건이면 그 건에 잇는다"""
        m = dict(self.model(), createdAt="2026-12-20 00:00:00")
        bits = {"M1": [(dr.BIT_LOOKBACK_D * 1440 + 60, 0)]}       # 7일 전보다 먼저 꺼짐 → 지금까지 OFF
        r = self.run_at(m, bits, {"M1": False})
        self.assertEqual((len(self.rows), r["unknownStart"]), (0, 1))
        self.assertIn("시작 시각을 몰라", self.results[-1]["detail"])
        # 8일 전에 시작해 이미 기록된 건 → 새 행 없이 그 건으로 이어짐, 복귀하면 종료 시각
        self.rows.append({"dt_id": 77, "model_id": 9, "target_id": "BATCH-01-BCF", "started_at": datetime(2026, 12, 21, 11, 0),
                          "ended_at": None, "status": "CONFIRMED", "plan": "N", "signals": [], "cause_code": "MECH"})
        r = self.run_at(m, {"M1": [(dr.BIT_LOOKBACK_D * 1440 + 60, 0), (20, 1)]}, {"M1": True})
        self.assertEqual((len(self.rows), r["inserted"], r["ended"]), (1, 0, 1))
        self.assertEqual(self.rows[0]["ended_at"], datetime(2026, 12, 29, 11, 40))
        self.assertEqual((self.rows[0]["status"], self.rows[0]["cause_code"]), ("CONFIRMED", "MECH"))   # 13: 사람 입력은 그대로


class DowntimeInputTest(unittest.TestCase):
    """12-29 파트 5 4단계 — 사람 입력 검증 (요청서 7장 시험 9~13 · 18)"""
    CAUSES = {"MECH", "ELEC", "ETC"}

    def chk(self, cur_status="AUTO", **body):
        return ds.check_downtime_input(body, {"status": cur_status}, self.CAUSES)

    def fields(self, cur_status="AUTO", **body):
        try:
            self.chk(cur_status, **body)
        except ds.DetError as e:
            return e.fields
        return {}

    def test_confirm(self):
        """9·11: 확인 → 확인됨. 원인 분류·조치 결과가 비면 확인되지 않는다"""
        out = self.chk(action="CONFIRM", causeCode="MECH", resultCode="solved", actionText=" 벨트 교체 ")
        self.assertEqual(out, {"status": "CONFIRMED", "cause_code": "MECH", "action_text": "벨트 교체", "result_code": "SOLVED"})
        f = self.fields(action="CONFIRM")
        self.assertEqual(set(f), {"causeCode", "resultCode"})
        self.assertIn("causeCode", self.fields(action="CONFIRM", causeCode="NOPE", resultCode="SOLVED"))
        self.assertIn("resultCode", self.fields(action="CONFIRM", causeCode="MECH", resultCode="MAYBE"))
        self.assertIn("actionText", self.fields(action="CONFIRM", causeCode="MECH", resultCode="SOLVED", actionText="가" * 2001))

    def test_planned_not_dt(self):
        """10: 계획 정지 / 비가동 아님 — 원인 없이도 된다"""
        self.assertEqual(self.chk(action="PLANNED")["status"], "PLANNED")
        self.assertEqual(self.chk(action="NOT_DT", actionText="센서 오감지")["status"], "NOT_DT")
        self.assertIn("action", self.fields(action="DELETE"))

    def test_edit(self):
        """12: 확인된 건 수정은 상태 유지(확인됨이면 필수 칸 그대로 검사), 자동 감지 건은 수정 대신 확인부터"""
        self.assertEqual(self.chk("CONFIRMED", action="EDIT", causeCode="ELEC", resultCode="UNSOLVED")["status"], "CONFIRMED")
        self.assertIn("causeCode", self.fields("CONFIRMED", action="EDIT", resultCode="UNSOLVED"))
        self.assertIn("action", self.fields("AUTO", action="EDIT", causeCode="MECH", resultCode="SOLVED"))
        self.assertEqual(self.chk("PLANNED", action="EDIT", actionText="정기 점검")["status"], "PLANNED")

    def test_injection_bound(self):
        """18: 조회·입력 값은 SQL 문에 붙지 않고 바인딩으로만 넘어간다"""
        seen = []
        saved = ds._q
        ds._q = lambda sql, params=None: seen.append((sql, params)) or []
        try:
            bad = "X'; DROP TABLE bot_prc_downtime; --"
            ds.downtime_list("2026-12-28 00:00:00", "2026-12-29 00:00:00", bad, None, "Y")
            with self.assertRaises(ds.DetError):
                ds.downtime_detail(bad)
            with self.assertRaises(ds.DetError):
                ds.downtime_list(None, None, None, bad, None)       # 상태는 정해진 값만
        finally:
            ds._q = saved
        sql, prm = next((s, p) for s, p in seen if "bot_prc_downtime d" in s)
        self.assertNotIn("DROP", sql)
        self.assertEqual(prm["p"], bad)
        self.assertIn("d.status = 'AUTO'", sql)

    def test_list_order(self):
        """목록: 미입력(끝났는데 자동 감지) → 진행 중 → 입력된 건, 같은 묶음 안은 최근 시작 먼저"""
        D = datetime
        base = {"model_id": 1, "target_id": "P", "fac_code": None, "signal_json": "[]", "plan_cand_yn": "N", "cause_code": None,
                "action_text": None, "result_code": None, "input_by": None, "confirmed_at": None, "model_name": "m", "plc_name": "p"}
        rows = [dict(base, dt_id=1, started_at=D(2026, 12, 29, 9), ended_at=D(2026, 12, 29, 9, 30), status="CONFIRMED"),
                dict(base, dt_id=2, started_at=D(2026, 12, 29, 8), ended_at=None, status="AUTO"),
                dict(base, dt_id=3, started_at=D(2026, 12, 28, 8), ended_at=D(2026, 12, 28, 9), status="AUTO"),
                dict(base, dt_id=4, started_at=D(2026, 12, 27, 8), ended_at=D(2026, 12, 27, 9), status="AUTO")]
        saved = ds._q
        ds._q = lambda sql, params=None: rows if "bot_prc_downtime d" in sql else []
        try:
            out = ds.downtime_list("2026-12-20 00:00:00", "2026-12-29 12:00:00")
        finally:
            ds._q = saved
        self.assertEqual([x["dtId"] for x in out["items"]], [3, 4, 2, 1])
        self.assertEqual((out["unentered"], out["items"][0]["minutes"], out["items"][2]["ongoing"]), (2, 60, True))
