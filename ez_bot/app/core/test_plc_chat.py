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


if __name__ == "__main__":
    unittest.main()
