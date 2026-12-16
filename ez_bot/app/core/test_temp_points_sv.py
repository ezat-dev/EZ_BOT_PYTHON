"""
temp_points 설정값(SV) 쓰기 · 쓰기 이력 · 설정값 허용 범위 입력 단위 테스트 (2026-12-07)
가짜 수집기(httpx.MockTransport) — 실제 수집기·PLC·DB 에는 닿지 않는다.
실행: python -m unittest app.core.test_temp_points_sv
"""
import asyncio
import os
import unittest
from unittest import mock

import httpx

from app.core import temp_points as tp

KEY = "test-key-not-real"
REAL_AS = httpx.AsyncClient
FACS = [{"facCode": "MESH-01", "facName": "메시벨트로", "unitId": 1, "unitName": "메시벨트로 1호기", "plcs": []},
        {"facCode": "BATCH-01", "facName": "배치로", "unitId": 2, "unitName": "배치로 1호기", "plcs": []}]


def run(coro):
    return asyncio.run(coro)


class FakeCollector:
    """/params/sv · /params/writes · /temp-points 흉내. simulated: dryRun 응답의 simulated 값"""

    def __init__(self, simulated=True, sv_status=200, write_body=None, dry_status=200, dry_body=None):
        self.simulated = simulated
        self.sv_status = sv_status
        self.write_body = write_body
        self.dry_status = dry_status
        self.dry_body = dry_body
        self.requests = []
        self.bodies = []

    def handler(self, request: httpx.Request):
        import json
        self.requests.append(request)
        if request.headers.get("Authorization") != f"Bearer {KEY}":
            return httpx.Response(401)
        path = request.url.path
        if path.endswith("/params/sv"):
            body = json.loads(request.content)
            self.bodies.append(body)
            if body.get("dryRun"):
                if self.dry_status != 200:
                    return httpx.Response(self.dry_status, json=self.dry_body or {"error": "거부"})
                return httpx.Response(200, json={
                    "ok": True, "pointId": body["pointId"], "code": "Q1", "name": "소입1존", "unitId": 1, "equipId": 3,
                    "simulated": self.simulated, "address": "R1171", "dataType": "INT16", "scale": 1.0, "before": 845.0,
                    "value": body["value"], "raw": body["value"], "unitLabel": "℃", "svMin": 735.0, "svMax": 955.0,
                    "dryRun": True})
            if self.write_body is not None:
                return httpx.Response(self.sv_status, json=self.write_body)
            return httpx.Response(200, json={
                "ok": True, "pointId": body["pointId"], "code": "Q1", "name": "소입1존", "equipId": 3, "simulated": self.simulated,
                "address": "R1171", "before": 845.0, "value": body["value"], "raw": body["value"], "readBack": body["value"],
                "result": "OK", "note": "썼습니다."})
        if path.endswith("/params/writes"):
            return httpx.Response(200, json={"count": 2, "writes": [
                {"logId": 2, "ts": "2026-12-07 17:15:20", "pointId": 18, "unitId": 2, "equipId": 7, "address": "D5502",
                 "oldValue": 1.05, "newValue": 0.95, "raw": 950.0, "readBack": 0.95, "result": "OK", "user": "api:chatbot/x"},
                {"logId": 1, "ts": "2026-12-07 17:15:19", "pointId": 1, "unitId": 1, "equipId": 3, "address": "R1171",
                 "oldValue": 845.0, "newValue": 850.0, "raw": 850.0, "readBack": 850.0, "result": "OK", "user": "api:chatbot/x"}]})
        if path.endswith("/temp-points"):
            return httpx.Response(200, json={"points": [
                {"pointId": 1, "unitId": 1, "kind": "TEMP", "code": "Q1", "name": "소입1존", "unitLabel": "℃"}]})
        return httpx.Response(404)

    def sv_posts(self, dry=None):
        return [b for b in self.bodies if dry is None or bool(b.get("dryRun")) == dry]


class SvBase(unittest.TestCase):
    real_env = None

    def setUp(self):
        self.fake = FakeCollector()
        env = {k: v for k, v in os.environ.items() if k != tp.SV_WRITE_REAL_ENV}
        if self.real_env is not None:
            env[tp.SV_WRITE_REAL_ENV] = self.real_env
        patches = [
            mock.patch.object(tp, "_settings", lambda: ("http://collector:8090", KEY)),
            mock.patch.object(tp.httpx, "AsyncClient",
                              lambda **kw: REAL_AS(transport=httpx.MockTransport(lambda r: self.fake.handler(r)))),
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(tp, "facilities", mock.AsyncMock(return_value=FACS)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)


class WriteSetpointTest(SvBase):
    def test_dry_run_only_checks(self):
        r = run(tp.write_setpoint(1, 850, "홍길동", dry_run=True))
        self.assertTrue(r["dryRun"])
        self.assertTrue(r["writeAllowed"])
        self.assertIsNone(r["blockReason"])
        self.assertEqual(r["address"], "R1171")
        self.assertEqual(len(self.fake.sv_posts(dry=False)), 0)          # 실제 쓰기 없음
        self.assertEqual(self.fake.sv_posts(dry=True)[0], {"pointId": 1, "value": 850.0, "user": "홍길동", "dryRun": True})

    def test_simulator_write_does_dry_run_first(self):
        r = run(tp.write_setpoint("1", "850", "홍길동"))
        self.assertEqual(r["result"], "OK")
        self.assertEqual(r["readBack"], 850.0)
        self.assertEqual(r["check"]["address"], "R1171")
        posts = self.fake.sv_posts()
        self.assertEqual(len(posts), 2)
        self.assertTrue(posts[0].get("dryRun"))
        self.assertNotIn("dryRun", posts[1])
        self.assertEqual(posts[1], {"pointId": 1, "value": 850.0, "user": "홍길동"})

    def test_real_plc_refused_by_default(self):
        self.fake.simulated = False
        with self.assertRaises(tp.TempPointError) as cm:
            run(tp.write_setpoint(1, 850, "홍길동"))
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(cm.exception.kind, "real_plc_locked")
        self.assertIn("실제 PLC 쓰기는 아직 막혀 있습니다", cm.exception.message)
        self.assertEqual(len(self.fake.sv_posts(dry=False)), 0)

    def test_simulated_missing_or_not_true_refused(self):
        for v in (None, "true", 1):
            self.fake.simulated = v
            self.fake.bodies.clear()
            with self.assertRaises(tp.TempPointError):
                run(tp.write_setpoint(1, 850))
            self.assertEqual(len(self.fake.sv_posts(dry=False)), 0)

    def test_dry_run_reports_real_lock(self):
        self.fake.simulated = False
        r = run(tp.write_setpoint(1, 850, dry_run=True))
        self.assertFalse(r["writeAllowed"])
        self.assertIn("시뮬레이터 PLC만", r["blockReason"])

    def test_dry_run_rejection_stops_write(self):
        self.fake.dry_status = 400
        self.fake.dry_body = {"error": "소입1존(Q1) 설정값은 735 ~ 955 ℃ 범위만 쓸 수 있습니다 (요청 2000)"}
        with self.assertRaises(tp.TempPointError) as cm:
            run(tp.write_setpoint(1, 2000))
        self.assertEqual(cm.exception.status, 400)
        self.assertIn("735 ~ 955", cm.exception.message)
        self.assertEqual(len(self.fake.sv_posts(dry=False)), 0)

    def test_sv_status_mapping(self):
        self.fake.dry_status = 503
        self.fake.dry_body = {"error": ""}
        with self.assertRaises(tp.TempPointError) as cm:
            run(tp.write_setpoint(1, 850, dry_run=True))
        self.assertEqual(cm.exception.kind, "plc_disconnected")        # 표 없음(no_table)이 아님
        self.fake.dry_status = 409
        with self.assertRaises(tp.TempPointError) as cm:
            run(tp.write_setpoint(1, 850, dry_run=True))
        self.assertEqual(cm.exception.status, 409)

    def test_mismatch_and_fail_are_results(self):
        self.fake.write_body = {"ok": False, "result": "MISMATCH", "readBack": 845.0, "value": 850.0}
        r = run(tp.write_setpoint(1, 850))
        self.assertEqual(r["result"], "MISMATCH")
        self.fake.sv_status, self.fake.write_body = 504, {"ok": False, "result": "FAIL", "message": "PLC 응답 없음"}
        r = run(tp.write_setpoint(1, 850))
        self.assertEqual(r["result"], "FAIL")

    def test_bad_input(self):
        for pid, v in ((None, 1), ("x", 1), (0, 1), (1, None), (1, ""), (1, "abc"), (1, float("nan")), (1, float("inf")), (1, True)):
            with self.assertRaises(tp.TempPointError) as cm:
                run(tp.write_setpoint(pid, v))
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual(self.fake.requests, [])


class WriteSetpointRealEnabledTest(SvBase):
    real_env = "1"

    def test_real_plc_allowed_when_env_on(self):
        self.fake.simulated = False
        self.assertTrue(tp.real_write_enabled())
        r = run(tp.write_setpoint(1, 850))
        self.assertEqual(r["result"], "OK")
        self.assertEqual(len(self.fake.sv_posts(dry=False)), 1)


class WritesListTest(SvBase):
    def test_writes_enriched(self):
        r = run(tp.setpoint_writes(limit=9999))
        self.assertEqual(r["count"], 2)
        w = {x["logId"]: x for x in r["writes"]}
        self.assertEqual(w[1]["facCode"], "MESH-01")
        self.assertEqual(w[1]["code"], "Q1")
        self.assertEqual(w[2]["facCode"], "BATCH-01")
        self.assertIsNone(w[2]["code"])                                  # 표에 없는 파라미터
        q = [x for x in self.fake.requests if x.url.path.endswith("/params/writes")][0]
        self.assertEqual(q.url.params["limit"], str(tp.WRITES_MAX))

    def test_writes_fac_filter_to_unit(self):
        run(tp.setpoint_writes(point_id=1, fac_code="BATCH-01", limit=5))
        q = [x for x in self.fake.requests if x.url.path.endswith("/params/writes")][0]
        self.assertEqual(q.url.params["unit"], "2")
        self.assertEqual(q.url.params["pointId"], "1")


class CleanSvRangeTest(SvBase):
    def test_sv_range_together(self):
        b = run(tp._clean({"pointId": 1, "svMin": "800", "svMax": 900}))
        self.assertEqual((b["svMin"], b["svMax"]), (800.0, 900.0))
        b = run(tp._clean({"pointId": 1, "svMin": None, "svMax": ""}))
        self.assertEqual((b["svMin"], b["svMax"]), (None, None))
        for bad in ({"svMin": 800}, {"svMin": 800, "svMax": None}, {"svMin": 900, "svMax": 800}, {"svMin": "a", "svMax": 1}):
            with self.assertRaises(tp.TempPointError):
                run(tp._clean({"pointId": 1, **bad}))

    def test_kind(self):
        self.assertEqual(run(tp._clean({"pointId": 1, "kind": "cp"}))["kind"], "CP")
        with self.assertRaises(tp.TempPointError):
            run(tp._clean({"pointId": 1, "kind": "XX"}))


if __name__ == "__main__":
    unittest.main()
