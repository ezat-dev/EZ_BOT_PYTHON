import unittest
from datetime import datetime

from app.core.db_query import format_temp_for_chart


class TempChartTest(unittest.TestCase):
    """2026-12-08 챗봇 온도추이는 현재값만 — 설정값 칸은 선으로 그리지 않는다"""
    def test_setpoint_columns_dropped(self):
        comments = {"temp_val_001": {"col_comment": "소입1존 현재값", "col_unit": "℃", "scale_factor": 1},
                    "temp_val_002": {"col_comment": "소입1존 설정값", "col_unit": "℃", "scale_factor": 1},
                    "temp_val_003": {"col_comment": "CP SP", "col_unit": "%C", "scale_factor": 1},
                    "temp_val_004": {"col_comment": "C3H8 유량", "col_unit": "L", "scale_factor": 1}}
        rows = [{"measured_dt": datetime(2026, 12, 8, 10, 0), "id": 1, "temp_val_001": 845, "temp_val_002": 845,
                 "temp_val_003": 0.4, "temp_val_004": 3}]
        out = format_temp_for_chart(rows, comments)
        self.assertEqual([s["name"] for s in out["series"]], ["소입1존 현재값", "C3H8 유량"])


if __name__ == "__main__":
    unittest.main()
