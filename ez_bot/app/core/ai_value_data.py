"""
ai_value_data.py — 값 예측(경도) 학습 기록 만들기 (2026-12-29 파트 4 단계 5a, 사용자 결정: 추천안)

  학습 한 줄 = 배치 한 건(bot_prc_work, 끝난 작업만).
    · 정답  = 그 배치의 '최종' 경도 검사(bot_prc_spc, work_code 로 연결). 정답이 없는 배치는 학습에서 뺀다.
    · 조건  = 배치 시작~종료 동안의 MES 온도 기록(bot_prc_temp, 1분)을 요약한 값(지표).
              칸 이름은 bot_prc_temp_comment("이름 현재값"/"이름 설정값")에서 읽고, 같은 이름의 현재값·설정값을 짝짓는다.
    · 규격  = 그 제품의 가장 최근 '최종' 검사 행의 상·하한(숫자). 품번 마스터(bot_mst_product)의 검도 글자는 보여 주기만.
  모델 단위 = 제품 × 설비 → 모델 target_id = "설비코드:제품코드".
  지표 코드 = "요약방법:온도칸" (예 B_MEAN:TEMP_VAL_001), 작업 시간은 B_DUR 하나.

  ✅ 읽기만 한다. 실제 측정값은 예측 입력이 아니다(정답으로만 쓴다).
  ✅ 온도 칸 이름은 설명 표에 있는 temp_val_NNN 만 SQL 에 넣는다(형식 검사) — 나머지 값은 모두 바인딩.
  ⚠️ 사용자 문구에 경로·SQL·주소를 넣지 않는다.
"""
from __future__ import annotations

import bisect
import math
import re
import time
from datetime import datetime, timedelta
from typing import Optional

SCHEMA = "ez_bot_mes"
FINAL = "최종"          # 정답으로 쓰는 검사 구분

# 맞힐 값 — 검사 표 칸, 규격 칸, 품번 마스터 검도 글자 칸
MEASURES = {
    "SURF": {"name": "표면경도", "unit": "HRC", "col": "surf_hrc_avg", "lo": "surf_hrc_min", "hi": "surf_hrc_max", "mst": "prd_val_061"},
    "CORE": {"name": "심부경도", "unit": "HRC", "col": "core_hrc", "lo": "core_hrc_min", "hi": "core_hrc_max", "mst": "prd_val_062"},
    "ECD": {"name": "유효경화깊이", "unit": "mm", "col": "ecd_mm", "lo": "ecd_min", "hi": "ecd_max", "mst": "prd_val_063"},
}

# 배치 요약 방법 — (코드, 이름, 설정값 칸이 있어야 하는지). 지표 마스터(bot_ai_feature_master, source_type BATCH)와 같은 코드
METHODS = (("B_MEAN", "평균", False), ("B_MAX", "최댓값", False), ("B_MIN", "최솟값", False), ("B_STD", "변동폭", False),
           ("B_DEV", "평균 편차", True), ("B_REACH", "설정값 도달 시간", True))
DUR = "B_DUR"
DUR_NAME = "작업 시간"
METHOD_NAMES = {c: n for c, n, _s in METHODS} | {DUR: DUR_NAME}
RECOMMENDED = {"B_MEAN", "B_DEV", DUR}     # 처음 고를 때 추천(지표 마스터 recommend_yn 이 있으면 그 값을 쓴다)

REACH_REL, REACH_ABS = 0.01, 0.02   # 설정값 근처 = |현재값 − 설정값| ≤ max(1% × |설정값|, 0.02)
MIN_COVER = 0.5                     # 배치 시간(분)의 절반 이상 1분 기록이 있어야 조건 값을 만든다
COL_RE = re.compile(r"^temp_val_\d{3}$")
EXCLUDE = {"NO_LABEL": "정답(최종 경도) 없음", "NO_TEMP": "온도 기록 부족", "NO_VALUE": "고른 지표 값 없음"}
CHECK_MAX_DAYS = 3650


class ValueDataError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _q(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _f(v) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


# =============================================
# 칸 설명 → 지표 목록 (순수)
# =============================================
def _split_label(comment: str) -> tuple:
    """'침탄 현재값' → ('침탄', 'PV'), '침탄 설정값' → ('침탄', 'SV'), 그 밖 → (설명, 'PV')"""
    s = str(comment or "").strip()
    for suf, k in (("현재값", "PV"), ("설정값", "SV")):
        if s.endswith(suf):
            return s[: -len(suf)].strip() or s, k
    return s, "PV"


def catalog_of(comments: list, has_data: Optional[dict] = None, recommend: Optional[set] = None) -> list:
    """설명 표 행 [{col_name, col_comment, col_unit, scale_factor}] → 고를 수 있는 지표 목록
       [{code, name, method, methodName, col, svCol, unit, hasData, recommended}] + 작업 시간."""
    rec = RECOMMENDED if recommend is None else recommend
    pv, sv = {}, {}
    for r in comments:
        col = str(r.get("col_name") or "").lower()
        if not COL_RE.match(col):
            continue
        base, k = _split_label(r.get("col_comment"))
        (pv if k == "PV" else sv).setdefault(base, {"col": col, "unit": r.get("col_unit") or ""})
    out = []
    for base, p in pv.items():
        s = sv.get(base)
        for code, mname, need_sv in METHODS:
            if need_sv and not s:
                continue
            unit = "분" if code == "B_REACH" else p["unit"]
            out.append({"code": f"{code}:{p['col'].upper()}", "name": f"{base} {mname}", "method": code, "methodName": mname,
                        "col": p["col"], "svCol": s["col"] if s else None, "unit": unit,
                        "hasData": True if has_data is None else bool(has_data.get(p["col"])),
                        "recommended": code in rec})
    out.append({"code": DUR, "name": DUR_NAME, "method": DUR, "methodName": DUR_NAME, "col": None, "svCol": None,
                "unit": "분", "hasData": True, "recommended": DUR in rec})
    return out


# =============================================
# 배치 요약 (순수 — 시험은 이 함수로)
# =============================================
def summarize(batch: dict, ts: list, rows: list, feats: list, cat: dict, scales: Optional[dict] = None) -> dict:
    """batch {start, end}, ts = 정렬된 측정 시각(epoch 초) 목록, rows = 같은 순서의 {칸: 값},
       feats = 지표 코드 목록, cat = {코드: 지표 정보} → {"x": {코드: 값|None}, "cover": 비율, "minutes": 분}"""
    a, b = batch["start"].timestamp(), batch["end"].timestamp()
    minutes = max((b - a) / 60.0, 0.0)
    i, j = bisect.bisect_left(ts, a), bisect.bisect_right(ts, b)
    seg_t, seg = ts[i:j], rows[i:j]
    cover = min(1.0, len(seg) / minutes) if minutes >= 1 else (1.0 if seg else 0.0)
    sc = scales or {}

    def col_vals(col):
        k = sc.get(col) or 1.0
        return [(t, v * k) for t, r in zip(seg_t, seg) if (v := _f(r.get(col))) is not None]

    x = {}
    for code in feats:
        if code == DUR:
            x[code] = round(minutes, 1)
            continue
        info = cat.get(code)
        if not info or cover < MIN_COVER:
            x[code] = None
            continue
        pv = col_vals(info["col"])
        if not pv:
            x[code] = None
            continue
        vals = [v for _t, v in pv]
        m = info["method"]
        if m == "B_MEAN":
            x[code] = sum(vals) / len(vals)
        elif m == "B_MAX":
            x[code] = max(vals)
        elif m == "B_MIN":
            x[code] = min(vals)
        elif m == "B_STD":
            mu = sum(vals) / len(vals)
            x[code] = math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals))
        elif m in ("B_DEV", "B_REACH"):
            svd = dict(col_vals(info["svCol"])) if info.get("svCol") else {}
            pairs = [(t, v, svd[t]) for t, v in pv if t in svd]
            if not pairs:
                x[code] = None
            elif m == "B_DEV":
                x[code] = sum(v - s for _t, v, s in pairs) / len(pairs)
            else:   # 처음으로 설정값 근처에 든 때까지(분). 끝까지 못 들면 배치 시간 전체
                hit = next((t for t, v, s in pairs if abs(v - s) <= max(REACH_REL * abs(s), REACH_ABS)), None)
                x[code] = round(((hit if hit is not None else b) - a) / 60.0, 1)
        else:
            x[code] = None
        if x[code] is not None:
            x[code] = round(float(x[code]), 4)
    return {"x": x, "cover": round(cover, 3), "minutes": round(minutes, 1)}


def classify(batches: list, feats: list) -> dict:
    """요약까지 끝난 배치 → {usable, counts{total, labeled, usable, NO_LABEL, NO_TEMP, NO_VALUE}} (순수)"""
    cnt = {"total": len(batches), "labeled": 0, "usable": 0, "NO_LABEL": 0, "NO_TEMP": 0, "NO_VALUE": 0}
    usable = []
    for bt in batches:
        if bt.get("y") is None:
            bt["excl"] = "NO_LABEL"
        else:
            cnt["labeled"] += 1
            if bt.get("cover", 0) < MIN_COVER and any(f != DUR for f in feats):
                bt["excl"] = "NO_TEMP"
            elif any((bt.get("x") or {}).get(f) is None for f in feats):
                bt["excl"] = "NO_VALUE"
            else:
                bt["excl"] = None
        if bt["excl"]:
            cnt[bt["excl"]] += 1
        else:
            usable.append(bt)
    cnt["usable"] = len(usable)
    return {"usable": sorted(usable, key=lambda r: r["end"]), "counts": cnt}


def exclude_text(counts: dict) -> str:
    parts = [f"{EXCLUDE[k]} {counts[k]}건" for k in ("NO_LABEL", "NO_TEMP", "NO_VALUE") if counts.get(k)]
    return ("제외: " + ", ".join(parts)) if parts else ""


def parse_target(target_id: str) -> tuple:
    s = str(target_id or "")
    if ":" not in s:
        return None, None
    fac, prod = s.split(":", 1)
    return fac.strip(), prod.strip()


# =============================================
# DB 읽기
# =============================================
_cache: dict = {}
CACHE_SEC = 60


def _cached(key, fn):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[1] < CACHE_SEC:
        return hit[0]
    v = fn()
    if len(_cache) > 64:
        _cache.clear()
    _cache[key] = (v, time.monotonic())
    return v


def _comments(fac) -> list:
    return _q(f"""SELECT col_name, col_comment, col_unit, scale_factor FROM {SCHEMA}.bot_prc_temp_comment
                  WHERE fac_code = :f AND use_yn = 'Y' ORDER BY sort_order, col_name""", {"f": fac})


def _recommend_codes() -> Optional[set]:
    try:
        rows = _q(f"SELECT feature_code, recommend_yn FROM {SCHEMA}.bot_ai_feature_master WHERE source_type = 'BATCH'")
    except Exception:  # noqa: BLE001 — 추천 칸을 아직 추가하지 않은 DB
        return None
    return {r["feature_code"] for r in rows if r.get("recommend_yn") == "Y"} if rows else None


def _has_data(fac, cols) -> dict:
    """최근 7일에 값이 있는 칸 — 비어 있는 칸은 화면에서 고를 수 없게"""
    cols = [c for c in cols if COL_RE.match(c)]
    if not cols:
        return {}
    sel = ", ".join(f"COUNT({c}) AS {c}" for c in cols)
    since = datetime.now() - timedelta(days=7)
    r = _q(f"SELECT {sel} FROM {SCHEMA}.bot_prc_temp WHERE fac_code = :f AND measured_dt >= :a", {"f": fac, "a": since})
    return {c: int((r[0] if r else {}).get(c) or 0) > 0 for c in cols}


def feature_catalog(fac) -> list:
    def load():
        cm = _comments(fac)
        cols = [str(r["col_name"]).lower() for r in cm]
        return catalog_of(cm, _has_data(fac, cols), _recommend_codes())
    return _cached(("cat", fac), load)


def _scales(fac) -> dict:
    return {str(r["col_name"]).lower(): (_f(r.get("scale_factor")) or 1.0) for r in _comments(fac)}


def targets() -> list:
    """값 예측 대상(제품 × 설비) [{targetId, facCode, prodCode, prodName, label, batches, measures[{code,name,unit,lo,hi,text}]}]"""
    def load():
        rows = _q(f"""SELECT w.fac_code, w.prod_code, COUNT(*) n, MAX(p.prd_val_001) pname,
                             MAX(p.prd_val_061) g1, MAX(p.prd_val_062) g2, MAX(p.prd_val_063) g3
                      FROM {SCHEMA}.bot_prc_work w LEFT JOIN {SCHEMA}.bot_mst_product p ON p.prod_code = w.prod_code
                      WHERE w.prod_code IS NOT NULL AND w.prod_code <> '' AND w.work_end IS NOT NULL
                      GROUP BY w.fac_code, w.prod_code ORDER BY w.fac_code, w.prod_code""")
        specs = _latest_specs()
        out = []
        for r in rows:
            fac, prod = r["fac_code"], r["prod_code"]
            sp = specs.get((fac, prod)) or {}
            texts = {"SURF": r.get("g1"), "CORE": r.get("g2"), "ECD": r.get("g3")}
            ms = []
            for code, m in MEASURES.items():
                lo, hi = sp.get(m["lo"]), sp.get(m["hi"])
                if sp.get(m["col"]) is None and lo is None and hi is None:
                    continue     # 이 설비는 이 값을 재지 않음(예: 유효경화깊이 없음)
                ms.append({"code": code, "name": m["name"], "unit": m["unit"], "lo": _f(lo), "hi": _f(hi),
                           "text": texts.get(code) or None})
            name = r.get("pname") or ""
            out.append({"targetId": f"{fac}:{prod}", "facCode": fac, "prodCode": prod, "prodName": name,
                        "label": f"{fac} · {prod}" + (f" {name}" if name else ""), "batches": int(r["n"]), "measures": ms})
        return out
    return _cached(("targets",), load)


def _latest_specs() -> dict:
    """(설비, 제품) → 가장 최근 '최종' 검사 행의 값·규격"""
    cols = sorted({m[k] for m in MEASURES.values() for k in ("col", "lo", "hi")})
    rows = _q(f"""SELECT s.fac_code, s.prod_code, {', '.join('s.' + c for c in cols)}
                  FROM {SCHEMA}.bot_prc_spc s
                  JOIN (SELECT fac_code, prod_code, MAX(insp_dt) t FROM {SCHEMA}.bot_prc_spc
                        WHERE insp_type = :k AND use_yn = 'Y' GROUP BY fac_code, prod_code) z
                    ON z.fac_code = s.fac_code AND z.prod_code = s.prod_code AND z.t = s.insp_dt
                  WHERE s.insp_type = :k AND s.use_yn = 'Y'""", {"k": FINAL})
    return {(r["fac_code"], r["prod_code"]): r for r in rows}


def target_info(target_id) -> Optional[dict]:
    return next((t for t in targets() if t["targetId"] == target_id), None)


def spec_of(target_id, measure) -> Optional[dict]:
    t = target_info(target_id)
    return next((m for m in (t or {}).get("measures", []) if m["code"] == measure), None)


def value_range(scope: dict, now: datetime) -> tuple:
    """학습 데이터 범위 → (시작, 끝). 값 예측은 수집기 이력 제한(90일)이 없어 '전체'는 최근 10년."""
    end = now.replace(second=0, microsecond=0)
    wt = (scope or {}).get("train_window_type") or "all"
    start = end - timedelta(days=CHECK_MAX_DAYS)
    if wt == "recent_days" and scope.get("train_window_days"):
        start = end - timedelta(days=int(scope["train_window_days"]))
    elif wt == "since_date" and scope.get("train_since_date"):
        start = datetime.strptime(scope["train_since_date"], "%Y-%m-%d")
    return start, end


def load_batches(target_id, measure, frm: datetime, to: datetime, feats: list) -> dict:
    """끝난 배치 + 최종 경도 + 요약 지표 → classify 결과 + 배치 목록(제외 포함)"""
    fac, prod = parse_target(target_id)
    m = MEASURES.get(measure)
    if not fac or not m:
        raise ValueDataError("대상 제품과 맞힐 값을 확인하세요.")
    rows = _q(f"""SELECT w.work_code, w.lot_no, w.work_strt, w.work_end,
                         (SELECT s.{m['col']} FROM {SCHEMA}.bot_prc_spc s
                           WHERE s.work_code = w.work_code AND s.insp_type = :k AND s.use_yn = 'Y'
                           ORDER BY s.insp_dt DESC LIMIT 1) AS y
                  FROM {SCHEMA}.bot_prc_work w
                  WHERE w.fac_code = :f AND w.prod_code = :p AND w.work_end IS NOT NULL
                    AND w.work_strt IS NOT NULL AND w.work_end > w.work_strt
                    AND w.work_end >= :a AND w.work_end < :b
                  ORDER BY w.work_end""", {"f": fac, "p": prod, "k": FINAL, "a": frm, "b": to})
    batches = [{"workCode": r["work_code"], "lotNo": r.get("lot_no"), "start": r["work_strt"], "end": r["work_end"],
                "y": _f(r.get("y"))} for r in rows]
    cat = {c["code"]: c for c in feature_catalog(fac)}
    need = sorted({c for f in feats if (info := cat.get(f)) for c in (info["col"], info.get("svCol")) if c and COL_RE.match(c)})
    ts, vals = [], []
    if batches and need:
        a, b = min(x["start"] for x in batches), max(x["end"] for x in batches)
        trs = _q(f"""SELECT measured_dt, {', '.join(need)} FROM {SCHEMA}.bot_prc_temp
                     WHERE fac_code = :f AND measured_dt >= :a AND measured_dt <= :b AND use_yn = 'Y'
                     ORDER BY measured_dt""", {"f": fac, "a": a, "b": b})
        ts = [r["measured_dt"].timestamp() for r in trs]
        vals = trs
    sc = _scales(fac)
    for bt in batches:
        s = summarize(bt, ts, vals, feats, cat, sc)
        bt.update(x=s["x"], cover=s["cover"] if need else 1.0, minutes=s["minutes"])
    res = classify(batches, feats)
    res["batches"] = batches
    return res


__all__ = ["MEASURES", "METHODS", "DUR", "FINAL", "EXCLUDE", "ValueDataError", "catalog_of", "summarize", "classify",
           "exclude_text", "parse_target", "feature_catalog", "targets", "target_info", "spec_of", "value_range",
           "load_batches"]
