"""
ai_value_status.py — 값 예측 제품별 모델 현황 (2026-12-29 파트 4 단계 5c, 요청서 3-7)

  한 줄 = 값 예측 대상(설비 × 제품)의 모델 하나. 모델이 없는 제품도 한 줄(`모델 없음`).
    상태   : 모델 없음(모델이 없거나 학습된 버전이 없음) / 학습됨(운영 전) / 사용(운영 중) / 재학습 필요 / 입력 항목 불일치 / 미사용
    학습 시점·학습 기록 수 : 운영 버전(없으면 가장 최근 학습된 버전)의 학습 시각과 학습·검증·시험 배치 수
    최근 예측 오차 : 운영 예측 결과 중 실제값(최종 검사)이 연결된 최근 RECENT_N 건의 평균 |예측 − 실제|
    쌓인 배치 : 끝난 배치 중 최종 검사와 온도 기록(배치 시간의 절반 이상)이 모두 있는 배치 수(맞힐 값·지표와 무관한 개략 수)
  재학습 필요(사용자 결정 12-29: 최근 20건 오차 2배) — 실제값이 연결된 최근 20건 평균 오차 ≥ 학습 때 시험 평균 오차 × 2.
    10건 미만이면 판정하지 않는다. **표시만** 하고 자동 재학습은 하지 않는다.
  ✅ 읽기만 한다(배치·검사·온도 표는 조회만). 사용자 문구에 경로·SQL·주소를 넣지 않는다.
"""
from __future__ import annotations

import json
import time
from typing import Optional

from app.core import ai_value_data as vd

SCHEMA = "ez_bot_mes"
RECENT_N = 20            # 최근 예측 오차를 볼 건수
RECENT_MIN = 10          # 이보다 적으면 재학습 필요를 판정하지 않음
RETRAIN_RATIO = 2.0      # 최근 오차 ≥ 시험 오차 × 이 배수 → 재학습 필요
DEFAULT_MIN_ROWS = 200
CACHE_SEC = 300
STATUS_NAMES = {"NONE": "모델 없음", "TRAINED": "학습됨", "ACTIVE": "사용", "RETRAIN": "재학습 필요",
                "INPUT_MISMATCH": "입력 항목 불일치", "UNUSED": "미사용"}
_cache: dict = {}


# =============================================
# 순수 판정 (시험 대상)
# =============================================
def retrain_needed(recent_mae: Optional[float], n: int, test_mae: Optional[float]) -> bool:
    if recent_mae is None or test_mae is None or n < RECENT_MIN or test_mae <= 0:
        return False
    return recent_mae >= test_mae * RETRAIN_RATIO


def status_of(model: Optional[dict], version: Optional[dict], recent: dict, ready: int) -> tuple:
    """(상태 코드, 비고). model = {status, useYn, minRows}, version = {status, testMae}|None, recent = {mae, n}"""
    min_rows = int((model or {}).get("minRows") or DEFAULT_MIN_ROWS)
    if not model or not version:
        if ready >= min_rows:
            return "NONE", f"학습할 수 있습니다 (쌓인 배치 {ready}건 ≥ 최소 {min_rows}건) — 모델을 등록·학습하세요"
        return "NONE", f"기록이 쌓이는 중 (최소 {min_rows}건, 지금 {ready}건)"
    if model.get("status") == "INPUT_MISMATCH":
        return "INPUT_MISMATCH", "학습 때 쓴 입력 항목을 지금 만들 수 없습니다 — 다시 학습하세요"
    if model.get("useYn") != "Y":
        return "UNUSED", "사용 여부가 미사용입니다"
    if version.get("status") != "ACTIVE":
        return "TRAINED", "운영 적용 전입니다"
    tm, rm, n = version.get("testMae"), recent.get("mae"), int(recent.get("n") or 0)
    if retrain_needed(rm, n, tm):
        return "RETRAIN", f"최근 오차 증가 (시험 {tm:g} → 최근 {rm:g}, 실제값 {n}건 기준)"
    if n < RECENT_MIN:
        return "ACTIVE", f"재학습 필요 여부는 실제값이 {RECENT_MIN}건 쌓이면 판정합니다 (지금 {n}건)"
    return "ACTIVE", ""


# =============================================
# DB
# =============================================
def _q(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def cover_ok(start, end, ts: list) -> bool:
    """배치 시간(분)의 MIN_COVER 이상 1분 기록이 있는지 — ts = 정렬된 측정 시각(epoch 초) (순수)"""
    import bisect
    a, b = start.timestamp(), end.timestamp()
    minutes = (b - a) / 60.0
    n = bisect.bisect_right(ts, b) - bisect.bisect_left(ts, a)
    return n >= vd.MIN_COVER * minutes


def ready_counts() -> dict:
    """(설비, 제품) → {total, labeled, ready}. 온도 기록은 설비별로 측정 시각만 한 번 읽어 배치마다 센다. 5분 캐시"""
    hit = _cache.get("ready")
    if hit and time.monotonic() - hit[1] < CACHE_SEC:
        return hit[0]
    batches = _q(f"""SELECT w.fac_code, w.prod_code, w.work_strt, w.work_end,
                            EXISTS (SELECT 1 FROM {SCHEMA}.bot_prc_spc s WHERE s.work_code = w.work_code
                                      AND s.insp_type = :k AND s.use_yn = 'Y') AS lab
                     FROM {SCHEMA}.bot_prc_work w
                     WHERE w.work_end IS NOT NULL AND w.work_strt IS NOT NULL AND w.work_end > w.work_strt
                       AND w.prod_code IS NOT NULL AND w.prod_code <> ''""", {"k": vd.FINAL})
    ts_by_fac = {}
    for fac in {b["fac_code"] for b in batches}:
        mine = [b for b in batches if b["fac_code"] == fac]
        rows = _q(f"""SELECT measured_dt FROM {SCHEMA}.bot_prc_temp WHERE fac_code = :f AND use_yn = 'Y'
                      AND measured_dt >= :a AND measured_dt <= :b ORDER BY measured_dt""",
                  {"f": fac, "a": min(b["work_strt"] for b in mine), "b": max(b["work_end"] for b in mine)})
        ts_by_fac[fac] = [r["measured_dt"].timestamp() for r in rows]
    out = {}
    for b in batches:
        c = out.setdefault((b["fac_code"], b["prod_code"]), {"total": 0, "labeled": 0, "ready": 0})
        c["total"] += 1
        if b["lab"]:
            c["labeled"] += 1
            if cover_ok(b["work_strt"], b["work_end"], ts_by_fac.get(b["fac_code"]) or []):
                c["ready"] += 1
    _cache["ready"] = (out, time.monotonic())
    return out


def recent_error(model_id: int, measure: str) -> dict:
    """운영 예측 결과 중 실제값이 연결된 최근 RECENT_N 건 → {mae, n}"""
    m = vd.MEASURES.get(measure)
    if not m:
        return {"mae": None, "n": 0}
    try:
        rows = _q(f"""SELECT r.pred_value p,
                             (SELECT s.{m['col']} FROM {SCHEMA}.bot_prc_spc s WHERE s.work_code = r.work_code AND s.insp_type = :k
                                AND s.use_yn = 'Y' ORDER BY s.insp_dt DESC LIMIT 1) y
                      FROM {SCHEMA}.bot_ai_value_result r
                      WHERE r.model_id = :m AND r.pred_value IS NOT NULL
                      ORDER BY r.work_end DESC LIMIT 200""", {"m": model_id, "k": vd.FINAL})
    except Exception:  # noqa: BLE001 — 결과 표를 아직 만들지 않은 DB
        return {"mae": None, "n": 0}
    pairs = [(vd._f(r["p"]), vd._f(r["y"])) for r in rows]
    pairs = [(p, y) for p, y in pairs if p is not None and y is not None][:RECENT_N]
    if not pairs:
        return {"mae": None, "n": 0}
    return {"mae": round(sum(abs(p - y) for p, y in pairs) / len(pairs), 3), "n": len(pairs)}


def _pick_version(mid) -> Optional[dict]:
    """운영 버전, 없으면 가장 최근 학습된 버전(평가 불가 제외)"""
    rows = _q(f"""SELECT version_no, status, created_at, valid_json FROM {SCHEMA}.bot_ai_model_version
                  WHERE model_id = :m AND status <> 'NO_EVAL'
                  ORDER BY (status = 'ACTIVE') DESC, version_no DESC LIMIT 1""", {"m": mid})
    if not rows:
        return None
    r = rows[0]
    try:
        v = json.loads(r.get("valid_json") or "{}") or {}
    except ValueError:
        v = {}
    rows_n = sum(int(v.get(k) or 0) for k in ("trainRows", "validRows", "testRows")) or None
    return {"versionNo": r["version_no"], "status": r["status"], "createdAt": r["created_at"],
            "testMae": vd._f(v.get("mae")), "rows": rows_n}


def product_status() -> dict:
    """제품별 모델 현황 표"""
    from app.core import ai_model_store as store
    targets = vd.targets()
    ready = ready_counts()
    models = _q(f"""SELECT model_id FROM {SCHEMA}.bot_ai_model
                    WHERE del_yn = 'N' AND algo_type = 'BOOSTING' AND pred_kind = 'VALUE' ORDER BY model_id""")
    by_target: dict = {}
    for r in models:
        m = store.get_model(r["model_id"])
        if m:
            by_target.setdefault(m["targetId"], []).append(m)
    items = []
    for t in targets:
        rc = ready.get((t["facCode"], t["prodCode"])) or {"total": 0, "labeled": 0, "ready": 0}
        base = {"targetId": t["targetId"], "facCode": t["facCode"], "prodCode": t["prodCode"], "prodName": t.get("prodName"),
                "batches": rc["total"], "labeled": rc["labeled"], "ready": rc["ready"]}
        ms = by_target.get(t["targetId"]) or []
        if not ms:
            code, note = status_of(None, None, {}, rc["ready"])
            items.append({**base, "modelId": None, "modelName": None, "measureName": None, "status": code,
                          "statusName": STATUS_NAMES[code], "note": note, "trainedAt": None, "trainRows": None,
                          "testMae": None, "recentMae": None, "recentN": 0, "unit": None})
            continue
        for m in ms:
            measure = (m.get("value") or {}).get("measure")
            mi = vd.MEASURES.get(measure) or {}
            ver = _pick_version(m["modelId"])
            rec = recent_error(m["modelId"], measure) if ver else {"mae": None, "n": 0}
            info = {"status": m["status"], "useYn": m["useYn"],
                    "minRows": (m.get("trainScope") or {}).get("min_train_rows")}
            code, note = status_of(info, ver, rec, rc["ready"])
            items.append({**base, "modelId": m["modelId"], "modelName": m["modelName"], "measureName": mi.get("name"),
                          "unit": mi.get("unit"), "status": code, "statusName": STATUS_NAMES[code], "note": note,
                          "versionNo": (ver or {}).get("versionNo"),
                          "trainedAt": store._fmt_dt((ver or {}).get("createdAt")), "trainRows": (ver or {}).get("rows"),
                          "testMae": (ver or {}).get("testMae"), "recentMae": rec["mae"], "recentN": rec["n"]})
    return {"items": items, "rule": {"recentN": RECENT_N, "recentMin": RECENT_MIN, "ratio": RETRAIN_RATIO,
                                     "minCover": vd.MIN_COVER}}


__all__ = ["retrain_needed", "status_of", "cover_ok", "product_status", "ready_counts", "recent_error", "STATUS_NAMES"]
