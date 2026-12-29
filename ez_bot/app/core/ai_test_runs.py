"""
ai_test_runs.py — 부스팅 [테스트 실행] 이력 (2026-12-29 후속 F1, 사용자 승인 "추천대로")

  테스트 실행 결과를 bot_ai_model_test_run 에 1행씩 추가하고, 대상+예측 종류별 최근 KEEP 건만 남긴다(이 표만 지움).
  저장 전 등록 창의 테스트도 남도록 모델이 아니라 대상 기준. 화면은 이력 목록에서 하나를 불러오거나 둘을 골라 비교한다.
  ⚠️ 모델·버전·결과·알림 표에는 쓰지 않는다(6단계 B 원칙 유지 — 이 새 표만 예외, 12-29 사용자 승인).
  ⚠️ 저장에 실패해도 테스트 결과는 그대로 돌려준다(서버 로그만).
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from app.core import ai_model_store as store

log = logging.getLogger("ai_models")
KEEP = 30
SETTING_KEYS = ("features", "horizonDays", "stateCond", "eventTypes", "trainScope", "params", "value", "modelName")


def settings_of(m: dict) -> dict:
    return {k: m.get(k) for k in SETTING_KEYS if k in m}


def save_run(m: dict, view: dict, user: Optional[str], model_id=None) -> Optional[int]:
    """테스트 결과 1건 저장 → run_id. 실패하면 None(로그만)."""
    try:
        with store._tx() as conn:
            res = store._exec(conn, """INSERT INTO ez_bot_mes.bot_ai_model_test_run
                    (target_id, pred_kind, model_id, trained_yn, settings_json, result_json, eval_note, elapsed_ms, created_by, created_at)
                    VALUES (:t, :k, :mid, :tr, :s, :r, :n, :ms, :u, NOW())""",
                                  {"t": m["targetId"], "k": view["kind"], "mid": store._to_int(model_id),
                                   "tr": "Y" if view.get("trained") else "N",
                                   "s": json.dumps(settings_of(m), ensure_ascii=False, default=str),
                                   "r": json.dumps(view, ensure_ascii=False, default=str),
                                   "n": (view.get("evalNote") or view.get("reason") or "")[:500],
                                   "ms": view.get("elapsedMs"), "u": user})
            rid = res.lastrowid
            # 대상+종류별 최근 KEEP 건만(이 표만 지움)
            store._exec(conn, """DELETE FROM ez_bot_mes.bot_ai_model_test_run
                                 WHERE target_id = :t AND pred_kind = :k AND run_id NOT IN (
                                   SELECT run_id FROM (SELECT run_id FROM ez_bot_mes.bot_ai_model_test_run
                                                       WHERE target_id = :t AND pred_kind = :k
                                                       ORDER BY created_at DESC, run_id DESC LIMIT :keep) x)""",
                        {"t": m["targetId"], "k": view["kind"], "keep": KEEP})
        return rid
    except Exception:  # noqa: BLE001
        log.exception("테스트 실행 이력 저장 실패 target=%s", m.get("targetId"))
        return None


def _summary(r: dict) -> dict:
    try:
        s = json.loads(r.get("settings_json") or "{}") or {}
    except ValueError:
        s = {}
    return {"runId": r["run_id"], "createdAt": store._fmt_dt(r.get("created_at")), "createdBy": r.get("created_by"),
            "trained": r.get("trained_yn") == "Y", "evalNote": r.get("eval_note"), "elapsedMs": r.get("elapsed_ms"),
            "modelId": r.get("model_id"), "features": s.get("features") or [], "horizonDays": s.get("horizonDays"),
            "measure": (s.get("value") or {}).get("measure") if isinstance(s.get("value"), dict) else None}


def list_runs(target_id: str, pred_kind: str) -> dict:
    if not target_id:
        return {"items": [], "keep": KEEP}
    try:
        rows = store._q("""SELECT run_id, model_id, trained_yn, settings_json, eval_note, elapsed_ms, created_by, created_at
                           FROM ez_bot_mes.bot_ai_model_test_run WHERE target_id = :t AND pred_kind = :k
                           ORDER BY created_at DESC, run_id DESC LIMIT :keep""",
                        {"t": str(target_id), "k": str(pred_kind or "EVENT").upper(), "keep": KEEP})
    except Exception:  # noqa: BLE001 — 표를 아직 만들지 않은 DB
        return {"items": [], "keep": KEEP, "noTable": True}
    return {"items": [_summary(r) for r in rows], "keep": KEEP}


def get_run(run_id) -> dict:
    rid = store._to_int(run_id)
    rows = store._q("SELECT * FROM ez_bot_mes.bot_ai_model_test_run WHERE run_id = :id", {"id": rid}) if rid else []
    if not rows:
        raise store.AiModelError(404, "not_found", "테스트 이력을 찾을 수 없습니다.")
    r = rows[0]
    try:
        view = json.loads(r.get("result_json") or "{}") or {}
    except ValueError:
        view = {}
    view.update({"runId": r["run_id"], "runAt": store._fmt_dt(r.get("created_at")), "runBy": r.get("created_by")})
    view.setdefault("settings", _summary(r))
    return view


__all__ = ["save_run", "list_runs", "get_run", "settings_of", "KEEP"]
