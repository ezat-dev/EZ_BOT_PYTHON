"""
테스트 실행 이력(후속 F1) 단위 시험 — DB 없이
  python -m unittest app.core.test_ai_test_runs
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.core import ai_model_store as st  # noqa: E402
from app.core import ai_test_runs as runs  # noqa: E402

M = {"targetId": "T1", "features": ["DEV_MEAN", "DEV_STD"], "horizonDays": 1, "params": {"max_iter": 100},
     "thresholds": [], "modelId": None, "algoType": "BOOSTING"}
VIEW = {"kind": "EVENT", "trained": True, "evalNote": "학습 269시간", "elapsedMs": 120,
        "valid": {"table": [{"th": 5.0}]}, "usage": {"features": []}}


class SaveTest(unittest.TestCase):
    def _tx(self, calls, rid=9):
        conn = mock.MagicMock()
        tx = mock.MagicMock()
        tx.__enter__.return_value = conn
        res = mock.MagicMock(lastrowid=rid)

        def ex(c, sql, p=None):
            calls.append((sql, p))
            return res
        return tx, ex

    def test_insert_and_keep_latest(self):
        calls = []
        tx, ex = self._tx(calls)
        with mock.patch.object(st, "_tx", return_value=tx), mock.patch.object(st, "_exec", side_effect=ex):
            self.assertEqual(runs.save_run(M, VIEW, "kim", "5"), 9)
        ins, dele = calls
        self.assertIn("INSERT INTO ez_bot_mes.bot_ai_model_test_run", ins[0])
        self.assertEqual((ins[1]["t"], ins[1]["k"], ins[1]["mid"], ins[1]["tr"], ins[1]["u"]), ("T1", "EVENT", 5, "Y", "kim"))
        self.assertEqual(json.loads(ins[1]["s"])["features"], ["DEV_MEAN", "DEV_STD"])
        self.assertNotIn("thresholds", json.loads(ins[1]["s"]))
        self.assertEqual(json.loads(ins[1]["r"])["valid"]["table"], [{"th": 5.0}])
        self.assertIn("DELETE FROM ez_bot_mes.bot_ai_model_test_run", dele[0])
        self.assertEqual(dele[1]["keep"], runs.KEEP)
        for sql, _p in calls:                                   # 다른 표는 건드리지 않음
            self.assertNotIn("bot_ai_model_version", sql)
            self.assertNotIn("bot_det_alert", sql)

    def test_failure_returns_none(self):
        with mock.patch.object(st, "_tx", side_effect=RuntimeError("db down")):
            self.assertIsNone(runs.save_run(M, VIEW, "kim"))


class ReadTest(unittest.TestCase):
    ROW = {"run_id": 3, "model_id": None, "trained_yn": "N", "eval_note": "학습 기록 부족", "elapsed_ms": 50,
           "created_by": "kim", "created_at": None,
           "settings_json": json.dumps({"features": ["DEV_MEAN"], "horizonDays": 7}),
           "result_json": json.dumps({"kind": "EVENT", "trained": False, "reason": "학습 기록 부족"})}

    def test_list_and_detail(self):
        with mock.patch.object(st, "_q", return_value=[self.ROW]):
            items = runs.list_runs("T1", "event")["items"]
            self.assertEqual((items[0]["runId"], items[0]["trained"], items[0]["features"], items[0]["horizonDays"]),
                             (3, False, ["DEV_MEAN"], 7))
            d = runs.get_run(3)
        self.assertEqual((d["runId"], d["runBy"], d["reason"]), (3, "kim", "학습 기록 부족"))
        self.assertEqual(runs.list_runs("", "EVENT")["items"], [])

    def test_missing(self):
        with mock.patch.object(st, "_q", return_value=[]):
            with self.assertRaises(st.AiModelError) as e:
                runs.get_run(99)
        self.assertEqual(e.exception.status, 404)
        with mock.patch.object(st, "_q", side_effect=RuntimeError("no table")):
            self.assertTrue(runs.list_runs("T1", "EVENT")["noTable"])


if __name__ == "__main__":
    unittest.main()
