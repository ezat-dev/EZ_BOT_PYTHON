import unittest
from datetime import datetime, timedelta

from app.core import notice as nt

NOW = datetime(2026, 12, 2, 12, 0)


def ev(i, key, status="OPEN", ok=0, cleared=False):
    return {"id": i, "source_key": key, "status": status, "ok_count": ok, "cleared": cleared}


class ReconcileTest(unittest.TestCase):
    def test_new_condition_inserted(self):
        acts = nt.reconcile([], [{"source_key": "A"}], NOW)
        self.assertEqual(acts[0][0], "insert")

    def test_open_seen_touched(self):
        acts = nt.reconcile([ev(1, "A")], [{"source_key": "A"}], NOW)
        self.assertEqual(acts, [("touch", 1, {"source_key": "A"})])

    def test_resolve_after_two_misses(self):
        self.assertEqual(nt.reconcile([ev(1, "A")], [], NOW), [("miss", 1, 1)])
        self.assertEqual(nt.reconcile([ev(1, "A", ok=1)], [], NOW), [("resolve", 1)])

    def test_flicker_resets(self):
        # 한 번 빠졌다가 다시 걸리면 touch(ok_count 0으로) — 완료되지 않는다
        self.assertEqual(nt.reconcile([ev(1, "A", ok=1)], [{"source_key": "A"}], NOW)[0][0], "touch")

    def test_acked_ongoing_not_reopened(self):
        acts = nt.reconcile([ev(1, "A", status="ACKED")], [{"source_key": "A"}], NOW)
        self.assertEqual(acts, [("ack_touch", 1)])

    def test_acked_clears_then_new_event(self):
        self.assertEqual(nt.reconcile([ev(1, "A", status="ACKED", ok=1)], [], NOW), [("ack_clear", 1)])
        # 풀린 뒤(cleared) 다시 생기면 새 알림 — _live_events 는 cleared 된 ACKED 를 돌려주지 않는다
        self.assertEqual(nt.reconcile([], [{"source_key": "A"}], NOW)[0][0], "insert")

    def test_duplicate_conditions_once(self):
        acts = nt.reconcile([], [{"source_key": "A"}, {"source_key": "A"}], NOW)
        self.assertEqual(len(acts), 1)


    def test_equip_resolves_on_first_miss(self):
        e = {**ev(1, "EQUIP:P1:M1"), "category": "EQUIP"}
        self.assertEqual(nt.reconcile([e], [], NOW), [("resolve", 1)])
        a = {**ev(2, "EQUIP:P1:M2", status="ACKED"), "category": "EQUIP"}
        self.assertEqual(nt.reconcile([a], [], NOW), [("ack_clear", 2)])

    def test_standard_still_needs_two(self):
        e = {**ev(1, "STD:MESH-01:소입1존"), "category": "TEMP"}
        self.assertEqual(nt.reconcile([e], [], NOW), [("miss", 1, 1)])


class EquipPolicyTest(unittest.TestCase):
    ITEMS = [{"plcCode": "P1", "device": "M1", "label": "M1(히터 과열)", "sinceText": "방금 켜짐"},
             {"plcCode": "P1", "device": "m2", "label": "M2(냉각수)", "sinceText": "5분 전부터"}]

    def test_no_policy_is_normal_once(self):
        out = nt.equip_conditions(self.ITEMS, {}, {("P1", "M1"): 0, ("P1", "M2"): 3})
        self.assertEqual([c["source_key"] for c in out], ["EQUIP:P1:M1", "EQUIP:P1:M2"])
        self.assertIn("오늘 1번째", out[0]["content"])      # 켜져 있으니 적어도 1번
        self.assertIn("오늘 3번째", out[1]["content"])
        self.assertEqual(out[0]["priority"], "NORMAL")
        self.assertEqual(out[0]["item"], "M1(히터 과열)")

    def test_critical_immediately(self):
        pol = {("P1", "M1"): {"priority": "CRITICAL", "notify_count": 5, "use_yn": "Y"}}
        out = nt.equip_conditions(self.ITEMS[:1], pol, {})
        self.assertEqual(out[0]["priority"], "CRITICAL")
        self.assertTrue(out[0]["item"].startswith("[긴급] "))

    def test_normal_count_threshold(self):
        pol = {("P1", "M1"): {"priority": "NORMAL", "notify_count": 3, "use_yn": "Y"}}
        self.assertEqual(nt.equip_conditions(self.ITEMS[:1], pol, {("P1", "M1"): 2}), [])
        out = nt.equip_conditions(self.ITEMS[:1], pol, {("P1", "M1"): 3})
        self.assertIn("오늘 3번째", out[0]["content"])

    def test_already_open_kept_below_threshold(self):
        # 자정이 지나 오늘 횟수가 줄어도 이미 올린 알림은 꺼질 때까지 유지
        pol = {("P1", "M1"): {"priority": "NORMAL", "notify_count": 3, "use_yn": "Y"}}
        out = nt.equip_conditions(self.ITEMS[:1], pol, {("P1", "M1"): 1}, {"EQUIP:P1:M1"})
        self.assertEqual(len(out), 1)

    def test_use_n_never(self):
        pol = {("P1", "M1"): {"priority": "CRITICAL", "notify_count": 1, "use_yn": "N"}}
        self.assertEqual(nt.equip_conditions(self.ITEMS[:1], pol, {}), [])

    def test_history_failed_falls_back_to_notify(self):
        pol = {("P1", "M1"): {"priority": "NORMAL", "notify_count": 4, "use_yn": "Y"}}
        out = nt.equip_conditions(self.ITEMS[:1], pol, {("P1", "M1"): None})
        self.assertEqual(len(out), 1)
        self.assertIn("확인 못 함", out[0]["content"])

    def test_missing_policy_table(self):
        def boom(*a, **k):
            raise RuntimeError("Table bot_adm_alarm_policy does not exist")
        self.assertEqual(nt.load_policy("F1", query=boom), {})

    def test_policy_keys_upper(self):
        pol = nt.load_policy("F1", query=lambda sql, p: [{"plc_code": "P1", "device": "m1", "priority": "CRITICAL",
                                                          "notify_count": 1, "use_yn": "Y"}])
        self.assertEqual(nt.policy_of(pol, "P1", "M1")[0], "CRITICAL")

    def test_count_today_alarm_events(self):
        mid = 1000.0
        pts = [(900, 1), (950, 2), (1100, 1), (1200, 2), (1300, 1)]      # 자정 이후 발생 2번
        self.assertEqual(nt.count_today(pts, "ALARM", mid), 2)
        bits = [(900, 0), (1100, 1), (1200, 0), (1300, 1)]
        self.assertEqual(nt.count_today(bits, None, mid), 2)

    def test_priority_label_in_row(self):
        r = nt.row_out({"id": 1, "category": "EQUIP", "item": "[긴급] M1", "status": "OPEN", "level": "fault"})
        self.assertEqual((r["priority"], r["priorityLabel"]), ("CRITICAL", "긴급"))
        r = nt.row_out({"id": 2, "category": "STANDARD", "item": "침탄 온도", "status": "OPEN"})
        self.assertIsNone(r["priority"])


class RangeTest(unittest.TestCase):
    """2026-12-07 온도·CP·속도 — 패턴의 절대 하한·상한 (bot_mst_pattern_range)"""
    PATTERN = {"ptrn_code": "PM-1", "ptrn_val_001": "845.0", "ptrn_val_016": "835.0", "ptrn_val_017": "855.0",
               "ptrn_val_020": "0.35", "ptrn_val_021": "0.45", "ptrn_val_022": "128.25", "ptrn_val_023": ""}
    RANGES = [
        {"item": "소입1존", "category": "TEMP", "temp_col": "temp_val_001", "lo_col": "ptrn_val_016", "hi_col": "ptrn_val_017",
         "sort_order": 1, "use_yn": "Y"},
        {"item": "CP", "category": "CP", "temp_col": "temp_val_005", "lo_col": "ptrn_val_020", "hi_col": "ptrn_val_021",
         "sort_order": 2, "use_yn": "Y"},
        {"item": "벨트속도", "category": "SPEED", "temp_col": "temp_val_007", "lo_col": "ptrn_val_022",
         "hi_col": "ptrn_val_023", "sort_order": 3, "use_yn": "Y"},
        {"item": "소려1존", "category": "TEMP", "temp_col": "temp_val_009", "lo_col": "ptrn_val_024", "hi_col": "ptrn_val_025",
         "sort_order": 4, "use_yn": "Y"},
    ]
    TEMP_COMMENTS = [
        {"col_name": "temp_val_001", "col_comment": "소입1존 현재값", "col_unit": "℃", "scale_factor": 1},
        {"col_name": "temp_val_005", "col_comment": "CP 현재값", "col_unit": "%C", "scale_factor": 0.001},
        {"col_name": "temp_val_007", "col_comment": "벨트속도 현재값", "col_unit": "Hz", "scale_factor": 1},
        {"col_name": "temp_val_009", "col_comment": "소려1존 현재값", "col_unit": "℃", "scale_factor": 1},
    ]
    PTRN_COMMENTS = [
        {"col_name": "ptrn_val_016", "col_comment": "소입1존 온도 하한", "col_unit": "℃", "scale_factor": 1},
        {"col_name": "ptrn_val_017", "col_comment": "소입1존 온도 상한", "col_unit": "℃", "scale_factor": 1},
        {"col_name": "ptrn_val_020", "col_comment": "CP 하한", "col_unit": "%C", "scale_factor": 1},
        {"col_name": "ptrn_val_021", "col_comment": "CP 상한", "col_unit": "%C", "scale_factor": 1},
        {"col_name": "ptrn_val_022", "col_comment": "벨트속도 하한", "col_unit": "Hz", "scale_factor": 1},
    ]
    CTX = {"lot_no": "L1", "prod_code": "FB0825-QT", "prod_name": "볼트", "ptrn_code": "PM-1"}

    def specs(self, ranges=None):
        return nt.build_range_specs(self.PATTERN, self.RANGES if ranges is None else ranges,
                                    self.TEMP_COMMENTS, self.PTRN_COMMENTS)

    def rows(self, temps, cp=400, belt=130, start=datetime(2026, 12, 7, 11, 0)):
        return [{"measured_dt": start + timedelta(minutes=i), "temp_val_001": t, "temp_val_005": cp,
                 "temp_val_007": belt, "temp_val_009": 400} for i, t in enumerate(temps)]

    def test_build_specs(self):
        s = self.specs()
        self.assertEqual([x["item"] for x in s], ["소입1존", "CP", "벨트속도", "소려1존"])
        self.assertEqual((s[0]["lo"], s[0]["hi"], s[0]["unit"], s[0]["category"]), (835.0, 855.0, "℃", "TEMP"))
        self.assertTrue(s[2]["active"])                 # 하한만 있어도 판정
        self.assertIsNone(s[2]["hi"])
        self.assertFalse(s[3]["active"])                # 패턴에 하한·상한 값이 없음
        self.assertEqual(s[1]["temp_scale"], 0.001)

    def test_unused_row_skipped(self):
        r = [{**self.RANGES[0], "use_yn": "N"}]
        self.assertEqual(self.specs(r), [])

    def test_inside_no_condition(self):
        self.assertEqual(nt.range_conditions("MESH-01", self.specs(), self.rows([845]), 30, self.CTX), [])

    def test_out_high(self):
        out = nt.range_conditions("MESH-01", self.specs(), self.rows([850, 851, 860]), 30, self.CTX)
        self.assertEqual(len(out), 1)
        c = out[0]
        self.assertEqual((c["level"], c["source_key"], c["category"], c["item"]), ("fault", "STD:MESH-01:소입1존", "TEMP", "소입1존"))
        self.assertEqual(c["content"], "기준 : 835~855℃\n현재 : 860℃ (기준 초과 5℃)")
        self.assertEqual((c["cur_value"], c["std_value"], c["lot_no"]), (860, 855, "L1"))

    def test_out_low(self):
        out = nt.range_conditions("MESH-01", self.specs(), self.rows([830]), 30, self.CTX)
        self.assertEqual(out[0]["content"], "기준 : 835~855℃\n현재 : 830℃ (기준 미달 5℃)")

    def test_cp_and_speed_categories(self):
        out = nt.range_conditions("MESH-01", self.specs(), self.rows([845], cp=500, belt=120), 30, self.CTX)
        self.assertEqual([(c["category"], c["item"]) for c in out], [("CP", "CP"), ("SPEED", "벨트속도")])
        self.assertIn("기준 : 0.35~0.45%C\n현재 : 0.5%C (기준 초과 0.05%C)", out[0]["content"])
        self.assertIn("기준 : 128.25Hz 이상\n현재 : 120Hz (기준 미달 8.25Hz)", out[1]["content"])
        # 상한이 없으니 아무리 높아도 안 봄
        self.assertEqual(nt.range_conditions("MESH-01", self.specs(), self.rows([845], belt=999), 30, self.CTX), [])

    def test_trend_warning(self):
        # 분당 1℃씩 오름: 지금 851, 상한 855 → 약 4분 뒤
        out = nt.range_conditions("MESH-01", self.specs(), self.rows([846, 847, 848, 849, 850, 851]), 30, self.CTX)
        self.assertEqual(out[0]["level"], "warning")
        self.assertEqual((out[0]["eta_min"], out[0]["std_value"]), (4, 855))
        self.assertIn("약 4분 뒤 기준 초과 예상", out[0]["content"])

    def test_trend_ignores_small_ripple(self):
        # 기준 835~855(폭 20) 가운데 띠의 잔물결 — 기울기는 있어도 움직임이 폭의 20%(4℃) 미만이면 예상 안 함 (2026-12-08)
        out = nt.range_conditions("MESH-01", self.specs(), self.rows([844, 844.5, 845, 845.5, 846, 846.5, 847]), 30, self.CTX)
        self.assertEqual(out, [])

    def test_trend_uses_timestamps(self):
        rows = self.rows([846, 847, 848, 849, 850, 851])
        for i, r in enumerate(rows):
            r["measured_dt"] = datetime(2026, 12, 7, 11, 0) + timedelta(minutes=2 * i)
        self.assertEqual(nt.range_conditions("MESH-01", self.specs(), rows, 30, self.CTX)[0]["eta_min"], 8)

    def test_trend_beyond_window_ignored(self):
        self.assertEqual(nt.range_conditions("MESH-01", self.specs(), self.rows([846, 847, 848, 849, 850, 851]), 3, self.CTX), [])

    def test_no_rows_no_condition(self):
        self.assertEqual(nt.range_conditions("MESH-01", self.specs(), [], 30, self.CTX), [])

    def test_stale_rows_skipped(self):
        old = datetime.now() - timedelta(minutes=nt.STALE_MIN + 1)
        rows = nt.latest_values("F1", ["temp_val_001"], query=lambda sql, p: [{"measured_dt": old, "temp_val_001": 999}])
        self.assertEqual(rows, [])

    def test_missing_range_table(self):
        def boom(*a, **k):
            raise RuntimeError("Table bot_mst_pattern_range does not exist")
        self.assertEqual(nt.range_rows("F1", query=boom), [])

    def test_production_now_needs_open_work(self):
        seen = {}
        nt.production_now("F1", query=lambda sql, p: seen.update(sql=sql) or [])
        self.assertIn("work_end IS NULL", seen["sql"])
        self.assertIn("work_strt IS NOT NULL", seen["sql"])

    def test_standard_text_lists_range(self):
        n = {"categoryLabel": "온도", "facName": "메시벨트로", "item": "소입1존", "category": "TEMP",
             "content": "기준 : 835~855℃\n현재 : 860℃ (기준 초과 5℃)", "occurredAt": "2026-12-07T11:00:00", "statusLabel": "발생"}
        txt = nt.standard_text(n, {"prod": self.CTX, "specs": self.specs(),
                                   "row": {"temp_val_001": 860, "temp_val_005": 400, "temp_val_007": 130, "temp_val_009": 400}})
        self.assertIn("생산 중: LOT L1 · 제품 볼트 · 패턴 PM-1", txt)
        self.assertIn("- 소입1존: 현재 860℃ · 기준 835~855℃ ← 이 알림", txt)
        self.assertIn("- 소려1존: 현재 400℃ · 기준 범위 없음 (비교 안 함)", txt)
        self.assertNotIn("- CP:", txt)                     # 온도 알림에는 온도 항목만
        self.assertIn("기준데이터관리(MES)", txt)

    # ── 2026-12-07 수집기 온도 주소(point_code) 실시간 값 ──
    def test_point_code_makes_active_without_temp_col(self):
        r = [{**self.RANGES[0], "temp_col": None, "point_code": "Q1"}]
        s = self.specs(r)
        self.assertTrue(s[0]["active"])
        self.assertEqual(s[0]["point_code"], "Q1")
        self.assertIsNone(s[0]["temp_col"])

    def test_live_value_used_without_rows(self):
        specs = self.specs([{**self.RANGES[0], "point_code": "Q1"}])
        live = {"소입1존": [(datetime(2026, 12, 7, 11, 0), 861.0)]}
        out = nt.range_conditions("MESH-01", specs, [], 30, self.CTX, live=live)
        self.assertEqual(out[0]["content"], "기준 : 835~855℃\n현재 : 861℃ (기준 초과 6℃)")

    def test_live_value_wins_over_rows(self):
        specs = self.specs([{**self.RANGES[0], "point_code": "Q1"}])
        live = {"소입1존": [(datetime(2026, 12, 7, 11, 0), 845.0)]}
        # 동기화된 행은 범위 밖(860)이지만 실시간 값(845)이 우선 → 조건 없음
        self.assertEqual(nt.range_conditions("MESH-01", specs, self.rows([860]), 30, self.CTX, live=live), [])

    def test_live_trend_warning(self):
        specs = self.specs([{**self.RANGES[0], "point_code": "Q1"}])
        t0 = datetime(2026, 12, 7, 11, 0)
        store = {}
        for i, v in enumerate([846, 847, 848, 849, 850, 851]):
            pts = nt.record_live("MESH-01", "소입1존", v, t0 + timedelta(minutes=i), store=store)
        out = nt.range_conditions("MESH-01", specs, [], 30, self.CTX, live={"소입1존": pts})
        self.assertEqual((out[0]["level"], out[0]["eta_min"]), ("warning", 4))

    def test_record_live_gap_and_window(self):
        store = {}
        t0 = datetime(2026, 12, 7, 11, 0)
        nt.record_live("F", "A", 1, t0, store=store)
        pts = nt.record_live("F", "A", 2, t0 + timedelta(seconds=5), store=store)   # 너무 가까움 → 마지막 점 바꿈
        self.assertEqual([v for _, v in pts], [2.0])
        pts = nt.record_live("F", "A", 3, t0 + timedelta(minutes=1), store=store)
        self.assertEqual([v for _, v in pts], [2.0, 3.0])
        pts = nt.record_live("F", "A", 4, t0 + timedelta(minutes=1 + nt.STALE_MIN + 1), store=store)   # 오래 끊김 → 새로
        self.assertEqual([v for _, v in pts], [4.0])
        for i in range(nt.TREND_POINTS + 5):
            pts = nt.record_live("F", "B", i, t0 + timedelta(minutes=i), store=store)
        self.assertEqual(len(pts), nt.TREND_POINTS)

    def test_live_point_values_filters(self):
        now_ms = 1_000_000_000
        pts = [{"code": "q1", "pv": {"value": 850.5, "quality": 0, "ts": now_ms - 1000}},
               {"code": "Q2", "pv": {"value": 851, "quality": 1, "ts": now_ms}},           # 신뢰 불가
               {"code": "Q3", "pv": {"value": 852, "quality": 0, "ts": now_ms - (nt.STALE_MIN + 1) * 60000}},  # 오래됨
               {"code": "Q4", "pv": None},
               {"code": "Q5", "enabled": False, "pv": {"value": 1, "quality": 0, "ts": now_ms}}]
        self.assertEqual(nt.live_point_values(pts, now_ms), {"Q1": 850.5})

    def test_range_rows_without_point_column(self):
        calls = []

        def q(sql, p):
            calls.append(sql)
            if "information_schema" in sql:
                return [{"n": 0}]
            return [{"item": "A"}]
        self.assertEqual(nt.range_rows("F1", query=q), [{"item": "A"}])
        self.assertNotIn("point_code", calls[-1])

    def test_range_rows_with_point_column(self):
        calls = []

        def q(sql, p):
            calls.append(sql)
            return [{"n": 1}] if "information_schema" in sql else [{"item": "A", "point_code": "Q1"}]
        self.assertEqual(nt.range_rows("F1", query=q), [{"item": "A", "point_code": "Q1"}])
        self.assertIn("point_code", calls[-1])

    def test_standard_text_prefers_live(self):
        n = {"categoryLabel": "온도", "facName": "메시벨트로", "item": "소입1존", "category": "TEMP",
             "content": "x", "occurredAt": "2026-12-07T11:00:00", "statusLabel": "발생"}
        specs = self.specs([{**self.RANGES[0], "point_code": "Q1"}])
        txt = nt.standard_text(n, {"prod": self.CTX, "specs": specs, "row": {"temp_val_001": 800}, "live": {"소입1존": 861.0}})
        self.assertIn("- 소입1존: 현재 861℃ · 기준 835~855℃ ← 이 알림", txt)

    def test_legacy_standard_label(self):
        r = nt.row_out({"id": 9, "category": "STANDARD", "item": "침탄 온도", "status": "RESOLVED"})
        self.assertEqual(r["categoryLabel"], "기준정보")


class PatternRangeMatchTest(unittest.TestCase):
    def test_match_and_category(self):
        from app.core import pattern_range as pr
        temps = [{"col_name": "temp_val_001", "col_comment": "소입1존 현재값", "col_unit": "℃"},
                 {"col_name": "temp_val_002", "col_comment": "소입1존 설정값", "col_unit": "℃"},
                 {"col_name": "temp_val_005", "col_comment": "CP 현재값", "col_unit": "%C"},
                 {"col_name": "temp_val_007", "col_comment": "벨트속도 현재값", "col_unit": "Hz"}]
        ptrns = [{"col_name": "ptrn_val_001", "col_comment": "소입1존 온도", "col_unit": "℃"},
                 {"col_name": "ptrn_val_016", "col_comment": "소입1존 온도 하한", "col_unit": "℃"},
                 {"col_name": "ptrn_val_017", "col_comment": "소입1존 온도 상한", "col_unit": "℃"},
                 {"col_name": "ptrn_val_020", "col_comment": "CP 하한", "col_unit": "%C"},
                 {"col_name": "ptrn_val_021", "col_comment": "CP 상한", "col_unit": "%C"},
                 {"col_name": "ptrn_val_022", "col_comment": "벨트속도 하한", "col_unit": "Hz"},
                 {"col_name": "ptrn_val_030", "col_comment": "없는존 온도 하한", "col_unit": "℃"}]
        rows, unmatched = pr.match_ranges(ptrns, temps)
        got = {r["item"]: (r["category"], r["temp_col"], r["lo_col"], r["hi_col"]) for r in rows}
        self.assertEqual(got, {"소입1존": ("TEMP", "temp_val_001", "ptrn_val_016", "ptrn_val_017"),
                               "CP": ("CP", "temp_val_005", "ptrn_val_020", "ptrn_val_021"),
                               "벨트속도": ("SPEED", "temp_val_007", "ptrn_val_022", None)})
        self.assertEqual(unmatched, ["ptrn_val_030 없는존 온도 하한"])

    def test_category_of(self):
        from app.core import pattern_range as pr
        self.assertEqual(pr.category_of("침탄 CP"), "CP")
        self.assertEqual(pr.category_of("벨트", "Hz"), "SPEED")
        self.assertEqual(pr.category_of("소입1존", "℃"), "TEMP")


class AckTest(unittest.TestCase):
    def test_guest_cannot_ack(self):
        with self.assertRaises(PermissionError):
            nt.ack(1, "guest", execute=lambda *a: 1)

    def test_ack_params(self):
        calls = []
        nt.ack(5, "hjko", "히터 교체", fac_code="F1", execute=lambda sql, p: calls.append((sql, p)) or 1)
        self.assertIn("status = 'OPEN'", calls[0][0])
        self.assertEqual(calls[0][1]["note"], "히터 교체")
        self.assertEqual(calls[0][1]["f"], "F1")


class SummaryTest(unittest.TestCase):
    def test_summary(self):
        s = nt.summary([{"category": "EQUIP"}, {"category": "EQUIP"}, {"category": "HARDNESS"}])
        self.assertEqual(s["text"], "설비알람 2 · 경도 1")
        self.assertEqual(s["counts"]["TEMP"], 0)
        self.assertNotIn("STANDARD", s["counts"])
        self.assertEqual(list(s["counts"]), ["EQUIP", "HARDNESS", "TEMP", "CP", "SPEED"])


class DemoTest(unittest.TestCase):
    """2026-12-08 패턴알람 [테스트] 시연 — 빠른 판정(점 4개·잔물결 조건 없음), 2분 안쪽은 초로"""
    def setUp(self):
        self.t = RangeTest()
        nt._demo.clear()

    def tearDown(self):
        nt._demo.clear()

    def live(self, vals, step_sec=10, start=datetime(2026, 12, 8, 14, 0)):
        return {"소입1존": [(start + timedelta(seconds=i * step_sec), v) for i, v in enumerate(vals)]}

    def test_eta_text(self):
        self.assertEqual(nt.eta_text(0.6), "40초")
        self.assertEqual(nt.eta_text(0.05), "10초")
        self.assertEqual(nt.eta_text(1.95), "120초")
        self.assertEqual(nt.eta_text(12.4), "12분")

    def test_demo_item_trends_with_four_points(self):
        live = self.live([845, 844, 843, 842])          # 분당 -6 → 하한 835 까지 약 70초
        specs = self.t.specs()
        self.assertEqual(nt.range_conditions("MESH-01", specs, [], 30, RangeTest.CTX, live=live), [])
        out = nt.range_conditions("MESH-01", specs, [], 30, RangeTest.CTX, live=live, demo={"소입1존"})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["level"], "warning")
        self.assertIn("약 70초 뒤 기준 미달 예상", out[0]["content"])

    def test_trend_test_only_skips_untested_items(self):
        live = self.live([845, 844, 843, 842])
        specs = self.t.specs()
        self.assertEqual(nt.range_conditions("MESH-01", specs, [], 30, RangeTest.CTX, live=live, trend_test_only=True), [])
        out = nt.range_conditions("MESH-01", specs, [], 30, RangeTest.CTX, live=live, demo={"소입1존"}, trend_test_only=True)
        self.assertEqual([o["level"] for o in out], ["warning"])
        low = self.live([845, 830])                     # 기준 밖은 테스트가 아니어도 발생
        out = nt.range_conditions("MESH-01", specs, [], 30, RangeTest.CTX, live=low, trend_test_only=True)
        self.assertEqual([o["level"] for o in out], ["fault"])

    def test_release_no_trend(self):
        live = self.live([830, 838, 844, 845])          # [원래대로]로 값이 돌아오는 점프 — 초과 예상으로 읽지 않는다
        out = nt.range_conditions("MESH-01", self.t.specs(), [], 30, RangeTest.CTX, live=live,
                                  demo=set(), no_trend={"소입1존"})
        self.assertEqual(out, [])

    def test_demo_expires(self):
        now = datetime(2026, 12, 8, 14, 0)
        nt.demo_start("MESH-01", "소입1존", "low", now)
        self.assertEqual(nt.demo_items("MESH-01", now), {("MESH-01", "소입1존"): "low"})
        self.assertEqual(nt.demo_facilities(now), ["MESH-01"])
        later = now + timedelta(seconds=nt.DEMO_RAMP_SEC + nt.DEMO_HOLD_SEC + 1)
        self.assertFalse(nt.demo_active(later))

    def test_release_shortens(self):
        now = datetime(2026, 12, 8, 14, 0)
        nt.demo_start("MESH-01", "소입1존", "low", now)
        nt.demo_release("MESH-01", "소입1존", now)
        self.assertEqual(nt.demo_items("MESH-01", now)[("MESH-01", "소입1존")], "release")
        self.assertFalse(nt.demo_active(now + timedelta(seconds=nt.DEMO_RELEASE_SEC + 1)))
        nt.demo_release("BATCH-01", "없음", now)          # 시연 중이 아니면 아무 일 없음
        self.assertNotIn(("BATCH-01", "없음"), nt._demo)

    def test_record_gap(self):
        store, t0 = {}, datetime(2026, 12, 8, 14, 0)
        nt.record_live("F", "I", 1, t0, store, min_gap_sec=8)
        pts = nt.record_live("F", "I", 2, t0 + timedelta(seconds=10), store, min_gap_sec=8)
        self.assertEqual(len(pts), 2)
        pts = nt.record_live("F", "I", 3, t0 + timedelta(seconds=10), store)     # 기본 20초 — 바꾸기만
        self.assertEqual(len(pts), 2)


if __name__ == "__main__":
    unittest.main()
