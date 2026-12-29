"""
det_store.py — 감지 모델 정의 저장·검증·조회 (2026-12-23)
요청서: ez_bot/fererence/추론모델/claude-code-prompt-detection-model.md (6·10·11번)
관리 화면(규칙/추세/격리 모델, 감지 결과·알림, 사건 관리) → 자바 BotAdmDetController(로그인·권한 sidebar.ai_model) → app/api/det.py → 여기

  · 감지 모델 = bot_ai_model(det_yn='Y') — 추론모델관리 표를 확장해서 쓴다(요청서 0번: 같은 목적의 표를 새로 만들지 않음).
    대상(target_id) = PLC 코드. 감지 항목(det_item) 층은 두지 않고 모델이 대상·지표·상태 조건을 직접 가진다(1단계 보고 후 단순화).
  · 지표 = bot_det_indicator(모델마다). 정의가 같은 지표는 id 를 유지하고, 바뀐 지표는 예전 행을 del_yn='Y' 로 남긴다.
  · 규칙 조건표 = bot_det_rule_cond(버전). 조건이 바뀌면 cond_ver + 1.
  · 알림 기준 = bot_ai_model_threshold(compare_op, th_value), 지속·해제 횟수는 params_json.alert.
  · 서버 검증(요청서 11번 1~12)은 validate() — 화면 검증과 별도로 반드시 거친다.
  · 모든 정의 변경은 bot_ai_model_audit 에 남긴다.
⚠️ 기존 알람·태그 정보는 읽기만. 쓰는 표는 bot_det_* 와 bot_ai_model* 의 감지 모델 행뿐. SQL 은 모두 파라미터 바인딩.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Optional

from app.core import det_calc as dc
from app.core.ai_model_store import AiModelError as DetError

SCHEMA = "ez_bot_mes"
log = logging.getLogger("det")
STATUS = {"DEFINED": "정의만 됨", "TRAINED": "학습됨", "ACTIVE": "운영 중", "RETRAIN_NEEDED": "재학습 필요"}
STATE_CONDS = {"ALL": "전체", "HOLD": "유지 구간만", "HOLD_BIT": "유지 구간만"}   # 12-24 명명 규칙 — HOLD·HOLD_BIT 는 한 방식에 같이 나오지 않는다
# ✅ 2026-12-24 추세는 PV 로 유지를 판단하지 않는다(승온 중 우연히 SV 근처면 유지로 오판) → 상태 비트(HOLD_BIT)만.
#    옛 HOLD(PV·SV)는 규칙·격리용으로 그대로 둔다.
STATE_BY_METHOD = {"RULE": ("ALL", "HOLD"), "ISOLATION": ("ALL", "HOLD"), "TREND": ("ALL", "HOLD_BIT")}
CFG_STEP = "DET_STEP_MIN"
CFG_ISO_MIN_DAYS = "DET_ISO_MIN_DAYS"   # 2026-12-24 격리 운영 점수가 이 일수치 이하면 "데이터 부족"(기본 3)
EVENT_TYPES = {"PLC_ALARM": "PLC 알람", "DOWNTIME_CONFIRMED": "비가동 확정 고장", "DOWNTIME_UNCONFIRMED": "비가동 미확정",
               "SPEC_OUT": "규격 이탈", "MANUAL": "직접 등록"}
MANUAL_EVENT_TYPES = ("MANUAL", "DOWNTIME_CONFIRMED", "DOWNTIME_UNCONFIRMED", "SPEC_OUT")
OPINIONS = {"OK": "맞음", "NG": "아님", "UNKNOWN": "모름"}
JUDGE = {"HIT": "적중", "MISS": "미적중", "PENDING": "판정 전"}
MAX_INDICATORS = 30
MAX_CONDS = 20
RESULT_MAX_DAYS = 7          # 결과 조회 최대 기간
LIST_MAX_DAYS = 31           # 알림·사건 조회 최대 기간
ISO_DEFAULTS = {"n_estimators": 100, "max_samples": 256, "random_state": 1, "min_train_rows": 200}
ISO_RANGE = {"n_estimators": (10, 1000), "max_samples": (16, 10000), "random_state": (-2147483648, 2147483647),
             "min_train_rows": (10, 1000000)}
ALERT_DEFAULTS = {"persist": 3, "release": 3}
STATE_DEFAULTS = {"cond": "ALL", "pv": None, "sv": None, "band": 2.0, "slopeMax": 10.0,
                  "autoBit": None, "changeBit": None, "stableMin": 10}
STABLE_MAX = 120
TREND_DEFAULTS = {"windowType": "MINUTES", "windowMin": 60, "windowCount": 20, "minPoints": 5, "limitHi": None, "limitLo": None,
                  "basis": "FIXED", "minSlope": 0}
RULE_DEFAULTS = {"ruleType": "COND", "setAddr": None, "tol": 0, "stableMin": 10, "unit": None,
                 "setTimeAddr": None, "gapMin": 2, "arrivePv": None, "arriveSv": None, "arriveLevel": "CAUTION",   # R2 진행 비트
                 "items": [], "waitMin": 60,   # R3 패턴 규칙(LOT 단위)
                 "signals": [], "combine": "OR", "minMin": 5, "mergeMin": 10, "endMin": 3, "plans": []}   # 12-29 파트 5 비가동 감지
MAX_DT_SIGNALS = 10
MAX_DT_PLANS = 10
MAX_PATTERN_ITEMS = 10
PATTERN_RECOVER_H = 24      # 서버가 꺼져 있던 사이 끝난 운전도 이 시간 안이면 결과를 남긴다(같은 운전은 유일 키로 한 번만)   # 12-28 파트 3 R1 (params_json.rule, 없으면 조건표 = 예전 그대로)
_ADDR = re.compile(r"^[A-Z]{1,3}[0-9A-F]+(\.[0-9A-F])?$")
STRING_TYPES = ("STRING", "STR", "TEXT", "CHAR")
BOOL_TYPES = ("BOOL", "BIT", "BOOLEAN")
FMT = "%Y-%m-%d %H:%M"


# =============================================
# DB
# =============================================
def _q(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _tx():
    from app.core.db_query import engine
    return engine.begin()


def _exec(conn, sql, params=None):
    from sqlalchemy import text
    return conn.execute(text(sql), params or {})


def _s(dt) -> Optional[str]:
    return dt.strftime(FMT) if isinstance(dt, datetime) else (str(dt)[:16] if dt else None)


def _audit(conn, model_id, action, summary, user):
    _exec(conn, f"""INSERT INTO {SCHEMA}.bot_ai_model_audit (model_id, action, summary, changed_by, changed_at)
                    VALUES (:m, :a, :s, :u, NOW())""", {"m": model_id, "a": action[:10], "s": summary[:4000], "u": user})


def parse_dt(v, field, errors, required=True) -> Optional[datetime]:
    s = str(v or "").strip().replace("T", " ")
    if not s:
        if required:
            errors[field] = "일시를 입력하세요."
        return None
    for f, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        if len(s) < n:
            continue
        try:
            return datetime.strptime(s[:n], f)
        except ValueError:
            continue
    errors[field] = "일시 형식이 올바르지 않습니다(예 2026-12-23 10:00)."
    return None


def _period(frm, to, max_days) -> tuple:
    errors = {}
    a, b = parse_dt(frm, "from", errors), parse_dt(to, "to", errors)
    if errors:
        raise DetError(400, "validation", "조회 기간(시작·끝)을 입력하세요.", errors)
    if a >= b:
        raise DetError(400, "validation", "시작은 끝보다 앞이어야 합니다.", {"from": "시작은 끝보다 앞이어야 합니다."})
    if b - a > timedelta(days=max_days):
        raise DetError(400, "validation", f"조회 기간은 최대 {max_days}일입니다.", {"to": f"최대 {max_days}일"})
    return a, b


# =============================================
# 판정 주기 (2026-12-24) — 설정 DET_STEP_MIN 하나로 판정 루프와 화면("= N분")이 같이 쓴다
# =============================================
def step_min() -> int:
    try:
        from app.core.alarm_plan import get_config
        v = int(float(str(get_config(CFG_STEP, "10") or "10")))   # 설정이 없으면 10분(지금 값 아님 — 지우면 기본으로 돌아가야 함)
    except Exception:
        v = 10
    return v if v in dc.STEP_CHOICES else 10


def iso_min_days() -> int:
    """격리 분포 — 운영 점수가 (이 일수 × 하루 판정 횟수) 이하면 부족으로 보고 학습 기간 점수를 대신 보여 준다"""
    try:
        from app.core.alarm_plan import get_config
        v = int(float(str(get_config(CFG_ISO_MIN_DAYS, "3") or "3")))
    except Exception:
        v = 3
    return max(1, min(30, v))


def sync_step() -> int:
    dc.STEP_MIN = step_min()
    return dc.STEP_MIN


def set_step(body: dict, user=None) -> dict:
    """판정 주기 저장 (2026-12-24, 추론모델 › 감지 결과·알림 [판정 주기]) — 5·10·15·30분만"""
    try:
        v = int(str((body or {}).get("stepMin", "")).strip())
    except (TypeError, ValueError):
        v = None
    if v not in dc.STEP_CHOICES:
        msg = "판정 주기는 " + "·".join(str(x) for x in dc.STEP_CHOICES) + "분 중에서 고르세요."
        raise DetError(400, "validation", msg, {"stepMin": msg})
    before = step_min()
    from app.core.alarm_plan import set_config
    set_config(CFG_STEP, v, "감지 모델 판정 주기(분) — 5·10·15·30, 기본 10")
    sync_step()
    log.info("감지 모델 판정 주기 %s분 → %s분 (%s)", before, v, user or "-")
    return {"stepMin": dc.STEP_MIN, "before": before}


# =============================================
# 화면용 기본값
# =============================================
def meta() -> dict:
    sync_step()
    return {
        "stepMin": dc.STEP_MIN,
        "stateByMethod": {k: list(v) for k, v in STATE_BY_METHOD.items()},
        "methods": [{"code": k, "name": v} for k, v in dc.METHODS.items()],
        "ops": [{"code": k, "name": dc.OP_NAMES[k]} for k in dc.OPS],
        "agg": {k: [{"code": c, "name": n} for c, n in v] for k, v in dc.AGG.items()},
        "windows": {k: [{"code": w, "name": dc.WINDOW_NAMES[w]} for w in v] for k, v in dc.WINDOWS.items()},
        "levels": [{"code": c, "name": n} for c, n in dc.LEVELS],
        "levelNames": dc.LEVEL_NAMES,
        "stateConds": [{"code": k, "name": v} for k, v in STATE_CONDS.items()],
        "eventTypes": [{"code": k, "name": v, "manual": k in MANUAL_EVENT_TYPES} for k, v in EVENT_TYPES.items()],
        "opinions": [{"code": k, "name": v} for k, v in OPINIONS.items()],
        "defaults": {"iso": ISO_DEFAULTS, "alert": ALERT_DEFAULTS, "state": STATE_DEFAULTS, "trend": TREND_DEFAULTS, "rule": RULE_DEFAULTS},
        "ruleTypes": [{"code": k, "name": v} for k, v in dc.RULE_TYPES.items()],
        "limits": {"maxIndicators": MAX_INDICATORS, "maxConds": MAX_CONDS, "resultMaxDays": RESULT_MAX_DAYS},
        "scoreHelp": "격리 점수는 0~1이며 클수록 평소와 다릅니다. 평소 기간의 데이터로 배운 평소 모습에서 얼마나 쉽게 떨어져 나오는지를 "
                     "원 논문의 이상 점수(scikit-learn score_samples 의 부호를 바꾼 값)로 그대로 나타냅니다. 보통 0.5 안팎이 평소입니다.",
    }


# =============================================
# DB 칸 (2026-12-23, 추세 모델) — ez_bot_mes 의 MES 동기화 표, 모델 PLC 의 설비 값만
# =============================================
_COL = re.compile(r"[a-z][a-z0-9_]{0,63}")
_NUM_TYPES = ("decimal", "double", "float", "int", "bigint", "smallint", "tinyint", "mediumint")


def plc_fac(plc_code) -> str:
    r = _q(f"SELECT fac_code FROM {SCHEMA}.bot_adm_plc WHERE plc_code = :p", {"p": plc_code})
    if not r or not r[0].get("fac_code"):
        raise DetError(400, "validation", "이 PLC에 연결된 설비가 없습니다.", {"plcCode": "설비별 PLC관리에서 설비를 연결하세요."})
    return str(r[0]["fac_code"])


def temp_scales(fac) -> dict:
    """온도 이력 칸별 (설명, 단위, 보정값) — 챗봇 온도 차트와 같은 bot_prc_temp_comment"""
    rows = _q(f"""SELECT col_name, col_comment, col_unit, scale_factor FROM {SCHEMA}.bot_prc_temp_comment
                  WHERE fac_code = :f AND use_yn = 'Y'""", {"f": fac})
    return {str(r["col_name"]).lower(): r for r in rows}


def db_columns(plc_code) -> dict:
    """→ {facCode, tables: [{table, name, timeColumn, columns: [{column, label, unit, count30d, last, lastAt}]}]}
       숫자 칸만, 최근 30일 이 설비 값이 있는 칸만(온도 이력은 설명이 등록된 칸도)."""
    fac = plc_fac(plc_code)
    out = []
    for table, info in dc.DB_TABLES.items():
        cols = _q("""SELECT column_name c, data_type d, column_comment m FROM information_schema.columns
                     WHERE table_schema = :s AND table_name = :t ORDER BY ordinal_position""", {"s": SCHEMA, "t": table})
        cols = [c for c in cols if str(c["d"]).lower() in _NUM_TYPES and _COL.fullmatch(str(c["c"]).lower())
                and c["c"] not in info["skip"] and not str(c["c"]).endswith(tuple(info["skipSuffix"]))]
        if not cols:
            continue
        tcol = info["time"]
        sel = ", ".join(f"COUNT({c['c']}) AS n_{i}" for i, c in enumerate(cols))
        cnt = _q(f"""SELECT {sel} FROM {SCHEMA}.{table} WHERE fac_code = :f AND use_yn = 'Y'
                     AND {tcol} >= NOW() - INTERVAL 30 DAY""", {"f": fac})[0]
        names = temp_scales(fac) if info.get("comment") else {}
        items = []
        for i, c in enumerate(cols):
            col = str(c["c"]).lower()
            n = int(cnt.get(f"n_{i}") or 0)
            nm = names.get(col)
            if not n and not nm:
                continue
            label = (nm or {}).get("col_comment") or str(c.get("m") or "").split("(")[0].strip() or col
            items.append({"column": col, "label": label, "unit": (nm or {}).get("col_unit") or "", "count30d": n})
        lim = info.get("limits")
        if items and lim:   # 경도: 최근 검사 줄의 기준 하한·상한 → 추세 한계 제안
            want = sorted({x for v in lim.values() for x in v})
            row = _q(f"""SELECT {', '.join(want)} FROM {SCHEMA}.{table} WHERE fac_code = :f AND use_yn = 'Y'
                         ORDER BY {tcol} DESC LIMIT 1""", {"f": fac})
            for it in items:
                pair = next((v for k, v in lim.items() if it["column"].startswith(k)), None)
                if row and pair:
                    lo, hi = row[0].get(pair[0]), row[0].get(pair[1])
                    it["limitLo"] = float(lo) if lo is not None else None
                    it["limitHi"] = float(hi) if hi is not None else None
        if items:
            last = _q(f"""SELECT MAX({tcol}) AS t FROM {SCHEMA}.{table} WHERE fac_code = :f AND use_yn = 'Y'""", {"f": fac})[0]["t"]
            out.append({"table": table, "name": info["name"], "timeColumn": tcol, "lastAt": _s(last), "columns": items})
    return {"facCode": fac, "tables": out, "basis": trend_basis(fac)}


# =============================================
# 추세 기준 (2026-12-23) — 패턴·제품 기준 목록과 시각별 기준 계단. 읽기만.
# =============================================
SPC = "bot_prc_spc"


def _f(v):
    try:
        return float(v) if v is not None and str(v).strip() != "" else None
    except (TypeError, ValueError):
        return None


def current_work(fac) -> Optional[dict]:
    r = _q(f"""SELECT lot_no, prod_code, ptrn_code, work_strt, work_end FROM {SCHEMA}.bot_prc_work
               WHERE fac_code = :f AND work_strt <= NOW() ORDER BY work_strt DESC LIMIT 1""", {"f": fac})
    if not r:
        return None
    w = r[0]
    return {"lotNo": w["lot_no"], "prodCode": w["prod_code"], "ptrnCode": w["ptrn_code"],
            "workStrt": _s(w["work_strt"]), "workEnd": _s(w["work_end"]), "running": w["work_end"] is None}


def _pattern_comments(fac) -> dict:
    rows = _q(f"""SELECT col_name, col_comment, col_unit, scale_factor FROM {SCHEMA}.bot_mst_pattern_comment
                  WHERE fac_code = :f AND use_yn = 'Y'""", {"f": fac})
    return {str(r["col_name"]).lower(): r for r in rows}


def _pattern_rows(fac, ptrn_codes) -> dict:
    """{패턴 코드: {칸: 값(보정값 곱함)}}"""
    codes = sorted({c for c in ptrn_codes if c})
    if not codes:
        return {}
    cm = _pattern_comments(fac)
    ph = ", ".join(f":p{i}" for i in range(len(codes)))
    rows = _q(f"SELECT * FROM {SCHEMA}.bot_mst_pattern WHERE fac_code = :f AND ptrn_code IN ({ph})",
              {"f": fac, **{f"p{i}": c for i, c in enumerate(codes)}})
    out = {}
    for r in rows:
        vals = {}
        for k, v in r.items():
            k = str(k).lower()
            if k.startswith("ptrn_val_"):
                x = _f(v)
                sc = _f((cm.get(k) or {}).get("scale_factor")) or 1.0
                vals[k] = x * sc if x is not None else None
        out[r["ptrn_code"]] = vals
    return out


def _pattern_tols(fac) -> dict:
    """{(패턴 코드, 칸): (아래 허용, 위 허용)}"""
    rows = _q(f"""SELECT ptrn_code, col_name, tol_lower, tol_upper FROM {SCHEMA}.bot_mst_pattern_tol
                  WHERE fac_code = :f AND use_yn = 'Y'""", {"f": fac})
    return {(r["ptrn_code"], str(r["col_name"]).lower()): (_f(r["tol_lower"]) or 0.0, _f(r["tol_upper"]) or 0.0) for r in rows}


def pattern_value(vals: dict, tols: dict, ptrn, ref: dict) -> tuple:
    """패턴 한 개의 기준 (하한, 상한) — RANGE: 하한 칸·상한 칸 / TOL: 설정 칸 ± 허용폭"""
    if not vals:
        return None, None
    if ref.get("patternType") == "TOL":
        c = vals.get(ref.get("patternCol"))
        tl = tols.get((ptrn, ref.get("patternCol")))
        if c is None or tl is None:
            return None, None
        return c - tl[0], c + tl[1]
    return vals.get(ref.get("patternLo")), vals.get(ref.get("patternHi"))


def pattern_options(fac) -> list:
    """패턴 기준으로 고를 수 있는 것 — 하한·상한 짝(bot_mst_pattern_range) + 설정값 ± 허용폭(bot_mst_pattern_tol)"""
    cm = _pattern_comments(fac)
    out = []
    for r in _q(f"""SELECT item, category, temp_col, lo_col, hi_col FROM {SCHEMA}.bot_mst_pattern_range
                    WHERE fac_code = :f AND use_yn = 'Y' ORDER BY sort_order, id""", {"f": fac}):
        lo, hi = str(r["lo_col"]).lower(), str(r["hi_col"]).lower()
        out.append({"key": f"RANGE:{lo}:{hi}", "patternType": "RANGE", "patternLo": lo, "patternHi": hi, "patternCol": None,
                    "item": r["item"], "category": r["category"], "tempCol": str(r["temp_col"] or "").lower() or None,
                    "unit": (cm.get(lo) or {}).get("col_unit") or "",
                    "label": f"{r['item']} 하한~상한"})
    for r in _q(f"""SELECT col_name, MAX(temp_col) temp_col FROM {SCHEMA}.bot_mst_pattern_tol
                    WHERE fac_code = :f AND use_yn = 'Y' GROUP BY col_name ORDER BY col_name""", {"f": fac}):
        c = str(r["col_name"]).lower()
        nm = (cm.get(c) or {}).get("col_comment") or c
        out.append({"key": f"TOL:{c}", "patternType": "TOL", "patternLo": None, "patternHi": None, "patternCol": c,
                    "item": nm, "category": "허용폭", "tempCol": str(r["temp_col"] or "").lower() or None,
                    "unit": (cm.get(c) or {}).get("col_unit") or "", "label": f"{nm} ± 허용폭"})
    return out


def product_options(fac) -> list:
    """제품 기준 — 경도 검사 행의 규격 짝(표면경도·심부경도·유효경화깊이) 중 이 설비에 값이 있는 것"""
    info = dc.DB_TABLES[SPC]
    out = []
    for k, (lo, hi) in info["limits"].items():
        n = _q(f"SELECT COUNT({lo}) n FROM {SCHEMA}.{SPC} WHERE fac_code = :f AND use_yn = 'Y'", {"f": fac})[0]["n"]
        if n:
            out.append({"specKey": k, "name": info["limitNames"].get(k, k), "loCol": lo, "hiCol": hi})
    return out


def product_specs(fac, spec_key, prod_codes=None) -> dict:
    """{제품 코드: (하한, 상한)} — 제품마다 가장 최근 검사 행의 규격"""
    lo, hi = dc.DB_TABLES[SPC]["limits"][spec_key]
    rows = _q(f"""SELECT s.prod_code, s.{lo} lo, s.{hi} hi FROM {SCHEMA}.{SPC} s
                  JOIN (SELECT prod_code, MAX(insp_dt) t FROM {SCHEMA}.{SPC} WHERE fac_code = :f AND use_yn = 'Y'
                        AND {lo} IS NOT NULL GROUP BY prod_code) x ON x.prod_code = s.prod_code AND x.t = s.insp_dt
                  WHERE s.fac_code = :f AND s.use_yn = 'Y'""", {"f": fac})
    out = {r["prod_code"]: (_f(r["lo"]), _f(r["hi"])) for r in rows}
    return {k: v for k, v in out.items() if not prod_codes or k in prod_codes}


def trend_basis(fac) -> dict:
    """DB 설정 창의 제품·패턴 — 지금 작업(LOT·제품·패턴)의 기준값을 같이 보여 준다"""
    w = current_work(fac)
    pats = pattern_options(fac)
    prods = product_options(fac)
    if w:
        vals = _pattern_rows(fac, [w["ptrnCode"]]).get(w["ptrnCode"]) or {}
        tols = _pattern_tols(fac)
        for p in pats:
            lo, hi = pattern_value(vals, tols, w["ptrnCode"], p)
            p["nowLo"], p["nowHi"] = lo, hi
        for p in prods:
            lo, hi = product_specs(fac, p["specKey"], [w["prodCode"]]).get(w["prodCode"], (None, None))
            p["nowLo"], p["nowHi"] = lo, hi
    return {"work": w, "patterns": pats, "products": prods}


def _works(fac, frm, to) -> list:
    rows = _q(f"""SELECT prod_code, ptrn_code, work_strt, work_end FROM {SCHEMA}.bot_prc_work
                  WHERE fac_code = :f AND work_strt <= :b AND (work_end IS NULL OR work_end > :a) ORDER BY work_strt""",
              {"f": fac, "a": frm, "b": to})
    return [r for r in rows if r["work_strt"] is not None]


def basis_steps(fac, tr: dict, frm, to, watch: Optional[dict] = None) -> list:
    """패턴·제품 기준 → 시각별 계단 [(epoch, 하한, 상한)]
       경도 검사 값을 제품 기준으로 보면 그 검사 행에 적힌 규격을 그대로 쓴다(검사 시각 ≠ 작업 시각이라서)."""
    b = tr.get("basis")
    if b == "PRODUCT" and watch and watch.get("sourceType") == "DB" and str(watch.get("refAddress") or "").lower() == SPC:
        lo, hi = dc.DB_TABLES[SPC]["limits"][tr["specKey"]]
        rows = _q(f"""SELECT insp_dt t, {lo} lo, {hi} hi FROM {SCHEMA}.{SPC} WHERE fac_code = :f AND use_yn = 'Y'
                      AND insp_dt > :a AND insp_dt <= :b ORDER BY insp_dt""", {"f": fac, "a": frm, "b": to})
        return [(dc.ts(r["t"]), _f(r["lo"]), _f(r["hi"])) for r in rows if r["t"] is not None]
    works = _works(fac, frm, to)
    if b == "PATTERN":
        pr = _pattern_rows(fac, [w["ptrn_code"] for w in works])
        tols = _pattern_tols(fac)
        vals = {c: pattern_value(pr.get(c) or {}, tols, c, tr) for c in {w["ptrn_code"] for w in works}}
        key = "ptrn_code"
    elif b == "PRODUCT":
        vals = product_specs(fac, tr["specKey"], {w["prod_code"] for w in works})
        key = "prod_code"
    else:
        return []
    return dc.work_steps([(dc.ts(w["work_strt"]), dc.ts(w["work_end"]) if w["work_end"] else None, w[key]) for w in works], vals)


def db_series(fac, table, column, frm, to) -> list:
    """DB 지표 원본 [(epoch, 값)] — 표·칸은 목록(DB_TABLES·칸 이름 규칙)으로 한 번 더 확인한 뒤에만 SQL 에 넣는다"""
    info = dc.DB_TABLES.get(str(table or "").lower())
    col = str(column or "").lower()
    if not info or not _COL.fullmatch(col):
        raise DetError(400, "validation", "고를 수 있는 DB 칸이 아닙니다.")
    tcol = info["time"]
    rows = _q(f"""SELECT {tcol} AS t, {col} AS v FROM {SCHEMA}.{table} WHERE fac_code = :f AND use_yn = 'Y'
                  AND {col} IS NOT NULL AND {tcol} > :a AND {tcol} <= :b ORDER BY {tcol}""", {"f": fac, "a": frm, "b": to})
    scale = 1.0
    if info.get("comment"):
        try:
            scale = float((temp_scales(fac).get(col) or {}).get("scale_factor") or 1) or 1.0
        except (TypeError, ValueError):
            scale = 1.0
    return [(dc.ts(r["t"]), float(r["v"]) * scale) for r in rows if r["t"] is not None]


# =============================================
# 수집기 태그 (검증용, 읽기만)
# =============================================
async def collector_tags(plc_code) -> tuple:
    """→ (bot_adm_plc 행, {주소: 태그}) — 수집기 PLC 만"""
    import asyncio
    from app.core import ai_alarm_feature as af
    from app.core import alarm_pairing as ap
    plc = await asyncio.to_thread(af._plc, plc_code)
    try:
        client, _info, tags = await ap._plc_ctx(plc)
    except ValueError as e:
        raise DetError(400, "bad_request", str(e))
    except Exception as e:  # noqa: BLE001 — 주소·IP 는 내보내지 않는다
        raise DetError(502, "collector", f"수집기에 연결하지 못했습니다({type(e).__name__}).")
    try:
        await client.aclose()
    except Exception:  # noqa: BLE001
        pass
    return plc, {str(k).upper(): v for k, v in tags.items()}


def tag_kind(t: dict) -> str:
    dt_ = str(t.get("dataType") or "").upper()
    if str(t.get("storeMode") or "").upper() == "ALARM":
        return "ALARM"
    if dt_ in BOOL_TYPES:
        return "BIT"
    if dt_ in STRING_TYPES:
        return "STRING"
    return "WORD"


def plcs() -> dict:
    """대상 PLC — bot_adm_plc 의 수집기(BIGDATA) PLC"""
    rows = _q(f"""SELECT plc_code, plc_name, fac_code FROM {SCHEMA}.bot_adm_plc
                  WHERE use_yn = 'Y' AND UPPER(value_source) = 'BIGDATA' ORDER BY sort_order, id""")
    return {"items": [{"plcCode": r["plc_code"], "plcName": r.get("plc_name") or r["plc_code"], "facCode": r.get("fac_code")}
                      for r in rows]}


TAG_MAX = 400


async def tags(plc_code, q=None, kind=None) -> dict:
    """지표 주소 고르기 — 수집기 태그 + 래더 코멘트. kind: WORD / BIT / ALARM(수집기 저장 방식 ALARM) — 문자열 태그는 빼고 보낸다
       kind=COIL (12-23 두 칸 고르기 왼쪽): 래더에서 OUT·SET·RST 코일로 쓰이는 비트만, 알람은 뺀다
                 (수집기 알람 태그 · 래더 ALARM 프로그램이 켜는 코일 · 이름이 알람인 신호 — PLC 입출력 목록과 같은 기준)
       kind=PLAIN (오른쪽 연관 주소에 직접 추가): OUT·SET·RST 코일이 아닌 비트 또는 워드"""
    import asyncio
    from app.core import ai_alarm_feature as af
    from app.core import alarm_pairing as ap
    plc, tg = await collector_tags(plc_code)
    com = await asyncio.to_thread(ap.comments_of, plc["id"])
    outs = await asyncio.to_thread(ladder_outputs, plc["id"])
    needle = str(q or "").strip().lower()
    kind = str(kind or "").upper()
    coil, plain = kind == "COIL", kind == "PLAIN"
    alarm_coils = set()
    if coil:
        from app.core.plc_active import alarm_program_devices, is_alarm_name
        alarm_coils = await asyncio.to_thread(alarm_program_devices, plc["id"], _q)
    items = []
    for addr, t in tg.items():
        k = tag_kind(t)
        typ = outs.get(addr) or {}
        if coil:
            if k != "BIT" or not any(c in COIL_TYPES for c in typ) or addr in alarm_coils:
                continue
        elif plain:
            if k not in ("WORD", "BIT") or any(c in COIL_TYPES for c in typ):
                continue
        elif k == "STRING" or (kind and k != kind):
            continue
        row = {"address": addr, "kind": k, "comment": af._name(addr, t, com), "description": t.get("description"),
               "dataType": t.get("dataType"), "ladderOuts": sum(typ.values()),
               "ladderTypes": " · ".join(c for c in ("OUT", "SET", "RST") if c in typ)}
        if needle and needle not in " ".join(str(row[x] or "") for x in ("address", "comment", "description")).lower():
            continue
        if coil and is_alarm_name(row["comment"]):
            continue
        items.append(row)
    items.sort(key=lambda r: (r["comment"] is None, r["address"][:1], len(r["address"]), r["address"]))
    return {"items": items[:TAG_MAX], "total": len(items), "truncated": len(items) > TAG_MAX}


# =============================================
# 래더로 연관 주소 (12-23 사용자 제안: 지표 주소 → 그 주소를 켜는 조건 주소를 한 번에)
#   래더 업로드 때 저장된 출력(OUT·SET·RST…)과 조건 트리(bot_adm_plc_device_output / condition_node)를 읽기만 한다.
# =============================================
COIL_TYPES = ("OUT", "SET", "RST")


def ladder_outputs(plc_id) -> dict:
    """{주소: {출력 종류(OUT·SET·RST…): 줄 수}} — 연관 주소가 있는 주소 표시·코일 거르기용"""
    rows = _q(f"""SELECT o.device, UPPER(o.control_type) AS ct, COUNT(*) AS n FROM {SCHEMA}.bot_adm_plc_device_output o
                  JOIN {SCHEMA}.bot_adm_plc_category c ON c.id = o.category_id AND c.use_yn = 'Y'
                  WHERE o.plc_id = :p GROUP BY o.device, UPPER(o.control_type)""", {"p": plc_id})
    out = {}
    for r in rows:
        out.setdefault(str(r["device"]).upper(), {})[str(r["ct"] or "OUT")] = int(r["n"])
    return out


async def related_tags(plc_code, address) -> dict:
    """주소 하나 → 래더에서 그 주소(코일)를 켜고 끄는 조건에 쓰인 주소들 (수집기에서 모으는 주소만)
       → {address, outputs:[OUT…], items:[{address, kind, comment, how, outputs}], skipped(수집 안 하는 주소 수)}"""
    import asyncio
    from app.core import ai_alarm_feature as af
    from app.core import alarm_pairing as ap
    from app.core.plc_ladder_db import looks_like_device
    addr = str(address or "").strip().upper()
    if not _ADDR.fullmatch(addr):
        raise DetError(400, "validation", "주소를 고르세요.", {"address": "주소를 고르세요."})
    plc, tg = await collector_tags(plc_code)
    rows = await asyncio.to_thread(_q, f"""SELECT o.control_type, n.node_type, n.device FROM {SCHEMA}.bot_adm_plc_device_output o
                  JOIN {SCHEMA}.bot_adm_plc_category c ON c.id = o.category_id AND c.use_yn = 'Y'
                  JOIN {SCHEMA}.bot_adm_plc_condition_node n ON n.output_id = o.id
                  WHERE o.plc_id = :p AND o.device = :d AND n.device IS NOT NULL""", {"p": plc["id"], "d": addr})
    com = await asyncio.to_thread(ap.comments_of, plc["id"])
    found, skipped = {}, set()
    for r in rows:
        dev = str(r["device"] or "").strip().upper()
        # SM·SD(특수 릴레이·레지스터, 예: SM400 상시 ON)는 지표로 뜻이 없어 뺀다
        if not looks_like_device(dev) or dev == addr or dev.startswith(("SM", "SD")):
            continue
        t = tg.get(dev)
        if not t or tag_kind(t) == "STRING":
            skipped.add(dev)
            continue
        x = found.setdefault(dev, {"address": dev, "kind": tag_kind(t), "comment": af._name(dev, t, com),
                                   "how": set(), "outputs": set()})
        x["how"].add("비교" if str(r.get("node_type") or "").upper().startswith("COMPARE") else "접점")
        x["outputs"].add(str(r.get("control_type") or "OUT").upper())
    items = sorted(found.values(), key=lambda v: (v["kind"] == "ALARM", v["address"][:1], len(v["address"]), v["address"]))
    for v in items:
        v["how"] = " · ".join(sorted(v["how"]))
        v["outputs"] = " · ".join(sorted(v["outputs"]))
    return {"address": addr, "items": items, "skipped": len(skipped), "ladder": bool(rows)}


# =============================================
# 검증 (요청서 11번)
# =============================================
def _num(v, field, errors, required=False, lo=None, hi=None, integer=False):
    if v is None or str(v).strip() == "":
        if required:
            errors[field] = "값을 입력하세요."
        return None
    try:
        f = float(v)
        if math_isnan(f):
            raise ValueError
    except (TypeError, ValueError):
        errors[field] = "숫자를 입력하세요."
        return None
    if integer:
        if abs(f - round(f)) > 1e-9:
            errors[field] = "정수를 입력하세요."
            return None
        f = int(round(f))
    if lo is not None and f < lo:
        errors[field] = f"{dc.fmt(lo)} 이상이어야 합니다."
        return None
    if hi is not None and f > hi:
        errors[field] = f"{dc.fmt(hi)} 이하여야 합니다."
        return None
    return f


def math_isnan(f):
    return f != f or f in (float("inf"), float("-inf"))


def validate(body: dict, tags: dict, existing: Optional[dict] = None, dbcols: Optional[dict] = None,
             basis: Optional[dict] = None, units: Optional[dict] = None, pcols: Optional[dict] = None) -> dict:
    """화면 입력 → 정리된 정의. 오류가 있으면 DetError(400, fields)"""
    e = {}
    method = str(body.get("method") or "").upper()
    if existing:
        if method and method != existing["method"]:
            e["method"] = "감지 방식은 만든 뒤 바꿀 수 없습니다."
        method = existing["method"]
    if method not in dc.METHODS:
        e["method"] = "감지 방식을 고르세요."
    name = str(body.get("modelName") or "").strip()
    if not name:
        e["modelName"] = "모델 이름을 입력하세요."
    elif len(name) > 100:
        e["modelName"] = "모델 이름은 100자 이하입니다."
    desc = str(body.get("description") or "").strip()
    if len(desc) > 500:
        e["description"] = "설명은 500자 이하입니다."
    use = "N" if str(body.get("useYn") or "Y").upper() == "N" else "Y"

    # 지표 — 수집 중인 태그만, 문자열 태그 불가
    inds = []
    raw = body.get("indicators") or []
    if not isinstance(raw, list) or not raw:
        e["indicators"] = "지표를 하나 이상 넣으세요."
        raw = []
    if len(raw) > MAX_INDICATORS:
        e["indicators"] = f"지표는 최대 {MAX_INDICATORS}개입니다."
    sigs = set()
    for i, r in enumerate(raw[:MAX_INDICATORS]):
        k = f"indicators.{i}"
        src = str(r.get("sourceType") or "").upper()
        addr = str(r.get("address") or "").strip().upper() or None
        ref = str(r.get("refAddress") or "").strip().upper() or None
        if src == "DB":     # 표·칸 이름은 소문자 그대로
            addr = str(r.get("address") or "").strip().lower() or None
            ref = str(r.get("refAddress") or "").strip().lower() or None
        m = str(r.get("aggMethod") or "").upper()
        try:
            w = int(r.get("aggWindowMin"))
        except (TypeError, ValueError):
            w = None
        if src not in dc.AGG:
            e[f"{k}.sourceType"] = "종류를 고르세요."
            continue
        if m not in dict(dc.AGG[src]):
            e[f"{k}.aggMethod"] = "집계 방식을 고르세요."
        if w not in dc.WINDOWS[src]:
            e[f"{k}.aggWindowMin"] = "집계 구간을 고르세요."
        if src in ("WORD", "BIT"):
            if not addr or not _ADDR.fullmatch(addr):
                e[f"{k}.address"] = "주소를 고르세요."
            elif addr not in tags:
                e[f"{k}.address"] = "수집기에서 모으지 않는 주소라 고를 수 없습니다."
            elif tag_kind(tags[addr]) == "STRING":
                e[f"{k}.address"] = "문자열 태그는 지표로 쓸 수 없습니다."
            elif (tag_kind(tags[addr]) in ("BIT", "ALARM")) != (src == "BIT"):
                e[f"{k}.address"] = "비트 주소는 비트로, 워드 주소는 워드로 넣으세요."
            if m == "DEV_MEAN":
                if not ref or ref not in tags or tag_kind(tags[ref]) != "WORD":
                    e[f"{k}.refAddress"] = "편차를 볼 설정값(워드) 주소를 고르세요."
            else:
                ref = None
        elif src == "DB":   # 2026-12-23 DB 값(경도·온도 이력) — 추세 모델만, 고를 수 있는 표·칸만
            if method != "TREND":
                e[f"{k}.sourceType"] = "DB 지표는 Limit Approach 모델에서만 씁니다."
            elif ref not in (dbcols or {}):
                e[f"{k}.address"] = "고를 수 있는 DB 표가 아닙니다."
            elif addr not in dbcols[ref]:
                e[f"{k}.address"] = "이 설비에서 값이 있는 숫자 칸만 고를 수 있습니다."
        else:   # ALARM — 비우면 그 PLC 알람 전체
            ref = None
            if addr and (addr not in tags or tag_kind(tags[addr]) != "ALARM"):
                e[f"{k}.address"] = "수집기 알람 태그만 고를 수 있습니다(비우면 알람 전체)."
        sig = (src, addr, ref, m, w)
        if sig in sigs:
            e[f"{k}.address"] = "같은 지표(주소·방식·구간)가 이미 있습니다."
        sigs.add(sig)
        label = str(r.get("label") or "").strip()[:100] or (addr or "알람 전체")
        inds.append({"indicatorId": r.get("indicatorId"), "sourceType": src, "address": addr, "refAddress": ref,
                     "aggMethod": m, "aggWindowMin": w, "label": label})

    # 상태 조건
    st = body.get("state") or {}
    cond = str(st.get("cond") or "ALL").upper()
    if cond not in STATE_CONDS:
        cond = "ALL"
    if method == "TREND":
        # 12-28 파트 2 수정 2 — 대상 구간은 서버가 정한다: 최근 N분 = 유지 구간만(상태 비트), 최근 N개 값(검사 값) = 해당 없음(전체)
        twt = str((body.get("trend") or {}).get("windowType") or "MINUTES").upper()
        cond = "ALL" if twt == "COUNT" else "HOLD_BIT"
    rule_type = str((body.get("rule") or {}).get("ruleType") or "COND").upper()
    if existing and method == "RULE":
        old_rt = str((existing.get("rule") or {}).get("ruleType") or "COND").upper()
        if rule_type != old_rt:     # 12-29 파트 5 — 비교 방식은 등록 때만 고른다(바꾸면 지난 결과와 뜻이 달라짐)
            e["rule.ruleType"] = "비교 방식은 만든 뒤 바꿀 수 없습니다."
            rule_type = old_rt
    if method == "RULE" and rule_type in ("SETPOINT", "PROGRESS", "PATTERN", "DOWNTIME"):
        cond = "ALL"        # 12-28 파트 3 R1 — 설정값 비교는 대상 구간 대신 "설정값이 바뀐 뒤 안정 대기"를 쓴다
    if method in STATE_BY_METHOD and cond not in STATE_BY_METHOD[method]:
        e["state.cond"] = ("Limit Approach 모델은 '전체' 또는 '유지 구간만'을 고르세요." if method == "TREND"
                           else "이 감지 방식에서는 쓸 수 없는 대상 구간입니다.")
    state = {"cond": cond}
    if cond == "HOLD_BIT":
        for key, nm in (("autoBit", "자동운전"), ("changeBit", "온도변경")):
            a = str(st.get(key) or "").strip().upper()
            if not a or a not in tags or tag_kind(tags[a]) != "BIT":
                e[f"state.{key}"] = f"{nm} 상태 비트를 고르세요(수집 중인 비트 주소)."
            state[key] = a or None
        if state.get("autoBit") and state.get("autoBit") == state.get("changeBit"):
            e["state.changeBit"] = "자동운전 비트와 다른 주소를 고르세요."
        sm = st.get("stableMin", 10)
        state["stableMin"] = _num(10 if sm is None or str(sm).strip() == "" else sm, "state.stableMin", e, True, 0, STABLE_MAX, True)
    if cond == "HOLD":
        for key in ("pv", "sv"):
            a = str(st.get(key) or "").strip().upper()
            if not a or a not in tags or tag_kind(tags[a]) != "WORD":
                e[f"state.{key}"] = "유지 판정에 쓸 워드 주소를 고르세요."
            state[key] = a or None
        state["band"] = _num(st.get("band"), "state.band", e, True, 0.0001, 100000)
        state["slopeMax"] = _num(st.get("slopeMax"), "state.slopeMax", e, True, 0.0001, 100000)

    al = body.get("alert") or {}
    alert = {"persist": _num(al.get("persist", 3), "alert.persist", e, True, 1, 50, True),
             "release": _num(al.get("release", 3), "alert.release", e, True, 1, 50, True)}

    out = {"method": method, "modelName": name, "description": desc or None, "useYn": use, "indicators": inds,
           "state": state, "alert": alert, "conds": [], "trend": None, "iso": None}

    if method == "RULE" and rule_type not in dc.RULE_TYPES:
        e["rule.ruleType"] = "비교 방식을 고르세요."
    elif method == "RULE" and rule_type == "SETPOINT":
        out["rule"] = _rule_setpoint(body.get("rule") or {}, inds, tags, units or {}, e)
    elif method == "RULE" and rule_type == "PROGRESS":
        out["rule"] = _rule_progress(body.get("rule") or {}, inds, tags, units or {}, e)
    elif method == "RULE" and rule_type == "DOWNTIME":
        out["rule"] = _rule_downtime(body.get("rule") or {}, inds, e)
    elif method == "RULE" and rule_type == "PATTERN":
        out["rule"] = _rule_pattern(body.get("rule") or {}, inds, tags, units or {}, pcols or {}, e)
    elif method == "RULE":
        out["rule"] = {"ruleType": "COND"}
        conds = body.get("conds") or []
        if not conds:
            e["conds"] = "조건을 하나 이상 넣으세요."
        if len(conds) > MAX_CONDS:
            e["conds"] = f"조건은 최대 {MAX_CONDS}개입니다."
        for i, c in enumerate(conds[:MAX_CONDS]):
            try:
                no = int(c.get("indicatorNo"))
            except (TypeError, ValueError):
                no = -1
            if not 0 <= no < len(inds):
                e[f"conds.{i}.indicatorNo"] = "지표를 고르세요."
            op = str(c.get("op") or "")
            if op not in dc.OPS:
                e[f"conds.{i}.op"] = "비교를 고르세요."
            v = _num(c.get("value"), f"conds.{i}.value", e, True)
            out["conds"].append({"indicatorNo": no, "op": op, "value": v})
    elif method == "TREND":
        if len(inds) != 1:
            e["indicators"] = "Limit Approach 모델은 지표 1개만 씁니다."
        elif inds[0]["sourceType"] not in ("WORD", "DB"):
            e["indicators.0.sourceType"] = "Limit Approach 모델은 워드 지표나 DB 값만 씁니다(값의 방향과 속도를 봅니다)."
        t = body.get("trend") or {}
        wt = "COUNT" if str(t.get("windowType") or "MINUTES").upper() == "COUNT" else "MINUTES"
        trend = {"windowType": wt,
                 "windowMin": _num(t.get("windowMin"), "trend.windowMin", e, wt == "MINUTES", 10, 1440, True) if wt == "MINUTES" else None,
                 "windowCount": _num(t.get("windowCount"), "trend.windowCount", e, wt == "COUNT", 3, 1440, True) if wt == "COUNT" else None,
                 "minPoints": _num(t.get("minPoints", 5), "trend.minPoints", e, True, 2, 1440, True)}
        # 최소 값 개수는 구간 안에 들어갈 수 있는 만큼만(10분 주기면 60분 구간에 최대 60개 — 분 단위 상한)
        cap = trend["windowMin"] if wt == "MINUTES" else trend["windowCount"]
        if trend["minPoints"] is not None and cap is not None and trend["minPoints"] > cap:
            e["trend.minPoints"] = (f"최소 데이터 수는 변화 구간({cap}분) 이하로 넣으세요." if wt == "MINUTES"
                                    else f"최소 데이터 수는 변화 구간({cap}개) 이하로 넣으세요.")
        ms = t.get("minSlope")
        trend["minSlope"] = _num(0 if ms is None or str(ms).strip() == "" else ms, "trend.minSlope", e, True, 0, 1e9)
        trend.update(_trend_basis(t, inds, tags, basis, e))
        trend["unit"] = str(t.get("unit") or "").strip()[:20] or None    # 12-28 파트 2 — 감시 값 단위(화면·알림 문장 표시용, 추가만)
        out["trend"] = trend
    elif method == "ISOLATION":
        for i, d in enumerate(inds):
            if d["sourceType"] == "ALARM":
                e[f"indicators.{i}.sourceType"] = "격리 모델에는 알람 지표를 넣을 수 없습니다."
        p = body.get("iso") or {}
        out["iso"] = {k: _num(p.get(k, ISO_DEFAULTS[k]), f"iso.{k}", e, True, *ISO_RANGE[k], True) for k in ISO_DEFAULTS}

    ths = []
    for i, t in enumerate([] if method == "RULE" and rule_type == "DOWNTIME" else body.get("thresholds") or []):   # 비가동 감지는 단계 없음
        lv = str(t.get("level") or "").upper()
        if lv not in dict(dc.LEVELS):
            continue
        op = str(t.get("op") or "").strip()
        if not op and method == "RULE" and rule_type in ("SETPOINT", "PROGRESS"):
            op = ">=" if rule_type == "SETPOINT" else ">"      # 12-28 파트 3 — 비교는 서버가 정한다(차이 ≥ / 여유 초과 >)
        v = t.get("value")
        if (v is None or str(v).strip() == "") and not op:
            continue
        if op not in dc.OPS:
            e[f"thresholds.{lv}.op"] = "비교를 고르세요."
        val = _num(v, f"thresholds.{lv}.value", e, True)
        if method == "ISOLATION" and val is not None and not 0 <= val <= 1:
            e[f"thresholds.{lv}.value"] = "점수 기준은 0 이상 1 이하로 넣으세요."
        ths.append({"level": lv, "op": op, "value": val})
    if not any(k.startswith("thresholds.") for k in e):
        # ✅ 2026-12-24 추세 = 단계마다 "남은 시간 N시간 M분 이내" 하나, 3단계 모두 필수, 0 < 심각 < 경고 < 주의
        if method == "RULE" and (out.get("rule") or {}).get("ruleType") == "SETPOINT":
            ths = [{**t, "op": ">="} for t in ths]      # 차이 ≥ N (비교는 고르지 않는다)
            msg = dc.setpoint_threshold_error(ths, out["rule"].get("tol"))
        elif method == "RULE" and (out.get("rule") or {}).get("ruleType") == "PATTERN":
            ths, msg = [], None      # 단계 기준은 감시 항목마다(rule.items[].th)
        elif method == "RULE" and (out.get("rule") or {}).get("ruleType") == "PROGRESS":
            ths = [{**t, "op": ">"} for t in ths]       # 설정시간 + 여유 N분 초과
            msg = dc.progress_threshold_error(ths)
        else:
            msg = dc.trend_threshold_error(ths) if method == "TREND" else dc.threshold_order_error(ths)
        if msg:
            e["thresholds"] = msg
    out["thresholds"] = ths
    if e:
        raise DetError(400, "validation", "입력값을 확인하세요.", e)
    return out


def _rule_setpoint(r: dict, inds: list, tags: dict, units: dict, e: dict) -> dict:
    """12-28 파트 3 R1 — 감시 값(워드 지표 1개) vs 설정값 태그 ± 허용폭"""
    if len(inds) != 1:
        e["indicators"] = "설정값 비교는 감시 값(워드) 1개만 씁니다."
    elif inds[0]["sourceType"] != "WORD":
        e["indicators.0.sourceType"] = "설정값 비교의 감시 값은 워드 주소만 됩니다."
    elif inds[0]["aggMethod"] in ("DEV_MEAN", "STD", "SLOPE"):
        e["indicators.0.aggMethod"] = "감시 값은 평균·최솟값·최댓값·마지막 값 중에서 고르세요."
    watch = inds[0]["address"] if inds else None
    sa = str(r.get("setAddr") or "").strip().upper() or None
    if not sa or sa not in tags or tag_kind(tags[sa]) != "WORD":
        e["rule.setAddr"] = "설정값 태그(수집 중인 워드 주소)를 고르세요."
    elif sa == watch:
        e["rule.setAddr"] = "감시 값과 다른 주소를 고르세요."
    tol = r.get("tol")
    tol = _num(0 if tol is None or str(tol).strip() == "" else tol, "rule.tol", e, True, 0, 1e9)
    sm = r.get("stableMin")
    sm = _num(10 if sm is None or str(sm).strip() == "" else sm, "rule.stableMin", e, True, 0, STABLE_MAX, True)
    # 단위 — 수집기 설비 파라미터 표(temp-points)에 단위가 둘 다 있을 때만 비교. 값은 수집기가 배율을 적용한 공학값이다
    uw, us = (units.get(watch) or {}).get("unit"), (units.get(sa) or {}).get("unit")
    kw, ks = (units.get(watch) or {}).get("kind"), (units.get(sa) or {}).get("kind")
    if "rule.setAddr" not in e and ((uw and us and uw != us) or (kw and ks and kw != ks and "ETC" not in (kw, ks))):
        e["rule.setAddr"] = f"감시 값({uw or kw})과 설정값({us or ks})의 단위가 달라 비교할 수 없습니다."
    unit = str(r.get("unit") or "").strip()[:20] or uw or us or None
    return {"ruleType": "SETPOINT", "setAddr": sa, "tol": tol, "stableMin": sm, "unit": unit,
            "unitKnown": bool(uw and us)}


def _rule_progress(r: dict, inds: list, tags: dict, units: dict, e: dict) -> dict:
    """12-28 파트 3 R2 — 진행 비트(지표 1개, 비트) + 설정시간 워드(분) + 끊김 이어 붙이기 + 도달 확인(선택)"""
    if len(inds) != 1:
        e["indicators"] = "진행 비트 조건은 진행 비트 1개만 씁니다."
    elif inds[0]["sourceType"] != "BIT":
        e["indicators.0.sourceType"] = "진행 비트 조건의 지표는 비트 주소(승온·강온 진행 비트)입니다."

    def word(key, msg, need=True):
        a = str(r.get(key) or "").strip().upper() or None
        if (need or a) and (not a or a not in tags or tag_kind(tags[a]) != "WORD"):
            e[f"rule.{key}"] = msg
        return a
    st = word("setTimeAddr", "설정시간 태그(수집 중인 워드, 분)를 고르세요.")
    gap = r.get("gapMin")
    gap = _num(2 if gap is None or str(gap).strip() == "" else gap, "rule.gapMin", e, True, 0, 60)
    pv = word("arrivePv", "도달 확인에 쓸 감시 값(워드)을 고르세요.", False)
    sv = word("arriveSv", "도달 확인에 쓸 목표 값(워드)을 고르세요.", False)
    if bool(pv) != bool(sv):
        e["rule.arriveSv" if pv else "rule.arrivePv"] = "도달 확인은 감시 값과 목표 값을 둘 다 고르세요(안 쓰면 둘 다 비움)."
    tol = r.get("tol")
    tol = _num(0 if tol is None or str(tol).strip() == "" else tol, "rule.tol", e, True, 0, 1e9)
    lv = str(r.get("arriveLevel") or "CAUTION").upper()
    if lv not in dict(dc.LEVELS):
        e["rule.arriveLevel"] = "도달 실패 단계를 고르세요."
    up, us = (units.get(pv) or {}).get("unit"), (units.get(sv) or {}).get("unit")
    if pv and sv and up and us and up != us and "rule.arriveSv" not in e:
        e["rule.arriveSv"] = f"감시 값({up})과 목표 값({us})의 단위가 달라 비교할 수 없습니다."
    return {"ruleType": "PROGRESS", "setTimeAddr": st, "gapMin": gap, "arrivePv": pv, "arriveSv": sv, "tol": tol,
            "arriveLevel": lv, "unit": up or us or None}


def _rule_downtime(r: dict, inds: list, e: dict) -> dict:
    """12-29 파트 5 — 비가동 감지: 비트 신호 1~10개(신호마다 ON/OFF일 때 비가동) · 결합 · 최소 지속 · 병합 간격 · 종료 유지 · 계획 정지 시간대"""
    if not 1 <= len(inds) <= MAX_DT_SIGNALS:
        e["indicators"] = f"비가동 신호(비트)를 1~{MAX_DT_SIGNALS}개 고르세요."
    elif any(d["sourceType"] != "BIT" for d in inds):
        e["indicators"] = "비가동 신호는 비트 주소만 고를 수 있습니다."
    raw = r.get("signals") if isinstance(r.get("signals"), list) else []
    sigs = []
    for i, d in enumerate(inds[:MAX_DT_SIGNALS]):
        s = raw[i] if i < len(raw) and isinstance(raw[i], dict) else {}
        w = str(s.get("when") or "").upper()
        if w not in dc.DT_WHEN:
            e[f"rule.signals.{i}.when"] = "비가동 조건(ON일 때/OFF일 때)을 고르세요."
        sigs.append({"address": d["address"], "label": d["label"], "when": w or None})
    cb = str(r.get("combine") or "OR").upper()
    if cb not in dc.DT_COMBINE:
        e["rule.combine"] = "여러 신호 결합 방식을 고르세요."

    def n(key, dflt, lo, hi):
        v = r.get(key)
        return _num(dflt if v is None or str(v).strip() == "" else v, f"rule.{key}", e, True, lo, hi, True)
    out = {"ruleType": "DOWNTIME", "signals": sigs, "combine": cb, "minMin": n("minMin", 5, 1, 240),
           "mergeMin": n("mergeMin", 10, 0, 240), "endMin": n("endMin", 3, 0, 60), "plans": []}
    plans = r.get("plans") if isinstance(r.get("plans"), list) else []
    if len(plans) > MAX_DT_PLANS:
        e["rule.plans"] = f"계획 정지 시간대는 최대 {MAX_DT_PLANS}개입니다."
    for i, p in enumerate(plans[:MAX_DT_PLANS]):
        k = f"rule.plans.{i}"
        try:
            days = sorted({int(x) for x in p.get("days") or []})
        except (TypeError, ValueError):
            days = [-1]
        if not days or any(not 0 <= x <= 6 for x in days):
            e[f"{k}.days"] = "요일을 하나 이상 고르세요."
        f, to = dc.hm_min(p.get("from")), dc.hm_min(p.get("to"))
        if f is None or f == 1440:
            e[f"{k}.from"] = "시작 시각을 00:00 형식으로 넣으세요."
        if to is None or to == 0 and f == 0:
            e[f"{k}.to"] = "끝 시각을 00:00 형식으로 넣으세요(하루 전체는 00:00~24:00)."
        elif f is not None and f == to:
            e[f"{k}.to"] = "시작과 끝 시각이 같습니다."
        out["plans"].append({"days": days, "from": str(p.get("from") or "").strip(), "to": str(p.get("to") or "").strip()})
    return out


def _rule_pattern(r: dict, inds: list, tags: dict, units: dict, pcols: dict, e: dict) -> dict:
    """12-28 파트 3 R3 — 감시 항목(지표 i = 항목 i 의 감시 값) × 설정값 출처(패턴 DB 칸 / PLC 태그) ± 허용폭 · 항목별 단계 기준"""
    raw = r.get("items") or []
    if not raw:
        e["rule.items"] = "감시 항목을 하나 이상 넣으세요."
    if len(raw) > MAX_PATTERN_ITEMS:
        e["rule.items"] = f"감시 항목은 최대 {MAX_PATTERN_ITEMS}개입니다."
    if len(inds) != len(raw[:MAX_PATTERN_ITEMS]) or any(d["sourceType"] != "WORD" for d in inds):
        e.setdefault("rule.items", "항목마다 감시 값(워드 주소)을 고르세요.")
    items = []
    for i, it in enumerate(raw[:MAX_PATTERN_ITEMS]):
        k = f"rule.items.{i}"
        label = str(it.get("label") or "").strip()[:50]
        if not label:
            e[f"{k}.label"] = "항목 이름을 넣으세요."
        src = str(it.get("source") or "PATTERN").upper()
        col = sv = None
        if src == "PATTERN":
            col = str(it.get("col") or "").strip().lower() or None
            if not col or col not in pcols:
                e[f"{k}.col"] = "패턴 값 칸을 고르세요."
        elif src == "TAG":
            sv = str(it.get("svAddr") or "").strip().upper() or None
            if not sv or sv not in tags or tag_kind(tags[sv]) != "WORD":
                e[f"{k}.svAddr"] = "설정값 태그(수집 중인 워드)를 고르세요."
        else:
            e[f"{k}.source"] = "설정값 출처를 고르세요."
        tol = it.get("tol")
        tol = _num(0 if tol is None or str(tol).strip() == "" else tol, f"{k}.tol", e, True, 0, 1e9)
        th = {}
        for lv, nm in dc.LEVELS:
            v = (it.get("th") or {}).get(lv)
            if v is None or str(v).strip() == "":
                continue
            th[lv] = _num(v, f"{k}.th.{lv}", e, True, 0.0000001, 1e9)
        if not th:
            e[f"{k}.th"] = "주의·경고·심각 중 하나 이상에 차이 기준을 넣으세요."
        elif not any(key.startswith(f"{k}.") for key in e):
            msg = dc.setpoint_threshold_error([{"level": lv, "value": v} for lv, v in th.items()], tol)
            if msg:
                e[f"{k}.th"] = msg
        watch = inds[i]["address"] if i < len(inds) else None
        uw = (units.get(watch) or {}).get("unit")
        us = (pcols.get(col) or {}).get("col_unit") if col else (units.get(sv) or {}).get("unit")
        if uw and us and uw != us and f"{k}.col" not in e and f"{k}.svAddr" not in e:
            e[f"{k}.{'col' if col else 'svAddr'}"] = f"감시 값({uw})과 설정값({us})의 단위가 달라 비교할 수 없습니다."
        items.append({"label": label, "watch": watch, "source": src, "col": col, "svAddr": sv, "tol": tol, "th": th,
                      "unit": uw or us or None})
    wait = r.get("waitMin")
    wait = _num(60 if wait is None or str(wait).strip() == "" else wait, "rule.waitMin", e, True, 0, 1440, True)
    return {"ruleType": "PATTERN", "items": items, "waitMin": wait}


# =============================================
# 12-29 파트 5 3단계 — 비가동 이력 (bot_prc_downtime). 시스템은 INSERT 와 종료 시각 갱신만 한다(사람 입력 칸은 건드리지 않음)
# =============================================
DT_STATUS = {"AUTO": "자동 감지", "CONFIRMED": "확인됨", "PLANNED": "계획 정지", "NOT_DT": "비가동 아님"}
DT_RECOVER_H = 24      # 서버가 꺼져 있던 사이 끝난 비가동도 이 시간 안이면 기록한다(같은 건은 유일 키로 한 번만)


def downtime_rows(target_id, since) -> list:
    return _q(f"""SELECT dt_id, model_id, started_at, ended_at, status FROM {SCHEMA}.bot_prc_downtime
                  WHERE target_id = :t AND (started_at >= :s OR ended_at IS NULL OR ended_at >= :s) ORDER BY started_at""",
              {"t": target_id, "s": since})


def insert_downtime(row: dict) -> Optional[int]:
    """같은 (PLC, 시작 시각)이 있으면 넣지 않는다 → 새 id 또는 None"""
    with _tx() as conn:
        r = _exec(conn, f"""INSERT IGNORE INTO {SCHEMA}.bot_prc_downtime
                  (model_id, target_id, fac_code, started_at, ended_at, signal_json, status, plan_cand_yn, created_at, updated_at)
                  VALUES (:m, :t, :f, :s, :e, :j, 'AUTO', :p, NOW(), NOW())""", row)
        return r.lastrowid if r.rowcount else None


def set_downtime_end(dt_id, ended_at) -> None:
    """감지된 비가동의 종료 시각만 갱신(다시 시작해 이어지면 NULL 로 되돌림) — 요청서의 UPDATE 예외 1"""
    with _tx() as conn:
        _exec(conn, f"UPDATE {SCHEMA}.bot_prc_downtime SET ended_at = :e, updated_at = NOW() WHERE dt_id = :i",
              {"e": ended_at, "i": dt_id})


# ---- 12-29 파트 5 4단계 — 비가동 이력 화면(목록·상세·사람 입력). 권한 sidebar.det_downtime(Java 중계가 확인) ----
DT_RESULTS = {"SOLVED": "해결", "UNSOLVED": "미해결"}
DT_ACTIONS = {"CONFIRM": "확인", "PLANNED": "계획 정지", "NOT_DT": "비가동 아님", "EDIT": "수정"}
DT_CAUSE_GROUP = "DT_CAUSE"
DT_TEXT_MAX = 2000
_DT_HUMAN = ("status", "cause_code", "action_text", "result_code", "input_by", "confirmed_at")


def downtime_causes(all_=False) -> list:
    """원인 분류 — 공통코드 그룹 DT_CAUSE(공통코드 관리에서 고침)"""
    rows = _q(f"""SELECT code_value, code_name, use_yn FROM {SCHEMA}.bot_mst_comm_code_comment WHERE group_code = :g
                  ORDER BY sort_order, id""", {"g": DT_CAUSE_GROUP})
    return [{"code": r["code_value"], "name": r["code_name"], "useYn": r.get("use_yn") or "Y"}
            for r in rows if all_ or (r.get("use_yn") or "Y") == "Y"]


def downtime_meta() -> dict:
    plcs_ = _q(f"""SELECT DISTINCT d.target_id, p.plc_name FROM {SCHEMA}.bot_prc_downtime d
                   LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = d.target_id
                   UNION SELECT m.plc_code, p.plc_name FROM {SCHEMA}.bot_ai_model m LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = m.plc_code
                   WHERE m.det_yn = 'Y' AND m.del_token = 0 AND JSON_UNQUOTE(JSON_EXTRACT(m.params_json, '$.rule.ruleType')) = 'DOWNTIME'""")
    seen, items = set(), []
    for r in plcs_:
        if r["target_id"] and r["target_id"] not in seen:
            seen.add(r["target_id"])
            items.append({"plcCode": r["target_id"], "plcName": r.get("plc_name") or r["target_id"]})
    return {"plcs": items, "causes": downtime_causes(), "statuses": [{"code": k, "name": v} for k, v in DT_STATUS.items()],
            "results": [{"code": k, "name": v} for k, v in DT_RESULTS.items()], "maxDays": LIST_MAX_DAYS}


def _dt_item(r, causes) -> dict:
    try:
        sig = json.loads(r.get("signal_json") or "[]")
    except ValueError:
        sig = []
    end = r.get("ended_at")
    mins = int(((end or datetime.now()) - r["started_at"]).total_seconds() // 60)
    st = r["status"]
    return {"dtId": r["dt_id"], "modelId": r["model_id"], "modelName": r.get("model_name"), "plcCode": r["target_id"],
            "plcName": r.get("plc_name") or r["target_id"], "facCode": r.get("fac_code"),
            "startedAt": _s(r["started_at"]), "endedAt": _s(end), "minutes": mins, "ongoing": end is None,
            "signals": sig, "status": st, "statusName": DT_STATUS.get(st, st), "planCand": r.get("plan_cand_yn") == "Y",
            "entered": st != "AUTO", "causeCode": r.get("cause_code"), "causeName": causes.get(r.get("cause_code")) or r.get("cause_code"),
            "actionText": r.get("action_text"), "resultCode": r.get("result_code"), "resultName": DT_RESULTS.get(r.get("result_code")),
            "inputBy": r.get("input_by"), "confirmedAt": _s(r.get("confirmed_at"))}


def downtime_list(frm=None, to=None, plc=None, status=None, unentered=None) -> dict:
    """비가동 목록 — 기간(시작 시각 기준, 진행 중인 건은 늘 포함) · 설비 · 상태 · 미입력만. 미입력(종료됐는데 자동 감지 그대로) 건이 위"""
    e = {}
    b = parse_dt(to, "to", e) if to else datetime.now()
    a = parse_dt(frm, "from", e) if frm else b - timedelta(days=7)
    if e:
        raise DetError(400, "validation", "조회 기간을 확인하세요.", e)
    if a >= b:
        raise DetError(400, "validation", "시작은 끝보다 앞이어야 합니다.", {"from": "시작은 끝보다 앞이어야 합니다."})
    if (b - a).days > LIST_MAX_DAYS:
        raise DetError(400, "validation", f"조회 기간은 최대 {LIST_MAX_DAYS}일입니다.", {"from": f"최대 {LIST_MAX_DAYS}일"})
    where, prm = ["((d.started_at >= :a AND d.started_at <= :b) OR (d.ended_at IS NULL AND d.started_at <= :b))"], {"a": a, "b": b}
    if plc:
        where.append("d.target_id = :p")
        prm["p"] = str(plc).strip()[:80]
    if status:
        st = str(status).upper()
        if st not in DT_STATUS:
            raise DetError(400, "validation", "상태를 확인하세요.", {"status": "상태를 확인하세요."})
        where.append("d.status = :st")
        prm["st"] = st
    if str(unentered or "").upper() in ("Y", "1", "TRUE"):
        where.append("d.status = 'AUTO'")
    rows = _q(f"""SELECT d.*, m.model_name, p.plc_name FROM {SCHEMA}.bot_prc_downtime d
                  LEFT JOIN {SCHEMA}.bot_ai_model m ON m.model_id = d.model_id
                  LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = d.target_id
                  WHERE {' AND '.join(where)} ORDER BY d.started_at DESC LIMIT 2000""", prm)
    causes = {c["code"]: c["name"] for c in downtime_causes(True)}
    items = [_dt_item(r, causes) for r in rows]
    # 미입력(끝났는데 자동 감지) → 진행 중(자동 감지) → 입력된 건, 같은 묶음 안에서는 최근 시작 먼저
    rank = lambda x: 0 if (not x["entered"] and not x["ongoing"]) else 1 if not x["entered"] else 2
    items.sort(key=rank)      # SQL 이 이미 최근 시작순 — 안정 정렬로 묶음 순서만 바꾼다
    return {"items": items, "total": len(items), "unentered": sum(1 for x in items if rank(x) == 0)}


def downtime_detail(dt_id) -> dict:
    try:
        i = int(dt_id)
    except (TypeError, ValueError):
        raise DetError(400, "validation", "기록 번호를 확인하세요.")
    rows = _q(f"""SELECT d.*, m.model_name, p.plc_name FROM {SCHEMA}.bot_prc_downtime d
                  LEFT JOIN {SCHEMA}.bot_ai_model m ON m.model_id = d.model_id
                  LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = d.target_id WHERE d.dt_id = :i""", {"i": i})
    if not rows:
        raise DetError(404, "not_found", "비가동 기록을 찾을 수 없습니다.")
    causes = {c["code"]: c["name"] for c in downtime_causes(True)}
    hist = []
    for h in _q(f"SELECT * FROM {SCHEMA}.bot_prc_downtime_hist WHERE dt_id = :i ORDER BY changed_at DESC, hist_id DESC", {"i": i}):
        try:
            bf, af = json.loads(h.get("before_json") or "{}"), json.loads(h.get("after_json") or "{}")
        except ValueError:
            bf, af = {}, {}
        hist.append({"histId": h["hist_id"], "action": h["action"], "actionName": DT_ACTIONS.get(h["action"], h["action"]),
                     "changedBy": h.get("changed_by"), "changedAt": _s(h["changed_at"]), "changes": _dt_changes(bf, af, causes)})
    return {"item": _dt_item(rows[0], causes), "history": hist}


def _dt_changes(bf: dict, af: dict, causes: dict) -> list:
    names = {"status": "상태", "cause_code": "원인 분류", "action_text": "조치 내용", "result_code": "조치 결과"}
    show = {"status": lambda v: DT_STATUS.get(v, v), "cause_code": lambda v: causes.get(v, v), "result_code": lambda v: DT_RESULTS.get(v, v)}
    out = []
    for k, nm in names.items():
        if bf.get(k) != af.get(k):
            f = show.get(k, lambda v: v)
            out.append({"field": nm, "before": f(bf.get(k)) if bf.get(k) else None, "after": f(af.get(k)) if af.get(k) else None})
    return out


def check_downtime_input(body: dict, cur: dict, causes: set) -> dict:
    """사람 입력 검증(순수) → 바꿀 값 {status, cause_code, action_text, result_code}. 오류면 DetError(400, fields)"""
    act = str(body.get("action") or "").upper()
    if act not in DT_ACTIONS:
        raise DetError(400, "validation", "동작을 확인하세요.", {"action": "동작을 확인하세요."})
    e = {}
    cause = str(body.get("causeCode") or "").strip()[:50] or None
    text = str(body.get("actionText") or "").strip() or None
    res = str(body.get("resultCode") or "").strip().upper() or None
    if text and len(text) > DT_TEXT_MAX:
        e["actionText"] = f"조치 내용은 {DT_TEXT_MAX}자 이하입니다."
    if cause and cause not in causes:
        e["causeCode"] = "원인 분류 목록에 없는 값입니다."
    if res and res not in DT_RESULTS:
        e["resultCode"] = "조치 결과를 고르세요."
    status = {"CONFIRM": "CONFIRMED", "PLANNED": "PLANNED", "NOT_DT": "NOT_DT", "EDIT": cur.get("status")}[act]
    if act == "EDIT" and status == "AUTO":
        e["action"] = "아직 확인하지 않은 건입니다. [확인] / [계획 정지] / [비가동 아님] 중 하나를 누르세요."
    if status == "CONFIRMED":
        if not cause:
            e["causeCode"] = "원인 분류를 고르세요."
        if not res:
            e["resultCode"] = "조치 결과(해결/미해결)를 고르세요."
    if e:
        raise DetError(400, "validation", "입력값을 확인하세요.", e)
    return {"status": status, "cause_code": cause, "action_text": text, "result_code": res if status == "CONFIRMED" else res}


def save_downtime_input(body: dict, user) -> dict:
    """사람 입력 — 상태·원인·조치·결과 저장 + 수정 이력 한 줄(요청서의 UPDATE 예외 2). 감지가 쓰는 종료 시각은 건드리지 않는다"""
    try:
        i = int(body.get("dtId"))
    except (TypeError, ValueError):
        raise DetError(400, "validation", "기록 번호를 확인하세요.")
    rows = _q(f"SELECT * FROM {SCHEMA}.bot_prc_downtime WHERE dt_id = :i", {"i": i})
    if not rows:
        raise DetError(404, "not_found", "비가동 기록을 찾을 수 없습니다.")
    cur = rows[0]
    new = check_downtime_input(body, cur, {c["code"] for c in downtime_causes()} | ({cur["cause_code"]} if cur.get("cause_code") else set()))
    before = {k: cur.get(k) for k in ("status", "cause_code", "action_text", "result_code")}
    if all(before[k] == new[k] for k in before):
        return {"item": downtime_detail(i)["item"], "changed": False}
    act = str(body.get("action")).upper()
    with _tx() as conn:
        _exec(conn, f"""UPDATE {SCHEMA}.bot_prc_downtime SET status = :s, cause_code = :c, action_text = :t, result_code = :r,
                        input_by = :u, confirmed_at = CASE WHEN :first = 1 THEN NOW() ELSE confirmed_at END, updated_at = NOW()
                        WHERE dt_id = :i""",
              {"s": new["status"], "c": new["cause_code"], "t": new["action_text"], "r": new["result_code"], "u": user,
               "first": 1 if (cur["status"] == "AUTO" or cur.get("confirmed_at") is None or new["status"] != cur["status"]) else 0, "i": i})
        _exec(conn, f"""INSERT INTO {SCHEMA}.bot_prc_downtime_hist (dt_id, action, before_json, after_json, changed_by, changed_at)
                        VALUES (:i, :a, :b, :f, :u, NOW())""",
              {"i": i, "a": act if cur["status"] == "AUTO" or act != "EDIT" else "EDIT",
               "b": json.dumps(before, ensure_ascii=False, default=str), "f": json.dumps(new, ensure_ascii=False, default=str), "u": user})
    return {"item": downtime_detail(i)["item"], "changed": True}


def downtime_confirmed(plc, limit=20) -> dict:
    """5단계 준비 — 같은 설비의 '확인됨' 기록 최근순(읽기 전용, 이후 현장 조치 지원 프롬프트창 재료)"""
    try:
        n = max(1, min(100, int(limit or 20)))
    except (TypeError, ValueError):
        n = 20
    rows = _q(f"""SELECT d.*, m.model_name, p.plc_name FROM {SCHEMA}.bot_prc_downtime d
                  LEFT JOIN {SCHEMA}.bot_ai_model m ON m.model_id = d.model_id
                  LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = d.target_id
                  WHERE d.target_id = :p AND d.status = 'CONFIRMED' ORDER BY d.started_at DESC LIMIT {n}""", {"p": str(plc or "").strip()[:80]})
    causes = {c["code"]: c["name"] for c in downtime_causes(True)}
    return {"items": [_dt_item(r, causes) for r in rows]}


def pattern_cols(plc_code) -> dict:
    """패턴 규칙 설정값 출처 — 이 PLC 설비의 패턴 값 칸 [{col, label, unit}] (bot_mst_pattern_comment, 읽기만)"""
    fac = plc_fac(plc_code)
    cm = _pattern_comments(fac)
    items = [{"col": k, "label": v.get("col_comment") or k, "unit": v.get("col_unit") or ""} for k, v in sorted(cm.items())]
    return {"facCode": fac, "items": items}


def works_between(fac, frm, to) -> list:
    """작업 기록 → [{lotNo, ptrnCode, strt(epoch), end(epoch|None)}] (읽기만)"""
    rows = _q(f"""SELECT lot_no, ptrn_code, work_strt, work_end FROM {SCHEMA}.bot_prc_work
                  WHERE fac_code = :f AND work_strt <= :b AND (work_end IS NULL OR work_end > :a) ORDER BY work_strt""",
              {"f": fac, "a": frm, "b": to})
    return [{"lotNo": r["lot_no"], "ptrnCode": r["ptrn_code"], "strt": dc.ts(r["work_strt"]),
             "end": dc.ts(r["work_end"]) if r["work_end"] is not None else None} for r in rows if r["work_strt"] is not None]


def pattern_values(fac, codes) -> dict:
    return _pattern_rows(fac, codes)


def ended_works(fac, frm, to) -> list:
    rows = _q(f"""SELECT lot_no, ptrn_code, work_strt, work_end FROM {SCHEMA}.bot_prc_work
                  WHERE fac_code = :f AND work_end IS NOT NULL AND work_end > :a AND work_end <= :b ORDER BY work_end""",
              {"f": fac, "a": frm, "b": to})
    return [r for r in rows if r["work_strt"] is not None and r["lot_no"]]


def pattern_run_exists(model_id, lot_no, started_at) -> bool:
    return bool(_q(f"""SELECT run_id FROM {SCHEMA}.bot_det_pattern_run WHERE model_id = :m AND lot_no = :l AND started_at = :s""",
                   {"m": model_id, "l": lot_no, "s": started_at}))


def save_pattern_run(row: dict) -> Optional[int]:
    """운전 1회 결과 INSERT — 같은 운전(모델·LOT·시작 시각)은 유일 키로 한 번만(INSERT IGNORE). 새로 넣었으면 run_id"""
    with _tx() as conn:
        r = _exec(conn, f"""INSERT IGNORE INTO {SCHEMA}.bot_det_pattern_run
                  (model_id, target_id, fac_code, lot_no, ptrn_code, started_at, ended_at, overall_level, worst_item, worst_dev,
                   items_json, note, alert_id, created_at)
                  VALUES (:m, :t, :f, :l, :p, :s, :e, :o, :wi, :wd, :j, :n, :a, NOW())""", row)
        return r.lastrowid if r.rowcount else None


def pattern_runs(frm=None, to=None, plc=None, ptrn=None, level=None, model_id=None) -> dict:
    """패턴 운전 결과 목록 + 패턴별 모아 보기 (조회 기간 최대 LIST_MAX_DAYS)"""
    e = {}
    b = parse_dt(to, "to", e) if to else datetime.now()
    a = parse_dt(frm, "from", e) if frm else b - timedelta(days=7)
    if e:
        raise DetError(400, "validation", "조회 기간을 확인하세요.", e)
    if (b - a).days > LIST_MAX_DAYS:
        raise DetError(400, "validation", f"조회 기간은 최대 {LIST_MAX_DAYS}일입니다.", {"from": f"최대 {LIST_MAX_DAYS}일"})
    where, prm = ["r.started_at >= :a", "r.started_at <= :b"], {"a": a, "b": b}
    if plc:
        where.append("m.plc_code = :plc")
        prm["plc"] = plc
    if ptrn:
        where.append("r.ptrn_code = :p")
        prm["p"] = str(ptrn).strip()[:50]
    if level:
        where.append("r.overall_level = :lv")
        prm["lv"] = str(level).upper()[:10]
    if model_id:
        where.append("r.model_id = :mid")
        prm["mid"] = int(model_id)
    rows = _q(f"""SELECT r.*, m.model_name, m.plc_code, p.plc_name FROM {SCHEMA}.bot_det_pattern_run r
                  JOIN {SCHEMA}.bot_ai_model m ON m.model_id = r.model_id
                  LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = m.plc_code
                  WHERE {' AND '.join(where)} ORDER BY r.started_at DESC LIMIT 1000""", prm)
    items, by = [], {}
    for r in rows:
        try:
            its = json.loads(r.get("items_json") or "[]")
        except ValueError:
            its = []
        took = int((r["ended_at"] - r["started_at"]).total_seconds() // 60)
        lv = r["overall_level"]
        items.append({"runId": r["run_id"], "modelId": r["model_id"], "modelName": r["model_name"], "plcName": r.get("plc_name") or r["plc_code"],
                      "facCode": r["fac_code"], "lotNo": r["lot_no"], "ptrnCode": r.get("ptrn_code"), "startedAt": _s(r["started_at"]),
                      "endedAt": _s(r["ended_at"]), "minutes": took, "level": lv, "levelName": dc.RUN_LEVEL_NAMES.get(lv, lv),
                      "worstItem": r.get("worst_item"), "worstDev": r.get("worst_dev"), "items": its, "note": r.get("note"),
                      "alertId": r.get("alert_id")})
        g = by.setdefault(r.get("ptrn_code") or "-", {"ptrnCode": r.get("ptrn_code") or "-", "runs": 0, "levels": {}, "minutes": [], "items": {}})
        g["runs"] += 1
        g["levels"][lv] = g["levels"].get(lv, 0) + 1
        g["minutes"].append(took)
        for it in its:
            if it.get("maxDev") is None:
                continue
            x = g["items"].setdefault(it["label"], {"label": it["label"], "unit": it.get("unit"), "devs": [], "outMin": 0})
            x["devs"].append(abs(float(it["maxDev"])))
            x["outMin"] += int(it.get("outMin") or 0)
    groups = []
    for g in sorted(by.values(), key=lambda x: (-x["runs"], x["ptrnCode"])):
        groups.append({"ptrnCode": g["ptrnCode"], "runs": g["runs"], "levels": g["levels"],
                       "notNormal": sum(v for k, v in g["levels"].items() if k in ("OBSERVE", "CAUTION", "WARNING")),
                       "avgMinutes": round(sum(g["minutes"]) / len(g["minutes"])) if g["minutes"] else None,
                       "items": [{"label": x["label"], "unit": x["unit"], "avgMaxDev": round(sum(x["devs"]) / len(x["devs"]), 3),
                                  "maxDev": round(max(x["devs"]), 3), "outMin": x["outMin"]} for x in g["items"].values()]})
    return {"from": _s(a), "to": _s(b), "total": len(items), "items": items, "byPattern": groups,
            "levels": [{"code": k, "name": v} for k, v in dc.RUN_LEVEL_NAMES.items()]}


async def tag_values(plc_code, address) -> dict:
    """화면 표시용 — {values: {주소: 값|None}, units: {주소: 단위}} (수집 중인 워드만, 최대 5개)"""
    from app.core.bigdata_client import get_bigdata_client
    _plc, tags = await collector_tags(plc_code)
    addrs = [a for a in dict.fromkeys(str(x).strip().upper() for x in str(address or "").split(","))
             if a and _ADDR.fullmatch(a) and a in tags][:5]
    vals = {}
    if addrs:
        client = get_bigdata_client()
        try:
            info = await client.find_plc(plc_code)
            got = ((await client.values(info["equipId"], addrs)).get("values") or {}) if info else {}
        except Exception:  # noqa: BLE001 — 지금 값은 보조 표시
            got = {}
        finally:
            await client.aclose()
        for a in addrs:
            v = (got.get(a) or got.get(a.lower()) or {}).get("value")
            try:
                vals[a] = float(v)
            except (TypeError, ValueError):
                vals[a] = None
    units = await tag_units(plc_code) if addrs else {}
    return {"values": vals, "units": {a: (units.get(a) or {}).get("unit") for a in addrs}}


async def tag_units(plc_code) -> dict:
    """수집기 설비 파라미터 표 → {주소: {unit, kind}} (PV·SV 주소 모두). 못 읽으면 {} — 단위 확인만 건너뛴다"""
    try:
        from app.core import temp_points as tp
        from app.core.bigdata_client import get_bigdata_client
        client = get_bigdata_client()
        try:
            info = await client.find_plc(plc_code)
        finally:
            await client.aclose()
        if not info:
            return {}
        pts = (await tp.list_points(equip_id=info["equipId"], values=False)).get("points") or []
    except Exception:  # noqa: BLE001 — 단위 확인은 보조 기능
        return {}
    out = {}
    for p in pts:
        u = {"unit": str(p.get("unitLabel") or "").strip() or None, "kind": str(p.get("kind") or "").upper() or None}
        for k in ("pvAddress", "svAddress"):
            a = str(p.get(k) or "").strip().upper()
            if a:
                out[a] = u
    return out


# =============================================
# 조회
# =============================================
def _model_rows(where, params):
    return _q(f"""SELECT m.*, p.plc_name FROM {SCHEMA}.bot_ai_model m
                  LEFT JOIN {SCHEMA}.bot_adm_plc p ON p.plc_code = m.plc_code
                  WHERE m.det_yn = 'Y' AND m.del_yn = 'N' {where}
                  ORDER BY m.model_id DESC""", params)


def _params(m) -> dict:
    try:
        return json.loads(m.get("params_json") or "{}") or {}
    except ValueError:
        return {}


def indicators_of(model_id) -> list:
    rows = _q(f"""SELECT * FROM {SCHEMA}.bot_det_indicator WHERE model_id = :m AND del_yn = 'N' ORDER BY sort_no, indicator_id""",
              {"m": model_id})
    return [{"indicatorId": r["indicator_id"], "sourceType": r["source_type"], "address": r.get("address"),
             "refAddress": r.get("ref_address"), "aggMethod": r["agg_method"], "aggWindowMin": int(r["agg_window_min"]),
             "label": r.get("label") or r.get("address") or "알람 전체"} for r in rows]


def conds_of(model_id, ver) -> list:
    if not ver:
        return []
    rows = _q(f"""SELECT * FROM {SCHEMA}.bot_det_rule_cond WHERE model_id = :m AND cond_ver = :v ORDER BY cond_no""",
              {"m": model_id, "v": ver})
    return [{"indicatorId": r["indicator_id"], "op": r["compare_op"], "value": float(r["cond_value"])} for r in rows]


def thresholds_of(model_id) -> list:
    rows = _q(f"""SELECT level_code, compare_op, th_value FROM {SCHEMA}.bot_ai_model_threshold
                  WHERE model_id = :m AND compare_op IS NOT NULL""", {"m": model_id})
    return [{"level": r["level_code"], "op": r["compare_op"], "value": r["th_value"]} for r in rows]


def periods_of(model_id) -> list:
    rows = _q(f"""SELECT * FROM {SCHEMA}.bot_det_normal_period WHERE model_id = :m ORDER BY start_at""", {"m": model_id})
    return [{"periodId": r["period_id"], "startAt": _s(r["start_at"]), "endAt": _s(r["end_at"]), "useYn": r["use_yn"],
             "memo": r.get("memo"), "updatedBy": r.get("updated_by") or r.get("created_by"),
             "updatedAt": _s(r.get("updated_at") or r.get("created_at"))} for r in rows]


def versions_of(model_id) -> list:
    rows = _q(f"""SELECT * FROM {SCHEMA}.bot_ai_model_version WHERE model_id = :m ORDER BY version_no DESC""", {"m": model_id})
    out = []
    for r in rows:
        try:
            feat = json.loads(r.get("features_text") or "{}")
        except ValueError:
            feat = {}
        out.append({"versionId": r["version_id"], "versionNo": r["version_no"], "status": r["status"],
                    "trainedRows": r.get("trained_rows"), "trainFrom": _s(r.get("train_from")), "trainTo": _s(r.get("train_to")),
                    "createdAt": _s(r.get("created_at")), "periodIds": r.get("normal_period_ids"),
                    "used": feat.get("used") or [], "excluded": feat.get("excluded") or [], "dist": feat.get("dist")})
    return out


def model_def(m) -> dict:
    """DB 행 → 판정 실행기·화면이 쓰는 정의"""
    p = _params(m)
    inds = indicators_of(m["model_id"])
    by_id = {d["indicatorId"]: d for d in inds}
    conds = conds_of(m["model_id"], p.get("condVer"))
    for c in conds:
        d = by_id.get(c["indicatorId"])
        c["label"] = d["label"] if d else f"지표 {c['indicatorId']}(삭제됨)"
        c["indicatorNo"] = inds.index(d) if d else None
    return {"modelId": m["model_id"], "method": m["algo_type"], "modelName": m["model_name"], "plcCode": m.get("plc_code"),
            "plcName": m.get("plc_name") or m.get("plc_code"), "targetId": m["target_id"], "description": m.get("description"),
            "useYn": m["use_yn"], "status": m["status"], "statusName": STATUS.get(m["status"], m["status"]),
            "state": {**STATE_DEFAULTS, **(p.get("state") or {})}, "alert": {**ALERT_DEFAULTS, **(p.get("alert") or {})},
            "trend": {**TREND_DEFAULTS, **(p.get("trend") or {})} if m["algo_type"] == "TREND" else None,
            "iso": {**ISO_DEFAULTS, **(p.get("iso") or {})} if m["algo_type"] == "ISOLATION" else None,
            "rule": {**RULE_DEFAULTS, **(p.get("rule") or {})} if m["algo_type"] == "RULE" else None,
            "createdAt": _s(m.get("created_at")),
            "condVer": p.get("condVer"), "indicators": inds, "conds": conds, "thresholds": thresholds_of(m["model_id"]),
            "updatedBy": m.get("updated_by") or m.get("created_by"), "updatedAt": _s(m.get("updated_at") or m.get("created_at"))}


def get_model(model_id) -> dict:
    rows = _model_rows("AND m.model_id = :id", {"id": model_id})
    if not rows:
        raise DetError(404, "not_found", "감지 모델을 찾을 수 없습니다.")
    return model_def(rows[0])


def active_models() -> list:
    """판정 실행기 대상 — 사용 중인 감지 모델 전부(격리는 학습 버전이 있어야 판정)"""
    return [model_def(m) for m in _model_rows("AND m.use_yn = 'Y' AND m.algo_type IN ('RULE','TREND','ISOLATION')", {})]


def list_models(method=None, q=None, use_yn=None, plc=None) -> dict:
    where, params = [], {}
    if method:
        where.append("AND m.algo_type = :a")
        params["a"] = str(method).upper()
    if use_yn in ("Y", "N"):
        where.append("AND m.use_yn = :u")
        params["u"] = use_yn
    if plc:
        where.append("AND m.plc_code = :p")
        params["p"] = plc
    if q:
        where.append("AND m.model_name LIKE :q")
        params["q"] = f"%{str(q)[:50]}%"
    rows = _model_rows(" ".join(where), params)
    ids = [r["model_id"] for r in rows]
    latest, opened, inds = {}, {}, {}
    if ids:
        names = ", ".join(f":i{i}" for i in range(len(ids)))
        ip = {f"i{i}": v for i, v in enumerate(ids)}
        for r in _q(f"""SELECT r.model_id, r.base_time, r.result_value, r.level_code, r.detail_text
                        FROM {SCHEMA}.bot_det_result r
                        JOIN {SCHEMA}.bot_ai_model m ON m.model_id = r.model_id AND m.target_id = r.target_id
                        JOIN (SELECT model_id, MAX(base_time) bt FROM {SCHEMA}.bot_det_result
                              WHERE model_id IN ({names}) AND base_time >= NOW() - INTERVAL 2 DAY GROUP BY model_id) x
                          ON x.model_id = r.model_id AND x.bt = r.base_time""", ip):
            latest[r["model_id"]] = r
        for r in _q(f"""SELECT model_id, level_code, peak_level FROM {SCHEMA}.bot_det_alert
                        WHERE model_id IN ({names}) AND closed_at IS NULL""", ip):
            # 알람별 알림이 여러 개 열려 있으면 가장 높은 단계를 보여 준다
            cur = opened.get(r["model_id"])
            if not cur or dc.RANK.get(r["level_code"], 0) > dc.RANK.get(cur["level_code"], 0):
                opened[r["model_id"]] = r
        for r in _q(f"""SELECT model_id, COUNT(*) c FROM {SCHEMA}.bot_det_indicator
                        WHERE model_id IN ({names}) AND del_yn = 'N' GROUP BY model_id""", ip):
            inds[r["model_id"]] = int(r["c"])
    items = []
    for i, r in enumerate(rows):
        lt, op = latest.get(r["model_id"]), opened.get(r["model_id"])
        items.append({"no": i + 1, "modelId": r["model_id"], "method": r["algo_type"], "methodName": dc.METHODS.get(r["algo_type"]),
                      "modelName": r["model_name"], "plcCode": r.get("plc_code"), "plcName": r.get("plc_name") or r.get("plc_code"),
                      "indicatorCount": inds.get(r["model_id"], 0), "useYn": r["use_yn"], "status": r["status"],
                      "statusName": STATUS.get(r["status"], r["status"]),
                      "lastBase": _s(lt["base_time"]) if lt else None, "lastValue": lt["result_value"] if lt else None,
                      "lastLevel": lt["level_code"] if lt else None, "lastDetail": lt["detail_text"] if lt else None,
                      "alertLevel": op["level_code"] if op else None,
                      "updatedBy": r.get("updated_by") or r.get("created_by"), "updatedAt": _s(r.get("updated_at") or r.get("created_at"))})
    return {"items": items, "total": len(items)}


def audits_of(model_id) -> list:
    rows = _q(f"""SELECT action, summary, changed_by, changed_at FROM {SCHEMA}.bot_ai_model_audit
                  WHERE model_id = :m ORDER BY audit_id DESC LIMIT 50""", {"m": model_id})
    return [{"action": r["action"], "summary": r["summary"], "changedBy": r.get("changed_by"), "changedAt": _s(r["changed_at"])}
            for r in rows]


def detail(model_id) -> dict:
    d = get_model(model_id)
    recent = _q(f"""SELECT base_time, calc_time, result_value, level_code, detail_text FROM {SCHEMA}.bot_det_result
                    WHERE model_id = :m AND target_id = :t AND base_time >= NOW() - INTERVAL 2 DAY ORDER BY base_time DESC LIMIT 36""",
                {"m": model_id, "t": d["targetId"]})
    # 알람별 판정 모델 — 최근 2일 알람별 결과(정상이 아니었던 때와 돌아온 때만 저장된다)
    per = _q(f"""SELECT target_id, base_time, result_value, level_code, detail_text FROM {SCHEMA}.bot_det_result
                 WHERE model_id = :m AND target_id <> :t AND base_time >= NOW() - INTERVAL 2 DAY
                 ORDER BY base_time DESC, target_id LIMIT 200""", {"m": model_id, "t": d["targetId"]}) if dc.split_alarm(d) else []
    names = target_names([r["target_id"] for r in per])
    return {"model": d, "splitAlarm": dc.split_alarm(d),
            "alarmRecent": [{"targetId": r["target_id"], "targetName": names.get(r["target_id"]), "baseTime": _s(r["base_time"]),
                             "value": r["result_value"], "level": r["level_code"], "detail": r["detail_text"]} for r in per],
            "periods": periods_of(model_id) if d["method"] == "ISOLATION" else [],
            "versions": versions_of(model_id) if d["method"] == "ISOLATION" else [], "audits": audits_of(model_id),
            "recent": [{"baseTime": _s(r["base_time"]), "calcTime": _s(r["calc_time"]), "value": r["result_value"],
                        "level": r["level_code"], "levelName": dc.LEVEL_NAMES.get(r["level_code"]), "detail": r["detail_text"]}
                       for r in recent]}


# =============================================
# 저장 / 삭제
# =============================================
def _trend_basis(t: dict, inds: list, tags: dict, basis: Optional[dict], e: dict) -> dict:
    """2026-12-23 추세 기준 검증 — 감시 값이 어떤 기준 범위 안에 있어야 하는지. 기준 종류에 따라 필요한 칸만 남긴다."""
    raw = t.get("basis")
    b = "FIXED" if raw is None else str(raw).strip().upper()     # 키가 없으면 예전 모델(직접 입력), 빈 값이면 아직 안 고름
    if b not in dc.BASIS:
        e["trend.basis"] = "상·하한을 고르세요."
        b = "FIXED"
    out = {"basis": b, "limitHi": None, "limitLo": None, "patternType": None, "patternLo": None, "patternHi": None,
           "patternCol": None, "specKey": None, "setAddr": None, "tolLo": None, "tolHi": None, "basisLabel": dc.BASIS[b]}
    if b != "FIXED" and any(d.get("aggMethod") == "DEV_MEAN" for d in inds):
        e["indicators.0.aggMethod"] = "기준을 따로 고르면 설정값 대비 편차 대신 값 그대로(평균 등) 보세요."
    if b == "FIXED":
        out["limitHi"] = _num(t.get("limitHi"), "trend.limitHi", e)
        out["limitLo"] = _num(t.get("limitLo"), "trend.limitLo", e)
        if out["limitHi"] is None and out["limitLo"] is None and "trend.limitHi" not in e and "trend.limitLo" not in e:
            e["trend.limitHi"] = "상한 또는 하한 중 하나는 꼭 입력하세요."
        if out["limitHi"] is not None and out["limitLo"] is not None and out["limitLo"] >= out["limitHi"]:
            e["trend.limitLo"] = "하한은 상한보다 작아야 합니다."
        out["basisLabel"] = f"직접 입력 {dc.fmt(out['limitLo']) if out['limitLo'] is not None else '-'} ~ " \
                            f"{dc.fmt(out['limitHi']) if out['limitHi'] is not None else '-'}"
    elif b == "PATTERN":
        pt = "TOL" if str(t.get("patternType") or "").upper() == "TOL" else "RANGE"
        key = f"TOL:{str(t.get('patternCol') or '').lower()}" if pt == "TOL" else \
            f"RANGE:{str(t.get('patternLo') or '').lower()}:{str(t.get('patternHi') or '').lower()}"
        opt = next((p for p in (basis or {}).get("patterns") or [] if p["key"] == key), None)
        if not opt:
            e["trend.basis"] = "이 설비 작업표준패턴의 상·하한 항목을 고르세요."
        else:
            out.update(patternType=opt["patternType"], patternLo=opt["patternLo"], patternHi=opt["patternHi"],
                       patternCol=opt["patternCol"], basisLabel=f"패턴 · {opt['label']}"[:200])
    elif b == "PRODUCT":
        k = str(t.get("specKey") or "").lower()
        opt = next((p for p in (basis or {}).get("products") or [] if p["specKey"] == k), None)
        if not opt:
            e["trend.basis"] = "제품 규격 항목을 고르세요."
        else:
            out.update(specKey=k, basisLabel=f"제품 규격 · {opt['name']}")
    else:   # SETPOINT
        a = str(t.get("setAddr") or "").strip().upper()
        if not a or a not in tags or tag_kind(tags[a]) != "WORD":
            e["trend.setAddr"] = "상·하한의 기준이 될 설정값(워드) 주소를 고르세요."
        out["setAddr"] = a or None
        out["tolLo"] = _num(t.get("tolLo"), "trend.tolLo", e, True, 0, 1e9)
        out["tolHi"] = _num(t.get("tolHi"), "trend.tolHi", e, True, 0, 1e9)
        if out["tolLo"] is not None and out["tolHi"] is not None and out["tolLo"] + out["tolHi"] <= 0:
            e["trend.tolHi"] = "허용폭(아래·위) 합이 0보다 커야 합니다."
        out["basisLabel"] = f"설정값 {a or '-'} −{dc.fmt(out['tolLo'] or 0)} / +{dc.fmt(out['tolHi'] or 0)}"
    return out


def _sig(d):
    return (d["sourceType"], d.get("address"), d.get("refAddress"), d["aggMethod"], int(d["aggWindowMin"]))


def _summary(before: Optional[dict], after: dict) -> str:
    if not before:
        return f"등록: {after['modelName']} · {dc.METHOD_SHORT.get(after['method'], after['method'])} · 지표 {len(after['indicators'])}개"
    ch = []
    for k, name in (("modelName", "이름"), ("description", "설명"), ("useYn", "사용 여부")):
        if (before.get(k) or None) != (after.get(k) or None):
            ch.append(f"{name} {before.get(k) or '-'} → {after.get(k) or '-'}")
    if [_sig(x) for x in before["indicators"]] != [_sig(x) for x in after["indicators"]]:
        ch.append(f"지표 {len(before['indicators'])}개 → {len(after['indicators'])}개")
    for k, name in (("state", "대상 구간"), ("alert", "알림 시작·해제"), ("trend", "변화 설정"), ("iso", "격리 설정")):
        if after.get(k) is not None and json.dumps(before.get(k), sort_keys=True, default=str) != json.dumps(after.get(k), sort_keys=True, default=str):
            ch.append(f"{name} 변경")
    th_sig = lambda ts: sorted((t["level"], t["op"], t["value"]) for t in ts)  # noqa: E731
    if th_sig(before["thresholds"]) != th_sig(after["thresholds"]):
        ch.append("알림 기준 변경")
    return "수정: " + (", ".join(ch) if ch else "바뀐 내용 없음")


async def save(body: dict, user: Optional[str]) -> dict:
    existing, clean, plc_code = await prepare(body)
    import asyncio
    return await asyncio.to_thread(_write, existing, clean, plc_code, user)


async def prepare(body: dict) -> tuple:
    """저장·미리보기 공통 — 화면 입력 검증 → (기존 정의, 정리된 정의, PLC 코드)"""
    import asyncio
    model_id = body.get("modelId")
    existing = await asyncio.to_thread(get_model, int(model_id)) if model_id else None
    plc_code = existing["plcCode"] if existing else str(body.get("plcCode") or "").strip()
    if not plc_code:
        raise DetError(400, "validation", "대상 PLC를 고르세요.", {"plcCode": "대상 PLC를 고르세요."})
    plc, tags = await collector_tags(plc_code)
    dbcols = basis = None
    want_basis = str(body.get("method") or (existing or {}).get("method") or "").upper() == "TREND" and \
        str((body.get("trend") or {}).get("basis") or "").upper() in ("PATTERN", "PRODUCT")
    if want_basis or any(str(x.get("sourceType") or "").upper() == "DB" for x in body.get("indicators") or []):
        d = await asyncio.to_thread(db_columns, plc["plc_code"])
        dbcols = {t["table"]: {c["column"] for c in t["columns"]} for t in d["tables"]}
        basis = d.get("basis")
    units = None
    if str(body.get("method") or (existing or {}).get("method") or "").upper() == "RULE" and \
            str((body.get("rule") or {}).get("ruleType") or "").upper() in ("SETPOINT", "PROGRESS", "PATTERN"):
        units = await tag_units(plc["plc_code"])
    pcols = None
    if str((body.get("rule") or {}).get("ruleType") or "").upper() == "PATTERN":
        pcols = await asyncio.to_thread(lambda: _pattern_comments(plc_fac(plc["plc_code"])))
    clean = validate(body, tags, existing, dbcols, basis, units, pcols)
    return existing, clean, plc["plc_code"]


def _write(existing, c, plc_code, user) -> dict:
    dup = _q(f"""SELECT model_id FROM {SCHEMA}.bot_ai_model WHERE model_name = :n AND del_token = 0
                 AND (:id IS NULL OR model_id <> :id)""", {"n": c["modelName"], "id": existing["modelId"] if existing else None})
    if dup:
        raise DetError(400, "validation", "같은 이름의 모델이 이미 있습니다.", {"modelName": "같은 이름의 모델이 이미 있습니다."})
    params = {"state": c["state"], "alert": c["alert"]}
    if c["trend"]:
        params["trend"] = c["trend"]
    if c["iso"]:
        params["iso"] = c["iso"]
    if c.get("rule") and c["rule"].get("ruleType") in ("SETPOINT", "PROGRESS", "PATTERN", "DOWNTIME"):
        params["rule"] = c["rule"]
    if (c.get("rule") or {}).get("ruleType") == "DOWNTIME" and c["useYn"] == "Y":
        # 12-29 파트 5 — PLC 하나에 사용 중인 비가동 감지는 하나만(같은 비가동이 두 번 기록되지 않게)
        other = _q(f"""SELECT model_name FROM {SCHEMA}.bot_ai_model WHERE det_yn = 'Y' AND del_token = 0 AND use_yn = 'Y'
                       AND algo_type = 'RULE' AND plc_code = :p AND (:id IS NULL OR model_id <> :id)
                       AND JSON_UNQUOTE(JSON_EXTRACT(params_json, '$.rule.ruleType')) = 'DOWNTIME'""",
                   {"p": plc_code, "id": existing["modelId"] if existing else None})
        if other:
            msg = f"이 PLC에는 이미 사용 중인 비가동 감지 모델({other[0]['model_name']})이 있습니다. 하나만 쓸 수 있습니다."
            raise DetError(400, "validation", msg, {"rule.ruleType": msg})
    with _tx() as conn:
        if existing:
            mid = existing["modelId"]
            old_p = _params(_q(f"SELECT params_json FROM {SCHEMA}.bot_ai_model WHERE model_id = :m", {"m": mid})[0])
            params["condVer"] = old_p.get("condVer")
        else:
            r = _exec(conn, f"""INSERT INTO {SCHEMA}.bot_ai_model
                    (model_name, algo_type, target_id, state_cond, params_json, description, status, use_yn, del_yn, det_yn, plc_code,
                     created_by, created_at, updated_by, updated_at)
                    VALUES (:n, :a, :t, :s, '{{}}', :d, :st, :u, 'N', 'Y', :p, :by, NOW(), :by, NOW())""",
                      {"n": c["modelName"], "a": c["method"], "t": plc_code, "s": c["state"]["cond"], "d": c["description"],
                       "st": "DEFINED" if c["method"] == "ISOLATION" else "ACTIVE", "u": c["useYn"], "p": plc_code, "by": user})
            mid = r.lastrowid
        # 지표 — 정의가 같으면 id 유지
        old = {(_sig(d)): d["indicatorId"] for d in (existing["indicators"] if existing else [])}
        keep, ids = set(), []
        for i, d in enumerate(c["indicators"]):
            iid = old.get(_sig(d))
            if iid and iid not in keep:
                _exec(conn, f"UPDATE {SCHEMA}.bot_det_indicator SET sort_no = :s, label = :l WHERE indicator_id = :i",
                      {"s": i, "l": d["label"], "i": iid})
            else:
                iid = _exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_indicator
                          (model_id, sort_no, label, source_type, address, ref_address, agg_method, agg_window_min, del_yn, created_at)
                          VALUES (:m, :s, :l, :src, :a, :r, :g, :w, 'N', NOW())""",
                            {"m": mid, "s": i, "l": d["label"], "src": d["sourceType"], "a": d["address"], "r": d["refAddress"],
                             "g": d["aggMethod"], "w": d["aggWindowMin"]}).lastrowid
            keep.add(iid)
            ids.append(iid)
        for iid in set(old.values()) - keep:
            _exec(conn, f"UPDATE {SCHEMA}.bot_det_indicator SET del_yn = 'Y' WHERE indicator_id = :i", {"i": iid})
        # 규칙 조건표 — 바뀌면 새 버전
        if c["method"] == "RULE":
            new = [(ids[x["indicatorNo"]], x["op"], float(x["value"])) for x in c["conds"]]
            cur = [(x["indicatorId"], x["op"], float(x["value"])) for x in (existing["conds"] if existing else [])]
            if new != cur:
                ver = int(params.get("condVer") or 0) + 1
                for no, (iid, op, v) in enumerate(new):
                    _exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_rule_cond (model_id, cond_ver, cond_no, indicator_id, compare_op, cond_value,
                                    created_by, created_at) VALUES (:m, :v, :n, :i, :o, :c, :by, NOW())""",
                          {"m": mid, "v": ver, "n": no, "i": iid, "o": op, "c": v, "by": user})
                params["condVer"] = ver
        # 알림 기준
        _exec(conn, f"DELETE FROM {SCHEMA}.bot_ai_model_threshold WHERE model_id = :m", {"m": mid})
        for t in c["thresholds"]:
            _exec(conn, f"""INSERT INTO {SCHEMA}.bot_ai_model_threshold (model_id, level_code, compare_op, th_value, source)
                            VALUES (:m, :l, :o, :v, 'MANUAL')""",
                  {"m": mid, "l": t["level"], "o": t["op"], "v": t["value"]})
        status = None
        if existing:
            status = existing["status"]
            if c["method"] == "ISOLATION" and status in ("ACTIVE", "TRAINED"):
                changed = ([_sig(x) for x in existing["indicators"]] != [_sig(x) for x in c["indicators"]]
                           or json.dumps(existing["state"], sort_keys=True, default=str) != json.dumps(c["state"], sort_keys=True, default=str)
                           or json.dumps(existing["iso"], sort_keys=True) != json.dumps(c["iso"], sort_keys=True))
                if changed:
                    status = "RETRAIN_NEEDED"
            _exec(conn, f"""UPDATE {SCHEMA}.bot_ai_model SET model_name = :n, state_cond = :s, description = :d, use_yn = :u,
                            status = :st, updated_by = :by, updated_at = NOW() WHERE model_id = :m""",
                  {"n": c["modelName"], "s": c["state"]["cond"], "d": c["description"], "u": c["useYn"], "st": status,
                   "by": user, "m": mid})
        _exec(conn, f"UPDATE {SCHEMA}.bot_ai_model SET params_json = :p WHERE model_id = :m",
              {"p": json.dumps(params, ensure_ascii=False, default=str), "m": mid})
        summary = _summary(existing, c)
        if existing and status == "RETRAIN_NEEDED" and existing["status"] != status:
            summary += " → 재학습 필요"
        _audit(conn, mid, "UPDATE" if existing else "CREATE", summary, user)
    return {"model": get_model(mid), "created": existing is None, "retrainNeeded": status == "RETRAIN_NEEDED"}


def delete(model_id, user) -> dict:
    m = get_model(int(model_id))
    with _tx() as conn:
        _exec(conn, f"""UPDATE {SCHEMA}.bot_ai_model SET del_yn = 'Y', del_token = model_id, use_yn = 'N',
                        updated_by = :by, updated_at = NOW() WHERE model_id = :m""", {"m": m["modelId"], "by": user})
        _exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET closed_at = NOW() WHERE model_id = :m AND closed_at IS NULL""",
              {"m": m["modelId"]})
        _audit(conn, m["modelId"], "DELETE", f"삭제: {m['modelName']} (결과·알림 이력은 남김)", user)
    return {"deleted": m["modelId"]}


# =============================================
# 정상 구간 (격리)
# =============================================
def save_period(body: dict, user) -> dict:
    m = get_model(int(body.get("modelId") or 0))
    if m["method"] != "ISOLATION":
        raise DetError(400, "bad_request", "평소 기간은 격리 모델에만 있습니다.")
    e = {}
    a, b = parse_dt(body.get("startAt"), "startAt", e), parse_dt(body.get("endAt"), "endAt", e)
    memo = str(body.get("memo") or "").strip()[:200] or None
    use = "N" if str(body.get("useYn") or "Y").upper() == "N" else "Y"
    if not e:
        if a >= b:
            e["endAt"] = "끝은 시작보다 뒤여야 합니다."
        elif b > datetime.now():
            e["endAt"] = "미래 기간은 평소 기간으로 정할 수 없습니다."
        elif b - a > timedelta(days=31):
            e["endAt"] = "한 구간은 최대 31일입니다."
    pid = body.get("periodId")
    if not e and use == "Y":
        ov = _q(f"""SELECT period_id, start_at, end_at FROM {SCHEMA}.bot_det_normal_period
                    WHERE model_id = :m AND use_yn = 'Y' AND start_at < :b AND end_at > :a AND (:p IS NULL OR period_id <> :p)""",
                {"m": m["modelId"], "a": a, "b": b, "p": pid})
        if ov:
            e["startAt"] = f"이미 있는 구간({_s(ov[0]['start_at'])} ~ {_s(ov[0]['end_at'])})과 겹칩니다."
    if e:
        raise DetError(400, "validation", "평소 기간을 확인하세요.", e)
    with _tx() as conn:
        if pid:
            n = _exec(conn, f"""UPDATE {SCHEMA}.bot_det_normal_period SET start_at = :a, end_at = :b, use_yn = :u, memo = :memo,
                                updated_by = :by, updated_at = NOW() WHERE period_id = :p AND model_id = :m""",
                      {"a": a, "b": b, "u": use, "memo": memo, "by": user, "p": pid, "m": m["modelId"]}).rowcount
            if not n:
                raise DetError(404, "not_found", "평소 기간을 찾을 수 없습니다.")
        else:
            _exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_normal_period (model_id, start_at, end_at, use_yn, memo, created_by, created_at)
                            VALUES (:m, :a, :b, :u, :memo, :by, NOW())""", {"m": m["modelId"], "a": a, "b": b, "u": use, "memo": memo, "by": user})
        retrain = m["status"] in ("ACTIVE", "TRAINED")
        if retrain:
            _exec(conn, f"UPDATE {SCHEMA}.bot_ai_model SET status = 'RETRAIN_NEEDED' WHERE model_id = :m", {"m": m["modelId"]})
        _audit(conn, m["modelId"], "PERIOD", f"평소 기간 {'수정' if pid else '추가'}: {_s(a)} ~ {_s(b)} ({'사용' if use == 'Y' else '제외'})"
               + (" → 재학습 필요" if retrain else ""), user)
    return {"periods": periods_of(m["modelId"]), "retrainNeeded": retrain}


def delete_period(body: dict, user) -> dict:
    m = get_model(int(body.get("modelId") or 0))
    with _tx() as conn:
        r = _q(f"SELECT start_at, end_at FROM {SCHEMA}.bot_det_normal_period WHERE period_id = :p AND model_id = :m",
               {"p": body.get("periodId"), "m": m["modelId"]})
        if not r:
            raise DetError(404, "not_found", "평소 기간을 찾을 수 없습니다.")
        _exec(conn, f"DELETE FROM {SCHEMA}.bot_det_normal_period WHERE period_id = :p", {"p": body.get("periodId")})
        retrain = m["status"] in ("ACTIVE", "TRAINED")
        if retrain:
            _exec(conn, f"UPDATE {SCHEMA}.bot_ai_model SET status = 'RETRAIN_NEEDED' WHERE model_id = :m", {"m": m["modelId"]})
        _audit(conn, m["modelId"], "PERIOD", f"평소 기간 삭제: {_s(r[0]['start_at'])} ~ {_s(r[0]['end_at'])}"
               + (" → 재학습 필요" if retrain else ""), user)
    return {"periods": periods_of(m["modelId"]), "retrainNeeded": retrain}


# =============================================
# 결과 · 알림 · 사건 조회
# =============================================
def target_names(targets) -> dict:
    """알람별 대상 'PLC:주소' → '주소 알람이름' (사건 기록의 알람 이름). PLC 대상은 넣지 않는다"""
    pairs = {t: dc.parse_target(t) for t in set(targets or []) if dc.parse_target(t)[1]}
    if not pairs:
        return {}
    out, by_plc = {}, {}
    for t, (plc, addr) in pairs.items():
        by_plc.setdefault(plc, set()).add(addr.upper())
    for plc, addrs in by_plc.items():
        names = ", ".join(f":a{i}" for i in range(len(addrs)))
        p = {"p": plc, **{f"a{i}": a for i, a in enumerate(sorted(addrs))}}
        got = {str(r["address"]).upper(): r["title"] for r in _q(
            f"""SELECT address, MAX(title) title FROM {SCHEMA}.bot_det_event WHERE target_id = :p AND UPPER(address) IN ({names})
                GROUP BY address""", p)}
        for a in addrs:
            nm = got.get(a)
            out[dc.alarm_target(plc, a)] = f"{a} {nm}" if nm and nm.upper() != a else a
    return out


def _with_boost_names(names: dict, rows) -> dict:
    """12-28 부스팅 대상('설비:존')은 알람 주소가 아니다 — 추론모델 대상 이름(캐시)으로. 캐시가 없으면 대상 ID 그대로."""
    from app.core import ai_model_store as aistore
    labels = {t["targetId"]: t["label"] for t in (aistore._target_cache.get("items") or [])}
    if any(r.get("algo_type") == "BOOSTING" and r["target_id"] not in labels for r in rows):
        try:                         # 12-29 값 예측 대상('설비:제품') — 제품 이름(60초 캐시)
            from app.core import ai_value_data as vd
            labels.update({t["targetId"]: t["label"] for t in vd.targets()})
        except Exception:  # noqa: BLE001
            pass
    for r in rows:
        if r.get("algo_type") == "BOOSTING":
            names[r["target_id"]] = labels.get(r["target_id"], r["target_id"])
    return names


def results(frm, to, model_id=None, level=None, limit=3000) -> dict:
    a, b = _period(frm, to, RESULT_MAX_DAYS)
    where, p = "", {"a": a, "b": b}
    if model_id:
        where += " AND r.model_id = :m"
        p["m"] = int(model_id)
    if level:
        where += " AND r.level_code = :l"
        p["l"] = str(level).upper()
    rows = _q(f"""SELECT r.*, m.model_name, m.algo_type FROM {SCHEMA}.bot_det_result r
                  JOIN {SCHEMA}.bot_ai_model m ON m.model_id = r.model_id
                  WHERE r.base_time >= :a AND r.base_time <= :b {where}
                  ORDER BY r.base_time DESC, r.model_id, r.target_id LIMIT {int(limit)}""", p)
    tn = _with_boost_names(target_names([r["target_id"] for r in rows if r["algo_type"] != "BOOSTING"]), rows)
    return {"items": [{"modelId": r["model_id"], "modelName": r["model_name"], "method": r["algo_type"],
                       "methodName": dc.METHOD_LABELS.get(r["algo_type"]), "targetId": r["target_id"],
                       "targetName": tn.get(r["target_id"]), "baseTime": _s(r["base_time"]),
                       "calcTime": _s(r["calc_time"]), "value": r["result_value"], "level": r["level_code"],
                       "levelName": dc.LEVEL_NAMES.get(r["level_code"]), "detail": r["detail_text"], "versionId": r.get("version_id"),
                       "direction": r.get("direction")}
                      for r in rows], "truncated": len(rows) >= limit}


def score_distribution(model_id, days=7, source="operate") -> dict:
    """점수 분포 — 격리는 운영 점수(source=operate) / 학습 기간 점수(train) 를 나눠 준다(2026-12-24 요청서 6장).
    운영 점수 = 지금 운영 버전이 판정한 점수 중 평소 기간 밖("학습 구간 ·" 표시 없는 것). 저장된 결과를 읽기만 한다."""
    m = get_model(int(model_id))
    days = max(1, min(31, int(days or 7)))
    if m["method"] == "ISOLATION":
        return _iso_distribution(m, days, "train" if str(source or "").lower() == "train" else "operate")
    vals = [float(r["result_value"]) for r in _q(f"""SELECT result_value FROM {SCHEMA}.bot_det_result
             WHERE model_id = :m AND target_id = :t AND base_time >= NOW() - INTERVAL {days} DAY AND result_value IS NOT NULL""",
             {"m": m["modelId"], "t": m["targetId"]})]
    table = dist_table(vals, 0.0, 1.0) if m["method"] == "ISOLATION" else dist_table(vals)
    return {"days": days, **table}


def _iso_distribution(m, days, src) -> dict:
    step = step_min()
    per_day = 1440 // step
    base = {"days": days, "source": src, "stepMin": step, "perDay": per_day, "minDays": iso_min_days()}
    empty = {"count": 0, "bins": [], "tops": {}, "fine": []}
    ver = _q(f"""SELECT version_id, train_from, train_to, features_text FROM {SCHEMA}.bot_ai_model_version
             WHERE model_id = :m AND status = 'ACTIVE' ORDER BY version_no DESC LIMIT 1""", {"m": m["modelId"]})
    if not ver:
        return {**base, **empty, "trained": False, "used": None, "operCount": 0, "enough": False, "fallback": False}
    v = ver[0]
    try:
        train = (json.loads(v.get("features_text") or "{}") or {}).get("dist")
    except ValueError:
        train = None
    train = train if isinstance(train, dict) and "fine" in train else None    # 12-24 이전 버전은 세밀 건수가 없다 → 다시 학습
    rows = _q(f"""SELECT result_value, base_time FROM {SCHEMA}.bot_det_result
             WHERE model_id = :m AND target_id = :t AND version_id = :v AND result_value IS NOT NULL
               AND base_time >= NOW() - INTERVAL {days} DAY AND (detail_text IS NULL OR detail_text NOT LIKE :p)
             ORDER BY base_time""", {"m": m["modelId"], "t": m["targetId"], "v": v["version_id"], "p": "학습 구간%"})
    oper_n = len(rows)
    info = {**base, "trained": True, "trainAvailable": bool(train), "operCount": oper_n,
            "enough": oper_n > base["minDays"] * per_day, "trainFrom": _s(v.get("train_from")), "trainTo": _s(v.get("train_to"))}
    if src == "operate" and (info["enough"] or not train):
        d = dc.iso_dist([float(r["result_value"]) for r in rows])
        return {**info, **d, "used": "operate", "fallback": False,
                "from": _s(rows[0]["base_time"]) if rows else None, "to": _s(rows[-1]["base_time"]) if rows else None}
    if not train:
        return {**info, **empty, "used": "train", "fallback": False, "from": info["trainFrom"], "to": info["trainTo"]}
    return {**info, **train, "used": "train", "fallback": src == "operate", "from": info["trainFrom"], "to": info["trainTo"]}


def dist_table(vals: list, lo=None, hi=None, bins=10) -> dict:
    """구간별 건수 표 + 백분위 (그래프 없이 표로 — 요청서 5번)"""
    if not vals:
        return {"count": 0, "bins": [], "pct": {}}
    s = sorted(vals)
    lo = s[0] if lo is None else lo
    hi = s[-1] if hi is None else hi
    if hi - lo <= 1e-12:
        hi = lo + 1
    step = (hi - lo) / bins
    cnt = [0] * bins
    for v in s:
        i = min(bins - 1, max(0, int((v - lo) / step)))
        cnt[i] += 1
    q = lambda p: s[min(len(s) - 1, int(round(p * (len(s) - 1))))]
    return {"count": len(s),
            "bins": [{"from": round(lo + i * step, 4), "to": round(lo + (i + 1) * step, 4), "count": c} for i, c in enumerate(cnt)],
            "pct": {"p50": round(q(0.5), 4), "p90": round(q(0.9), 4), "p95": round(q(0.95), 4), "p99": round(q(0.99), 4),
                    "max": round(s[-1], 4)}}


def alerts(frm, to, model_id=None, state=None, judge_=None) -> dict:
    a, b = _period(frm, to, LIST_MAX_DAYS)
    where, p = "", {"a": a, "b": b}
    if model_id:
        where += " AND x.model_id = :m"
        p["m"] = int(model_id)
    if state == "open":
        where += " AND x.closed_at IS NULL"
    elif state == "closed":
        where += " AND x.closed_at IS NOT NULL"
    if judge_ in JUDGE:
        where += " AND x.auto_judge = :j"
        p["j"] = judge_
    # 12-24 명명 규칙 — 알림 "내용" = 알림 중 마지막으로 주의 이상이었던 판정의 근거(추세는 알림 문장)
    rows = _q(f"""SELECT x.*, m.model_name, m.algo_type, e.title AS hit_title, e.started_at AS hit_at,
                    (SELECT r.detail_text FROM {SCHEMA}.bot_det_result r
                      WHERE r.model_id = x.model_id AND r.target_id = x.target_id AND r.base_time >= x.opened_at
                        AND r.base_time <= COALESCE(x.closed_at, NOW()) AND r.level_code IN ('OBSERVE', 'CAUTION', 'WARNING')
                      ORDER BY r.base_time DESC LIMIT 1) AS msg
                  FROM {SCHEMA}.bot_det_alert x JOIN {SCHEMA}.bot_ai_model m ON m.model_id = x.model_id
                  LEFT JOIN {SCHEMA}.bot_det_event e ON e.event_id = x.hit_event_id
                  WHERE x.opened_at >= :a AND x.opened_at <= :b {where} ORDER BY x.opened_at DESC LIMIT 1000""", p)
    tn = _with_boost_names(target_names([r["target_id"] for r in rows if r["algo_type"] != "BOOSTING"]), rows)
    need = [r["alert_id"] for r in rows if r["algo_type"] == "BOOSTING" and not r.get("msg")]
    if need:                         # 12-29 배치 단위 알림(값 예측) — 내용은 그 배치 예측 결과의 근거
        from app.core import ai_pred_kinds as kinds
        for kd in kinds.KINDS.values():
            for aid, txt in (kd.alert_messages(need) or {}).items():
                for r in rows:
                    if r["alert_id"] == aid:
                        r["msg"] = txt
    return {"items": [{"alertId": r["alert_id"], "modelId": r["model_id"], "modelName": r["model_name"],
                       "methodName": dc.METHOD_LABELS.get(r["algo_type"]), "method": r["algo_type"], "targetId": r["target_id"],
                       "targetName": tn.get(r["target_id"]),
                       "level": r["level_code"], "levelName": dc.LEVEL_NAMES.get(r["level_code"]),
                       "peak": r["peak_level"], "peakName": dc.LEVEL_NAMES.get(r["peak_level"]),
                       "openedAt": _s(r["opened_at"]), "closedAt": _s(r.get("closed_at")), "lastValue": r.get("last_value"),
                       "message": r.get("msg"),
                       "direction": r.get("last_direction"), "directionName": dc.DIR_NAMES.get(r.get("last_direction") or ""),
                       "judge": r["auto_judge"], "judgeName": JUDGE.get(r["auto_judge"]), "judgedAt": _s(r.get("auto_judged_at")),
                       "hitEvent": f"{_s(r['hit_at'])} {r.get('hit_title') or ''}".strip() if r.get("hit_at") else None,
                       "opinion": r.get("user_opinion"), "opinionName": OPINIONS.get(r.get("user_opinion") or ""),
                       "memo": r.get("user_memo"), "userId": r.get("user_id"), "userAt": _s(r.get("user_at"))} for r in rows]}


def set_opinion(body: dict, user) -> dict:
    if not user:
        raise DetError(403, "forbidden", "로그인한 사용자만 의견을 남길 수 있습니다.")
    op = str(body.get("opinion") or "").upper() or None
    if op is not None and op not in OPINIONS:
        raise DetError(400, "validation", "의견을 고르세요.", {"opinion": "맞음 / 아님 / 모름 중에서 고르세요."})
    memo = str(body.get("memo") or "").strip()
    if len(memo) > 300:
        raise DetError(400, "validation", "사유는 300자 이하입니다.", {"memo": "300자 이하"})
    with _tx() as conn:
        n = _exec(conn, f"""UPDATE {SCHEMA}.bot_det_alert SET user_opinion = :o, user_memo = :m, user_id = :u, user_at = NOW()
                            WHERE alert_id = :id""", {"o": op, "m": memo or None, "u": user, "id": body.get("alertId")}).rowcount
    if not n:
        raise DetError(404, "not_found", "알림을 찾을 수 없습니다.")
    return {"saved": True}


def events(frm, to, target=None, type_=None) -> dict:
    a, b = _period(frm, to, LIST_MAX_DAYS)
    where, p = "", {"a": a, "b": b}
    if target:
        where += " AND e.target_id = :t"
        p["t"] = target
    if type_:
        where += " AND e.event_type = :y"
        p["y"] = type_
    rows = _q(f"""SELECT e.*, pl.plc_name FROM {SCHEMA}.bot_det_event e
                  LEFT JOIN {SCHEMA}.bot_adm_plc pl ON pl.plc_code = e.target_id
                  WHERE e.started_at >= :a AND e.started_at <= :b {where} ORDER BY e.started_at DESC LIMIT 2000""", p)
    return {"items": [{"eventId": r["event_id"], "targetId": r["target_id"], "plcName": r.get("plc_name") or r["target_id"],
                       "type": r["event_type"], "typeName": EVENT_TYPES.get(r["event_type"], r["event_type"]),
                       "startedAt": _s(r["started_at"]), "endedAt": _s(r.get("ended_at")), "source": r["source"],
                       "address": r.get("address"), "title": r.get("title"), "confirmedYn": r["confirmed_yn"],
                       "cause": r.get("cause_text"), "createdBy": r.get("created_by")} for r in rows],
            "truncated": len(rows) >= 2000}


def save_event(body: dict, user) -> dict:
    """사건 수동 등록 (대상, 종류, 시작/종료, 원인 메모)"""
    e = {}
    target = str(body.get("targetId") or "").strip()
    if not target or not _q(f"SELECT 1 FROM {SCHEMA}.bot_adm_plc WHERE plc_code = :p AND use_yn = 'Y'", {"p": target}):
        e["targetId"] = "대상 PLC를 고르세요."
    typ = str(body.get("type") or "").upper()
    if typ not in MANUAL_EVENT_TYPES:
        e["type"] = "종류를 고르세요."
    a = parse_dt(body.get("startedAt"), "startedAt", e)
    b = parse_dt(body.get("endedAt"), "endedAt", e, required=False)
    if a and a > datetime.now():
        e["startedAt"] = "미래 시각은 등록할 수 없습니다."
    if a and b and b < a:
        e["endedAt"] = "종료는 시작보다 뒤여야 합니다."
    cause = str(body.get("cause") or "").strip()
    if len(cause) > 300:
        e["cause"] = "300자 이하"
    title = str(body.get("title") or "").strip()[:200] or None
    if e:
        raise DetError(400, "validation", "문제 발생 내용을 확인하세요.", e)
    ref = f"M:{int(time.time() * 1000)}"
    with _tx() as conn:
        _exec(conn, f"""INSERT INTO {SCHEMA}.bot_det_event (target_id, event_type, started_at, ended_at, source, source_ref, title,
                        confirmed_yn, cause_text, created_by, created_at)
                        VALUES (:t, :y, :a, :b, 'MANUAL', :r, :title, :c, :cause, :by, NOW())""",
              {"t": target, "y": typ, "a": a, "b": b, "r": ref, "title": title,
               "c": "N" if typ == "DOWNTIME_UNCONFIRMED" else "Y", "cause": cause or None, "by": user})
    return {"saved": True}


def update_event(body: dict, user) -> dict:
    """원인 수정 — 비가동 미확정 건에 원인을 적고 확정하면 DOWNTIME_CONFIRMED 로 바뀐다"""
    eid = body.get("eventId")
    rows = _q(f"SELECT * FROM {SCHEMA}.bot_det_event WHERE event_id = :i", {"i": eid})
    if not rows:
        raise DetError(404, "not_found", "문제 발생 기록을 찾을 수 없습니다.")
    r = rows[0]
    cause = str(body.get("cause") or "").strip()
    if len(cause) > 300:
        raise DetError(400, "validation", "원인은 300자 이하입니다.", {"cause": "300자 이하"})
    confirm = str(body.get("confirmedYn") or r["confirmed_yn"]).upper() == "Y"
    typ = r["event_type"]
    if typ in ("DOWNTIME_UNCONFIRMED", "DOWNTIME_CONFIRMED"):
        if confirm and (not cause or cause in ("기타",)):
            raise DetError(400, "validation", "확정하려면 원인을 적으세요('기타'는 미확정).", {"cause": "원인을 적으세요."})
        typ = "DOWNTIME_CONFIRMED" if confirm else "DOWNTIME_UNCONFIRMED"
    with _tx() as conn:
        _exec(conn, f"""UPDATE {SCHEMA}.bot_det_event SET cause_text = :c, confirmed_yn = :y, event_type = :t WHERE event_id = :i""",
              {"c": cause or None, "y": "Y" if confirm else "N", "t": typ, "i": eid})
    return {"saved": True, "type": typ}


def missed(frm, to, hours) -> dict:
    """미감지 사건 — 사건은 났는데 같은 대상에 직전 N시간 안에 열린 알림이 없던 경우"""
    a, b = _period(frm, to, LIST_MAX_DAYS)
    rows = _q(f"""SELECT e.*, pl.plc_name FROM {SCHEMA}.bot_det_event e
                  LEFT JOIN {SCHEMA}.bot_adm_plc pl ON pl.plc_code = e.target_id
                  WHERE e.started_at >= :a AND e.started_at <= :b
                    AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.bot_det_alert x
                                    WHERE (x.target_id = e.target_id OR x.target_id = CONCAT(e.target_id, ':', UPPER(e.address)))
                                      AND x.opened_at <= e.started_at
                                      AND x.opened_at >= e.started_at - INTERVAL :h HOUR)
                    AND EXISTS (SELECT 1 FROM {SCHEMA}.bot_ai_model m WHERE m.det_yn = 'Y' AND m.del_yn = 'N'
                                AND m.target_id = e.target_id AND m.created_at <= e.started_at)
                  ORDER BY e.started_at DESC LIMIT 1000""", {"a": a, "b": b, "h": int(hours)})
    return {"hours": int(hours), "items": [{"eventId": r["event_id"], "targetId": r["target_id"],
                                            "plcName": r.get("plc_name") or r["target_id"], "type": r["event_type"],
                                            "typeName": EVENT_TYPES.get(r["event_type"]), "startedAt": _s(r["started_at"]),
                                            "address": r.get("address"), "title": r.get("title")} for r in rows]}


def stats(frm, to) -> dict:
    a, b = _period(frm, to, LIST_MAX_DAYS)
    rows = _q(f"""SELECT m.model_id, m.model_name, m.algo_type, m.plc_code,
                         COUNT(x.alert_id) total,
                         SUM(x.auto_judge = 'HIT') hit, SUM(x.auto_judge = 'MISS') miss, SUM(x.auto_judge = 'PENDING') pending,
                         SUM(x.user_opinion = 'NG') ng, SUM(x.user_opinion = 'OK') ok
                  FROM {SCHEMA}.bot_ai_model m
                  LEFT JOIN {SCHEMA}.bot_det_alert x ON x.model_id = m.model_id AND x.opened_at >= :a AND x.opened_at <= :b
                  WHERE m.del_yn = 'N' AND (m.det_yn = 'Y' OR (m.algo_type = 'BOOSTING' AND EXISTS
                        (SELECT 1 FROM {SCHEMA}.bot_ai_model_version v WHERE v.model_id = m.model_id AND v.status = 'ACTIVE')))
                  GROUP BY m.model_id, m.model_name, m.algo_type, m.plc_code ORDER BY m.algo_type, m.model_name""", {"a": a, "b": b})
    return {"items": [{"modelId": r["model_id"], "modelName": r["model_name"], "methodName": dc.METHOD_LABELS.get(r["algo_type"]),
                       "method": r["algo_type"],
                       "plcCode": r.get("plc_code"), "total": int(r["total"] or 0), "hit": int(r["hit"] or 0),
                       "miss": int(r["miss"] or 0), "pending": int(r["pending"] or 0), "ng": int(r["ng"] or 0), "ok": int(r["ok"] or 0)}
                      for r in rows]}


def run_logs(limit=50) -> list:
    rows = _q(f"SELECT * FROM {SCHEMA}.bot_det_run_log ORDER BY run_id DESC LIMIT {int(limit)}")
    return [{"runId": r["run_id"], "baseTime": _s(r["base_time"]), "kind": r["run_kind"], "startedAt": _s(r.get("started_at")),
             "endedAt": r["ended_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("ended_at") else None,
             "modelCnt": r.get("model_cnt"), "okCnt": r.get("ok_cnt"), "failCnt": r.get("fail_cnt"), "message": r.get("message")}
            for r in rows]
