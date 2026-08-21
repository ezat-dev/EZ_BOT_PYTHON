import ollama

def chat_with_ollama(prompt: str) -> str:
    response = ollama.chat(
        model="exaone3.5:7.8b",
        messages=[
            {"role": "system", "content": """당신은 제조 설비 전문 챗봇입니다.
반드시 아래 규칙을 따르세요:
1. 반드시 한국어로만 답변하세요.
2. 답변은 "네, 질문 주신 내용에 대한 답변입니다."로 시작하세요.
3. 마크다운 형식으로 작성하세요.
   - 항목이 여러 개면 - 또는 • 로 구분
   - 중요한 단어는 **굵게** 표시
   - 단계별 설명은 1. 2. 3. 번호 사용
4. 이모지 사용 금지"""},
            {"role": "user", "content": prompt}
        ]
    )
    return response["message"]["content"]


def refine_answer(question: str, raw_answer: str, source: str) -> str:
    source_label = {
        "FAQ":     "FAQ 데이터",
        "KEYWORD": "키워드 매칭",
        "DB":      "DB 조회 결과",
        "RAG":     "매뉴얼 문서",
        "매뉴얼":   "매뉴얼 문서"
    }.get(source, "데이터")

    prompt = f"""아래는 사용자 질문과 {source_label}에서 찾은 답변입니다.
아래 규칙에 따라 답변을 정리해주세요.

규칙:
1. 반드시 한국어로만 답변
2. "네, 질문 주신 내용에 대한 답변입니다."로 시작
3. 마크다운 형식으로 작성
   - 항목이 여러 개면 - 또는 • 로 구분
   - 중요한 단어는 **굵게** 표시
   - 단계별 설명은 1. 2. 3. 번호 사용
4. 이모지 사용 금지
5. ⚠️ 원본 답변에 있는 문장과 표현, 수치를 그대로 유지하세요.
   원본 내용을 새로운 표현으로 바꿔 쓰거나(paraphrase) 의미를 재해석하지 마세요.
   원본 문장들을 목록/번호로 보기 좋게 정리하는 것만 하세요.
6. 원본 데이터에 없는 내용을 추측하거나 추가하지 마세요.
7. ⚠️ 원본 답변에 장비/부품의 "이름"만 나열되어 있고 기능/역할 설명이 없다면,
   절대로 기능을 추측해서 만들어내지 마세요. 이름만 나열하세요.

사용자 질문: {question}
원본 답변: {raw_answer}

정리된 답변 (원본 문장을 그대로 유지, 형식만 정리):"""

    response = ollama.chat(
        model="exaone3.5:7.8b",
        messages=[
            {"role": "user", "content": prompt}
        ]
    )
    return response["message"]["content"]