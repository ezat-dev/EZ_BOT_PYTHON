"""
ai_feature_def.py — 추론모델 지표 정의 관리 (2026-12-29 후속 F4, 사용자 승인 "추천대로")

  추론모델관리 > 지표 정의 화면이 쓴다(자바 BotAdmAiModelController → /api/ai-models/feature-defs).
  · 고칠 수 있는 칸: 이름(feature_name), 설명(description), 추천 여부(recommend_yn), 순서(sort_no)
  · 읽기 전용: 코드, 수집 여부, 출처(source_type), 집계 방식·구간, 감쇠 — 계산 코드와 묶여 있어 화면에서 바꾸지 않는다.
  · 바뀐 칸마다 bot_ai_feature_audit 에 한 줄(추가만). 표가 없는 DB 는 저장을 거부한다(SQL 파일 안내).
  ⚠️ 이전 결정(추천은 담당자가 SQL 로) → 화면에서 고치게 바뀜(12-29 사용자 승인). 오류 문구에 SQL·경로를 넣지 않는다.
"""
from __future__ import annotations

import logging
from typing import Optional

from app.core import ai_model_store as store

log = logging.getLogger("ai_models")

EDITABLE = {"name": "feature_name", "description": "description", "recommendYn": "recommend_yn", "sortNo": "sort_no"}
KIND_OF = {"BATCH": "VALUE"}          # 배치 요약 지표 = 값 예측, 나머지(WORD/ALARM/BIT) = 문제 발생 예측
KIND_NAMES = {"EVENT": "문제 발생 예측", "VALUE": "값 예측"}
SOURCE_NAMES = {"WORD": "수집기 값", "ALARM": "알람 기록", "BIT": "수집기 신호", "BATCH": "배치 요약"}
MAX_ITEMS = 500


def _kind(source_type) -> str:
    return KIND_OF.get(source_type or "", "EVENT")


def _row_view(r: dict) -> dict:
    k = _kind(r.get("source_type"))
    win, meth = r.get("agg_window"), r.get("agg_method")
    return {"code": r["feature_code"], "name": r["feature_name"], "description": r.get("description") or "",
            "recommendYn": "Y" if r.get("recommend_yn") == "Y" else "N", "sortNo": int(r.get("sort_no") or 0),
            "collected": r.get("collected_yn") == "Y", "sourceType": r.get("source_type"),
            "sourceName": SOURCE_NAMES.get(r.get("source_type"), r.get("source_type") or "-"),
            "kind": k, "kindName": KIND_NAMES[k],
            "aggText": " · ".join(x for x in (store.AGG_WINDOW_NAMES.get(win, win) if win else None,
                                              store.AGG_METHOD_NAMES.get(meth, meth) if meth else None) if x) or "-"}


def _rows() -> list:
    return store._q("""SELECT feature_code, feature_name, description, collected_yn, recommend_yn, sort_no,
                              source_type, agg_method, agg_window
                       FROM ez_bot_mes.bot_ai_feature_master ORDER BY sort_no, feature_code""")


def audits(limit: int = 100) -> list:
    try:
        rows = store._q("""SELECT feature_code, field_name, before_value, after_value, changed_by, changed_at
                           FROM ez_bot_mes.bot_ai_feature_audit ORDER BY changed_at DESC, audit_id DESC LIMIT :n""",
                        {"n": int(limit)})
    except Exception:  # noqa: BLE001 — 이력 표를 아직 만들지 않은 DB
        return []
    names = {v: k for k, v in EDITABLE.items()}
    return [{"code": r["feature_code"], "field": names.get(r["field_name"], r["field_name"]),
             "before": r.get("before_value"), "after": r.get("after_value"), "changedBy": r.get("changed_by"),
             "changedAt": store._fmt_dt(r.get("changed_at"))} for r in rows]


def list_defs() -> dict:
    return {"items": [_row_view(r) for r in _rows()], "audits": audits(), "kinds": KIND_NAMES}


def clean_items(raw, current: dict) -> tuple:
    """화면에서 보낸 행 → ([{code, 바뀐 칸 {db칸: (전, 후)}}], 오류 {code.칸: 문구}). current = {code: 화면용 행}"""
    errors, out = {}, []
    if not isinstance(raw, list) or not raw:
        return [], {"items": "저장할 지표가 없습니다."}
    if len(raw) > MAX_ITEMS:
        return [], {"items": f"한 번에 {MAX_ITEMS}개까지 저장합니다."}
    seen = set()
    for it in raw:
        if not isinstance(it, dict):
            continue
        code = str(it.get("code") or "").strip().upper()
        if code not in current:
            errors[f"{code or '?'}.code"] = "없는 지표입니다."
            continue
        if code in seen:
            continue
        seen.add(code)
        cur = current[code]
        new = {}
        name = str(it.get("name") if it.get("name") is not None else cur["name"]).strip()
        if not name:
            errors[f"{code}.name"] = "이름을 입력하십시오."
        elif len(name) > 100:
            errors[f"{code}.name"] = "이름은 100자 이하로 입력하십시오."
        new["name"] = name
        desc = str(it.get("description") if it.get("description") is not None else cur["description"]).strip()
        if len(desc) > 300:
            errors[f"{code}.description"] = "설명은 300자 이하로 입력하십시오."
        new["description"] = desc
        rec = str(it.get("recommendYn") or cur["recommendYn"]).upper()
        if rec not in ("Y", "N"):
            errors[f"{code}.recommendYn"] = "추천 여부가 올바르지 않습니다."
        new["recommendYn"] = rec
        so = store._to_int(it.get("sortNo") if it.get("sortNo") not in (None, "") else cur["sortNo"])
        if so is None or so < 0 or so > 9999:
            errors[f"{code}.sortNo"] = "순서는 0~9999 사이의 정수로 입력하십시오."
        new["sortNo"] = so
        diff = {EDITABLE[k]: (cur[k], v) for k, v in new.items() if v != cur[k]}
        if diff:
            out.append({"code": code, "diff": diff})
    return out, errors


def save(raw, user: Optional[str]) -> dict:
    current = {r["code"]: r for r in (_row_view(x) for x in _rows())}
    changes, errors = clean_items(raw, current)
    if errors:
        raise store.AiModelError(400, "validation", "입력값을 확인하십시오.", errors)
    if not changes:
        return {"changed": 0, "fields": 0}
    try:
        store._q("SELECT 1 FROM ez_bot_mes.bot_ai_feature_audit LIMIT 1")
    except Exception:  # noqa: BLE001
        raise store.AiModelError(409, "no_table", "변경 이력 표가 없어 저장하지 않았습니다. 담당자에게 지표 정의 SQL 적용을 요청하십시오.") from None
    n = 0
    with store._tx() as conn:
        for c in changes:
            sets = ", ".join(f"{col} = :{col}" for col in c["diff"])
            store._exec(conn, f"UPDATE ez_bot_mes.bot_ai_feature_master SET {sets} WHERE feature_code = :code",
                        {**{col: v[1] for col, v in c["diff"].items()}, "code": c["code"]})
            for col, (before, after) in c["diff"].items():
                store._exec(conn, """INSERT INTO ez_bot_mes.bot_ai_feature_audit
                                       (feature_code, field_name, before_value, after_value, changed_by, changed_at)
                                     VALUES (:c, :f, :b, :a, :u, NOW())""",
                            {"c": c["code"], "f": col, "b": None if before is None else str(before)[:300],
                             "a": None if after is None else str(after)[:300], "u": user})
                n += 1
    log.info("지표 정의 저장 %s개 지표 · %s칸 by=%s", len(changes), n, user)
    return {"changed": len(changes), "fields": n}


__all__ = ["list_defs", "save", "clean_items", "audits", "EDITABLE"]
