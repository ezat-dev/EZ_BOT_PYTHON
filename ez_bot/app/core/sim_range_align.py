"""
sim_range_align.py
==================
시뮬레이터 샘플 범위를 생산 중 패턴의 기준 안으로 맞추기 (2026-12-08 사용자 요청)

  "이제부터 샘플데이터는 설비의 온도범위 안에서 쌓이게, 추세알람은 테스트했을 때만 나오게"

  1분 판정(notice.conditions_for)이 생산 중 패턴의 기준(range_specs)을 구한 뒤 부른다.
  짝지은 수집기 파라미터(point_code)마다 샘플 범위(simMin~simMax)를 기준 가운데의 좁은 띠로 정한다.
    띠 폭 = 기준 폭 / BAND_DIV (가운데 ± 폭/2) — 띠 안에서 아무리 움직여도
    추세 판정(최근 15점 기울기로 withinMin 분 안에 기준에 닿는가)에 걸리지 않을 만큼 좁게.
  LOT·패턴이 바뀌거나 [기준 변경]으로 하한·상한이 바뀌면 다시 맞춘다(같은 값이면 아무것도 보내지 않는다).

  ⚠️ 시뮬레이터 PLC 의 파라미터만 — 실제 PLC 의 샘플 범위는 수집기가 무시하지만 그래도 건드리지 않는다.
  ⚠️ 수집기는 샘플 범위를 바꾸면 그 주소에 걸어 둔 시험값(고정·서서히)을 푼다 → 시험 중 LOT 가 바뀌면 시험값이 풀린다.
  끄기: .env SIM_RANGE_ALIGN=0
"""
from __future__ import annotations

import math
import os

BAND_DIV = 15.0          # 띠 폭 = 기준 폭 / 15  (예 920~940 → 929.3~930.7)
_applied = {}            # (설비, 파라미터 코드) → (simMin, simMax) 이 프로세스에서 마지막으로 맞춘 값


def enabled():
    if str(os.getenv("SIM_RANGE_ALIGN", "1")).strip().lower() in ("0", "n", "no", "off", "false"):
        return False
    # ✅ 2026-12-23: 시뮬레이터 값 고정 중(bot_adm_config SIM_VALUES_FROZEN='Y')이면 범위를 보내지 않는다 —
    #    수집기는 범위를 바꾸면 그 주소의 고정을 풀어서, 8082 를 재시작할 때마다 온도값 고정이 풀렸다.
    try:
        from app.core.alarm_plan import get_config
        return (get_config("SIM_VALUES_FROZEN", "N") or "N").upper() != "Y"
    except Exception:  # noqa: BLE001
        return True


def _res(scale):
    """수집기 값 한 칸 — PLC 원시값이 정수라 배율이 곧 해상도 (배율 없거나 1 이상이면 1)"""
    try:
        s = float(scale)
    except (TypeError, ValueError):
        return 1.0
    return s if 0 < s < 1 else 1.0


def _round(v, res):
    digits = max(0, -int(math.floor(math.log10(res)))) if res < 1 else 0
    return round(round(v / res) * res, digits)


def target_range(lo, hi, scale=None):
    """기준 lo~hi → 샘플 범위 (simMin, simMax) 또는 None (한쪽만 있거나 폭이 너무 좁음)"""
    if lo is None or hi is None:
        return None
    lo, hi = float(lo), float(hi)
    if not (hi > lo):
        return None
    res = _res(scale)
    mid = (lo + hi) / 2.0
    half = max((hi - lo) / BAND_DIV / 2.0, res)
    if half > (hi - lo) / 4.0:          # 해상도에 비해 기준이 너무 좁다 — 맞추지 않는다
        return None
    a, b = _round(mid - half, res), _round(mid + half, res)
    if not (lo < a < b < hi):
        return None
    return a, b


async def align(fac_code, specs, points=None, sim_ids=None, save=None, applied=None):
    """specs: notice.range_specs 결과(생산 중 패턴). → 바꾼 항목 [{item, code, simMin, simMax}]
       points/sim_ids/save 는 시험용 주입 (없으면 수집기에서 읽고 temp_points.save_point 로 저장)"""
    if not enabled():
        return []
    applied = _applied if applied is None else applied
    want = []
    for s in specs or []:
        code = str(s.get("point_code") or "").strip().upper()
        if not code or not s.get("active"):
            continue
        want.append((s, code))
    if not want:
        return []
    if points is None:
        from app.core import temp_points as tp
        points = (await tp.list_points(fac_code, values=False)).get("points") or []
    if sim_ids is None:
        from app.core import sim_control as sc
        sim_ids = await sc.sim_equips() if await sc.configured() else set()
    if save is None:
        from app.core import temp_points as tp

        async def save(body):
            return await tp.save_point(body, user="챗봇:샘플범위")
    by_code = {str(p.get("code") or "").upper(): p for p in points}
    changed = []
    for s, code in want:
        p = by_code.get(code)
        if not p or p.get("equipId") is None or int(p["equipId"]) not in sim_ids:
            continue
        rng = target_range(s.get("lo"), s.get("hi"), p.get("scale"))
        if not rng:
            continue
        key = (str(fac_code), code)
        cur = (p.get("simMin"), p.get("simMax"))
        try:
            same = cur[0] is not None and cur[1] is not None and \
                abs(float(cur[0]) - rng[0]) < 1e-9 and abs(float(cur[1]) - rng[1]) < 1e-9
        except (TypeError, ValueError):
            same = False
        if same or applied.get(key) == rng:
            applied[key] = rng
            continue
        pid = p.get("pointId") or p.get("id")
        await save({"pointId": pid, "simMin": rng[0], "simMax": rng[1]})
        applied[key] = rng
        changed.append({"item": s["item"], "code": code, "simMin": rng[0], "simMax": rng[1],
                        "from": [cur[0], cur[1]], "lo": s.get("lo"), "hi": s.get("hi")})
    if changed:
        print(f"[SIM_RANGE] {fac_code} 샘플 범위를 기준 가운데로: "
              + ", ".join(f"{c['item']}({c['code']}) {c['from'][0]}~{c['from'][1]} → {c['simMin']}~{c['simMax']}"
                          f" (기준 {c['lo']}~{c['hi']})" for c in changed))
    return changed
