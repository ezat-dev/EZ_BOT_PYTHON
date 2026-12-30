"""
후속 F2·F3(2026-12-29) — 자동 추천 지표.
  · [자동 추천]: 고를 수 있는 지표 전체로 테스트 실행과 같은 학습을 하고(저장 안 함), 지표 사용 현황으로 고른다.
  · 기준: 모델이 실제로 썼고(used) 중요도 MIN_SHARE % 이상. 서로 같이 움직이는 지표(ρ ≥ MAX_RHO)는 중요도 높은 쪽만.
  · 항상 포함(include)은 기준과 상관없이 넣고, 항상 제외(exclude)는 학습에도 넣지 않는다.
  · 기록이 적으면 결과가 크게 흔들린다 — 화면에 안내를 붙인다.
  · 후속(12-30): 같이 움직이는 지표는 모든 쌍(corrAll)을 본다(예전 현황은 corrWith 하나만 있음).
    안정성 = 기록을 REPEAT 등분해 한 덩어리씩 뺀 기록으로 다시 학습했을 때 몇 번 뽑혔는지(stability).
순수 함수만 둔다(DB·파일 없음).
"""

MIN_SHARE = 5.0     # 중요도(%) 이상
MAX_RHO = 0.9       # 이 이상 같이 움직이면 중요도 낮은 쪽을 뺀다
REPEAT = 5          # 안정성 확인 — 기록을 5등분해 한 덩어리씩 빼고 다시 학습
STABLE_MIN = 0.6    # 반복 중 이 비율 미만으로 뽑힌 추천 지표는 "흔들림" 안내

NOTE_FEW = "기록이 적으면 실행할 때마다 추천이 크게 달라질 수 있습니다. 참고로만 쓰고, 테스트 실행으로 확인하십시오."
NOTE_NONE = "기준(중요도 5% 이상)을 넘는 지표가 없습니다. 항상 포함 지표만 고릅니다."


def _partner(f: dict, chosen: list, max_rho: float):
    """이미 고른 지표 중 이 지표와 max_rho 이상 같이 움직이는 것(가장 높은 것). corrAll 이 없으면 corrWith 하나만 본다."""
    cands = f.get("corrAll")
    if cands is None:
        cands = [f["corrWith"]] if f.get("corrWith") else []
    hits = [c for c in cands if c.get("code") in chosen and (c.get("rho") or 0) >= max_rho]
    return max(hits, key=lambda c: c.get("rho") or 0) if hits else None


def stability(main: dict, repeats: list, exclude=None) -> dict:
    """main = pick() 결과, repeats = 반복 학습 사용 현황 features 목록들(학습 못 하면 None).
       항상 포함은 빼고 기준만으로 다시 골라 지표별 뽑힌 횟수를 main.rows 에 hits 로 붙인다."""
    done = [r for r in repeats if r is not None]
    counts = {}
    for feats in done:
        for c in pick(feats, None, exclude)["codes"]:
            counts[c] = counts.get(c, 0) + 1
    for r in main["rows"]:
        r["hits"] = counts.get(r["code"], 0) if done else None
    shaky = [r["name"] for r in main["rows"] if done and r["pick"] and r["why"] == "기준 통과"
             and counts.get(r["code"], 0) < STABLE_MIN * len(done)]
    main["repeat"] = {"runs": len(repeats), "trained": len(done)}
    if repeats and len(done) < len(repeats):
        main["notes"].append(f"안정성 확인 {len(repeats)}회 중 {len(done)}회만 학습했습니다(기록을 빼면 학습 조건에 못 미침).")
    if shaky:
        main["notes"].append(f"기록 일부를 빼면 잘 뽑히지 않는 추천이 있습니다: {', '.join(shaky)}. 흔들리는 추천이니 테스트 실행으로 확인하십시오.")
    return main


def blocks(items: list, k: int = REPEAT) -> list:
    """순서대로 k등분해 한 덩어리씩 뺀 목록 k개(덩어리는 시간 순서 그대로)"""
    n = len(items)
    if n < k:
        return []
    cut = [round(n * i / k) for i in range(k + 1)]
    return [items[:cut[i]] + items[cut[i + 1]:] for i in range(k)]


def pick(features: list, include=None, exclude=None, min_share: float = MIN_SHARE, max_rho: float = MAX_RHO) -> dict:
    """features = 지표 사용 현황 행 목록(code, name, used, importance, corrWith{code, rho}).
       → {codes: 고른 지표(중요도 순, 항상 포함은 뒤에), rows: [{code, name, importance, used, pick, why}], notes}"""
    include = [c for c in (include or [])]
    exclude = set(exclude or [])
    rows_in = [f for f in (features or []) if f.get("code") not in exclude]
    rows_in.sort(key=lambda f: (not f.get("used"), -(f.get("importance") or 0.0)))
    chosen, rows = [], []
    for f in rows_in:
        code, imp = f.get("code"), float(f.get("importance") or 0.0)
        partner = _partner(f, chosen, max_rho)
        if code in include:
            why, ok = "항상 포함", True
        elif not f.get("used"):
            why, ok = "모델이 쓰지 않음", False
        elif imp < min_share:
            why, ok = f"중요도 {min_share:g}% 미만", False
        elif partner:
            why, ok = f"{partner.get('name') or partner.get('code')}와 같이 움직임(ρ {partner.get('rho')}) — 중요도 높은 쪽만", False
        else:
            why, ok = "기준 통과", True
        if ok:
            chosen.append(code)
        rows.append({"code": code, "name": f.get("name") or code, "importance": imp, "used": bool(f.get("used")),
                     "pick": ok, "why": why})
    # 항상 포함인데 현황에 없던 지표(학습에 못 들어간 경우)도 넣는다
    for c in include:
        if c not in chosen and c not in exclude:
            chosen.append(c)
            rows.append({"code": c, "name": c, "importance": None, "used": False, "pick": True, "why": "항상 포함"})
    notes = [NOTE_FEW]
    if not any(r["pick"] and r["why"] == "기준 통과" for r in rows):
        notes.insert(0, NOTE_NONE)
    return {"codes": chosen, "rows": rows, "notes": notes, "minShare": min_share, "maxRho": max_rho}
