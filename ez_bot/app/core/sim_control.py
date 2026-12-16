"""
sim_control.py
==============
수집기 PLC 시뮬레이터 값 바꾸기 — PLC관리 › 알람 관리 › 알람테스트 (2026-12-07)

연결·키는 알람 관리 달력 구동(app/core/alarm_plan.py SimClient)과 같다.
  주소  ez_bot_mes.bot_adm_source (BIGDATA_API) api_base_url
  키    .env BIGDATA_SIM_PANEL_KEY → 헤더 X-Sim-Key (로그·오류 문구에 쓰지 않는다)

  GET  {base}/sim/api/plcs                                     시뮬레이터 PLC 목록 (여기 나오는 PLC 만 바꿀 수 있다)
  GET  {base}/sim/api/values?equip=&address=A,B                값 + 변경 중(overrides) 목록
  POST {base}/sim/api/set (form)
       equip, action=value,  address, target, rate(분당 변화, 0 = 바로), follow(0|1 자연 흔들림)
       equip, action=bit,    address, on=1|0
       equip, action=release, address        원래대로(시뮬레이터 자동 신호 / 샘플 범위)

배율(scale) — target 단위
  시뮬레이터 패널(sim.js)은 목록·현재값을 수집기가 읽는 값(배율 적용 후, 예 D2301 873.1℃)으로 보여 주고
  그 값 그대로 target 으로 보낸다. 응답 overrides[] 의 raw 는 PLC 원시값이다(예 873.1 → 8731).
  그래서 target·rate 는 "수집기 값(배율 적용 후)" 단위로 보낸다.
  안전장치: 배율이 1 이 아닌데 응답 raw 가 target 과 같으면(시뮬레이터가 원시값으로 받아들인 것) target/배율 로 한 번 다시 보낸다.

⚠️ 시뮬레이터 값만 바뀐다 — 실제 PLC 에는 아무것도 쓰지 않는다(수집기가 시뮬레이터로 읽는 PLC 만 목록에 나온다).
"""
from __future__ import annotations

import math
import re

ADDRESS_RE = re.compile(r"^[A-Z]{1,3}[0-9A-F]{1,8}(\.[0-9A-F])?$")
MAX_RATE = 100000.0
_raw_mode = {"value": False}     # 시뮬레이터가 target 을 원시값으로 받는 것이 확인되면 True (이 프로세스 동안)


def _log(msg):
    print(f"[SIM] {msg}")


class SimError(Exception):
    """화면에 그대로 보여 줄 문구"""


def _client():
    from app.core.alarm_plan import SimClient
    return SimClient()


def _addr(a):
    t = str(a or "").strip().upper()
    if not ADDRESS_RE.fullmatch(t):
        raise SimError(f"주소 형식이 올바르지 않습니다: {t[:20] or '(없음)'}")
    return t


def _number(v, label):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SimError(f"{label}에 숫자를 넣어 주세요.")
    if not math.isfinite(x):
        raise SimError(f"{label}에 숫자를 넣어 주세요.")
    return x


def _fmt(x):
    return f"{round(float(x), 6):g}"


def find_override(overrides, address):
    a = str(address or "").upper()
    for o in overrides or []:
        if str(o.get("address") or "").upper() == a:
            return o
    return None


def needs_raw_resend(override, target, scale):
    """응답 override 를 보고 시뮬레이터가 target 을 원시값으로 받아들였는지 (배율 1 이 아닐 때만 의미 있음)"""
    try:
        sc = float(scale or 1.0)
    except (TypeError, ValueError):
        return False
    if not override or abs(sc - 1.0) < 1e-9 or override.get("raw") is None:
        return False
    raw, t = float(override["raw"]), float(target)
    return abs(raw - t) < 1e-6 and abs(raw - t / sc) > 1e-6


async def _get(sim, path):
    if not sim.configured:
        raise SimError("시뮬레이터 키(BIGDATA_SIM_PANEL_KEY)가 설정되지 않았습니다. ez_bot/.env 에 넣고 챗봇 서버를 다시 시작하세요.")
    r = await sim._c().get(sim.base + path, headers={"X-Sim-Key": sim.key})
    if r.status_code != 200:
        raise SimError(f"시뮬레이터 응답 오류 ({r.status_code})")
    return r.json() or {}


async def _post(sim, equip, action, **form):
    if not sim.configured:
        raise SimError("시뮬레이터 키(BIGDATA_SIM_PANEL_KEY)가 설정되지 않았습니다. ez_bot/.env 에 넣고 챗봇 서버를 다시 시작하세요.")
    data = {"equip": str(int(equip)), "action": action, **{k: str(v) for k, v in form.items()}}
    r = await sim._c().post(sim.base + "/sim/api/set", headers={"X-Sim-Key": sim.key}, data=data)
    try:
        body = r.json() or {}
    except ValueError:
        body = {}
    if r.status_code != 200:
        msg = str(body.get("error") or "")[:150] if isinstance(body, dict) else ""
        raise SimError(f"시뮬레이터 {action} 실패 ({r.status_code}) {msg}".strip())
    return body if isinstance(body, dict) else {}


async def configured():
    return _client().configured


async def sim_equips():
    """시뮬레이터로 바꿀 수 있는 수집기 PLC 번호 집합. 키가 없거나 못 읽으면 SimError"""
    sim = _client()
    try:
        d = await _get(sim, "/sim/api/plcs")
        return {int(p["equipId"]) for p in d.get("plcs") or [] if p.get("equipId") is not None}
    except SimError:
        raise
    except Exception as e:  # noqa: BLE001
        raise SimError(f"시뮬레이터에 연결하지 못했습니다 ({type(e).__name__})")
    finally:
        await sim.aclose()


async def overrides(equip, addresses):
    """PLC 하나의 주소들 → {주소: 변경 중 정보 {kind, target, ratePerMin, done, raw, on…}} (변경 중인 것만)"""
    addrs = sorted({_addr(a) for a in addresses or [] if a})
    if not addrs:
        return {}
    sim = _client()
    try:
        d = await _get(sim, f"/sim/api/values?equip={int(equip)}&address={','.join(addrs)}")
    finally:
        await sim.aclose()
    want = set(addrs)
    return {str(o.get("address")).upper(): o for o in d.get("overrides") or [] if str(o.get("address") or "").upper() in want}


async def set_value(equip, address, target, rate=0.0, scale=1.0):
    """숫자 주소를 target(수집기 값 단위)으로 — rate 0 이면 바로, 아니면 분당 rate 씩 → {override, sentTarget, mode}"""
    address = _addr(address)
    t = _number(target, "목표값")
    rt = _number(rate if rate not in (None, "") else 0, "분당 변화")
    if rt < 0 or rt > MAX_RATE:
        raise SimError("분당 변화는 0 이상이어야 합니다 (0 = 바로).")
    try:
        sc = float(scale or 1.0) or 1.0
    except (TypeError, ValueError):
        sc = 1.0
    sim = _client()
    try:
        if _raw_mode["value"] and abs(sc - 1.0) > 1e-9:
            body = await _post(sim, equip, "value", address=address, target=_fmt(t / sc), rate=_fmt(rt / sc), follow=0)
            mode = "raw"
        else:
            body = await _post(sim, equip, "value", address=address, target=_fmt(t), rate=_fmt(rt), follow=0)
            mode = "engineering"
            ov = find_override(body.get("overrides"), address)
            if needs_raw_resend(ov, t, sc):
                _log(f"equip={equip} {address}: 시뮬레이터가 target 을 원시값으로 받음 → 배율 {sc:g} 로 나눠 다시 보냄")
                _raw_mode["value"] = True
                body = await _post(sim, equip, "value", address=address, target=_fmt(t / sc), rate=_fmt(rt / sc), follow=0)
                mode = "raw"
    finally:
        await sim.aclose()
    _log(f"equip={equip} {address} → {t:g} (분당 {rt:g}, {mode})")
    return {"override": find_override(body.get("overrides"), address), "sentTarget": t, "mode": mode}


async def release(equip, address):
    address = _addr(address)
    sim = _client()
    try:
        await _post(sim, equip, "release", address=address)
    finally:
        await sim.aclose()
    _log(f"equip={equip} {address} 원래대로")
    return {"released": address}


async def set_bit(equip, address, on):
    address = _addr(address)
    sim = _client()
    try:
        body = await _post(sim, equip, "bit", address=address, on=1 if on else 0)
    finally:
        await sim.aclose()
    _log(f"equip={equip} {address} {'ON' if on else 'OFF'}")
    return {"override": find_override(body.get("overrides"), address)}
