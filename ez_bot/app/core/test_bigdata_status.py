"""
설비상태조회 출처 나누기(scada_status) · 수집기 온도 태그 고르기(bigdata_status) 단위 테스트 — DB·네트워크 없이
실행: python -m unittest app.core.test_bigdata_status
"""
import unittest
from unittest import mock

from app.core import bigdata_status as bs
from app.core import scada_status as ss


def tag(addr, name, dtype="INT16", store="PERIODIC"):
    return {"address": addr, "name": name, "dataType": dtype, "storeMode": store}


class PickTempTest(unittest.TestCase):
    TAGS = [
        tag("D2", "D2"), tag("D3", "D3"), tag("D4", "D4"), tag("D5", "D5"), tag("M1", "M1", "BOOL"),
        tag("D6", "2존 온도 PV"), tag("D7", "2존 온도 설정"),
    ]
    COMMENTS = {"D2": "가열실온도값", "D3": "가열실 설정온도", "D4": "온도상한 알람", "D5": "압력", "M1": "온도 이상"}

    def test_current_values_only(self):
        got = [t["address"] for t in bs.pick_temp_tags(self.TAGS, self.COMMENTS, "pv")]
        self.assertEqual(got, ["D2", "D6"])            # 설정·상한알람·BOOL·온도 아닌 것 제외

    def test_setpoints(self):
        got = [t["address"] for t in bs.pick_temp_tags(self.TAGS, self.COMMENTS, "sv")]
        self.assertEqual(got, ["D3", "D7"])

    def test_zone_filter(self):
        got = [t["address"] for t in bs.pick_temp_tags(self.TAGS, self.COMMENTS, "pv", zone=2)]
        self.assertEqual(got, ["D6"])
        self.assertFalse(bs._zone_match("12존 온도", 2))


class RoutingTest(unittest.TestCase):
    def test_no_source_message(self):
        with mock.patch.object(ss, "get_scada_source", return_value=None):
            self.assertIn("연결되어 있지 않습니다", ss.answer_equipment_status("F", "알람 있어?"))

    def test_bigdata_source_goes_to_collector(self):
        with mock.patch.object(ss, "get_scada_source", return_value={"kind": "BIGDATA_API"}), \
             mock.patch.object(bs, "answer_bigdata_status", return_value="수집기 답") as m:
            self.assertEqual(ss.answer_equipment_status("F", "알람 있어?"), "수집기 답")
            m.assert_called_once()

    def test_collector_source_is_read_only(self):
        with mock.patch.object(ss, "get_scada_source", return_value={"kind": "BIGDATA_API", "poll_base_url": "http://c"}), \
             mock.patch.object(ss.requests, "get") as g:
            r = ss.write_tag_value("F", "X0", 1)
        self.assertFalse(r["success"])
        g.assert_not_called()

    def test_schema_comes_from_source(self):
        with mock.patch.object(ss, "get_scada_source", return_value={"kind": "SCADA_DB", "schema": "mes_scada2"}):
            self.assertEqual(ss._tbl("F", "folders_tags"), "mes_scada2.folders_tags")
        with mock.patch.object(ss, "get_scada_source", return_value={"kind": "SCADA_DB", "schema": "bad;drop"}):
            with self.assertRaises(ValueError):
                ss._tbl("F", "folders")
        with mock.patch.object(ss, "get_scada_source", return_value={"poll_base_url": "http://x", "db_env_key": "K"}):
            self.assertEqual(ss._tbl("F", "folders"), "ez_scada.folders")   # 옛 설정은 예전 스키마

    def test_same_server_source_uses_bot_engine(self):
        with mock.patch.object(ss, "get_scada_source", return_value={"kind": "SCADA_DB", "same_server": True, "schema": "ez_scada"}):
            self.assertIs(ss.get_scada_engine("F"), ss.engine)
        with mock.patch.object(ss, "get_scada_source", return_value={"kind": "BIGDATA_API"}):
            self.assertIsNone(ss.get_scada_engine("F"))


if __name__ == "__main__":
    unittest.main()
