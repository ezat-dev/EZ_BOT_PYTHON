"""
알림 (2026-12-02, 2026-12-03 규칙 변경) — 위젯 프롬프트 창 알림 목록과 이력.

구분 (category)
  EQUIP     설비알람     지금 켜진 "ON이면 이상" 신호 (plc_active)                     → 위젯: 차근차근 점검 · 래더 보기
                         우선순위·횟수는 bot_adm_alarm_policy (관리 화면 '알람 관리')
                           CRITICAL(긴급)  켜지면 바로 — 항목 앞에 "[긴급] "
                           NORMAL(일반)    오늘(00:00부터) notify_count 번째 발생부터 — 내용에 "오늘 N번째"
                           use_yn 'N'      알리지 않음 / 줄이 없으면 NORMAL·1회 / 표가 없으면 정책 없음으로 본다
                         신호가 꺼지면 바로(다음 판정 1번) 완료.
  HARDNESS  경도         생산 중인 제품의 경도가 기준 상한·하한 밖 / 한쪽 쏠림          → 위젯: 기준정보 확인
  TEMP      온도         (2026-12-07, 예전 STANDARD 기준정보알람을 셋으로 나눔)
  CP        CP           생산 중인 작업(시작 있음·종료 없음)의 현재값이 패턴의 절대 하한~상한 밖 → 발생(fault)
  SPEED     속도         범위 안이지만 추세로 withinMin 분 안에 닿으면 → 예상(warning) "약 N분 뒤 기준 초과/미달 예상"
                         항목·칸 = bot_mst_pattern_range (현재값 temp_val ↔ 하한·상한 ptrn_val, 구분)
                         하한·상한 값 = bot_prc_work.ptrn_code → bot_mst_pattern (MES 기준데이터관리 → 동기화)
                         source_key 'STD:{설비}:{항목}'. 설정은 배너 설정 STANDARD 하나(켜고 끔·withinMin)
                         현재값 (2026-12-07 알람 관리 통합): bot_mst_pattern_range.point_code 가 있으면
                           수집기 온도 주소(temp_point)의 실시간 PV 값을 쓰고(판정마다 한 점씩 메모리에 쌓아 추세),
                           없거나 못 읽으면 예전처럼 동기화된 bot_prc_temp 칸(temp_col)을 쓴다.
                         → 위젯: 기준정보 확인
  STANDARD  기준정보      예전 이력만 (새로 만들지 않음 — 이름만 보여 준다)

상태 (status)
  OPEN      발생 — 위젯 목록에 보인다
  RESOLVED  완료 — 조건이 연속으로 풀리면(설비알람 1번, 그 밖 2번 — 1분 간격) 자동으로. 목록에서 빠지고 이력에만
  ACKED     조치완료 — 작업자가 위젯에서 누름(누가·언제·메모). 목록에서 빠지고 이력에만.
            조건이 계속되는 동안은 다시 열지 않고, 풀린 뒤 다시 생기면 새 알림으로 기록한다.

판정은 서버가 LOOP_SEC 마다 모든 설비에 대해 돌린다(위젯을 아무도 안 열어도 이력이 남는다).

테이블: ez_bot_mes.bot_adm_notice (DDL: ez_bot_web/docs/sql/bot_adm_notice.sql)
        ez_bot_mes.bot_mst_pattern_range (DDL: ez_bot_web/docs/sql/bot_mst_pattern_range.sql)
        (예전 편차 표 bot_mst_pattern_tol 은 더 이상 판정에 쓰지 않는다 — 지우지 않음)
"""
import asyncio
import os
import re
import time
from datetime import date, datetime, timedelta

SCHEMA = "ez_bot_mes"
CATEGORIES = ("EQUIP", "HARDNESS", "TEMP", "CP", "SPEED")
RANGE_CATEGORIES = ("TEMP", "CP", "SPEED")         # 기준 범위(패턴 절대 하한·상한) 알람
LEGACY_CATEGORIES = ("STANDARD",)                   # 예전 이력만 — 새로 만들지 않는다
CATEGORY_LABEL = {"EQUIP": "설비알람", "HARDNESS": "경도", "TEMP": "온도", "CP": "CP", "SPEED": "속도",
                  "STANDARD": "기준정보"}
STATUS_LABEL = {"OPEN": "발생", "RESOLVED": "완료", "ACKED": "조치완료"}
LEVEL_LABEL = {"fault": "발생", "warning": "예상"}
PRIORITY_LABEL = {"CRITICAL": "긴급", "NORMAL": "일반"}
URGENT_PREFIX = "[긴급] "
RESOLVE_OK_DEFAULT = 2      # 연속 2번(2분) 정상이어야 완료 — 기준 근처에서 깜빡이지 않게
RESOLVE_OK_BY_CATEGORY = {"EQUIP": 1}   # 설비알람은 신호가 꺼지면 바로
LOOP_SEC = 60
TREND_POINTS = 15           # 추세는 최근 15개(약 15분) 값으로 본다
TREND_MIN_POINTS = 5
TREND_TEST_ONLY = True       # ✅ 2026-12-08 사용자 요청 "추세알람은 테스트했을 때만" — 샘플 값 흔들림(59↔61Hz 등)이 예상을 만들어서, 예상(추세)은 [테스트] 중인 항목만
TREND_MIN_MOVE = 0.2         # 추세는 최근 값이 기준 폭의 20% 이상 움직였을 때만 (잔물결 무시, 2026-12-08)
STALE_MIN = 10              # 최근 값이 이보다 오래되면 판정하지 않는다
COUNT_CACHE_SEC = 60        # 설비알람 "오늘 몇 번째" — 설비별로 1분 캐시
_COL_PTRN = re.compile(r"^ptrn_val_\d{3}$")
_COL_TEMP = re.compile(r"^temp_val_\d{3}$")
_warned = set()


def _query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _execute(sql, params=None):
    from sqlalchemy import text
    from app.core.db_query import engine
    with engine.begin() as c:
        r = c.execute(text(sql), params or {})
        return r.lastrowid if sql.lstrip().upper().startswith("INSERT") else r.rowcount


def _warn_once(key, msg):
    if key not in _warned:
        _warned.add(key)
        print(msg)


def _num(v):
    try:
        return None if v is None or str(v).strip() == "" else float(v)
    except (TypeError, ValueError):
        return None


def fmt(v, unit=None):
    """표시용 숫자 — 단위가 있으면 CP(%)는 소수 3자리, 온도(℃)는 1자리, 속도 등 그 밖은 2자리 (2026-12-07)"""
    if v is None:
        return "-"
    if unit:
        u = str(unit)
        return f"{round(v, 3 if '%' in u else 1 if '℃' in u else 2):g}"
    return f"{round(v, 4):g}"


# =============================================
# 조건 → 이벤트 맞추기 (순수 함수 — 테스트 대상)
# =============================================
def resolve_ok_count(category):
    return RESOLVE_OK_BY_CATEGORY.get(category, RESOLVE_OK_DEFAULT)


def reconcile(events, conditions, now):
    """events: 이 설비의 "살아 있는" 이벤트 [{id, source_key, category, status(OPEN|ACKED), ok_count, cleared(bool)}]
       conditions: 지금 걸린 조건 [{source_key, ...내용}]
       → 할 일 [("insert", cond) | ("touch", id, cond) | ("ack_touch", id) | ("miss", id, ok_count) |
               ("resolve", id) | ("ack_clear", id)]"""
    acts = []
    by_key = {}
    for e in events:
        by_key.setdefault(e["source_key"], []).append(e)
    seen = set()
    for c in conditions:
        k = c["source_key"]
        if k in seen:
            continue
        seen.add(k)
        evs = by_key.get(k, [])
        op = next((e for e in evs if e["status"] == "OPEN"), None)
        ack = next((e for e in evs if e["status"] == "ACKED" and not e.get("cleared")), None)
        if op:
            acts.append(("touch", op["id"], c))
        elif ack:
            acts.append(("ack_touch", ack["id"]))          # 조치완료 뒤에도 계속되는 중 — 다시 열지 않는다
        else:
            acts.append(("insert", c))
    for e in events:
        if e["source_key"] in seen:
            continue
        n = int(e.get("ok_count") or 0) + 1
        need = resolve_ok_count(e.get("category"))
        if e["status"] == "OPEN":
            acts.append(("resolve", e["id"]) if n >= need else ("miss", e["id"], n))
        elif e["status"] == "ACKED" and not e.get("cleared"):
            acts.append(("ack_clear", e["id"]) if n >= need else ("miss", e["id"], n))
    return acts


# =============================================
# 설비알람 — 우선순위·오늘 횟수 (bot_adm_alarm_policy)
# =============================================
def load_policy(fac_code, query=None):
    """→ {(plc_code, 주소 대문자): {priority, notify_count, use_yn, alarm_name}} — 표가 없거나 못 읽으면 {}"""
    try:
        rows = (query or _query)(f"""
            SELECT plc_code, device, alarm_name, priority, notify_count, use_yn
            FROM {SCHEMA}.bot_adm_alarm_policy WHERE fac_code = :f
        """, {"f": str(fac_code)})
    except Exception as e:
        _warn_once("policy", f"[NOTICE] 알람 정책 표(bot_adm_alarm_policy)를 읽지 못함 — 정책 없음(일반·1회)으로 봅니다: {e}")
        return {}
    return {(str(r.get("plc_code") or ""), str(r.get("device") or "").upper()): r for r in rows}


def policy_of(policy, plc_code, device):
    """→ (priority 'CRITICAL'|'NORMAL', 몇 번째부터 알릴지, 쓸지)"""
    p = (policy or {}).get((str(plc_code or ""), str(device or "").upper())) or {}
    pri = "CRITICAL" if str(p.get("priority") or "").upper() == "CRITICAL" else "NORMAL"
    try:
        need = max(1, int(p.get("notify_count") or 1))
    except (TypeError, ValueError):
        need = 1
    return pri, need, str(p.get("use_yn") or "Y").upper() != "N"


def count_today(points, store_mode, since_epoch):
    """수집기 이력 → since_epoch(오늘 00:00) 이후 발생 횟수 (ALARM 태그는 이벤트 1, 비트는 꺼짐→켜짐)"""
    from app.core.alarm_forecast import onsets
    times, _ = onsets(points, store_mode)
    return sum(1 for t in times if t >= since_epoch)


def equip_conditions(items, policy, counts, live_keys=()):
    """items: plc_active.active_faults 의 지금 켜진 이상 신호. counts: {(plc, 주소): 오늘 횟수 | None(못 읽음)}
       live_keys: 이미 살아 있는 알림 키 — 한 번 올린 알림은 횟수와 상관없이 꺼질 때까지 유지"""
    out = []
    for a in items:
        plc, dev = str(a.get("plcCode") or ""), str(a.get("device") or "").upper()
        key = f"EQUIP:{plc}:{dev}"
        pri, need, use = policy_of(policy, plc, dev)
        if not use:
            continue
        label = a.get("label") or dev
        since = a.get("sinceText") or "발생 중"
        if pri == "CRITICAL":
            item, content = f"{URGENT_PREFIX}{label}", f"긴급 · {since}"
        else:
            item = label
            n = counts.get((plc, dev)) if counts else None
            if n is None:
                content = f"오늘 횟수 확인 못 함 · {since}"
            else:
                n = max(1, int(n))                 # 지금 켜져 있으니 적어도 1번(어제부터 켜져 있던 것)
                if n < need and key not in live_keys:
                    continue
                content = f"오늘 {n}번째 · {since}"
        out.append({"source_key": key, "category": "EQUIP", "level": "fault", "priority": pri,
                    "item": item, "content": content, "plc_code": plc, "device": dev})
    return out


_count_cache = {}           # fac_code → (date, monotonic, {(plc, 주소): 횟수|None})


async def today_counts(fac_code, wanted):
    """wanted {(plc_code, 주소)} → {(plc_code, 주소): 오늘 00:00부터 발생 횟수 | None(이력을 못 읽음)}"""
    wanted = set(wanted or ())
    if not wanted:
        return {}
    today = date.today()
    hit = _count_cache.get(str(fac_code))
    if hit and hit[0] == today and time.monotonic() - hit[1] < COUNT_CACHE_SEC and wanted <= set(hit[2]):
        return hit[2]
    from app.core.alarm_forecast import history_safe
    from app.core.bigdata_status import _client
    midnight = datetime.combine(today, datetime.min.time()).timestamp()
    frm = f"-{min(1440, int((time.time() - midnight) // 60) + 1)}m"
    by_plc = {}
    for plc, dev in wanted:
        by_plc.setdefault(plc, []).append(dev)
    out = {}
    client = _client()
    try:
        for plc, devs in by_plc.items():
            try:
                info = await client.find_plc(plc)
                if not info:
                    raise RuntimeError("수집기에 등록되지 않은 PLC")
                series = {str(k).upper(): v for k, v in (await history_safe(client, info["equipId"], sorted(devs), frm)).items()}
                for d in devs:
                    s = series.get(d) or {}
                    out[(plc, d)] = count_today(s.get("points"), s.get("storeMode"), midnight)
            except Exception as e:
                print(f"[NOTICE] {plc} 오늘 발생 횟수를 읽지 못함 — 횟수 조건 없이 알립니다: {e}")
                for d in devs:
                    out[(plc, d)] = None
    finally:
        await client.aclose()
    _count_cache[str(fac_code)] = (today, time.monotonic(), out)
    return out


# =============================================
# 기준 범위 — 생산 중 작업의 패턴 절대 하한·상한 (2026-12-07)
#   항목 = bot_mst_pattern_range (설비·항목 → 현재값 칸·하한 칸·상한 칸·구분 TEMP/CP/SPEED)
#   하한·상한 값 = 생산 중 작업의 패턴 줄(bot_mst_pattern)의 그 칸 값 (MES 기준데이터관리 → 동기화)
# =============================================
def build_range_specs(pattern, ranges, temp_comments, ptrn_comments=None):
    """패턴 한 줄 + 범위 항목 + 온도 칸 이름 (+ 패턴 칸 이름: 단위·배율) →
       [{item, category, temp_col, temp_item, temp_scale, unit, lo, hi, lo_col, hi_col, point_code, active}] (sort_order 순)
       active = 현재값 출처(온도 칸 또는 수집기 온도 주소 point_code)가 있고 하한·상한 중 하나 이상 값이 있음"""
    temp = {str(r.get("col_name")): r for r in temp_comments or []}
    pc = {str(r.get("col_name")): r for r in ptrn_comments or []}
    pattern = pattern or {}
    out = []
    for r in sorted(ranges or [], key=lambda x: (x.get("sort_order") or 0, str(x.get("item")))):
        if str(r.get("use_yn") or "Y").upper() == "N":
            continue
        tcol = str(r.get("temp_col") or "")
        tc = temp.get(tcol) if _COL_TEMP.match(tcol) else None
        bounds = {}
        unit = ""
        for side in ("lo", "hi"):
            col = str(r.get(f"{side}_col") or "")
            v = _num(pattern.get(col)) if _COL_PTRN.match(col) else None
            c = pc.get(col) or {}
            if v is not None:
                v *= _num(c.get("scale_factor")) or 1.0
            bounds[side] = (col if _COL_PTRN.match(col) else None, v)
            unit = unit or c.get("col_unit") or ""
        cat = str(r.get("category") or "TEMP").upper()
        point = str(r.get("point_code") or "").strip() or None
        out.append({
            "item": str(r.get("item") or ""), "category": cat if cat in RANGE_CATEGORIES else "TEMP",
            "temp_col": tcol if tc else None, "temp_item": (tc or {}).get("col_comment"),
            "temp_scale": _num((tc or {}).get("scale_factor")) or 1.0,
            "unit": unit or (tc or {}).get("col_unit") or "",
            "lo_col": bounds["lo"][0], "hi_col": bounds["hi"][0], "lo": bounds["lo"][1], "hi": bounds["hi"][1],
            "point_code": point,
            # 현재값 출처(온도 칸 또는 수집기 온도 주소)가 있고 하한·상한 중 하나 이상 값이 있어야 판정
            "active": bool((tc or point) and (bounds["lo"][1] is not None or bounds["hi"][1] is not None)),
        })
    return out


def range_text(s, unit=None):
    """'835~855℃' · 한쪽만이면 '835℃ 이상' / '855℃ 이하'"""
    u = s.get("unit", "") if unit is None else unit
    lo, hi = s.get("lo"), s.get("hi")
    if lo is not None and hi is not None:
        return f"{fmt(lo, u)}~{fmt(hi, u)}{u}"
    if lo is not None:
        return f"{fmt(lo, u)}{u} 이상"
    if hi is not None:
        return f"{fmt(hi, u)}{u} 이하"
    return "범위 없음"


def _slope(points):
    """[(x, y)] → 분당 기울기(최소제곱). x 는 datetime 이면 분으로, 아니면 순번(1분 간격 가정)"""
    if len(points) < 2:
        return 0.0
    xs = [p[0] for p in points]
    if all(isinstance(x, datetime) for x in xs):
        xs = [(x - xs[0]).total_seconds() / 60.0 for x in xs]
    else:
        xs = list(range(len(points)))
    ys = [p[1] for p in points]
    n = len(ys)
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0


def eta_text(eta_min):
    """남은 분 → "N분" (2분 안쪽은 "N초" — 시연처럼 빠르게 움직일 때 "약 1분 뒤"만 보이지 않게)"""
    if eta_min < 2:
        return f"{max(10, int(round(eta_min * 60 / 10.0)) * 10)}초"
    return f"{round(eta_min)}분"


def range_conditions(fac_code, specs, rows, within_min, ctx, live=None, demo=(), no_trend=(), trend_test_only=False):
    """specs: build_range_specs 결과. rows: 최근 온도 행(오래된→최신, measured_dt 포함). ctx: 생산 중 작업
       live: {항목: [(시각, 값)…]} — 수집기 온도 주소의 실시간 값(오래된→최신). 있으면 그 항목은 rows 대신 이것으로 본다.
       demo: 시연 테스트 중인 항목 이름들 — 점 DEMO_MIN_POINTS 개면 추세를 보고, 잔물결 조건은 건너뛴다
       trend_test_only: True면 demo(테스트 중) 항목만 추세 예상을 낸다 — 기준 밖(발생)은 항목과 상관없이 그대로
       no_trend: 추세를 보지 않을 항목 — 시연 뒤 [원래대로]로 값이 한 번에 돌아올 때 그 점프를 추세로 읽지 않게
       → 조건 [{source_key 'STD:{설비}:{항목}', category TEMP|CP|SPEED, level, item, content, cur_value, std_value,
               eta_min, lot_no, prod_code}]
       범위 밖 → fault "기준 : lo~hi\n현재 : X (기준 초과 d)". 안이지만 추세로 within_min 분 안에 닿으면 → warning"""
    out = []
    rows = rows or []
    live = live or {}
    ctx = ctx or {}
    for s in specs:
        if not s.get("active"):
            continue
        if live.get(s["item"]):
            pts = list(live[s["item"]])[-TREND_POINTS:]
        elif s.get("temp_col"):
            pts = [(r.get("measured_dt"), float(r[s["temp_col"]]) * s["temp_scale"])
                   for r in rows[-TREND_POINTS:] if r.get(s["temp_col"]) is not None]
        else:
            pts = []
        if not pts:
            continue
        c, unit, lo, hi = pts[-1][1], s["unit"], s.get("lo"), s.get("hi")
        # ✅ 2026-12-08 사용자 요청: 첫 줄 "기준 : 하한~상한", 둘째 줄 "현재 : X (기준 초과/미달 …)", 경도도 같은 모양(banner.hardness_items content) — 화면은 줄바꿈(pre-line)으로 보인다
        head = f"기준 : {range_text(s)}\n현재 : {fmt(c, unit)}{unit}"
        base = {"source_key": f"STD:{fac_code}:{s['item']}", "category": s["category"], "item": s["item"],
                "cur_value": round(c, 4), "lot_no": ctx.get("lot_no"), "prod_code": ctx.get("prod_code")}
        if lo is not None and c < lo:
            out.append({**base, "level": "fault", "eta_min": 0, "std_value": round(lo, 4),
                        "content": f"{head} (기준 미달 {fmt(lo - c, unit)}{unit})"})
            continue
        if hi is not None and c > hi:
            out.append({**base, "level": "fault", "eta_min": 0, "std_value": round(hi, 4),
                        "content": f"{head} (기준 초과 {fmt(c - hi, unit)}{unit})"})
            continue
        fast = s["item"] in demo
        if s["item"] in no_trend or (trend_test_only and not fast):
            continue
        if not within_min or len(pts) < (DEMO_MIN_POINTS if fast else TREND_MIN_POINTS):
            continue
        rate = _slope(pts)
        # ✅ 2026-12-08 사용자 요청 "추세알람은 테스트했을 때만": 기준 가운데의 잔물결(샘플 띠)이 기울기만으로
        #   "약 25분 뒤 …" 예상을 만들었다 → 최근 값이 실제로 기준 폭의 TREND_MIN_MOVE 이상 움직였을 때만 추세로 본다
        if not fast and lo is not None and hi is not None and hi > lo:
            ys = [p[1] for p in pts]
            if max(ys) - min(ys) < (hi - lo) * TREND_MIN_MOVE:
                continue
        eta, side, bound = None, "", None
        if rate > 0 and hi is not None:
            eta, side, bound = (hi - c) / rate, "기준 초과", hi
        elif rate < 0 and lo is not None:
            eta, side, bound = (c - lo) / -rate, "기준 미달", lo
        if eta is not None and 0 < eta <= float(within_min):
            out.append({**base, "level": "warning", "eta_min": round(eta), "std_value": round(bound, 4),
                        "content": f"{head} (약 {eta_text(eta)} 뒤 {side} 예상)"})
    return out


# =============================================
# 실시간 현재값 — 수집기 온도 주소(temp_point) (2026-12-07 알람 관리 통합)
#   bot_mst_pattern_range.point_code 가 있는 항목은 수집기 PV 를 바로 읽는다(동기화·시간 단위 샘플 작업과 무관).
#   추세("약 N분 뒤 기준 초과/미달 예상")용으로 판정마다 한 점씩 설비·항목별로 메모리에 쌓는다(최근 TREND_POINTS 개).
# =============================================
LIVE_MIN_GAP_SEC = 20       # 이보다 짧은 간격의 판정([지금 판정] 등)은 마지막 점을 바꾸기만 한다 — 약 1분에 한 점
_live_series = {}           # (fac_code, item) → [(datetime, 값)] 오래된→최신


def record_live(fac_code, item, value, now=None, store=None, min_gap_sec=LIVE_MIN_GAP_SEC):
    """실시간 값 한 점을 쌓고 그 항목의 점 목록을 돌려준다. 마지막 점이 STALE_MIN 분보다 오래면 새로 시작."""
    store = _live_series if store is None else store
    now = now or datetime.now()
    key = (str(fac_code), str(item))
    pts = store.get(key) or []
    if pts and now - pts[-1][0] > timedelta(minutes=STALE_MIN):
        pts = []
    if pts and (now - pts[-1][0]).total_seconds() < min_gap_sec:
        pts = pts[:-1]
    pts = (pts + [(now, float(value))])[-TREND_POINTS:]
    store[key] = pts
    return list(pts)


def live_series(fac_code, item, store=None):
    """쌓아 둔 실시간 점 (없으면 [])"""
    return list((_live_series if store is None else store).get((str(fac_code), str(item))) or [])


# =============================================
# 시연 테스트 (2026-12-08 사용자 요청 — 알람테스트 › 패턴알람 [테스트] 열의 [미달]/[초과])
#   누르면 시뮬레이터 PV 를 DEMO_RAMP_SEC 동안 기준 밖까지 고르게 옮기고, 그 항목은 잠깐 "빠른 판정"으로 본다:
#   판정 DEMO_LOOP_SEC 마다 · 점도 그 간격으로 쌓고 · 점 DEMO_MIN_POINTS 개면 추세 계산(잔물결 조건 없이)
#   → "약 N초 뒤 기준 미달 예상"(예상) → 기준 밖 "기준 미달"(발생). [원래대로]면 DEMO_RELEASE_SEC 동안 빠르게 봐서 완료도 빨리.
#   실제 설비·[조작] 열은 그대로 1분 판정.
# =============================================
DEMO_LOOP_SEC = 10
DEMO_GAP_SEC = 8             # 빠른 판정에서 점 하나 간격(판정 간격보다 조금 짧게)
DEMO_MIN_POINTS = 4
DEMO_RAMP_SEC = 150          # 지금 값 → 기준 밖 목표까지 걸리는 시간
DEMO_HOLD_SEC = 240          # 목표 도달 뒤에도 이만큼 빠른 판정 유지
DEMO_RELEASE_SEC = 60
_demo = {}                   # (fac_code, item) → {"until": datetime, "side": "low"|"high"}
_demo_wake = None            # notice_loop 를 바로 깨우는 asyncio.Event


def _wake_loop():
    if _demo_wake is not None:
        _demo_wake.set()


def demo_start(fac_code, item, side, now=None):
    now = now or datetime.now()
    key = (str(fac_code), str(item))
    _demo[key] = {"until": now + timedelta(seconds=DEMO_RAMP_SEC + DEMO_HOLD_SEC), "side": side}
    _live_series.pop(key, None)          # 예전 1분 간격 점과 섞이지 않게 새로 시작
    _wake_loop()


def demo_release(fac_code, item, now=None):
    """[원래대로] — 시연 중이던 항목이면 잠깐 더 빠르게 봐서 완료도 빨리 보이게"""
    now = now or datetime.now()
    key = (str(fac_code), str(item))
    if key in _demo:
        _demo[key] = {"until": now + timedelta(seconds=DEMO_RELEASE_SEC), "side": "release"}
        _wake_loop()


def demo_items(fac_code=None, now=None):
    """지금 시연 중인 {(설비, 항목): side} — 끝난 것은 지운다"""
    now = now or datetime.now()
    for k in [k for k, v in _demo.items() if v["until"] <= now]:
        _demo.pop(k, None)
        _live_series.pop(k, None)        # 10초 간격 점은 버리고 평소(1분) 추세를 새로 시작
    return {k: v["side"] for k, v in _demo.items() if fac_code is None or k[0] == str(fac_code)}


def demo_facilities(now=None):
    return sorted({k[0] for k in demo_items(now=now)})


def demo_active(now=None):
    return bool(demo_items(now=now))


def live_point_values(points, now_ms=None):
    """수집기 온도 주소 목록 → {code: PV 값} — 값이 있고 신뢰(quality 0)이며 STALE_MIN 분 안에 읽은 것만"""
    now_ms = now_ms if now_ms is not None else time.time() * 1000
    out = {}
    for p in points or []:
        pv = p.get("pv") or {}
        v = _num(pv.get("value"))
        if not p.get("code") or v is None or p.get("enabled") is False:
            continue
        if pv.get("quality") not in (None, 0):
            continue
        ts = _num(pv.get("ts"))
        if ts and now_ms - ts > STALE_MIN * 60 * 1000:
            continue
        out[str(p["code"]).upper()] = v
    return out


async def live_values(fac_code):
    """설비의 수집기 온도 주소 PV → {code(대문자): 값}. 수집기를 못 읽으면 예외"""
    from app.core import temp_points as tp
    data = await tp.list_points(fac_code, None, True)
    return live_point_values(data.get("points"))


def production_now(fac_code, query=None):
    """생산 중인 작업 = 작업 시작은 있고 종료가 없는 작업 → {lot_no, prod_code, prod_name, ptrn_code, work_strt} 또는 None"""
    rows = (query or _query)(f"""
        SELECT w.lot_no, w.prod_code, w.ptrn_code, p.prd_val_001 AS prod_name, w.work_strt
        FROM {SCHEMA}.bot_prc_work w
        LEFT JOIN {SCHEMA}.bot_mst_product p ON p.prod_code = w.prod_code
        WHERE w.fac_code = :f AND w.work_strt IS NOT NULL AND w.work_end IS NULL
        ORDER BY w.work_strt DESC LIMIT 1
    """, {"f": str(fac_code)})
    return rows[0] if rows else None


_point_col = {"at": 0.0, "ok": None}
POINT_COL_CACHE_SEC = 60


def has_point_column(query=None):
    """bot_mst_pattern_range.point_code 칸이 있는가 (bot_mst_pattern_range_point.sql 적용 여부, 1분 캐시)"""
    if query is None and _point_col["ok"] is not None and time.monotonic() - _point_col["at"] < POINT_COL_CACHE_SEC:
        return _point_col["ok"]
    try:
        rows = (query or _query)(f"""
            SELECT COUNT(*) AS n FROM information_schema.columns
            WHERE table_schema = '{SCHEMA}' AND table_name = 'bot_mst_pattern_range' AND column_name = 'point_code'
        """, {})
        ok = bool(rows and int(rows[0].get("n") or 0))
    except Exception:
        ok = False
    if query is None:
        _point_col.update(at=time.monotonic(), ok=ok)
    return ok


def range_rows(fac_code, query=None):
    """설비의 기준 범위 항목 (bot_mst_pattern_range). 표가 아직 없으면 [] (판정 안 함)
       point_code(수집기 온도 주소 코드) 칸이 아직 없으면(bot_mst_pattern_range_point.sql 적용 전) 그 칸 없이 읽는다."""
    q = query or _query
    extra = ", point_code" if has_point_column(query) else ""
    try:
        return q(f"""
            SELECT item, category, temp_col, lo_col, hi_col, sort_order, use_yn{extra} FROM {SCHEMA}.bot_mst_pattern_range
            WHERE fac_code = :f
        """, {"f": str(fac_code)})
    except Exception as e:
        _warn_once("pattern_range", f"[NOTICE] 기준 범위 표(bot_mst_pattern_range)를 읽지 못함 — 온도·CP·속도 알람을 판정하지 않습니다: {e}")
        return []


def range_specs(fac_code, ptrn_code, query=None):
    """설비·패턴 → build_range_specs 결과. 패턴이나 범위 항목이 없으면 []"""
    q = query or _query
    if not ptrn_code:
        return []
    ranges = range_rows(fac_code, query=q)
    if not ranges:
        return []
    pat = q(f"""SELECT * FROM {SCHEMA}.bot_mst_pattern WHERE fac_code = :f AND ptrn_code = :p
                ORDER BY (use_yn = 'Y') DESC, id DESC LIMIT 1""", {"f": str(fac_code), "p": str(ptrn_code)})
    if not pat:
        return []
    pcs = q(f"""SELECT col_name, col_comment, col_unit, scale_factor FROM {SCHEMA}.bot_mst_pattern_comment
                WHERE fac_code = :f AND use_yn = 'Y'""", {"f": str(fac_code)})
    return build_range_specs(pat[0], ranges, comment_rows(fac_code, query=q), pcs)


def latest_values(fac_code, cols, query=None, n=TREND_POINTS):
    """온도 이력 최근 n 행(오래된→최신). 마지막 값이 STALE_MIN 분보다 오래되면 []"""
    safe = sorted({c for c in cols if c and _COL_TEMP.match(c)})
    if not safe:
        return []
    rows = (query or _query)(f"""
        SELECT measured_dt, {', '.join(safe)} FROM {SCHEMA}.bot_prc_temp
        WHERE fac_code = :f ORDER BY measured_dt DESC LIMIT :n
    """, {"f": str(fac_code), "n": int(n)})
    rows = list(reversed(rows))
    if rows and isinstance(rows[-1].get("measured_dt"), datetime) and \
            datetime.now() - rows[-1]["measured_dt"] > timedelta(minutes=STALE_MIN):
        return []
    return rows


def comment_rows(fac_code, query=None):
    """온도 이력 칸 이름 (bot_prc_temp_comment)"""
    return (query or _query)(f"""
        SELECT col_name, col_comment, col_unit, scale_factor FROM {SCHEMA}.bot_prc_temp_comment
        WHERE fac_code = :f AND use_yn = 'Y'
    """, {"f": str(fac_code)})


def standard_detail(fac_code, query=None):
    """[기준정보 확인]·판정 공용 — {prod, specs(기준 범위), row(최근 온도 한 줄 또는 None — 10분 넘게 오래되면 None)}"""
    prod = production_now(fac_code, query=query)
    specs = range_specs(fac_code, prod.get("ptrn_code"), query=query) if prod else []
    cols = [s["temp_col"] for s in specs if s.get("temp_col")]
    rows = latest_values(fac_code, cols, query=query, n=1) if cols else []
    # 수집기 온도 주소와 짝지은 항목은 판정 때 쌓아 둔 실시간 값(마지막 점)
    live = {}
    for s in specs:
        pts = live_series(fac_code, s["item"]) if s.get("point_code") else []
        if pts:
            live[s["item"]] = pts[-1][1]
    return {"prod": prod, "specs": specs, "row": rows[-1] if rows else None, "live": live}

# =============================================
# 설비 하나 판정
# =============================================
_align_hold = {}            # (설비, 항목) → 이 시각까지 실시간 점을 쌓지 않는다 (샘플 범위를 막 바꿈)
ALIGN_HOLD_SEC = 90


async def _align_sim_ranges(fac_code, specs, errors):
    """시뮬레이터 샘플 범위를 생산 중 패턴 기준 가운데로 (app/core/sim_range_align.py, 2026-12-08)
       바꾼 항목은 잠깐 추세 점을 쌓지 않는다 — 예전 범위 → 새 범위로 옮겨 가는 값이 추세(예상)로 보이지 않게"""
    from app.core import sim_range_align as sra
    try:
        changed = await sra.align(fac_code, specs)
    except Exception as e:  # noqa: BLE001
        errors.append(f"시뮬레이터 샘플 범위를 맞추지 못함: {e}")
        return
    until = datetime.now() + timedelta(seconds=ALIGN_HOLD_SEC)
    for c in changed:
        _align_hold[(fac_code, c["item"])] = until
        _live_series.pop((str(fac_code), str(c["item"])), None)


async def conditions_for(fac_code, plcs, settings, live_keys=()):
    """→ (조건 목록, 오류 목록). settings: banner.load_settings() — EQUIP / STANDARD(온도·CP·속도) / HARDNESS
       live_keys: 이 설비의 살아 있는 알림 키(설비알람 횟수 조건은 이미 올린 알림에는 다시 걸지 않는다)"""
    from app.core import banner as bn
    conds, errors = [], []
    if bn.applies_to(settings["EQUIP"], fac_code) and plcs:
        from app.core.plc_active import active_faults
        try:
            af = await active_faults(plcs, kind="alarm")   # 설비알람은 알람으로 구분된 신호만 (2026-12-07)
            errors += af["errors"]
            if af["items"]:
                policy = await asyncio.to_thread(load_policy, fac_code)
                wanted = {(str(a.get("plcCode") or ""), str(a.get("device") or "").upper()) for a in af["items"]
                          if policy_of(policy, a.get("plcCode"), a.get("device"))[0] == "NORMAL"}
                counts = await today_counts(fac_code, wanted)
                conds += equip_conditions(af["items"], policy, counts, live_keys)
        except Exception as e:
            errors.append(f"설비알람 판정 실패: {e}")
    std = settings["STANDARD"]
    hs = settings["HARDNESS"]
    need_prod = bn.applies_to(std, fac_code) or bn.applies_to(hs, fac_code)
    prod = await asyncio.to_thread(production_now, fac_code) if need_prod else None
    if prod and prod.get("ptrn_code") and bn.applies_to(std, fac_code):
        try:
            # 2026-12-07: 온도·CP·속도 — 패턴의 절대 하한·상한 (설정은 STANDARD 하나로 켜고 끔·withinMin)
            specs = await asyncio.to_thread(range_specs, fac_code, prod["ptrn_code"])
            await _align_sim_ranges(fac_code, specs, errors)
            live, demo, quiet = {}, set(), set()
            paired = [s for s in specs if s.get("active") and s.get("point_code")]
            if paired:
                # 2026-12-07: 수집기 온도 주소와 짝지은 항목은 실시간 PV (못 읽으면 아래 bot_prc_temp 로)
                try:
                    vals = await live_values(fac_code)
                    now = datetime.now()
                    sides = {k[1]: v for k, v in demo_items(fac_code, now).items()}
                    demo = {i for i, v in sides.items() if v != "release"}
                    quiet = {i for i, v in sides.items() if v == "release"}
                    for s in paired:
                        v = vals.get(str(s["point_code"]).upper())
                        if s["item"] not in demo and _align_hold.get((fac_code, s["item"]), now) > now:
                            _live_series.pop((str(fac_code), str(s["item"])), None)   # 샘플 범위 바꾼 직후 — 추세 새로 시작
                            continue
                        if v is not None:
                            gap = DEMO_GAP_SEC if s["item"] in sides else LIVE_MIN_GAP_SEC
                            live[s["item"]] = record_live(fac_code, s["item"], v, now, min_gap_sec=gap)
                except Exception as e:
                    errors.append(f"수집기 실시간 값을 읽지 못함 — 동기화된 온도 값으로 판정: {e}")
            cols = [s["temp_col"] for s in specs if s.get("active") and s.get("temp_col") and s["item"] not in live]
            rows = await asyncio.to_thread(latest_values, fac_code, cols) if cols else []
            if live or rows:
                conds += range_conditions(fac_code, specs, rows, std.get("withinMin") or 30, prod, live=live, demo=demo, no_trend=quiet,
                                          trend_test_only=TREND_TEST_ONLY)
        except Exception as e:
            errors.append(f"온도·CP·속도 알람 판정 실패: {e}")
    if prod and bn.applies_to(hs, fac_code) and bn.hardness_columns_ok(hs["options"]):
        try:
            rows = await asyncio.to_thread(bn.load_hardness_rows, fac_code, hs["options"])
            for it in bn.hardness_items(rows, hs["options"]):
                key = f"HARD:{it['label']}:{it.get('side') or it['head']}"   # 쪽마다 하나 — 예상 → 발생이 같은 알림 (2026-12-08)
                conds.append({"source_key": key, "category": "HARDNESS",
                              "level": "fault" if it["level"] == "fault" else "warning",
                              "item": it["label"], "content": it.get("content") or f"{it['head']} — {it['text']}",
                              "lot_no": prod.get("lot_no"), "prod_code": prod.get("prod_code")})
        except Exception as e:
            errors.append(f"경도값알람 판정 실패: {e}")
    return conds, errors


def _live_events(fac_code, query=None):
    return (query or _query)(f"""
        SELECT id, source_key, category, status, ok_count, (cleared_at IS NOT NULL) AS cleared
        FROM {SCHEMA}.bot_adm_notice
        WHERE fac_code = :f AND is_test = 0 AND (status = 'OPEN' OR (status = 'ACKED' AND cleared_at IS NULL))
    """, {"f": str(fac_code)})


def apply_actions(fac_code, acts, now, execute=None):
    ex = execute or _execute
    n = 0
    for a in acts:
        kind = a[0]
        if kind == "insert":
            c = a[1]
            ex(f"""
                INSERT INTO {SCHEMA}.bot_adm_notice
                  (fac_code, category, source_key, level, item, content, cur_value, std_value, eta_min,
                   plc_code, device, lot_no, prod_code, status, occurred_at, last_seen_at, ok_count)
                VALUES (:f, :cat, :k, :lv, :it, :ct, :cv, :sv, :eta, :plc, :dev, :lot, :prod, 'OPEN', :now, :now, 0)
            """, {"f": str(fac_code), "cat": c["category"], "k": c["source_key"], "lv": c.get("level") or "fault",
                  "it": str(c.get("item") or "")[:200], "ct": str(c.get("content") or "")[:500],
                  "cv": c.get("cur_value"), "sv": c.get("std_value"), "eta": c.get("eta_min"),
                  "plc": c.get("plc_code"), "dev": c.get("device"), "lot": c.get("lot_no"),
                  "prod": c.get("prod_code"), "now": now})
        elif kind == "touch":
            c = a[2]
            ex(f"""
                UPDATE {SCHEMA}.bot_adm_notice SET last_seen_at = :now, ok_count = 0, level = :lv, item = :it, content = :ct,
                       cur_value = :cv, std_value = :sv, eta_min = :eta WHERE id = :id
            """, {"id": a[1], "now": now, "lv": c.get("level") or "fault", "it": str(c.get("item") or "")[:200],
                  "ct": str(c.get("content") or "")[:500],
                  "cv": c.get("cur_value"), "sv": c.get("std_value"), "eta": c.get("eta_min")})
        elif kind == "ack_touch":
            ex(f"UPDATE {SCHEMA}.bot_adm_notice SET last_seen_at = :now, ok_count = 0 WHERE id = :id", {"id": a[1], "now": now})
        elif kind == "miss":
            ex(f"UPDATE {SCHEMA}.bot_adm_notice SET ok_count = :n WHERE id = :id", {"id": a[1], "n": a[2]})
        elif kind == "resolve":
            ex(f"UPDATE {SCHEMA}.bot_adm_notice SET status = 'RESOLVED', resolved_at = :now, cleared_at = :now WHERE id = :id",
               {"id": a[1], "now": now})
        elif kind == "ack_clear":
            ex(f"UPDATE {SCHEMA}.bot_adm_notice SET cleared_at = :now WHERE id = :id", {"id": a[1], "now": now})
        n += 1
    return n


EQUIP_DAILY_MAX = 30    # 설비별 하루 새 설비알람 최대 건수 (사용자 결정 2026-12-03 — 알람 관리 달력 한도와 같다)


def _cap_equip_inserts(fac_code, acts, query=None):
    """오늘(0시부터) 이 설비의 새 설비알람이 EQUIP_DAILY_MAX 를 넘지 않게 insert 를 덜어낸다(나머지 동작은 그대로)"""
    ins = [a for a in acts if a[0] == "insert" and a[1].get("category") == "EQUIP"]
    if not ins:
        return acts
    rows = (query or _query)(f"""
        SELECT COUNT(*) AS n FROM {SCHEMA}.bot_adm_notice
        WHERE fac_code = :f AND category = 'EQUIP' AND is_test = 0 AND occurred_at >= CURDATE()
    """, {"f": str(fac_code)})
    room = max(0, EQUIP_DAILY_MAX - int(rows[0]["n"] if rows else 0))
    keep = set(id(a) for a in ins[:room])
    if len(ins) > room:
        print(f"[NOTICE] {fac_code} 오늘 설비알람 {EQUIP_DAILY_MAX}건을 채워 {len(ins) - room}건은 기록하지 않음")
    return [a for a in acts if not (a[0] == "insert" and a[1].get("category") == "EQUIP") or id(a) in keep]


async def run_facility(fac_code, settings=None):
    from app.core import banner as bn
    from app.core.plc_ladder_db import LadderDb
    settings = settings or await asyncio.to_thread(bn.load_settings)
    plcs = await asyncio.to_thread(LadderDb().plcs_for_facility, fac_code)
    events = await asyncio.to_thread(_live_events, fac_code)
    conds, errors = await conditions_for(fac_code, plcs, settings, {e["source_key"] for e in events})
    acts = reconcile(events, conds, datetime.now())
    acts = await asyncio.to_thread(_cap_equip_inserts, fac_code, acts)
    await asyncio.to_thread(apply_actions, fac_code, acts, datetime.now())
    return {"conditions": len(conds), "actions": len(acts), "errors": errors}


_status = {"lastRun": None, "lastError": None, "facilities": 0}


def expire_tests(execute=None):
    return (execute or _execute)(f"""
        UPDATE {SCHEMA}.bot_adm_notice SET status = 'RESOLVED', resolved_at = NOW(), cleared_at = NOW()
        WHERE is_test = 1 AND status = 'OPEN' AND test_expires_at < NOW()
    """, {})


def add_test(body, user, execute=None):
    """관리 화면 [테스트 알림 보내기] — 정한 시간 동안만 목록에 보이고, 그 뒤 자동으로 완료(이력에는 '테스트'로 남는다)"""
    fac = str(body.get("facCode") or "").strip()
    cat = str(body.get("category") or "").upper()
    if not fac:
        raise ValueError("설비를 골라 주세요.")
    if cat not in CATEGORIES:
        raise ValueError("알림 구분을 골라 주세요.")
    minutes = int(body.get("minutes") or 5)
    if not 1 <= minutes <= 120:
        raise ValueError("보여 줄 시간은 1~120분 사이로 넣어 주세요.")
    level = "warning" if str(body.get("level") or "") == "warning" else "fault"
    item = str(body.get("item") or "").strip()[:200] or "테스트 항목"
    content = str(body.get("content") or "").strip()[:500] or "테스트 알림입니다."
    now = datetime.now()
    return (execute or _execute)(f"""
        INSERT INTO {SCHEMA}.bot_adm_notice
          (fac_code, category, source_key, level, item, content, plc_code, device, status, occurred_at, last_seen_at,
           ok_count, is_test, test_expires_at, created_by)
        VALUES (:f, :c, :k, :lv, :it, :ct, :plc, :dev, 'OPEN', :now, :now, 0, 1, :exp, :u)
    """, {"f": fac, "c": cat, "k": f"TEST:{cat}:{int(time.time() * 1000)}", "lv": level, "it": item, "ct": content,
          "plc": (str(body.get("plcCode") or "").strip() or None), "dev": (str(body.get("device") or "").strip().upper() or None),
          "now": now, "exp": now + timedelta(minutes=minutes), "u": user})


async def run_all():
    from app.core import banner as bn
    await asyncio.to_thread(expire_tests)
    settings = await asyncio.to_thread(bn.load_settings, force=True)
    facs = await asyncio.to_thread(_query, f"SELECT fac_code FROM {SCHEMA}.bot_mst_facility WHERE use_yn = 'Y'")
    for f in facs:
        try:
            await run_facility(f["fac_code"], settings)
        except Exception as e:
            _status["lastError"] = f"{f['fac_code']}: {e}"
            print(f"[NOTICE] {f['fac_code']} 판정 실패: {e}")
    _status.update(lastRun=datetime.now().isoformat(timespec="seconds"), facilities=len(facs))


async def notice_loop():
    """main.py startup 에서 띄운다. NOTICE_LOOP=0 이면 돌지 않는다."""
    if os.getenv("NOTICE_LOOP", "1") == "0":
        print("[NOTICE] NOTICE_LOOP=0 — 알림 판정을 돌리지 않습니다")
        return
    global _demo_wake
    _demo_wake = asyncio.Event()
    await asyncio.sleep(20)
    next_full = 0.0
    while True:
        _demo_wake.clear()
        try:
            if time.monotonic() >= next_full:
                next_full = time.monotonic() + LOOP_SEC
                await run_all()
            else:
                # 시연 테스트 중인 설비만 DEMO_LOOP_SEC 마다 (설비 전체 판정 — 일부만 보면 다른 알림이 "안 보임"으로 완료돼 버린다)
                for fac in demo_facilities():
                    try:
                        await run_facility(fac)
                    except Exception as e:
                        print(f"[NOTICE] {fac} 시연 판정 실패: {e}")
        except Exception as e:
            _status["lastError"] = str(e)
            print(f"[NOTICE] 판정 실패: {e}")
        wait = max(1.0, next_full - time.monotonic())
        if demo_active():
            wait = min(wait, DEMO_LOOP_SEC)
        try:
            await asyncio.wait_for(_demo_wake.wait(), timeout=wait)
        except asyncio.TimeoutError:
            pass


# =============================================
# 조회·조치완료
# =============================================
def priority_of(category, item):
    """설비알람 우선순위 — 판정 때 항목 앞에 붙인 "[긴급] " 로 알아본다(따로 칸을 두지 않음). 설비알람이 아니면 None"""
    if category != "EQUIP":
        return None
    return "CRITICAL" if str(item or "").startswith(URGENT_PREFIX.strip()) else "NORMAL"


def row_out(r):
    cat = r.get("category")
    pri = priority_of(cat, r.get("item"))
    return {"id": r["id"], "facCode": r.get("fac_code"), "facName": r.get("fac_name") or r.get("fac_code"),
            "category": cat, "categoryLabel": CATEGORY_LABEL.get(cat, cat), "level": r.get("level"),
            "priority": pri, "priorityLabel": PRIORITY_LABEL.get(pri) if pri else None,
            "levelLabel": LEVEL_LABEL.get(r.get("level"), r.get("level")), "item": r.get("item"),
            "content": r.get("content"), "curValue": r.get("cur_value"), "stdValue": r.get("std_value"),
            "etaMin": r.get("eta_min"), "plcCode": r.get("plc_code"), "device": r.get("device"),
            "lotNo": r.get("lot_no"), "prodCode": r.get("prod_code"), "status": r.get("status"),
            "statusLabel": STATUS_LABEL.get(r.get("status"), r.get("status")),
            "occurredAt": _iso(r.get("occurred_at")), "lastSeenAt": _iso(r.get("last_seen_at")),
            "resolvedAt": _iso(r.get("resolved_at")), "ackedAt": _iso(r.get("acked_at")),
            "ackedBy": r.get("acked_by"), "ackNote": r.get("ack_note"), "test": bool(r.get("is_test"))}


def _iso(v):
    return v.isoformat(timespec="seconds") if isinstance(v, datetime) else (str(v) if v else None)


def open_list(fac_code, query=None):
    rows = (query or _query)(f"""
        SELECT n.*, f.fac_name FROM {SCHEMA}.bot_adm_notice n
        LEFT JOIN {SCHEMA}.bot_mst_facility f ON f.fac_code = n.fac_code
        WHERE n.fac_code = :f AND n.status = 'OPEN'
        ORDER BY FIELD(n.category, 'EQUIP', 'HARDNESS', 'TEMP', 'CP', 'SPEED', 'STANDARD'), (n.level = 'fault') DESC,
                 n.occurred_at DESC
        LIMIT 300
    """, {"f": str(fac_code)})
    return [row_out(r) for r in rows]


def history(fac_code=None, date_from=None, date_to=None, category=None, status=None, query=None, limit=500):
    where, p = ["1 = 1", "f.use_yn = 'Y'"], {"lim": int(limit)}     # 설비관리 사용 설비만 (2026-12-08)
    if fac_code:
        where.append("n.fac_code = :f"); p["f"] = str(fac_code)
    if date_from:
        where.append("n.occurred_at >= :df"); p["df"] = date_from
    if date_to:
        where.append("n.occurred_at < DATE_ADD(:dt, INTERVAL 1 DAY)"); p["dt"] = date_to
    if category in CATEGORY_LABEL:          # 새 5개 + 예전 STANDARD(이력)
        where.append("n.category = :c"); p["c"] = category
    if status in STATUS_LABEL:
        where.append("n.status = :s"); p["s"] = status
    rows = (query or _query)(f"""
        SELECT n.*, f.fac_name FROM {SCHEMA}.bot_adm_notice n
        LEFT JOIN {SCHEMA}.bot_mst_facility f ON f.fac_code = n.fac_code
        WHERE {' AND '.join(where)} ORDER BY n.occurred_at DESC LIMIT :lim
    """, p)
    return [row_out(r) for r in rows]


def summary(items):
    cnt = {}
    for it in items:
        cnt[it["category"]] = cnt.get(it["category"], 0) + 1
    cats = CATEGORIES + tuple(c for c in LEGACY_CATEGORIES if cnt.get(c))   # 예전 STANDARD 가 아직 열려 있으면 그것도
    return {"counts": {c: cnt.get(c, 0) for c in cats},
            "text": " · ".join(f"{CATEGORY_LABEL[c]} {cnt[c]}" for c in cats if cnt.get(c))}


def ack(notice_id, user, note=None, fac_code=None, execute=None):
    """조치완료 — 발생(OPEN) 인 것만. → 바뀐 행 수"""
    if not user or user == "guest":
        raise PermissionError("로그인한 사용자만 조치완료할 수 있습니다.")
    params = {"id": int(notice_id), "u": str(user)[:50], "note": (str(note).strip()[:500] or None) if note else None,
              "now": datetime.now()}
    extra = ""
    if fac_code:
        extra, params["f"] = " AND fac_code = :f", str(fac_code)
    return (execute or _execute)(f"""
        UPDATE {SCHEMA}.bot_adm_notice SET status = 'ACKED', acked_at = :now, acked_by = :u, ack_note = :note, ok_count = 0
        WHERE id = :id AND status = 'OPEN'{extra}
    """, params)


def get_one(notice_id, query=None):
    rows = (query or _query)(f"""
        SELECT n.*, f.fac_name FROM {SCHEMA}.bot_adm_notice n
        LEFT JOIN {SCHEMA}.bot_mst_facility f ON f.fac_code = n.fac_code WHERE n.id = :id
    """, {"id": int(notice_id)})
    return row_out(rows[0]) if rows else None




def standard_text(n, detail=None):
    """[기준정보 확인] — 대화에 보여 줄 생산 중 작업(LOT·제품)·기준 범위(항목·현재값·하한~상한) 설명.
       detail: standard_detail() 결과 {prod, specs, row}"""
    detail = detail or {}
    prod, specs, row = detail.get("prod"), detail.get("specs") or [], detail.get("row") or {}
    lines = [f"[{n['categoryLabel']}] {n['facName']} · {n['item']}"]
    if prod:
        lines.append(f"생산 중: LOT {prod.get('lot_no') or '-'} · 제품 {prod.get('prod_name') or prod.get('prod_code') or '-'}"
                     f" · 패턴 {prod.get('ptrn_code') or '없음'}")
    elif n.get("lotNo"):
        lines.append(f"LOT {n['lotNo']} · 제품 {n.get('prodCode') or '-'} (지금은 생산 중인 작업이 없습니다)")
    lines.append(n.get("content") or "")
    lines.append(f"발생 {str(n.get('occurredAt') or '').replace('T', ' ')} · 상태 {n['statusLabel']}")
    if n["category"] in RANGE_CATEGORIES or n["category"] in LEGACY_CATEGORIES:
        if specs:
            mine = [s for s in specs if s["item"] == n.get("item")]
            others = [s for s in specs if s["item"] != n.get("item") and
                      (n["category"] in LEGACY_CATEGORIES or s["category"] == n["category"])]
            lines.append("")
            lines.append(f"기준 범위 (패턴 {prod.get('ptrn_code') if prod else '-'} · 항목 / 현재 / 하한~상한)")
            for s in mine + others:
                unit = s["unit"]
                live = (detail.get("live") or {}).get(s["item"])
                cur = row.get(s["temp_col"]) if (row and s.get("temp_col")) else None
                if live is not None:
                    cur_txt = f"{fmt(float(live), unit)}{unit}"
                else:
                    cur_txt = f"{fmt(float(cur) * s['temp_scale'])}{unit}" if cur is not None else "값 없음"
                mark = " ← 이 알림" if s in mine else ""
                if not s["active"]:
                    lines.append(f"- {s['item']}: 현재 {cur_txt} · 기준 범위 없음 (비교 안 함){mark}")
                    continue
                lines.append(f"- {s['item']}: 현재 {cur_txt} · 기준 {range_text(s)}{mark}")
        elif prod:
            lines.append("이 작업의 패턴에서 기준 범위(하한·상한)를 찾지 못했습니다.")
        lines.append("범위는 기준데이터관리(MES)에서 입력 → 동기화됩니다.")
    return "\n".join(l for l in lines if l is not None)
