"""
api/plc_chat.py 단위 테스트 — DB·권한·진단·PLC는 가짜, 앱은 메모리에서만 만든다(서버를 띄우지 않음).
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_plc_chat
"""
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import plc_chat
from app.core.plc_gateway import ReadResult

PLCS = [{"id": 1, "plc_code": "MISSSSSSSSS", "plc_name": "테스트", "instr_set": "MELSEC_Q"}]


class FakeDb:
    def plcs_for_facility(self, fac):
        return PLCS if fac == "2420M011" else []

    def search_devices(self, plc_id, q, limit):
        self.limit = limit
        return [{"device": "M302", "comment": "히터 일괄 ON", "output_count": 2},
                {"device": "X20E", "comment": None, "output_count": 0}]

    def device_view(self, plc_id, device):
        return {"device": device, "comment": None, "outputs": {}}


class FakeGateway:
    def __init__(self):
        self.calls = []

    async def read(self, plc_code, devices, user=None):
        self.calls.append(list(devices))
        return ReadResult(200, {"ok": True, "values": {d: {"ok": True, "on": False} for d in devices},
                                "readAt": "t", "retryAfterSec": 5})


class PlcChatTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(plc_chat.router, prefix="/api")
        self.client = TestClient(app)
        self.diag_calls = []
        self.gw = FakeGateway()

        async def fake_diagnose(plc_code, device, **kw):
            self.diag_calls.append(kw)
            return {"ok": True, "plcCode": plc_code, "device": device.upper(), "answer": "답", "explanations": [],
                    "pendingExplain": True, "readOk": True, "readAt": "t", "retryAfterSec": 5, "plcState": "normal",
                    "message": None, "warnings": [], "ladder": {"device": device.upper()}, "values": {}, "result": {"x": 1}}

        patches = [
            mock.patch.object(plc_chat, "_fac_code_of", lambda s: "2420M011" if s == "S1" else None),
            mock.patch.object(plc_chat, "_can_read", lambda u: u == "bot"),
            mock.patch.object(plc_chat, "LadderDb", FakeDb),
            mock.patch.object(plc_chat, "diagnose_device", fake_diagnose),
            mock.patch.object(plc_chat, "get_gateway", lambda: self.gw),
            mock.patch.object(plc_chat, "_save_log", lambda *a: 77),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_context_errors(self):
        self.assertEqual(self.client.get("/api/chat/plc/plcs", params={"session_id": "NOPE", "user_id": "bot"}).json()["error"],
                         "FACILITY_NOT_SELECTED")
        self.assertEqual(self.client.get("/api/chat/plc/plcs", params={"session_id": "S1", "user_id": "ez"}).json()["error"],
                         "FORBIDDEN")
        self.assertEqual(self.client.get("/api/chat/plc/plcs", params={"session_id": "S1"}).json()["error"], "FORBIDDEN")
        r = self.client.get("/api/chat/plc/search", params={"session_id": "S1", "user_id": "bot", "plc_code": "OTHER", "q": "M"})
        self.assertEqual(r.json()["error"], "PLC_NOT_IN_FACILITY")

    def test_plcs_and_search(self):
        r = self.client.get("/api/chat/plc/plcs", params={"session_id": "S1", "user_id": "bot"}).json()
        self.assertEqual(r["plcs"], [{"plcCode": "MISSSSSSSSS", "plcName": "테스트"}])
        r = self.client.get("/api/chat/plc/search", params={"session_id": "S1", "user_id": "bot",
                                                            "plc_code": "MISSSSSSSSS", "q": "히터"}).json()
        self.assertEqual([x["label"] for x in r["items"]], ["M302(히터 일괄 ON)", "X20E (코멘트 없음)"])
        self.assertEqual([x["hasLadder"] for x in r["items"]], [True, False])
        r = self.client.get("/api/chat/plc/search", params={"session_id": "S1", "user_id": "bot",
                                                            "plc_code": "MISSSSSSSSS", "q": "  "}).json()
        self.assertEqual(r["error"], "BAD_REQUEST")

    def test_diagnose_without_llm_then_explain_with_llm(self):
        body = {"session_id": "S1", "user_id": "bot", "plc_code": "MISSSSSSSSS", "device": "m132"}
        r = self.client.post("/api/chat/plc/diagnose", json=body).json()
        self.assertEqual(r["device"], "M132")
        self.assertTrue(r["pendingExplain"])
        self.assertEqual(r["chat_log_id"], 77)
        self.assertNotIn("result", r)                          # 내부 진단 구조는 내보내지 않음
        self.assertEqual(self.diag_calls[-1]["max_llm"], 0)    # 진단은 LLM 없이
        self.client.post("/api/chat/plc/explain", json=body)
        self.assertNotIn("max_llm", self.diag_calls[-1])       # 설명은 기본 상한(LLM 허용)

    def test_refresh_caps_and_dedupes(self):
        devs = ["m1", "M1"] + [f"M{i}" for i in range(2, 150)]
        r = self.client.post("/api/chat/plc/refresh", json={"session_id": "S1", "user_id": "bot",
                                                             "plc_code": "MISSSSSSSSS", "devices": devs}).json()
        self.assertTrue(r["ok"])
        self.assertEqual(len(self.gw.calls[0]), 100)
        self.assertEqual(self.gw.calls[0][0], "M1")
        r = self.client.post("/api/chat/plc/refresh", json={"session_id": "S1", "user_id": "ez",
                                                             "plc_code": "MISSSSSSSSS", "devices": ["M1"]}).json()
        self.assertEqual(r["error"], "FORBIDDEN")


class SimSetTest(unittest.TestCase):
    """2026-12-22 메인관리자 전용 시뮬레이터 값 바꾸기 — 권한·시뮬레이터 여부를 먼저 막는다"""

    def setUp(self):
        app = FastAPI()
        app.include_router(plc_chat.router, prefix="/api")
        self.client = TestClient(app)
        self.calls = []
        from app.core import sim_control as sc

        async def fake_equip(plc_code):
            return (4, None) if plc_code == "MISSSSSSSSS" else (None, "시뮬레이터 PLC가 아니라 값을 바꿀 수 없습니다.")

        async def fake_bit(equip, dev, on):
            self.calls.append(("bit", equip, dev, on))
            return {"override": None}

        async def fake_value(equip, dev, target, rate=0, scale=1.0):
            self.calls.append(("value", equip, dev, target))
            return {"override": None}

        patches = [
            mock.patch.object(plc_chat, "_fac_code_of", lambda s: "2420M011"),
            mock.patch.object(plc_chat, "_can_read", lambda u: u in ("admin", "viewer")),
            mock.patch.object(plc_chat, "_is_main_admin", lambda u: u == "admin"),
            mock.patch.object(plc_chat, "LadderDb", FakeDb),
            mock.patch.object(plc_chat, "_sim_equip", fake_equip),
            mock.patch.object(sc, "set_bit", fake_bit),
            mock.patch.object(sc, "set_value", fake_value),
        ]
        for p_ in patches:
            p_.start()
            self.addCleanup(p_.stop)

    def _set(self, **kw):
        body = {"session_id": "S1", "plc_code": "MISSSSSSSSS", "device": "m100", "action": "on", "user_id": "admin", **kw}
        return self.client.post("/api/chat/plc/sim/set", json=body).json()

    def test_main_admin_sets_bit_and_word(self):
        self.assertTrue(self._set(value=None)["ok"])       # 위젯은 비트일 때 value: null 을 보낸다
        self.assertTrue(self._set(device="D10", action="value", value=12.5)["ok"])
        self.assertEqual(self.calls, [("bit", 4, "M100", True), ("value", 4, "D10", 12.5)])

    def test_non_admin_is_refused(self):
        r = self._set(user_id="viewer")
        self.assertEqual(r["error"], "FORBIDDEN")
        self.assertEqual(self.calls, [])
        c = self.client.get("/api/chat/plc/sim/can", params={"session_id": "S1", "plc_code": "MISSSSSSSSS", "user_id": "viewer"}).json()
        self.assertFalse(c["canEdit"])

    def test_pulse_sets_then_returns(self):
        with mock.patch.object(plc_chat, "SIM_PULSE_SEC", 0):
            self.assertTrue(self._set(action="pulse_on")["ok"])
            self.assertTrue(self._set(action="pulse_off")["ok"])
        self.assertEqual(self.calls, [("bit", 4, "M100", True), ("bit", 4, "M100", False),
                                      ("bit", 4, "M100", False), ("bit", 4, "M100", True)])

    def test_timer_maps_to_collector_tags(self):
        self.assertTrue(self._set(device="T240", action="off")["ok"])
        self.assertTrue(self._set(device="C12", action="value", value=3)["ok"])
        self.assertEqual(self.calls, [("bit", 4, "TS240", False), ("value", 4, "CN12", 3)])

    def test_bad_action_and_missing_value(self):
        self.assertEqual(self._set(action="write")["error"], "BAD_REQUEST")
        self.assertEqual(self._set(action="value")["error"], "BAD_REQUEST")
        self.assertEqual(self.calls, [])

    def test_can_edit_for_admin(self):
        c = self.client.get("/api/chat/plc/sim/can", params={"session_id": "S1", "plc_code": "MISSSSSSSSS", "user_id": "admin"}).json()
        self.assertTrue(c["canEdit"])


if __name__ == "__main__":
    unittest.main()
