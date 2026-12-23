"""source_secret — 암호화·복호화·계정 고르기 (실제 .env 키 대신 테스트 키)"""
import base64
import os
import unittest
from unittest import mock

from app.core import source_secret as ss

TEST_KEY = base64.b64encode(bytes(range(32))).decode()


class SourceSecretTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {ss.KEY_ENV: TEST_KEY}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_round_trip_and_random_iv(self):
        a, b = ss.encrypt("비밀 pw!"), ss.encrypt("비밀 pw!")
        self.assertTrue(a.startswith("v1:"))
        self.assertNotEqual(a, b)                      # 매번 IV 가 달라 같은 값도 암호문이 다르다
        self.assertEqual(ss.decrypt(a), "비밀 pw!")

    def test_plain_and_empty(self):
        self.assertEqual(ss.decrypt("legacy"), "legacy")
        self.assertIsNone(ss.decrypt(""))
        self.assertIsNone(ss.decrypt(None))

    def test_wrong_key(self):
        enc = ss.encrypt("x")
        with mock.patch.dict(os.environ, {ss.KEY_ENV: base64.b64encode(b"\x01" * 32).decode()}):
            with self.assertRaises(ss.SourceSecretError):
                ss.decrypt(enc)

    def test_missing_key(self):
        with mock.patch.dict(os.environ, {ss.KEY_ENV: ""}):
            with self.assertRaises(ss.SourceSecretError):
                ss.encrypt("x")

    def test_credentials_table_first_then_env(self):
        row = {"db_username": ss.encrypt("u1"), "db_password": ss.encrypt("p1"), "cred_env_key": "SRC_T"}
        with mock.patch.dict(os.environ, {"SRC_T_USERNAME": "envu", "SRC_T_PASSWORD": "envp"}):
            self.assertEqual(ss.credentials(row), ("u1", "p1"))
            self.assertEqual(ss.credentials({"cred_env_key": "SRC_T"}), ("envu", "envp"))
        self.assertEqual(ss.credentials({"cred_env_key": "NONE_KEY_X"}), (None, None))


if __name__ == "__main__":
    unittest.main()
