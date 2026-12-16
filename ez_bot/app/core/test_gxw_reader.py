"""
gxw_reader 단위 테스트 — 실제 .gxw 없이, 프로그램·코멘트 바이트를 직접 만들어 확인한다.
실제 파일(1001PLC.gxw) 대조는 GX Works2 CSV 내보내기와 4,003줄 모두 같음을 2026-11-28 에 확인했다.
실행: python -m unittest app.core.test_gxw_reader
"""
import struct
import unittest

from app.core import gxw_reader as g


def fr(*body) -> bytes:
    b = bytes(body)
    n = len(b) + 2
    return bytes([n]) + b + bytes([n])


def text_frame(kind, steps, text) -> bytes:
    return fr(kind, steps, *text.encode("cp949"))


def program(*frames) -> bytes:
    return b"\x01\x00" + b"\x00" * 20 + b"\xff\xff\xff\xff" + b"".join(frames) + b"\x00" * 8


def rows(p):
    return [(r[0], r[1], r[2], r[3], r[6]) for r in p.rows]


class UniqueCodeTest(unittest.TestCase):
    def _p(self, name):
        return g.parse_program(name, program(fr(0x00), fr(0x9C, 0x0F)))

    def test_collision_uses_full_name(self):
        # 실제 VW#2 프로젝트: '1MAIN'(본 프로그램) + 'MAIN'(명령 1개) → 둘 다 MAIN 이면 덮어쓴다
        ps = [self._p(n) for n in ("1MAIN", "2DATA", "MAIN")]
        self.assertEqual(g.unique_category_codes(ps), ["1MAIN", "DATA", "MAIN"])

    def test_no_collision_keeps_short_codes(self):
        ps = [self._p(n) for n in ("01_MAIN", "07_DATA", "09_ALARM")]
        self.assertEqual(g.unique_category_codes(ps), ["MAIN", "DATA", "ALARM"])

    def test_identical_names_get_number(self):
        ps = [self._p(n) for n in ("MAIN", "MAIN")]
        self.assertEqual(g.unique_category_codes(ps), ["MAIN", "MAIN_2"])


class ProgramTest(unittest.TestCase):
    def test_basic_rung_with_statement_and_steps(self):
        data = program(
            text_frame(0x80, 8, "[Title]제어"),
            fr(0x00), fr(0x9C, 0x0F),            # LD X0F
            fr(0x0C), fr(0x9C, 0x0E, 0x02),      # AND X20E
            fr(0x0D), fr(0x90, 0xC9),            # ANI M201
            fr(0x20), fr(0x90, 0x6E),            # OUT M110
        )
        p = g.parse_program("01_MAIN", data)
        self.assertEqual(rows(p), [
            ("0", "[Title]제어", "", "", ""),
            ("8", "", "LD", "X0F", ""),
            ("9", "", "AND", "X20E", ""),
            ("10", "", "ANI", "M201", ""),
            ("11", "", "OUT", "M110", ""),
        ])
        self.assertEqual(p.category_code, "MAIN")
        self.assertEqual(p.instruction_count, 4)

    def test_timer_out_with_constant_and_multi_operand_rows(self):
        data = program(
            fr(0x00), fr(0x91, 0x90, 0x01),                  # LD SM400
            fr(0x21, 0x04), fr(0xC2, 0x52, 0x03), fr(0xE8, 0x64),   # OUT T850 K100 (4스텝)
            fr(0x4C, 0x02, 0x00), fr(0xE8, 0xFF, 0xFF), fr(0xA8, 0xCC, 0x01),  # MOV K-1 D460
        )
        p = g.parse_program("MAIN", data)
        self.assertEqual(rows(p), [
            ("0", "", "LD", "SM400", ""),
            ("1", "", "OUT", "T850", ""),
            ("", "", "", "K100", ""),
            ("5", "", "MOV", "K-1", ""),
            ("", "", "", "D460", ""),
        ])

    def test_compare_and_modifiers(self):
        data = program(
            fr(0x40, 0x04, 0x01, 0x10), fr(0xE8, 0x00), fr(0xF1, 0x04), fr(0x90, 0x59, 0x02),  # LD<> K0 K4M601
            fr(0x40, 0x03, 0x0E, 0x11), fr(0xEC, *struct.pack("<f", 0.5)), fr(0xAF, 0x5A),     # ANDE> E0.5 R90
            fr(0x0C), fr(0xF2, 0x00), fr(0xA8, 0xEC, 0x03),                                   # AND D1004.0
            fr(0x4C, 0x05, 0x06), fr(0xF0, 0x02), fr(0xAF, 0xE8, 0x03), fr(0xA8, 0xBC, 0x02), fr(0xE8, 0x0B),  # BMOV R1000Z2 D700 K11
            fr(0x4C, 0x03, 0x00, 0x02), fr(0xEA, 0x02, 0xFF), fr(0xA8, 0x00),                 # MOVP H0FF02 D0
        )
        p = g.parse_program("DATA", data)
        got = [(r[2], r[3]) for r in p.rows]
        self.assertEqual(got, [
            ("LD<>", "K0"), ("", "K4M601"),
            ("ANDE>", "E0.5"), ("", "R90"),
            ("AND", "D1004.0"),
            ("BMOV", "R1000Z2"), ("", "D700"), ("", "K11"),
            ("MOVP", "H0FF02"), ("", "D0"),
        ])
        self.assertEqual(p.unknown, {})
        self.assertEqual(p.inferred, {})

    def test_note_row_and_hex_device_notation(self):
        data = program(
            fr(0x00), fr(0x9D, 0x1A, 0x02),       # LD Y21A
            text_frame(0x82, 0, "1존"),
            fr(0x20), fr(0x9C, 0x0A),             # OUT X0A
        )
        self.assertEqual(rows(g.parse_program("A", data)), [
            ("0", "", "LD", "Y21A", ""),
            ("", "", "", "", "1존"),
            ("1", "", "OUT", "X0A", ""),
        ])

    def test_unknown_and_inferred_codes_are_reported(self):
        data = program(
            fr(0x03), fr(0x90, 0x01),                    # LDF M1 (짝으로 추정)
            fr(0x40, 0x03, 0x06, 0x11), fr(0xA8, 0x00), fr(0xA8, 0x02),   # ANDD= (추정)
            fr(0x7E, 0x03, 0x05), fr(0xA8, 0x01),       # 표에 없는 응용명령
        )
        p = g.parse_program("X", data)
        self.assertEqual([r[2] for r in p.rows if r[2]], ["LDF", "ANDD=", "?7E05"])
        self.assertEqual(p.inferred, {"LDF": 1, "ANDD=": 1})
        self.assertEqual(p.unknown, {"?7E05": 1})

    def test_broken_frame_is_rejected(self):
        with self.assertRaises(g.GxwError):
            g.parse_program("X", program(b"\x05\x00\x00\x00\x09"))
        with self.assertRaises(g.GxwError):
            g.parse_program("X", b"no marker")


class CommentTest(unittest.TestCase):
    @staticmethod
    def qcd(ranges, texts):
        head = bytearray(0x3A) + struct.pack("<H", len(ranges))
        for r in ranges:
            head += struct.pack("<HII", *r)
        body = bytearray()
        for t in texts:
            raw = t.encode("cp949") + b"\0"
            body += struct.pack("<II", 0, len(raw)) + struct.pack(f"<{len(raw)}H", *raw)
        return bytes(head + body)

    def test_ranges_and_cp949_text(self):
        data = self.qcd([(0x9C, 0x0A, 2), (0x90, 110, 1)], ["경보정지PB", "", "운전 준비"])
        self.assertEqual(g.parse_comments(data), {"X0A": "경보정지PB", "M110": "운전 준비"})


class CsvTextTest(unittest.TestCase):
    def test_csv_shape_matches_gx_export(self):
        p = g.parse_program("01_MAIN", program(fr(0x00), fr(0x9C, 0x00), fr(0x20), fr(0x9D, 0x40)))
        text = g.to_csv_text(g.Project("Q03UDV", [p], {}), p)
        lines = text.split("\r\n")
        self.assertEqual(lines[0], '"(Untitled Project)"')
        self.assertEqual(lines[1], '"PLC Information:"\t"QCPU (Q mode) Q03UDV"')
        self.assertTrue(lines[2].startswith('"Step No."\t"Line Statement"\t"Instruction"\t"I/O(Device)"'))
        self.assertEqual(lines[3], '"0"\t""\t"LD"\t"X0"\t""\t""\t""')


if __name__ == "__main__":
    unittest.main()
