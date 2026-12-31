"""
plc_question.py
================
일반 채팅에서 "M132 왜 안 켜져?" 같은 PLC 질문을 알아보고 래더 진단으로 보낸다 (CLAUDE.md 10-5번).
칩("PLC 입출력")을 누르지 않아도 되게 하는 것 — 진단 자체는 칩 흐름과 같은 plc_diagnosis_service 를 쓴다.

오인을 막기 위해 세 가지가 모두 맞을 때만 PLC 질문으로 본다.
  1) 질문에 PLC 주소 모양이 있다 (M132, X20E, SM400 …)
  2) "왜 / 안 켜져 / 꺼져 / 원인 / 조건 …" 같은 의도 낱말이 있다
  3) 그 주소가 이 설비 PLC의 래더(출력)나 디바이스 코멘트에 실제로 있다 — DB로 확인
권한은 칩 흐름과 같다 (메인관리자 또는 sidebar.plc_ladder 읽기). 권한이 없으면 진단하지 않고 안내만 한다.
✅ 주소 설명(2026-11-01): 진단 낱말 없이 "X20 뭐야? / M302 역할" 이면 PLC 값을 읽지 않고 DB(코멘트·래더)만으로
   종류·켜고 끄는 래더·이 주소를 조건으로 쓰는 출력을 답한다(LLM 없음).
⚠️ 읽기 전용.
"""
import re

from app.core.ladder_diagnosis import extract_device_address
from app.core.ladder_eval import name_of
from app.core.plc_ladder_db import LadderDb

# 의도 낱말 — 주소만 있는 질문(예: "M132 코멘트가 뭐야")까지 진단으로 끌고 오지 않게
_INTENT_RE = re.compile(
    r"(왜|이유|원인|조건|안\s*켜|켜지지|안\s*꺼|꺼지지|꺼져|꺼진|켜져|켜진|안\s*들어|안\s*돼|안돼|안\s*됨|안됨|"
    r"동작\s*안|작동\s*안|on\s*안|off|진단|래더)",
    re.IGNORECASE,
)


# 주소 설명 낱말 — "X20 뭐야?", "M302 역할" (2026-11-01). 진단 낱말이 같이 있으면 진단이 우선이다.
_DESCRIBE_RE = re.compile(
    r"(뭐야|뭔가요|뭐예요|뭐에요|뭐지|뭐임|뭘까|뭔지|무엇|무슨|어떤\s*(신호|주소|기능|역할|접점|입력|출력|장치)|"
    r"설명|역할|의미|용도|기능|코멘트|이름|정체|어디에\s*쓰|쓰이는|쓰여|알려\s*줘|알려\s*주)",
)

# 주소 종류 — 앞 글자 기준(MELSEC)
_KIND = [("SM", "특수 릴레이(PLC 시스템 비트)"), ("SD", "특수 레지스터(PLC 시스템 값)"),
         ("X", "입력(외부 기기 → PLC)"), ("Y", "출력(PLC → 외부 기기)"), ("M", "내부 릴레이"),
         ("L", "래치 릴레이(정전 유지)"), ("T", "타이머"), ("C", "카운터"), ("D", "데이터 레지스터(값)"),
         ("R", "파일 레지스터(값)"), ("B", "링크 릴레이"), ("W", "링크 레지스터"), ("F", "어넌시에이터")]


def device_kind(device):
    d = str(device or "").upper()
    for prefix, label in _KIND:
        if d.startswith(prefix):
            return label
    return "디바이스"


def detect_address(question):
    """PLC 질문 같으면 주소(대문자), 아니면 None — DB 확인 전 1·2단계"""
    q = question or ""
    addr = extract_device_address(q)
    if not addr or not _INTENT_RE.search(q):
        return None
    return addr


def detect_describe(question):
    """주소 설명 질문("X20 뭐야?")이면 주소, 아니면 None — 진단 질문(detect_address)이 아닐 때만"""
    q = question or ""
    addr = extract_device_address(q)
    if not addr or _INTENT_RE.search(q) or not _DESCRIBE_RE.search(q):
        return None
    return addr


def describe_device(plc, device, comment, db: LadderDb):
    """주소 설명 답 — LLM 없이 DB(코멘트·래더)만으로 만든다. 값 읽기 없음."""
    label = name_of(device, comment)
    u = db.device_usage(plc["id"], device)
    lines = [f"{label}", f"· 종류: {device_kind(device)}", f"· PLC: {plc.get('plc_name') or plc['plc_code']}"]

    if u["driven"]:
        parts = [f"{r.get('control_type') or 'OUT'} — {r.get('file_name') or ''}"
                 + (f" · {r['section']}" if r.get("section") else "")
                 + (f" (Step {r['start_step_no']})" if r.get("start_step_no") is not None else "")
                 for r in u["driven"]]
        lines.append("· 이 주소를 켜고 끄는 래더: " + "; ".join(parts))
    elif device.startswith("X"):
        lines.append("· 이 주소를 켜고 끄는 래더: 없음 — 입력이라 PLC 바깥 기기(센서·접점·버튼)가 켭니다.")
    else:
        lines.append("· 이 주소를 켜고 끄는 래더: 없음(HMI·통신·시스템이 쓰는 값일 수 있습니다)")

    if u["used_by"]:
        lines.append(f"· 이 주소를 조건으로 쓰는 출력 ({u['used_by_total']}개):")
        for r in u["used_by"][:10]:
            where = " · ".join(x for x in (r.get("file_name"), r.get("section")) if x)
            lines.append(f"   - {name_of(r['device'], r.get('comment'))} {r.get('control_type') or ''}"
                         + (f" — {where}" if where else ""))
        if u["used_by_total"] > 10:
            lines.append(f"   - … 외 {u['used_by_total'] - 10}개")
    else:
        lines.append("· 이 주소를 조건으로 쓰는 출력: 없음")

    if u["driven"]:
        lines.append(f"\n'{device} 왜 ON이 안 돼?'처럼 물어보시면 지금 PLC 값으로 조건을 진단합니다.")
    return "\n".join(lines), bool(u["driven"])


def find_plc_for_device(fac_code, device, db: LadderDb = None):
    """설비에 연결된 PLC 중 이 주소가 래더(출력)나 코멘트에 있는 첫 PLC → (plc, 코멘트) 또는 (None, None) — 3단계"""
    db = db or LadderDb()
    dev = str(device).upper()
    for plc in db.plcs_for_facility(fac_code):
        has_output = dev in db._devices_having_outputs(plc["id"], [dev])
        comment = db.get_comments(plc["id"], [dev]).get(dev)
        if has_output or comment:
            return plc, comment
    return None, None


def find_plcs_for_device(fac_code, device, db: LadderDb = None):
    """설비의 PLC 중 이 주소가 래더(출력)나 코멘트에 있는 PLC 전부 → [(plc, 코멘트)] (2026-12-15)
    ⚠️ 배치로처럼 PLC가 3대면 같은 주소(Y100)가 여러 PLC에 있다 — 첫 PLC만 고르면 엉뚱한 PLC로 진단한다."""
    db = db or LadderDb()
    dev = str(device).upper()
    out = []
    for plc in db.plcs_for_facility(fac_code):
        has_output = dev in db._devices_having_outputs(plc["id"], [dev])
        comment = db.get_comments(plc["id"], [dev]).get(dev)
        if has_output or comment:
            out.append((plc, comment))
    return out


def _find_plc_with_usage(fac_code, device, db: LadderDb):
    """코멘트·출력이 없어도 래더 조건에 쓰이는 주소면 그 PLC → (plc, None)"""
    for plc in db.plcs_for_facility(fac_code):
        if db.device_usage(plc["id"], device, limit=1)["used_by_total"]:
            return plc, None
    return None, None


# 일반 채팅의 낱말 검색(주소 없음)을 할 설비 낱말 — "모터가 안돌아", "팬이 동작 안 해" (2026-11-30)
EQUIPMENT_WORDS = ("모터", "펌프", "히터", "팬", "컨베이어", "롤러", "밸브", "실린더", "도어", "리프트", "인버터",
                   "버너", "교반기", "트레이")
KEYWORD_LIMIT = 10


def keyword_candidates(fac_code, question, user_id, *, db=None, can_read=None, status=None):
    """주소 없는 증상 질문 → 설비 PLC 코멘트에서 주소 후보 (없으면 None — 원래 채팅 단계로)
       조건: 설비 낱말(EQUIPMENT_WORDS)이 있고, "안 돈다·동작 안 함" 같은 증상 뜻이 있을 때만"""
    from app.core.plc_search_terms import is_symptom, search_terms
    if not is_symptom(question):
        return None
    groups = search_terms(question)
    if not any(g and g[0] in EQUIPMENT_WORDS for g in groups):
        return None
    db = db or LadderDb()
    plcs = db.plcs_for_facility(fac_code)
    if not plcs:
        return None
    if can_read is None:
        from app.api.plc_chat import _can_read as can_read
    words = ", ".join(g[0] for g in groups if g and g[0] in EQUIPMENT_WORDS)
    if not can_read(user_id):
        return {"answer": f"'{words}' 관련 PLC 주소를 찾으려면 'PLC 래더 조회' 권한이 필요합니다. 관리자에게 요청하세요.",
                "plc": None}
    items = []
    for plc in plcs:
        for r in db.search_devices(plc["id"], question, KEYWORD_LIMIT):
            items.append({"plcCode": plc["plc_code"], "plcName": plc.get("plc_name") or plc["plc_code"],
                          "device": r["device"], "comment": r.get("comment"),
                          "label": name_of(r["device"], r.get("comment")) + (f" · {plc.get('plc_name') or plc['plc_code']}" if len(plcs) > 1 else ""),
                          "hasLadder": r["output_count"] > 0})
    # 여러 PLC 결과는 각 PLC 안의 순서를 지키며 번갈아 — 한 PLC 결과만 몰리지 않게
    by_plc = {}
    for it in items:
        by_plc.setdefault(it["plcCode"], []).append(it)
    merged = []
    while any(by_plc.values()) and len(merged) < KEYWORD_LIMIT:
        for code in list(by_plc):
            if by_plc[code]:
                merged.append(by_plc[code].pop(0))
    print(f"[PLC_Q] 낱말 검색 fac={fac_code} 낱말={words} 후보 {len(merged)}개 user={user_id or '-'}")
    if not merged:
        return {"answer": f"이 설비 PLC의 코멘트에서 '{words}' 관련 주소를 찾지 못했습니다. "
                          f"주소(예: Y40)나 다른 낱말로 물어보세요.", "plc": None}
    # 지금 값 + "ON일 때 의미"로 상태(이상 / 동작 중·이상 없음 / 꺼짐·판정 안 함) — 이상을 앞으로 (2026-11-30)
    from app.core.signal_meaning import status_summary
    try:
        if status is None:
            import anyio
            from app.core.signal_meaning import attach_status
            status = lambda its: anyio.from_thread.run(attach_status, its)
        merged = status(merged) or merged
    except Exception as e:
        print(f"[PLC_Q] 후보 상태 생략: {e}")
    summary = status_summary(merged)
    return {"answer": f"'{words}' 관련 주소를 {len(merged)}개 찾았습니다." + (f" 지금 상태: {summary}." if summary else "") +
                      f" 확인할 주소를 골라주세요.\n"
                      f"(고르면 지금 PLC 값으로 막고 있는 조건을 찾고, [차근차근 점검]으로 하나씩 안내합니다)",
            "plc": None, "candidates": merged}


def _several_plcs(addr, found, describe, user_id, db, can_read):
    """같은 주소가 설비의 여러 PLC에 있을 때 (2026-12-15)
       - 주소 설명: 값을 읽지 않으니 PLC마다 설명을 이어 붙인다.
       - 진단: 임의로 고르지 않고 PLC별 후보 버튼을 보여 주고 고르게 한다(위젯의 낱말 검색 후보와 같은 형식)."""
    names = ", ".join(p.get("plc_name") or p["plc_code"] for p, _ in found)
    if not can_read(user_id):
        print(f"[PLC_Q] 권한 없음(여러 PLC) user={user_id or '-'} 주소={addr}")
        return {"answer": f"{addr}은(는) 이 설비 PLC({names})에 있는 주소입니다. PLC 정보를 볼 권한이 없어 자세히 답하지 못했습니다. "
                          f"관리자에게 'PLC 래더 조회' 권한을 요청하세요.", "plc": None}
    if describe:
        parts = [describe_device(p, addr, c, db)[0] for p, c in found]
        print(f"[PLC_Q] 주소 설명(여러 PLC) 주소={addr} PLC={names} user={user_id or '-'}")
        return {"answer": f"{addr}은(는) 이 설비의 PLC {len(found)}대({names})에 있습니다. PLC마다 뜻이 다릅니다.\n\n"
                          + "\n\n".join(parts), "plc": None}
    has_out = {}
    for p, _ in found:
        has_out[p["plc_code"]] = addr.upper() in db._devices_having_outputs(p["id"], [addr.upper()])
    items = [{"plcCode": p["plc_code"], "plcName": p.get("plc_name") or p["plc_code"], "device": addr,
              "comment": c, "label": f"{name_of(addr, c)} · {p.get('plc_name') or p['plc_code']}",
              "hasLadder": has_out[p["plc_code"]]} for p, c in found]
    print(f"[PLC_Q] 여러 PLC 후보 주소={addr} PLC={names} user={user_id or '-'}")
    return {"answer": f"{addr}은(는) 이 설비의 PLC {len(found)}대({names})에 있습니다. 어느 PLC의 {addr}인지 골라주세요.\n"
                      f"(고르면 지금 PLC 값으로 막고 있는 조건을 찾습니다)",
            "plc": None, "candidates": items}


def answer_plc_question(fac_code, question, user_id, session_id, *, db=None, can_read=None, diagnose=None):
    """→ None(PLC 질문이 아님 — 원래 채팅 단계로 계속) 또는 {"answer", "plc": {plcCode, device, label, hasLadder}|None}
       ⚠️ 동기 함수 — FastAPI 동기 엔드포인트(스레드)에서 부른다. 진단(async)은 anyio 로 이벤트 루프에 맡긴다."""
    addr = detect_address(question)
    describe = False
    if not addr:
        addr = detect_describe(question)
        describe = bool(addr)
    if not addr:
        # 주소가 없으면 — 설비 낱말 + 증상("모터가 안돌아")일 때 코멘트에서 주소 후보를 찾는다
        return keyword_candidates(fac_code, question, user_id, db=db, can_read=can_read)
    db = db or LadderDb()
    found = find_plcs_for_device(fac_code, addr, db)
    plc, comment = found[0] if found else (None, None)
    if not plc and describe:
        plc, comment = _find_plc_with_usage(fac_code, addr, db)   # 입력 X 처럼 출력이 없고 코멘트도 없는 주소
    if not plc:
        return None                     # 이 설비 PLC에 없는 주소 — 다른 뜻일 수 있으니 원래 단계로
    label = name_of(addr, comment)

    if can_read is None:
        from app.api.plc_chat import _can_read as can_read
    if len(found) > 1:
        return _several_plcs(addr, found, describe, user_id, db, can_read)
    if describe:
        # ✅ 주소 설명은 PLC 값을 읽지 않는다. 래더 구조·코멘트를 보여주므로 권한은 진단과 같게 확인한다.
        if not can_read(user_id):
            print(f"[PLC_Q] 주소 설명 권한 없음 user={user_id or '-'} 주소={addr}")
            return {"answer": f"{label}은(는) PLC 주소입니다. 래더 정보를 볼 권한이 없어 자세히 설명하지 못했습니다. "
                              f"관리자에게 'PLC 래더 조회' 권한을 요청하세요.", "plc": None}
        text, has_ladder = describe_device(plc, addr, comment, db)
        print(f"[PLC_Q] 주소 설명 plc={plc['plc_code']} 주소={addr} user={user_id or '-'}")
        return {"answer": text,
                "plc": {"plcCode": plc["plc_code"], "device": addr, "label": label, "hasLadder": has_ladder}
                if has_ladder else None}
    if not can_read(user_id):
        print(f"[PLC_Q] 권한 없음 user={user_id or '-'} 주소={addr}")
        return {"answer": f"{label}은(는) PLC 주소로 보입니다. PLC 값을 볼 권한이 없어 진단하지 못했습니다. "
                          f"관리자에게 'PLC 래더 조회' 권한을 요청하세요.", "plc": None}

    if diagnose is None:
        import functools
        import anyio
        from app.core.plc_diagnosis_service import diagnose_device
        diagnose = lambda **kw: anyio.from_thread.run(functools.partial(diagnose_device, **kw))
    r = diagnose(plc_code=plc["plc_code"], device=addr, user=user_id, session_id=session_id)
    if not r.get("ok"):
        return {"answer": r.get("message") or "PLC 진단을 하지 못했습니다.", "plc": None}
    has_ladder = bool((r.get("ladder") or {}).get("outputs"))
    print(f"[PLC_Q] 일반 채팅에서 PLC 진단 plc={plc['plc_code']} 주소={addr} user={user_id or '-'}")
    return {
        "answer": r["answer"] + "\n\n래더와 PLC 값은 아래 [래더 보기]에서 확인할 수 있습니다.",
        "plc": {"plcCode": plc["plc_code"], "device": addr, "label": label, "hasLadder": has_ladder},
        # ✅ 2026-12-15: 칩 흐름과 같은 "확인할 실제 신호" 체크리스트를 일반 채팅 답변에도 — 그리는 데 필요한 것만
        "diag": {"plcCode": plc["plc_code"], "device": r.get("device") or addr,
                 "steps": r.get("steps") or [], "values": r.get("values") or {}},
    }
