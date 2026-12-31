"""
plc_active.py
==============
"지금 발생 중인 이상" 목록과 신호 하나의 간단 요약 (2026-12-02 사용자 요청)

  PLC 입출력 칩 → ① 지금 켜져 있는 이상 신호 목록을 먼저 보여준다 → 고르거나 입력
             → ② 간단 요약(언제부터 켜졌는지 · 이 신호가 막는 출력) → ③ [차근차근 점검](래더)

대상 신호 = 확실한 "ON이면 이상"(signal_meaning.confident == FAULT — 관리자 확정, 수집기 ALARM 태그, 확인 필요 아닌 코멘트 판정)
값       = EZ BigData 수집기 /values 에서 한 번에 (게이트웨이의 "한 번 100개" 상한·5초 제한을 피해 수집기에서 나눠 읽는다)
언제부터  = 수집기 /history 최근 24시간에서 마지막으로 꺼짐→켜짐이 된 시각

⚠️ 읽기 전용. 수집기에 없는 PLC(value_source가 BIGDATA가 아닌 PLC)는 건너뛴다 — 목록은 "수집 중인 신호" 기준이다.
"""
from __future__ import annotations

import asyncio
import re
import time

from app.core import signal_meaning as sm

HISTORY_WINDOW = "-24h"
MAX_SINCE_LOOKUPS = 20          # 언제부터를 찾는 신호 수 상한 (history 호출량)
MAX_ITEMS = 30
MAX_ON_ITEMS = 300        # 켜진 출력·비트 목록 상한


# =============================================
# 순수 함수
# =============================================
def is_on(row, store_mode=None):
    """수집기 /values 원본 행 → True/False, 믿을 수 없으면 None
       ALARM 태그는 값이 이벤트 번호다 — 1(발생)·3(시작 때 이미 켜짐)만 켜짐, 2(해제)는 꺼짐"""
    from app.core.bigdata_client import quality_failure
    if quality_failure(row):
        return None
    try:
        v = float(row.get("value"))
    except (TypeError, ValueError):
        return None
    if str(store_mode or "").upper() == "ALARM":
        return int(v) in (1, 3)
    return bool(v)


def on_since(points, store_mode=None):
    """최근 이력 [(epoch초, 값)] → 마지막으로 켜진 시각(epoch초) / 창 안에서 내내 켜져 있었으면 None
       ALARM 태그는 값이 이벤트(1 발생, 2 해제, 3 시작 때 이미 켜짐)이고, 그 밖의 비트는 0/1 이다."""
    pts = sorted((float(t), v) for t, v in points or [] if t is not None and v is not None)
    if not pts:
        return None
    if str(store_mode or "").upper() == "ALARM":
        from app.core.alarm_series import EVENT_ON, events_from_points
        ev = events_from_points(pts)
        if ev and ev[-1][1] is None:
            # 3(시작 때 이미 켜짐)으로 열린 구간은 실제 발생 시각을 모른다
            start = ev[-1][0]
            first = next((v for t, v in pts if t == start), None)
            return start if int(first or 0) == EVENT_ON else None
        return None
    since, prev = None, None
    for t, v in pts:
        on = bool(float(v))
        if on and prev is False:
            since = t
        elif not on:
            since = None
        prev = on
    return since


def ago_text(since, now=None):
    if since is None:
        return "24시간 넘게 ON"
    sec = max(0, int((now or time.time()) - since))
    if sec < 60:
        return "방금 ON"
    if sec < 3600:
        return f"{sec // 60}분 전부터"
    h, m = divmod(sec // 60, 60)
    return f"{h}시간 {m}분 전부터" if m else f"{h}시간 전부터"


def brief_text(info):
    """간단 요약 문장 — info {label, meaning, on, since, blocks:[{device, label}], valueText}"""
    lines = []
    m = info.get("meaning")
    if m == sm.FAULT:
        if info.get("on") is True:
            lines.append(f"[이상 발생 중] {info['label']} — {ago_text(info.get('since'))}")
        elif info.get("on") is False:
            lines.append(f"[이상 없음] {info['label']} — 지금 OFF")
        else:
            lines.append(f"[값 없음] {info['label']} — 이상 신호지만 지금 값을 모릅니다 ({info.get('valueText') or '값 없음'})")
    elif m == sm.NORMAL:
        if info.get("on") is True:
            lines.append(f"[동작 중] {info['label']}")
        elif info.get("on") is False:
            lines.append(f"[OFF] {info['label']} — ON이어야 하는데 OFF라면 아래 조건을 확인하세요.")
    else:
        return ""
    blocks = info.get("blocks") or []
    if m == sm.FAULT and blocks:
        names = ", ".join(b["label"] for b in blocks[:4]) + (f" 외 {len(blocks) - 4}곳" if len(blocks) > 4 else "")
        lines.append(f"ON되면 멈추는 출력: {names}")
    return "\n".join(lines)


# =============================================
# DB
# =============================================
def blocked_outputs(plc_id, devices, query=None):
    """디바이스 → 그 디바이스를 b접점으로 쓰는 출력(OUT/SET) [{device, comment}] — "켜지면 멈추는 출력" """
    devs = sorted({str(d).upper() for d in devices or [] if d})
    if not devs:
        return {}
    if query is None:
        from app.core.db_query import execute_query as query
    params = {"p": int(plc_id)}
    names = []
    for i, d in enumerate(devs):
        params[f"d{i}"] = d
        names.append(f":d{i}")
    rows = query(f"""
        SELECT DISTINCT n.device AS src, o.device, c.comment
        FROM ez_bot_mes.bot_adm_plc_condition_node n
        JOIN ez_bot_mes.bot_adm_plc_device_output o ON o.id = n.output_id
        LEFT JOIN ez_bot_mes.bot_adm_plc_device_comment c ON c.plc_id = o.plc_id AND c.device = o.device
        WHERE o.plc_id = :p AND o.control_type IN ('OUT', 'SET') AND n.node_type = 'NOT_CONTACT'
          AND n.device IN ({", ".join(names)})
        ORDER BY o.device
    """, params)
    out = {}
    for r in rows:
        out.setdefault(str(r["src"]).upper(), []).append({"device": r["device"], "comment": r.get("comment")})
    return out


# 2026-12-16: 이름으로 보는 알람 신호 — ALARM 프로그램 밖에 있는 알람 리셋·경보 정지 버튼, 알람 유지 비트(끝이 HS)
_ALARM_NAME = re.compile(r"ALARM|(?<![A-Z0-9])ALM(?![A-Z0-9])|ERROR|알람|경보|에러|(?<![A-Z0-9])HS\s*$", re.IGNORECASE)


def is_alarm_name(comment):
    return bool(_ALARM_NAME.search(str(comment or "")))


def alarm_program_devices(plc_id, query=None):
    """래더의 ALARM 프로그램(파일 이름에 ALARM — 09_ALARM·5_ALARM·07ALARM …)에서 OUT/SET 으로 켜는 주소 집합
       (2026-12-16 사용자 요청: PLC 입출력 첫 목록에서 알람을 빼야 하는데, 수집기에 알람 태그로 안 잡힌
        알람 램프·유지 비트(…TRIP TL, …OVERHEAT HS 등)가 섞여 나왔다 — 래더에서 알람 프로그램이 켜는 신호면 알람으로 본다)"""
    if query is None:
        from app.core.db_query import execute_query as query
    rows = query("""SELECT DISTINCT o.device FROM ez_bot_mes.bot_adm_plc_device_output o
                    JOIN ez_bot_mes.bot_adm_plc_category c ON c.id = o.category_id AND c.use_yn = 'Y'
                    WHERE o.plc_id = :p AND o.control_type IN ('OUT', 'SET')
                      AND UPPER(c.category_name) LIKE '%ALARM%'""", {"p": int(plc_id)}) or []
    return {str(r["device"]).upper() for r in rows}


def output_counts(plc_id, devices, query=None):
    devs = sorted({str(d).upper() for d in devices or [] if d})
    if not devs:
        return {}
    if query is None:
        from app.core.db_query import execute_query as query
    params = {"p": int(plc_id)}
    names = []
    for i, d in enumerate(devs):
        params[f"d{i}"] = d
        names.append(f":d{i}")
    rows = query(f"""SELECT device, COUNT(*) AS cnt FROM ez_bot_mes.bot_adm_plc_device_output
                     WHERE plc_id = :p AND device IN ({", ".join(names)}) GROUP BY device""", params)
    return {str(r["device"]).upper(): int(r["cnt"] or 0) for r in rows}


# =============================================
# 수집기
# =============================================
def _label(device, comment):
    from app.core.ladder_eval import name_of
    return name_of(device, comment)


async def _since_map(client, equip_id, devices, store_modes):
    if not devices:
        return {}
    try:
        h = await client.history(equip_id, devices[:MAX_SINCE_LOOKUPS], HISTORY_WINDOW, "now")
    except Exception as e:
        print(f"[PLC_ACTIVE] 이력을 읽지 못함: {e}")
        return {}
    out = {}
    for a, s in (h.get("series") or {}).items():
        out[str(a).upper()] = on_since(s.get("points"), s.get("storeMode") or store_modes.get(str(a).upper()))
    return out


ALARM_STORE = "ALARM"


def is_input(device):
    """입력 X (미쓰비시 X·DX)"""
    return bool(re.match(r"^D?X[0-9A-F]", str(device or "").upper()))


def on_io_targets(table, collected):
    """PLC 입출력 첫 목록 (2026-12-08 사용자 요청: "출력과 비트 중 알람이 아닌 것")
       수집 중인 비트 신호 중 — 입력 X 는 빼고(출력 Y · 내부 비트 M·B·L 등), 수집기 알람 태그와
       "ON이면 이상"으로 판정된 신호(확인 필요 포함)도 뺀다. 켜져 있는지는 값을 읽어 거른다."""
    out = []
    for d, t in collected.items():
        if not sm.is_bit_device(d) or is_input(d):
            continue
        if str(t.get("storeMode") or "").upper() == ALARM_STORE:
            continue
        if sm.confident(table.get(d)) == sm.FAULT:      # 2026-12-31: 확인 필요인 자동 판정은 정상 칸에 둔다
            continue
        out.append(d)
    return sorted(out)


def on_io_fault_targets(table, collected):
    """2026-12-31 PLC 입출력 첫 목록의 [이상신호] 칸 — on_io_targets 가 빼는 것(수집기 알람 태그 · "ON이면 이상" 신호)
       중 출력·비트(입력 X 제외). 래더 ALARM 프로그램·알람 이름 신호는 active_faults_for_plc 에서 이쪽으로 옮긴다."""
    out = []
    for d, t in collected.items():
        if not sm.is_bit_device(d) or is_input(d):
            continue
        if (str(t.get("storeMode") or "").upper() == ALARM_STORE
                or sm.confident(table.get(d)) == sm.FAULT):     # 관리자 확정 또는 확인 필요가 아닌 자동 판정만
            out.append(d)
    return sorted(out)


def _pick_targets(kind, table, collected):
    """kind 별로 볼 신호를 고른다 (2026-12-07 사용자 요청)
       io    — PLC 입출력: "ON이면 이상" 신호 중 수집기에서 알람(storeMode ALARM)으로 저장되는 것은 뺀다 → 입력 X · 출력 Y · 내부 M 등
       alarm — 설비알람: 수집기에서 알람으로 저장되는 신호만 (신호 의미를 '정상/판정 안 함'으로 확정한 것은 뺀다)
       all   — 예전 동작(둘 다)"""
    def is_alarm(d):
        return str((collected.get(d) or {}).get("storeMode") or "").upper() == ALARM_STORE
    if kind == "alarm":
        out = []
        for d in collected:
            if not is_alarm(d):
                continue
            m = sm.confident(table.get(d))
            if m in (sm.NORMAL, sm.NONE):
                continue
            out.append(d)
        return out
    if kind == "on_io":
        return on_io_targets(table, collected)
    faults = [d for d, v in table.items() if sm.confident(v) == sm.FAULT and d in collected]
    if kind == "io":
        return [d for d in faults if not is_alarm(d)]
    return faults


def _on_items(plc, on, table, collected, counts, section="normal"):
    """켜진 출력·비트 → 후보 행. 출력 Y 먼저, 그다음 내부 비트 — 주소 순.
       코멘트가 없는 주소는 무엇인지 알 수 없어 뺀다(주소로 직접 입력하면 찾을 수 있다).
       section: "fault"(이상신호 칸) | "normal"(정상신호 칸) — 2026-12-31"""
    items = []
    for d in on:
        mi = table.get(d) or {}
        comment = str(mi.get("comment") or (collected.get(d) or {}).get("name") or "").strip()
        if not comment or comment.upper() == d:
            continue
        normal = sm.confident(mi) == sm.NORMAL
        if section == "fault":
            items.append({
                "plcCode": plc["plc_code"], "plcName": plc.get("plc_name") or plc["plc_code"],
                "device": d, "comment": comment, "label": _label(d, comment),
                "hasLadder": counts.get(d, 0) > 0, "since": None, "sinceText": "",
                "kindText": "출력" if d.startswith("Y") else "비트", "section": "fault", "blocks": [],
                "status": {"level": "fault", "text": "이상(ON)", "mark": sm.LEVEL_MARK["fault"], "meaning": mi.get("meaning")},
            })
            continue
        items.append({
            "plcCode": plc["plc_code"], "plcName": plc.get("plc_name") or plc["plc_code"],
            "device": d, "comment": comment, "label": _label(d, comment),
            "hasLadder": counts.get(d, 0) > 0, "since": None, "sinceText": "",
            "kindText": "출력" if d.startswith("Y") else "비트", "section": "normal",
            "blocks": [],
            "status": {"level": "run", "text": "동작 중(ON)" if normal else "ON",
                       "mark": sm.LEVEL_MARK["run"], "meaning": mi.get("meaning")},
        })
    items.sort(key=lambda it: (0 if it["device"].startswith("Y") else 1, _dev_key(it["device"])))
    return items


def _dev_key(d):
    m = re.match(r"^([A-Z]+)([0-9A-F]+)", d)
    if not m:
        return (d, 0)
    try:
        return (m.group(1), int(m.group(2), 16 if m.group(1) in ("X", "Y", "B", "W", "DX", "DY") else 10))
    except ValueError:
        return (m.group(1), 0)


async def active_faults_for_plc(plc, client=None, kind="all"):
    """PLC 하나 → {items: [지금 켜진 이상 신호], checked: 읽은 신호 수, error: 문구 또는 None}
       kind: io(이상 신호, 알람 제외) | on_io(PLC 입출력 — 켜진 출력·비트, 알람 제외) | alarm(설비알람, 알람만) | all"""
    if str(plc.get("value_source") or "").upper() != "BIGDATA":
        return {"items": [], "checked": 0, "error": None}
    from app.core.bigdata_status import _client, _tags
    own = client is None
    client = client or _client()
    try:
        info = await client.find_plc(plc["plc_code"])
        if not info:
            return {"items": [], "checked": 0, "error": f"{plc.get('plc_name') or plc['plc_code']}: 수집기에 등록되지 않은 PLC"}
        tags = await _tags(client, info["equipId"])
        collected = {str(t.get("address") or "").upper(): t for t in tags}
        table = await sm.table_for(plc["id"])
        targets = _pick_targets(kind, table, collected)
        faults = []
        if kind == "on_io":
            # 2026-12-31: 빼던 알람·"ON이면 이상" 신호는 [이상신호] 칸으로 (정상신호 칸 위)
            faults = on_io_fault_targets(table, collected)
        if kind == "on_io" and targets:
            # 2026-12-16: 래더 ALARM 프로그램이 켜는 신호(알람 램프·유지 비트)도 알람이라 정상 칸에서 뺀다 → 이상 칸으로
            try:
                alarm_devs = await asyncio.to_thread(alarm_program_devices, plc["id"])
                faults += [d for d in targets if d in alarm_devs]
                targets = [d for d in targets if d not in alarm_devs]
            except Exception as e:      # 못 읽으면 예전처럼(수집기 알람 태그만 뺀 목록)
                print(f"[PLC_ACTIVE] 래더 알람 프로그램 조회 생략: {e}")
            named = {d for d in targets
                     if is_alarm_name((table.get(d) or {}).get("comment") or (collected.get(d) or {}).get("name"))}
            faults += sorted(named)
            targets = [d for d in targets if d not in named]
        faults = list(dict.fromkeys(faults))
        if kind == "on_io":
            # 신호 의미가 "ON이면 정상"·"판정 안 함"(버튼 등)으로 확실하면 알람 쪽이어도 정상 칸 (설비알람 목록과 같은 규칙)
            calm = [d for d in faults if sm.confident(table.get(d)) in (sm.NORMAL, sm.NONE)]
            faults = [d for d in faults if d not in calm]
            targets = sorted(set(targets) | set(calm))
        if not targets and not faults:
            return {"items": [], "checked": 0, "error": None}
        vals = (await client.values(info["equipId"], targets + faults)).get("values") or {}
        vals = {str(k).upper(): v for k, v in vals.items()}
        on = [d for d in targets if is_on(vals.get(d), collected[d].get("storeMode")) is True]
        store_modes = {d: collected[d].get("storeMode") for d in on}
        if kind == "on_io":
            on_f = [d for d in faults if is_on(vals.get(d), collected[d].get("storeMode")) is True]
            counts = await asyncio.to_thread(output_counts, plc["id"], on + on_f)
            return {"items": _on_items(plc, on_f, table, collected, counts, "fault")
                             + _on_items(plc, on, table, collected, counts),
                    "checked": len(targets) + len(faults), "error": None}
        since = await _since_map(client, info["equipId"], on, store_modes)
        blocks = await asyncio.to_thread(blocked_outputs, plc["id"], on)
        counts = await asyncio.to_thread(output_counts, plc["id"], on)
        items = []
        for d in on:
            comment = (table.get(d) or {}).get("comment") or collected[d].get("name")
            items.append({
                "plcCode": plc["plc_code"], "plcName": plc.get("plc_name") or plc["plc_code"],
                "device": d, "comment": comment, "label": _label(d, comment),
                "hasLadder": counts.get(d, 0) > 0, "since": since.get(d), "sinceText": ago_text(since.get(d)),
                "blocks": [{"device": b["device"], "label": _label(b["device"], b.get("comment"))} for b in blocks.get(d, [])],
                "status": {"level": "fault", "text": "이상 발생(ON)", "mark": sm.LEVEL_MARK["fault"], "meaning": sm.FAULT},
            })
        # 최근에 켜진 것부터 (언제부터를 모르는 것 — 오래 켜져 있던 것 — 은 뒤로)
        items.sort(key=lambda it: -(it["since"] or 0))
        return {"items": items, "checked": len(targets), "error": None}
    except Exception as e:
        print(f"[PLC_ACTIVE] {plc.get('plc_code')} 발생 중 이상을 읽지 못함: {e}")
        return {"items": [], "checked": 0, "error": f"{plc.get('plc_name') or plc['plc_code']}: 수집기 값을 읽지 못함"}
    finally:
        if own:
            await client.aclose()


async def active_faults(plcs, kind="all"):
    """설비의 PLC 여러 대 → {items, checked, errors}"""
    out = {"items": [], "checked": 0, "errors": []}
    for plc in plcs:
        r = await active_faults_for_plc(plc, kind=kind)
        out["items"] += r["items"]
        out["checked"] += r["checked"]
        if r["error"]:
            out["errors"].append(r["error"])
    if kind == "on_io":         # PLC 여러 대여도 이상신호 칸이 먼저 (2026-12-31)
        out["items"].sort(key=lambda it: 0 if it.get("section") == "fault" else 1)
    out["total"] = len(out["items"])
    out["items"] = out["items"][:MAX_ON_ITEMS if kind == "on_io" else MAX_ITEMS]
    if len(plcs) > 1:
        for it in out["items"]:
            it["label"] = f"{it['label']} · {it['plcName']}"
    return out


async def brief_for(plc, device, value_entry=None):
    """선택한 신호 하나의 간단 요약 → {text, meaning, on, since, blocks} (의미가 없으면 text "")"""
    d = str(device or "").upper()
    table = await sm.table_for(plc["id"])
    mi = table.get(d)
    meaning = sm.confident(mi)
    if meaning not in (sm.FAULT, sm.NORMAL):
        return {"text": "", "meaning": meaning}
    e = value_entry or {}
    on = e.get("on") if e.get("ok") and isinstance(e.get("on"), bool) else None
    since = None
    if on and meaning == sm.FAULT and str(plc.get("value_source") or "").upper() == "BIGDATA":
        from app.core.bigdata_status import _client
        client = _client()
        try:
            info = await client.find_plc(plc["plc_code"])
            if info:
                since = (await _since_map(client, info["equipId"], [d], {})).get(d)
        finally:
            await client.aclose()
    blocks = (await asyncio.to_thread(blocked_outputs, plc["id"], [d])).get(d, []) if meaning == sm.FAULT else []
    info = {"label": _label(d, (mi or {}).get("comment")), "meaning": meaning, "on": on, "since": since,
            "valueText": e.get("message"),
            "blocks": [{"device": b["device"], "label": _label(b["device"], b.get("comment"))} for b in blocks]}
    return {**info, "text": brief_text(info)}
