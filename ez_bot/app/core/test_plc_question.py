"""
plc_question.py 단위 테스트 — 일반 채팅에서 PLC 질문 알아보기. DB·진단은 가짜.
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_plc_question
"""
import unittest

from app.core import plc_question as pq

PLC = {"id": 1, "plc_code": "MISSSSSSSSS", "plc_name": "테스트", "instr_set": "MELSEC_Q"}


class FakeDb:
    outputs = {"M132", "M601"}
    comments = {"M132": "승온 정지", "X20E": None, "R400": "현재 온도"}

    def plcs_for_facility(self, fac):
        return [PLC] if fac == "2420M011" else []

    def _devices_having_outputs(self, plc_id, devs):
        return {d for d in devs if d in self.outputs}

    def get_comments(self, plc_id, devs):
        return {d: self.comments[d] for d in devs if self.comments.get(d)}

    def search_devices(self, plc_id, keyword, limit=20):
        return [{"device": "Y40", "comment": "컨베이어 모터 운전", "output_count": 1},
                {"device": "X0D", "comment": "컨베이어 모터 과부하", "output_count": 0}] if "모터" in keyword else []

    def device_usage(self, plc_id, dev, limit=30):
        if dev == "M132":
            return {"driven": [{"control_type": "SET", "section": "승온", "file_name": "03_DATA.csv", "start_step_no": 1017}],
                    "used_by": [{"device": "M130", "comment": None, "control_type": "RST", "section": "승온",
                                 "file_name": "03_DATA.csv"}], "used_by_total": 1}
        if dev == "X20":                                  # 코멘트·출력 없음, 조건으로만 쓰임
            return {"driven": [], "used_by": [{"device": "M302", "comment": "1존 히터 ON 지령", "control_type": "RST",
                                               "section": "히터 제어", "file_name": "01_MAIN.csv"}], "used_by_total": 1}
        return {"driven": [], "used_by": [], "used_by_total": 0}


class DetectTest(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(pq.detect_address("M132 왜 안 켜져?"), "M132")
        self.assertEqual(pq.detect_address("m601이 안켜지는 이유"), "M601")
        self.assertEqual(pq.detect_address("X20E 꺼져 있는데 원인 알려줘"), "X20E")
        self.assertEqual(pq.detect_address("M601 조건 보여줘"), "M601")

    def test_negative(self):
        self.assertIsNone(pq.detect_address("M132 코멘트가 뭐야"))              # 의도 낱말 없음
        self.assertIsNone(pq.detect_address("2420M011 설비 알람 왜 떴어?"))     # 설비코드 안의 M011 은 주소가 아님
        self.assertIsNone(pq.detect_address("오늘 로트 몇 개야?"))
        self.assertIsNone(pq.detect_address("온도가 왜 이렇게 높아?"))          # 주소 없음


class DescribeDetectTest(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(pq.detect_describe("X20 은 뭐야?"), "X20")
        self.assertEqual(pq.detect_describe("M302 역할이 뭐예요"), "M302")
        self.assertEqual(pq.detect_describe("Y21D 무슨 신호야"), "Y21D")
        self.assertEqual(pq.detect_describe("M132 코멘트가 뭐야"), "M132")

    def test_diagnosis_words_win(self):
        self.assertIsNone(pq.detect_describe("M132 왜 안 켜져?"))
        self.assertIsNone(pq.detect_describe("X20 뭐야 왜 꺼져"))

    def test_negative(self):
        self.assertIsNone(pq.detect_describe("오늘 알람 뭐야?"))
        self.assertIsNone(pq.detect_describe("2420M011 설비가 뭐야"))
        self.assertIsNone(pq.detect_describe("M132"))                            # 낱말 없음


class AnswerTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def diagnose(**kw):
            self.calls.append(kw)
            return {"ok": True, "answer": "판정 근거", "ladder": {"outputs": {"SET": [1]}}}
        self.diagnose = diagnose

    def ask(self, q, user="bot", fac="2420M011"):
        return pq.answer_plc_question(fac, q, user, "S1", db=FakeDb(), can_read=lambda u: u == "bot",
                                      diagnose=self.diagnose)

    def test_diagnoses_known_address(self):
        r = self.ask("M132 왜 안 켜져?")
        self.assertIn("판정 근거", r["answer"])
        self.assertEqual(r["plc"], {"plcCode": "MISSSSSSSSS", "device": "M132", "label": "M132(승온 정지)", "hasLadder": True})
        self.assertEqual(self.calls[0]["plc_code"], "MISSSSSSSSS")

    def test_comment_only_address_is_accepted(self):
        self.assertIsNotNone(self.ask("R400 왜 안 켜져?"))                       # 출력은 없지만 코멘트가 있는 주소

    def test_unknown_address_falls_through(self):
        self.assertIsNone(self.ask("M999 왜 안 켜져?"))                          # 이 설비 PLC에 없는 주소 → 일반 채팅
        self.assertIsNone(self.ask("M132 왜 안 켜져?", fac="OTHER"))             # 이 설비에 PLC 없음
        self.assertEqual(self.calls, [])

    def test_no_permission_explains_without_diagnosis(self):
        r = self.ask("M132 왜 안 켜져?", user="ez")
        self.assertIn("권한", r["answer"])
        self.assertIsNone(r["plc"])
        self.assertEqual(self.calls, [])


class DescribeAnswerTest(AnswerTest):
    def test_describe_output_device(self):
        r = self.ask("M132 뭐야?")
        self.assertIn("M132(승온 정지)", r["answer"])
        self.assertIn("내부 릴레이", r["answer"])
        self.assertIn("SET — 03_DATA.csv · 승온", r["answer"])
        self.assertIn("M130 (코멘트 없음) RST", r["answer"])
        self.assertTrue(r["plc"]["hasLadder"])
        self.assertEqual(self.calls, [])                                        # 진단(값 읽기)은 안 한다

    def test_describe_input_used_only_as_condition(self):
        r = self.ask("X20 은 뭐야?")
        self.assertIn("입력(외부 기기 → PLC)", r["answer"])
        self.assertIn("PLC 바깥 기기", r["answer"])
        self.assertIn("M302(1존 히터 ON 지령) RST", r["answer"])
        self.assertIsNone(r["plc"])                                             # 래더(출력)가 없으니 래더 보기 버튼 없음

    def test_describe_unknown_and_permission(self):
        self.assertIsNone(self.ask("M999 뭐야?"))
        r = self.ask("M132 뭐야?", user="ez")
        self.assertIn("권한", r["answer"])
        self.assertIsNone(r["plc"])


if __name__ == "__main__":
    unittest.main()


class KeywordTest(unittest.TestCase):
    """주소 없는 증상 질문 — "모터가 안돌아" → 코멘트에서 주소 후보 (2026-11-30)"""

    def ask(self, q, user="bot", fac="2420M011"):
        return pq.answer_plc_question(fac, q, user, "S1", db=FakeDb(), can_read=lambda u: u == "bot",
                                      diagnose=lambda **kw: self.fail("진단하면 안 됨"))

    def test_symptom_question_gives_candidates(self):
        r = self.ask("모터가 안돌아")
        self.assertEqual([c["device"] for c in r["candidates"]], ["Y40", "X0D"])
        self.assertEqual(r["candidates"][0]["plcCode"], PLC["plc_code"])
        self.assertTrue(r["candidates"][0]["hasLadder"])
        self.assertIn("'모터' 관련 주소", r["answer"])

    def test_not_symptom_or_not_equipment_is_not_plc(self):
        self.assertIsNone(self.ask("모터 동작 원리 알려줘"))       # 증상이 아니다
        self.assertIsNone(self.ask("오늘 생산량이 왜 안 나와"))      # 설비 낱말이 없다
        self.assertIsNone(self.ask("모터가 안돌아", fac="NOPE"))     # PLC 없는 설비

    def test_no_permission(self):
        r = self.ask("모터가 동작 안 해", user="guest")
        self.assertNotIn("candidates", r)
        self.assertIn("권한", r["answer"])

    def test_nothing_found(self):
        r = self.ask("펌프가 안돌아")
        self.assertNotIn("candidates", r)
        self.assertIn("찾지 못했습니다", r["answer"])


class SeveralPlcTest(unittest.TestCase):
    """같은 주소가 설비의 여러 PLC에 있을 때 — 배치로 Y100 (TF#2·BCF#4) (2026-12-15)"""
    TF = {"id": 5, "plc_code": "BATCH-01-TF", "plc_name": "배치로 TF#2"}
    BCF = {"id": 13, "plc_code": "BATCH-01-BCF", "plc_name": "배치로 BCF#4"}

    class Db(FakeDb):
        def plcs_for_facility(self, fac):
            return [SeveralPlcTest.TF, SeveralPlcTest.BCF] if fac == "BATCH-01" else []

        def _devices_having_outputs(self, plc_id, devs):
            return {d for d in devs if d == "Y100" or (d == "Y263" and plc_id == 13)}

        def get_comments(self, plc_id, devs):
            c = {13: {"Y100": "ent DOORCLOSE SV"}}.get(plc_id, {})
            return {d: c[d] for d in devs if d in c}

        def device_usage(self, plc_id, dev, limit=30):
            return {"driven": [], "used_by": [], "used_by_total": 0}

    def setUp(self):
        self.calls = []

    def ask(self, q, user="bot"):
        return pq.answer_plc_question("BATCH-01", q, user, "S1", db=self.Db(), can_read=lambda u: u == "bot",
                                      diagnose=lambda **kw: self.calls.append(kw) or {"ok": True, "answer": "판정", "ladder": {}})

    def test_diagnosis_asks_which_plc(self):
        r = self.ask("Y100 왜 안 켜져?")
        self.assertEqual(self.calls, [])                                        # 임의로 진단하지 않는다
        self.assertIn("2대", r["answer"])
        self.assertEqual([c["plcCode"] for c in r["candidates"]], ["BATCH-01-TF", "BATCH-01-BCF"])
        self.assertEqual(r["candidates"][1]["label"], "Y100(ent DOORCLOSE SV) · 배치로 BCF#4")

    def test_describe_lists_each_plc(self):
        r = self.ask("Y100 뭐야?")
        self.assertIn("배치로 TF#2", r["answer"])
        self.assertIn("배치로 BCF#4", r["answer"])
        self.assertIsNone(r.get("candidates"))

    def test_single_plc_still_diagnoses(self):
        self.ask("Y263 왜 안 켜져?")
        self.assertEqual(self.calls[0]["plc_code"], "BATCH-01-BCF")

    def test_permission(self):
        r = self.ask("Y100 왜 안 켜져?", user="ez")
        self.assertIn("권한", r["answer"])
        self.assertIsNone(r.get("candidates"))
