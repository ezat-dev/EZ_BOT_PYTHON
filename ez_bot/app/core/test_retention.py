import unittest
from datetime import datetime

from app.core import retention as rt


class RetentionTest(unittest.TestCase):
    def test_days_default_and_parse(self):
        self.assertEqual(rt.retention_days(query=lambda *a: []), 90)
        self.assertEqual(rt.retention_days(query=lambda *a: [{"config_value": "0"}]), 0)
        self.assertEqual(rt.retention_days(query=lambda *a: [{"config_value": "x"}]), 90)

    def test_zero_days_deletes_nothing(self):
        calls = []
        self.assertEqual(rt.run(0, execute=lambda *a: calls.append(a) or 0), {})
        self.assertEqual(calls, [])

    def test_batches_until_short(self):
        seq = iter([rt.BATCH, 5] + [0] * 20)
        calls = []
        out = rt.run(90, now=datetime(2026, 12, 3), execute=lambda sql, p: calls.append(sql) or next(seq))
        self.assertEqual(out["bot_prc_temp"], rt.BATCH + 5)
        self.assertTrue(all("LIMIT" in s for s in calls))
        # 알림은 끝난 것만
        self.assertTrue(any("bot_adm_notice" in s and "RESOLVED" in s for s in calls))
        # 기준정보는 지우지 않는다
        self.assertFalse(any("bot_mst_" in s for s in calls))


if __name__ == "__main__":
    unittest.main()
