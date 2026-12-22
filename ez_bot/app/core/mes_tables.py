"""
mes_tables.py — 예시 MES 스키마(101 서버) 표 이름 규칙 (2026-12-22 사용자 요청)
  "메시벨트로 mesh_대분류_이름, 배치로 batch_, 공통연속로 comm_" — 대분류는 챗봇 규칙(mst 기준정보 / prc 실적·기록 / adm 설정)
  뷰도 같은 접두어(mesh_vw_*). 12-08 백업 표(*_bak_20261208)는 이름을 바꾸지 않는다(화면 목록에서만 숨김).

  name("ez_bot_mesh", "tb_pattern")  → "mesh_mst_pattern"
  translate(schema, sql)               예전 이름(tb_*, vw_bot_*)이 들어간 SQL 을 새 이름으로 — 샘플 MES 도구용
⚠️ 이름은 여기 한 곳에서만 정한다(앱 base_data·alarm_test, tools/sample_mes, 이름 변경 스크립트가 같이 쓴다).
"""
from __future__ import annotations

import re

PREFIX = {"ez_bot_mesh": "mesh", "ez_bot_batch": "batch", "ez_bot_cm": "comm"}

# 예전 이름 → 대분류_이름 (접두어 제외)
SUFFIX = {
    "tb_customer": "mst_customer",
    "tb_user": "mst_user",
    "tb_product": "mst_product",
    "tb_equipment": "mst_equipment",
    "tb_pattern": "mst_pattern",
    "tb_alarm_master": "mst_alarm",
    "tb_collect_tag": "adm_collect_tag",
    "tb_work_order": "prc_work_order",
    "tb_receipt": "prc_receipt",
    "tb_shipment": "prc_shipment",
    "tb_hardness_inspect": "prc_hardness",
    "tb_temp_log": "prc_temp_log",
    "tb_alarm_log": "prc_alarm_log",
}
VIEW_SUFFIX = {
    "vw_bot_hardness": "vw_hardness",
    "vw_bot_receipt": "vw_receipt",
    "vw_bot_shipment": "vw_shipment",
    "vw_bot_work_order": "vw_work_order",
}
ALL_SUFFIX = {**SUFFIX, **VIEW_SUFFIX}
# 긴 이름부터 — tb_alarm_log 가 tb_alarm 보다 먼저 맞도록. 뒤에 _bak_ 가 붙은 백업 표는 건드리지 않는다.
_OLD_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, ALL_SUFFIX), key=len, reverse=True)) + r")\b(?!_bak)")


def prefix(schema: str) -> str:
    try:
        return PREFIX[schema]
    except KeyError:
        raise ValueError(f"예시 MES 스키마가 아닙니다: {schema}") from None


def name(schema: str, old: str) -> str:
    """예전 이름(tb_pattern) → 새 이름(mesh_mst_pattern). 이미 새 이름이면 그대로."""
    p = prefix(schema)
    if old in ALL_SUFFIX:
        return f"{p}_{ALL_SUFFIX[old]}"
    if old.startswith(p + "_"):
        return old
    raise ValueError(f"모르는 표 이름: {old}")


def old_name(schema: str, new: str) -> str:
    """새 이름 → 예전 이름 (되돌리기용)"""
    p = prefix(schema)
    for o, s in ALL_SUFFIX.items():
        if new == f"{p}_{s}":
            return o
    raise ValueError(f"모르는 표 이름: {new}")


def is_backup(table: str) -> bool:
    return bool(re.search(r"_bak(_\d{8})?$", str(table or "")))


def translate(schema: str, sql: str) -> str:
    """SQL 안의 예전 표 이름을 이 스키마의 새 이름으로 (낱말 단위, 백업 표 제외)"""
    p = prefix(schema)
    return _OLD_RE.sub(lambda m: f"{p}_{ALL_SUFFIX[m.group(1)]}", sql)


def renames(schema: str) -> list:
    """[(예전, 새)] — 표만(뷰는 다시 만든다)"""
    return [(o, name(schema, o)) for o in SUFFIX]


__all__ = ["PREFIX", "SUFFIX", "VIEW_SUFFIX", "name", "old_name", "is_backup", "translate", "renames", "prefix"]
