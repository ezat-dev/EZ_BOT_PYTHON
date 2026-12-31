"""
plc_symptom_cache.py
=====================
PLC 이상현상(래더 진단) 설명 — DB에 있으면 DB 기준, 없으면 LLM으로 만들어 저장한다.
반복알람 매뉴얼 요약 캐시(db_query.get_cached_alarm_manual …)와 같은 방식이다.
테이블: ez_bot_mes.bot_adm_plc_symptom_cache (DDL: ez_bot_web/docs/sql/bot_adm_plc_symptom_cache.sql)

행 하나 = PLC + 출력(output_id) + "불일치 조건 조합"
  · 같은 SET 줄이어도 어떤 주소가 OFF인지에 따라 행이 따로 생긴다.
  · 현재값 숫자는 키에 넣지 않는다(행이 끝없이 늘어나므로) — 그래서 설명문에도 숫자를 쓰지 않게 한다.
  · 코멘트가 바뀌면 옛 설명문에 옛 코멘트가 남으므로, 해시 키에는 관련 주소의 코멘트도 넣는다.
  · 래더를 다시 올리면 output_id가 바뀐다 → 옛 행은 안 맞게 되고, 자바가 업로드·다시 파싱 때 그 PLC 행을 지운다.

✅ 판정(어떤 조건이 왜 안 맞는지)은 항상 코드(ladder_eval)가 한다. LLM은 그 판정 결과를 문장으로 풀어 쓰기만 한다
   (md/plc-flow-contract.md §6). 판정 근거 목록은 설명문과 별개로 항상 같이 보여준다.
⚠️ LLM 결과에 판정 결과에 없는 주소·숫자가 있거나 마크다운이 섞이면 버리고 저장하지 않는다(그때는 판정 근거만 보임).
"""
import hashlib
import re

from app.core.ladder_eval import describe, name_of

_TYPE_LABEL = {
    "OUT": "코일(OUT)", "SET": "SET", "RST": "RST", "FF": "FF(반전)", "PLS": "PLS", "PLF": "PLF",
}
# 이 출력 종류만 "왜 안 켜지나"를 설명한다 (RST·에지 출력은 현재값만으로 원인을 단정할 수 없음)
EXPLAIN_TYPES = ("OUT", "SET")

# 래더 디바이스 주소 (ladder_diagnosis._ADDR_RE 보다 넓게 — 검증용이라 놓치는 것보다 많이 잡는 편이 안전)
_ADDR_RE = re.compile(r"(?<![A-Za-z0-9])((?:SM|SD|SB|SW|ZR|[XYMLBFVSTCDWRZK])[0-9A-F]{1,6})(?![A-Za-z0-9])",
                      re.IGNORECASE)
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")

SYSTEM_PROMPT = ("당신은 PLC 래더 판정 결과를 현장 작업자에게 풀어서 설명하는 도우미입니다. "
                 "주어진 판정 결과에 있는 내용만 사용하고, 인사말·마크다운 기호·이모지를 쓰지 않습니다.")


def _log(msg):
    print(f"[PLC_SYMPTOM] {msg}")


# =============================================
# 키 / 판정 근거 문장
# =============================================
def _leaf_key(r):
    k = r["kind"]
    n = r.get("node") or {}
    dev = str(n.get("device") or "?").upper()
    if k == "off":
        return f"{dev}=OFF"
    if k == "on":
        return f"{dev}=ON"
    if k == "compare":
        return f"NOT[{dev}{n.get('compareOp')}{str(n.get('constValue') or '?').upper()}]"
    if k == "not":
        return f"NOT({_plain(n)})"
    return str(k)


def _plain(n):
    """코멘트 없는 조건 표기 — 키용"""
    t = n.get("type")
    ch = n.get("children") or []
    if t in ("CONTACT", "NOT_CONTACT"):
        return f"{'!' if t == 'NOT_CONTACT' else ''}{str(n.get('device') or '?').upper()}"
    if t == "COMPARE":
        return f"{str(n.get('device') or '?').upper()}{n.get('compareOp')}{str(n.get('constValue') or '?').upper()}"
    if t in ("AND", "OR", "NOT", "PULSE"):
        return f"{t}(" + ",".join(_plain(c) for c in ch) + ")"
    return str(t)


def state_key(blockers) -> str:
    """불일치 조건 조합 — 순서와 상관없이 같은 조합이면 같은 문자열"""
    parts = []
    for r in blockers or []:
        if r["kind"] == "any_of":
            opts = sorted(" & ".join(sorted(_leaf_key(x) for x in opt)) or "(조건 없음)" for opt in r["options"])
            parts.append("ANY(" + " / ".join(opts) + ")")
        else:
            parts.append(_leaf_key(r))
    return " | ".join(sorted(parts))


def _iter_leaves(blockers):
    for r in blockers or []:
        if r["kind"] == "any_of":
            for opt in r["options"]:
                yield from _iter_leaves(opt)
        else:
            yield r


def _comment_signature(target, target_comment, blockers):
    pairs = {str(target).upper(): target_comment or ""}
    for leaf in _iter_leaves(blockers):
        n = leaf.get("node") or {}
        if n.get("device"):
            pairs[str(n["device"]).upper()] = n.get("comment") or ""
        if n.get("constValue"):
            pairs[str(n["constValue"]).upper()] = n.get("constComment") or ""
    return ";".join(f"{k}={v}" for k, v in sorted(pairs.items()))


def cache_key(output_id, state, comment_sig) -> str:
    return hashlib.sha1(f"{output_id}|{state}|{comment_sig}".encode("utf-8")).hexdigest()


def _reason_plain(r):
    """판정 근거 한 줄 — 현재값 숫자 없이 (키에 숫자가 없으므로 설명문에도 숫자가 들어가면 안 된다)"""
    k = r["kind"]
    n = r.get("node") or {}
    if k == "off":
        return f"{name_of(n.get('device'), n.get('comment'))} 이(가) ON되어 있어야 하는데 OFF되어 있음"
    if k == "on":
        return f"{name_of(n.get('device'), n.get('comment'))} 이(가) OFF되어 있어야 하는데 ON되어 있음"
    if k == "compare":
        return f"비교 조건 {describe(n)} 이(가) 성립하지 않음"
    if k == "not":
        return f"{describe(n)} 조건이 성립하지 않음(안쪽 조건이 성립 중)"
    return str(k)


def build_facts(target, target_comment, control_type, blockers) -> str:
    lines = [f"대상: {name_of(target, target_comment)}",
             f"출력 종류: {_TYPE_LABEL.get(control_type, control_type)}",
             "불성립 원인:"]
    for r in blockers or []:
        if r["kind"] == "any_of":
            lines.append("- 다음 중 하나라도 성립해야 하는데 모두 성립하지 않음:")
            for i, opt in enumerate(r["options"], 1):
                lines.append(f"  {i}) " + (" 그리고 ".join(_reason_plain(x) for x in opt) or "(조건 없음)"))
        else:
            lines.append(f"- {_reason_plain(r)}")
    return "\n".join(lines)


def build_prompt(target, target_comment, control_type, facts) -> str:
    # ⚠️ 2026-10-23 실제 시험: 느슨한 프롬프트로는 "항상 켜져 있어야 하는 SM401(코멘트: 항상 OFF)",
    #    "승온 제어의 필수 전제 조건", "현재 SET 상태를 유지"(판정과 반대) 같은 해석·반대 주장을 지어냈다.
    #    그래서 해석을 금지하고 "원인 주소 나열 + 한두 문장 요약"으로 좁힌다. validate_answer 가 다시 확인한다.
    what = "SET 되지 않는" if control_type == "SET" else "ON되지 않는"
    return f"""아래 [판정 결과]만 보고, {name_of(target, target_comment)} 이(가) 왜 {what}지 한두 문장으로 요약하세요.
판정은 코드가 이미 계산한 사실입니다.

[판정 결과]
{facts}

반드시 지킬 것:
1. [불성립 원인]에 나온 주소를 빠짐없이, 적힌 표기 그대로 쓰세요. 예: "M1(코멘트)" 또는 "M1 (코멘트 없음)"
2. 각 주소가 ON되어 있는지 OFF되어 있는지는 [판정 결과]에 적힌 그대로만 쓰세요. "켜져·꺼져" 대신 "ON되어·OFF되어"로 쓰세요.
3. 주소의 역할, 공정의 의미, 원인의 배경, 점검·조치 방법을 해석하거나 추측하지 마세요. 코멘트 글자를 풀어서 설명하지 마세요.
4. 숫자, 마크다운 기호, 목록, 인사말을 쓰지 마세요.
5. 문장은 "~ 때문에 {name_of(target, target_comment)} 이(가) {what.replace('는', '습니다')}." 처럼 끝내세요.

요약:"""


_FORBIDDEN_WORDS = ("전제", "프로세스", "필수", "시스템", "의미", "역할", "가능성", "추정", "보입니다", "것 같",
                    "확인됩니다", "확인하", "점검", "조치", "유지하고", "때문일", "주소(")
_CONTRADICT = ("SET 상태", "SET되어", "SET 되어", "켜져 있는 상태", "켜진 상태", "ON되어 있는 상태", "ON된 상태")


def normalize_names(text, names):
    """설명문의 주소 표기를 코드가 확정한다 (2026-10-23 실제 시험에서 LLM이 코멘트를 빼먹거나 — "X0F와 X20E…" —
       주소 뒤에 제멋대로 괄호를 붙였다 — "X0F (켜져 있지 않음)").
       · 주소마다 처음 나온 곳 → "주소(코멘트)" 또는 "주소 (코멘트 없음)"
       · 그 뒤에 나온 곳 → 괄호가 올바른 코멘트 표기면 그대로, 아니면 괄호를 지우고 주소만
       names: {주소: 표시 이름(name_of 결과)}"""
    for addr, shown in sorted(names.items(), key=lambda kv: -len(kv[0])):   # 긴 주소부터 (X20 이 X20E 를 건드리지 않게)
        expected_par = shown[len(addr):].strip()
        pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(addr)}(?![A-Za-z0-9])(\s*\([^()]*\))?", re.IGNORECASE)
        seen = [False]

        def rep(m, addr=addr, shown=shown, expected_par=expected_par, seen=seen):
            if not seen[0]:
                seen[0] = True
                return shown
            par = m.group(1)
            if par and par.strip() != expected_par:
                return addr
            return m.group(0)

        text = pat.sub(rep, text)
    return text


def validate_answer(text, facts, required=None, control_type=None):
    """→ (정리된 설명문, None) 또는 (None, 버린 이유)
       required: 설명에 반드시 들어 있어야 할 주소(대상 + 불성립 원인 주소)"""
    t = (text or "").strip()
    t = t.split("\n\n")[0].strip()          # 빈 줄 뒤 꼬리(프롬프트 찌꺼기 등)는 버린다
    if not t:
        return None, "빈 응답"
    if len(t) > 600:
        return None, "너무 김"
    if any(m in t for m in ("**", "##", "```")):
        return None, "마크다운 기호"
    if len(re.findall(r"[다요][.。]", t)) > 3:
        return None, "문장이 너무 많음"
    bad = [w for w in _FORBIDDEN_WORDS if w in t]
    if bad:
        return None, f"해석·추측 표현 {bad}"
    if control_type in EXPLAIN_TYPES and any(w in t for w in _CONTRADICT):
        return None, "판정과 반대되는 주장"
    if "않" not in t:
        return None, "불성립 요약이 아님"
    missing = sorted(a for a in (required or []) if a.upper() not in t.upper())
    if missing:
        return None, f"원인 주소 빠짐 {missing}"
    allowed_addr = {a.upper() for a in _ADDR_RE.findall(facts)}
    extra = sorted({a.upper() for a in _ADDR_RE.findall(t)} - allowed_addr)
    if extra:
        return None, f"판정 결과에 없는 주소 {extra}"
    allowed_num = set(_NUM_RE.findall(facts)) | {str(i) for i in range(1, 10)}
    extra_num = sorted(set(_NUM_RE.findall(t)) - allowed_num)
    if extra_num:
        return None, f"판정 결과에 없는 숫자 {extra_num}"
    return t, None


# =============================================
# DB
# =============================================
class SymptomCacheStore:
    TABLE = "ez_bot_mes.bot_adm_plc_symptom_cache"

    def __init__(self, query=None, write=None):
        # ✅ 테스트에서 가짜 DB로 바꿔 끼우기 위한 것 — query(sql, params) → [dict], write(sql, params) → 행 수
        self._q = query
        self._w = write

    def _query(self, sql, params):
        if self._q is None:
            from app.core.db_query import execute_query
            return execute_query(sql, params)
        return self._q(sql, params)

    def _write(self, sql, params):
        if self._w is None:
            from app.core.db_query import execute_write
            return execute_write(sql, params)
        return self._w(sql, params)

    def get(self, plc_code, key):
        rows = self._query(f"SELECT id, answer, source FROM {self.TABLE} WHERE plc_code = :p AND cache_key = :k",
                           {"p": plc_code, "k": key})
        return rows[0] if rows and rows[0].get("answer") else None

    def touch(self, row_id):
        try:
            self._write(f"UPDATE {self.TABLE} SET hit_count = hit_count + 1 WHERE id = :id", {"id": row_id})
        except Exception as e:
            _log(f"사용 횟수 기록 실패(무시): {e}")

    def save(self, *, plc_code, device, output_id, control_type, key, state, facts, answer):
        """실패해도 이번 답변엔 영향 없게 예외를 삼킨다 (반복알람 캐시와 같음).
           ⚠️ 관리자가 고친 행(source=ADMIN)은 LLM 결과로 덮어쓰지 않는다."""
        try:
            self._write(f"""
                INSERT INTO {self.TABLE} (plc_code, device, output_id, control_type, cache_key, state_key, facts, answer, source)
                VALUES (:p, :d, :o, :ct, :k, :s, :f, :a, 'LLM')
                ON DUPLICATE KEY UPDATE
                    answer = IF(source = 'ADMIN', answer, VALUES(answer)),
                    facts = VALUES(facts), state_key = VALUES(state_key), updated_at = NOW()
            """, {"p": plc_code, "d": str(device).upper(), "o": int(output_id), "ct": control_type,
                  "k": key, "s": state[:2000], "f": facts, "a": answer})
        except Exception as e:
            _log(f"저장 실패(무시하고 계속 진행): {e}")

    # ---------- 목록 / 삭제 (래더가 수정됐을 때를 대비) ----------
    def list(self, plc_code, device=None):
        sql = (f"SELECT id, plc_code, device, output_id, control_type, state_key, facts, answer, source, hit_count, "
               f"created_at, updated_at FROM {self.TABLE} WHERE plc_code = :p")
        params = {"p": plc_code}
        if device:
            sql += " AND device = :d"
            params["d"] = str(device).upper()
        return self._query(sql + " ORDER BY device, output_id, updated_at DESC", params)

    def delete_one(self, plc_code, row_id) -> int:
        return self._write(f"DELETE FROM {self.TABLE} WHERE plc_code = :p AND id = :id", {"p": plc_code, "id": int(row_id)})

    def delete_device(self, plc_code, device) -> int:
        return self._write(f"DELETE FROM {self.TABLE} WHERE plc_code = :p AND device = :d",
                           {"p": plc_code, "d": str(device).upper()})

    def delete_plc(self, plc_code) -> int:
        return self._write(f"DELETE FROM {self.TABLE} WHERE plc_code = :p", {"p": plc_code})

    def delete_orphans(self, plc_code) -> int:
        """래더를 다시 올려 없어진 출력(output_id)의 행만 지운다"""
        return self._write(f"""
            DELETE FROM {self.TABLE}
            WHERE plc_code = :p AND output_id NOT IN (
                SELECT o.id FROM ez_bot_mes.bot_adm_plc_device_output o
                JOIN ez_bot_mes.bot_adm_plc p ON p.id = o.plc_id
                WHERE p.plc_code = :p
            )
        """, {"p": plc_code})


# =============================================
# 설명 — DB에 있으면 DB, 없으면 LLM(검증 후 저장)
# =============================================
def _default_llm(prompt, session_id=None):
    from app.core.ollama import chat_with_ollama
    # ⚠️ 기본 페르소나("마크다운으로 작성", "네, 질문 주신…")를 쓰면 이 지시와 충돌하므로 중립 system 프롬프트로 바꾼다
    return chat_with_ollama(prompt, session_id=session_id, system_prompt=SYSTEM_PROMPT)


def explain_output(plc_code, target, target_comment, entry, *, store=None, llm=None, session_id=None, allow_llm=True):
    """진단 결과의 출력(entry) 하나 → {"text": 설명문|None, "source": "DB"|"LLM"|None, "llmCalled": bool}
       entry 는 ladder_diagnosis 의 outputs[] 항목 (output_id, control_type, result, blockers).
       llmCalled 는 LLM을 실제로 불렀는지(결과를 버렸어도 True) — 요청당 LLM 호출 상한을 세는 데 쓴다."""
    none = {"text": None, "source": None, "llmCalled": False}
    if entry.get("result") is not False or not entry.get("blockers") or entry.get("output_id") is None:
        return none
    if entry.get("control_type") not in EXPLAIN_TYPES:
        return none
    store = store or SymptomCacheStore()
    ctype = entry["control_type"]
    state = state_key(entry["blockers"])
    key = cache_key(entry["output_id"], state, _comment_signature(target, target_comment, entry["blockers"]))

    try:
        row = store.get(plc_code, key)
    except Exception as e:
        _log(f"조회 실패(LLM으로 진행): {e}")
        row = None
    if row:
        store.touch(row["id"])
        return {"text": row["answer"], "source": "DB", "llmCalled": False}
    if not allow_llm:
        return none

    called = {"text": None, "source": None, "llmCalled": True}
    facts = build_facts(target, target_comment, ctype, entry["blockers"])
    try:
        raw = (llm or _default_llm)(build_prompt(target, target_comment, ctype, facts), session_id)
    except Exception as e:
        _log(f"LLM 호출 실패: {e}")
        return called
    required = {str(target).upper()}
    required |= {str((leaf.get("node") or {}).get("device")).upper()
                 for leaf in _iter_leaves(entry["blockers"]) if (leaf.get("node") or {}).get("device")}
    text, why = validate_answer(raw, facts, required=required, control_type=ctype)
    if text is None:
        _log(f"LLM 설명을 버림 ({why}) plc={plc_code} 대상={target} 원문={str(raw)[:200]!r}")
        return called
    names = {str(target).upper(): name_of(str(target).upper(), target_comment)}
    for leaf in _iter_leaves(entry["blockers"]):
        n = leaf.get("node") or {}
        if n.get("device"):
            names.setdefault(str(n["device"]).upper(), name_of(str(n["device"]).upper(), n.get("comment")))
        if n.get("constValue") and not str(n["constValue"]).upper().startswith(("K", "H", "E")):
            names.setdefault(str(n["constValue"]).upper(), name_of(str(n["constValue"]).upper(), n.get("constComment")))
    text = normalize_names(text, names)
    store.save(plc_code=plc_code, device=target, output_id=entry["output_id"], control_type=ctype,
               key=key, state=state, facts=facts, answer=text)
    return {"text": text, "source": "LLM", "llmCalled": True}
