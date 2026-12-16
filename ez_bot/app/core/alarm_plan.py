"""
alarm_plan.py
==============
PLC관리 > 알람 관리 (2026-12-03 사용자 요청)

  1) 우선순위·횟수  bot_adm_alarm_policy  설비 알람(수집기 ALARM 태그)마다 긴급/일반, 일반이면 그날 N번째 발생부터 알림.
                   행이 없으면 일반·1회. 알림 판정(app/core/notice.py)이 이 표를 읽는다.
  2) 발생 달력      bot_adm_alarm_plan    날짜별로 어떤 알람을 몇 번(설비·날짜 합계 30 이하), 한 번에 몇 분 켤지.
                   duration_min  NULL = 위젯에서 조치완료(ACKED)될 때까지(최대 60분), 0 = 끄지 않음(실제 설비 연동)
  3) 시뮬레이터 구동 bot_adm_config ALARM_PLAN_ENABLED='Y' 일 때만. 1분마다(alarm_plan_loop):
       - 오늘 계획 → 발생 시각표(08:00~20:00 사이 무작위, 설비+날짜로 시드 고정)를 bot_adm_alarm_plan_run 에 만든다
       - 계획에 없는/지금 켜져 있으면 안 되는 알람 비트는 강제 OFF (시뮬레이터 자동 깜빡임을 멈춤)
       - 시각이 된 발생은 ON, 지속 시간이 지나면(또는 조치완료되면, 또는 60분) OFF
     'N' 으로 바꾸면 그 PLC 들을 releaseAll(시뮬레이터 원래 자동 신호) 한 번.

시뮬레이터 API (수집기 /sim, ez_bot/fererence/chatbot-bigdata/시뮬레이터-패널.md · 패널 sim.js)
  GET  {base}/sim/api/plcs                              → {plcs: [{equipId, name, unit, role, connected}]}
  POST {base}/sim/api/set  (form)  equip, action=bit, address, on=1|0 / action=release, address / action=releaseAll
  헤더 X-Sim-Key: .env BIGDATA_SIM_PANEL_KEY (값은 로그에 쓰지 않는다). /sim/api/plcs 에 나오는 PLC 만 바꿀 수 있다.

⚠️ 시뮬레이터 값만 바꾼다 — 실제 PLC 에는 아무것도 쓰지 않는다(수집기가 시뮬레이터로 읽는 PLC만 목록에 나온다).
"""
from __future__ import annotations

import asyncio
import os
import random
import re
import time
from datetime import date, datetime, timedelta

SCHEMA = "ez_bot_mes"
MAX_PER_DAY = 50              # 2026-12-16 사용자 요청: 하루 최대 50건 (예전 30)
MAX_RANGE_DAYS = 366
MAX_COUNT_PER_ALARM = 30
# 2026-12-16 사용자 요청: "각 LOT 별로 알람이 분포하면서 2~3개는 중복되게"
#   샘플 LOT 은 하루 종일 약 10분씩 이어진다 → 발생을 5~6건씩 묶어 몇 분 안에 켜면 한 LOT 안에 들어간다.
#   묶음마다 횟수가 많은 알람 하나를 2~3번(반복), 나머지는 다른 알람 1번씩.
BURST_SIZE = 5.5               # 칸 길이를 모르는 설비의 묶음 하나 평균 발생 수
# 2026-12-16 사용자 요청 "모든 LOT 에 알람" — 샘플 LOT 은 칸 LOT(tools/sample_mes LOT 생성기 lot_min 과 같아야 함):
#   하루 00:00 부터 LOT_MIN 분 칸, 칸 시작 + 2~18분에 LOT 시작. 알람은 칸 안쪽(시작+LOT_HEAD_MIN ~ 끝-LOT_TAIL_MIN)에만
#   → 어느 LOT 든 그 LOT 안에 묶음 하나(5~8건, 한 알람 2~3번 반복)가 들어간다.
LOT_MIN = {"BATCH-01": 180, "MESH-01": 240, "CONT-01": 240}
LOT_MIN_DEFAULT = 240
LOT_HEAD_MIN = 25
LOT_TAIL_MIN = 10
MAX_ACK_WAIT_MIN = 60          # duration NULL(조치완료까지) 이어도 최대 이 분 뒤에는 끈다
DAY_START = (0, 0)             # 2026-12-16: 하루 종일 (예전 08~20시) — LOT 가 24시간 이어지므로
DAY_END = None                 # None = 다음 날 00:00
LATE_SKIP_MIN = 10             # 서버가 꺼져 있어 이만큼 넘게 지난 발생은 켜지 않고 SKIPPED
LOOP_SEC = 60
DEFAULT_DURATION = 2
PRIORITIES = ("CRITICAL", "NORMAL")
DURATION_CHOICES = (0, 2, 5, 10, 30)    # 화면 선택지 (+ NULL = 조치완료할 때까지)
CFG_ENABLED = "ALARM_PLAN_ENABLED"
CFG_DEFAULT_DURATION = "ALARM_PLAN_DEFAULT_DURATION"
FALLBACK_BASE = "http://192.168.1.102:8090"
DEVICE_RE = re.compile(r"^[A-Z]{1,3}[0-9A-F]{1,8}(\.[0-9A-F])?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")

_status = {"lastRun": None, "enabled": None, "error": None, "facilities": {}}
_forced_off = set()            # (equipId, 주소) — 이 프로세스에서 강제 OFF 로 고정해 둔 비트 (다시 보내지 않음)
_driven_equips = set()         # 이 프로세스에서 바꾼 적 있는 시뮬레이터 PLC (중지 때 releaseAll)
_prev_enabled = None


def _log(msg):
    print(f"[ALARM_PLAN] {msg}")


# =============================================
# 순수 함수 (test_alarm_plan.py)
# =============================================
def parse_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip()[:10]
    if not DATE_RE.fullmatch(s):
        raise ValueError(f"날짜 형식이 올바르지 않습니다: {s or '(없음)'}")
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"날짜가 올바르지 않습니다: {s}")


def dates_in_range(start, end, exclude=None) -> list:
    """start~end(포함) 날짜 목록. exclude 날짜는 뺀다."""
    a, b = parse_date(start), parse_date(end)
    if b < a:
        raise ValueError("끝 날짜가 시작 날짜보다 앞입니다.")
    if (b - a).days + 1 > MAX_RANGE_DAYS:
        raise ValueError(f"기간은 {MAX_RANGE_DAYS}일을 넘을 수 없습니다.")
    ex = parse_date(exclude) if exclude else None
    return [a + timedelta(days=i) for i in range((b - a).days + 1) if a + timedelta(days=i) != ex]


def normalize_duration(v):
    """'' / None / 'ACK' → None(조치완료까지), 그 밖은 0~600 정수"""
    if v is None or (isinstance(v, str) and v.strip().upper() in ("", "ACK", "NULL")):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"지속 시간이 올바르지 않습니다: {v}")
    if n < 0 or n > 600:
        raise ValueError("지속 시간은 0~600분이어야 합니다.")
    return n


def normalize_day_items(items, default_duration=DEFAULT_DURATION) -> list:
    """화면 행 [{plcCode, device, occurCount, durationMin, note}] → 저장 행. 합계 MAX_PER_DAY 초과·중복·형식 오류는 ValueError"""
    out, seen = [], set()
    for it in items or []:
        it = it or {}
        plc = str(it.get("plcCode") or it.get("plc_code") or "").strip()
        dev = str(it.get("device") or "").strip().upper()
        if not plc and not dev:
            continue
        if not plc or not DEVICE_RE.fullmatch(dev):
            raise ValueError(f"알람을 골라 주세요. ({plc or '-'} {dev or '-'})")
        key = (plc, dev)
        if key in seen:
            raise ValueError(f"같은 알람이 두 번 들어 있습니다: {plc} {dev}")
        seen.add(key)
        try:
            cnt = int(it.get("occurCount", it.get("occur_count", 1)))
        except (TypeError, ValueError):
            raise ValueError(f"{plc} {dev}: 횟수는 숫자여야 합니다.")
        if cnt < 1 or cnt > MAX_COUNT_PER_ALARM:
            raise ValueError(f"{plc} {dev}: 횟수는 1~{MAX_COUNT_PER_ALARM}이어야 합니다.")
        raw_dur = it["durationMin"] if "durationMin" in it else it.get("duration_min", default_duration)
        out.append({"plc_code": plc, "device": dev, "occur_count": cnt,
                    "duration_min": normalize_duration(raw_dur),
                    "note": (str(it.get("note") or "").strip()[:200] or None)})
    total = sum(r["occur_count"] for r in out)
    if total > MAX_PER_DAY:
        raise ValueError(f"하루 발생 합계는 {MAX_PER_DAY}건 이하여야 합니다. (지금 {total}건)")
    return out


def normalize_policy_items(items) -> list:
    out = []
    for it in items or []:
        it = it or {}
        plc = str(it.get("plcCode") or "").strip()
        dev = str(it.get("device") or "").strip().upper()
        if not plc or not DEVICE_RE.fullmatch(dev):
            raise ValueError(f"알람 주소가 올바르지 않습니다: {plc or '-'} {dev or '-'}")
        pr = str(it.get("priority") or "NORMAL").strip().upper()
        if pr not in PRIORITIES:
            raise ValueError(f"{plc} {dev}: 우선순위는 긴급 또는 일반이어야 합니다.")
        if pr == "CRITICAL":
            cnt = 1
        else:
            try:
                cnt = int(it.get("notifyCount") or 1)
            except (TypeError, ValueError):
                raise ValueError(f"{plc} {dev}: 알림 횟수는 숫자여야 합니다.")
            if cnt < 1 or cnt > 999:
                raise ValueError(f"{plc} {dev}: 알림 횟수는 1~999이어야 합니다.")
        use = "N" if str(it.get("useYn") or "Y").upper() == "N" else "Y"
        out.append({"plc_code": plc, "device": dev, "priority": pr, "notify_count": cnt, "use_yn": use,
                    "alarm_name": (str(it.get("name") or "").strip()[:200] or None)})
    return out


def day_window(plan_date, created_at=None):
    """발생을 흩뿌릴 구간 (시작, 끝). 오늘 계획을 낮에 만들었으면 '지금+1분 ~ 끝'. 시작 ≥ 끝이면 빈 구간."""
    d = parse_date(plan_date)
    start = datetime(d.year, d.month, d.day, *DAY_START)
    end = datetime(d.year, d.month, d.day, *DAY_END) if DAY_END else datetime(d.year, d.month, d.day) + timedelta(days=1)
    if created_at is not None and created_at.date() == d:
        nxt = (created_at + timedelta(minutes=1)).replace(second=0, microsecond=0)
        start = max(start, nxt)
    return start, end


def occurrence_times(seed_key, n, start, end) -> list:
    """n번을 start~end 에 고르게 흩뿌린 시각(분 단위, 오름차순). 같은 seed_key·구간이면 늘 같은 결과.
       구간을 n칸으로 나눠 칸마다 앞쪽 60% 안의 무작위 분 — 같은 알람의 발생끼리 겹치지 않게."""
    if n <= 0 or end <= start:
        return []
    rng = random.Random(str(seed_key))
    span = (end - start).total_seconds() / 60.0
    slot = span / n
    out = []
    for i in range(n):
        m = int(i * slot + rng.random() * slot * 0.6)
        out.append(start + timedelta(minutes=min(m, max(0, int(span) - 1))))
    return sorted(out)


def burst_groups(seed_key, wants, nb=None) -> list:
    """{알람: 남은 횟수} → 묶음 목록 [[알람, ...], ...]. 묶음마다 5~6건, 맨 앞 알람은 2~3번(반복), 나머지는 다른 알람.
       같은 seed_key·입력이면 늘 같은 결과."""
    rng = random.Random(str(seed_key))
    rem = {k: int(v) for k, v in wants.items() if int(v) > 0}
    total = sum(rem.values())
    if not total:
        return []
    if nb is None:
        nb = max(1, round(total / BURST_SIZE))
        n_rep = sum(1 for v in rem.values() if v >= 2)
        if n_rep:                               # 반복할 알람 수보다 묶음이 많으면 반복 없는 묶음이 생긴다 → 묶음 수를 맞춤
            nb = min(nb, n_rep)
    nb = max(1, min(nb, total))
    sizes = [total // nb + (1 if i < total % nb else 0) for i in range(nb)]
    rng.shuffle(sizes)
    order = lambda: sorted((k for k in rem if rem[k] > 0), key=lambda k: (-rem[k], rng.random()))
    groups = []
    for size in sizes:
        g, keys = [], order()
        if not keys:
            break
        head = keys[0]
        r = min(rem[head], size, rem[head] if rem[head] <= 3 else rng.choice((2, 3)))
        g += [head] * r
        rem[head] -= r
        # 나머지 칸은 1번짜리 알람부터 (횟수 많은 알람은 다음 묶음의 반복용으로 남긴다)
        for k in sorted((k for k in rem if rem[k] > 0), key=lambda k: (rem[k], rng.random())):
            if len(g) >= size:
                break
            if k not in g:
                g.append(k); rem[k] -= 1
        while len(g) < size and any(rem[k] > 0 for k in g):     # 다른 알람이 모자라면 이 묶음 알람을 한 번 더
            k = next(k for k in g if rem[k] > 0)
            g.append(k); rem[k] -= 1
        groups.append(g)
    i = 0
    for k in order():                                            # 남은 것은 묶음마다 하나씩 더
        while rem[k] > 0:
            groups[i % len(groups)].append(k); rem[k] -= 1; i += 1
    return groups


def lot_slots(plan_date, lot_min, start, end):
    """그날 LOT 칸 안쪽 구간들 [(가, 나)] — 칸 k = 00:00 + k*lot_min. start 이후·end 이전 부분만, 20분 미만이면 뺀다."""
    d = parse_date(plan_date)
    day0 = datetime(d.year, d.month, d.day)
    out = []
    for k in range(max(1, 1440 // lot_min)):
        a = max(day0 + timedelta(minutes=k * lot_min + LOT_HEAD_MIN), start)
        b = min(day0 + timedelta(minutes=(k + 1) * lot_min - LOT_TAIL_MIN), end)
        if (b - a).total_seconds() >= 20 * 60:
            out.append((a, b))
    return out


def burst_times(seed_key, groups, slots, durations=None) -> list:
    """묶음 목록 + LOT 칸 구간 → [(알람, 시각)] (오름차순). 묶음 i 는 칸 i 안에 퍼진다.
       반복 알람은 칸을 반복 수로 나눠 한 번씩(서로 떨어짐), 나머지는 칸 안 다른 분. 같은 알람은 (켜 둘 시간+1분) 이상 띄운다."""
    if not groups or not slots:
        return []
    rng = random.Random(str(seed_key) + "|t")
    if len(groups) > len(slots):                                 # 칸이 모자라면 뒤 묶음을 앞 묶음에 합친다
        merged = [list(g) for g in groups[:len(slots)]]
        for i, g in enumerate(groups[len(slots):]):
            merged[i % len(slots)] += g
        groups = merged
    out = []
    for g, (a, b) in zip(groups, slots):
        span = int((b - a).total_seconds() // 60)
        used, last = set(), {}
        head = [k for k in g if k == g[0]]
        rest = [k for k in g if k != g[0]]
        part = span / len(head)
        plan = [(k, int(i * part + rng.uniform(0.15, 0.85) * part)) for i, k in enumerate(head)]
        plan += [(k, rng.randrange(span)) for k in rest]
        for k, m in sorted(plan, key=lambda x: x[1]):
            dur = (durations or {}).get(k)
            gap = max(3, (dur if isinstance(dur, int) else DEFAULT_DURATION) + 1)
            if k in last and m < last[k] + gap:
                m = last[k] + gap
            while m in used:
                m += 1
            m = min(m, span - 1)
            used.add(m)
            last[k] = m
            out.append((k, a + timedelta(minutes=m)))
    return sorted(out, key=lambda x: (x[1], x[0]))


def plan_runs_diff(fac_code, plan_date, plan_rows, run_rows, now):
    """계획 ↔ 이미 만든 실행 기록 맞추기 → (지울 PLANNED id 목록, 새로 넣을 행 목록)
       - 알람마다 '이미 지나간 발생(PLANNED 아닌 것)' 수를 빼고 남은 횟수만큼 PLANNED 가 있어야 한다.
       - 모두 맞으면 그대로 둔다(멱등). 하나라도 다르면 그날 PLANNED 를 모두 지우고 남은 횟수를 지금 이후로
         LOT 묶음(burst_groups / burst_times)으로 다시 짠다 (2026-12-16 — 예전엔 알람마다 따로 흩뿌렸다).
       - 짤 구간이 없으면(20시 넘어 만든 계획) SKIPPED 로 남긴다."""
    d = parse_date(plan_date)
    plan = {(r["plc_code"], str(r["device"]).upper()): int(r["occur_count"] or 0) for r in plan_rows}
    durs = {(r["plc_code"], str(r["device"]).upper()): r.get("duration_min") for r in plan_rows}
    by_alarm = {}
    for r in run_rows:
        by_alarm.setdefault((r["plc_code"], str(r["device"]).upper()), []).append(r)
    wants, planned_all, mismatch = {}, [], False
    for key in sorted(set(plan) | set(by_alarm)):
        runs = by_alarm.get(key, [])
        planned = [r for r in runs if r["status"] == "PLANNED"]
        done = [r for r in runs if r["status"] != "PLANNED"]
        want = max(0, plan.get(key, 0) - len(done))
        planned_all += planned
        if want:
            wants[key] = want
        if len(planned) != want:
            mismatch = True
    if not mismatch:
        return [], []
    delete_ids = [r["id"] for r in planned_all]
    next_seq = {k: max([int(r["seq"]) for r in by_alarm.get(k, [])] or [0]) + 1 for k in wants}
    start, end = day_window(d, now if now.date() == d else None)
    n_done = sum(1 for r in run_rows if r["status"] != "PLANNED")
    seed = f"{fac_code}|{d.isoformat()}|{n_done}"
    slots = lot_slots(d, LOT_MIN.get(fac_code, LOT_MIN_DEFAULT), start, end)
    times = burst_times(seed, burst_groups(seed, wants, len(slots) or None), slots, durs)
    inserts = []
    if times:
        for key, t in times:
            inserts.append({"plc_code": key[0], "device": key[1], "seq": next_seq[key], "on_at": t,
                            "status": "PLANNED", "message": None})
            next_seq[key] += 1
    else:
        for key, want in wants.items():
            for i in range(want):
                inserts.append({"plc_code": key[0], "device": key[1], "seq": next_seq[key] + i, "on_at": end,
                                "status": "SKIPPED", "message": "계획을 넣은 시각이 그날 마지막 LOT 칸을 지남"})
    return delete_ids, inserts


def off_reason(run, duration_min, now, acked=False):
    """켜져 있는 발생 하나 → 끌 이유 문구, 아직 둘 거면 None.
       duration 0 은 비트를 끄지 않는다 — 날짜가 바뀌면 기록만 끝낸다(호출 쪽이 비트는 건드리지 않음)."""
    on_at = run["on_at"]
    if duration_min == 0:
        return "0분: 날짜가 바뀌어 기록만 끝냄" if now.date() > on_at.date() else None
    if duration_min is None:
        if acked:
            return "조치완료"
        if now >= on_at + timedelta(minutes=MAX_ACK_WAIT_MIN):
            return f"조치완료 없이 {MAX_ACK_WAIT_MIN}분 지남"
        return None
    if now >= on_at + timedelta(minutes=int(duration_min)):
        return f"{int(duration_min)}분 지남"
    return None


def month_bounds(month):
    s = str(month or "").strip()
    if not MONTH_RE.fullmatch(s):
        raise ValueError("월 형식은 YYYY-MM 이어야 합니다.")
    y, m = int(s[:4]), int(s[5:])
    if not 1 <= m <= 12:
        raise ValueError("월이 올바르지 않습니다.")
    first = date(y, m, 1)
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return first, nxt


# =============================================
# DB
# =============================================
def _query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _tx():
    from app.core.db_query import engine
    return engine.begin()


def _exec(conn, sql, params=None):
    from sqlalchemy import text
    return conn.execute(text(sql), params or {}).rowcount


def get_config(key, default=None):
    try:
        rows = _query(f"SELECT config_value FROM {SCHEMA}.bot_adm_config WHERE config_key = :k", {"k": key})
    except Exception:
        return default
    return str(rows[0]["config_value"]).strip() if rows else default


def set_config(key, value, desc):
    with _tx() as c:
        _exec(c, f"""INSERT INTO {SCHEMA}.bot_adm_config (config_key, config_value, description) VALUES (:k, :v, :d)
                     ON DUPLICATE KEY UPDATE config_value = :v""", {"k": key, "v": str(value), "d": desc})


def is_enabled():
    return (get_config(CFG_ENABLED, "N") or "N").upper() == "Y"


def default_duration():
    v = get_config(CFG_DEFAULT_DURATION, str(DEFAULT_DURATION))
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return DEFAULT_DURATION


def set_default_duration(minutes, user=None):
    """기본 지속 분을 바꾸고 오늘 이후의 모든 설비 계획 행도 같은 값으로 → 바뀐 행 수"""
    n = int(minutes)
    if n < 0 or n > 600:
        raise ValueError("지속 시간은 0~600분이어야 합니다.")
    set_config(CFG_DEFAULT_DURATION, n, "알람 발생 달력 새 행의 지속 분 (시험 2, 실제 설비 연동 0=끄지 않음)")
    with _tx() as c:
        return _exec(c, f"""UPDATE {SCHEMA}.bot_adm_alarm_plan SET duration_min = :n, updated_by = :u
                            WHERE plan_date >= CURDATE()""", {"n": n, "u": user})


def facilities():
    """알람 관리 대상 설비 — 사용 중이고 수집기(BIGDATA) PLC 가 연결된 설비"""
    return _query(f"""
        SELECT f.fac_code, f.fac_name, COUNT(DISTINCT p.id) AS plc_count
        FROM {SCHEMA}.bot_mst_facility f
        JOIN {SCHEMA}.bot_adm_plc_facility pf ON pf.fac_code = f.fac_code AND pf.use_yn = 'Y'
        JOIN {SCHEMA}.bot_adm_plc p ON p.id = pf.plc_id AND p.use_yn = 'Y' AND p.value_source = 'BIGDATA'
        WHERE f.use_yn = 'Y'
        GROUP BY f.fac_code, f.fac_name
        ORDER BY f.fac_code""")


def facility_plcs(fac_code):
    return _query(f"""
        SELECT p.id, p.plc_code, p.plc_name FROM {SCHEMA}.bot_adm_plc p
        JOIN {SCHEMA}.bot_adm_plc_facility pf ON pf.plc_id = p.id
        WHERE pf.fac_code = :f AND pf.use_yn = 'Y' AND p.use_yn = 'Y' AND p.value_source = 'BIGDATA'
        ORDER BY pf.sort_order, p.id""", {"f": fac_code})


def _comments(plc_id, devices):
    devs = sorted({str(d).upper() for d in devices})
    if not devs:
        return {}
    params = {"p": int(plc_id)}
    names = []
    for i, d in enumerate(devs):
        params[f"d{i}"] = d
        names.append(f":d{i}")
    rows = _query(f"""SELECT device, comment FROM {SCHEMA}.bot_adm_plc_device_comment
                      WHERE plc_id = :p AND device IN ({", ".join(names)})""", params)
    return {str(r["device"]).upper(): (r.get("comment") or "").strip() for r in rows}


def policy_rows(fac_code):
    return _query(f"""SELECT plc_code, device, alarm_name, priority, notify_count, use_yn, updated_at, updated_by
                      FROM {SCHEMA}.bot_adm_alarm_policy WHERE fac_code = :f""", {"f": fac_code})


def save_policy(fac_code, items, user=None):
    rows = normalize_policy_items(items)
    n = 0
    with _tx() as c:
        for r in rows:
            n += _exec(c, f"""
                INSERT INTO {SCHEMA}.bot_adm_alarm_policy
                  (fac_code, plc_code, device, alarm_name, priority, notify_count, use_yn, updated_at, updated_by)
                VALUES (:f, :plc, :dev, :name, :pr, :cnt, :use, NOW(), :u)
                ON DUPLICATE KEY UPDATE alarm_name = :name, priority = :pr, notify_count = :cnt, use_yn = :use,
                                        updated_at = NOW(), updated_by = :u""",
                       {"f": fac_code, "plc": r["plc_code"], "dev": r["device"], "name": r["alarm_name"],
                        "pr": r["priority"], "cnt": r["notify_count"], "use": r["use_yn"], "u": user}) and 1
    return n


def month_totals(fac_code, month):
    first, nxt = month_bounds(month)
    rows = _query(f"""SELECT plan_date, SUM(occur_count) AS total, COUNT(*) AS alarms
                      FROM {SCHEMA}.bot_adm_alarm_plan
                      WHERE fac_code = :f AND plan_date >= :a AND plan_date < :b
                      GROUP BY plan_date ORDER BY plan_date""", {"f": fac_code, "a": first, "b": nxt})
    return [{"date": parse_date(r["plan_date"]).isoformat(), "total": int(r["total"] or 0),
             "alarms": int(r["alarms"] or 0)} for r in rows]


def day_rows(fac_code, plan_date):
    d = parse_date(plan_date)
    return _query(f"""SELECT plc_code, device, occur_count, duration_min, note, updated_at, updated_by
                      FROM {SCHEMA}.bot_adm_alarm_plan WHERE fac_code = :f AND plan_date = :d
                      ORDER BY plc_code, device""", {"f": fac_code, "d": d})


def _replace_day(c, fac_code, d, rows, user):
    _exec(c, f"DELETE FROM {SCHEMA}.bot_adm_alarm_plan WHERE fac_code = :f AND plan_date = :d", {"f": fac_code, "d": d})
    for r in rows:
        _exec(c, f"""INSERT INTO {SCHEMA}.bot_adm_alarm_plan
                       (fac_code, plan_date, plc_code, device, occur_count, duration_min, note, updated_at, updated_by)
                     VALUES (:f, :d, :plc, :dev, :cnt, :dur, :note, NOW(), :u)""",
              {"f": fac_code, "d": d, "plc": r["plc_code"], "dev": r["device"], "cnt": r["occur_count"],
               "dur": r["duration_min"], "note": r["note"], "u": user})


def save_day(fac_code, plan_date, items, user=None):
    d = parse_date(plan_date)
    rows = normalize_day_items(items, default_duration())
    with _tx() as c:
        _replace_day(c, fac_code, d, rows, user)
    return {"date": d.isoformat(), "total": sum(r["occur_count"] for r in rows), "alarms": len(rows)}


def _source_rows(fac_code, from_date):
    src = [{"plcCode": r["plc_code"], "device": r["device"], "occurCount": r["occur_count"],
            "durationMin": r["duration_min"], "note": r["note"]} for r in day_rows(fac_code, from_date)]
    if not src:
        raise ValueError("복사할 날짜에 계획이 없습니다.")
    return normalize_day_items(src)


def copy_day(fac_code, from_date, to_dates, user=None):
    src_d = parse_date(from_date)
    targets = sorted({parse_date(t) for t in to_dates or []} - {src_d})
    if not targets:
        raise ValueError("붙여넣을 날짜를 골라 주세요.")
    if len(targets) > MAX_RANGE_DAYS:
        raise ValueError(f"한 번에 {MAX_RANGE_DAYS}일까지 붙여넣을 수 있습니다.")
    rows = _source_rows(fac_code, src_d)
    with _tx() as c:
        for d in targets:
            _replace_day(c, fac_code, d, rows, user)
    return [d.isoformat() for d in targets]


def apply_range(fac_code, from_date, start, end, user=None):
    targets = dates_in_range(start, end, exclude=from_date)
    if not targets:
        raise ValueError("적용할 날짜가 없습니다.")
    rows = _source_rows(fac_code, from_date)
    with _tx() as c:
        for d in targets:
            _replace_day(c, fac_code, d, rows, user)
    return [d.isoformat() for d in targets]


def run_rows(fac_code, plan_date):
    return _query(f"""SELECT id, plc_code, device, seq, on_at, off_at, status, message
                      FROM {SCHEMA}.bot_adm_alarm_plan_run WHERE fac_code = :f AND plan_date = :d
                      ORDER BY on_at, plc_code, device, seq""", {"f": fac_code, "d": parse_date(plan_date)})


def _set_run(run_id, status, message=None, on_at=None, off_at=None):
    with _tx() as c:
        _exec(c, f"""UPDATE {SCHEMA}.bot_adm_alarm_plan_run
                     SET status = :s, message = :m, on_at = COALESCE(:on_at, on_at), off_at = COALESCE(:off_at, off_at)
                     WHERE id = :id""", {"s": status, "m": (message or None) and str(message)[:300],
                                         "on_at": on_at, "off_at": off_at, "id": run_id})


def _acked(fac_code, plc_code, device, since):
    rows = _query(f"""SELECT id FROM {SCHEMA}.bot_adm_notice
                      WHERE fac_code = :f AND source_key = :k AND status = 'ACKED' AND acked_at >= :t LIMIT 1""",
                  {"f": fac_code, "k": f"EQUIP:{plc_code}:{device}", "t": since})
    return bool(rows)


def sync_runs(fac_code, plan_date, now):
    """오늘 계획 → 실행 기록(PLANNED) 맞추기. 바뀐 게 없으면 DB 를 건드리지 않는다."""
    d = parse_date(plan_date)
    plan = day_rows(fac_code, d)
    runs = run_rows(fac_code, d)
    delete_ids, inserts = plan_runs_diff(fac_code, d, plan, runs, now)
    if not delete_ids and not inserts:
        return 0
    with _tx() as c:
        for rid in delete_ids:
            _exec(c, f"DELETE FROM {SCHEMA}.bot_adm_alarm_plan_run WHERE id = :id AND status = 'PLANNED'", {"id": rid})
        for r in inserts:
            _exec(c, f"""INSERT IGNORE INTO {SCHEMA}.bot_adm_alarm_plan_run
                           (fac_code, plan_date, plc_code, device, seq, on_at, status, message)
                         VALUES (:f, :d, :plc, :dev, :seq, :on_at, :s, :m)""",
                  {"f": fac_code, "d": d, "plc": r["plc_code"], "dev": r["device"], "seq": r["seq"],
                   "on_at": r["on_at"], "s": r["status"], "m": r["message"]})
    _log(f"{fac_code} {d} 시각표 맞춤 — 지움 {len(delete_ids)} 새로 {len(inserts)}")
    return len(delete_ids) + len(inserts)


# =============================================
# 수집기 / 시뮬레이터
# =============================================
def collector_base():
    try:
        rows = _query(f"""SELECT api_base_url FROM {SCHEMA}.bot_adm_source
                          WHERE source_kind = 'BIGDATA_API' AND use_yn = 'Y' ORDER BY sort_order LIMIT 1""")
    except Exception:
        rows = []
    base = (rows[0].get("api_base_url") if rows else None) or FALLBACK_BASE
    return str(base).strip().rstrip("/")


class SimClient:
    """수집기 시뮬레이터 제어 API — 키는 헤더에만 넣고 로그에는 쓰지 않는다."""

    def __init__(self, base=None, key=None, transport=None):
        import app.core.db_query  # noqa: F401  (.env 로드)
        self.base = (base or collector_base()).rstrip("/")
        self.key = (key if key is not None else os.getenv("BIGDATA_SIM_PANEL_KEY") or "").strip()
        self._transport = transport
        self._client = None

    @property
    def configured(self):
        return bool(self.key)

    def _c(self):
        import httpx
        if self._client is None:
            self._client = httpx.AsyncClient(transport=self._transport, timeout=httpx.Timeout(8.0, connect=3.0))
        return self._client

    async def plcs(self) -> list:
        if not self.configured:
            raise RuntimeError("시뮬레이터 키(BIGDATA_SIM_PANEL_KEY)가 설정되지 않았습니다.")
        r = await self._c().get(self.base + "/sim/api/plcs", headers={"X-Sim-Key": self.key})
        if r.status_code != 200:
            raise RuntimeError(f"시뮬레이터 PLC 목록 응답 오류 ({r.status_code})")
        return list((r.json() or {}).get("plcs") or [])

    async def set(self, equip, action, **form):
        if not self.configured:
            raise RuntimeError("시뮬레이터 키(BIGDATA_SIM_PANEL_KEY)가 설정되지 않았습니다.")
        data = {"equip": str(int(equip)), "action": action, **{k: str(v) for k, v in form.items()}}
        r = await self._c().post(self.base + "/sim/api/set", headers={"X-Sim-Key": self.key}, data=data)
        if r.status_code != 200:
            try:
                msg = str((r.json() or {}).get("error") or "")[:150]
            except ValueError:
                msg = ""
            raise RuntimeError(f"시뮬레이터 {action} 실패 ({r.status_code}) {msg}".strip())
        _driven_equips.add(int(equip))
        return True

    async def bit(self, equip, address, on):
        return await self.set(equip, "bit", address=address, on=1 if on else 0)

    async def release_all(self, equip):
        return await self.set(equip, "releaseAll")

    async def aclose(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None


async def alarm_tags(client, plc_code):
    """PLC 코드 → (equipId 또는 None, [수집기 ALARM 태그 행])"""
    from app.core.bigdata_status import _tags
    info = await client.find_plc(plc_code)
    if not info:
        return None, []
    tags = [t for t in await _tags(client, info["equipId"]) if str(t.get("storeMode") or "").upper() == "ALARM"]
    tags.sort(key=lambda t: (str(t.get("address"))[:1], len(str(t.get("address"))), str(t.get("address"))))
    return int(info["equipId"]), tags


def _tag_desc(tag):
    d = [s.strip() for s in str(tag.get("description") or "").split(" / ") if s.strip()]
    if len(d) > 1:
        d = d[1:]
    return " / ".join(d)


async def facility_alarms(fac_code):
    """설비의 알람 목록 (수집기 ALARM 태그 + 저장된 우선순위) → {items, plcs, errors}"""
    from app.core.bigdata_status import _client
    plcs = await asyncio.to_thread(facility_plcs, fac_code)
    saved = {(r["plc_code"], str(r["device"]).upper()): r for r in await asyncio.to_thread(policy_rows, fac_code)}
    sim_ids, errors = set(), []
    sim = SimClient()
    try:
        sim_ids = {int(p.get("equipId")) for p in await sim.plcs() if p.get("equipId") is not None}
    except Exception as e:
        errors.append(f"시뮬레이터 PLC 목록을 읽지 못함: {e}")
    finally:
        await sim.aclose()
    items, plc_out = [], []
    client = _client()
    try:
        for p in plcs:
            try:
                equip, tags = await alarm_tags(client, p["plc_code"])
            except Exception as e:
                errors.append(f"{p['plc_code']}: 수집기 태그를 읽지 못함 ({e})")
                equip, tags = None, []
            comments = await asyncio.to_thread(_comments, p["id"], [t["address"] for t in tags])
            plc_out.append({"plcCode": p["plc_code"], "plcName": p.get("plc_name") or p["plc_code"],
                            "equipId": equip, "alarmCount": len(tags), "simulator": equip in sim_ids})
            for t in tags:
                dev = str(t["address"]).upper()
                s = saved.get((p["plc_code"], dev))
                name = " ".join(str(comments.get(dev) or (s or {}).get("alarm_name") or _tag_desc(t) or dev).split())
                items.append({"plcCode": p["plc_code"], "plcName": p.get("plc_name") or p["plc_code"], "device": dev,
                              "name": name, "priority": (s or {}).get("priority") or "NORMAL",
                              "notifyCount": int((s or {}).get("notify_count") or 1),
                              "useYn": (s or {}).get("use_yn") or "Y", "saved": bool(s)})
    finally:
        await client.aclose()
    return {"items": items, "plcs": plc_out, "errors": errors}


# =============================================
# 구동 (1분마다)
# =============================================
async def _drive_facility(fac_code, now, client, sim, sim_ids):
    """설비 하나 한 번 — {on, off, forced, errors}"""
    from app.core.plc_active import is_on
    res = {"on": 0, "off": 0, "forced": 0, "errors": []}
    today = now.date()
    await asyncio.to_thread(sync_runs, fac_code, today, now)
    plan = {(r["plc_code"], str(r["device"]).upper()): r for r in await asyncio.to_thread(day_rows, fac_code, today)}
    plcs = await asyncio.to_thread(facility_plcs, fac_code)
    plc_equip = {}
    for p in plcs:
        try:
            equip, tags = await alarm_tags(client, p["plc_code"])
        except Exception as e:
            res["errors"].append(f"{p['plc_code']}: {e}")
            continue
        if equip is not None and equip in sim_ids:
            plc_equip[p["plc_code"]] = (equip, [str(t["address"]).upper() for t in tags])

    def dur_of(plc_code, device, plan_date):
        if plan_date == today:
            r = plan.get((plc_code, device))
            return r["duration_min"] if r else DEFAULT_DURATION
        rows = _query(f"""SELECT duration_min FROM {SCHEMA}.bot_adm_alarm_plan
                          WHERE fac_code = :f AND plan_date = :d AND plc_code = :p AND device = :v""",
                      {"f": fac_code, "d": plan_date, "p": plc_code, "v": device})
        return rows[0]["duration_min"] if rows else DEFAULT_DURATION

    # 1) 켜져 있는 발생 — 끌 때가 됐으면 끈다 (어제 켠 것 포함)
    live = await asyncio.to_thread(_query, f"""
        SELECT id, plan_date, plc_code, device, seq, on_at, status FROM {SCHEMA}.bot_adm_alarm_plan_run
        WHERE fac_code = :f AND status = 'ON' ORDER BY on_at""", {"f": fac_code})
    keep_on = set()
    for r in live:
        key = (r["plc_code"], str(r["device"]).upper())
        dur = await asyncio.to_thread(dur_of, key[0], key[1], parse_date(r["plan_date"]))
        acked = dur is None and await asyncio.to_thread(_acked, fac_code, key[0], key[1], r["on_at"])
        reason = off_reason(r, dur, now, acked)
        if reason is None:
            keep_on.add(key)
            continue
        eq = plc_equip.get(key[0])
        try:
            if eq and dur != 0:
                await sim.bit(eq[0], key[1], False)
                _forced_off.add((eq[0], key[1]))
            await asyncio.to_thread(_set_run, r["id"], "OFF", reason, None, now)
            res["off"] += 1
        except Exception as e:
            await asyncio.to_thread(_set_run, r["id"], "ERROR", f"끄기 실패: {e}", None, now)
            res["errors"].append(str(e))

    # 2) 시각이 된 발생 — 켠다
    due = await asyncio.to_thread(_query, f"""
        SELECT id, plc_code, device, seq, on_at FROM {SCHEMA}.bot_adm_alarm_plan_run
        WHERE fac_code = :f AND plan_date = :d AND status = 'PLANNED' AND on_at <= :now ORDER BY on_at""",
                                  {"f": fac_code, "d": today, "now": now})
    for r in due:
        key = (r["plc_code"], str(r["device"]).upper())
        if now - r["on_at"] > timedelta(minutes=LATE_SKIP_MIN):
            await asyncio.to_thread(_set_run, r["id"], "SKIPPED", "서버가 멈춰 있던 동안 지나감")
            continue
        eq = plc_equip.get(key[0])
        if not eq:
            await asyncio.to_thread(_set_run, r["id"], "ERROR", "시뮬레이터에 없는 PLC라 켤 수 없음")
            continue
        if key[1] not in eq[1]:
            await asyncio.to_thread(_set_run, r["id"], "ERROR", "수집기 알람 태그가 아님")
            continue
        if key in keep_on:
            # 같은 알람이 아직 켜져 있으면 앞 발생을 끝난 것으로 두고 이어서 켠다
            await asyncio.to_thread(_query_exec_close_prev, fac_code, key, now)
        try:
            if key not in keep_on:
                await sim.bit(eq[0], key[1], True)
            _forced_off.discard((eq[0], key[1]))
            dur = (plan.get(key) or {}).get("duration_min", DEFAULT_DURATION)
            msg = "0분: 자동으로 끄지 않음" if dur == 0 else None
            await asyncio.to_thread(_set_run, r["id"], "ON", msg, now)
            keep_on.add(key)
            res["on"] += 1
        except Exception as e:
            await asyncio.to_thread(_set_run, r["id"], "ERROR", f"켜기 실패: {e}")
            res["errors"].append(str(e))

    # 3) 켜져 있으면 안 되는 알람 비트 — 강제 OFF (이미 OFF 로 고정한 비트는 값이 1일 때만 다시 보낸다)
    for plc_code, (equip, addrs) in plc_equip.items():
        rest = [a for a in addrs if (plc_code, a) not in keep_on]
        if not rest:
            continue
        try:
            vals = {str(k).upper(): v for k, v in ((await client.values(equip, rest)).get("values") or {}).items()}
        except Exception as e:
            res["errors"].append(f"{plc_code} 현재값: {e}")
            vals = {}
        for a in rest:
            if (equip, a) in _forced_off and is_on(vals.get(a), "ALARM") is not True:
                continue
            try:
                await sim.bit(equip, a, False)
                _forced_off.add((equip, a))
                res["forced"] += 1
            except Exception as e:
                res["errors"].append(str(e))
                break
    return res


def _query_exec_close_prev(fac_code, key, now):
    with _tx() as c:
        _exec(c, f"""UPDATE {SCHEMA}.bot_adm_alarm_plan_run SET status = 'OFF', off_at = :now, message = '다음 발생으로 이어짐'
                     WHERE fac_code = :f AND plc_code = :p AND device = :d AND status = 'ON'""",
              {"now": now, "f": fac_code, "p": key[0], "d": key[1]})


async def release_driven(sim=None, equips=None):
    """시뮬레이터 PLC 를 원래 자동 신호로 (releaseAll) → 돌려놓은 equipId 목록"""
    own = sim is None
    sim = sim or SimClient()
    done = []
    try:
        if equips is None:
            ids = set(_driven_equips)
            try:
                fac_plcs = set()
                for f in await asyncio.to_thread(facilities):
                    fac_plcs |= {p["plc_code"] for p in await asyncio.to_thread(facility_plcs, f["fac_code"])}
                from app.core.bigdata_status import _client
                client = _client()
                try:
                    for code in fac_plcs:
                        info = await client.find_plc(code)
                        if info:
                            ids.add(int(info["equipId"]))
                finally:
                    await client.aclose()
                sim_ids = {int(p["equipId"]) for p in await sim.plcs() if p.get("equipId") is not None}
                ids &= sim_ids
            except Exception as e:
                _log(f"돌려놓을 PLC 목록을 다 읽지 못함: {e}")
            equips = sorted(ids)
        for e in equips:
            try:
                await sim.release_all(e)
                done.append(e)
            except Exception as ex:
                _log(f"releaseAll 실패 equip={e}: {ex}")
        _driven_equips.difference_update(done)
        _forced_off.difference_update({k for k in _forced_off if k[0] in done})
        # 켜 둔 발생은 끝난 것으로
        await asyncio.to_thread(_close_all_on, "달력 중지 — 시뮬레이터 자동 신호로 돌아감")
    finally:
        if own:
            await sim.aclose()
    return done


def _close_all_on(message):
    with _tx() as c:
        _exec(c, f"UPDATE {SCHEMA}.bot_adm_alarm_plan_run SET status = 'OFF', off_at = NOW(), message = :m WHERE status = 'ON'",
              {"m": message})


async def run_once(now=None):
    global _prev_enabled
    now = (now or datetime.now()).replace(microsecond=0)
    enabled = await asyncio.to_thread(is_enabled)
    _status.update(lastRun=now.isoformat(timespec="seconds"), enabled=enabled, error=None)
    if not enabled:
        if _prev_enabled:
            done = await release_driven()
            _log(f"달력 중지 — 시뮬레이터 원래대로 equip={done}")
        _prev_enabled = False
        return _status
    _prev_enabled = True
    from app.core.bigdata_status import _client
    sim = SimClient()
    client = _client()
    try:
        sim_ids = {int(p["equipId"]) for p in await sim.plcs() if p.get("equipId") is not None}
        for f in await asyncio.to_thread(facilities):
            try:
                r = await _drive_facility(f["fac_code"], now, client, sim, sim_ids)
            except Exception as e:
                r = {"error": str(e)}
                _log(f"{f['fac_code']} 구동 실패: {e}")
            # ✅ 2026-12-08: 켜고 끈 실행 기록 → 알람 이력(bot_prc_alarm) — 챗봇 LOT 조회 '알람 이력'에 보이게
            try:
                from app.core.alarm_plan_history import sync_history
                r["history"] = await asyncio.to_thread(sync_history, f["fac_code"], now)
            except Exception as e:
                _log(f"{f['fac_code']} 알람 이력 기록 실패: {e}")
            _status["facilities"][f["fac_code"]] = {**r, "at": now.isoformat(timespec="seconds")}
            if r.get("on") or r.get("off"):
                _log(f"{f['fac_code']} 켬 {r.get('on')} 끔 {r.get('off')} 강제OFF {r.get('forced')}")
    except Exception as e:
        _status["error"] = str(e)
        _log(f"구동 실패: {e}")
    finally:
        await sim.aclose()
        await client.aclose()
    return _status


async def alarm_plan_loop():
    """main.py startup 에서 띄운다. ALARM_PLAN_LOOP=0 이면 돌지 않는다."""
    if os.getenv("ALARM_PLAN_LOOP", "1") == "0":
        _log("ALARM_PLAN_LOOP=0 — 알람 발생 달력을 돌리지 않습니다")
        return
    await asyncio.sleep(20)
    while True:
        t0 = time.monotonic()
        try:
            await run_once()
        except Exception as e:
            _log(f"루프 오류: {e}")
        await asyncio.sleep(max(5, LOOP_SEC - (time.monotonic() - t0)))


async def set_enabled(on, user=None):
    """스위치 저장. 끄면 바로 시뮬레이터를 원래대로 돌린다."""
    global _prev_enabled
    set_config(CFG_ENABLED, "Y" if on else "N",
               "알람 발생 달력대로 시뮬레이터 알람 비트를 켜고 끔 (Y/N, N이면 시뮬레이터 자동 신호)")
    released = []
    if not on:
        released = await release_driven()
        _prev_enabled = False
    _log(f"스위치 {'사용' if on else '중지'} user={user or '-'} released={released}")
    return released


def status():
    return dict(_status)
