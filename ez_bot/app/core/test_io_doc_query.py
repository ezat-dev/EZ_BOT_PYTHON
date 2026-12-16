"""I/O 도면 질문 판별(chat.is_io_doc_query) — 이 질문은 알람·온도 DB를 건너뛰고 문서로 간다.
실행: python -m unittest app.core.test_io_doc_query"""
import unittest

from app.api.chat import is_io_doc_query


class IoDocQueryTest(unittest.TestCase):

    def test_io_questions(self):
        for q in ["메쉬벨트 인버터 이상 신호는 어느 입력이야?", "3존 과온방지 입력 주소가 뭐야?",
                  "배출 컨베이어는 어떤 출력이야?", "X0C 단자 번호", "I/O 도면 보여줘", "히터 결선 알려줘"]:
            self.assertTrue(is_io_doc_query(q), q)

    def test_other_questions_unchanged(self):
        for q in ["지금 알람 뭐 있어?", "오늘 온도 이상 있어?", "이상 신호 알람 조치방법", "입력 전압 얼마야?",
                  "오늘 로트 몇 개야?"]:
            self.assertFalse(is_io_doc_query(q), q)


if __name__ == "__main__":
    unittest.main()
