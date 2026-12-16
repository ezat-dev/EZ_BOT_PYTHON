"""
plc_search_terms 단위 테스트 — 문장에서 코멘트 검색 낱말 뽑기 (2026-11-30)
실행: python -m unittest app.core.test_plc_search_terms
"""
import unittest

from app.core import plc_search_terms as st


class TermsTest(unittest.TestCase):
    def test_symptom_and_josa_removed_synonyms_added(self):
        self.assertEqual(st.search_terms("모터가 안돌아"), [["모터", "MOTOR", "M/T", "MTR"]])
        self.assertEqual(st.search_terms("모터가 동작안해")[0][0], "모터")
        self.assertEqual(st.search_terms("팬이 안돌아")[0][:2], ["팬", "FAN"])      # 한 글자 설비 낱말
        self.assertEqual(st.search_terms("PUMP 정지")[0][0], "펌프")                 # 영어로 물어도 같은 묶음

    def test_numbers_and_addresses(self):
        g = st.search_terms("1번 펌프가 왜 안돌지?")
        self.assertIn("#1", g[0])
        self.assertEqual(g[1][0], "펌프")
        self.assertEqual(st.search_terms("X20"), [["X20"]])

    def test_falls_back_to_whole_text(self):
        self.assertEqual(st.search_terms("안돌아"), [["안돌아"]])

    def test_word_boundary_for_english(self):
        self.assertFalse(st.term_matches("UP", "PUMP RUN"))
        self.assertTrue(st.term_matches("UP", "LIFT UP"))
        self.assertTrue(st.term_matches("모터", "교반기모터인터록"))

    def test_score_and_intent(self):
        g = st.search_terms("팬 모터 트립")
        self.assertEqual(st.score(g, "B0E0", "PH FAN MOTOR TRIP"), 3)
        self.assertEqual(st.score(g, "Y3A0", "RC FAN RUN"), 1)
        self.assertEqual(st.intent_of("팬이 안돌아"), "run")
        self.assertEqual(st.intent_of("모터 과부하 알람"), "alarm")
        self.assertGreater(st.intent_bonus("run", "Y3A0", "FAN RUN"), st.intent_bonus("run", "B0E0", "FAN MOTOR TRIP"))

    def test_symptom_detection(self):
        for q in ("모터가 안돌아", "펌프 동작 안 해", "팬이 멈췄어", "히터가 안 켜져"):
            self.assertTrue(st.is_symptom(q), q)
        for q in ("모터 트립", "모터 이상해", "펌프 고장났어", "팬 과부하 떴어"):
            self.assertTrue(st.is_symptom(q), q)
        for q in ("모터 동작 원리 알려줘", "펌프 교체 방법", "모터 고장 이력 보여줘", "트립 기록 알려줘"):
            self.assertFalse(st.is_symptom(q), q)


if __name__ == "__main__":
    unittest.main()
