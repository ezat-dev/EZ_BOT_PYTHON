"""
plc_search_terms.py
====================
"모터가 안돌아", "1번 펌프 동작 안해" 같은 문장에서 PLC 코멘트를 찾을 낱말을 뽑는다 (2026-11-30 사용자 요청)

  1) 증상·질문 낱말을 뺀다 — 안돌아, 동작안해, 왜, 알려줘 …
  2) 조사를 뗀다 — 모터가 → 모터, 펌프를 → 펌프
  3) 같은 뜻 낱말을 같이 찾는다 — 코멘트가 한글·영어로 섞여 있다(모터 ↔ MOTOR, 팬 ↔ FAN …)

→ [[낱말, 같은 뜻 …], …]  (묶음 하나 = 질문의 낱말 하나). 남는 낱말이 없으면 문장 전체를 한 묶음으로.
검색 결과는 맞은 묶음 수가 많은 것 → 래더 출력이 있는 것 순으로 고른다(plc_ladder_db.search_devices).
"""
import re

# 같은 뜻 — 왼쪽(대표)을 고르면 오른쪽도 같이 찾는다. 오른쪽 낱말로 물어도 같은 묶음이 된다.
SYNONYMS = {
    "모터": ["MOTOR", "M/T", "MTR"],
    "펌프": ["PUMP", "P/P"],
    "히터": ["HEATER", "HTR"],
    "팬": ["FAN", "블로워", "BLOWER", "송풍기"],
    "컨베이어": ["CONVEYOR", "CONV", "C/V"],
    "롤러": ["ROLLER"],
    "밸브": ["VALVE", "V/V", "SOL"],
    "실린더": ["CYLINDER", "CYL"],
    "도어": ["DOOR"],
    "리프트": ["LIFT", "승강"],
    "인버터": ["INVERTER", "INV", "VFD"],
    "버너": ["BURNER", "BNR"],
    "교반기": ["AGITATOR", "AGI"],
    "냉각": ["COOLING", "COOL"],
    "온도": ["TEMP", "TEMPERATURE"],
    "알람": ["ALARM", "ALM", "경보", "이상"],
    "운전": ["RUN"],
    "정지": ["STOP"],
    "비상정지": ["EMERGENCY", "EMG", "E-STOP", "비상"],
    "자동": ["AUTO"],
    "수동": ["MANUAL", "MAN"],
    "전진": ["FWD", "FORWARD"],
    "후진": ["REV", "BWD", "BACKWARD"],
    "상승": ["UP"],
    "하강": ["DOWN", "DN"],
    "센서": ["SENSOR", "SEN"],
    "트립": ["TRIP"],
    "과부하": ["EOCR", "OL", "OVERLOAD", "과전류"],
    "리밋": ["LIMIT", "LS", "L/S"],
    "리미트": ["LIMIT", "LS", "L/S"],          # 2026-12-31: 화면 표기를 "리미트센서"로 바꿈
    "리미트센서": ["LIMIT", "LS", "L/S"],
    "차단기": ["MCCB", "BREAKER", "CB"],
    "접촉기": ["MC", "CONTACTOR"],
    "트레이": ["TRAY"],
    "장입": ["CHARGE", "LOADING"],
    "추출": ["DISCHARGE", "EXTRACT"],
}
_REVERSE = {}
for _k, _vs in SYNONYMS.items():
    _REVERSE[_k.upper()] = _k
    for _v in _vs:
        _REVERSE.setdefault(_v.upper(), _k)

# 증상·질문 낱말 — 이것으로 시작하는 어절은 버린다
_SYMPTOM = re.compile(
    r"^(왜|안|못|돌|동작|작동|움직|켜|꺼|멈|멎|섰|서버|안됨|안돼|고장|이상해|이상함|이상한|알려|확인|봐|보여|해줘|해주|"
    r"좀|지금|계속|갑자기|어떻게|어떡|뭐|무슨|원인|문제|상태|됐|되|돼|않|있|없|해|하|함|했|나요|인가|일까|ㅠ|ㅜ)"
)
_JOSA = ("에서는", "에서", "으로", "부터", "까지", "이랑", "하고", "이가", "께서", "은", "는", "이", "가", "을", "를",
         "의", "에", "도", "만", "로", "랑", "와", "과", "요")
_DEVICE = re.compile(r"^[A-Z]{1,3}[0-9A-F]+(\.[0-9A-F])?$")
_NUM = re.compile(r"^#?(\d{1,2})(번|호기|호)$")

# 질문의 뜻 — "안 돌아/동작 안 해"면 운전·출력 신호를, "알람/이상"이면 이상 신호를 앞으로
_RUN_Q = re.compile(r"(안\s*돌|돌지|돌아|동작|작동|움직|안\s*켜|켜지|기동|구동|운전|안\s*나와|출력)")
_ALARM_Q = re.compile(r"(알람|이상|트립|TRIP|FAULT|고장|경보|에러|ERROR|과부하|EOCR)", re.IGNORECASE)
_RUN_C = re.compile(r"(운전|구동|기동|동작|가동|(?<![A-Z])(RUN|ON|START)(?![A-Z]))", re.IGNORECASE)
_ALARM_C = re.compile(r"(이상|경보|알람|트립|인터록|고장|과부하|과전류|(?<![A-Z])(FAULT|TRIP|ALARM|ALM|ERR|ERROR|EOCR|OL|OCR)(?![A-Z]))", re.IGNORECASE)


# "안 돈다" 같은 실제 증상 표현 — 일반 채팅에서 PLC 낱말 검색으로 보낼지 판단 (설명·원리 질문은 제외)
_SYMPTOM_Q = re.compile(r"(안\s*돌|돌지\s*않|동작\s*안|동작을\s*안|작동\s*안|작동을\s*안|안\s*움직|움직이지|안\s*켜|켜지지|"
                        r"기동\s*안|구동\s*안|운전\s*안|안\s*나와|멈췄|멈춰|멈춤|멎|섰어|정지됐|안\s*돼|안됨|안\s*되|"
                        r"작동\s*불|동작\s*불|안\s*올라|안\s*내려|안\s*열|안\s*닫)")


# 이상 증상 — "모터 트립", "펌프 이상해", "팬 고장났어" (2026-11-30 추가)
_FAULT_Q = re.compile(r"(트립|TRIP|이상해|이상하|이상\s*있|이상\s*생|이상\s*떠|이상\s*발생|고장|과부하|에러|ERROR|FAULT|알람\s*떠|알람\s*발생|알람\s*났)",
                      re.IGNORECASE)
# 이력·방법을 묻는 질문은 PLC 검색이 아니다 — 보전이력·매뉴얼 등 원래 답변 흐름으로
_NOT_PLC_Q = re.compile(r"(이력|기록|내역|히스토리|통계|건수|몇\s*번|매뉴얼|설명서|방법|절차|교체|정비|점검\s*주기|부품)")


def is_symptom(text):
    """지금 설비에서 일어난 증상인지 — 안 돈다(운전) 또는 트립·이상·고장(이상). 이력·방법 질문은 아니다."""
    s = str(text or "")
    if _NOT_PLC_Q.search(s):
        return False
    return bool(_SYMPTOM_Q.search(s) or _FAULT_Q.search(s))


def intent_of(text):
    """'alarm'(알람·이상을 물음) / 'run'(안 돈다·동작 안 함) / None"""
    s = str(text or "")
    if _ALARM_Q.search(s):
        return "alarm"
    if _RUN_Q.search(s):
        return "run"
    return None


def intent_bonus(intent, device, comment):
    """같은 점수 안에서 순서를 가르는 가산점 (0~1 미만)"""
    c, d = str(comment or ""), str(device or "").upper()
    if intent == "run":
        b = (0.4 if _RUN_C.search(c) else 0) + (0.2 if d.startswith("Y") else 0)
        return b - (0.5 if _ALARM_C.search(c) else 0)
    if intent == "alarm":
        return 0.5 if _ALARM_C.search(c) else 0
    return 0


def _strip_josa(w):
    for j in _JOSA:
        if w.endswith(j) and (len(w) - len(j) >= 2 or w[: -len(j)] in SYNONYMS):
            return w[: -len(j)]
    return w


def search_terms(text):
    """문장 → 찾을 낱말 묶음 [[낱말, 같은 뜻 …], …]"""
    raw = str(text or "").strip()
    if not raw:
        return []
    groups, seen = [], set()
    for tok in re.split(r"[\s,.!?~]+", raw):
        if not tok:
            continue
        up = tok.upper()
        if _DEVICE.match(up):                       # 주소(X20, M132)는 그대로
            word = up
        else:
            if _SYMPTOM.match(tok):
                continue
            word = _strip_josa(tok)
            if len(word) < 2 and word not in SYNONYMS and not re.match(r"^[0-9A-Za-z#]+$", word):
                continue
        num = _NUM.match(word)
        if num:                                     # 1번 / 2호 / 3호기 → #1, NO.1, 1호 …
            n = num.group(1)
            alts = [word, f"#{n}", f"NO.{n}", f"{n}호", f"{n}번"]
            if word.upper() not in seen:
                seen.add(word.upper())
                groups.append(list(dict.fromkeys(alts)))
            continue
        key = _REVERSE.get(word.upper(), word)
        if key.upper() in seen:
            continue
        seen.add(key.upper())
        alts = [key] + [a for a in SYNONYMS.get(key, []) if a.upper() != key.upper()]
        if word.upper() != key.upper() and word not in alts:
            alts.insert(0, word)
        groups.append(alts)
    return groups or [[raw]]


def term_matches(alt, text):
    """낱말이 코멘트·주소에 있는지 — 영문·숫자 낱말은 단어 경계로(UP 이 PUMP 안에서 걸리지 않게), 한글은 포함 여부"""
    a, s = str(alt).upper(), str(text or "").upper()
    if re.fullmatch(r"[A-Z0-9/#\-]+", a):
        return re.search(rf"(?<![A-Z0-9]){re.escape(a)}(?![A-Z0-9])", s) is not None
    return a in s


def score(groups, device, comment):
    """맞은 묶음 수 — 주소가 낱말과 정확히 같으면 큰 점수"""
    dev = str(device or "").upper()
    n = 0
    for alts in groups:
        if any(dev == str(a).upper() for a in alts):
            n += 100
        elif any(term_matches(a, comment) for a in alts):
            n += 1
    return n
