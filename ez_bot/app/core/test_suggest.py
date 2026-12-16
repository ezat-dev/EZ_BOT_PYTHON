import unittest

from app.core import suggest as sg

CANDS = [("소입1존", "항목"), ("소려속도", "항목"), ("소입유조 온도 저하", "알람"), ("소입로가 뭐야?", "질문"),
         ("소입1존", "질문"), ("침탄1존", "항목"), ("센서_NA-T20RF_매뉴얼", "매뉴얼"), ("소", "질문")]


class MatchTest(unittest.TestCase):
    def test_prefix_only_kind_order_then_length(self):
        r = sg.match(CANDS, "소")
        self.assertEqual([x["text"] for x in r], ["소려속도", "소입1존", "소입유조 온도 저하", "소입로가 뭐야?"])
        self.assertEqual(r[1]["kind"], "항목")                 # 같은 글은 앞 종류 한 번만

    def test_spaces_and_case_ignored(self):
        self.assertEqual([x["text"] for x in sg.match(CANDS, "소입 유조")], ["소입유조 온도 저하"])
        self.assertEqual([x["text"] for x in sg.match(CANDS, "센서_na")], ["센서_NA-T20RF_매뉴얼"])

    def test_empty_and_limit(self):
        self.assertEqual(sg.match(CANDS, "  "), [])
        self.assertEqual(len(sg.match(CANDS, "소", limit=2)), 2)

    def test_lot_needs_two_chars(self):
        calls = []
        q = lambda sql, p=None: calls.append(p) or [{"lot_no": "B261208-73"}]
        self.assertEqual(sg.lot_candidates("BATCH-01", "B", q), [])
        self.assertEqual(sg.lot_candidates("BATCH-01", "B26", q), [("B261208-73", "LOT")])
        self.assertEqual(calls[0]["p"], "B26%")


DEVS = [("TF", "M601", "장입카 자동주행 정위치 미도달"), ("TF", "M60", "소입 준비"), ("TF", "X10", "#5 장입테이블 정위치"),
        ("ACF", "M601", "1실 자동운전"), ("TF", "M1000", "기타")]


class DeviceMatchTest(unittest.TestCase):
    def test_address_prefix_case_insensitive_sorted(self):
        r = sg.match_devices(DEVS, "m60")
        self.assertEqual([(x["plc"], x["device"]) for x in r], [("TF", "M60"), ("ACF", "M601"), ("TF", "M601")])
        self.assertEqual(r[0]["name"], "소입 준비")
        self.assertEqual(r[0]["kind"], "주소")

    def test_name_prefix_for_one_char_contains_from_two(self):
        self.assertEqual([x["device"] for x in sg.match_devices(DEVS, "소")], ["M60"])
        self.assertEqual([x["device"] for x in sg.match_devices(DEVS, "장입")], ["M601", "X10"])   # 시작하는 것 먼저
        self.assertEqual([x["device"] for x in sg.match_devices(DEVS, "정위치")], ["X10", "M601"])  # 짧은 이름 먼저

    def test_plc_filter(self):
        self.assertEqual([x["plc"] for x in sg.match_devices(DEVS, "M601", plc_code="ACF")], ["ACF"])


if __name__ == "__main__":
    unittest.main()
