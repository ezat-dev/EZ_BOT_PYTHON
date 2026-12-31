import unittest

try:  # 프로젝트 안(app/core)에서 실행할 때
    from app.core.ladder_eval import (
        Values, evaluate, parse_const, needed_devices, collect_blockers, collect_unknowns, describe,
    )
    from app.core.ladder_diagnosis import (
        diagnose, render_answer, extract_device_address, collect_signals, render_signals,
    )
except ImportError:  # 파일 3개만 한 폴더에 두고 실행할 때
    from ladder_eval import (
        Values, evaluate, parse_const, needed_devices, collect_blockers, collect_unknowns, describe,
    )
    from ladder_diagnosis import (
        diagnose, render_answer, extract_device_address, collect_signals, render_signals,
    )


def C(dev, comment=None, expandable=False, edge=None):
    return {"type": "CONTACT", "device": dev, "comment": comment, "expandable": expandable, "edge": edge, "children": []}


def N(dev, comment=None, edge=None):
    return {"type": "NOT_CONTACT", "device": dev, "comment": comment, "edge": edge, "children": []}


def CMP(dev, op, const, comment=None, const_comment=None):
    return {"type": "COMPARE", "device": dev, "compareOp": op, "constValue": const,
            "comment": comment, "constComment": const_comment, "children": []}


def AND(*ch):
    return {"type": "AND", "children": list(ch)}


def OR(*ch):
    return {"type": "OR", "children": list(ch)}


class ConstTest(unittest.TestCase):
    def test_parse_const(self):
        self.assertEqual(parse_const("K10"), 10)
        self.assertEqual(parse_const("K-5"), -5)
        self.assertEqual(parse_const("H1F"), 31)
        self.assertEqual(parse_const("h1f"), 31)          # 대소문자 무시
        self.assertEqual(parse_const("E1.5"), 1.5)
        self.assertIsNone(parse_const("D1000"))
        self.assertIsNone(parse_const("T10"))
        self.assertIsNone(parse_const("C190"))


class ThreeValuedLogicTest(unittest.TestCase):
    def test_contact_and_not_contact(self):
        v = Values({"M1": 1, "M2": 0})
        self.assertIs(evaluate(C("M1"), v), True)
        self.assertIs(evaluate(C("M2"), v), False)
        self.assertIsNone(evaluate(C("M9"), v))             # 값 없음 → 모름 (OFF가 아님!)
        self.assertIs(evaluate(N("M2"), v), True)
        self.assertIs(evaluate(N("M1"), v), False)
        self.assertIsNone(evaluate(N("M9"), v))

    def test_edge_contact_is_unknown(self):
        v = Values({"M1": 1})
        self.assertIsNone(evaluate(C("M1", edge="RISING"), v))
        self.assertIsNone(evaluate(N("M1", edge="FALLING"), v))

    def test_and(self):
        v = Values({"A": 1, "B": 0})
        self.assertIs(evaluate(AND(C("A"), C("B")), v), False)
        self.assertIs(evaluate(AND(C("A"), C("A")), v), True)
        self.assertIsNone(evaluate(AND(C("A"), C("X")), v))                 # true + 모름
        self.assertIs(evaluate(AND(C("B"), C("X")), v), False)              # false가 있으면 모름이 있어도 확정

    def test_or(self):
        v = Values({"A": 1, "B": 0})
        self.assertIs(evaluate(OR(C("A"), C("B")), v), True)
        self.assertIs(evaluate(OR(C("B"), C("B")), v), False)
        self.assertIsNone(evaluate(OR(C("B"), C("X")), v))                  # false + 모름
        self.assertIs(evaluate(OR(C("A"), C("X")), v), True)                # true가 있으면 모름이 있어도 확정

    def test_compare(self):
        v = Values({"R400": 300, "D1000": 200, "D410": 40})
        self.assertIs(evaluate(CMP("R400", ">", "D1000"), v), True)
        self.assertIs(evaluate(CMP("R400", "<", "D1000"), v), False)
        self.assertIs(evaluate(CMP("D410", "<=", "K60"), v), True)          # 상수는 직접 계산
        self.assertIs(evaluate(CMP("D410", "=", "K40"), v), True)
        self.assertIs(evaluate(CMP("D410", "<>", "K40"), v), False)
        self.assertIs(evaluate(CMP("D410", ">=", "H28"), v), True)          # H28 = 40
        self.assertIsNone(evaluate(CMP("R400", ">", "D9999"), v))           # 한쪽 값 없음
        self.assertIsNone(evaluate(CMP("D410", "??", "K1"), v))             # 알 수 없는 연산자
        self.assertIs(evaluate(CMP("K1", "=", "C190"), Values({"C190": 1})), True)   # S1이 상수인 경우

    def test_not_and_pulse(self):
        v = Values({"A": 1})
        self.assertIs(evaluate({"type": "NOT", "children": [C("A")]}, v), False)
        self.assertIsNone(evaluate({"type": "NOT", "children": [C("X")]}, v))
        self.assertIsNone(evaluate({"type": "PULSE", "edge": "RISING", "children": [C("A")]}, v))

    def test_special_relays(self):
        v = Values({})
        self.assertIs(evaluate(C("SM400"), v), True)
        self.assertIs(evaluate(C("SM401"), v), False)
        self.assertIs(evaluate(C("sm401"), Values({"SM401": 1})), True)     # 응답에 값이 있으면 그 값이 우선

    def test_values_input_forms(self):
        v = Values({"m1": "1", "M2": 0.0, "M3": None})
        self.assertIs(evaluate(C("M1"), v), True)                           # 소문자 키, 문자열 숫자
        self.assertIs(evaluate(C("M2"), v), False)
        self.assertIsNone(evaluate(C("M3"), v))                             # None은 값 없음


class CollectTest(unittest.TestCase):
    def test_needed_devices_skips_constants(self):
        tree = AND(C("M130"), CMP("R400", ">", "D1000"), CMP("D410", "<=", "K60"), CMP("K1", "=", "C190"))
        self.assertEqual(needed_devices(tree), {"M130", "R400", "D1000", "D410", "C190"})

    def test_blockers_and_or(self):
        v = Values({"A": 1, "B": 0, "C": 0})
        tree = AND(C("A"), C("B"), OR(C("C"), C("A2")))
        self.assertIs(evaluate(tree, v), False)                             # B가 꺼져 있어 False
        bl = collect_blockers(tree, v)
        self.assertEqual([b["kind"] for b in bl], ["off"])
        self.assertEqual(bl[0]["node"]["device"], "B")

    def test_blockers_or_all_false(self):
        v = Values({"A": 0, "B": 0})
        bl = collect_blockers(OR(C("A"), C("B")), v)
        self.assertEqual(bl[0]["kind"], "any_of")
        self.assertEqual(len(bl[0]["options"]), 2)

    def test_unknowns(self):
        v = Values({"A": 1})
        tree = AND(C("A"), C("X"), C("P", edge="RISING"))
        self.assertIsNone(evaluate(tree, v))
        unk = collect_unknowns(tree, v)
        self.assertEqual(sorted(u["why"] for u in unk), ["no_value", "pulse"])

    def test_describe(self):
        self.assertEqual(describe(C("M130", "분당 승온 시작")), "M130(분당 승온 시작) ON")
        self.assertEqual(describe(N("M601", "유조 과열")), "M601(유조 과열) OFF")
        # 코멘트가 없는 주소는 "(코멘트 없음)"을 붙인다 (2026-10-23 결정 L5), 상수는 그대로
        self.assertEqual(describe(CMP("R400", ">", "D1000", "현재 온도")), "R400(현재 온도) > D1000 (코멘트 없음)")
        self.assertEqual(describe(CMP("R400", ">", "K50", "현재 온도")), "R400(현재 온도) > K50")
        self.assertEqual(describe(C("M5")), "M5 (코멘트 없음) ON")


# ---------------------------------------------------------------
# 가짜 소스 — 문서 2-3의 M132 예시를 그대로 옮김
#   M132 SET: SM401 AND M130 AND T10 AND (R400 > D1000)
#   M130(분당 승온 시작)은 다른 줄에서도 출력 → expandable, 조건은 M131 AND X1
#   M131은 다시 M130을 접점으로 씀 → 순환
# ---------------------------------------------------------------
class FakeSource:
    def __init__(self, devices, values):
        self.devices = devices
        self.values = values
        self.device_calls = []

    def get_device(self, plc_id, device):
        self.device_calls.append(device)
        return self.devices.get(device, {"device": device, "comment": None, "outputs": {}})

    def get_values(self, plc_id, devices):
        return {d: self.values[d] for d in devices if d in self.values}


def out(tree, cat="03_DATA.csv", section="[Title]승온", start=1, end=9, incomplete=False):
    return {"categoryName": cat, "section": section, "startStepNo": start, "endStepNo": end,
            "incomplete": incomplete, "tree": tree}


def make_fake(values):
    devices = {
        "M132": {"device": "M132", "comment": "승온 정지", "outputs": {
            "SET": [out(AND(AND(AND(C("SM401", "항상 OFF"), C("M130", "분당 승온 시작", expandable=True)),
                                C("T10", expandable=False)),
                            CMP("R400", ">", "D1000", "현재 온도")),
                        start=1017, end=1065)],
            "RST": [out(C("X20", "비상정지"), start=1070, end=1075)],
        }},
        "M130": {"device": "M130", "comment": "분당 승온 시작", "outputs": {
            "OUT": [out(AND(C("M131", "승온 준비", expandable=True), C("X1", "시작 버튼")))],
        }},
        "M131": {"device": "M131", "comment": "승온 준비", "outputs": {
            "OUT": [out(C("M130", "분당 승온 시작", expandable=True))],      # 순환
        }},
    }
    return FakeSource(devices, values)


class DiagnoseTest(unittest.TestCase):
    def test_set_blocked_and_trace_with_cycle_guard(self):
        src = make_fake({"M132": 0, "M130": 0, "M131": 0, "T10": 1, "R400": 300, "D1000": 200,
                         "X1": 0, "X20": 0})
        res = diagnose(src, 1, "M132")
        self.assertTrue(res["found"])
        set_e = [e for e in res["outputs"] if e["control_type"] == "SET"][0]
        self.assertIs(set_e["result"], False)
        devs = sorted(b["node"]["device"] for b in set_e["blockers"])
        self.assertEqual(devs, ["M130", "SM401"])                           # T10, 비교(300>200)는 성립이라 원인 아님

        m130 = [b for b in set_e["blockers"] if b["node"]["device"] == "M130"][0]
        self.assertIn("trace", m130)                                         # 꺼져 있는 내부릴레이는 한 단계 추적
        trace_dev = m130["trace"]
        self.assertEqual(trace_dev["device"], "M130")
        trace_blockers = trace_dev["outputs"][0]["blockers"]
        self.assertEqual(sorted(b["node"]["device"] for b in trace_blockers), ["M131", "X1"])

        # M131은 다시 M130(=이미 지나온 디바이스)을 접점으로 쓰므로 더 따라가지 않음
        m131 = [b for b in trace_blockers if b["node"]["device"] == "M131"][0]
        m131_trace = m131.get("trace")
        self.assertIsNotNone(m131_trace)
        for e in m131_trace["outputs"]:
            for b in e["blockers"]:
                self.assertNotIn("trace", b)
                self.assertTrue(b.get("cycle"))                              # 순환 표시가 남아야 함

    def test_depth_limit(self):
        src = make_fake({"M132": 0, "M130": 0, "M131": 0, "X1": 0})
        res = diagnose(src, 1, "M132", max_depth=0)
        set_e = [e for e in res["outputs"] if e["control_type"] == "SET"][0]
        for b in set_e["blockers"]:
            self.assertNotIn("trace", b)
        self.assertEqual(src.device_calls, ["M132"])

    def test_not_found_device(self):
        src = make_fake({})
        res = diagnose(src, 1, "X99")
        self.assertFalse(res["found"])
        self.assertIn("출력(코일)으로 사용되는 곳이 없습니다", render_answer(res))

    def test_render_contains_key_facts(self):
        src = make_fake({"M132": 0, "M130": 0, "M131": 0, "T10": 1, "R400": 300, "D1000": 200,
                         "X1": 0, "X20": 1})
        text = render_answer(diagnose(src, 1, "M132"))
        self.assertIn("M132(승온 정지)은(는) 현재 OFF입니다.", text)
        self.assertIn("SET 조건이 지금 성립하지 않습니다", text)
        self.assertIn("M130(분당 승온 시작) ON 필요 → 현재 OFF(0)", text)
        self.assertIn("M130(분당 승온 시작) 가 OFF인 이유", text)
        self.assertIn("RST 조건이 지금 성립 중입니다", text)                # X20=1
        self.assertIn("래치", text)
        self.assertIn("자기유지/순환", text)

    def test_unknown_values_are_not_treated_as_off(self):
        src = make_fake({"M132": 0})                                         # 현재값이 거의 없음
        text = render_answer(diagnose(src, 1, "M132"))
        # SM401은 고정값 0이라 SET은 False로 확정되지만, 값을 모르는 M130/T10/비교는 원인으로 단정하지 않음
        self.assertIn("SM401", text)
        self.assertNotIn("M130(분당 승온 시작) ON 필요", text)
        self.assertNotIn("T10 ON 필요", text)

    def test_incomplete_note(self):
        devices = {"M5": {"device": "M5", "comment": None, "outputs": {
            "OUT": [out(C("X1"), incomplete=True)]}}}
        src = FakeSource(devices, {"M5": 0, "X1": 1})
        text = render_answer(diagnose(src, 1, "M5"))
        self.assertIn("조건이 성립 중입니다", text)
        self.assertIn("이중 코일", text)
        self.assertIn("불완전", text)

    def test_device_on_message(self):
        devices = {"M5": {"device": "M5", "comment": None, "outputs": {"OUT": [out(C("X1"))]}}}
        src = FakeSource(devices, {"M5": 1, "X1": 1})
        text = render_answer(diagnose(src, 1, "M5"))
        self.assertIn("현재 ON입니다.", text)
        self.assertNotIn("이중 코일", text)                                   # 이미 켜져 있으면 안 붙임


class SignalListTest(unittest.TestCase):
    """관련 신호 "주소(코멘트) = 값" 목록 — PLC 입출력 확인 답변의 첫 칸 (2026-11-26)"""

    def _res(self):
        src = make_fake({"M132": 0, "M130": 0, "M131": 0, "T10": 1, "R400": 300, "D1000": 200,
                         "X1": 0, "X20": 0})
        return diagnose(src, 1, "M132")

    def test_collect_order_groups_and_blocked(self):
        sigs, more = collect_signals(self._res())
        self.assertEqual(more, 0)
        by = {s["device"]: s for s in sigs}
        self.assertTrue(sigs[0]["target"])
        self.assertEqual(sigs[0]["device"], "M132")
        # 대상 줄의 접점·비교 주소가 모두 들어간다 (상수는 빠진다)
        for d in ("SM401", "M130", "T10", "R400", "D1000", "X20"):
            self.assertIn(d, by)
        self.assertTrue(by["M130"]["blocked"])
        self.assertTrue(by["SM401"]["blocked"])
        self.assertFalse(by["T10"]["blocked"])                               # 성립 중인 조건은 막힘 아님
        self.assertEqual(by["M130"]["need"], "on")
        self.assertEqual(by["T10"]["group"], "TC")
        self.assertEqual(by["SM401"]["group"], "SM")
        # 추적한 하위 디바이스(M130)의 막힌 원인 — via 로 표시
        self.assertEqual(by["X1"]["via"], "M130")
        self.assertTrue(by["X1"]["blocked"])
        # 같은 주소는 한 번만
        self.assertEqual(len(sigs), len({s["device"] for s in sigs}))

    def test_render_marks_and_values(self):
        sigs, more = collect_signals(self._res())
        values = {"M132": {"ok": True, "on": False}, "M130": {"ok": True, "on": False},
                  "T10": {"ok": True, "on": True, "current": 12}, "R400": {"ok": True, "value": 300},
                  "X1": {"ok": True, "on": False}}
        text = render_signals(sigs, values, more)
        self.assertIn("대상: M132(승온 정지) = OFF", text)
        self.assertIn("[이상] M130(분당 승온 시작) = OFF — ON 필요", text)
        self.assertIn("[정상] T10 (코멘트 없음) = ON, 현재값 12", text)
        self.assertIn("R400(현재 온도) = 300", text)
        self.assertIn("[이상] X1(시작 버튼) = OFF — ON 필요 (M130의 조건)", text)
        self.assertIn("SM401(항상 OFF) = 값 없음", text)                      # 값을 못 받으면 "값 없음"
        # 2026-12-31: [이상] 먼저, [정상]은 그다음 — 같은 표시 안에서는 종류 순서(X → Y → M → T/C → D)
        self.assertLess(text.index("[이상] X1"), text.index("[이상] M130"))
        self.assertLess(text.rindex("  [이상]"), text.index("  [정상]"))
        self.assertIn("· 입력", text)
        # 머리(대상 줄)와 첫 신호 사이에 문제신호 이력 줄
        text2 = render_signals(sigs, values, more, ["문제신호 이력 (출력 M132 기준)", "  M132 OFF — 12-31 09:00부터 (5분째)"])
        self.assertLess(text2.index("대상:"), text2.index("문제신호 이력"))
        self.assertLess(text2.index("문제신호 이력"), text2.index("[이상] X1"))

    def test_limit(self):
        sigs, more = collect_signals(self._res(), limit=3)
        self.assertEqual(len(sigs), 3)
        self.assertGreater(more, 0)
        self.assertIn(f"… 외 {more}개", render_signals(sigs, {}, more))


class CheckStepsTest(unittest.TestCase):
    """차근차근 점검 순서 — 대상 줄의 막힌 조건 먼저, 그다음 추적한 릴레이의 막힌 조건 (2026-11-30)"""

    def _steps(self, vals, device="M132"):
        from app.core.ladder_diagnosis import build_check_steps
        return build_check_steps(diagnose(make_fake(vals), 1, device))

    def test_order_target_rung_first_then_relay_conditions(self):
        steps = self._steps({"M132": 0, "M130": 0, "M131": 0, "T10": 1, "R400": 300, "D1000": 200, "X1": 0, "X20": 0})
        self.assertEqual([s["no"] for s in steps], list(range(1, len(steps) + 1)))
        devs = [s["device"] for s in steps]
        self.assertIn("M130", devs)
        self.assertIn("X1", devs)
        self.assertLess(devs.index("X1"), devs.index("M130"))          # 2026-12-31: 원천 신호(X) 먼저 → 그것으로 만들어지는 릴레이
        self.assertEqual(len(devs), len(set(devs)))                    # 같은 주소는 한 번만
        m130 = steps[devs.index("M130")]
        x1 = steps[devs.index("X1")]
        self.assertEqual(m130["kind"], "relay")
        self.assertEqual(m130["level"], 0)
        self.assertEqual((x1["via"], x1["level"], x1["group"]), ("M130", 1, "X"))
        self.assertIn("ON 필요, 지금 OFF", x1["text"])
        self.assertIn("스위치", x1["hint"])          # 2026-12-15: 코멘트별 안내 (physical_hint)
        self.assertTrue(all(s["kind"] != "final" for s in steps))
        # 2026-12-22: 화면용 구조 — 주소·코멘트·필요/지금을 따로
        item = x1["detail"]["items"][0]
        self.assertEqual((x1["detail"]["mode"], item["dev"], item["need"], item["now"]), ("one", "X1", "ON", "OFF"))
        for s in steps:
            d = s.get("detail")
            if d and d["mode"] == "any":
                self.assertTrue(all(isinstance(o, list) and o for o in d["options"]))

    def test_no_blocker_ends_with_final_step(self):
        steps = self._steps({"M132": 1, "M130": 1, "M131": 1, "T10": 1, "R400": 300, "D1000": 200,
                             "X1": 1, "X20": 0, "SM401": 1})
        self.assertEqual(steps[-1]["kind"], "final")
        self.assertIn("배선", steps[-1]["hint"])

    def test_reset_condition_is_a_step(self):
        steps = self._steps({"M132": 0, "M130": 1, "M131": 1, "T10": 1, "R400": 300, "D1000": 200,
                             "X1": 1, "X20": 1, "SM401": 1})
        self.assertEqual(steps[0]["kind"], "reset")                    # X20(비상정지)가 끄고 있다
        self.assertIn("X20", steps[0]["devices"])

    def test_external_signal(self):
        steps = self._steps({"X1": 0}, device="X1")
        self.assertEqual([s["kind"] for s in steps], ["external"])


class AddressTest(unittest.TestCase):
    def test_extract(self):
        self.assertEqual(extract_device_address("M302 왜 안 켜져?"), "M302")
        self.assertEqual(extract_device_address("M302가 안 켜져요"), "M302")   # 조사 바로 붙은 경우
        self.assertEqual(extract_device_address("x1f 신호 확인"), "X1F")
        self.assertEqual(extract_device_address("SM400 상태"), "SM400")
        self.assertEqual(extract_device_address("D1000 값이 이상해"), "D1000")
        self.assertIsNone(extract_device_address("히터 일괄 ON 왜 안돼?"))
        self.assertIsNone(extract_device_address("ON OFF 상태 알려줘"))
        self.assertIsNone(extract_device_address("침탄2실 온도 저하 알람"))
        self.assertIsNone(extract_device_address(""))
        self.assertIsNone(extract_device_address(None))


if __name__ == "__main__":
    unittest.main(verbosity=2)

class PhysicalHintTest(unittest.TestCase):
    """2026-12-15: 실제 신호(X/Y) 점검 안내는 코멘트를 보고 기기 종류별로"""

    def test_by_comment(self):
        from app.core.ladder_diagnosis import physical_hint as h
        self.assertIn("리밋 스위치", h("X82", "ent DOORCLOSE LS"))
        self.assertIn("리밋 스위치", h("X82", "도어LS"))                 # 한글 바로 뒤 약어
        self.assertIn("센서", h("X98", "TRAY in F'CE    PH(low)"))
        self.assertIn("화염", h("X0A3", "ent DOORPILOT   FLAME ON"))
        self.assertIn("솔레노이드", h("Y101", "ent DOOROPEN SV"))
        self.assertIn("접촉기", h("Y111", "ENTRANCEROLLER  FWD MS"))
        self.assertIn("열동계전기", h("X60", "세척기_진공펌프트립"))
        self.assertIn("비상정지", h("X10", "비상정지 PB"))
        # 켜져서 막는 출력(인터록)은 "지금 동작 중인지"
        self.assertIn("동작 중인지", h("Y111", "ENTRANCEROLLER  FWD MS", "off"))
        self.assertIn("모터·접촉기 출력", h("Y111", "ENTRANCEROLLER  FWD MS", "off"))

    def test_default_and_non_io(self):
        from app.core.ladder_diagnosis import physical_hint as h, CHECK_HINTS
        self.assertEqual(h("X20", ""), CHECK_HINTS["X"])
        self.assertEqual(h("X5", "PHASE ALSO"), CHECK_HINTS["X"])        # PH·LS가 낱말 안에 있으면 아님
        self.assertIsNone(h("M130", "자동운전"))
