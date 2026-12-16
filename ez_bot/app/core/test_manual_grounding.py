"""매뉴얼 답변 근거 검사(answer_grounding) — 2026-10-25 실측 사례를 줄여 옮긴 것.
실행: python -m unittest app.core.test_manual_grounding"""
import unittest

from app.core.rag import MANUAL_GROUNDING_MIN, MANUAL_NOT_FOUND, answer_grounding

KO_CTX = ("PID 오토튜닝 실시 방법 ① 전원을 ON 합니다. ② PV(현재값)/SV(설정값) 화면을 표시합니다. "
          "③ [MODE]키를 약 1 초간 누르면 MODE1 화면이 표시됩니다. 오토튜닝 중에는 AT 램프가 점멸합니다.")
EN_CTX = ("The detecting distance depends on the reflector used. Pinhole plate NE-P3 1m 3m NE-P5 3m 7m "
          "NE-P5-1 0.7m 2m Reflector model K-7 K-71 S-510G")


class AnswerGroundingTest(unittest.TestCase):

    def test_korean_extractive_answer_passes(self):
        a = "1. 전원을 ON 합니다.\n2. PV(현재값)/SV(설정값) 화면을 표시합니다.\n3. [MODE]키를 약 1 초간 누릅니다."
        self.assertGreaterEqual(answer_grounding(a, KO_CTX), MANUAL_GROUNDING_MIN)

    def test_translated_english_manual_answer_passes(self):
        # 영문 매뉴얼을 한국어로 옮긴 답 — 한글은 안 겹쳐도 모델명·수치가 문맥에 있다
        a = "검출 거리는 반사기에 따라 다릅니다. NE-P3는 1m와 3m, NE-P5는 3m와 7m입니다."
        self.assertGreaterEqual(answer_grounding(a, EN_CTX), MANUAL_GROUNDING_MIN)

    def test_hallucinated_recipe_fails(self):
        a = "김치찌개를 맛있게 끓이는 방법은 다음과 같습니다: 1. 재료 준비 - 김치, 돼지고기 200g, 두부 1모"
        self.assertLess(answer_grounding(a, KO_CTX), MANUAL_GROUNDING_MIN)

    def test_general_knowledge_fails(self):
        a = "UPS 배터리의 교체 주기는 일반적으로 3년에서 5년 사이로 권장됩니다."
        self.assertLess(answer_grounding(a, KO_CTX), MANUAL_GROUNDING_MIN)

    def test_refusal_text_fails(self):
        self.assertLess(answer_grounding(MANUAL_NOT_FOUND, KO_CTX), MANUAL_GROUNDING_MIN)
        self.assertLess(answer_grounding("매뉴얼에서 점심 메뉴에 대한 정보를 찾지 못했습니다.", KO_CTX), MANUAL_GROUNDING_MIN)

    def test_empty(self):
        self.assertEqual(answer_grounding("", KO_CTX), 0.0)
        self.assertEqual(answer_grounding(None, KO_CTX), 0.0)


if __name__ == "__main__":
    unittest.main()
