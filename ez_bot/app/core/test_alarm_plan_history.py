import unittest
from datetime import datetime

from app.core import alarm_plan_history as h

T1 = datetime(2026, 12, 8, 9, 0)
T2 = datetime(2026, 12, 8, 9, 2)
NAMES = {("P1", "M601"): "장입카 정위치 미도달"}
PRIOS = {("P1", "M602"): "CRITICAL"}


class HistoryRowTest(unittest.TestCase):
    def test_off_run_becomes_cleared_alarm(self):
        r = h.history_row("BATCH-01", {"id": 7, "plc_code": "P1", "device": "m601", "on_at": T1, "off_at": T2,
                                       "status": "OFF"}, NAMES, PRIOS)
        self.assertEqual(r["alarm_code"], h.CODE_BASE + 7)
        self.assertEqual((r["alarm_cd"], r["alarm_nm"], r["alarm_type"]), ("M601", "장입카 정위치 미도달", "일반"))
        self.assertEqual((r["status"], r["alarm_dt"], r["clear_dt"]), ("N", T1, T2))

    def test_on_run_is_open_and_name_falls_back_to_address(self):
        r = h.history_row("BATCH-01", {"id": 8, "plc_code": "P1", "device": "M602", "on_at": T1, "off_at": None,
                                       "status": "ON"}, NAMES, PRIOS)
        self.assertEqual((r["status"], r["clear_dt"], r["alarm_nm"], r["alarm_type"]), ("Y", None, "M602", "긴급"))

    def test_planned_or_skipped_runs_are_not_history(self):
        for st in ("PLANNED", "SKIPPED", "ERROR"):
            self.assertIsNone(h.history_row("F", {"id": 1, "plc_code": "P1", "device": "M601", "on_at": T1,
                                                  "status": st}, {}, {}))

    def test_changed_rows_only_writes_new_or_different(self):
        a = h.history_row("F", {"id": 1, "plc_code": "P1", "device": "M601", "on_at": T1, "off_at": T2, "status": "OFF"}, NAMES, {})
        b = h.history_row("F", {"id": 2, "plc_code": "P1", "device": "M601", "on_at": T1, "off_at": T2, "status": "OFF"}, NAMES, {})
        c = h.history_row("F", {"id": 3, "plc_code": "P1", "device": "M601", "on_at": T1, "status": "ON"}, NAMES, {})
        existing = {a["alarm_code"]: {k: a[k] for k in ("status", "clear_dt", "alarm_nm", "alarm_type")},
                    b["alarm_code"]: {"status": "Y", "clear_dt": None, "alarm_nm": a["alarm_nm"], "alarm_type": "일반"}}
        self.assertEqual([r["alarm_code"] for r in h.changed_rows([a, b, c], existing)], [b["alarm_code"], c["alarm_code"]])


if __name__ == "__main__":
    unittest.main()
