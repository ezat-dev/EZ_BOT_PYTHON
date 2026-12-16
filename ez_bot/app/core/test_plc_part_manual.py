"""plc_part_manual 단위 테스트 — DB·Chroma·LLM 없이 (python -X utf8 -m unittest app.core.test_plc_part_manual)"""
import unittest

from app.core import plc_part_manual as pm

UDC = {"id": 49, "filename": "UDC3500 Product Manual_2007_User's manual.pdf", "category": "온도조절계", "model": "UDC3500"}
BK = {"id": 14, "filename": "차단기_BK63H_카탈로그.pdf", "category": "차단기", "model": "BK63H"}
ABS = {"id": 13, "filename": "차단기_ABS_카탈로그.pdf", "category": "차단기", "model": "ABS"}

# I/O도면 조각 (글, 쪽 0부터, file_id)
IO = [
    ("XE098 TO : PLC DI CARD\n(UDC3500)\nF'CE TEMP. CONTROLLER ALARM", 0, "201"),          # 배선도 — 주소 1개
    ("X040\nX041\nX042\nX043\nXE098\nX044", 3, "202"),                                    # PLC 카드 — 주소 여럿
    ("CB G22\nABS53/50A\nRG22", 5, "203"),                                                # 동력 — 주소 없음
]
IO_NAMES = {"201": "M524-E1-204.pdf", "202": "M524-E1-400.pdf", "203": "M524-E2-203.pdf"}

TROUBLE = ("7.6 Controller Failure Symptoms. Possible cause: input failure. "
           "Corrective action: check the thermocouple wiring and replace the sensor if open.")
WARRANTY = "WARRANTY/REMEDY Honeywell warrants goods of its manufacture as being free of defective materials."
SPEC = "BK63H 형명체계 프레임 63 10kA 극수 1P 2P 3P"


class FakeStore:
    def __init__(self, rows=None):
        self.rows = dict(rows or {})
        self.saved = []

    def get(self, key):
        return self.rows.get(key)

    def touch(self, row_id):
        pass

    def save(self, key, file_ids, symptom, lines):
        self.saved.append((key, sorted(file_ids), symptom, lines))
        self.rows[key] = {"id": len(self.saved), "found": 1 if lines else 0, "answer": "\n".join(lines)}


def chunks(file_id):
    return {49: [(WARRANTY, 1), (TROUBLE, 323)], 14: [(SPEC, 15)], 13: []}[file_id]


class ModelTest(unittest.TestCase):
    def test_model_from_filename(self):
        self.assertEqual(pm.model_of({"filename": "차단기_BK63H_카탈로그.pdf", "category": "차단기"}), "BK63H")
        self.assertEqual(pm.model_of({"filename": "온도조절계_DB650_PID제어매뉴얼.pdf", "category": "온도조절계"}), "DB650")
        self.assertEqual(pm.model_of({"filename": "Quick Start Guide for UDC 3500_Operation manual.pdf",
                                      "category": "온도조절계"}), "UDC3500")
        self.assertEqual(pm.model_of({"filename": "x.pdf", "product_name": "UT35A", "category": "온도조절계"}), "UT35A")
        # 파일 이름 형식이 우선, 설명 글인 product_name 은 쓰지 않는다
        self.assertEqual(pm.model_of({"filename": "차단기_ABS_매뉴얼.pdf", "product_name": "UT35A", "category": "차단기"}), "ABS")
        self.assertIsNone(pm.model_of({"filename": "설명서.pdf", "product_name": "가열로 온도조절기 설명", "category": "온도조절계"}))

    def test_model_in_text(self):
        self.assertTrue(pm.model_in_text("ABS", "CB 01\nABS203C/250A"))
        self.assertFalse(pm.model_in_text("ABS", "SCR 1-1 ABNORMAL\nENABS"))
        self.assertTrue(pm.model_in_text("UDC3500", "(UDC 3500)"))
        # 여러 모델을 쉼표로: 온도조절계_UT100,130_매뉴얼.pdf
        self.assertEqual(pm.models_of("UT100,130"), ["UT100", "UT130"])
        self.assertTrue(pm.model_in_text("UT100,130", "6 UT130-RN/A/RS TEMPERATURE CONTROLLER"))
        self.assertFalse(pm.model_in_text("UT100,130", "UT35A"))

    def test_category_of_comment(self):
        self.assertEqual(pm.category_of_comment("열매체유히터 차단기강제트립"), "차단기")
        self.assertEqual(pm.category_of_comment("F'CE TEMP. CONTROLLER ALARM"), "온도조절계")
        self.assertIsNone(pm.category_of_comment("DOOR CLOSE"))


class PickTest(unittest.TestCase):
    def setUp(self):
        self.pages = pm._pages(IO)

    def test_drawing_page_with_model_first(self):
        r = pm.pick_manuals("XE098", "온도 이상", self.pages, [UDC, BK], IO_NAMES)
        self.assertEqual([m["id"] for m in r["manuals"]], [49])
        self.assertIn("M524-E1-204.pdf 1쪽", r["how"])

    def test_comment_category_needs_model_in_drawing(self):
        # 차단기 코멘트 → 차단기 매뉴얼 중 도면에 모델이 나오는 ABS만 (BK63H는 이 도면에 없다)
        r = pm.pick_manuals("Y263", "히터 차단기강제트립", self.pages, [UDC, BK, ABS], IO_NAMES)
        self.assertEqual([m["id"] for m in r["manuals"]], [13])

    def test_no_guess(self):
        self.assertIsNone(pm.pick_manuals("Y263", "히터 차단기강제트립", self.pages, [UDC, BK], IO_NAMES))
        self.assertIsNone(pm.pick_manuals("X100", "DOOR CLOSE", self.pages, [UDC, BK, ABS], IO_NAMES))


class WireLabelTest(unittest.TestCase):
    def test_wire_labels_map_to_plc_address(self):
        from app.core.plc_io_doc import line_keys
        self.assertIn(("X", 0x0B0), line_keys("XE0B0"))          # BCF#4 배선 표기
        self.assertIn(("Y", 0x263), line_keys("YG263"))          # VW#2 배선 표기
        self.assertIn(("X", 0x0B0), line_keys("X0B0XE0B0") | line_keys("X0B0"))
        self.assertEqual(line_keys("X1A0"), {("X", 0x1A0)})      # 보통 주소는 그대로 (기호로 보지 않음)
        self.assertEqual(line_keys("YELLOW XS10"), set())

    def test_pick_by_wire_label_page(self):
        pages = pm._pages([("TO : PLC DI CARD\nXE0B0\nXE0B1\n(UT35A-001, YOKOGAWA)", 0, "9")])
        ut = {"id": 156, "filename": "온도조절계_UT35A_메뉴얼.pdf", "category": "온도조절계", "model": "UT35A"}
        r = pm.pick_manuals("X0B0", "F'CE tempDOWN", pages, [ut], {"9": "M524-E1-202.pdf"})
        self.assertEqual([m["id"] for m in r["manuals"]], [156])

    def test_no_comment_no_manual(self):
        r = pm.lookup(13, [{"device": "XE098", "comment": None, "need": "off"}], store=FakeStore(),
                      llm=lambda *a, **k: self.fail("LLM 호출하면 안 됨"), io_chunks=IO, io_names=IO_NAMES,
                      manuals=[UDC], chunk_reader=chunks)
        self.assertEqual(r["entries"], [])


class PassageTest(unittest.TestCase):
    def test_action_passage_beats_warranty(self):
        ps = pm.action_passages({49: chunks(49)}, ["TEMP"], {49: UDC["filename"]})
        self.assertEqual([p["page"] for p in ps], [324])

    def test_spec_only_has_none(self):
        self.assertEqual(pm.action_passages({14: chunks(14)}, ["차단기"], {}), [])


class ValidateTest(unittest.TestCase):
    PS = [{"file": "a.pdf", "page": 324, "text": TROUBLE}]

    def test_none(self):
        self.assertEqual(pm.validate_actions("없음", self.PS), [])

    def test_keeps_lines_with_real_page(self):
        out = pm.validate_actions("- 열전대 배선을 점검합니다 (324쪽)\n- 지어낸 조치 (999쪽)\n- 쪽 없음 조치", self.PS)
        self.assertEqual(out, ["열전대 배선을 점검합니다 (324쪽)"])

    def test_strips_labels_and_generic(self):
        out = pm.validate_actions("- 조치 내용 — 열전대 단선 여부를 확인합니다 (324쪽)\n"
                                  "- XE0B0 신호 켜져 있음 — 입력 배선을 점검합니다 (324쪽)\n"
                                  "- 직접 점검은 전문가에게 맡기십시오 (324쪽)", self.PS)
        self.assertEqual(out, ["열전대 단선 여부를 확인합니다 (324쪽)", "입력 배선을 점검합니다 (324쪽)"])

    def test_p_dot_format(self):
        self.assertEqual(pm.validate_actions("- 센서를 교체합니다 (p.324)", self.PS), ["센서를 교체합니다 (324쪽)"])


class LookupTest(unittest.TestCase):
    ITEMS = [{"device": "XE098", "comment": "F'CE TEMP. CONTROLLER ALARM", "need": "off"}]

    def run_lookup(self, store, llm, allow=True):
        return pm.lookup(13, self.ITEMS, allow_llm=allow, store=store, llm=llm, io_chunks=IO, io_names=IO_NAMES,
                         manuals=[UDC, BK], chunk_reader=chunks)

    def test_llm_then_cache(self):
        calls = []
        llm = lambda prompt, session_id=None: calls.append(prompt) or "- 열전대 배선을 점검합니다 (324쪽)"
        store = FakeStore()
        r = self.run_lookup(store, llm)
        self.assertEqual(len(calls), 1)
        self.assertIn("Corrective action", calls[0])
        self.assertEqual(r["entries"][0]["actions"], ["열전대 배선을 점검합니다 (324쪽)"])
        text = pm.render(r)
        self.assertIn("[부품매뉴얼 — 조치 내용]", text)
        self.assertIn("UDC3500 Product Manual", text)
        r2 = self.run_lookup(store, llm)          # 두 번째는 저장된 판정
        self.assertEqual(len(calls), 1)
        self.assertEqual(r2["entries"][0]["actions"], ["열전대 배선을 점검합니다 (324쪽)"])

    def test_llm_says_none_attaches_nothing_and_is_saved(self):
        calls = []
        llm = lambda prompt, session_id=None: calls.append(1) or "없음"
        store = FakeStore()
        self.assertEqual(pm.render(self.run_lookup(store, llm)), "")
        self.assertEqual(store.saved[0][3], [])
        self.run_lookup(store, llm)
        self.assertEqual(len(calls), 1)

    def test_no_llm_marks_pending(self):
        store = FakeStore()
        r = self.run_lookup(store, lambda *a, **k: self.fail("LLM 호출하면 안 됨"), allow=False)
        self.assertTrue(r["pending"])
        self.assertEqual(r["entries"], [])
        self.assertEqual(store.saved, [])

    def test_no_action_passage_skips_llm(self):
        items = [{"device": "Y263", "comment": "차단기강제트립", "need": "off"}]
        io = IO + [("Y263\nBK63H/3PB2A", 7, "204")]
        store = FakeStore()
        r = pm.lookup(14, items, store=store, llm=lambda *a, **k: self.fail("LLM 호출하면 안 됨"),
                      io_chunks=io, io_names=IO_NAMES, manuals=[UDC, BK], chunk_reader=chunks)
        self.assertEqual(r["entries"], [])
        self.assertEqual(store.saved[0][3], [])


if __name__ == "__main__":
    unittest.main()
