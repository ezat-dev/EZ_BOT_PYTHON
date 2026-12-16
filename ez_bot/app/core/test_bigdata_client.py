"""
bigdata_client · plc_gateway(값 출처 BIGDATA) 단위 테스트 — 가짜 HTTP(httpx.MockTransport), 실제 수집기·DB 없이.
실행: python -m unittest app.core.test_bigdata_client
"""
import asyncio
import unittest

import httpx

from app.core import bigdata_client as bd
from app.core.plc_gateway import PlcGateway, PlcSettings

KEY = "test-key-not-real"
HIER = {"plcs": [{"equipId": 7, "code": "BATCH-01-ACF", "connected": True}]}


def row(addr, value, dtype="BOOL", quality=0, ts=1795823059009):
    return {"address": addr, "name": addr, "dataType": dtype, "value": value, "quality": quality, "ts": ts}


class FakeCollector:
    def __init__(self, values=None, not_collected=(), status=200, connected=True):
        self.values = {r["address"]: r for r in (values or [])}
        self.not_collected = set(not_collected)
        self.status = status
        self.connected = connected
        self.requests = []

    def handler(self, request: httpx.Request):
        self.requests.append(request)
        assert request.method == "GET"
        if request.headers.get("Authorization") != f"Bearer {KEY}":
            return httpx.Response(401)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "bad"})
        path = request.url.path
        if path.endswith("/hierarchy"):
            return httpx.Response(200, json=HIER)
        if path.endswith("/values"):
            asked = request.url.params["address"].split(",")
            return httpx.Response(200, json={
                "now": 1795823060000,
                "plcs": [{"equipId": 7, "connected": self.connected}],
                "values": [self.values[a] for a in asked if a in self.values],
                "notCollected": [a for a in asked if a not in self.values],
            })
        if path.endswith("/history"):
            asked = request.url.params["address"].split(",")
            return httpx.Response(200, json={"from": 1, "to": 2, "series": [
                {"address": a, "name": a, "storeMode": "PERIODIC", "points": [[1000, 1.5], [2000, 2.5]]} for a in asked]})
        return httpx.Response(404)

    def client(self):
        s = bd.BigDataSettings(base_url="http://collector:8090", api_key=KEY)
        return bd.BigDataClient(s, transport=httpx.MockTransport(self.handler))


def run(coro):
    return asyncio.run(coro)


class ClientTest(unittest.TestCase):
    def test_not_configured(self):
        c = bd.BigDataClient(bd.BigDataSettings())
        with self.assertRaises(bd.BigDataError) as e:
            run(c.hierarchy())
        self.assertEqual(e.exception.kind, "not_configured")

    def test_find_plc_by_code_and_auth_header(self):
        fake = FakeCollector()
        c = fake.client()
        self.assertEqual(run(c.find_plc("batch-01-acf"))["equipId"], 7)
        self.assertIsNone(run(c.find_plc("NOPE")))

    def test_bad_address_is_rejected_before_request(self):
        fake = FakeCollector()
        with self.assertRaises(bd.BigDataError):
            run(fake.client().values(7, ["X0", "D100;DROP"]))
        self.assertEqual(fake.requests, [])

    def test_history_splits_more_than_50_tags_and_converts_seconds(self):
        fake = FakeCollector()
        addrs = [f"D{i}" for i in range(60)]
        r = run(fake.client().history(7, addrs, "-7d", "now", "10m"))
        self.assertEqual(len(fake.requests), 2)
        self.assertEqual(r["series"]["D0"]["points"], [(1.0, 1.5), (2.0, 2.5)])
        with self.assertRaises(bd.BigDataError):
            run(fake.client().history(7, ["D0"], "yesterday"))

    def test_http_errors_are_classified_without_key(self):
        fake = FakeCollector(status=500)
        with self.assertRaises(bd.BigDataError) as e:
            run(fake.client().hierarchy())
        self.assertEqual(e.exception.kind, "http")
        self.assertNotIn(KEY, str(e.exception))


class NormalizeTest(unittest.TestCase):
    def test_bool_number_quality(self):
        self.assertEqual(bd.normalize_value(row("X0", 1.0)), {"ok": True, "on": True})
        self.assertEqual(bd.normalize_value(row("D2", 199.0, "INT16")), {"ok": True, "value": 199})
        self.assertEqual(bd.normalize_value(row("D2", 1.5, "FLOAT32")), {"ok": True, "value": 1.5})
        self.assertFalse(bd.normalize_value(row("X0", 1.0, quality=1))["ok"])
        self.assertFalse(bd.normalize_value(row("X0", 1.0, ts=None))["ok"])
        self.assertEqual(bd.normalize_value(None)["reason"], "not_collected")

    def test_timer_merges_contact_and_current(self):
        self.assertEqual(bd.normalize_timer(row("TS5", 1.0), row("TN5", 30.0, "INT16")),
                         {"ok": True, "on": True, "current": 30})


class GatewayBigDataTest(unittest.TestCase):
    def gateway(self, fake):
        lookup = lambda code: {"plc_code": code, "instr_set": "MELSEC_Q", "value_source": "BIGDATA"}  # noqa: E731
        # PLC_API_URL 이 없어도 BIGDATA 는 읽는다
        return PlcGateway(PlcSettings(api_url=None), plc_lookup=lookup, bigdata=fake.client())

    def test_reads_values_timers_constants_and_not_collected(self):
        fake = FakeCollector([row("X0", 1.0), row("D2", 199.0, "INT16"), row("TS5", 0.0), row("TN5", 12.0, "INT16")])
        r = run(self.gateway(fake).read("BATCH-01-ACF", ["x0", "D2", "T5", "K10", "M9", "Q5"]))
        self.assertEqual(r.status, 200)
        v = r.body["values"]
        self.assertEqual(v["x0"], {"ok": True, "on": True})
        self.assertEqual(v["D2"], {"ok": True, "value": 199})
        self.assertEqual(v["T5"], {"ok": True, "on": False, "current": 12})
        self.assertEqual(v["K10"], {"ok": True, "value": 10})
        self.assertEqual(v["M9"]["reason"], "not_collected")
        self.assertFalse(v["Q5"]["ok"])
        self.assertEqual(r.body["source"], "BIGDATA")
        self.assertTrue(r.body["readAt"].endswith("+09:00"))
        self.assertTrue(any("수집하지 않는 주소" in w for w in r.body["warnings"]))

    def test_unreachable_collector_gives_503_with_failures(self):
        fake = FakeCollector(status=503)
        r = run(self.gateway(fake).read("BATCH-01-ACF", ["X0"]))
        self.assertEqual(r.status, 503)
        self.assertFalse(r.body["values"]["X0"]["ok"])

    def test_unknown_plc_code_in_collector(self):
        fake = FakeCollector()
        r = run(self.gateway(fake).read("OTHER-01", ["X0"]))
        self.assertEqual(r.status, 400)
        self.assertEqual(r.body["error"], "plc_not_in_collector")

    def test_disconnected_plc_warns(self):
        fake = FakeCollector([row("X0", 0.0, quality=1)], connected=False)
        r = run(self.gateway(fake).read("BATCH-01-ACF", ["X0"]))
        self.assertFalse(r.body["values"]["X0"]["ok"])
        self.assertTrue(any("연결되어 있지 않습니다" in w for w in r.body["warnings"]))


if __name__ == "__main__":
    unittest.main()
