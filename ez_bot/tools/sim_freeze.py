"""
sim_freeze.py — 시뮬레이터 PLC 값을 지금 값 그대로 고정 (2026-12-22)

수집기 시뮬레이터 목록(/sim/api/plcs)에 나오는 PLC 만 대상이다 → 실제 PLC 에는 아무것도 쓰지 않는다.
각 태그의 현재값(수집기 읽기 API)을 읽어
  BOOL        → action=bit   on=현재값
  숫자(INT 등) → action=value target=현재값 rate=0 follow=0 (바로 고정, 흔들림 없음)
로 보낸다. 고정 값은 수집기 PC 의 sim-overrides.tsv 에 저장되어 재시작 뒤에도 유지된다.
되돌리기: 시뮬레이터 패널 "이 PLC 모두 원래대로"(releaseAll) — 자동 신호로 돌아간다.

  python -X utf8 tools/sim_freeze.py                 대상만 세어 보기(쓰지 않음)
  python -X utf8 tools/sim_freeze.py --apply         고정
  python -X utf8 tools/sim_freeze.py --verify 60     60초 동안 값이 바뀐 태그 세기(쓰지 않음)
  --equip 3,4 로 PLC 를 좁힐 수 있다.
⚠️ 키(BIGDATA_SIM_PANEL_KEY)는 .env 에서만 읽고 출력하지 않는다.
"""
import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.db.database  # noqa: E402,F401  (.env 로드)
from app.core.alarm_plan import SimClient  # noqa: E402
from app.core.bigdata_client import get_bigdata_client  # noqa: E402

CONCURRENCY = 8


def _fmt(x):
    x = float(x)
    return str(int(x)) if x.is_integer() else repr(x)


async def _sim_equips(sim):
    return sorted(int(p["equipId"]) for p in await sim.plcs() if p.get("equipId") is not None)


async def _snapshot(client, equip):
    tags = await client.tags(equip)
    vals = (await client.values(equip, [t["address"] for t in tags]))["values"]
    out = []
    for t in tags:
        a = str(t["address"]).upper()
        v = vals.get(a)
        if not v or v.get("value") is None or v.get("quality") not in (0, None):
            continue
        val = float(v["value"])
        if str(t.get("storeMode") or "").upper() == "ALARM":
            # 2026-12-23: 알람 태그 값은 이벤트 번호(1 발생, 2 해제, 3 시작 때 켜짐) — 2(해제)를 ON 으로 읽으면 안 된다
            val = 1.0 if int(val) in (1, 3) else 0.0
        out.append((a, str(t.get("dataType") or "").upper(), val))
    return tags, out


async def _post(sim, equip, action, **form):
    data = {"equip": str(int(equip)), "action": action, **{k: str(v) for k, v in form.items()}}
    r = await sim._c().post(sim.base + "/sim/api/set", headers={"X-Sim-Key": sim.key}, data=data)
    if r.status_code != 200:
        raise RuntimeError(f"{action} {form.get('address')} 실패 ({r.status_code})")


async def apply(equips, dry):
    sim, client = SimClient(), get_bigdata_client()
    try:
        allowed = set(await _sim_equips(sim))
        equips = [e for e in (equips or sorted(allowed)) if e in allowed]
        total = {"bit": 0, "value": 0, "skip": 0, "error": 0}
        for e in equips:
            tags, snap = await _snapshot(client, e)
            bits = [(a, v) for a, d, v in snap if d == "BOOL"]
            nums = [(a, v) for a, d, v in snap if d != "BOOL"]
            skip = len(tags) - len(snap)
            print(f"PLC {e}: 태그 {len(tags)} / 비트 {len(bits)} / 숫자 {len(nums)} / 값 없음 {skip}")
            total["skip"] += skip
            if dry:
                total["bit"] += len(bits)
                total["value"] += len(nums)
                continue
            sem = asyncio.Semaphore(CONCURRENCY)
            errs = []

            async def one(kind, a, v):
                async with sem:
                    try:
                        if kind == "bit":
                            await _post(sim, e, "bit", address=a, on=1 if v else 0)
                        else:
                            await _post(sim, e, "value", address=a, target=_fmt(v), rate=0, follow=0)
                        total[kind] += 1
                    except Exception as ex:  # noqa: BLE001
                        errs.append(str(ex))
            t0 = time.monotonic()
            await asyncio.gather(*[one("bit", a, v) for a, v in bits], *[one("value", a, v) for a, v in nums])
            total["error"] += len(errs)
            print(f"  → 완료 {time.monotonic() - t0:.0f}초, 오류 {len(errs)}" + (f" (예: {errs[0]})" if errs else ""))
        print(("[대상만 확인] " if dry else "[고정함] ") + str(total))
    finally:
        await sim.aclose()
        await client.aclose()


async def verify(equips, seconds):
    sim, client = SimClient(), get_bigdata_client()
    try:
        allowed = set(await _sim_equips(sim))
        equips = [e for e in (equips or sorted(allowed)) if e in allowed]
        first = {e: dict((a, v) for a, _, v in (await _snapshot(client, e))[1]) for e in equips}
        await asyncio.sleep(seconds)
        for e in equips:
            now = dict((a, v) for a, _, v in (await _snapshot(client, e))[1])
            changed = [a for a, v in now.items() if a in first[e] and abs(first[e][a] - v) > 1e-9]
            print(f"PLC {e}: 비교 {len(now)} / {seconds}초 동안 바뀜 {len(changed)}" + (f" 예 {changed[:8]}" if changed else ""))
    finally:
        await sim.aclose()
        await client.aclose()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--verify", type=int, default=0)
    ap.add_argument("--equip", default="")
    o = ap.parse_args()
    equips = [int(x) for x in o.equip.split(",") if x.strip()]
    if o.verify:
        asyncio.run(verify(equips, o.verify))
    else:
        asyncio.run(apply(equips, not o.apply))


if __name__ == "__main__":
    main()
