import unittest

from app.core import plc_io_doc as d


class IoDocTest(unittest.TestCase):
    """2026-12-08 올린 I/O도면에서 막힌 X/Y 줄 찾기 — 도면이 없으면 래더만"""
    CHUNKS = [
        ("슬롯02 | QX42 | X040~X07F | 위치 LS\nX040 PB1 운전 버튼 (NO) 단자 1 · COM1\nX0400 다른 주소", 2, "76"),
        ("Y0C0 MS21 유조 냉각펌프 → 릴레이보드 RY1\nX40 운전 버튼 배선 점검", 4, "76"),
        ("Y0C0 MS21 유조 냉각펌프 → 릴레이보드 RY1", 5, "77"),
    ]

    def test_find_by_value_skip_ranges(self):
        out = d.find_lines(["X40", "Y0C0", "X99"], self.CHUNKS, {"76": "침탄로.pdf", "77": "소려로.pdf"})
        self.assertEqual([h["text"] for h in out["X40"]], ["X040 PB1 운전 버튼 (NO) 단자 1 · COM1", "X40 운전 버튼 배선 점검"])
        self.assertEqual(out["X40"][0]["page"], 3)
        self.assertEqual(len(out["Y0C0"]), 1)          # 같은 줄은 한 번만
        self.assertNotIn("X99", out)

    def test_render_empty_without_files(self):
        self.assertEqual(d.render({"files": [], "found": {}}), "")
        self.assertEqual(d.render({"files": [{"id": 1}], "found": {}}), "")

    def test_render(self):
        doc = {"files": [{"id": 76}], "found": {"X40": [{"file": "침탄로.pdf", "page": 3, "text": "X040 PB1 운전 버튼"}]}}
        txt = d.render(doc, {"X40": "운전 PB"})
        self.assertIn("[I/O도면 — 업로드한 도면에서 찾은 내용]", txt)
        self.assertNotIn("올린 도면", txt)
        self.assertIn("X040 PB1 운전 버튼  (침탄로.pdf 3쪽)", txt)

    def test_lookup_keeps_only_addresses_in_drawing(self):
        """2026-12-16: 관련 주소를 넓게 넘겨도 도면에 나온 주소만, 넘긴 순서대로 붙는다"""
        orig = d._chunks
        try:
            d._chunks = lambda ids: [("X040 PB1 운전 버튼\nY263 SV25 솔레노이드", 2, "76")]
            r = d.lookup(5, ["Y263", "X999", "M100", "X40"],
                         query=lambda sql, p: [{"id": 76, "filename": "침탄로.pdf"}])
        finally:
            d._chunks = orig
        self.assertEqual(list(r["found"]), ["Y263", "X40"])
        self.assertEqual(r["found"]["Y263"][0]["page"], 3)

    def test_lookup_no_files(self):
        r = d.lookup(5, ["X40"], query=lambda sql, p: [])
        self.assertEqual(r, {"files": [], "found": {}})


if __name__ == "__main__":
    unittest.main()
