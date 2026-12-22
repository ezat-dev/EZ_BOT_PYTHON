"""패턴알람 기준 변경 (alarm_test.range_save, 2026-12-08) — 실제 DB 없이 가짜 query/execute + base_data 대역"""
import unittest
from unittest import mock

from app.core import alarm_test as at


def fake_query(scale=None, with_map=True):
    scale = scale or {}

    def q(sql, params=None):
        s = " ".join(sql.split())
        if "FROM ez_bot_mes.bot_prc_work" in s:
            return [{"lot_no": "L1", "prod_code": "P1", "ptrn_code": "PT-1", "prod_name": "볼트", "work_strt": None}]
        if "information_schema.columns" in s:
            return [{"n": 1}]
        if "FROM ez_bot_mes.bot_mst_pattern_range" in s:
            return [{"item": "침탄", "category": "TEMP", "temp_col": "temp_val_001", "lo_col": "ptrn_val_012",
                     "hi_col": "ptrn_val_013", "sort_order": 1, "use_yn": "Y", "point_code": "CARB"},
                    {"item": "CP", "category": "CP", "temp_col": "temp_val_005", "lo_col": "ptrn_val_016",
                     "hi_col": None, "sort_order": 2, "use_yn": "Y", "point_code": None}]
        if "FROM ez_bot_mes.bot_mst_pattern WHERE" in s:
            return [{"ptrn_code": "PT-1", "ptrn_val_012": "920.0", "ptrn_val_013": "940.0", "ptrn_val_016": "0.8"}]
        if "FROM ez_bot_mes.bot_mst_pattern_comment" in s:
            return [{"col_name": k, "scale_factor": v, "col_comment": k, "col_unit": "℃"} for k, v in scale.items()]
        if "FROM ez_bot_mes.bot_prc_temp_comment" in s:
            return [{"col_name": "temp_val_001", "col_comment": "침탄", "col_unit": "℃", "scale_factor": 1}]
        if "FROM ez_bot_mes.bot_adm_mapping" in s:
            if not with_map:
                return []
            return [{"src_db": "ez_bot_batch", "src_table": "batch_mst_pattern", "src_column": "ptrn_cd", "tgt_column": "ptrn_code"},
                    {"src_db": "ez_bot_batch", "src_table": "batch_mst_pattern", "src_column": "carb_temp_lo", "tgt_column": "ptrn_val_012"},
                    {"src_db": "ez_bot_batch", "src_table": "batch_mst_pattern", "src_column": "carb_temp_hi", "tgt_column": "ptrn_val_013"}]
        raise AssertionError(s)
    return q


class RangeSaveTest(unittest.TestCase):
    def setUp(self):
        self.ex = mock.Mock(return_value=1)
        self.cols = mock.patch("app.core.base_data.get_columns",
                               return_value=[{"name": "ptrn_cd", "pk": True}, {"name": "carb_temp_lo", "pk": False}])
        self.upd = mock.patch("app.core.base_data.update_row", return_value={"affected": 1})
        self.m_cols = self.cols.start()
        self.m_upd = self.upd.start()

    def tearDown(self):
        mock.patch.stopall()

    def test_writes_source_and_bot(self):
        r = at.range_save("BATCH-01", "침탄", "910", 945, "tester", query=fake_query(), execute=self.ex)
        self.assertEqual((r["lo"], r["hi"], r["ptrnCode"]), (910.0, 945.0, "PT-1"))
        self.assertEqual(r["before"], {"lo": 920.0, "hi": 940.0})
        self.assertEqual(r["source"], "ez_bot_batch.batch_mst_pattern")
        self.m_upd.assert_called_once_with("ez_bot_batch", "batch_mst_pattern", {"ptrn_cd": "PT-1"},
                                           {"carb_temp_lo": "910", "carb_temp_hi": "945"}, "tester")
        sql, params = self.ex.call_args[0]
        self.assertIn("UPDATE ez_bot_mes.bot_mst_pattern SET ptrn_val_012 = :ptrn_val_012, ptrn_val_013 = :ptrn_val_013", sql)
        self.assertEqual((params["ptrn_val_012"], params["ptrn_val_013"], params["p"]), ("910", "945", "PT-1"))

    def test_only_one_side_keeps_other(self):
        r = at.range_save("BATCH-01", "침탄", None, "950", query=fake_query(), execute=self.ex)
        self.assertEqual((r["lo"], r["hi"]), (920.0, 950.0))
        self.assertEqual(self.ex.call_args[0][1]["ptrn_val_013"], "950")
        self.assertNotIn("ptrn_val_012", self.ex.call_args[0][1])

    def test_scale_is_divided_back(self):
        r = at.range_save("BATCH-01", "침탄", 91, 94, query=fake_query({"ptrn_val_012": 0.1, "ptrn_val_013": 0.1}),
                          execute=self.ex)
        self.assertEqual((r["lo"], r["hi"]), (91.0, 94.0))
        self.assertEqual(self.ex.call_args[0][1]["ptrn_val_012"], "910")

    def test_lo_above_hi_rejected(self):
        with self.assertRaises(ValueError):
            at.range_save("BATCH-01", "침탄", 950, 940, query=fake_query(), execute=self.ex)
        self.ex.assert_not_called()
        self.m_upd.assert_not_called()

    def test_missing_column_side_rejected(self):
        with self.assertRaises(ValueError):
            at.range_save("BATCH-01", "CP", None, 0.9, query=fake_query(), execute=self.ex)

    def test_bad_number_and_unknown_item(self):
        with self.assertRaises(ValueError):
            at.range_save("BATCH-01", "침탄", "abc", 940, query=fake_query(), execute=self.ex)
        with self.assertRaises(ValueError):
            at.range_save("BATCH-01", "없는항목", 1, 2, query=fake_query(), execute=self.ex)

    def test_no_mapping_updates_bot_only(self):
        r = at.range_save("BATCH-01", "침탄", 900, 960, query=fake_query(with_map=False), execute=self.ex)
        self.assertIsNone(r["source"])
        self.m_upd.assert_not_called()
        self.ex.assert_called_once()

    def test_composite_pk_refused(self):
        self.m_cols.return_value = [{"name": "ptrn_cd", "pk": True}, {"name": "rev", "pk": True}]
        with self.assertRaises(ValueError):
            at.range_save("BATCH-01", "침탄", 900, 960, query=fake_query(), execute=self.ex)
        self.ex.assert_not_called()


if __name__ == "__main__":
    unittest.main()
