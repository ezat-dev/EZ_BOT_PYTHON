"""
후속 F2·F3(2026-12-29) — 자동 추천 지표.
  · [자동 추천]: 고를 수 있는 지표 전체로 테스트 실행과 같은 학습을 하고(저장 안 함), 지표 사용 현황으로 고른다.
  · 기준: 모델이 실제로 썼고(used) 중요도 MIN_SHARE % 이상. 서로 같이 움직이는 지표(ρ ≥ MAX_RHO)는 중요도 높은 쪽만.
  · 항상 포함(include)은 기준과 상관없이 넣고, 항상 제외(exclude)는 학습에도 넣지 않는다.
  · 기록이 적으면 결과가 크게 흔들린다 — 화면에 안내를 붙인다.
순수 함수만 둔다(DB·파일 없음).
"""

MIN_SHARE = 5.0     # 중요도(%) 이상
MAX_RHO = 0.9       # 이 이상 같이 움직이면 중요도 낮은 쪽을 뺀다

NOTE_FEW = "기록이 적으면 실행할 때마다 추천이 크게 달라질 수 있습니다. 참고로만 쓰고, 테스트 실행으로 확인하십시오."
NOTE_NONE = "기준(중요도 5% 이상)을 넘는 지표가 없습니다. 항상 포함 지표만 고릅니다."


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
        cw = f.get("corrWith") or {}
        if code in include:
            why, ok = "항상 포함", True
        elif not f.get("used"):
            why, ok = "모델이 쓰지 않음", False
        elif imp < min_share:
            why, ok = f"중요도 {min_share:g}% 미만", False
        elif cw.get("code") in chosen and (cw.get("rho") or 0) >= max_rho:
            why, ok = f"{cw.get('name') or cw.get('code')}와 같이 움직임(ρ {cw.get('rho')}) — 중요도 높은 쪽만", False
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
