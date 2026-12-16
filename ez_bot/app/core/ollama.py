import ollama

from app.core.db_query import execute_write


# =============================================
# ✅ 토큰 사용량 기록 — Ollama 응답엔 이번 호출에서 실제로 쓴 토큰 수가
#    그대로 들어있음(prompt_eval_count=프롬프트, eval_count=생성된 답변).
#    별도로 토큰을 세는 로직을 새로 만들 필요 없이, 이 값을 그대로 그 방(session_id)에
#    누적시키기만 하면 됨.
#    ⚠️ session_id가 없으면(호출부에서 아직 안 넘겨준 경우) 그냥 기록을 건너뜀 —
#       이 파일을 쓰는 다른 곳(rag.py, db_query.py 등)에 아직 session_id 파라미터가
#       없다면, 그쪽 호출은 토큰 집계에서 빠지게 됨(추후 같이 넘겨주면 해결됨).
# =============================================
def _record_token_usage(session_id, response):
    if not session_id:
        return
    try:
        prompt_tokens = response.get("prompt_eval_count", 0) or 0
        answer_tokens = response.get("eval_count", 0) or 0
        total = prompt_tokens + answer_tokens
        if total > 0:
            execute_write(
                "UPDATE ez_bot_mes.bot_adm_chat_room SET token_usage = token_usage + :delta "
                "WHERE session_id = :sid",
                {"delta": total, "sid": session_id}
            )
    except Exception as e:
        print(f"[TOKEN] 사용량 기록 실패(session_id={session_id}): {e}")


def chat_with_ollama(prompt: str, session_id: str = None, system_prompt: str = None) -> str:
    # ✅ system_prompt를 안 주면(대부분의 경우) 기존과 동일한 "친절한 챗봇" 페르소나를 씀.
    #    근데 이 페르소나 지시("네, 질문 주신 내용에 대한 답변입니다."로 시작 / 마크다운 사용)가
    #    @@마커@@ 같은 엄격한 출력 형식을 요구하는 호출(예: 반복알람 배치 요약)과 충돌해서,
    #    LLM이 지시를 헷갈려하다가 엉뚱한 내용을 만들어내는 문제가 실제로 있었음(확인됨).
    #    이런 특수 호출은 system_prompt를 직접 넘겨서 이 페르소나를 완전히 대체하도록 함.
    effective_system = system_prompt if system_prompt is not None else """당신은 제조 설비 전문 챗봇입니다.
반드시 아래 규칙을 따르세요:
1. 반드시 한국어로만 답변하세요.
2. 답변은 "네, 질문 주신 내용에 대한 답변입니다."로 시작하세요.
3. 마크다운 형식으로 작성하세요.
   - 항목이 여러 개면 - 또는 • 로 구분
   - 중요한 단어는 **굵게** 표시
   - 단계별 설명은 1. 2. 3. 번호 사용
4. 이모지 사용 금지"""

    response = ollama.chat(
        model="exaone3.5:7.8b",
        messages=[
            {"role": "system", "content": effective_system},
            {"role": "user", "content": prompt}
        ]
    )
    _record_token_usage(session_id, response)
    return response["message"]["content"]


def refine_answer(question: str, raw_answer: str, source: str, session_id: str = None) -> str:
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
    _record_token_usage(session_id, response)
    return response["message"]["content"]