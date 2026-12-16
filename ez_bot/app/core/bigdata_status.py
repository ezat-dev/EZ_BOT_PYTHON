"""
bigdata_status.py
==================
챗봇 "설비상태조회"(지금 알람·온도) — 실시간 출처가 EZ BigData 수집기인 설비용 (2026-11-28)
scada_status.answer_equipment_status 가 설비의 출처 종류가 BIGDATA_API 이면 여기로 넘긴다.

  대상 PLC  : 그 설비에 연결된 PLC 중 값 출처가 수집기(bot_adm_plc.value_source='BIGDATA')인 것
  알람      : 수집기 태그 중 storeMode=ALARM 인 것의 현재값이 1(켜짐)인 것
  온도      : 숫자 태그 중 이름(PLC 코멘트 또는 수집기 태그 이름)에 "온도"가 있는 것
              "설정"이 들어간 질문이면 설정값 태그, 아니면 현재값 태그. "N존"이 있으면 그 존만.
  표기      : 주소(코멘트) = 값. quality≠0 이면 "(신뢰 불가)" — 값을 지어내지 않는다.
⚠️ 읽기 전용. 수집기 키는 .env 에서만 읽는다.
"""
from __future__ import annotations

import asyncio
import re
import time

from app.core.bigdata_client import BigDataClient, BigDataError, BigDataSettings, quality_failure
from app.core.db_query import execute_query

TAG_CACHE_SEC = 300
MAX_TEMPS = 20
MAX_ALARMS = 30
_tag_cache: dict = {}            # equipId → (태그 목록, 받은 시각)
_NUMERIC = {"INT16", "INT32", "UINT16", "UINT32", "FLOAT32", "FLOAT64", "WORD", "DWORD", "REAL"}
_SET_WORDS = ("설정", "SV", "SP", "목표")
_LIMIT_WORDS = ("상한", "하한", "알람", "경보", "이상", "편차")


def _client() -> BigDataClient:
    """출처 표(bigdata 행)의 주소 + .env 키. 표에 없으면 .env(BIGDATA_BASE_URL)"""
    s = BigDataSettings.from_env()
    try:
        rows = execute_query("SELECT api_base_url, cred_env_key FROM ez_bot_mes.bot_adm_source "
                             "WHERE source_kind = 'BIGDATA_API' AND use_yn = 'Y' ORDER BY sort_order LIMIT 1")
    except Exception:
        rows = []
    if rows and rows[0].get("api_base_url"):
        s.base_url = rows[0]["api_base_url"].rstrip("/")
        key_name = rows[0].get("cred_env_key")
        if key_name:
            import os
            s.api_key = (os.getenv(f"{key_name}_API_KEY") or s.api_key or "").strip()
    return BigDataClient(s)


def facility_plcs(fac_code: str) -> list:
    return execute_query(
        "SELECT p.id, p.plc_code, p.plc_name FROM ez_bot_mes.bot_adm_plc p "
        "JOIN ez_bot_mes.bot_adm_plc_facility pf ON pf.plc_id = p.id "
        "WHERE pf.fac_code = :f AND pf.use_yn = 'Y' AND p.use_yn = 'Y' AND p.value_source = 'BIGDATA' "
        "ORDER BY pf.sort_order, p.id", {"f": fac_code})


def _comments(plc_id: int) -> dict:
    return {r["device"]: r["comment"] for r in execute_query(
        "SELECT device, comment FROM ez_bot_mes.bot_adm_plc_device_comment WHERE plc_id = :p", {"p": plc_id})}


async def _tags(client: BigDataClient, equip_id: int) -> list:
    hit = _tag_cache.get(equip_id)
    if hit and time.monotonic() - hit[1] < TAG_CACHE_SEC:
        return hit[0]
    tags = await client.tags(equip_id)
    _tag_cache[equip_id] = (tags, time.monotonic())
    return tags


def _label(tag: dict, comments: dict) -> str:
    addr = str(tag.get("address") or "").upper()
    name = comments.get(addr) or (tag.get("name") if str(tag.get("name") or "").upper() != addr else "")
    return f"{addr}({name})" if name else addr


def _zone_match(text: str, zone: int) -> bool:
    return bool(re.search(rf"(?<!\d){zone}\s*(존|ZONE|Z(?![A-Z]))", text, re.IGNORECASE))


def pick_temp_tags(tags: list, comments: dict, kind: str = "pv", zone: int = None) -> list:
    """온도 태그 고르기 (순수 함수 — 테스트용으로 분리)"""
    out = []
    for t in tags:
        if str(t.get("dataType") or "").upper() not in _NUMERIC:
            continue
        addr = str(t.get("address") or "").upper()
        text = f"{comments.get(addr) or ''} {t.get('name') or ''}"
        if "온도" not in text:
            continue
        is_set = any(w in text.upper() for w in _SET_WORDS)
        if any(w in text for w in _LIMIT_WORDS):
            continue
        if (kind == "sv") != is_set:
            continue
        if zone is not None and not _zone_match(text, zone):
            continue
        out.append(t)
    return out


def _value_text(row) -> str:
    bad = quality_failure(row)
    if bad:
        return bad["message"]
    v = row.get("value")
    if isinstance(v, float):
        v = int(v) if v.is_integer() else round(v, 2)
    return str(v)


async def _collect(fac_code: str, want_alarm: bool, want_temp: bool, kind: str, zone):
    client = _client()
    out = {"alarms": [], "no_alarm_tags": [], "temps": [], "errors": [], "plcs": []}
    try:
        for p in await asyncio.to_thread(facility_plcs, fac_code):
            info = await client.find_plc(p["plc_code"])
            if not info:
                out["errors"].append(f"{p['plc_name']}: 수집기에 없는 PLC 코드({p['plc_code']})")
                continue
            out["plcs"].append(p["plc_name"])
            comments = await asyncio.to_thread(_comments, p["id"])
            tags = await _tags(client, info["equipId"])
            if want_alarm:
                alarm_tags = [t for t in tags if t.get("storeMode") == "ALARM"]
                if not alarm_tags:
                    out["no_alarm_tags"].append(p["plc_name"])
                else:
                    vals = (await client.values(info["equipId"], [t["address"] for t in alarm_tags]))["values"]
                    for t in alarm_tags:
                        row = vals.get(str(t["address"]).upper())
                        if row and quality_failure(row) is None and row.get("value"):
                            out["alarms"].append(f"{_label(t, comments)} [{p['plc_name']}]")
            if want_temp:
                temps = pick_temp_tags(tags, comments, kind, zone)[:MAX_TEMPS]
                if temps:
                    vals = (await client.values(info["equipId"], [t["address"] for t in temps]))["values"]
                    for t in temps:
                        out["temps"].append(f"{_label(t, comments)} = {_value_text(vals.get(str(t['address']).upper()))}"
                                            + (f" [{p['plc_name']}]" if len(out['plcs']) > 1 else ""))
    except BigDataError as e:
        out["errors"].append(f"수집기에 연결하지 못했습니다({e.kind})")
    finally:
        await client.aclose()
    return out


def answer_bigdata_status(fac_code: str, question: str) -> str:
    from app.core.scada_status import (extract_temp_kind, extract_zone_number, is_alarm_status_question,
                                       is_temp_status_question)
    if not facility_plcs(fac_code):
        return "이 설비에는 수집기에서 값을 읽는 PLC가 연결되어 있지 않습니다. (PLC 관리 › 값 출처: 수집기, 설비 연결 확인)"
    want_alarm, want_temp = is_alarm_status_question(question), is_temp_status_question(question)
    if not want_alarm and not want_temp:
        want_alarm = want_temp = True
    kind = extract_temp_kind(question)
    zone = extract_zone_number(question)
    coro_args = (fac_code, want_alarm, want_temp, kind, zone)
    try:
        asyncio.get_running_loop()
        in_loop = True
    except RuntimeError:
        in_loop = False
    if in_loop:
        # 이벤트 루프 안에서 불렸으면(비동기 경로) 별도 스레드에서 돌린다
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as ex:
            r = ex.submit(lambda: asyncio.run(_collect(*coro_args))).result(timeout=60)
    else:
        r = asyncio.run(_collect(*coro_args))

    parts = []
    if want_alarm:
        if r["alarms"]:
            shown = r["alarms"][:MAX_ALARMS]
            more = len(r["alarms"]) - len(shown)
            parts.append(f"현재 발생중인 알람 {len(r['alarms'])}건:\n" + "\n".join(f"- {a}" for a in shown)
                         + (f"\n- … 외 {more}건" if more > 0 else ""))
        elif r["plcs"] and len(r["no_alarm_tags"]) < len(r["plcs"]):
            parts.append("현재 발생중인 알람이 없습니다.")
        if r["no_alarm_tags"]:
            parts.append("참고: 수집기에 알람 태그가 지정되지 않은 PLC: " + ", ".join(r["no_alarm_tags"]))
    if want_temp:
        label = "설정온도" if kind == "sv" else "현재온도"
        where = f"{zone}존 " if zone is not None else ""
        if r["temps"]:
            parts.append(f"{where}{label}:\n" + "\n".join(f"- {x}" for x in r["temps"]))
        else:
            parts.append(f"{where}{label} 태그를 찾을 수 없습니다. (코멘트에 '온도'가 들어간 숫자 태그 기준)")
    if r["errors"]:
        parts.append("확인 필요: " + " / ".join(r["errors"]))
    if r["plcs"]:
        parts.append(f"※ EZ BigData 수집기 현재값 ({', '.join(r['plcs'])})")
    return "\n\n".join(parts)
