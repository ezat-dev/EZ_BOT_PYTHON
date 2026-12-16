import asyncio
import unittest
from unittest import mock

from app.core import plc_files as pf


class FakeClient:
    def __init__(self, files, equip=7):
        self._files = files
        self.equip = equip
        self.downloaded = []

    async def find_plc(self, code):
        return {"equipId": self.equip, "code": code}

    async def files(self, equip, kind=None, include_old=False):
        return [dict(f) for f in self._files]

    async def file_bytes(self, fid):
        self.downloaded.append(fid)
        return b"data%d" % fid, None

    async def io_points(self, equip):
        return {"points": [{"address": "x0", "name": "비상정지", "common": "COM1", "page": "3"}]}

    async def aclose(self):
        pass


PLC = {"id": 5, "plc_code": "BATCH-01-TF", "plc_name": "TF", "value_source": "BIGDATA", "use_yn": "Y"}


def f(fid, kind, sha, name=None):
    return {"id": fid, "kind": kind, "sha256": sha, "name": name or f"f{fid}"}


def st(kind, sha, status="OK", local=None, name="x"):
    return {"kind": kind, "sha256": sha, "status": status, "local_file_id": local, "file_name": name, "message": None,
            "synced_at": None}


class SyncTest(unittest.TestCase):
    def run_sync(self, files, state, force=False):
        client = FakeClient(files)
        calls = {"save": [], "drop": [], "program": [], "pdf": [], "table": [], "del_pdf": []}

        async def prog(c, plc, progs, old):
            calls["program"].append([p["id"] for p in progs])
            return {"status": "OK", "message": "ok"}

        async def pdf(c, plc, fi, s):
            calls["pdf"].append(fi["id"])
            return {"file": fi["name"], "message": "ok"}

        async def table(c, plc, equip, fi):
            calls["table"].append(fi["id"])
            return {"message": "ok"}

        with mock.patch.object(pf, "plc_row", return_value=PLC), \
                mock.patch.object(pf, "_client", return_value=client), \
                mock.patch.object(pf, "sync_rows", return_value=state), \
                mock.patch.object(pf, "_save_state", side_effect=lambda *a, **k: calls["save"].append(a[1]["id"])), \
                mock.patch.object(pf, "_drop_state", side_effect=lambda p, fid: calls["drop"].append(fid)), \
                mock.patch.object(pf, "_sync_program", side_effect=prog), \
                mock.patch.object(pf, "_sync_pdf", side_effect=pdf), \
                mock.patch.object(pf, "_sync_table", side_effect=table), \
                mock.patch.object(pf, "_delete_local_pdf", side_effect=lambda lid: calls["del_pdf"].append(lid)):
            out = asyncio.run(pf.sync_plc(5, force=force))
        return out, calls

    def test_new_files_are_applied(self):
        files = [f(1, "PROGRAM", "a"), f(2, "IO_PDF", "b"), f(3, "IO_TABLE", "c"), f(4, "IO_CAD", "d")]
        out, calls = self.run_sync(files, {})
        self.assertEqual(calls["program"], [[1]])
        self.assertEqual(calls["pdf"], [2])
        self.assertEqual(calls["table"], [3])
        self.assertIn(4, calls["save"])          # CAD: 상태만
        self.assertEqual(out["errors"], [])

    def test_nothing_changed_does_nothing(self):
        files = [f(1, "PROGRAM", "a"), f(2, "IO_PDF", "b"), f(3, "IO_TABLE", "c")]
        state = {1: st("PROGRAM", "a"), 2: st("IO_PDF", "b", local=11), 3: st("IO_TABLE", "c")}
        out, calls = self.run_sync(files, state)
        self.assertEqual((calls["program"], calls["pdf"], calls["table"], calls["drop"]), ([], [], [], []))

    def test_failed_program_is_retried_only_on_force(self):
        files = [f(1, "PROGRAM", "a")]
        state = {1: st("PROGRAM", "a", status="ERR")}
        _, calls = self.run_sync(files, state)
        self.assertEqual(calls["program"], [])
        _, calls = self.run_sync(files, state, force=True)
        self.assertEqual(calls["program"], [[1]])

    def test_new_program_version_and_removed_pdf(self):
        files = [f(9, "PROGRAM", "new")]
        state = {1: st("PROGRAM", "old"), 2: st("IO_PDF", "b", local=11, name="IO.pdf")}
        out, calls = self.run_sync(files, state)
        self.assertEqual(calls["program"], [[9]])
        self.assertEqual(calls["del_pdf"], [11])
        self.assertIn(2, calls["drop"])
        self.assertEqual(out["removed"], ["IO.pdf"])

    def test_non_collector_plc_is_reported(self):
        with mock.patch.object(pf, "plc_row", return_value={**PLC, "value_source": "PLC_API"}), \
                mock.patch.object(pf, "_client", return_value=FakeClient([])), \
                mock.patch.object(pf, "sync_rows", return_value={}):
            out = asyncio.run(pf.sync_plc(5))
        self.assertTrue(out["errors"] and "BIGDATA" in out["errors"][0])


class RowsTest(unittest.TestCase):
    def test_io_rows(self):
        rows = pf.io_rows(5, [{"address": " x0 ", "name": "비상정지", "terminal": "TB1-1", "wire": "101", "common": "COM1",
                                "power": "DC24V", "page": "3", "note": "NC"},
                               {"address": "X0", "name": "중복"}, {"address": "Y20"}, {"address": "M100"}, {"address": ""}])
        self.assertEqual([r["device"] for r in rows], ["X0", "Y20", "M100"])
        self.assertEqual([r["io_kind"] for r in rows], ["IN", "OUT", "M"])
        self.assertEqual(rows[0]["check_note"], "도면 3쪽 / NC")
        self.assertEqual(rows[0]["com_group"], "COM1")
        self.assertIsNone(rows[1]["signal_name"])

    def test_program_summary(self):
        res = {"files": [{"programs": [{"program": "MAIN", "ok": True, "result": {"outputCount": 1200}},
                                       {"program": "SUB", "ok": False, "message": "해석 실패"}]}],
               "removedCategories": ["OLD"]}
        s = pf._program_summary(res)
        self.assertIn("프로그램 1/2개", s)
        self.assertIn("1,200", s)
        self.assertIn("없어진 분류 1개", s)
        self.assertIn("SUB: 해석 실패", s)


class UploadValidationTest(unittest.TestCase):
    def test_rejects_bad_input_before_calling_collector(self):
        with self.assertRaises(pf.PlcFileError):
            asyncio.run(pf.upload(5, "NOPE", [("a.pdf", b"x")]))
        with self.assertRaises(pf.PlcFileError):
            asyncio.run(pf.upload(5, "PROGRAM", [("a.csv", b"x")]))
        with self.assertRaises(pf.PlcFileError):
            asyncio.run(pf.upload(5, "IO_PDF", [("a.pdf", b"")]))


if __name__ == "__main__":
    unittest.main()
