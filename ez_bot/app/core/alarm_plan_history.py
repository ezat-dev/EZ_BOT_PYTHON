"""
alarm_plan_history.py
======================
발생 달력 → 알람 이력(bot_prc_alarm) (2026-12-08 사용자 요청)

  "발생달력의 이력을 챗봇에서 LOT 조회했을 때 보였으면" · "오늘부터 발생달력 기준으로 들어가게"
  챗봇 LOT 조회(db_query.get_lot_detail)는 bot_prc_alarm 에서 그 LOT 작업시간대의 알람을 보여준다.
  → 달력 구동(alarm_plan.run_once)이 켜고 끈 실행 기록(bot_adm_alarm_plan_run, ON/OFF)을 같은 표에 옮겨 적는다.

  - alarm_code = CODE_BASE + 실행 기록 id  (샘플 MES 원천 번호 91~93억대와 겹치지 않는 95억대)
  - created_by = 'ALARM_PLAN' — 이 기록만 골라 지울 수 있게
  - 알람명: 알람 관리 우선순위 표의 이름 → PLC 디바이스 코멘트 → 주소
  - 유형: 긴급(CRITICAL) / 일반
  - 켜져 있으면 status 'Y'(발생중), 꺼지면 'N' + clear_dt
  샘플 MES 동기화(tools/sample_mes)는 원천에 없는 bot_prc_alarm 행을 지우지 않는다(BOT_CHECK 에 알람 없음).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

SCHEMA = "ez_bot_mes"
CODE_BASE = 9_500_000_000
CREATED_BY = "ALARM_PLAN"
TYPE_OF = {"CRITICAL": "긴급", "NORMAL": "일반"}
HISTORY_FROM = date(2026, 12, 1)     # 이 날짜 이전 실행 기록은 옮기지 않는다
LOOKBACK_DAYS = 1                    # 매분 어제~오늘 실행 기록을 본다 (자정 넘어 꺼진 것 포함)


def history_row(fac_code, run, names, prios):
    """실행 기록 1건 → bot_prc_alarm 행 (ON/OFF 가 아니면 None)"""
    if run.get("status") not in ("ON", "OFF") or run.get("on_at") is None:
        return None
    key = (run["plc_code"], str(run["device"]).upper())
    on = run["status"] == "ON"
    return {"alarm_code": CODE_BASE + int(run["id"]), "fac_code": fac_code, "alarm_dt": run["on_at"],
            "alarm_cd": key[1], "alarm_nm": (names.get(key) or key[1])[:200],
            "alarm_type": TYPE_OF.get(prios.get(key) or "NORMAL", "일반"),
            "status": "Y" if on else "N", "clear_dt": None if on else run.get("off_at")}


def changed_rows(rows, existing):
    """existing: {alarm_code: {status, clear_dt, alarm_nm, alarm_type}} → 새로 넣거나 바꿀 행만"""
    out = []
    for r in rows:
        e = existing.get(r["alarm_code"])
        if e is None or any(e.get(k) != r[k] for k in ("status", "clear_dt", "alarm_nm", "alarm_type")):
            out.append(r)
    return out


def _names(fac_code, query):
    from app.core import alarm_plan as ap
    names, prios = {}, {}
    for r in query(f"SELECT plc_code, device, alarm_name, priority FROM {SCHEMA}.bot_adm_alarm_policy WHERE fac_code = :f",
                   {"f": fac_code}):
        k = (r["plc_code"], str(r["device"]).upper())
        prios[k] = r.get("priority")
        if (r.get("alarm_name") or "").strip():
            names[k] = r["alarm_name"].strip()
    for p in ap.facility_plcs(fac_code):
        devs = [d for (plc, d) in _devices_of(fac_code, p["plc_code"], query) if (plc, d) not in names]
        for d, c in ap._comments(p["id"], devs).items():
            if c:
                names.setdefault((p["plc_code"], d), c)
    return names, prios


def _devices_of(fac_code, plc_code, query):
    rows = query(f"""SELECT DISTINCT device FROM {SCHEMA}.bot_adm_alarm_plan_run
                     WHERE fac_code = :f AND plc_code = :p""", {"f": fac_code, "p": plc_code})
    return [(plc_code, str(r["device"]).upper()) for r in rows]


def sync_history(fac_code, now=None, since=None, query=None, execute=None):
    """실행 기록(ON/OFF) → bot_prc_alarm. 바뀐 행만 쓴다 → 쓴 행 수"""
    from app.core import alarm_plan as ap
    query = query or ap._query
    now = now or datetime.now()
    since = max(since or (now.date() - timedelta(days=LOOKBACK_DAYS)), HISTORY_FROM)
    runs = query(f"""SELECT id, plc_code, device, on_at, off_at, status FROM {SCHEMA}.bot_adm_alarm_plan_run
                     WHERE fac_code = :f AND plan_date >= :d AND status IN ('ON', 'OFF')""",
                 {"f": fac_code, "d": since})
    if not runs:
        return 0
    names, prios = _names(fac_code, query)
    rows = [r for r in (history_row(fac_code, x, names, prios) for x in runs) if r]
    codes = [r["alarm_code"] for r in rows]
    existing = {}
    for i in range(0, len(codes), 500):
        part = codes[i:i + 500]
        ph = ", ".join(f":c{k}" for k in range(len(part)))
        for e in query(f"""SELECT alarm_code, status, clear_dt, alarm_nm, alarm_type, created_by FROM {SCHEMA}.bot_prc_alarm
                           WHERE alarm_code IN ({ph})""", {f"c{k}": v for k, v in enumerate(part)}):
            existing[int(e["alarm_code"])] = e
    # ✅ 2026-12-16: 다른 데이터(샘플 복제 등)가 이 번호를 쓰고 있으면 덮어쓰지 않는다 — 예전엔 남의 행을 고쳐 이력이 0건이 됐음
    taken = {c for c, e in existing.items() if e.get("created_by") != CREATED_BY}
    if taken:
        from app.core import alarm_plan as ap2
        ap2._log(f"{fac_code} 알람 이력 번호 {len(taken)}개를 다른 데이터가 쓰고 있어 건너뜀 (예: {min(taken)})")
        rows = [r for r in rows if r["alarm_code"] not in taken]
    todo = changed_rows(rows, existing)
    if not todo:
        return 0
    sql = f"""INSERT INTO {SCHEMA}.bot_prc_alarm
                (alarm_code, fac_code, alarm_dt, alarm_cd, alarm_nm, alarm_type, status, clear_dt, use_yn, created_by)
              VALUES (:alarm_code, :fac_code, :alarm_dt, :alarm_cd, :alarm_nm, :alarm_type, :status, :clear_dt, 'Y', '{CREATED_BY}')
              ON DUPLICATE KEY UPDATE
                status = IF(created_by = '{CREATED_BY}', VALUES(status), status),
                clear_dt = IF(created_by = '{CREATED_BY}', VALUES(clear_dt), clear_dt),
                alarm_nm = IF(created_by = '{CREATED_BY}', VALUES(alarm_nm), alarm_nm),
                alarm_type = IF(created_by = '{CREATED_BY}', VALUES(alarm_type), alarm_type),
                updated_by = IF(created_by = '{CREATED_BY}', '{CREATED_BY}', updated_by)"""
    if execute:
        for r in todo:
            execute(sql, r)
    else:
        with ap._tx() as c:
            for r in todo:
                ap._exec(c, sql, r)
    return len(todo)
