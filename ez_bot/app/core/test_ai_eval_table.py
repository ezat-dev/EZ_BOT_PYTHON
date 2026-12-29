"""
기준 확률별 시험 결과 표(6단계 B) 단위 시험 — DB·파일 없이 코드 안의 값으로만.
  python -m unittest app.core.test_ai_eval_table
"""
import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.core import ai_eval_table as evt  # noqa: E402
from app.core import ai_model_store as st  # noqa: E402
from app.core import ai_model_train as tr  # noqa: E402
from app.core import test_ai_feature_usage as tfu  # noqa: E402  (시험 데이터 재사용 — 클래스를 직접 가져오면 그 시험이 두 번 돈다)

T0 = datetime(2026, 12, 1)
H = timedelta(hours=1)


def hrs(ps):
    return [(T0 + H * i, p) for i, p in enumerate(ps)]


class CandidateTest(unittest.TestCase):
    def test_rare_model_gets_alerting_rows(self):
        """B12 — 확률이 전체적으로 1~2%대여도 상위 지점 후보로 알림이 나는 행이 생긴다(고정 5% 이상은 빠짐)"""
        ps = [1.0 + (i % 100) / 100.0 for i in range(1000)]        # 1.00 ~ 1.99
        c = evt.candidates(ps)
        self.assertTrue(c)
        self.assertTrue(all(x <= max(ps) for x in c))
        self.assertNotIn(5.0, c)
        self.assertTrue(all(sum(1 for p in ps if p >= x) >= 1 for x in c))
        self.assertEqual(c, sorted(set(c)))

    def test_max_rows_and_fixed(self):
        ps = [i / 10.0 for i in range(1000)]                          # 0 ~ 99.9
        c = evt.candidates(ps)
        self.assertLessEqual(len(c), evt.MAX_ROWS)
        for x in (5.0, 10.0, 20.0, 30.0, 50.0):
            self.assertIn(x, c)
        self.assertEqual(evt.candidates([]), [])
        self.assertEqual(evt.candidates([0.0, 0.0]), [])             # 0% 기준은 만들지 않는다


class StatsTest(unittest.TestCase):
    def test_consecutive_alert_and_event_count_once(self):
        """B13 — 이어진 알림 시간은 1건, 문제 기록 시작은 호출 쪽 묶음(alarm_starts) 그대로 1건"""
        rows = hrs([0, 50, 50, 50, 0, 0, 0, 0, 0, 0])               # 1~3시 알림(1건)
        starts = [T0 + H * 5]                                         # 5시 시작
        s = evt.stats_at(rows, starts, starts, 24, 50)
        self.assertEqual((s["alerts"], s["fa"], s["missed"], s["events"]), (1, 0, 0, 1))
        self.assertEqual(s["leadH"], 4.0)                             # 5시 − 첫 알림 1시

    def test_false_alarm_and_missed(self):
        rows = hrs([60] + [0] * 9 + [60] + [0] * 39)                   # 0시, 10시 알림(각 1건)
        starts = [T0 + H * 12, T0 + H * 45]                           # 12시(10시 알림이 잡음), 45시(놓침)
        s = evt.stats_at(rows, starts, starts, 3, 50)                 # 예측 기간 3시간
        self.assertEqual(s["alerts"], 2)
        self.assertEqual(s["fa"], 1)                                  # 0시 알림 뒤 1~4시에 시작 없음
        self.assertEqual(s["missed"], 1)
        self.assertEqual(s["leadH"], 2.0)
        self.assertEqual(s["alertsPw"], round(2 / (50 / 168), 1))

    def test_alert_window_matches_label_window(self):
        """알림 시간 h 는 [h+1, h+1+예측 기간) 안의 시작을 맞힌다 — 정답(add_start_labels)과 같은 창"""
        rows = hrs([60, 0, 0, 0, 0])
        self.assertEqual(evt.stats_at(rows, [T0 + H * 2], [], 2, 50)["fa"], 0)   # 0시 알림 → [1시, 3시) 안
        self.assertEqual(evt.stats_at(rows, [T0 + H * 3], [], 2, 50)["fa"], 1)   # 3시는 창 밖
        self.assertEqual(evt.stats_at(rows, [T0], [], 2, 50)["fa"], 1)           # 같은 시간 시작은 앞으로의 일이 아님
        s = evt.stats_at(rows, [T0 + H * 2], [T0 + H * 2], 2, 50)                 # 놓침 창 [0시, 2시) — 0시 알림이 잡음
        self.assertEqual((s["missed"], s["leadH"]), (0, 2.0))

    def test_notes(self):
        rows = hrs([10, 20, 30])
        self.assertEqual(evt.event_table(rows, [], 24)["notes"], [evt.NOTE_NO_EVENTS])        # B10
        out = evt.event_table(rows, [T0 + H], 24)
        self.assertEqual(out["notes"], [evt.NOTE_FEW_EVENTS])                                 # B11
        self.assertEqual(out["eventStarts"], ["2026-12-01 01:00"])
        self.assertTrue(all(r["missed"] is not None for r in out["table"]))
        self.assertTrue(all(r["missed"] is None for r in evt.event_table(rows, [], 24)["table"]))
        many = [T0 + H * i for i in range(3)]
        self.assertEqual(evt.event_table(rows, many, 24)["notes"], [])
        self.assertEqual(evt.event_table([], many, 24)["table"], [])

    def test_events_only_inside_test_period(self):
        rows = hrs([10] * 5)
        out = evt.event_table(rows, [T0 - H, T0 + H * 2, T0 + H * 5], 24)
        self.assertEqual(out["events"], 1)                            # 시험 기간 [0시, 5시) 안의 시작만


class TrainTableTest(unittest.TestCase):
    """학습(train_rows)이 표를 함께 만든다 → 테스트 실행과 저장 학습이 같은 결과(B3·B4·B14)"""

    def test_train_rows_has_table(self):
        t = tfu.TrainRowsTest()
        rows, alarms = t._rows()
        res = tr.train_rows(t._model(), rows, alarms)
        v = res["valid"]
        self.assertEqual(v["kind"], "EVENT")
        self.assertEqual({"trainRows", "testRows", "testFrom", "testTo", "testDays", "events", "usedFeatures",
                          "selectedFeatures", "auc"}, set(v["summary"]))
        self.assertEqual(v["summary"]["testRows"], res["metrics"]["validRows"])
        self.assertEqual(v["summary"]["selectedFeatures"], 3)
        self.assertEqual(v["summary"]["auc"], res["metrics"]["auc"])
        self.assertGreater(v["summary"]["events"], 0)
        self.assertTrue(v["table"])
        self.assertLessEqual(len(v["table"]), evt.MAX_ROWS)
        self.assertEqual(set(v["table"][0]), {"th", "alerts", "alertsPw", "fa", "faPw", "missed", "events", "leadH"})
        # 같은 입력·같은 난수 고정값이면 같은 결과(B3)
        rows2, alarms2 = t._rows()
        self.assertEqual(tr.train_rows(t._model(), rows2, alarms2)["valid"], v)

    def test_empty_feature_in_test_period_named(self):
        t = tfu.TrainRowsTest()
        rows, alarms = t._rows()
        res = tr.train_rows(t._model(), rows, alarms)
        frm = datetime.strptime(res["valid"]["summary"]["testFrom"], "%Y-%m-%d %H:%M")
        self.assertFalse(any("값 없음" in n for n in res["valid"]["notes"]))
        rows2, alarms2 = t._rows()
        for r in rows2:                                             # 시험 기간에 하루 한 시간씩 '편차 기울기' 값이 빠짐
            if r["hour"] >= frm + timedelta(hours=5) and r["hour"].hour == 3:
                r["DEV_SLOPE"] = None
        res2 = tr.train_rows(t._model(), rows2, alarms2)
        notes = [n for n in res2["valid"]["notes"] if "값 없음" in n]
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0].startswith("편차 기울기: 시험 기간 "))


class RunTestTest(unittest.TestCase):
    """테스트 실행 — 저장 없이(쓰기 함수 호출 없음), 동시 1건, 제한 시간, 오류 문구"""

    def setUp(self):
        # ⚠️ 후속 F1: run_test 가 이력 표에 저장한다 — 단위 시험은 DB 에 쓰지 않도록 모든 시험에서 막는다
        from app.core import ai_test_runs as runs
        p = mock.patch.object(runs, "save_run", return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def _body(self, **kw):
        return {"algoType": "BOOSTING", "predKind": "EVENT", "targetId": "T1", **kw}

    def _clean(self):
        return {"algoType": "BOOSTING", "predKind": "EVENT", "targetId": "T1", "features": ["DEV_MEAN"],
                "thresholds": [], "trainScope": {}, "stateCond": "HOLD", "horizonDays": 1, "params": {}}

    def test_no_writes_and_view(self):
        t = tfu.TrainRowsTest()
        rows, alarms = t._rows()

        async def job(m, now):
            return tr.train_rows(t._model(), rows, alarms), None, T0, T0 + H

        from app.core import ai_test_runs as runs
        with mock.patch.object(tr, "_validate_test", mock.AsyncMock(return_value=self._clean())), \
                mock.patch("app.core.ai_pred_kinds.EventKind.train_job", side_effect=job), \
                mock.patch.object(runs, "save_run", return_value=77) as saved, \
                mock.patch.object(st, "_tx", side_effect=AssertionError("모델·버전 표 쓰기 금지")), \
                mock.patch.object(tr, "_save_version", side_effect=AssertionError("버전 저장 금지")):
            out = asyncio.run(tr.run_test(self._body(modelId=5), user="kim"))
        self.assertEqual(saved.call_count, 1)                          # 후속 F1: 테스트 이력 표에만 1건
        self.assertEqual(saved.call_args[0][2:], ("kim", 5))
        self.assertEqual((out["runId"], out["runBy"]), (77, "kim"))
        self.assertEqual(out["settings"]["features"], ["DEV_MEAN"])
        self.assertTrue(out["trained"])
        self.assertEqual(out["kind"], "EVENT")
        self.assertTrue(out["valid"]["table"])
        self.assertIn("features", out["usage"])
        self.assertNotIn("est", out)

    def test_no_eval_reason(self):
        """B9 — 학습 조건에 못 미치면 학습하지 않고 사유만"""
        async def job(m, now):
            return None, "문제 기록이 2건으로 최소 5건보다 적습니다.", T0, T0 + H
        with mock.patch.object(tr, "_validate_test", mock.AsyncMock(return_value=self._clean())), \
                mock.patch("app.core.ai_pred_kinds.EventKind.train_job", side_effect=job):
            out = asyncio.run(tr.run_test(self._body()))
        self.assertFalse(out["trained"])
        self.assertIn("최소 5건", out["reason"])

    def test_busy_timeout_and_error_text(self):
        async def slow(m, now):
            await asyncio.sleep(0.3)
            return None, "x", T0, T0

        async def boom(m, now):
            raise RuntimeError("C:/secret/path SELECT * FROM t 192.168.0.1")

        async def scenario():
            with mock.patch.object(tr, "_validate_test", mock.AsyncMock(return_value=self._clean())), \
                    mock.patch("app.core.ai_pred_kinds.EventKind.train_job", side_effect=slow), \
                    mock.patch.object(tr, "TEST_TIMEOUT_SEC", 0.05):
                first = asyncio.ensure_future(tr.run_test(self._body()))
                await asyncio.sleep(0.01)
                with self.assertRaises(st.AiModelError) as busy:              # B7 동시 실행
                    await tr.run_test(self._body())
                self.assertEqual(busy.exception.status, 409)
                self.assertIn("잠시 후 다시 시도하십시오", busy.exception.message)
                with self.assertRaises(st.AiModelError) as to:                 # B8 제한 시간
                    await first
                self.assertEqual(to.exception.status, 504)
                self.assertTrue(to.exception.message.startswith("확인할 수 없습니다"))
                self.assertTrue(tr._test_lock.locked())                        # 하던 계산이 끝나야 풀림
                await asyncio.sleep(0.4)
                self.assertFalse(tr._test_lock.locked())
            with mock.patch.object(tr, "_validate_test", mock.AsyncMock(return_value=self._clean())), \
                    mock.patch("app.core.ai_pred_kinds.EventKind.train_job", side_effect=boom):
                with self.assertRaises(st.AiModelError) as err:
                    await tr.run_test(self._body())
                self.assertEqual(err.exception.message, "확인할 수 없습니다.")
                self.assertFalse(tr._test_lock.locked())
        tr._test_lock = asyncio.Lock()
        asyncio.run(scenario())
        tr._test_lock = asyncio.Lock()

    def test_validate_ignores_name_and_thresholds(self):
        calls = []

        async def fake(b, mode, existing):
            calls.append(dict(b))
            if len(calls) == 1:
                raise st.AiModelError(400, "validation", "입력값을 확인하세요.",
                                      {"thresholds.OBSERVE.prob": "x", "alert.persist": "y"})
            return {**self._clean(), "thresholds": []}
        with mock.patch.object(st, "_validate", side_effect=fake):
            m = asyncio.run(tr._validate_test(self._body(modelName="")))
        self.assertIsNone(m["modelId"])
        self.assertEqual(calls[1]["thresholds"], {})

        async def bad(b, mode, existing):
            raise st.AiModelError(400, "validation", "입력값을 확인하세요.", {"features": "사용 지표를 1개 이상 선택하십시오."})
        with mock.patch.object(st, "_validate", side_effect=bad):
            with self.assertRaises(st.AiModelError) as e:
                asyncio.run(tr._validate_test(self._body()))
        self.assertIn("features", e.exception.fields)


if __name__ == "__main__":
    unittest.main()
