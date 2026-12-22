"""예시 MES 표 이름 규칙 (2026-12-22) — python -m unittest app.core.test_mes_tables"""
import unittest

from app.core import mes_tables as mt


class MesTablesTest(unittest.TestCase):
    def test_name(self):
        self.assertEqual(mt.name("ez_bot_mesh", "tb_pattern"), "mesh_mst_pattern")
        self.assertEqual(mt.name("ez_bot_batch", "tb_hardness_inspect"), "batch_prc_hardness")
        self.assertEqual(mt.name("ez_bot_cm", "tb_collect_tag"), "comm_adm_collect_tag")
        self.assertEqual(mt.name("ez_bot_cm", "vw_bot_hardness"), "comm_vw_hardness")
        self.assertEqual(mt.name("ez_bot_mesh", "mesh_mst_pattern"), "mesh_mst_pattern")
        with self.assertRaises(ValueError):
            mt.name("ez_bot_mes", "tb_pattern")

    def test_old_name_roundtrip(self):
        for s in mt.PREFIX:
            for o in list(mt.SUFFIX) + list(mt.VIEW_SUFFIX):
                self.assertEqual(mt.old_name(s, mt.name(s, o)), o)

    def test_translate(self):
        sql = ("SELECT * FROM tb_alarm_log a JOIN tb_alarm_master m ON 1 "
               "WHERE table_name = 'tb_temp_log' AND x IN (SELECT 1 FROM `ez_bot_mesh`.`tb_receipt`) -- tb_work_order_bak_20261208")
        out = mt.translate("ez_bot_mesh", sql)
        self.assertIn("mesh_prc_alarm_log a", out)
        self.assertIn("mesh_mst_alarm m", out)
        self.assertIn("'mesh_prc_temp_log'", out)
        self.assertIn("`mesh_prc_receipt`", out)
        self.assertIn("tb_work_order_bak_20261208", out)   # 백업 표는 그대로

    def test_backup(self):
        self.assertTrue(mt.is_backup("tb_pattern_bak_20261208"))
        self.assertFalse(mt.is_backup("mesh_mst_pattern"))


if __name__ == "__main__":
    unittest.main()
