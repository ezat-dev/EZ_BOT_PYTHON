"""
source_secret.py
=================
연동 출처(bot_adm_source) 계정·비밀번호 암호화 (2026-12-22 사용자 요청: 화면에서 입력, 저장은 암호화)

  형식  "v1:" + base64(IV 12바이트 + 암호문 + 태그 16바이트)  — AES-256-GCM
  키    .env SOURCE_SECRET_KEY (base64 32바이트). Java(com.mes.common.config.SourceSecret)와 같은 키·형식.
  계정 고르기 (credentials)
    1) 표에 저장된 계정(db_username/db_password, 암호문) — 화면에서 입력한 값
    2) 없으면 예전 방식 .env {cred_env_key}_USERNAME / _PASSWORD (호환)
⚠️ 값은 로그·오류 문구에 쓰지 않는다. 풀지 못하면 None(계정 없음)으로 본다.
"""
from __future__ import annotations

import base64
import os

PREFIX = "v1:"
KEY_ENV = "SOURCE_SECRET_KEY"


class SourceSecretError(Exception):
    pass


def _key() -> bytes:
    raw = (os.getenv(KEY_ENV) or "").strip()
    if not raw:
        raise SourceSecretError(f"암호화 키(.env {KEY_ENV})가 없습니다.")
    try:
        k = base64.b64decode(raw)
    except Exception:
        raise SourceSecretError(f"암호화 키(.env {KEY_ENV}) 형식이 올바르지 않습니다.")
    if len(k) != 32:
        raise SourceSecretError(f"암호화 키(.env {KEY_ENV})는 32바이트여야 합니다.")
    return k


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(plain: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = os.urandom(12)
    ct = AESGCM(_key()).encrypt(iv, str(plain).encode("utf-8"), None)
    return PREFIX + base64.b64encode(iv + ct).decode("ascii")


def decrypt(value):
    """암호문 → 평문. 암호문 형식이 아니면(예전 평문) 그대로, 비었으면 None."""
    if value is None or value == "":
        return None
    if not is_encrypted(value):
        return value
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        data = base64.b64decode(value[len(PREFIX):])
        return AESGCM(_key()).decrypt(data[:12], data[12:], None).decode("utf-8")
    except SourceSecretError:
        raise
    except Exception:
        raise SourceSecretError("저장된 계정을 풀지 못했습니다(암호화 키가 바뀌었을 수 있습니다).")


def credentials(row: dict):
    """출처 행 → (계정, 비밀번호) 또는 (None, None). row 키: db_username, db_password, cred_env_key"""
    user = row.get("db_username")
    if user:
        try:
            return decrypt(user), decrypt(row.get("db_password")) or ""
        except SourceSecretError as e:
            print(f"[source_secret] 출처 {row.get('src_db') or '-'}: {e}")
            return None, None
    key = row.get("cred_env_key")
    if key:
        u = os.getenv(f"{key}_USERNAME")
        if u:
            return u, os.getenv(f"{key}_PASSWORD") or ""
    return None, None


__all__ = ["encrypt", "decrypt", "is_encrypted", "credentials", "SourceSecretError", "KEY_ENV"]
