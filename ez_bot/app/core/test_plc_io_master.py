"""
plc_io_master(래더 말단 X/Y → I/O 마스터) 단위 테스트 — 실제 DB·PLC 없이 가짜로 돈다.
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_plc_io_master
"""
import unittest

from app.core import plc_io_master as io
from app.core.plc_ladder_db import LadderDb
from app.core.plc_diagnosis_service import diagnose_device
from app.core.test_plc_ladder import BLOCKED, PLC_CODE, PLC_ID, FakeGateway, FakeStore, diag, fake_query

POINTS = [
    {"device": "X21", "io_kind": "IN", "signal_name": "자동 준비 입력", "device_name": "근접센서 PXS-09", "contact_type": "NO",
     "voltage": "DC24V", "slot_no": "슬롯1", "module_name": "QX41", "channel": "B19", "terminal_no": "TB-I1-2",
     "cable_no": "X21", "power_group": "SMPS-1", "com_group": "슬롯1 COM", "normal_state": "ON",
     "check_note": "LED → 단자 전압 → 센서", "is_sample": 1},
    {"device": "X20E", "io_kind": "IN", "signal_name": "제어전원 ON 확인", "com_group": "슬롯1 COM", "power_group": "SMPS-1",
     "is_sample": 1},
]
M_ROWS = [{"device": "M302", "signal_name": "자동 준비", "linked_devices": "X21", "link_dir": "IN"}]


def io_query(points=POINTS):
    calls = []

    def q(sql, params):
        calls.append(params)
        if "io_kind = 'M'" in sql:
            return M_ROWS
        devs = {v for k, v in params.items() if k.startswith("d")}
        return [p for p in points if p["device"] in devs]
    q.calls = calls
    return q


def full_query(sql, params):
    """래더 가짜 DB + I/O 마스터 가짜 DB"""
    if "bot_adm_plc_io_point" in sql:
        return io_query()(sql, params)
    return fake_query(sql, params)


class RootLeavesTest(unittest.TestCase):
    def test_follows_trace_to_x(self):
        roots = io.root_leaves(diag(BLOCKED))
        devs = [(lf["kind"], (lf.get("node") or {}).get("device")) for lf, _ in roots]
        self.assertIn(("off", "X21"), devs)          # M302 를 따라 내려가 X21 에서 끝남
        self.assertIn(("on", "X20E"), devs)
        self.assertNotIn(("off", "M302"), devs)      # 추적한 M 은 말단이 아님

    def test_conclusion_prefers_io_signal(self):
        res = diag(BLOCKED)
        c = io.conclusion(res, io.root_leaves(res))
        lines = c.split("\n")
        self.assertEqual(lines[0], "결론")
        self.assertTrue(lines[1].startswith("X"))          # 현장 신호(X/Y) 먼저
        self.assertIn("— 이상 (ON 필요)", c)
        self.assertIn("M601", c)
        self.assertEqual(lines[-1], "조건이 맞지 않습니다.")
        self.assertNotIn("켜져", c)

    def test_conclusion_when_on(self):
        res = diag({**BLOCKED, "M601": {"ok": True, "on": True}})
        c = io.conclusion(res, io.root_leaves(res))
        self.assertTrue(c.startswith("결론\nM601"))
        self.assertIn(" ON\n", c)
        self.assertTrue(c.endswith("조건이 맞습니다."))

    def test_ok_rows_after_fault_rows(self):
        """2026-12-31 결론에 [정상] 조건도 — 이상 줄 다음, 현장 신호(X/Y) 먼저, 막힘·하위 릴레이·값 없음은 뺀다"""
        sigs = [{"device": "M601", "target": True, "need": None},
                {"device": "M10", "comment": "준비", "need": "on", "blocked": False, "via": None, "target": False},
                {"device": "X5", "comment": "도어", "need": "off", "blocked": False, "via": None, "target": False},
                {"device": "X6", "comment": None, "need": "on", "blocked": True, "via": None, "target": False},
                {"device": "X7", "comment": None, "need": "on", "blocked": False, "via": "M10", "target": False},
                {"device": "X8", "comment": None, "need": "on", "blocked": False, "via": None, "target": False}]
        vals = {"M10": {"ok": True, "on": True}, "X5": {"ok": True, "on": False}, "X6": {"ok": True, "on": True},
                "X7": {"ok": True, "on": True}, "X8": {"ok": False}}
        oks = io.ok_rows(sigs, vals)
        self.assertEqual(oks, ["X5(도어) OFF — 정상 (OFF 필요)", "M10(준비) ON — 정상 (ON 필요)"])
        res = diag(BLOCKED)
        c = io.conclusion(res, io.root_leaves(res), oks)
        self.assertLess(c.rindex("— 이상"), c.index("— 정상"))
        self.assertEqual(c.split("\n")[-1], "조건이 맞지 않습니다.")


class BuildIoTest(unittest.TestCase):
    def setUp(self):
        self.res = diag(BLOCKED)
        self.roots = io.root_leaves(self.res)
        self.points = io.IoMasterStore(query=io_query()).points(PLC_ID, ["X21", "X20E", "M302", "C190"])

    def test_points_only_io_and_linked_m(self):
        self.assertEqual(set(self.points), {"X21", "X20E"})
        self.assertEqual(self.points["X21"]["linked_m"], [{"device": "M302", "comment": "자동 준비"}])

    def test_blocked_items_and_text(self):
        data = io.build_io(self.res, self.roots, self.points)
        blocked = {i["device"]: i["need"] for i in data["items"] if i["blocked"]}
        self.assertEqual(blocked, {"X21": "on", "X20E": "off"})
        self.assertTrue(data["sample"])
        text = io.render_io(data)
        self.assertIn("예시 데이터", text)
        self.assertIn("단자 TB-I1-2", text)
        self.assertIn("이 신호를 쓰는 내부 신호: M302(자동 준비)", text)
        # 꺼져서 막힌 입력은 X21 하나 — 켜져서 막힌 X20E 는 COM 판단에 넣지 않는다
        self.assertEqual(len(data["hints"]), 1)
        self.assertIn("X21만 OFF라면 센서·배선", data["hints"][0])

    def test_same_com_hint(self):
        items = [{"device": d, "blocked": True, "need": "on", "point": {"com_group": "슬롯1 COM", "power_group": "P"}}
                 for d in ("X21", "X22")]
        self.assertIn("같은 COM(슬롯1 COM)", io.group_hints(items)[0])

    def test_no_section_without_registered_points(self):
        data = io.build_io(self.res, self.roots, {})
        self.assertEqual(io.render_io(data), "")
        self.assertTrue(all(not i["registered"] for i in data["items"]))

    def test_asking_x_itself(self):
        res = {"device": "X21", "comment": None, "found": False, "value": 0, "outputs": []}
        data = io.build_io(res, [], self.points)
        text = io.compose(res, "X21는 출력으로 사용되는 곳이 없습니다.", data, [])
        self.assertTrue(text.startswith("결론\nX21(자동 준비 입력) OFF\n래더가 ON하는 출력이 아니라 현장 신호"))
        self.assertIn("[I/O — 현장 점검]", text)


class ServiceIoTest(unittest.IsolatedAsyncioTestCase):
    async def test_answer_order_and_io_body(self):
        r = await diagnose_device(PLC_CODE, "M601", gateway=FakeGateway(BLOCKED), db=LadderDb(query=full_query),
                                  store=FakeStore(), max_llm=0)
        a = r["answer"]
        self.assertTrue(a.startswith("결론\n"))
        self.assertLess(a.index("[래더 — 조건]"), a.index("[I/O — 현장 점검]"))
        self.assertEqual([i["device"] for i in r["io"]["items"] if i["blocked"]], ["X21", "X20E"])

    async def test_io_failure_keeps_ladder_answer(self):
        class Boom:
            def points(self, *a):
                raise RuntimeError("db down")
        r = await diagnose_device(PLC_CODE, "M601", gateway=FakeGateway(BLOCKED), db=LadderDb(query=fake_query),
                                  store=FakeStore(), io_store=Boom(), max_llm=0)
        self.assertTrue(r["ok"])
        self.assertNotIn("[I/O", r["answer"])
        self.assertIn("M601", r["answer"])


if __name__ == "__main__":
    unittest.main()
