"""
ai_model_store.py — 추론모델관리: 모델 정의 저장·검증·변경 이력 (2026-12-21 사용자 요청)
  요청서: ez_bot/fererence/claude-code-prompt-ai-model-admin.md (4·5·6번)
  관리 화면(격리/랜덤/부스팅 각 화면) → 자바 BotAdmAiModelController(로그인·권한) → Python app/api/ai_models.py → 여기

  · 알고리즘: ISOLATION(격리, Isolation Forest) / RANDOM(랜덤, Random Forest) / BOOSTING(부스팅, Gradient Boosting)
  · 대상: 수집기 설비 파라미터(temp_point)의 온도 존 — target_id = "설비코드:존코드" (예 MESH-01:Q1)
  · 서버 검증(요청서 6번 1~11)은 전부 여기 validate() — 화면 검증과 별도로 반드시 거친다.
  · v2(2026-12-22): 학습 데이터 범위(영역 D-2, trainScope) — params_json 에 같은 이름 키로 저장, 이번에는 저장·검증까지.
  · 상태: 신규 DEFINED. 사건 정의·예측 기간(B)·지표(C)·설정값(D)·학습 데이터 범위(D-2)를 바꾸면 RETRAIN_NEEDED.
          알림 기준(E)·사용 여부·설명·비교 상태만 바꾸면 상태 그대로(즉시 적용).
  · 삭제는 소프트 삭제(del_yn='Y', del_token=model_id — 삭제한 이름을 다시 쓸 수 있게). 운영 버전(ACTIVE)이 있으면 거부.
  · 모든 쓰기는 bot_ai_model_audit 에 남긴다.
⚠️ 설비 제어와 무관 — PLC 에 쓰지 않는다. SQL 은 모두 파라미터 바인딩.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Optional

ALGOS = {"ISOLATION": "격리", "RANDOM": "랜덤", "BOOSTING": "부스팅"}
STATES = {"HOLD": "유지", "RISE": "승온", "FALL": "강온"}
STATUS = {"DEFINED": "정의만 됨", "TRAINED": "학습됨", "ACTIVE": "운영 중", "RETRAIN_NEEDED": "재학습 필요",
          "INPUT_MISMATCH": "입력 항목 불일치"}   # 12-28 4단계 C-4: 저장된 입력 항목을 지금 만들 수 없음(예측 안 함)
VERSION_STATUS = {"TRAINED": "학습됨", "ACTIVE": "운영 중", "ARCHIVED": "보관", "NO_EVAL": "평가 불가"}
LEVELS = (("OBSERVE", "주의"), ("CAUTION", "경고"), ("WARNING", "심각"))
# 12-28 후속 3(운영 예측) — 부스팅 알림 시작·해제 횟수(1시간 예측 단위). params_json 에 아래 키로 함께 저장(추가만).
ALERT_DEFAULTS = {"persist": 2, "release": 3}
ALERT_KEYS = {"persist": "alertPersist", "release": "alertRelease"}
ALERT_RANGE = (1, 24)
# 12-29 후속 F3 — [자동 추천 선택]에만 쓰는 항상 포함·항상 제외 지표(부스팅만). params_json 에 아래 키로 함께 저장(추가만).
#   학습 결과에는 영향이 없으므로 바꿔도 재학습 필요가 되지 않는다.
AUTO_PICK_KEYS = {"include": "autoInclude", "exclude": "autoExclude"}
EVENT_TYPES = (
    # (코드, 이름, 지금 기록이 있는지) — 비가동 기록은 아직 없어 고를 수 없다(2026-12-21)
    ("PLC_ALARM", "PLC 알람", True),
    ("DOWNTIME_CONFIRMED", "비가동 확정 고장", False),
    ("DOWNTIME_OTHER", "비가동 기타(미확정)", False),
)
INT_MIN, INT_MAX = -2147483648, 2147483647
# 예측 종류(2026-12-28, 통합 요청서 A) — 구현은 ai_pred_kinds. 컬럼 bot_ai_model.pred_kind(기본 EVENT = 문제 발생 예측).
#   신규 등록 때만 고르고 저장 뒤에는 바꿀 수 없다. 값 예측(VALUE)은 '준비 중'이라 고를 수 없다.

# 알고리즘별 설정값 — (코드명, 화면 이름, 종류, 초기값, 최소, 최대, 한 줄 설명[, 고를 수 있는 값])
#   "나무" 대신 "단계"라고 쓴다(요청서 0번, 12-21 사용자: 질문표→단계).
PARAMS = {
    "ISOLATION": [
        ("n_estimators", "단계 개수", "int", 100, 10, 1000, "무작위 판정 단계를 몇 개 만들지. 많을수록 점수가 안정되지만 느려집니다."),
        ("max_samples", "표본 수", "int", 256, 16, 10000, "단계 하나를 만들 때 뽑아 쓰는 기록 수. 기록이 이보다 적으면 있는 만큼 씁니다."),
        ("random_state", "난수 고정값", "int", 1, INT_MIN, INT_MAX, "같은 값이면 다시 돌려도 같은 결과가 나옵니다."),
    ],
    "RANDOM": [
        ("n_estimators", "단계 개수", "int", 300, 10, 2000, "판정 단계를 몇 개 만들어 다수결로 정할지. 많을수록 안정적입니다."),
        ("max_depth", "최대 깊이", "int_or_none", None, 1, 50, "단계 하나가 차례로 묻는 예/아니오 질문의 최대 수. 비우면 제한 없음."),
        ("min_samples_leaf", "말단 최소 기록 수", "int", 5, 1, 100, "마지막 칸에 남아야 하는 최소 기록 수. 클수록 과하게 외우지 않습니다."),
        ("class_weight", "사건 가중치", "choice", "balanced", None, None, "사건이 드물 때 사건 기록에 더 무게를 줍니다(balanced).",
         ("balanced", "none")),
        ("random_state", "난수 고정값", "int", 1, INT_MIN, INT_MAX, "같은 값이면 다시 돌려도 같은 결과가 나옵니다."),
    ],
    "BOOSTING": [
        ("learning_rate", "학습률", "float", 0.05, 0.001, 1.0, "작을수록 천천히, 안정적으로 학습합니다."),
        ("max_iter", "최대 반복 횟수", "int", 1000, 10, 5000, "오차를 줄이는 단계를 최대 몇 번 반복할지."),
        ("max_depth", "최대 깊이", "int", 3, 1, 10, "한 단계에서 쓰는 판정 규칙의 최대 질문 단계. 작을수록 단순합니다."),
        ("early_stopping", "조기 종료", "bool", True, None, None, "검증 기록에서 더 나아지지 않으면 반복을 멈춥니다."),
        ("n_iter_no_change", "개선 없음 허용 횟수", "int", 20, 1, 200, "조기 종료 시 몇 번 연속으로 나아지지 않으면 멈출지."),
        ("random_state", "난수 고정값", "int", 1, INT_MIN, INT_MAX, "같은 값이면 다시 돌려도 같은 결과가 나옵니다."),
    ],
}


# 학습 데이터 범위(영역 D-2, 요청서 v2) — 알고리즘 설정값이 아니라 "학습에 쓸 기록을 고르는 규칙".
#   params_json 에 같은 이름 키로 함께 저장한다. 이번에는 저장·검증까지(실제로 자르고 가중하는 건 학습 실행 2차).
#   (코드명, 화면 이름, 종류, 초기값, 최소, 최대, 한 줄 설명, 격리에도 있는지[, 고를 수 있는 값])
WINDOW_TYPES = (("all", "전체"), ("recent_days", "최근 N일"), ("since_date", "기준일 이후"))
SCOPE = [
    ("train_window_type", "학습 기간 방식", "choice", "all", None, None,
     "학습에 쓸 기록의 기간을 고르는 방법입니다.", True, tuple(c for c, _ in WINDOW_TYPES)),
    ("train_window_days", "최근 일수", "int", None, 7, 3650,
     "방식이 '최근 N일'일 때 최근 며칠 기록만 씁니다.", True),
    ("train_since_date", "기준일", "date", None, None, None,
     "방식이 '기준일 이후'일 때 이 날짜 이후 기록만 씁니다. 정비·부품 교체·공정 변경 시점 등.", True),
    ("min_train_rows", "최소 학습 건수", "int", 200, 1, 1000000,
     "학습 기록이 이보다 적으면 학습하지 않고 사유를 보여 줍니다.", True),
    ("min_events", "최소 사건 수", "int", 5, 1, 100000,
     "서로 다른 사건(알람) 건수가 이보다 적으면 학습하지 않습니다.", False),
    ("recency_weight", "최근 기록 가중", "bool", False, None, None,
     "최근 기록에 더 큰 무게를 줍니다.", False),
    ("recency_half_life_days", "가중 반감기(일)", "int", 30, 1, 3650,
     "가중을 쓸 때, 며칠 지나면 무게가 절반이 되는지.", False),
    ("out_of_range_flag", "학습 범위 밖 표시", "bool", True, None, None,
     "운영 예측 때 학습한 범위를 벗어난 조건이면 '참고용'으로 표시합니다(표시는 2차).", False),
]
SCOPE_KEYS = {s[0] for s in SCOPE}


class AiModelError(Exception):
    def __init__(self, status: int, kind: str, message: str, fields: Optional[dict] = None):
        super().__init__(message)
        self.status, self.kind, self.message, self.fields = status, kind, message, fields or {}


# =============================================
# 기본값·범위 (화면이 이 값을 쓴다)
# =============================================
def param_spec(algo: str) -> list:
    out = []
    for p in PARAMS.get(algo, []):
        code, label, kind, default, lo, hi, help_ = p[:7]
        item = {"code": code, "label": label, "type": kind, "default": default, "min": lo, "max": hi, "help": help_}
        if kind == "choice":
            item["choices"] = list(p[7])
        if code == "random_state":
            item["min"] = item["max"] = None       # 정수면 무엇이든
        out.append(item)
    return out


def scope_items(algo: str) -> list:
    return [s for s in SCOPE if s[7] or algo != "ISOLATION"]


def scope_spec(algo: str) -> list:
    out = []
    for s in scope_items(algo):
        code, label, kind, default, lo, hi, help_ = s[:7]
        item = {"code": code, "label": label, "type": kind, "default": default, "min": lo, "max": hi, "help": help_}
        if kind == "choice":
            item["choices"] = [{"code": c, "name": n} for c, n in WINDOW_TYPES]
        out.append(item)
    return out


def scope_defaults(algo: str) -> dict:
    return {s[0]: s[3] for s in scope_items(algo)}


def split_params(algo: str, stored: dict) -> tuple:
    """params_json → (알고리즘 설정값, 학습 데이터 범위). 범위 키가 없던 예전 모델은 초기값으로 채운다."""
    stored = stored if isinstance(stored, dict) else {}
    allowed = {s[0] for s in scope_items(algo)}
    scope, _err = clean_scope(algo, {k: v for k, v in stored.items() if k in allowed})   # 저장 때와 같은 모양으로
    return {k: v for k, v in stored.items()
            if k not in SCOPE_KEYS and k not in ALERT_KEYS.values() and k not in AUTO_PICK_KEYS.values() and k != "value"}, scope


def auto_pick_of(stored: dict) -> dict:
    """params_json → 자동 추천 고정 {include: [...], exclude: [...]} (없으면 빈 목록)"""
    stored = stored if isinstance(stored, dict) else {}
    return {k: [str(c) for c in stored.get(key) or [] if str(c).strip()] if isinstance(stored.get(key), list) else []
            for k, key in AUTO_PICK_KEYS.items()}


def clean_auto_pick(raw, known) -> tuple:
    """항상 포함·항상 제외 검증 → ({include, exclude}, 오류 {"autoPick": 문구}). known = 고를 수 있는 지표 코드 모음."""
    raw = raw if isinstance(raw, dict) else {}
    out, errors = {}, {}
    for k in AUTO_PICK_KEYS:
        v = raw.get(k)
        codes = [str(x).strip().upper() for x in (v if isinstance(v, list) else []) if str(x).strip()]
        out[k] = list(dict.fromkeys(codes))
    bad = [c for c in out["include"] + out["exclude"] if c not in known]
    both = set(out["include"]) & set(out["exclude"])
    if bad:
        errors["autoPick"] = f"없는 지표입니다: {', '.join(bad[:5])}"
    elif both:
        errors["autoPick"] = "같은 지표를 항상 포함과 항상 제외에 함께 둘 수 없습니다."
    elif len(out["include"]) > 60 or len(out["exclude"]) > 60:
        errors["autoPick"] = "항상 포함·항상 제외는 각각 60개 이하로 고르세요."
    return out, errors


def alert_of(stored: dict) -> dict:
    """params_json → 알림 시작·해제 횟수(없으면 기본 2/3)"""
    stored = stored if isinstance(stored, dict) else {}
    out = {}
    for k, key in ALERT_KEYS.items():
        v = _to_int(stored.get(key))
        out[k] = v if v is not None and ALERT_RANGE[0] <= v <= ALERT_RANGE[1] else ALERT_DEFAULTS[k]
    return out


def clean_alert(raw) -> tuple:
    """알림 시작·해제 횟수 검증 → (값, 오류 {"alert.persist": 문구}). 비우면 기본값."""
    raw = raw if isinstance(raw, dict) else {}
    out, errors = {}, {}
    names = {"persist": "알림 시작", "release": "알림 해제"}
    lo, hi = ALERT_RANGE
    for k in ("persist", "release"):
        v = raw.get(k)
        if v is None or str(v).strip() == "":
            out[k] = ALERT_DEFAULTS[k]
            continue
        n = _to_int(v)
        if n is None or not (lo <= n <= hi) or str(v).strip() not in (str(n), f"{n}.0"):
            errors[f"alert.{k}"] = f"{names[k]}은(는) {lo}~{hi} 사이의 정수(시간)여야 합니다."
            out[k] = ALERT_DEFAULTS[k]
        else:
            out[k] = n
    return out, errors


def defaults(algo: str) -> dict:
    algo = str(algo or "").upper()
    if algo not in ALGOS:
        raise AiModelError(400, "bad_request", "알고리즘은 ISOLATION / RANDOM / BOOSTING 중 하나여야 합니다.")
    return {
        "algo": algo, "algoName": ALGOS[algo],
        "predKinds": _kinds().spec(), "predKindDefault": _kinds().DEFAULT_KIND,
        "params": param_spec(algo),
        "trainScope": scope_spec(algo),
        "needsEvents": algo != "ISOLATION",
        "alertDefaults": dict(ALERT_DEFAULTS) if algo == "BOOSTING" else None,
        "thresholdColumn": "score" if algo == "ISOLATION" else "prob",
        "thresholdExample": [0.55, 0.59, 0.63] if algo == "ISOLATION" else [10, 25, 50],
        "horizonDefault": 7, "horizonMin": 1, "horizonMax": 30,
        "eventTypes": [{"code": c, "name": n, "available": a} for c, n, a in EVENT_TYPES],
        "states": [{"code": k, "name": v} for k, v in STATES.items()],
        "levels": [{"code": k, "name": v} for k, v in LEVELS],
        # 값 예측(12-29 파트 4) — 맞힐 값, 여유선 예시(경도 단위, 규격 경계에서 안쪽으로)
        "valueMeasures": [{"code": c, "name": m["name"], "unit": m["unit"]} for c, m in _value_measures().items()],
        "marginExample": [1.0, 0.5, 0],
    }


# =============================================
# 검증 (순수 함수 — 테스트는 이 함수로)
# =============================================
def _to_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else None


def _to_float(v):
    if isinstance(v, bool) or v is None or str(v).strip() == "":
        return None
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def clean_params(algo: str, raw) -> tuple:
    """→ (값 dict, 오류 {"params.코드": 문구}). 허용된 키 외의 값은 무시하지 않고 거부한다(요청서 6번 6)."""
    errors, out = {}, {}
    raw = raw if isinstance(raw, dict) else {}
    specs = {p[0]: p for p in PARAMS[algo]}
    for k in raw:
        if k not in specs:
            errors[f"params.{k}"] = f"이 알고리즘에 없는 설정값입니다: {k}"
    for code, p in specs.items():
        label, kind, default, lo, hi = p[1], p[2], p[3], p[4], p[5]
        v = raw.get(code, default)
        key = f"params.{code}"
        if kind in ("int", "int_or_none"):
            if kind == "int_or_none" and (v is None or str(v).strip() == ""):
                out[code] = None
                continue
            n = _to_int(v)
            if n is None:
                errors[key] = f"{label}은(는) 정수로 입력하세요."
            elif not (lo <= n <= hi):
                errors[key] = f"{label}은(는) {lo}~{hi} 사이여야 합니다." if code != "random_state" else f"{label}이(가) 너무 큽니다."
            else:
                out[code] = n
        elif kind == "float":
            f = _to_float(v)
            if f is None:
                errors[key] = f"{label}은(는) 숫자로 입력하세요."
            elif not (lo <= f <= hi):
                errors[key] = f"{label}은(는) {lo}~{hi} 사이여야 합니다."
            else:
                out[code] = f
        elif kind == "bool":
            if isinstance(v, bool):
                out[code] = v
            elif str(v).upper() in ("Y", "TRUE", "1"):
                out[code] = True
            elif str(v).upper() in ("N", "FALSE", "0"):
                out[code] = False
            else:
                errors[key] = f"{label}은(는) 사용/미사용 중 하나여야 합니다."
        elif kind == "choice":
            if str(v) not in p[7]:
                errors[key] = f"{label}은(는) {' / '.join(p[7])} 중 하나여야 합니다."
            else:
                out[code] = str(v)
    return out, errors


def _blank(v) -> bool:
    return v is None or str(v).strip() == ""


def _to_bool(v):
    if isinstance(v, bool):
        return v
    s = str(v).strip().upper()
    return True if s in ("Y", "TRUE", "1") else (False if s in ("N", "FALSE", "0") else None)


def clean_scope(algo: str, raw, today=None) -> tuple:
    """학습 데이터 범위 → (값 dict, 오류 {"trainScope.코드": 문구}) (요청서 v2 6번 11)
       · 방식과 맞는 값만 받는다: 최근 일수는 '최근 N일', 기준일은 '기준일 이후'일 때만(그 외에 보내면 거부)
       · 반감기는 가중 '사용'일 때만. 격리 모델은 최소 사건 수·가중·반감기·범위 밖 표시를 받지 않는다."""
    from datetime import date
    errors = {}
    raw = raw if isinstance(raw, dict) else {}
    allowed = {s[0] for s in scope_items(algo)}
    for k, v in raw.items():
        if k in allowed:
            continue
        if k in SCOPE_KEYS:
            if not _blank(v):
                errors[f"trainScope.{k}"] = "격리 모델에는 없는 항목입니다."
        else:
            errors[f"trainScope.{k}"] = f"학습 데이터 범위에 없는 항목입니다: {k}"
    out = {}
    # 학습 기간 방식과 그에 딸린 값
    wt = raw.get("train_window_type")
    wt = "all" if _blank(wt) else str(wt).strip().lower()
    if wt not in dict(WINDOW_TYPES):
        errors["trainScope.train_window_type"] = "학습 기간 방식은 전체 / 최근 N일 / 기준일 이후 중 하나여야 합니다."
    out["train_window_type"] = wt
    days, since = raw.get("train_window_days"), raw.get("train_since_date")
    out["train_window_days"] = out["train_since_date"] = None
    if wt == "recent_days":
        n = _to_int(days) if not _blank(days) else None
        if _blank(days):
            errors["trainScope.train_window_days"] = "최근 일수를 입력하세요."
        elif n is None or not (7 <= n <= 3650):
            errors["trainScope.train_window_days"] = "최근 일수는 7~3650 사이의 정수여야 합니다."
        else:
            out["train_window_days"] = n
    elif not _blank(days):
        errors["trainScope.train_window_days"] = "최근 일수는 방식이 '최근 N일'일 때만 입력합니다."
    if wt == "since_date":
        if _blank(since):
            errors["trainScope.train_since_date"] = "기준일을 입력하세요."
        else:
            try:
                d = datetime.strptime(str(since).strip()[:10], "%Y-%m-%d").date()
            except ValueError:
                d = None
            if d is None:
                errors["trainScope.train_since_date"] = "기준일은 2026-12-01 형식으로 입력하세요."
            elif d > (today or date.today()):
                errors["trainScope.train_since_date"] = "기준일은 미래 날짜일 수 없습니다."
            else:
                out["train_since_date"] = d.strftime("%Y-%m-%d")
    elif not _blank(since):
        errors["trainScope.train_since_date"] = "기준일은 방식이 '기준일 이후'일 때만 입력합니다."
    # 최소 건수
    specs = {s[0]: s for s in SCOPE}
    for code in ("min_train_rows",) + (() if algo == "ISOLATION" else ("min_events",)):
        _c, label, _k, default, lo, hi = specs[code][:6]
        v = raw.get(code)
        n = default if _blank(v) else _to_int(v)
        if n is None or not (lo <= n <= hi):
            errors[f"trainScope.{code}"] = f"{label}은(는) {lo}~{hi} 사이의 정수여야 합니다."
        else:
            out[code] = n
    if algo == "ISOLATION":
        return out, errors
    # 최근 기록 가중·반감기·범위 밖 표시 (랜덤·부스팅)
    for code in ("recency_weight", "out_of_range_flag"):
        v = raw.get(code)
        b = specs[code][3] if _blank(v) else _to_bool(v)
        if b is None:
            errors[f"trainScope.{code}"] = f"{specs[code][1]}은(는) 사용 / 미사용 중 하나여야 합니다."
        out[code] = bool(b)
    hl = raw.get("recency_half_life_days")
    out["recency_half_life_days"] = None
    if out["recency_weight"]:
        n = None if _blank(hl) else _to_int(hl)
        if _blank(hl):
            errors["trainScope.recency_half_life_days"] = "가중 반감기를 입력하세요."
        elif n is None or not (1 <= n <= 3650):
            errors["trainScope.recency_half_life_days"] = "가중 반감기는 1~3650 사이의 정수여야 합니다."
        else:
            out["recency_half_life_days"] = n
    elif not _blank(hl):
        errors["trainScope.recency_half_life_days"] = "가중 반감기는 최근 기록 가중이 '사용'일 때만 입력합니다."
    return out, errors


def clean_thresholds(algo: str, raw) -> tuple:
    """→ ([{level, score, prob}], 오류). 그 알고리즘의 기준 칸에만 값, 주의 < 경고 < 심각(입력한 것끼리)."""
    errors, rows = {}, []
    col = "score" if algo == "ISOLATION" else "prob"
    other = "prob" if col == "score" else "score"
    lo, hi = (0.0, 1.0) if col == "score" else (0.0, 100.0)
    by_level = {}
    for r in raw if isinstance(raw, list) else []:
        if isinstance(r, dict) and r.get("level") in dict(LEVELS):
            by_level[r["level"]] = r
    for k in (raw or {}) if isinstance(raw, dict) else {}:
        if k in dict(LEVELS):
            by_level[k] = raw[k] if isinstance(raw[k], dict) else {col: raw[k]}
    prev = None
    for level, name in LEVELS:
        r = by_level.get(level) or {}
        key = f"thresholds.{level}"
        if _to_float(r.get(other)) is not None:
            errors[f"{key}.{other}"] = ("격리 모델은 격리 점수만 입력합니다." if col == "score"
                                        else "랜덤·부스팅 모델은 고장 확률만 입력합니다.")
        v = r.get(col)
        if v is None or str(v).strip() == "":
            continue                                    # 입력하지 않은 단계는 사용하지 않음
        f = _to_float(v)
        if f is None:
            errors[f"{key}.{col}"] = f"{name} 기준은 숫자로 입력하세요."
            continue
        if not (lo <= f <= hi):
            errors[f"{key}.{col}"] = f"{name} 기준은 {lo:g}~{hi:g} 사이여야 합니다."
            continue
        if prev is not None and f <= prev[1]:
            errors[f"{key}.{col}"] = f"{name} 기준은 {prev[0]} 기준({prev[1]:g})보다 커야 합니다."
            continue
        prev = (name, f)
        rows.append({"level": level, "score": f if col == "score" else None, "prob": f if col == "prob" else None})
    return rows, errors


def validate(body: dict, *, mode: str, existing: Optional[dict], features: dict, targets: dict,
             name_taken, value: Optional[dict] = None, param: Optional[dict] = None) -> tuple:
    """서버 검증(요청서 6번 1~8). features = {code: collected_yn}, targets = {target_id: 이름},
       param(12-31, 부스팅 문제 발생 예측) = {지표 코드: 설비 코드} — 있으면 대상 칸 대신 지표의 설비가 대상.
       name_taken(name, exclude_id) → bool. → (정리된 값, 오류 {필드: 문구})"""
    b = body if isinstance(body, dict) else {}
    errors = {}
    clean = {}
    # 1) 모델명
    name = str(b.get("modelName") or "").strip()
    if not name:
        errors["modelName"] = "모델명을 입력하세요."
    elif len(name) > 100:
        errors["modelName"] = "모델명은 100자 이하로 입력하세요."
    elif name_taken(name, existing["modelId"] if existing else None):
        errors["modelName"] = "같은 이름의 모델이 이미 있습니다."
    clean["modelName"] = name
    # 2)·8) 알고리즘 — 수정 시 변경 불가
    algo = str(b.get("algoType") or "").upper()
    if mode == "update":
        if algo and algo != existing["algoType"]:
            errors["algoType"] = "등록한 모델의 알고리즘은 바꿀 수 없습니다."
        algo = existing["algoType"]
    elif algo not in ALGOS:
        errors["algoType"] = "알고리즘은 격리 / 랜덤 / 부스팅 중 하나여야 합니다."
    clean["algoType"] = algo
    # 예측 종류 — 수정 시 변경 불가, 신규는 고를 수 있는 종류만(비우면 문제 발생 예측)
    K = _kinds()
    if mode == "update":
        pk_raw = str(b.get("predKind") or "").strip().upper()
        pk = existing.get("predKind") or K.DEFAULT_KIND
        if pk_raw and pk_raw != pk:
            errors["predKind"] = "등록한 모델의 예측 종류는 바꿀 수 없습니다."
    else:
        kind = K.get(b.get("predKind"))
        pk = kind.code if kind else str(b.get("predKind"))
        if kind is None:
            errors["predKind"] = "예측 종류가 올바르지 않습니다."
        elif not kind.available:
            errors["predKind"] = f"{kind.name}은 준비 중입니다."
        elif algo in ALGOS and algo not in kind.algos:
            errors["predKind"] = f"{kind.name}은 부스팅 모델만 됩니다."
    clean["predKind"] = pk
    own = K.get(pk).validate_model(b, clean, errors, algo, value) if K.get(pk) else None
    if own is not None:          # 종류만의 검증(값 예측: 제품 대상·맞힐 값·배치 요약 지표·여유선)
        return own
    # 대상·비교 상태·사용 여부·설명
    target = str(b.get("targetId") or "").strip()
    if param is not None:
        from app.core import ai_param_features as apf
        raw = b.get("features")
        codes = [str(x).strip().upper() for x in (raw if isinstance(raw, list) else []) if str(x).strip()]
        fac, ferr = apf.facility_of(codes)
        if ferr and codes:
            errors["features"] = ferr
        target = fac or ""
        if mode == "update" and existing and fac and existing.get("targetId") not in (None, "", fac):
            errors["features"] = "등록한 모델의 대상 설비는 바꿀 수 없습니다. 같은 설비의 지표만 고르십시오."
    elif not target:
        errors["targetId"] = "대상을 선택하세요."
    elif target not in targets:
        errors["targetId"] = "등록되지 않은 대상입니다."
    clean["targetId"] = target
    state = str(b.get("stateCond") or "HOLD").upper()
    if state not in STATES:
        errors["stateCond"] = "비교 상태는 유지 / 승온 / 강온 중 하나여야 합니다."
    clean["stateCond"] = state
    use = str(b.get("useYn") or "Y").upper()
    if use not in ("Y", "N"):
        errors["useYn"] = "사용 여부는 사용 / 미사용 중 하나여야 합니다."
    clean["useYn"] = use
    desc = b.get("description")
    desc = None if desc is None or str(desc).strip() == "" else str(desc).strip()
    if desc and len(desc) > 500:
        errors["description"] = "설명은 500자 이하로 입력하세요."
    clean["description"] = desc
    if algo not in ALGOS:
        return clean, errors
    # 3) 사건 정의·예측 기간 — 랜덤·부스팅만
    if algo == "ISOLATION":
        clean["eventTypes"], clean["horizonDays"] = [], None
    else:
        ev = b.get("eventTypes")
        ev = [str(x).strip().upper() for x in (ev.split(",") if isinstance(ev, str) else ev or []) if str(x).strip()]
        known = {c: a for c, _n, a in EVENT_TYPES}
        bad = [e for e in ev if e not in known]
        off = [e for e in ev if known.get(e) is False]
        if not ev:
            errors["eventTypes"] = "사건 정의를 1개 이상 선택하세요."
        elif bad:
            errors["eventTypes"] = f"알 수 없는 사건 정의입니다: {', '.join(bad)}"
        elif off:
            errors["eventTypes"] = "비가동 기록이 아직 없어 선택할 수 없습니다."
        clean["eventTypes"] = sorted(set(ev), key=lambda e: [c for c, _n, _a in EVENT_TYPES].index(e) if e in known else 99)
        h = _to_int(b.get("horizonDays") if b.get("horizonDays") not in (None, "") else 7)
        if h is None or not (1 <= h <= 30):
            errors["horizonDays"] = "예측 기간은 1~30일 사이의 정수여야 합니다."
        clean["horizonDays"] = h
    # 4)·5) 지표
    feats = b.get("features")
    feats = [str(x).strip().upper() for x in (feats if isinstance(feats, list) else []) if str(x).strip()]
    feats = list(dict.fromkeys(feats))
    missing = [f for f in feats if f not in features]
    off = [f for f in feats if features.get(f) == "N"]
    if not feats:
        errors["features"] = "사용 지표를 1개 이상 선택하십시오."
    elif errors.get("features"):
        pass                     # 12-31 설비가 섞임·대상 설비 변경 — 위에서 정한 문구를 그대로
    elif missing:
        errors["features"] = f"없는 지표입니다: {', '.join(missing)}"
    elif off:
        errors["features"] = f"수집하지 않는 지표는 선택할 수 없습니다: {', '.join(off)}"
    clean["features"] = feats
    # 6) 설정값
    params, perr = clean_params(algo, b.get("params"))
    errors.update(perr)
    clean["params"] = params
    # 11) 학습 데이터 범위 (영역 D-2)
    scope, serr = clean_scope(algo, b.get("trainScope"))
    errors.update(serr)
    clean["trainScope"] = scope
    # 7) 알림 기준
    th, terr = clean_thresholds(algo, b.get("thresholds"))
    errors.update(terr)
    clean["thresholds"] = th
    # 12-28 후속 3 — 운영 예측 알림 시작·해제 횟수(부스팅만)
    if algo == "BOOSTING":
        al, aerr = clean_alert(b.get("alert"))
        errors.update(aerr)
        clean["alert"] = al
        ap, perr2 = clean_auto_pick(b.get("autoPick"), set(features))
        errors.update(perr2)
        clean["autoPick"] = ap
    return clean, errors


def _value_measures() -> dict:
    from app.core import ai_value_data
    return ai_value_data.MEASURES


def clean_margins(raw) -> tuple:
    """값 예측 여유선(경도 단위, 규격 경계에서 안쪽으로) → ([{level, margin}], 오류).
       비운 단계는 쓰지 않음. 0 이상, 주의 > 경고 > 심각(입력한 것끼리) — 경계에 가까울수록 높은 단계."""
    errors, rows = {}, []
    by_level = {}
    for r in raw if isinstance(raw, list) else []:
        if isinstance(r, dict) and r.get("level") in dict(LEVELS):
            by_level[r["level"]] = r
    prev = None
    for level, name in LEVELS:
        r = by_level.get(level) or {}
        key = f"thresholds.{level}.margin"
        for other in ("prob", "score"):
            if _to_float(r.get(other)) is not None:
                errors[f"thresholds.{level}.{other}"] = "값 예측은 여유선만 입력합니다."
        v = r.get("margin")
        if v is None or str(v).strip() == "":
            continue
        f = _to_float(v)
        if f is None:
            errors[key] = f"{name} 여유선은 숫자로 입력하세요."
            continue
        if not (0 <= f <= 1000):
            errors[key] = f"{name} 여유선은 0 이상이어야 합니다."
            continue
        if prev is not None and f >= prev[1]:
            errors[key] = f"{name} 여유선은 {prev[0]} 여유선({prev[1]:g})보다 작아야 합니다."
            continue
        prev = (name, f)
        rows.append({"level": level, "score": None, "prob": None, "margin": f})
    return rows, errors


def _validate_value(b: dict, clean: dict, errors: dict, algo: str, ctx: dict) -> tuple:
    """값 예측 모델 검증 — 대상 = 제품 × 설비, 맞힐 값, 배치 요약 지표, 여유선. 비교 상태·사건 정의·예측 기간은 쓰지 않는다.
       ctx = {"targets": {targetId: [맞힐 값 코드]}, "features": {설비: {지표 코드: 값 있음}}}"""
    targets = ctx.get("targets") or {}
    target = str(b.get("targetId") or "").strip()
    if not target:
        errors["targetId"] = "대상 제품을 선택하세요."
    elif target not in targets:
        errors["targetId"] = "등록되지 않은 제품입니다."
    clean["targetId"] = target
    val = b.get("value") if isinstance(b.get("value"), dict) else {}
    measure = str(val.get("measure") or "").strip().upper()
    if not measure:
        errors["value.measure"] = "맞힐 값을 선택하세요."
    elif measure not in _value_measures():
        errors["value.measure"] = "맞힐 값이 올바르지 않습니다."
    elif target in targets and measure not in targets[target]:
        errors["value.measure"] = "이 제품은 그 값을 측정한 기록이 없습니다."
    clean["value"] = {"measure": measure}
    clean["stateCond"], clean["eventTypes"], clean["horizonDays"] = "HOLD", [], None
    use = str(b.get("useYn") or "Y").upper()
    if use not in ("Y", "N"):
        errors["useYn"] = "사용 여부는 사용 / 미사용 중 하나여야 합니다."
    clean["useYn"] = use
    desc = b.get("description")
    desc = None if desc is None or str(desc).strip() == "" else str(desc).strip()
    if desc and len(desc) > 500:
        errors["description"] = "설명은 500자 이하로 입력하세요."
    clean["description"] = desc
    if algo not in ALGOS:
        return clean, errors
    fac = target.split(":", 1)[0] if ":" in target else ""
    cat = (ctx.get("features") or {}).get(fac) or {}
    feats = b.get("features")
    feats = [str(x).strip().upper() for x in (feats if isinstance(feats, list) else []) if str(x).strip()]
    feats = list(dict.fromkeys(feats))
    if not feats:
        errors["features"] = "사용 지표를 1개 이상 선택하십시오."
    elif target in targets:
        missing = [f for f in feats if f not in cat]
        off = [f for f in feats if cat.get(f) is False]
        if missing:
            errors["features"] = f"이 설비에 없는 지표입니다: {', '.join(missing[:5])}"
        elif off:
            errors["features"] = "최근 기록이 없는 지표는 선택할 수 없습니다."
        elif len(feats) > 60:
            errors["features"] = "사용 지표는 60개 이하로 고르세요."
    clean["features"] = feats
    params, perr = clean_params(algo, b.get("params"))
    errors.update(perr)
    clean["params"] = params
    scope, serr = clean_scope(algo, b.get("trainScope"))
    errors.update(serr)
    clean["trainScope"] = scope
    th, terr = clean_margins(b.get("thresholds"))
    errors.update(terr)
    clean["thresholds"] = th
    clean["alert"] = dict(ALERT_DEFAULTS)
    ap, perr2 = clean_auto_pick(b.get("autoPick"), set(cat))
    errors.update(perr2)
    clean["autoPick"] = ap
    return clean, errors


def needs_retrain(before: dict, after: dict) -> bool:
    """영역 B(사건 정의·예측 기간)·C(지표)·D(설정값)·D-2(학습 데이터 범위)가 바뀌었는지 — 바뀌면 재학습 필요"""
    return (list(before.get("eventTypes") or []) != list(after.get("eventTypes") or [])
            or before.get("horizonDays") != after.get("horizonDays")
            or sorted(before.get("features") or []) != sorted(after.get("features") or [])
            or (before.get("params") or {}) != (after.get("params") or {})
            or (before.get("trainScope") or {}) != (after.get("trainScope") or {})
            or (before.get("value") or {}) != (after.get("value") or {})
            or (bool(after.get("value")) and before.get("targetId") != after.get("targetId")))   # 값 예측: 제품이 바뀌면 다른 모델


def change_summary(before: Optional[dict], after: Optional[dict]) -> str:
    """변경 이력 요약 — 바뀐 항목만 "항목: 전 → 후" """
    if before is None:
        return "신규: " + json.dumps(_summary_view(after), ensure_ascii=False)
    if after is None:
        return "삭제: " + json.dumps(_summary_view(before), ensure_ascii=False)
    b, a = _summary_view(before), _summary_view(after)
    parts = [f"{k}: {json.dumps(b.get(k), ensure_ascii=False)} → {json.dumps(a.get(k), ensure_ascii=False)}"
             for k in a if b.get(k) != a.get(k)]
    return "; ".join(parts) or "변경 없음"


def _summary_view(m: dict) -> dict:
    out = {k: m.get(k) for k in ("modelName", "predKind", "targetId", "stateCond", "horizonDays", "eventTypes", "features",
                                 "params", "trainScope", "thresholds", "description", "useYn", "status")}
    if m.get("alert"):
        out["alert"] = m.get("alert")
    if m.get("autoPick") and any(m["autoPick"].values()):
        out["autoPick"] = m.get("autoPick")
    if m.get("value"):
        out["value"] = m.get("value")
    out["thresholds"] = [{"level": t.get("level"), "score": t.get("score"), "prob": t.get("prob"),
                          **({"margin": t.get("margin")} if t.get("margin") is not None else {})}
                         for t in (m.get("thresholds") or [])]
    return out


# =============================================
# DB
# =============================================
def _kinds():
    from app.core import ai_pred_kinds
    return ai_pred_kinds


def _q(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _tx():
    from app.core.db_query import engine
    return engine.begin()


def _exec(conn, sql, params=None):
    from sqlalchemy import text
    return conn.execute(text(sql), params or {})


_target_cache = {"at": 0.0, "items": None}


async def targets(force: bool = False) -> list:
    """대상 목록 — 수집기 설비 파라미터의 온도 존 [{targetId, facCode, facName, code, name, label}] (1분 캐시)"""
    if not force and _target_cache["items"] is not None and time.monotonic() - _target_cache["at"] < 60:
        return _target_cache["items"]
    from app.core import temp_points as tp
    data = await tp.list_points(values=False)
    fac_names = {f.get("facCode"): f.get("facName") or f.get("facCode") for f in data.get("facilities") or []}
    items = []
    for p in data.get("points") or []:
        if p.get("kind") != "TEMP" or not p.get("pvAddress") or not p.get("svAddress"):
            continue
        fac = p.get("facCode")
        items.append({"targetId": f"{fac}:{p['code']}", "facCode": fac, "facName": fac_names.get(fac, fac),
                      "code": p["code"], "name": p.get("name") or p["code"],
                      "label": f"{fac_names.get(fac, fac)} · {p.get('name') or p['code']}"})
    _target_cache.update(at=time.monotonic(), items=items, facs=fac_names)
    return items


def target_labels() -> dict:
    """대상 이름표(캐시) — 온도 존 대상 + 12-31 설비 대상(파라미터별 지표 모델은 target_id = 설비 코드)"""
    out = {fac: name for fac, name in (_target_cache.get("facs") or {}).items() if fac}
    out.update({t["targetId"]: t["label"] for t in (_target_cache.get("items") or [])})
    return out


AGG_WINDOW_NAMES = {"1H": "1시간", "24H": "24시간", "7D": "7일", "BATCH": "배치"}
AGG_METHOD_NAMES = {"MEAN": "평균", "STD": "변동폭", "SLOPE": "기울기", "ON_RATIO": "ON 비율", "CHANGE_COUNT": "변화 횟수",
                    "COUNT": "건수", "DECAY_SUM": "감쇠 합", "DIFF": "차이", "ELAPSED": "경과 시간", "STATE": "상태",
                    "MAX": "최댓값", "MIN": "최솟값", "DEV": "평균 편차", "REACH": "도달 시간", "DUR": "작업 시간"}


def feature_master(include_batch: bool = False) -> list:
    """지표 마스터 — 집계 구간·방식·감쇠는 DB 스크립트로 관리하고 화면은 읽기 전용(요청서 v2)
       배치 요약 지표(source_type BATCH, 12-29 파트 4)는 값 예측 전용이라 기본 목록(문제 발생 예측)에서 뺀다."""
    try:       # 12-29 6단계 A — 추천 여부(recommend_yn, 담당자 지정). 칸이 없는 DB 는 아래로
        rows = _q("""SELECT feature_code, feature_name, description, collected_yn, sort_no,
                            source_type, agg_method, agg_window, decay_half_life_hr, recommend_yn
                     FROM ez_bot_mes.bot_ai_feature_master ORDER BY sort_no, feature_code""")
    except Exception:  # noqa: BLE001
        rows = None
    try:
        rows = rows if rows is not None else _q("""SELECT feature_code, feature_name, description, collected_yn, sort_no,
                            source_type, agg_method, agg_window, decay_half_life_hr
                     FROM ez_bot_mes.bot_ai_feature_master ORDER BY sort_no, feature_code""")
    except Exception:  # noqa: BLE001 — v2 컬럼을 아직 추가하지 않은 DB
        rows = _q("""SELECT feature_code, feature_name, description, collected_yn, sort_no
                     FROM ez_bot_mes.bot_ai_feature_master ORDER BY sort_no, feature_code""")
    out = []
    for r in rows:
        if r.get("source_type") == "BATCH" and not include_batch:
            continue
        win, meth = r.get("agg_window"), r.get("agg_method")
        out.append({"code": r["feature_code"], "name": r["feature_name"], "description": r.get("description"),
                    "collected": r.get("collected_yn") == "Y",
                    "recommended": r.get("recommend_yn") == "Y",
                    "sourceType": r.get("source_type"),
                    "aggWindow": win, "aggWindowName": AGG_WINDOW_NAMES.get(win, win),
                    "aggMethod": meth, "aggMethodName": AGG_METHOD_NAMES.get(meth, meth),
                    "decayHalfLifeHr": r.get("decay_half_life_hr")})
    return out


def _name_taken(name, exclude_id=None) -> bool:
    rows = _q("""SELECT model_id FROM ez_bot_mes.bot_ai_model WHERE model_name = :n AND del_yn = 'N'"""
              + (" AND model_id <> :id" if exclude_id else ""), {"n": name, "id": exclude_id})
    return bool(rows)


def _fmt_dt(v):
    return v.strftime("%Y-%m-%d %H:%M:%S") if isinstance(v, datetime) else (str(v) if v else None)


def get_model(model_id) -> Optional[dict]:
    try:
        mid = int(model_id)
    except (TypeError, ValueError):
        return None
    rows = _q("SELECT * FROM ez_bot_mes.bot_ai_model WHERE model_id = :id AND del_yn = 'N'", {"id": mid})
    if not rows:
        return None
    r = rows[0]
    feats = [x["feature_code"] for x in _q("""SELECT f.feature_code FROM ez_bot_mes.bot_ai_model_feature f
                 LEFT JOIN ez_bot_mes.bot_ai_feature_master m ON m.feature_code = f.feature_code
                 WHERE f.model_id = :id ORDER BY m.sort_no, f.feature_code""", {"id": mid})]
    ths = []
    for t in _q("SELECT * FROM ez_bot_mes.bot_ai_model_threshold WHERE model_id = :id", {"id": mid}):
        ths.append({"level": t["level_code"],
                    "score": float(t["score_min"]) if t.get("score_min") is not None else None,
                    "prob": float(t["prob_min"]) if t.get("prob_min") is not None else None,
                    "margin": float(t["th_value"]) if t.get("th_value") is not None else None,
                    "source": t.get("source")})
    ths.sort(key=lambda x: [k for k, _ in LEVELS].index(x["level"]) if x["level"] in dict(LEVELS) else 9)
    try:
        stored = json.loads(r.get("params_json") or "{}")
    except ValueError:
        stored = {}
    params, scope = split_params(r["algo_type"], stored)
    pk = r.get("pred_kind") or _kinds().DEFAULT_KIND        # 컬럼이 비어 있으면(예전 모델) 문제 발생 예측
    pk_name = getattr(_kinds().get(pk), "name", pk)
    active = _q("SELECT version_no FROM ez_bot_mes.bot_ai_model_version WHERE model_id = :id AND status = 'ACTIVE' "
                "ORDER BY version_no DESC LIMIT 1", {"id": mid})
    return {
        "modelId": r["model_id"], "modelName": r["model_name"], "algoType": r["algo_type"],
        "algoName": ALGOS.get(r["algo_type"], r["algo_type"]),
        "predKind": pk, "predKindName": pk_name,
        "targetId": r["target_id"], "stateCond": r["state_cond"], "stateName": STATES.get(r["state_cond"], r["state_cond"]),
        "horizonDays": r.get("horizon_days"),
        "eventTypes": [e for e in (r.get("event_types") or "").split(",") if e],
        "params": params, "trainScope": scope, "description": r.get("description"),
        "status": r["status"], "statusName": STATUS.get(r["status"], r["status"]),
        "useYn": r["use_yn"], "features": feats, "thresholds": ths,
        "activeVersion": active[0]["version_no"] if active else None,
        "alert": alert_of(stored) if r["algo_type"] == "BOOSTING" else None,
        "autoPick": auto_pick_of(stored) if r["algo_type"] == "BOOSTING" else None,
        "value": stored.get("value") if isinstance(stored.get("value"), dict) else None,
        "createdBy": r.get("created_by"), "createdAt": _fmt_dt(r.get("created_at")),
        "updatedBy": r.get("updated_by"), "updatedAt": _fmt_dt(r.get("updated_at")),
    }


async def list_models(algo=None, target=None, use_yn=None, q=None, page=1, size=20) -> dict:
    where, params = ["m.del_yn = 'N'"], {}
    if algo:
        where.append("m.algo_type = :algo")
        params["algo"] = str(algo).upper()
    if target:
        where.append("m.target_id = :target")
        params["target"] = target
    if use_yn in ("Y", "N"):
        where.append("m.use_yn = :use")
        params["use"] = use_yn
    if q and str(q).strip():
        where.append("m.model_name LIKE :q")
        params["q"] = "%" + str(q).strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    page = max(1, int(page or 1))
    size = max(1, min(100, int(size or 20)))
    w = " AND ".join(where)
    total = (_q(f"SELECT COUNT(*) n FROM ez_bot_mes.bot_ai_model m WHERE {w}", params) or [{"n": 0}])[0]["n"]
    rows = _q(f"""SELECT m.model_id, m.model_name, m.algo_type, m.pred_kind, m.target_id, m.state_cond, m.status, m.use_yn,
                         m.updated_at, m.updated_by, m.created_at, m.created_by,
                         (SELECT MAX(v.version_no) FROM ez_bot_mes.bot_ai_model_version v
                           WHERE v.model_id = m.model_id AND v.status = 'ACTIVE') AS active_version
                  FROM ez_bot_mes.bot_ai_model m WHERE {w}
                  ORDER BY m.model_id DESC LIMIT :lim OFFSET :off""", {**params, "lim": size, "off": (page - 1) * size})
    await targets()
    tmap = target_labels()          # 12-31 설비 대상 모델은 설비 이름
    if any(getattr(_kinds().get(r.get("pred_kind")), "row_unit", "HOUR") == "BATCH" for r in rows):
        import asyncio
        from app.core import ai_value_data as _vd
        tmap.update({t["targetId"]: t["label"] for t in await asyncio.to_thread(_vd.targets)})
    from app.core import ai_model_runner as _air       # 12-28 후속 3 — 운영 예측 최근 결과(부스팅)
    oper = _air.latest_of([r["model_id"] for r in rows if r["algo_type"] == "BOOSTING"])
    items = []
    for i, r in enumerate(rows):
        items.append({
            "no": total - (page - 1) * size - i,
            "modelId": r["model_id"], "modelName": r["model_name"],
            "algoType": r["algo_type"], "algoName": ALGOS.get(r["algo_type"], r["algo_type"]),
            "predKind": r.get("pred_kind") or _kinds().DEFAULT_KIND,
            "targetId": r["target_id"], "targetName": tmap.get(r["target_id"], r["target_id"]),
            "stateCond": r["state_cond"], "stateName": STATES.get(r["state_cond"], r["state_cond"]),
            "activeVersion": r.get("active_version"),
            "status": r["status"], "statusName": STATUS.get(r["status"], r["status"]),
            "useYn": r["use_yn"],
            "updatedAt": _fmt_dt(r.get("updated_at") or r.get("created_at")),
            "updatedBy": r.get("updated_by") or r.get("created_by"),
            **(oper.get(r["model_id"]) or {}),
        })
    return {"items": items, "total": total, "page": page, "size": size}


def versions(model_id) -> list:
    rows = _q("""SELECT * FROM ez_bot_mes.bot_ai_model_version WHERE model_id = :id ORDER BY version_no DESC""",
              {"id": int(model_id)})
    name = VERSION_STATUS
    return [{"versionNo": r["version_no"], "trainFrom": _fmt_dt(r.get("train_from")), "trainTo": _fmt_dt(r.get("train_to")),
             "validFrom": _fmt_dt(r.get("valid_from")), "validTo": _fmt_dt(r.get("valid_to")),
             "falseAlarmPerWeek": float(r["false_alarm_per_week"]) if r.get("false_alarm_per_week") is not None else None,
             "missedEvents": r.get("missed_events"), "status": r["status"], "statusName": name.get(r["status"], r["status"]),
             "createdAt": _fmt_dt(r.get("created_at")),
             # 12-28 4단계 C(추가만) — 학습 건수, 평가 메모(평가 불가 사유), 입력 항목 목록·범위, 지표 사용 현황(없으면 null = 예전 버전)
             "trainedRows": r.get("trained_rows"), "evalNote": r.get("eval_note"),
             "input": _json_or_none(r.get("input_json")), "usage": _json_or_none(r.get("usage_json")),
             "valid": _json_or_none(r.get("valid_json"))} for r in rows]   # 시험 결과 표용 검증 구간 예측값(12-28 후속 2)


def _json_or_none(s):
    if not s:
        return None
    try:
        return json.loads(s)
    except ValueError:
        return None


async def _validate(body, mode, existing):
    feats = {f["code"]: ("Y" if f["collected"] else "N") for f in feature_master()}
    kind = _kinds().get((existing or {}).get("predKind") if mode == "update" else (body or {}).get("predKind"))
    algo = str((existing or {}).get("algoType") if mode == "update" else (body or {}).get("algoType") or "").upper()
    value = param = None
    if kind is not None and kind.row_unit != "HOUR":     # 온도 존이 아닌 대상(값 예측: 제품 × 설비)
        import asyncio
        value = await asyncio.to_thread(kind.validate_ctx)
        tmap = {}
    elif kind is not None and kind.param_features(algo):  # 12-31 파라미터별 지표 — 대상 설비는 지표에서
        from app.core import ai_param_features as apf
        cat = await apf.catalog()
        feats = {c: ("Y" if it["collected"] else "N") for c, it in cat["byCode"].items()}
        param = {c: it["facCode"] for c, it in cat["byCode"].items()}
        tmap = {}
    else:
        tmap = {t["targetId"]: t["label"] for t in await targets()}
    clean, errors = validate(body, mode=mode, existing=existing, features=feats, targets=tmap, name_taken=_name_taken,
                             value=value, param=param)
    if errors:
        raise AiModelError(400, "validation", "입력값을 확인하세요.", errors)
    return clean


def _value_ctx() -> dict:
    """값 예측 검증 재료 — 대상(제품 × 설비)별 맞힐 값, 설비별 배치 요약 지표(값 있음 여부)"""
    from app.core import ai_value_data as vd
    ts = vd.targets()
    facs = {t["facCode"] for t in ts}
    return {"targets": {t["targetId"]: [m["code"] for m in t["measures"]] for t in ts},
            "features": {f: {c["code"]: c["hasData"] for c in vd.feature_catalog(f)} for f in facs}}


def _write_children(conn, mid, clean):
    _exec(conn, "DELETE FROM ez_bot_mes.bot_ai_model_feature WHERE model_id = :id", {"id": mid})
    for f in clean["features"]:
        _exec(conn, "INSERT INTO ez_bot_mes.bot_ai_model_feature (model_id, feature_code) VALUES (:id, :f)", {"id": mid, "f": f})
    _exec(conn, "DELETE FROM ez_bot_mes.bot_ai_model_threshold WHERE model_id = :id", {"id": mid})
    for t in clean["thresholds"]:
        _exec(conn, """INSERT INTO ez_bot_mes.bot_ai_model_threshold (model_id, level_code, score_min, prob_min, th_value, source)
                       VALUES (:id, :lv, :s, :p, :m, 'MANUAL')""",
              {"id": mid, "lv": t["level"], "s": t["score"], "p": t["prob"], "m": t.get("margin")})


def _audit(conn, mid, action, summary, user):
    _exec(conn, """INSERT INTO ez_bot_mes.bot_ai_model_audit (model_id, action, summary, changed_by, changed_at)
                   VALUES (:id, :a, :s, :u, NOW())""", {"id": mid, "a": action, "s": summary[:60000], "u": user})


def _row_values(clean):
    return {"name": clean["modelName"], "target": clean["targetId"], "state": clean["stateCond"],
            "horizon": clean.get("horizonDays"), "events": ",".join(clean.get("eventTypes") or []) or None,
            "params": json.dumps({**clean["params"], **(clean.get("trainScope") or {}),
                                  **({ALERT_KEYS[k]: v for k, v in clean["alert"].items()} if clean.get("alert") else {}),
                                  **({AUTO_PICK_KEYS[k]: v for k, v in clean["autoPick"].items() if v}
                                     if clean.get("autoPick") else {}),
                                  **({"value": clean["value"]} if clean.get("value") else {})},
                                 ensure_ascii=False),
            "desc": clean.get("description"),
            "use": clean["useYn"]}


async def create_model(body: dict, user: Optional[str]) -> dict:
    clean = await _validate(body, "create", None)
    with _tx() as conn:
        res = _exec(conn, """INSERT INTO ez_bot_mes.bot_ai_model
               (model_name, algo_type, pred_kind, target_id, state_cond, horizon_days, event_types, params_json, description,
                status, use_yn, del_yn, del_token, created_by, created_at, updated_by, updated_at)
               VALUES (:name, :algo, :pk, :target, :state, :horizon, :events, :params, :desc,
                       'DEFINED', :use, 'N', 0, :u, NOW(), :u, NOW())""",
                    {**_row_values(clean), "algo": clean["algoType"], "pk": clean["predKind"], "u": user})
        mid = res.lastrowid
        _write_children(conn, mid, clean)
        _audit(conn, mid, "CREATE", change_summary(None, {**clean, "status": "DEFINED"}), user)
    return get_model(mid)


async def update_model(model_id, body: dict, user: Optional[str]) -> dict:
    before = get_model(model_id)
    if not before:
        raise AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    clean = await _validate(body, "update", before)
    retrain = needs_retrain(before, clean)
    status = "RETRAIN_NEEDED" if retrain else before["status"]
    with _tx() as conn:
        _exec(conn, """UPDATE ez_bot_mes.bot_ai_model SET model_name = :name, target_id = :target, state_cond = :state,
                         horizon_days = :horizon, event_types = :events, params_json = :params, description = :desc,
                         use_yn = :use, status = :status, updated_by = :u, updated_at = NOW()
                       WHERE model_id = :id AND del_yn = 'N'""",
              {**_row_values(clean), "status": status, "u": user, "id": before["modelId"]})
        _write_children(conn, before["modelId"], clean)
        _audit(conn, before["modelId"], "UPDATE", change_summary(before, {**clean, "status": status}), user)
    out = get_model(before["modelId"])
    out["retrained"] = retrain
    return out


def delete_model(model_id, user: Optional[str]) -> dict:
    before = get_model(model_id)
    if not before:
        raise AiModelError(404, "not_found", "모델을 찾을 수 없습니다.")
    if before.get("activeVersion") is not None or before["status"] == "ACTIVE":
        raise AiModelError(409, "active", "운영 중인 모델은 삭제할 수 없습니다. 먼저 사용 여부를 미사용으로 바꾸고 운영 버전을 해제하세요.")
    with _tx() as conn:
        _exec(conn, """UPDATE ez_bot_mes.bot_ai_model SET del_yn = 'Y', del_token = model_id, updated_by = :u, updated_at = NOW()
                       WHERE model_id = :id AND del_yn = 'N'""", {"u": user, "id": before["modelId"]})
        _audit(conn, before["modelId"], "DELETE", change_summary(before, None), user)
    return {"modelId": before["modelId"], "modelName": before["modelName"]}


def audits(model_id, limit=50) -> list:
    rows = _q("""SELECT action, summary, changed_by, changed_at FROM ez_bot_mes.bot_ai_model_audit
                 WHERE model_id = :id ORDER BY audit_id DESC LIMIT :lim""", {"id": int(model_id), "lim": int(limit)})
    return [{"action": r["action"], "summary": r.get("summary"), "changedBy": r.get("changed_by"),
             "changedAt": _fmt_dt(r.get("changed_at"))} for r in rows]


__all__ = ["ALGOS", "AiModelError", "defaults", "validate", "clean_params", "clean_scope", "clean_thresholds",
           "split_params", "needs_retrain",
           "targets", "feature_master", "get_model", "list_models", "versions", "create_model", "update_model",
           "delete_model", "audits"]
