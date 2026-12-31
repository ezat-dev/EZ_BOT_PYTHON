"""
plc_ladder_db / ladder_eval(게이트웨이 값) / plc_symptom_cache / plc_diagnosis_service 단위 테스트
— 실제 DB·PLC·LLM 없이 가짜로 돈다.
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_plc_ladder
"""
import unittest

from app.core import ladder_diagnosis
from app.core.ladder_eval import Values, evaluate, collect_unknowns, name_of, onoff_words
from app.core.plc_gateway import ReadResult
from app.core.plc_ladder_db import LadderDb, SnapshotSource, assemble_trees
from app.core import plc_symptom_cache as sc
from app.core.plc_diagnosis_service import diagnose_device

PLC_ID, PLC_CODE = 1, "MISSSSSSSSS"

# ---------------------------------------------------------------
# 가짜 래더 — M601(OUT: M302 AND NOT X20E AND C190>=K12, SET: M303), M302(OUT: X21)
# ---------------------------------------------------------------
OUTPUTS = [
    {"outputId": 10, "device": "M601", "categoryId": 1, "categoryCode": "AUTO", "categoryName": "자동",
     "controlType": "OUT", "section": "1실", "startStepNo": 100, "endStepNo": 110, "incompleteYn": "N"},
    {"outputId": 11, "device": "M601", "categoryId": 1, "categoryCode": "AUTO", "categoryName": "자동",
     "controlType": "SET", "section": None, "startStepNo": 200, "endStepNo": 205, "incompleteYn": "N"},
    {"outputId": 20, "device": "M302", "categoryId": 1, "categoryCode": "AUTO", "categoryName": "자동",
     "controlType": "OUT", "section": None, "startStepNo": 50, "endStepNo": 55, "incompleteYn": "N"},
]
NODES = [
    # output 10: AND(M302, NOT X20E, C190 >= K12)
    {"id": 100, "output_id": 10, "parent_node_id": None, "node_type": "AND", "device": None, "compare_op": None,
     "compare_size": None, "const_value": None, "edge": None, "seq": 0},
    {"id": 103, "output_id": 10, "parent_node_id": 100, "node_type": "COMPARE", "device": "C190", "compare_op": ">=",
     "compare_size": "W", "const_value": "K12", "edge": None, "seq": 2},
    {"id": 101, "output_id": 10, "parent_node_id": 100, "node_type": "CONTACT", "device": "M302", "compare_op": None,
     "compare_size": None, "const_value": None, "edge": None, "seq": 0},
    {"id": 102, "output_id": 10, "parent_node_id": 100, "node_type": "NOT_CONTACT", "device": "X20E", "compare_op": None,
     "compare_size": None, "const_value": None, "edge": None, "seq": 1},
    # output 11: M303
    {"id": 110, "output_id": 11, "parent_node_id": None, "node_type": "CONTACT", "device": "M303", "compare_op": None,
     "compare_size": None, "const_value": None, "edge": None, "seq": 0},
    # output 20: X21
    {"id": 200, "output_id": 20, "parent_node_id": None, "node_type": "CONTACT", "device": "X21", "compare_op": None,
     "compare_size": None, "const_value": None, "edge": None, "seq": 0},
]
COMMENTS = {"M601": "1실 자동운전", "M302": "자동 준비", "C190": "투입 카운트"}   # X20E, M303, X21 은 코멘트 없음


def fake_query(sql, params):
    s = " ".join(sql.split())
    if "FROM ez_bot_mes.bot_adm_plc WHERE plc_code" in s:
        return [{"id": PLC_ID, "plc_code": PLC_CODE, "plc_name": "테스트", "instr_set": "MELSEC_Q"}] \
            if params["c"] == PLC_CODE else []
    if "bot_adm_plc_facility" in s:
        return [{"id": PLC_ID, "plc_code": PLC_CODE, "plc_name": "테스트", "instr_set": "MELSEC_Q"}] \
            if params["fac"] == "2420M011" else []
    if "AS outputId" in s:
        return [o for o in OUTPUTS if o["device"] == params["d"]]
    if "bot_adm_plc_condition_node" in s:
        ids = {v for k, v in params.items() if k.startswith("o")}
        return [n for n in NODES if n["output_id"] in ids]
    if "SELECT DISTINCT o.device" in s:
        devs = {v for k, v in params.items() if k.startswith("d")}
        return [{"device": d} for d in sorted({o["device"] for o in OUTPUTS} & devs)]
    # 낱말 검색(2026-11-30) — 코멘트 표에서 k0, k1 … 로 넓게 찾고 출력 수를 붙인다
    if "LIKE" in s and "bot_adm_plc_device_comment c" in s:
        kws = [v.strip("%").replace("\\", "") for k, v in params.items() if k.startswith("k")]
        return [{"device": d, "comment": c, "output_count": sum(o["device"] == d for o in OUTPUTS)}
                for d, c in COMMENTS.items() if any(k.upper() in d or k.upper() in (c or "").upper() for k in kws)]
    if "o.device IN" in s and "output_count" in s:
        devs = {v for k, v in params.items() if k.startswith("d")}
        return [{"device": d, "output_count": sum(o["device"] == d for o in OUTPUTS)}
                for d in sorted({o["device"] for o in OUTPUTS} & devs)]
    if "device IN" in s and "bot_adm_plc_device_comment" in s:
        devs = {v for k, v in params.items() if k.startswith("d")}
        return [{"device": d, "comment": c} for d, c in COMMENTS.items() if d in devs]
    if "LIKE" in s:
        kw = params["kw"].strip("%").replace("\\", "")
        if "COUNT(*) AS output_count" in s:
            devs = sorted({o["device"] for o in OUTPUTS})
            return [{"device": d, "comment": COMMENTS.get(d), "output_count": sum(o["device"] == d for o in OUTPUTS)}
                    for d in devs if kw.upper() in d or kw in (COMMENTS.get(d) or "")]
        return [{"device": d, "comment": c} for d, c in COMMENTS.items() if kw.upper() in d or kw in c]
    raise AssertionError(f"예상하지 못한 SQL: {s[:120]}")


def G(**kw):
    """게이트웨이 정규화 값"""
    return {"ok": True, **kw}


class LadderDbTest(unittest.TestCase):
    def setUp(self):
        self.db = LadderDb(query=fake_query)

    def test_device_view_matches_java_shape(self):
        v = self.db.device_view(PLC_ID, "m601")
        self.assertEqual(v["device"], "M601")
        self.assertEqual(v["comment"], "1실 자동운전")
        self.assertEqual(list(v["outputs"]), ["OUT", "SET"])          # 자바 OUTPUT_ORDER 순서
        out = v["outputs"]["OUT"][0]
        self.assertEqual(out["outputId"], 10)
        tree = out["tree"]
        self.assertEqual(tree["type"], "AND")
        self.assertEqual([c["device"] for c in tree["children"]], ["M302", "X20E", "C190"])   # seq 순
        m302, x20e, c190 = tree["children"]
        self.assertTrue(m302["expandable"])                           # M302 는 출력으로도 쓰임
        self.assertFalse(x20e["expandable"])
        self.assertEqual(m302["comment"], "자동 준비")
        self.assertIsNone(x20e["comment"])
        self.assertEqual((c190["compareOp"], c190["constValue"], c190["comment"]), (">=", "K12", "투입 카운트"))

    def test_device_without_outputs(self):
        v = self.db.device_view(PLC_ID, "X20E")
        self.assertEqual(v["outputs"], {})

    def test_search_exact_first_and_comment_only(self):
        r = self.db.search_devices(PLC_ID, "M302")
        self.assertEqual(r[0]["device"], "M302")
        r = self.db.search_devices(PLC_ID, "카운트")                  # 출력은 없고 코멘트만 있는 C190
        self.assertEqual([(x["device"], x["output_count"]) for x in r], [("C190", 0)])
        self.assertEqual(self.db.search_devices(PLC_ID, "  "), [])

    def test_plcs_for_facility(self):
        self.assertEqual(self.db.plcs_for_facility("2420M011")[0]["plc_code"], PLC_CODE)
        self.assertEqual(self.db.plcs_for_facility("NONE"), [])

    def test_collect_for_diagnosis_follows_expandable_once(self):
        views, needed = self.db.collect_for_diagnosis(PLC_ID, "M601", max_depth=2)
        self.assertEqual(sorted(views), ["M302", "M601"])
        self.assertEqual(needed[0], "M601")
        self.assertTrue({"M302", "X20E", "C190", "M303", "X21"} <= set(needed))
        _, needed = self.db.collect_for_diagnosis(PLC_ID, "M601", limit=3)
        self.assertEqual(len(needed), 3)

    def test_assemble_trees_parent_after_child_rows(self):
        roots = assemble_trees(list(reversed(NODES)))
        self.assertEqual([c["device"] for c in roots[10]["children"]], ["M302", "X20E", "C190"])


class GatewayValuesTest(unittest.TestCase):
    def test_counter_contact_and_compare_differ(self):
        v = Values({"C190": G(on=True, current=7)})
        self.assertIs(v.bit("C190"), True)          # 접점은 on
        self.assertEqual(v.get("C190"), 7)          # 비교는 current
        cmp_node = {"type": "COMPARE", "device": "C190", "compareOp": ">=", "constValue": "K12"}
        self.assertIs(evaluate(cmp_node, v), False)

    def test_failed_and_uncertain_are_unknown(self):
        v = Values({"M302": {"ok": False, "reason": "uncertain", "last": {"ok": True, "on": True}}})
        self.assertIsNone(v.bit("M302"))           # 직전 값(last)을 판정에 쓰지 않는다

    def test_word_unverified(self):
        v = Values({"D100": G(value=500, judgeable=False)})
        node = {"type": "COMPARE", "device": "D100", "compareOp": ">", "constValue": "K50"}
        self.assertIsNone(evaluate(node, v))
        self.assertEqual(collect_unknowns(node, v)[0]["why"], "unverified")

    def test_bit_without_number(self):
        v = Values({"M302": G(on=False)})
        self.assertIs(v.bit("M302"), False)
        self.assertEqual(v.get("M302"), 0)

    def test_numeric_values_still_work(self):
        v = Values({"M302": 1, "D100": "350"})
        self.assertIs(v.bit("M302"), True)
        self.assertEqual(v.get("D100"), 350)

    def test_name_of_no_comment(self):
        self.assertEqual(name_of("X20E", None), "X20E (코멘트 없음)")
        self.assertEqual(name_of("M302", "자동 준비"), "M302(자동 준비)")
        self.assertEqual(name_of("K12", None), "K12")


def diag(values):
    db = LadderDb(query=fake_query)
    views, _ = db.collect_for_diagnosis(PLC_ID, "M601")
    return ladder_diagnosis.diagnose(SnapshotSource(db, PLC_ID, views, values), PLC_ID, "M601")


BLOCKED = {"M601": G(on=False), "M302": G(on=False), "X20E": G(on=True), "C190": G(on=False, current=3),
           "M303": G(on=False), "X21": G(on=False)}


class SymptomKeyTest(unittest.TestCase):
    def out10(self, values):
        return next(e for e in diag(values)["outputs"] if e["output_id"] == 10)

    def test_state_key_lists_off_addresses(self):
        e = self.out10(BLOCKED)
        self.assertEqual(sc.state_key(e["blockers"]), "M302=OFF | NOT[C190>=K12] | X20E=ON")

    def test_different_off_set_gives_different_key(self):
        a = sc.state_key(self.out10(BLOCKED)["blockers"])
        b = sc.state_key(self.out10({**BLOCKED, "M302": G(on=True)})["blockers"])
        self.assertNotEqual(a, b)
        self.assertNotIn("M302", b)

    def test_current_value_not_in_key(self):
        a = sc.state_key(self.out10(BLOCKED)["blockers"])
        b = sc.state_key(self.out10({**BLOCKED, "C190": G(on=False, current=9)})["blockers"])
        self.assertEqual(a, b)

    def test_comment_change_changes_cache_key(self):
        e = self.out10(BLOCKED)
        st = sc.state_key(e["blockers"])
        k1 = sc.cache_key(10, st, sc._comment_signature("M601", "1실 자동운전", e["blockers"]))
        k2 = sc.cache_key(10, st, sc._comment_signature("M601", "1실 자동", e["blockers"]))
        self.assertNotEqual(k1, k2)

    def test_facts_have_no_current_values_and_mark_no_comment(self):
        facts = sc.build_facts("M601", "1실 자동운전", "OUT", self.out10(BLOCKED)["blockers"])
        self.assertIn("X20E (코멘트 없음)", facts)
        self.assertIn("M302(자동 준비)", facts)
        self.assertNotIn("3", facts.replace("C190", "").replace("M302", "").replace("M601", ""))


class ValidateTest(unittest.TestCase):
    FACTS = "대상: M601(1실 자동운전)\n- M302(자동 준비) 이(가) 켜져 있어야 하는데 꺼져 있음\n- 비교 조건 C190 >= K12"

    def test_accepts_grounded(self):
        t, why = sc.validate_answer("M302(자동 준비)가 꺼져 있고 C190이 K12 이상이 아니라 M601이 켜지지 않습니다.", self.FACTS)
        self.assertIsNone(why)
        self.assertTrue(t)

    def test_rejects_real_bad_answer_2026_10_23(self):
        # 실제 PLC·LLM 시험에서 나온 설명 — 코멘트("항상 OFF")와 반대 해석, 지어낸 배경, 판정과 반대 주장, 꼬리 찌꺼기
        bad = ("M132(승온 정지)가 SET되지 않은 이유는 세 가지 주요 조건이 충족되지 않았기 때문입니다. 먼저, 항상 켜져 있어야 하는 "
               "SM401이 꺼져 있으며, 이는 승온 제어의 필수 전제 조건입니다. 또한, 분당 승온을 시작하는 M130이 꺼져 있어 승온 "
               "프로세스가 시작되지 않았음이 확인됩니다. 마지막으로, 필요한 상태인 T10도 꺼져 있어 전체 시스템의 조건을 만족시키지 "
               "못하고 있습니다. 이러한 이유로 M132(승온 정지) 신호는 현재 SET 상태를 유지하고 있습니다. \n\n"
               "주소(SM401 항상 OFF), 주소(M130 OFF), 주소(T10 OFF) (코멘트 없음)")
        facts = "대상: M132(승온 정지)\n- SM401(항상 OFF) …\n- M130(분당 승온 시작) …\n- T10 (코멘트 없음) …"
        self.assertIsNone(sc.validate_answer(bad, facts, required={"M132", "SM401", "M130", "T10"}, control_type="SET")[0])

    def test_rejects_contradiction_and_missing_cause(self):
        facts = "대상: M132(승온 정지)\n- SM401(항상 OFF)\n- M130(분당 승온 시작)"
        req = {"M132", "SM401", "M130"}
        self.assertIsNone(sc.validate_answer("SM401(항상 OFF)와 M130(분당 승온 시작) 때문에 M132(승온 정지)는 SET 상태입니다.",
                                             facts, required=req, control_type="SET")[0])
        self.assertIsNone(sc.validate_answer("M130(분당 승온 시작)이 꺼져 있어 M132(승온 정지)가 SET 되지 않습니다.",
                                             facts, required=req, control_type="SET")[0])     # SM401 빠짐
        ok, why = sc.validate_answer("SM401(항상 OFF)과 M130(분당 승온 시작)이 꺼져 있기 때문에 M132(승온 정지)가 SET 되지 않습니다.",
                                     facts, required=req, control_type="SET")
        self.assertIsNone(why)

    def test_normalize_names_adds_comment_or_no_comment(self):
        names = {"X0F": "X0F (코멘트 없음)", "X20": "X20 (코멘트 없음)", "X20E": "X20E (코멘트 없음)",
                 "M110": "M110 (코멘트 없음)", "SM401": "SM401(항상 OFF)"}
        out = sc.normalize_names("X0F와 X20E, SM401이 꺼져 있어 M110 (코멘트 없음) 이(가) 켜지지 않습니다. X0F 다시", names)
        self.assertEqual(out, "X0F (코멘트 없음)와 X20E (코멘트 없음), SM401(항상 OFF)이 꺼져 있어 "
                              "M110 (코멘트 없음) 이(가) 켜지지 않습니다. X0F 다시")
        self.assertEqual(sc.normalize_names("M132(승온 정지)가", {"M132": "M132(승온 정지)"}), "M132(승온 정지)가")
        # 실제 시험(M110): LLM이 붙인 엉뚱한 괄호는 지우고 올바른 표기로
        out = sc.normalize_names("X0F (켜져 있지 않음), X20E (켜져 있지 않음) 때문에 M110 (코멘트 없음) 이(가) 켜지지 않습니다. "
                                 "X0F (꺼짐) 확인", {"X0F": "X0F (코멘트 없음)", "X20E": "X20E (코멘트 없음)",
                                                    "M110": "M110 (코멘트 없음)"})
        self.assertEqual(out, "X0F (코멘트 없음), X20E (코멘트 없음) 때문에 M110 (코멘트 없음) 이(가) 켜지지 않습니다. X0F 확인")

    def test_rejects_new_address_number_markdown(self):
        self.assertIsNone(sc.validate_answer("X99 센서를 확인하세요.", self.FACTS)[0])
        self.assertIsNone(sc.validate_answer("C190 현재값이 37이라서 그렇습니다.", self.FACTS)[0])
        self.assertIsNone(sc.validate_answer("**M302** 가 꺼짐", self.FACTS)[0])
        self.assertIsNone(sc.validate_answer("   ", self.FACTS)[0])


class FakeStore:
    def __init__(self, rows=None):
        self.rows = dict(rows or {})      # key → row
        self.saved, self.touched = [], []

    def get(self, plc, key):
        return self.rows.get(key)

    def touch(self, row_id):
        self.touched.append(row_id)

    def save(self, **kw):
        self.saved.append(kw)
        self.rows[kw["key"]] = {"id": len(self.rows) + 1, "answer": kw["answer"], "source": "LLM"}


class ExplainTest(unittest.TestCase):
    GOOD = "M302(자동 준비)가 꺼져 있고 X20E (코멘트 없음)이 켜져 있으며 C190이 K12 이상이 아니어서 M601이 켜지지 않습니다."
    # 저장·표시되는 문장 — 코드가 주소 표기를 확정한다 (C190 → C190(투입 카운트), M601 → M601(1실 자동운전))
    SAVED = ("M302(자동 준비)가 꺼져 있고 X20E (코멘트 없음)이 켜져 있으며 C190(투입 카운트)이 K12 이상이 아니어서 "
             "M601(1실 자동운전)이 켜지지 않습니다.")

    def setUp(self):
        self.res = diag(BLOCKED)
        self.e10 = next(e for e in self.res["outputs"] if e["output_id"] == 10)
        self.calls = []

    def llm(self, text):
        def f(prompt, session_id=None):
            self.calls.append(prompt)
            return text
        return f

    def test_miss_calls_llm_and_saves(self):
        store = FakeStore()
        r = sc.explain_output(PLC_CODE, "M601", "1실 자동운전", self.e10, store=store, llm=self.llm(self.GOOD))
        self.assertEqual(r, {"text": self.SAVED, "source": "LLM", "llmCalled": True})
        self.assertEqual(len(store.saved), 1)
        self.assertEqual(store.saved[0]["output_id"], 10)
        self.assertIn("X20E (코멘트 없음)", self.calls[0])

    def test_hit_uses_db_without_llm(self):
        store = FakeStore()
        sc.explain_output(PLC_CODE, "M601", "1실 자동운전", self.e10, store=store, llm=self.llm(self.GOOD))
        self.calls.clear()
        r = sc.explain_output(PLC_CODE, "M601", "1실 자동운전", self.e10, store=store, llm=self.llm("다른 답"))
        self.assertEqual(r["source"], "DB")
        self.assertEqual(r["text"], self.SAVED)
        self.assertEqual(self.calls, [])
        self.assertEqual(len(store.touched), 1)

    def test_bad_llm_not_saved(self):
        store = FakeStore()
        r = sc.explain_output(PLC_CODE, "M601", "1실 자동운전", self.e10, store=store, llm=self.llm("Y77을 확인하세요."))
        self.assertEqual(r, {"text": None, "source": None, "llmCalled": True})
        self.assertEqual(store.saved, [])

    def test_not_explained_when_satisfied_or_rst(self):
        ok = diag({**BLOCKED, "M302": G(on=True), "X20E": G(on=False), "C190": G(on=True, current=20)})
        e = next(x for x in ok["outputs"] if x["output_id"] == 10)
        self.assertIs(e["result"], True)
        self.assertEqual(sc.explain_output(PLC_CODE, "M601", None, e, store=FakeStore(), llm=self.llm(self.GOOD))["source"], None)
        rst = dict(self.e10, control_type="RST")
        self.assertEqual(sc.explain_output(PLC_CODE, "M601", None, rst, store=FakeStore(), llm=self.llm(self.GOOD))["source"], None)
        self.assertEqual(self.calls, [])

    def test_render_includes_explanation_and_no_comment(self):
        text = ladder_diagnosis.render_answer(self.res, {10: self.GOOD})
        self.assertIn("설명: " + self.GOOD, text)
        self.assertIn("X20E (코멘트 없음)", text)


class StoreSqlTest(unittest.TestCase):
    def test_delete_and_save_sql(self):
        writes = []
        store = sc.SymptomCacheStore(query=lambda s, p: [], write=lambda s, p: writes.append((" ".join(s.split()), p)) or 2)
        self.assertEqual(store.delete_device(PLC_CODE, "m601"), 2)
        self.assertEqual(writes[-1][1], {"p": PLC_CODE, "d": "M601"})
        store.delete_orphans(PLC_CODE)
        self.assertIn("output_id NOT IN", writes[-1][0])
        store.save(plc_code=PLC_CODE, device="M601", output_id=10, control_type="OUT", key="k", state="s", facts="f", answer="a")
        self.assertIn("IF(source = 'ADMIN', answer, VALUES(answer))", writes[-1][0])   # 관리자 수정본은 덮어쓰지 않음


class FakeGateway:
    def __init__(self, values, status=200, ok=True):
        self.values, self.status, self.ok = values, status, ok
        self.calls = []

    async def read(self, plc_code, addresses, user=None):
        self.calls.append(list(addresses))
        vals = {a: self.values[a] for a in addresses if a in self.values}
        body = {"ok": self.ok, "readAt": "2026-10-23T17:00:00+09:00", "state": "normal" if self.ok else "recovering",
                "warnings": [], "values": vals, "message": None if self.ok else "통신 불안정 — 잠시 후 다시 시도"}
        return ReadResult(self.status, body)


class ServiceTest(unittest.IsolatedAsyncioTestCase):
    async def test_one_plc_read_and_explanations(self):
        gw = FakeGateway(BLOCKED)
        store = FakeStore()
        llm_calls = []

        def llm(prompt, session_id=None):
            llm_calls.append(prompt)
            # 출력 10(OUT) 판정 결과일 때만 올바른 설명, 그 외(SET)는 검증에서 버려질 답
            return ExplainTest.GOOD if "X20E" in prompt and "출력 종류: 코일(OUT)" in prompt else "설명 불가"

        r = await diagnose_device(PLC_CODE, "m601", gateway=gw, db=LadderDb(query=fake_query), store=store, llm=llm)
        self.assertTrue(r["ok"])
        self.assertEqual(len(gw.calls), 1)                    # PLC는 한 번만 읽는다
        self.assertIn("M302", gw.calls[0])
        self.assertTrue(r["readOk"])
        self.assertIn("설명: " + onoff_words(ExplainTest.SAVED), r["answer"])   # 2026-12-31: 켜져/꺼져 → ON되어/OFF되어
        self.assertEqual([x["source"] for x in r["explanations"]], ["LLM"])

    async def test_llm_cap(self):
        gw = FakeGateway(BLOCKED)
        calls = []
        r = await diagnose_device(PLC_CODE, "M601", gateway=gw, db=LadderDb(query=fake_query), store=FakeStore(),
                                  llm=lambda p, s=None: calls.append(p) or "설명", max_llm=1)
        self.assertTrue(r["ok"])
        self.assertLessEqual(len(calls), 1)

    async def test_unreadable_plc_still_answers_with_unknowns(self):
        gw = FakeGateway({k: {"ok": False, "reason": "uncertain"} for k in BLOCKED}, status=503, ok=False)
        r = await diagnose_device(PLC_CODE, "M601", gateway=gw, db=LadderDb(query=fake_query), store=FakeStore(),
                                  llm=lambda p, s=None: "x")
        self.assertTrue(r["ok"])
        self.assertFalse(r["readOk"])
        self.assertTrue(r["answer"].startswith("※ 통신 불안정"))
        self.assertEqual(r["explanations"], [])

    async def test_unknown_plc(self):
        r = await diagnose_device("NOPE", "M601", gateway=FakeGateway({}), db=LadderDb(query=fake_query), store=FakeStore())
        self.assertEqual(r["error"], "plc_not_found")


if __name__ == "__main__":
    unittest.main()
