"""
지표 정의 관리(후속 F4) 단위 시험 — DB 없이(검증·바뀐 칸 계산)
  python -m unittest app.core.test_ai_feature_def
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.core import ai_feature_def as fd  # noqa: E402
from app.core import ai_model_store as st  # noqa: E402

CUR = {"DEV_MEAN": {"code": "DEV_MEAN", "name": "편차 평균", "description": "설명", "recommendYn": "Y", "sortNo": 1},
       "B_MEAN": {"code": "B_MEAN", "name": "배치 평균", "description": "", "recommendYn": "N", "sortNo": 50}}


class CleanTest(unittest.TestCase):
    def test_only_changed_fields(self):
        out, err = fd.clean_items([{"code": "dev_mean", "name": "편차 평균", "recommendYn": "N"},
                                   {"code": "B_MEAN", "sortNo": "50"}], CUR)
        self.assertEqual(err, {})
        self.assertEqual(out, [{"code": "DEV_MEAN", "diff": {"recommend_yn": ("Y", "N")}}])

    def test_errors(self):
        _o, err = fd.clean_items([{"code": "DEV_MEAN", "name": " "}, {"code": "B_MEAN", "sortNo": "10000"},
                                  {"code": "NOPE"}, {"code": "DEV_MEAN", "recommendYn": "X"}], CUR)
        self.assertIn("DEV_MEAN.name", err)
        self.assertIn("B_MEAN.sortNo", err)
        self.assertIn("NOPE.code", err)
        self.assertEqual(fd.clean_items([], CUR)[1], {"items": "저장할 지표가 없습니다."})
        _o, err = fd.clean_items([{"code": "DEV_MEAN", "description": "가" * 301}], CUR)
        self.assertIn("DEV_MEAN.description", err)

    def test_kind_and_view(self):
        v = fd._row_view({"feature_code": "B_MEAN", "feature_name": "배치 평균", "source_type": "BATCH",
                          "collected_yn": "Y", "recommend_yn": "Y", "sort_no": 3, "agg_window": "BATCH", "agg_method": "MEAN"})
        self.assertEqual((v["kind"], v["kindName"], v["aggText"], v["recommendYn"]), ("VALUE", "값 예측", "배치 · 평균", "Y"))
        self.assertEqual(fd._row_view({"feature_code": "X", "feature_name": "x", "source_type": "WORD"})["kind"], "EVENT")


class SaveTest(unittest.TestCase):
    ROWS = [{"feature_code": "DEV_MEAN", "feature_name": "편차 평균", "description": "설명", "collected_yn": "Y",
             "recommend_yn": "Y", "sort_no": 1, "source_type": "WORD", "agg_method": "MEAN", "agg_window": "1H"}]

    def test_no_change_no_write(self):
        with mock.patch.object(fd, "_rows", return_value=self.ROWS), \
                mock.patch.object(st, "_tx", side_effect=AssertionError("쓰기 금지")):
            self.assertEqual(fd.save([{"code": "DEV_MEAN", "name": "편차 평균"}], "u"), {"changed": 0, "fields": 0})

    def test_writes_update_and_audit(self):
        calls = []
        conn = mock.MagicMock()
        tx = mock.MagicMock()
        tx.__enter__.return_value = conn
        with mock.patch.object(fd, "_rows", return_value=self.ROWS), mock.patch.object(st, "_q", return_value=[]), \
                mock.patch.object(st, "_tx", return_value=tx), \
                mock.patch.object(st, "_exec", side_effect=lambda c, sql, p=None: calls.append((sql, p))):
            out = fd.save([{"code": "DEV_MEAN", "name": "편차 평균(수정)", "recommendYn": "N"}], "kim")
        self.assertEqual(out, {"changed": 1, "fields": 2})
        self.assertIn("UPDATE ez_bot_mes.bot_ai_feature_master SET", calls[0][0])
        self.assertEqual(calls[0][1]["code"], "DEV_MEAN")
        audit = [p for s, p in calls if "bot_ai_feature_audit" in s]
        self.assertEqual({(a["f"], a["b"], a["a"], a["u"]) for a in audit},
                         {("feature_name", "편차 평균", "편차 평균(수정)", "kim"), ("recommend_yn", "Y", "N", "kim")})

    def test_missing_audit_table_refuses(self):
        def q(sql, params=None):
            raise RuntimeError("no table")
        with mock.patch.object(fd, "_rows", return_value=self.ROWS), mock.patch.object(st, "_q", side_effect=q), \
                mock.patch.object(st, "_tx", side_effect=AssertionError("쓰기 금지")):
            with self.assertRaises(st.AiModelError) as e:
                fd.save([{"code": "DEV_MEAN", "recommendYn": "N"}], "u")
        self.assertEqual(e.exception.status, 409)
        self.assertNotIn("SELECT", e.exception.message)

    def test_validation_error(self):
        with mock.patch.object(fd, "_rows", return_value=self.ROWS):
            with self.assertRaises(st.AiModelError) as e:
                fd.save([{"code": "DEV_MEAN", "name": ""}], "u")
        self.assertIn("DEV_MEAN.name", e.exception.fields)


if __name__ == "__main__":
    unittest.main()
