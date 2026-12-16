"""
plc_gateway.py / api/plc.py 단위 테스트 — 실제 C#·PLC·DB·서버 없이, 시간은 가짜 시계로 돌린다 (sleep 없음).
고정 데이터는 계약서(md/plc-flow-contract.md) §2-0 의 실제 응답.
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_plc_gateway
"""
import asyncio
import json
import os
import re
import unittest
from unittest import mock

import httpx

from app.core import plc_gateway as pg
from app.core.plc_gateway import PlcGateway, PlcSettings, ReadResult, parse_address, classify_error

PLC = "MISSSSSSSSS"
READ_AT = "2026-10-22T17:09:04.3299939+09:00"

# ✅ 계약서 §2-0 실제 응답 (2026-10-22). X20/X40 은 C#이 8진수로 읽은 값(맞는 값은 32/64).
CONTRACT_VALUES = {
    "K12":  {"type": "CONST", "value": 12},
    "M302": {"type": "BIT", "device": "M", "address": 302, "value": 0, "on": False},
    "C190": {"type": "COUNTER", "device": "CS", "address": 190, "value": 0, "on": False, "current": 0},
    "T800": {"type": "TIMER", "device": "TS", "address": 800, "value": 0, "on": False, "current": 0},
    "D100": {"type": "WORD", "device": "D", "address": 100, "value": 0, "raw": 0},
    "X20":  {"type": "BIT", "device": "X", "address": 16, "value": 0, "on": False},
    "X40":  {"type": "BIT", "device": "X", "address": 32, "value": 0, "on": False},
    "X20E": {"type": "BIT", "device": "X", "address": 526, "value": 0, "on": False},
}
# 카나리 응답 모양은 계약서에 없어서(SM의 device 이름 미확인) BIT 형식으로 만들었다
CANARY_VALUES = {
    "SM400": {"type": "BIT", "device": "SM", "address": 400, "value": 1, "on": True},
    "SM401": {"type": "BIT", "device": "SM", "address": 401, "value": 0, "on": False},
}
ERR_C056 = "읽기 실패: 미쓰비시 BIT READ 에러코드: 0xC056"
ERR_D000 = "읽기 실패: 미쓰비시 BIT READ 에러코드: 0xD000"
ERR_NO_VALUE = "읽기 실패: PLC 응답에 값이 없습니다."
ERR_FORMAT = "주소 형식을 해석할 수 없습니다."
ERR_COOLDOWN = "읽기 실패: 최근 연결 실패 — 쿨다운 중이라 재시도 생략 (노선임PLC 192.168.1.77:6002, 연속실패 1회)"
CANARY_CALL = ["SM400", "SM401"]


class FakeClock:
    """직접 앞으로 돌리는 시계 — advance() 전에는 sleep 이 끝나지 않는다"""
    def __init__(self):
        self.t = 1000.0
        self._waiters = []

    def now(self):
        return self.t

    async def sleep(self, d):
        if d <= 0:
            await asyncio.sleep(0)
            return
        fut = asyncio.get_running_loop().create_future()
        self._waiters.append((self.t + d, fut))
        await fut

    async def advance(self, d):
        self.t += d
        for w in list(self._waiters):
            if w[0] <= self.t + 1e-9:
                self._waiters.remove(w)
                if not w[1].done():
                    w[1].set_result(None)
        await settle()


async def settle():
    for _ in range(200):
        await asyncio.sleep(0)


class FakeCsharp:
    """C# /api/ezat_bot/read 흉내 — 받은 주소 목록을 calls 에 기록한다"""
    def __init__(self):
        self.calls = []
        self.table = {**CONTRACT_VALUES, **CANARY_VALUES}
        self.errors = {}
        self.script = []          # 다음 호출들에 쓸 응답 함수 (addrs, request) → Response 또는 예외
        self.gate = None          # asyncio.Event — 설정하면 응답을 붙잡아 둔다 (호출 진행 중 상태 재현)

    async def handler(self, request):
        addrs = json.loads(request.content)["addresses"]
        self.calls.append(addrs)
        if self.gate is not None:
            await self.gate.wait()
        if self.script:
            return self.script.pop(0)(addrs, request)
        return self.respond(addrs)

    def respond(self, addrs, errors=None, count=None, drop=(), both=()):
        errs = {**self.errors, **(errors or {})}
        values, error_list = {}, []
        for a in addrs:
            if a in drop:
                continue
            if a in errs:
                error_list.append({"address": a, "error": errs[a]})
                if a not in both:
                    continue
            if a in self.table:
                values[a] = self.table[a]
            elif a not in errs:
                error_list.append({"address": a, "error": ERR_NO_VALUE})
        return httpx.Response(200, json={
            "success": True, "plcId": PLC, "readAt": READ_AT,
            "count": len(values) if count is None else count, "values": values, "errors": error_list,
        })


class AddressTest(unittest.TestCase):
    def test_parse_and_cleanup(self):
        self.assertEqual(parse_address("X048").text, "X48")      # 앞의 0 제거
        self.assertEqual(parse_address("x0a8").text, "XA8")      # 대문자, 16진수
        self.assertEqual(parse_address("X0").text, "X0")
        self.assertEqual(parse_address("M0302").text, "M302")
        self.assertEqual(parse_address("SB1F"), pg.Address("SB", 0x1F))
        self.assertEqual(parse_address("SM400"), pg.Address("SM", 400))
        self.assertEqual(parse_address("X40").number, 64)        # X/Y 는 항상 16진수
        self.assertEqual(parse_address("T800").number, 800)
        self.assertIsNone(parse_address("Q5"))
        self.assertIsNone(parse_address("D100.5"))
        self.assertIsNone(parse_address("M1A"))                  # 10진수 디바이스에 16진수 글자

    def test_classify_error(self):
        self.assertEqual(classify_error(ERR_C056), (pg.ERR_PLC_CODE, "0XC056"))
        self.assertEqual(classify_error(ERR_D000)[0], pg.ERR_FRAME)
        self.assertEqual(classify_error("읽기 실패: 미쓰비시 BIT READ 에러코드: 0x00D0")[0], pg.ERR_FRAME)
        self.assertEqual(classify_error("읽기 실패: 미쓰비시 BIT READ 에러코드: 0xFF00")[0], pg.ERR_FRAME)
        self.assertEqual(classify_error(ERR_COOLDOWN)[0], pg.ERR_COOLDOWN)
        self.assertEqual(classify_error(ERR_NO_VALUE)[0], pg.ERR_NO_VALUE)
        self.assertEqual(classify_error(ERR_FORMAT)[0], pg.ERR_FORMAT)
        self.assertEqual(classify_error("처음 보는 오류")[0], pg.ERR_UNKNOWN)


class GatewayTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = FakeClock()
        self.fake = FakeCsharp()
        self.gw = self.make_gateway()

    async def asyncTearDown(self):
        if self.gw._client is not None:
            await self.gw._client.aclose()

    def make_gateway(self, **over):
        async def lookup(code):
            return {"MISSSSSSSSS": {"plc_code": code, "instr_set": "MELSEC_Q"},
                    "LS01": {"plc_code": code, "instr_set": "LS_XGT"}}.get(code)
        settings = PlcSettings(api_url=over.pop("api_url", "http://csharp.test:5050"), **over)
        return PlcGateway(settings, transport=httpx.MockTransport(self.fake.handler),
                          now=self.clock.now, sleep=self.clock.sleep, plc_lookup=lookup)

    async def read(self, addrs, plc=PLC):
        return await self.gw.read(plc, addrs)

    def start(self, addrs):
        return asyncio.create_task(self.gw.read(PLC, addrs))

    # ---------- 정규화 ----------
    async def test_normalize_all_types(self):
        r = await self.read(["M302", "C190", "T800", "D100", "K12"])
        self.assertEqual(r.status, 200)
        v = r.body["values"]
        self.assertEqual(v["M302"], {"ok": True, "on": False})
        self.assertEqual(v["C190"], {"ok": True, "on": False, "current": 0})     # value 는 버림
        self.assertEqual(v["T800"], {"ok": True, "on": False, "current": 0})
        self.assertEqual(v["D100"], {"ok": True, "value": 0, "judgeable": False})  # WORD 는 판정 불가
        self.assertEqual(v["K12"], {"ok": True, "value": 12})
        self.assertEqual(self.fake.calls, [["M302", "C190", "T800", "D100", "SM400", "SM401"]])   # 상수는 안 보냄
        self.assertEqual(r.body["readAt"], READ_AT)
        self.assertFalse(r.body["fromCache"])
        self.assertEqual(r.body["retryAfterSec"], 5)

    async def test_bit_without_on_uses_value(self):
        self.fake.table["M5"] = {"type": "BIT", "device": "M", "address": 5, "value": 1}
        r = await self.read(["M5"])
        self.assertEqual(r.body["values"]["M5"], {"ok": True, "on": True})

    async def test_cleanup_before_send(self):
        self.fake.table["X48"] = {"type": "BIT", "device": "X", "address": 72, "value": 1, "on": True}
        r = await self.read(["x048", "X48", "M0302", "Q5", "D100.5"])
        self.assertEqual(self.fake.calls, [["X48", "M302", "SM400", "SM401"]])     # 대문자·0 제거·중복 제거
        v = r.body["values"]
        self.assertEqual(list(v), ["x048", "X48", "M0302", "Q5", "D100.5"])      # 키는 요청한 문자열 그대로
        self.assertEqual(v["x048"], {"ok": True, "on": True})
        self.assertEqual(v["Q5"]["reason"], "address_error")
        self.assertEqual(v["D100.5"]["message"], pg.MSG_ADDRESS_ERROR)

    async def test_constants_only_no_call(self):
        r = await self.read(["K12", "H1F"])
        self.assertEqual(r.status, 200)
        self.assertEqual(r.body["values"], {"K12": {"ok": True, "value": 12}, "H1F": {"ok": True, "value": 31}})
        self.assertEqual(self.fake.calls, [])

    async def test_count_is_success_count_not_compared(self):
        # 13개 요청에 count 11 이 정상 — count 가 요청 수와 달라도 문제 삼지 않는다
        self.fake.script.append(lambda a, req: self.fake.respond(a, count=1))
        r = await self.read(["M302", "C190", "T800"])
        self.assertEqual(r.status, 200)
        self.assertTrue(all(x["ok"] for x in r.body["values"].values()))

    # ---------- values / errors 규칙 ----------
    async def test_partial_no_value_is_not_recovery(self):
        r = await self.read(["M302", "D10"])                 # D10 은 table 에 없음 → "PLC 응답에 값이 없습니다."
        self.assertEqual(r.status, 200)
        self.assertEqual(r.body["values"]["D10"], {"ok": False, "reason": "read_failed", "message": pg.MSG_READ_FAILED})
        self.assertEqual(r.body["values"]["M302"], {"ok": True, "on": False})
        self.assertEqual(r.body["state"], "normal")
        self.assertFalse(self.gw._is_blocked(PLC, "D10"))
        await settle()
        self.assertEqual(len(self.fake.calls), 1)            # 정리 호출 없음

    async def test_requested_equals_values_plus_errors(self):
        # 응답에서 빠진 주소 → 규칙 위반 → 복구
        self.fake.script.append(lambda a, req: self.fake.respond(a, drop=("M302",)))
        r = await self.read(["M302", "C190"])
        self.assertEqual(r.status, 503)
        self.assertEqual(r.body["error"], "plc_recovering")
        self.assertEqual(r.body["values"]["C190"]["reason"], "uncertain")

    async def test_address_in_both_values_and_errors(self):
        self.fake.script.append(lambda a, req: self.fake.respond(a, errors={"M302": ERR_NO_VALUE}, both=("M302",)))
        r = await self.read(["M302"])
        self.assertEqual(r.status, 503)
        self.assertEqual(r.body["values"]["M302"]["reason"], "uncertain")

    async def test_format_error_blocks_without_recovery(self):
        self.fake.errors = {"M302": ERR_FORMAT}
        r = await self.read(["M302", "C190"])
        self.assertEqual(r.status, 200)
        self.assertEqual(r.body["values"]["M302"]["reason"], "address_error")
        self.assertTrue(r.body["values"]["C190"]["ok"])
        self.assertTrue(self.gw._is_blocked(PLC, "M302"))
        self.assertEqual(r.body["state"], "normal")

    # ---------- 주소 검증 ----------
    async def test_address_check_block(self):
        r = await self.read(["X20", "X40", "X20E"])
        v = r.body["values"]
        self.assertEqual(v["X20"], {"ok": False, "reason": "addr_mismatch", "message": pg.MSG_READ_FAILED})
        self.assertEqual(v["X40"]["reason"], "addr_mismatch")
        self.assertEqual(v["X20E"], {"ok": True, "on": False})
        self.assertEqual(r.body["warnings"], [])

    async def test_address_check_warn(self):
        self.gw = self.make_gateway(address_check="warn")
        r = await self.read(["X20", "X40", "X20E"])
        v = r.body["values"]
        self.assertEqual(v["X20"], {"ok": True, "on": False, "addrMismatch": True, "expectedAddress": 32, "returnedAddress": 16})
        self.assertEqual(v["X40"]["expectedAddress"], 64)
        self.assertNotIn("addrMismatch", v["X20E"])
        self.assertEqual(len(r.body["warnings"]), 1)
        self.assertIn("X20, X40", r.body["warnings"][0])

    async def test_device_mismatch_is_address_mismatch(self):
        self.fake.table["C190"] = dict(CONTRACT_VALUES["C190"], device="TS")
        r = await self.read(["C190"])
        self.assertEqual(r.body["values"]["C190"]["reason"], "addr_mismatch")

    # ---------- 오류 뒤 복구 ----------
    async def test_recovery_flow(self):
        await self.read(["M302"])                                         # 직전 값 확보
        await self.clock.advance(5)
        self.fake.errors = {"M99999": ERR_C056, "C190": ERR_D000}
        r = await self.read(["M302", "C190", "M99999"])
        self.assertEqual(r.status, 503)
        self.assertEqual(r.body["error"], "plc_recovering")
        self.assertEqual(r.body["message"], pg.MSG_UNSTABLE)
        v = r.body["values"]
        self.assertEqual(v["M302"]["reason"], "uncertain")                # 성공으로 나온 값도 믿지 않음
        self.assertEqual(v["M302"]["last"], {"ok": True, "on": False})
        self.assertEqual(v["M302"]["lastReadAt"], READ_AT)
        self.assertEqual(r.body["lastValues"], {"M302": {"ok": True, "on": False}})
        self.assertEqual(v["M99999"]["reason"], "blocked")                # 0xC056 → 차단
        await settle()
        self.assertEqual(self.fake.calls[-1], ["SM400"])                  # ① 정리 호출 (즉시 재조회 아님)
        self.fake.errors = {}
        n = len(self.fake.calls)

        await self.clock.advance(1)
        r2 = await self.read(["M302"])                                    # ② 대기 중 — C# 호출 없음
        self.assertEqual(r2.status, 503)
        self.assertEqual(r2.body["retryAfterSec"], 2)
        self.assertEqual(len(self.fake.calls), n)

        await self.clock.advance(2)                                       # ③ 카나리 확인
        self.assertEqual(self.fake.calls[-1], CANARY_CALL)
        self.assertFalse(self.gw._state(PLC).recovering)

        t = self.start(["M302"])                                          # 재개 — 호출 간격(3초) 뒤에 읽음
        await settle()
        self.assertEqual(len(self.fake.calls), n + 1)
        await self.clock.advance(3)
        r3 = await t
        self.assertEqual(r3.status, 200)
        self.assertEqual(self.fake.calls[-1], ["M302", "SM400", "SM401"])
        self.assertNotIn("M99999", sum(self.fake.calls[n:], []))

    async def test_cooldown_doubles_wait_and_skips_cleanup(self):
        self.fake.errors = {"M99999": ERR_C056}
        await self.read(["M99999", "M302"])
        await settle()
        self.fake.errors = {}
        self.assertEqual(self.fake.calls[-1], ["SM400"])
        self.fake.script.append(lambda a, req: self.fake.respond(a, errors={"SM400": ERR_COOLDOWN}))
        await self.clock.advance(3)
        self.assertEqual(self.fake.calls[-1], CANARY_CALL)                # ③ → 쿨다운
        n = len(self.fake.calls)
        await self.clock.advance(3)
        self.assertEqual(len(self.fake.calls), n)                         # 정리 호출 생략, 대기 6초
        await self.clock.advance(3)
        self.assertEqual(self.fake.calls[n:], [CANARY_CALL])
        self.assertFalse(self.gw._state(PLC).recovering)

    async def test_canary_check_failure_restarts_with_cleanup(self):
        self.fake.errors = {"M99999": ERR_C056}
        await self.read(["M99999", "M302"])
        await settle()
        self.fake.errors = {}
        self.fake.table["SM400"] = dict(CANARY_VALUES["SM400"], on=False, value=0)
        await self.clock.advance(3)
        self.assertEqual(self.fake.calls[-2:], [CANARY_CALL, ["SM400"]])  # 틀림 → ① 부터 다시
        self.fake.table["SM400"] = CANARY_VALUES["SM400"]
        n = len(self.fake.calls)
        await self.clock.advance(5)
        self.assertEqual(len(self.fake.calls), n)                         # 대기 6초
        await self.clock.advance(1)
        self.assertEqual(self.fake.calls[-1], CANARY_CALL)
        self.assertFalse(self.gw._state(PLC).recovering)

    async def test_backoff_max_60(self):
        self.fake.errors = {"M99999": ERR_C056}
        await self.read(["M99999"])
        await settle()
        self.fake.table["SM400"] = dict(CANARY_VALUES["SM400"], on=False, value=0)
        waits = []
        for _ in range(7):
            before, seen = self.clock.t, self.fake.calls.count(CANARY_CALL)
            for _ in range(100):                                          # 무한 반복 방지
                if self.fake.calls.count(CANARY_CALL) > seen:
                    break
                await self.clock.advance(1)
            waits.append(self.clock.t - before)
        self.assertEqual(waits, [3, 6, 12, 24, 48, 60, 60])

    async def test_canary_mismatch_in_normal_read(self):
        self.fake.table["SM401"] = dict(CANARY_VALUES["SM401"], on=True, value=1)
        r = await self.read(["M302"])
        self.assertEqual(r.status, 503)
        self.assertEqual(r.body["values"]["M302"]["reason"], "uncertain")
        self.assertNotIn("last", r.body["values"]["M302"])               # 직전 값이 없으면 last 도 없음

    async def test_unknown_error_enters_recovery_and_logged_once(self):
        self.fake.errors = {"M302": "처음 보는 오류"}
        r = await self.read(["M302", "C190"])
        self.assertEqual(r.status, 503)
        self.assertIn("처음 보는 오류", self.gw._seen_unknown)

    async def test_timeout_skips_cleanup(self):
        def boom(a, req):
            raise httpx.ReadTimeout("timed out", request=req)
        self.fake.script.append(boom)
        r = await self.read(["M302"])
        self.assertEqual(r.status, 503)
        self.assertEqual(r.body["error"], "plc_unreachable")
        await settle()
        self.assertEqual(len(self.fake.calls), 1)                         # 정리 호출 생략
        await self.clock.advance(3)
        self.assertEqual(self.fake.calls[-1], CANARY_CALL)

    # ---------- 차단 목록 ----------
    async def test_block_expires_after_an_hour(self):
        self.fake.errors = {"M302": ERR_FORMAT}
        await self.read(["M302"])
        self.fake.errors = {}
        await self.clock.advance(3599)
        r = await self.read(["M302"])
        self.assertEqual(r.body["values"]["M302"]["reason"], "blocked")
        self.assertEqual(len(self.fake.calls), 1)                         # 보내지 않음
        await self.clock.advance(1)
        r = await self.read(["M302"])
        self.assertEqual(r.body["values"]["M302"], {"ok": True, "on": False})
        self.assertEqual(len(self.fake.calls), 2)

    # ---------- 최소 간격 / 캐시 / 동시 요청 ----------
    async def test_min_interval_returns_cache(self):
        await self.read(["M302", "C190"])
        await self.clock.advance(2)
        r = await self.read(["M302"])
        self.assertTrue(r.body["fromCache"])
        self.assertEqual(r.body["retryAfterSec"], 3)
        self.assertEqual(r.body["readAt"], READ_AT)
        self.assertEqual(len(self.fake.calls), 1)
        await self.clock.advance(3)
        r = await self.read(["M302"])
        self.assertFalse(r.body["fromCache"])
        self.assertEqual(len(self.fake.calls), 2)

    async def test_cache_miss_waits_for_interval_and_merges(self):
        await self.read(["M302"])
        await self.clock.advance(1)
        a, b = self.start(["C190"]), self.start(["T800"])
        await settle()
        self.assertEqual(len(self.fake.calls), 1)                         # 5초 안에는 부르지 않음
        await self.clock.advance(4)
        ra, rb = await a, await b
        self.assertEqual(self.fake.calls[1], ["C190", "T800", "SM400", "SM401"])   # 한 번에 합쳐 읽음
        self.assertEqual(len(self.fake.calls), 2)
        self.assertEqual((ra.status, rb.status), (200, 200))
        self.assertFalse(ra.body["fromCache"])

    async def test_concurrent_requests_single_flight(self):
        ra, rb = await asyncio.gather(self.read(["M302"]), self.read(["M302", "C190"]))
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual(ra.status, 200)
        self.assertTrue(rb.body["values"]["C190"]["ok"])

    async def test_join_call_in_flight(self):
        self.fake.gate = asyncio.Event()
        a = self.start(["M302", "C190"])
        await settle()
        self.assertEqual(len(self.fake.calls), 1)                         # 호출 진행 중
        b = self.start(["C190"])
        await settle()
        self.fake.gate.set()
        ra, rb = await a, await b
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual(rb.body["values"]["C190"], ra.body["values"]["C190"])

    # ---------- 브라우저로 가는 응답 ----------
    async def test_no_internal_details_in_body(self):
        self.fake.errors = {"M302": ERR_COOLDOWN, "D10": ERR_NO_VALUE}
        r = await self.read(["M302", "C190", "D10"])
        self.assertEqual(r.status, 503)
        self.fake.errors = {"D10": ERR_NO_VALUE, "M9": ERR_FORMAT}
        await self.clock.advance(3)
        await self.clock.advance(3)
        r2 = await self.read(["C190", "D10", "M9"])
        self.assertEqual(r2.status, 200)
        for body in (r.body, r2.body):
            text = json.dumps(body, ensure_ascii=False)
            self.assertIsNone(re.search(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", text))
            for leaked in ("노선임", "6002", "쿨다운", "에러코드", "PLC 응답에 값이 없습니다", "주소 형식을"):
                self.assertNotIn(leaked, text)

    # ---------- 설정 / 요청 검사 ----------
    async def test_config_and_validation(self):
        gw = self.make_gateway(api_url=None)
        r = await gw.read(PLC, ["M302"])
        self.assertEqual((r.status, r.body["error"]), (503, "plc_not_configured"))
        r = await self.read(["M302"], plc="NOPE")
        self.assertEqual((r.status, r.body["error"]), (400, "plc_not_found"))
        r = await self.read(["M302"], plc="LS01")
        self.assertEqual((r.status, r.body["error"]), (400, "plc_not_supported"))
        r = await self.read([f"M{i}" for i in range(101)])
        self.assertEqual((r.status, r.body["error"]), (400, "too_many_addresses"))
        r = await self.read([])
        self.assertEqual((r.status, r.body["error"]), (400, "bad_request"))
        self.assertEqual(self.fake.calls, [])


class ApiTest(unittest.TestCase):
    """/api/plc/read 접근 제어 — 앱만 메모리에서 만들고(TestClient) 서버는 띄우지 않는다"""
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api import plc as plc_api

        self.calls = []

        class FakeGateway:
            async def read(gw_self, plc_code, addresses, user=None):
                self.calls.append((plc_code, addresses, user))
                return ReadResult(200, {"ok": True, "values": {}})

        app = FastAPI()
        app.include_router(plc_api.router, prefix="/api")
        self.client = TestClient(app)
        p = mock.patch.object(plc_api, "get_gateway", return_value=FakeGateway())
        p.start()
        self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"PLC_INTERNAL_TOKEN": "s3cret"})
        env.start()
        self.addCleanup(env.stop)

    def post(self, headers=None, body=None):
        return self.client.post("/api/plc/read", headers=headers or {},
                                json=body if body is not None else {"plcCode": PLC, "addresses": ["M302"]})

    def test_rejects_without_token(self):
        r = self.post()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.calls, [])

    def test_rejects_wrong_token(self):
        self.assertEqual(self.post({"X-EZBOT-Internal-Token": "nope"}).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_rejects_all_when_token_not_configured(self):
        os.environ["PLC_INTERNAL_TOKEN"] = ""
        self.assertEqual(self.post({"X-EZBOT-Internal-Token": ""}).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_accepts_with_token_and_passes_user(self):
        r = self.post({"X-EZBOT-Internal-Token": "s3cret", "X-EZBOT-User": "admin01"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.calls, [(PLC, ["M302"], "admin01")])

    def test_bad_body(self):
        r = self.post({"X-EZBOT-Internal-Token": "s3cret"}, body=["M302"])
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
