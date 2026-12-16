"""
scada_status.py 의 "DB 테스트 모드" + 자유 입력 개선 단위 테스트 — DB/네트워크 없이 돈다.
실행: (ez_bot 폴더에서)  python -m unittest app.core.test_scada_status_testmode
"""
import os
import unittest
from unittest import mock

os.environ.setdefault("DATABASE_URL", "sqlite://")      # scada_status 가 import 될 때 engine 을 만들기 때문

try:
    from app.core import scada_status as ss
except ImportError:
    import scada_status as ss


class AddressTest(unittest.TestCase):
    def test_canon_and_first_address(self):
        self.assertEqual(ss._canon_text("X041"), "X41")
        self.assertEqual(ss._canon_text("x0a"), "X0A")          # 첫 글자가 A~F면 0을 붙인 표기 (엑셀/래더와 동일)
        self.assertEqual(ss._canon_text("Y014F"), "Y14F")
        self.assertEqual(ss._canon_text("M0100"), "M100")
        self.assertIsNone(ss._canon_text("name_M100"))
        self.assertIsNone(ss._canon_text("유조"))
        self.assertEqual(ss._first_address("M300값"), "M300")      # 한글 조사가 바로 붙어도
        self.assertEqual(ss._first_address("x41 켜져 있어"), "X41")
        self.assertIsNone(ss._first_address("SC-CH1 Error"))       # 영문 코멘트가 주소로 오인되면 안 됨
        self.assertIsNone(ss._first_address("UC24 PredefinProtocolReady"))


class ParseTest(unittest.TestCase):
    def test_write_value(self):
        f = ss.extract_write_value
        self.assertEqual(f("X41 1로 써줘"), 1.0)                    # 예전: 주소의 41을 값으로 읽었음
        self.assertEqual(f("1존 SV 850으로 써줘"), 850.0)           # 예전: 이름의 1을 값으로 읽었음
        self.assertEqual(f("D100 85.5로 설정해줘"), 85.5)
        self.assertEqual(f("Y0E 값 0 입력해줘"), 0.0)
        self.assertEqual(f("X41 -5로 바꿔줘"), -5.0)
        self.assertEqual(f("850 써줘"), 850.0)                      # 예전 동작 그대로
        self.assertIsNone(f("X41 써줘"))                            # 값이 없으면 None → "쓸 값을 찾지 못했습니다"

    def test_query_text_keeps_digits(self):
        t = ss.extract_tag_query_text
        self.assertEqual(t("M300값 보여줘"), "M300")                # 예전: "M" 만 남아서 못 찾았음
        self.assertEqual(t("X41 1로 써줘"), "X41")
        self.assertEqual(t("1존 SV 850으로 써줘"), "1존 SV")
        self.assertEqual(t("유조 입구문폐 값 보여줘"), "유조 입구문폐")   # 예전 동작 그대로
        self.assertEqual(t("가열램프 1 써줘"), "가열램프")
        self.assertEqual(t("유조 온도 알려줘"), "유조 온도")

    def test_is_test_source(self):
        self.assertTrue(ss.is_test_source({"poll_base_url": "db://tb_test_plc", "db_env_key": "K"}))
        self.assertFalse(ss.is_test_source({"poll_base_url": "http://192.168.1.45:5050", "db_env_key": "K"}))
        self.assertFalse(ss.is_test_source({"poll_base_url": None}))
        self.assertFalse(ss.is_test_source(None))

    def test_to_number(self):
        from decimal import Decimal
        self.assertEqual(ss._to_number(Decimal("1.000000")), 1)
        self.assertIsInstance(ss._to_number(Decimal("1.000000")), int)
        self.assertEqual(ss._to_number(Decimal("85.500000")), 85.5)
        self.assertIsNone(ss._to_number(None))
        self.assertIsNone(ss._to_number("abc"))


TAGS = [  # (name, address, comment) — 폴더 1(입력), 폴더 2(출력)
    {"folder_id": 1, "name": "X41", "address": "X41", "comment": "입구보조롤라하강", "type": "BIT"},
    {"folder_id": 1, "name": "X47", "address": "X47", "comment": "유조 입구문폐", "type": "BIT"},
    {"folder_id": 1, "name": "X0A8", "address": "X0A8", "comment": "유조 입구문폐", "type": "BIT"},
    {"folder_id": 1, "name": "X0A", "address": "X0A", "comment": None, "type": "BIT"},
    {"folder_id": 1, "name": "X40", "address": "X40", "comment": "침탄로입구위치", "type": "BIT"},
    {"folder_id": 1, "name": "X50", "address": "X50", "comment": "유조", "type": "BIT"},          # 더 짧은 코멘트
    {"folder_id": 1, "name": "X51", "address": "X51", "comment": "유조 입구", "type": "BIT"},
    {"folder_id": 2, "name": "Y0C6", "address": "Y0C6", "comment": "유조 입구문폐", "type": "BIT"},
    {"folder_id": 2, "name": "Y40", "address": "Y40", "comment": None, "type": "BIT"},
]


def fake_defs(fac_code, folder_id, test, ordered=False):
    return [{k: v for k, v in t.items() if k != "folder_id"} for t in TAGS if t["folder_id"] == folder_id]


class FindTest(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(ss, "get_scada_mapping", return_value={"monitor_folder": [1, 2], "alarm_folder": []}),
                  mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "db://x", "db_env_key": "K"}),
                  mock.patch.object(ss, "_tag_defs", side_effect=fake_defs)]
        for p in self.p: p.start()
        self.addCleanup(lambda: [p.stop() for p in self.p])

    def names(self, q):
        return [t["name"] for t in ss.find_tags_by_query("F", q)]

    def test_exact_address_variants(self):
        self.assertEqual(self.names("X41"), ["X41"])
        self.assertEqual(self.names("x41"), ["X41"])
        self.assertEqual(self.names("X041"), ["X41"])             # 앞자리 0 다르게 입력해도
        self.assertEqual(self.names("X0a"), ["X0A"])
        self.assertEqual(self.names("X41번"), ["X41"])             # 문장 속 주소

    def test_comment_inside_query(self):
        self.assertEqual(self.names("침탄로입구위치"), ["X40"])

    def test_duplicate_comments_return_all(self):
        self.assertEqual(sorted(self.names("유조 입구문폐")), ["X0A8", "X47", "Y0C6"])   # 하나만 고르면 안 됨

    def test_longest_comment_wins(self):
        # "유조 입구문폐"에는 '유조', '유조 입구', '유조 입구문폐'가 다 들어있지만 가장 구체적인 것만
        self.assertTrue(all(t["comment"] == "유조 입구문폐" for t in ss.find_tags_by_query("F", "유조 입구문폐")))

    def test_partial_token_fallback_and_none(self):
        self.assertEqual(sorted(self.names("입구문폐 유조")), ["X0A8", "X47", "Y0C6"])     # 낱말 순서가 달라도
        self.assertEqual(self.names("존재하지않는이름"), [])
        self.assertEqual(self.names(""), [])

    def test_compat_single(self):
        self.assertEqual(ss.find_tag_by_query("F", "X41")["name"], "X41")
        self.assertIsNone(ss.find_tag_by_query("F", "없는이름"))


class AnswerTest(unittest.TestCase):
    def setUp(self):
        self.writes = []
        self.p = [mock.patch.object(ss, "get_scada_mapping", return_value={"monitor_folder": [1, 2], "alarm_folder": []}),
                  mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "db://x", "db_env_key": "K"}),
                  mock.patch.object(ss, "_tag_defs", side_effect=fake_defs),
                  mock.patch.object(ss, "fetch_scada_folder_values", side_effect=lambda f, fid: {"X41": 1, "X47": 0, "X40": None}),
                  mock.patch.object(ss, "can_write_scada", side_effect=lambda uid: uid == "admin"),
                  mock.patch.object(ss, "write_tag_value", side_effect=lambda f, n, v: (self.writes.append((n, v)), {"success": True})[1])]
        for p in self.p: p.start()
        self.addCleanup(lambda: [p.stop() for p in self.p])

    def ask(self, q, uid="guest"):
        return ss.answer_tag_query("2420M011", q, uid)

    def test_read_by_address_and_comment(self):
        self.assertEqual(self.ask("X41 값 보여줘"), "'입구보조롤라하강' (X41) 현재값: 1")    # 예전: 주소의 숫자가 지워져서 못 찾음
        self.assertEqual(self.ask("침탄로입구위치 값"), "'침탄로입구위치' (X40) 현재값: 없음 (값이 아직 등록되지 않았거나 읽지 못했어요)")
        self.assertIn("찾을 수 없습니다", self.ask("X99 값 보여줘"))

    def test_write_uses_the_right_number(self):
        self.assertEqual(self.ask("X41 1로 써줘", "admin"), "'입구보조롤라하강' (X41)에 1.0(을)를 적용했습니다.")
        self.assertEqual(self.writes, [("X41", 1.0)])               # 예전 로직이면 41.0 이 쓰였을 자리
        self.writes.clear()
        self.ask("X40 0 써줘", "admin")
        self.assertEqual(self.writes, [("X40", 0.0)])

    def test_no_permission_no_write(self):
        self.assertIn("권한이 있는 계정만", self.ask("X41 1로 써줘", "guest"))
        self.assertEqual(self.writes, [])

    def test_ambiguous_asks_instead_of_guessing(self):
        a = self.ask("유조 입구문폐 값 보여줘")
        self.assertIn("3개예요", a)
        for addr in ("X47", "X0A8", "Y0C6"):
            self.assertIn(f"({addr})", a)
        self.assertEqual(self.ask("유조 입구문폐 1로 써줘", "admin").count("3개예요"), 1)
        self.assertEqual(self.writes, [])                            # 후보가 여러 개면 절대 쓰지 않음

    def test_missing_value_message(self):
        self.assertIn("쓸 값을 찾지 못했습니다", self.ask("X41 써줘", "admin"))
        self.assertEqual(self.writes, [])


class NoCommentColumnTest(unittest.TestCase):
    """서버의 ez_scada.folders_tags 에 comment 컬럼이 없을 때 500 대신 코멘트 없이 조회"""
    def test_fallback_without_comment_column(self):
        calls = []
        def fake_exec(fac, sql, params=None):
            calls.append(" ".join(sql.split()))
            if "comment" in calls[-1] and "NULL AS comment" not in calls[-1]:
                raise Exception("(pymysql.err.OperationalError) (1054, \"Unknown column 'comment' in 'field list'\")")
            return [{"name": "name_4", "address": "M1020", "comment": None}]
        with mock.patch.object(ss, "execute_scada_query", side_effect=fake_exec):
            ss._warned_no_comment = False
            rows = ss._tag_defs("F", 1, test=False, ordered=True)
        self.assertEqual(rows[0]["name"], "name_4")
        self.assertEqual(len(calls), 2)
        self.assertIn("SELECT name, address, comment FROM ez_scada.folders_tags", calls[0])   # 처음엔 원래 SQL
        self.assertIn("NULL AS comment", calls[1])
        self.assertTrue(calls[1].endswith("ORDER BY name"))

    def test_other_errors_are_not_swallowed(self):
        with mock.patch.object(ss, "execute_scada_query", side_effect=Exception("(1146, \"Table doesn't exist\")")):
            with self.assertRaises(Exception):
                ss._tag_defs("F", 1, test=False)

    def test_normal_path_unchanged(self):
        with mock.patch.object(ss, "execute_scada_query", return_value=[{"name": "a", "address": "b", "comment": "c"}]) as m:
            ss._tag_defs("F", 1, test=False, ordered=True)
        self.assertEqual(m.call_count, 1)                                   # 정상이면 한 번만 조회


class MockModeTest(unittest.TestCase):
    """mock(HTTP) 방식 — 값은 API, 태그 목록은 tb_test_plc_* (테스트 폴더만)"""
    HTTP_SRC = {"poll_base_url": "http://192.168.1.101:5050", "db_env_key": "K"}

    def test_test_folders_for(self):
        with mock.patch.object(ss, "get_scada_source", return_value=self.HTTP_SRC), \
             mock.patch.object(ss, "_test_folder_ids", return_value={9001}):
            self.assertEqual(ss._test_folders_for("F", [1, 9001]), {9001})       # HTTP 방식: 테스트 폴더만
        with mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "db://x", "db_env_key": "K"}):
            self.assertEqual(ss._test_folders_for("F", [1, 9001]), {1, 9001})    # db:// 방식: 전부

    def test_test_folder_ids_without_tables_is_empty(self):
        with mock.patch.object(ss, "execute_scada_query", side_effect=Exception("(1146, \"Table doesn't exist\")")):
            self.assertEqual(ss._test_folder_ids("F", [1, 2]), set())            # 테이블 없는 서버 = 기존 동작
        self.assertEqual(ss._test_folder_ids("F", []), set())

    def test_modal_picks_tables_per_folder(self):
        called = []
        def fake_defs(fac, fid, test, ordered=False):
            called.append((fid, test))
            return [{"name": f"t{fid}", "address": "X1", "comment": "c" if test else None}]
        def fake_exec(fac, sql, params=None):
            return [{"name": "입력(X)" if "tb_test_plc_folders" in sql else "읽기"}]
        with mock.patch.object(ss, "get_scada_mapping", return_value={"monitor_folder": [1, 9001], "alarm_folder": []}), \
             mock.patch.object(ss, "get_scada_source", return_value=self.HTTP_SRC), \
             mock.patch.object(ss, "_test_folder_ids", return_value={9001}), \
             mock.patch.object(ss, "_tag_defs", side_effect=fake_defs), \
             mock.patch.object(ss, "execute_scada_query", side_effect=fake_exec), \
             mock.patch.object(ss, "fetch_scada_folder_values", return_value={"t1": 5, "t9001": 1}):
            r = ss.get_folder_tags_with_values("F")
        self.assertEqual(sorted(called), [(1, False), (9001, True)])             # 폴더 1은 기존 방식, 9001은 테스트 테이블
        self.assertEqual([(f["folder_id"], f["folder_name"]) for f in r], [(9001, "입력(X)"), (1, "읽기")])   # 엑셀 탭이 앞
        self.assertEqual(r[0]["tags"][0]["value"], 1)                            # 값은 API 쪽에서

    def _resp(self, body, status=200, json_ok=True):
        r = mock.Mock(); r.raise_for_status = mock.Mock(); r.status_code = status
        if json_ok: r.json.return_value = body
        else: r.json.side_effect = ValueError("not json")
        return r

    def test_write_body_success_false_is_reported(self):
        with mock.patch.object(ss, "get_scada_source", return_value=self.HTTP_SRC):
            with mock.patch.object(ss.requests, "get", return_value=self._resp({"success": False, "message": "비트 주소(X0E)라서 0 또는 1만 적용할 수 있어요."})):
                r = ss.write_tag_value("F", "X0E", 7)
            self.assertEqual(r, {"success": False, "message": "비트 주소(X0E)라서 0 또는 1만 적용할 수 있어요."})
            with mock.patch.object(ss.requests, "get", return_value=self._resp({"success": False})):
                self.assertFalse(ss.write_tag_value("F", "X0E", 7)["success"])
            with mock.patch.object(ss.requests, "get", return_value=self._resp({"success": True, "name": "X0E"})):
                self.assertEqual(ss.write_tag_value("F", "X0E", 1), {"success": True})
            with mock.patch.object(ss.requests, "get", return_value=self._resp(None, json_ok=False)):
                self.assertEqual(ss.write_tag_value("F", "X0E", 1), {"success": True})   # 본문이 JSON 이 아니어도 예전처럼 성공
            with mock.patch.object(ss.requests, "get", return_value=self._resp([{"candidate": "a"}])):
                self.assertEqual(ss.write_tag_value("F", "X0E", 1), {"success": True})   # success 키가 없으면 예전 동작 그대로


class ListModeTest(unittest.TestCase):
    """조회 모달 목록 모드 — 코멘트 있는 것만 / 위로 / 전부 (모달 목록에만 적용)"""
    DEFS = [{"name": "X0", "address": "X0", "comment": None, "type": "BIT"},
            {"name": "X1", "address": "X1", "comment": "입구", "type": "BIT"},
            {"name": "X2", "address": "X2", "comment": "  ", "type": "BIT"},
            {"name": "X3", "address": "X3", "comment": "출구", "type": "BIT"}]

    def names(self, mode, test_folder=True):
        with mock.patch.object(ss, "get_scada_mapping", return_value={"monitor_folder": [9001], "alarm_folder": []}), \
             mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "http://x", "db_env_key": "K"}), \
             mock.patch.object(ss, "_test_folder_ids", return_value={9001} if test_folder else set()), \
             mock.patch.object(ss, "_tag_defs", return_value=[dict(d) for d in self.DEFS]), \
             mock.patch.object(ss, "execute_scada_query", return_value=[{"name": "폴더"}]), \
             mock.patch.object(ss, "fetch_scada_folder_values", return_value={}), \
             mock.patch.object(ss, "TEST_LIST_MODE", mode):
            return [t["name"] for t in ss.get_folder_tags_with_values("F")[0]["tags"]]

    def test_default_is_commented(self):
        self.assertEqual(ss.TEST_LIST_MODE, "commented")

    def test_modes(self):
        self.assertEqual(self.names("commented"), ["X1", "X3"])                    # 빈 칸/공백 코멘트는 코멘트 없음으로 봄
        self.assertEqual(self.names("first"), ["X1", "X3", "X0", "X2"])           # 코멘트 있는 것 먼저, 나머지는 원래 순서 유지
        self.assertEqual(self.names("all"), ["X0", "X1", "X2", "X3"])

    def test_not_applied_to_non_test_folders(self):
        self.assertEqual(self.names("commented", test_folder=False), ["X0", "X1", "X2", "X3"])   # 기존 폴더는 그대로

    def test_free_text_still_finds_uncommented_address(self):
        with mock.patch.object(ss, "get_scada_mapping", return_value={"monitor_folder": [9001], "alarm_folder": []}), \
             mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "http://x", "db_env_key": "K"}), \
             mock.patch.object(ss, "_test_folder_ids", return_value={9001}), \
             mock.patch.object(ss, "_tag_defs", return_value=[dict(d) for d in self.DEFS]), \
             mock.patch.object(ss, "TEST_LIST_MODE", "commented"):
            self.assertEqual([t["name"] for t in ss.find_tags_by_query("F", "X0")], ["X0"])    # 코멘트 없는 주소도 자유 입력으로는 조회 가능


class TabOrderTest(unittest.TestCase):
    """조회 모달 탭 순서 — 엑셀 입출력 탭(입력→출력)이 먼저, 그 뒤에 기존 폴더"""
    def tabs(self, mapped, test_ids, first=True):
        with mock.patch.object(ss, "get_scada_mapping", return_value={"monitor_folder": mapped, "alarm_folder": []}), \
             mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "http://x", "db_env_key": "K"}), \
             mock.patch.object(ss, "_test_folder_ids", return_value=set(test_ids)), \
             mock.patch.object(ss, "_tag_defs", return_value=[]), \
             mock.patch.object(ss, "execute_scada_query", side_effect=lambda f, sql, p=None: [{"name": f"폴더{p['fid']}"}]), \
             mock.patch.object(ss, "fetch_scada_folder_values", return_value={}), \
             mock.patch.object(ss, "TEST_FOLDERS_FIRST", first):
            return [f["folder_id"] for f in ss.get_folder_tags_with_values("F")]

    def test_default_on(self):
        self.assertTrue(ss.TEST_FOLDERS_FIRST)

    def test_excel_tabs_first_in_input_output_order(self):
        self.assertEqual(self.tabs([3, 9002, 1, 9001, 2], {9001, 9002}), [9001, 9002, 3, 1, 2])   # 기존 폴더는 원래 순서(3,1,2) 유지

    def test_legacy_only_facility_unchanged(self):
        self.assertEqual(self.tabs([3, 1, 2], set()), [3, 1, 2])

    def test_can_be_turned_off(self):
        self.assertEqual(self.tabs([1, 9002, 9001], {9001, 9002}, first=False), [1, 9002, 9001])


if __name__ == "__main__":
    unittest.main(verbosity=2)