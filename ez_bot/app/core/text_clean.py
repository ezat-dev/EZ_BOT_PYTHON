"""
text_clean.py — 화면에 나가는 문구에서 이모지를 뺀다 (2026-12-02 UI 지침 1번: 이모지 제거, 답변 로직은 그대로)
DB에 이미 저장된 문구(질문영역 칩 라벨 등)는 고치지 않고 내보낼 때 뺀다.
"""
import re

# 그림 문자·기호 이모지·변형 선택자 (한글·한자·일반 문장부호는 건드리지 않는다)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿⌀-⏿️‍⃣]")


def strip_emoji(text):
    """'📋 현재 설비상태' → '현재 설비상태' (앞뒤·겹친 공백 정리). None 은 그대로."""
    if text is None:
        return None
    s = _EMOJI.sub("", str(text))
    return re.sub(r"[ \t]{2,}", " ", s).strip()
