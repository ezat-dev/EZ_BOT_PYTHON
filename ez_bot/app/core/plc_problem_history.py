"""
plc_problem_history.py
=======================
PLC 진단 답변에 붙이는 [이력] 칸 (2026-12-22 사용자 요청)

  ① 언제부터 — 대상 주소가 지금 상태(ON/OFF)로 바뀐 시각, 지금 막고 있는 신호가 지금 값으로 바뀐 시각
  ② 과거 같은 문제 — 최근 30일 동안 대상이 지금과 같은 상태였던 구간 중,
     지금 막고 있는 신호 중 하나 이상이 그때도 같은 값이었던 구간(= 같은 신호로 막힘)만. 최근 3건 + 횟수.
     그 구간에서 "그때 문제였던 신호"(필요값과 달랐던 조건 신호)를 함께 보여 준다.

  "막고 있는 신호"
    - 대상이 OFF : 진단이 막힘으로 표시한 신호 중 지금 값이 필요값과 다른 것
    - 대상이 ON  : 대상 줄의 조건 중 지금 값이 필요값과 같은 것(켜 두고 있는 조건 — 알람 코일 등)

  출처: EZ BigData 수집기 /history — 비트는 ON_CHANGE(바뀔 때마다)·ALARM(1 발생, 2 해제, 3 시작 시 켜짐)으로 저장된다.
  수집하지 않는 신호는 빠진다.
  2026-12-31: 워드 비교 조건(D102 <= D112, D1100 = K110 …)도 넣는다 — 비교 하나를 "성립/불성립" 신호 하나로 보고
  (주소 키 "D102<=D112"), 수집기의 워드 과거값으로 시점마다 성립 여부를 계산해 비트와 똑같이 다룬다. 수집기에 닿지 못하면 칸 전체를 빼고 기존 답변은 그대로 나간다.
⚠️ 읽기 전용. 판정은 코드가 한다(LLM 없음). 시각은 서버 지역 시각으로 표시한다.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta

from app.core.ladder_eval import _COMPARE_OPS, is_const_text, name_of, parse_const

WINDOWS = ("-30d", "-7d", "-1d")    # 수집기 한도(31일·10만 점)에 걸리면 짧게 다시 조회
WINDOW_LABEL = {"-30d": "최근 30일", "-7d": "최근 7일", "-1d": "최근 1일"}
MAX_EPISODES = 3                    # 보여 줄 과거 건수
MAX_SIGNALS_PER_EPISODE = 4
MAX_ADDRESSES = 30                  # 조회할 주소 수 상한 (대상 + 신호)
# 워드는 수집기가 주기 저장(1초마다 등)이라 30일 원본은 10만 점을 넘는다 — 기간에 맞춰 묶어서(every) 따로 조회한다 (2026-12-31)
WORD_EVERY = {"-30d": "5m", "-7d": "1m", "-1d": "10s"}
CHUNK = 8                           # 한 번에 조회할 주소 수 — 자주 바뀌는 신호가 몰리면 10만 점 한도에 걸린다
SETTLE_SEC = 3                      # 구간 시작 직후 이 시간 안에 같이 바뀐 신호도 그 시각 값으로 본다(수집 순서 차이)
TIMEOUT_SEC = 8
CACHE_SEC = 60                      # /diagnose 뒤 /explain 이 같은 진단을 다시 부를 때 수집기를 또 부르지 않게
_cache: dict = {}

ALARM_ON, ALARM_OFF, ALARM_ACTIVE_AT_START = 1, 2, 3
_EPOCH_LOCAL = datetime.fromtimestamp(86400) - timedelta(days=1)


def _dt(t):
    """epoch → 지역 시각. Windows 의 fromtimestamp 는 음수·아주 작은 값에서 OSError 라 기준점 + 경과로 계산한다"""
    return _EPOCH_LOCAL + timedelta(seconds=float(t))


# =============================================
# 순수 함수
# =============================================
def bit_points(points, store_mode=None):
    """수집기 점 → [(epoch초, bool)] 시간순. ALARM 은 1·3 → ON, 2 → OFF."""
    out = []
    for p in points or []:
        if not p or p[0] is None or p[1] is None:
            continue
        try:
            v = int(float(p[1]))
        except (TypeError, ValueError):
            continue
        if store_mode == "ALARM":
            if v in (ALARM_ON, ALARM_ACTIVE_AT_START):
                out.append((float(p[0]), True))
            elif v == ALARM_OFF:
                out.append((float(p[0]), False))
        else:
            out.append((float(p[0]), v != 0))
    out.sort(key=lambda x: x[0])
    return out


def state_at(pts, t):
    """t 시각(포함)의 값 — t 이전 점이 없으면 첫 점의 반대(ON_CHANGE 는 바뀔 때만 저장), 점이 없으면 None"""
    if not pts:
        return None
    last = None
    for ts, v in pts:
        if ts > t:
            break
        last = v
    if last is None:
        return not pts[0][1]
    return last


def last_change_before(pts, t):
    """t 시각(포함) 이전 마지막으로 값이 바뀐 시각 (없으면 None)"""
    prev, at = None, None
    for ts, v in pts:
        if ts > t:
            break
        if prev is None or v != prev:
            at = ts
        prev = v
    return at


def intervals(pts, state):
    """[(epoch, bool)] → state 였던 구간 [(시작, 끝 또는 None)] 시간순. 같은 값이 이어지면 하나로 본다."""
    out, open_at = [], None
    for ts, v in pts:
        if v == state and open_at is None:
            open_at = ts
        elif v != state and open_at is not None:
            out.append((open_at, ts))
            open_at = None
    if open_at is not None:
        out.append((open_at, None))
    return out


def since(pts, state, now):
    """지금 state 라면 그 상태가 시작된 시각, 조회 기간 내내 그 상태면 "before", 아니면 None"""
    if not pts:
        return "before"
    if pts[-1][1] != state:
        return None
    iv = intervals(pts, state)
    return iv[-1][0] if iv else "before"


def window_seconds(window):
    """"-30d" → 30일(초). 모르는 값이면 30일"""
    try:
        w = str(window or "").strip().lstrip("-")
        n, unit = float(w[:-1]), w[-1]
        return n * {"d": 86400, "h": 3600, "m": 60}[unit]
    except (ValueError, KeyError, IndexError):
        return 30 * 86400


def timeline_spans(pts, state, now, window="-30d"):
    """✅ 2026-12-22 시간 막대 — 조회 기간 안에서 대상이 지금과 같은 상태였던 구간 전부
       → {from, to, spans[{start, end, current, match, before}]} (match 는 analyze 가 채운다: 같은 신호로 막혔던 구간)
       첫 점이 반대 값이면 그 전(기간 시작~첫 점)은 이 상태였다(ON_CHANGE 는 바뀔 때만 저장)."""
    frm = now - window_seconds(window)
    spans = []
    if not pts:
        spans.append({"start": frm, "end": now, "current": True, "match": False, "before": True})
    else:
        if pts[0][1] != state and pts[0][0] > frm:
            spans.append({"start": frm, "end": pts[0][0], "current": False, "match": False, "before": True})
        for a, b in intervals(pts, state):      # 시작은 원래 시각 그대로(analyze 의 과거 구간과 맞춰 보려고) — 화면에서 자른다
            spans.append({"start": a, "end": b if b is not None else now, "current": b is None, "match": False, "before": False})
    return {"from": frm, "to": now, "spans": [sp for sp in spans if sp["end"] > frm]}


# =============================================
# 워드 비교 조건 → 성립/불성립 신호 (2026-12-31)
# =============================================
CMP_SEP = "\u2009"     # 키 안에서 주소와 연산자를 나누는 표시 — 실제 주소에는 없는 글자


def cmp_key(a, op, b):
    """비교 조건의 신호 키 — "D102<=D112" 모양 (연산자 앞뒤에 좁은 공백)"""
    return f"{str(a).strip().upper()}{CMP_SEP}{op}{CMP_SEP}{str(b).strip().upper()}"


def is_cmp(dev):
    return CMP_SEP in str(dev or "")


def _nm(dev, comment=None):
    """이력에 보일 이름 — 비교 신호는 만들 때 정한 설명(comment)을 그대로 쓴다"""
    if is_cmp(dev):
        return comment or str(dev).replace(CMP_SEP, " ")
    return name_of(dev, comment)


def _st(dev, v):
    """이력에 보일 상태 — 비트는 ON/OFF, 비교 신호는 성립/불성립"""
    if is_cmp(dev):
        return "성립" if v else "불성립"
    return _onoff(v)


def _operand_now(text, values):
    if is_const_text(text):
        return parse_const(text)
    v = (values or {}).get(str(text).strip().upper()) or {}
    if not v.get("ok"):
        return None
    n = v.get("current") if v.get("current") is not None else v.get("value")
    return n if isinstance(n, (int, float)) and not isinstance(n, bool) else None


def compare_signals(res, values):
    """진단 결과 → (비교 신호 [{device, comment, need:"on", blocked, via, target:False, cmp{a, op, b}}], 그 지금값 {키: {ok, on}})
       대상 줄과 추적한 하위 릴레이 줄(OUT·SET)의 비교 조건. 양쪽이 모두 상수이거나 지금값을 계산할 수 없으면 뺀다."""
    out, now_vals, seen = [], {}, set()

    def blocked_keys(reasons, acc):
        for r in reasons or []:
            if r["kind"] == "any_of":
                for opt in r["options"]:
                    blocked_keys(opt, acc)
            elif r["kind"] == "compare":
                n = r.get("node") or {}
                acc.add(cmp_key(n.get("device"), n.get("compareOp") or "=", n.get("constValue")))
        return acc

    def traces(reasons):
        for r in reasons or []:
            if r["kind"] == "any_of":
                for opt in r["options"]:
                    yield from traces(opt)
            elif r.get("trace"):
                yield r, r["trace"]

    def walk(node, blocked, via):
        if node.get("type") == "COMPARE":
            a, b, op = node.get("device"), node.get("constValue"), node.get("compareOp") or "="
            fn = _COMPARE_OPS.get(op)
            if a and b and fn and not (is_const_text(a) and is_const_text(b)):
                k = cmp_key(a, op, b)
                if k not in seen:
                    seen.add(k)
                    va, vb = _operand_now(a, values), _operand_now(b, values)
                    if va is not None and vb is not None:
                        label = f"{_side(a, node.get('comment'))} {op} {_side(b, node.get('constComment'))}"
                        out.append({"device": k, "comment": label, "group": "D", "need": "on", "blocked": k in blocked,
                                    "via": via, "target": False, "cmp": {"a": str(a).upper(), "op": op, "b": str(b).upper()}})
                        now_vals[k] = {"ok": True, "on": bool(fn(va, vb))}
        for c in node.get("children") or []:
            walk(c, blocked, via)

    def walk_res(r, via, depth=0):
        if depth > 6:
            return
        for e in r.get("outputs") or []:
            if e.get("control_type") not in ("OUT", "SET") or not e.get("tree"):
                continue
            walk(e["tree"], blocked_keys(e.get("blockers"), set()), via)
            for r0, sub in traces(e.get("blockers")):
                walk_res(sub, str((r0.get("node") or {}).get("device") or "").upper() or via, depth + 1)

    walk_res(res, None)
    return out, now_vals


def _side(text, comment):
    return str(text).upper() if is_const_text(text) else name_of(str(text).upper(), comment)


def word_points(points):
    """수집기 워드 점 → [(epoch초, 수)] 시간순 (숫자가 아닌 점은 버린다)"""
    out = []
    for p in points or []:
        if not p or p[0] is None or p[1] is None:
            continue
        try:
            out.append((float(p[0]), float(p[1])))
        except (TypeError, ValueError):
            continue
    out.sort(key=lambda x: x[0])
    return out


def compare_points(cmp, words):
    """비교 하나 + 워드 시계열 {주소: [(epoch, 수)]} → [(epoch, 성립 여부)] — 양쪽 값을 모두 안 뒤부터.
       한쪽이 상수면 그 상수로. 수집하지 않는 주소가 있으면 None(이력 비교에서 빠진다)."""
    fn = _COMPARE_OPS.get(cmp["op"])
    sides = []
    for t in (cmp["a"], cmp["b"]):
        if is_const_text(t):
            sides.append(("const", parse_const(t)))
        elif t in words:
            sides.append(("pts", words[t]))
        else:
            return None
    if fn is None:
        return None
    times = sorted({ts for kind, v in sides if kind == "pts" for ts, _ in v})
    idx, cur, out, last = [0, 0], [None, None], [], None
    for i, (kind, v) in enumerate(sides):
        if kind == "const":
            cur[i] = v
    for ts in times:
        for i, (kind, v) in enumerate(sides):
            if kind != "pts":
                continue
            while idx[i] < len(v) and v[idx[i]][0] <= ts:
                cur[i] = v[idx[i]][1]
                idx[i] += 1
        if cur[0] is None or cur[1] is None:
            continue
        holds = bool(fn(cur[0], cur[1]))
        if holds != last:           # 바뀐 때만 남긴다 (비트의 ON_CHANGE 와 같은 모양)
            out.append((ts, holds))
            last = holds
    return out


def problem_signals(target_on, signals, values):
    """→ [{device, comment, need, bad}] — 지금 막고 있는 신호(모듈 설명 참고). bad = 지금 값(문제 상태의 값)
       대상 OFF: 진단이 막힘으로 표시한 신호 중 필요값과 다른 것. 막힘 표시가 하나도 없으면(값을 다시 읽는 사이 바뀜 등)
                 필요값과 다른 신호 전부."""
    cand = []
    for s in signals or []:
        if s.get("target") or s.get("need") not in ("on", "off"):
            continue
        v = (values or {}).get(s["device"]) or {}
        cur = v.get("on") if v.get("ok") else None
        if not isinstance(cur, bool):
            continue
        meets = cur == (s["need"] == "on")
        cand.append((s, cur, meets))
    pick = lambda s, cur: {"device": s["device"], "comment": s.get("comment"), "need": s["need"], "bad": cur}
    if target_on is False:
        bad = [(s, cur) for s, cur, meets in cand if not meets]
        flagged = [(s, cur) for s, cur in bad if s.get("blocked")]
        return [pick(s, cur) for s, cur in (flagged or bad)]
    if target_on is True:
        return [pick(s, cur) for s, cur, meets in cand if meets and s.get("via") is None]
    return []


def target_state(res, values):
    """대상의 지금 ON/OFF — 관문 값(on) 우선, 없으면 진단 값(0/1·bool)"""
    v = (values or {}).get(str(res.get("device") or "").upper()) or {}
    if v.get("ok") and isinstance(v.get("on"), bool):
        return v["on"]
    r = res.get("value")
    if isinstance(r, bool):
        return r
    if r in (0, 1):
        return bool(r)
    return None


def analyze(target, target_on, signals, problems, series, now, window="-30d", max_episodes=MAX_EPISODES):
    """→ {targetSince, problemSince[], episodes[], count, window, targetCollected, compared}
       series: {주소: [(epoch, bool)]} — 수집하지 않는 주소는 키가 없다."""
    tpts = series.get(target)
    out = {"window": window, "targetOn": target_on, "targetCollected": tpts is not None, "targetSince": None,
           "problemSince": [], "episodes": [], "count": 0, "compared": 0, "problems": len(problems)}
    if tpts is not None and isinstance(target_on, bool):
        out["targetSince"] = since(tpts, target_on, now)
    for p in problems:
        pts = series.get(p["device"])
        if pts is None:
            continue
        out["problemSince"].append({**p, "since": since(pts, p["bad"], now)})

    tracked = [p for p in problems if p["device"] in series]
    out["compared"] = len(tracked)
    if tpts is not None and isinstance(target_on, bool):
        out["timeline"] = timeline_spans(tpts, target_on, now, window)
    if tpts is None or not isinstance(target_on, bool) or not tracked:
        return out
    cur = intervals(tpts, target_on)
    current_start = cur[-1][0] if cur and cur[-1][1] is None else None
    others = [s for s in signals or [] if not s.get("target") and s.get("need") in ("on", "off") and s["device"] in series]
    found = []
    for start, end in cur:
        if end is None or (current_start is not None and start >= current_start):
            continue
        t = start + SETTLE_SEC
        matched = [p for p in tracked if state_at(series[p["device"]], t) == p["bad"]]
        if not matched:
            continue
        # 그때 문제였던 신호 — 지금과 같은 막힘 신호 먼저, 그다음 그때 필요값과 달랐던(대상 OFF)·맞았던(대상 ON) 다른 조건
        bad = [{"device": p["device"], "comment": p.get("comment"), "value": p["bad"], "same": True} for p in matched]
        seen = {b["device"] for b in bad}
        for s in others:
            if s["device"] in seen:
                continue
            v = state_at(series[s["device"]], t)
            if v is None:
                continue
            meets = v == (s["need"] == "on")
            if (target_on is False and not meets) or (target_on is True and meets and s.get("via") is None):
                bad.append({"device": s["device"], "comment": s.get("comment"), "value": v, "same": False})
                seen.add(s["device"])
        for b in bad:
            ch = last_change_before(series[b["device"]], t)
            b["changedBefore"] = (start - ch) if ch is not None and 0 <= start - ch <= 1800 else None
        # 시작 직전에 바뀐 신호(원인일 가능성이 큰 것)를 앞으로
        bad.sort(key=lambda b: (not b["same"], b["changedBefore"] is None, b["changedBefore"] or 0))
        found.append({"start": start, "end": end, "signals": bad[:MAX_SIGNALS_PER_EPISODE],
                      "more": max(0, len(bad) - MAX_SIGNALS_PER_EPISODE)})
    out["count"] = len(found)
    out["episodes"] = list(reversed(found))[:max_episodes]
    starts = {e["start"] for e in found}
    for sp in (out.get("timeline") or {}).get("spans") or []:
        sp["match"] = sp["start"] in starts
    return out


def _ts(t):
    return _dt(t).strftime("%m-%d %H:%M")


def _ts_end(start, end):
    """끝 시각 — 시작과 같은 날이면 시:분만"""
    same = _dt(start).date() == _dt(end).date()
    return _dt(end).strftime("%H:%M" if same else "%m-%d %H:%M")


def _dur(sec):
    sec = max(0, int(sec))
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}일 {h}시간"
    if h:
        return f"{h}시간 {m}분"
    if m:
        return f"{m}분"
    return f"{sec}초"


def _onoff(v):
    return "ON" if v else "OFF"


def render(res, a, now):
    """analyze 결과 → [이력] 칸 텍스트 (보일 것이 없으면 None)"""
    if not a:
        return None
    win = WINDOW_LABEL.get(a.get("window"), "조회 기간")
    target, on = res.get("device"), a.get("targetOn")
    lines = ["[이력 — 언제부터 · 과거 같은 문제]"]
    ts = a.get("targetSince")
    label = name_of(target, res.get("comment"))  # 대상은 늘 비트
    if isinstance(on, bool) and ts == "before":
        lines.append(f"  {label} {_onoff(on)} — {win} 동안 바뀐 적이 없습니다({win.replace('최근 ', '')} 넘게 이 상태).")
    elif isinstance(on, bool) and isinstance(ts, (int, float)):
        lines.append(f"  {label} {_onoff(on)} — {_ts(ts)}부터 ({_dur(now - ts)}째)")
    elif not a.get("targetCollected"):
        lines.append(f"  {label}은(는) 수집기에서 이력을 모으지 않는 주소라 시작 시각을 알 수 없습니다.")
    ps = [p for p in a.get("problemSince") or [] if p.get("since") is not None]
    if ps:
        lines.append("  막고 있는 신호가 지금 값으로 바뀐 때:")
        for p in ps[:MAX_SIGNALS_PER_EPISODE]:
            when = f"{win} 내내" if p["since"] == "before" else f"{_ts(p['since'])}부터"
            lines.append(f"    - {_nm(p['device'], p.get('comment'))} {_st(p['device'], p['bad'])} — {when}")
    if a.get("compared"):
        eps = a.get("episodes") or []
        if eps:
            lines.append(f"  과거 같은 문제: {win} {a['count']}회" + (f" (최근 {len(eps)}건)" if a["count"] > len(eps) else ""))
            for e in eps:
                sigs = []
                for s in e["signals"]:
                    t = f"{_nm(s['device'], s.get('comment'))} {_st(s['device'], s['value'])}"
                    if s.get("changedBefore") is not None:
                        t += f"(시작 {_dur(s['changedBefore'])} 전 바뀜)"
                    sigs.append(t)
                more = f" 외 {e['more']}개" if e.get("more") else ""
                lines.append(f"    - {_ts(e['start'])} ~ {_ts_end(e['start'], e['end'])} ({_dur(e['end'] - e['start'])}) — 그때 문제 신호: "
                             + ", ".join(sigs) + more)
        else:
            lines.append(f"  과거 같은 문제: {win} 동안 같은 신호로 같은 상태가 된 적은 없습니다.")
    elif a.get("targetCollected") and not a.get("problems"):
        lines.append("  과거 같은 문제: 지금 막고 있는 신호가 없어(래더 조건은 맞음) 과거와 비교할 신호가 없습니다.")
    elif a.get("targetCollected"):
        lines.append("  과거 같은 문제: 막고 있는 신호를 수집기에서 모으지 않아 비교하지 못했습니다.")
    if len(lines) == 1:
        return None
    lines.append("  ※ 수집기 이력 기준입니다. 수집하지 않는 신호는 빠집니다(워드 비교 조건은 양쪽 값을 수집할 때만 들어갑니다).")
    return "\n".join(lines)


def structure(res, a, now):
    """analyze 결과 → 화면(모달 오른쪽 칸)용 항목 데이터 — 시각·기간은 문자열로 만들어 준다 (2026-12-22)
       {window, target{label, state, since, duration, note}, problems[{label, state, since}],
        compared, count, episodes[{start, end, duration, signals[{label, state, before, same}], more}], note}"""
    if not a:
        return None
    win = WINDOW_LABEL.get(a.get("window"), "조회 기간")
    on = a.get("targetOn")
    ts = a.get("targetSince")
    target = {"label": name_of(res.get("device"), res.get("comment")),
              "state": _onoff(on) if isinstance(on, bool) else None, "since": None, "duration": None, "note": None}
    if isinstance(on, bool) and ts == "before":
        target["note"] = f"{win} 동안 바뀐 적이 없습니다 ({win.replace('최근 ', '')} 넘게 이 상태)"
    elif isinstance(on, bool) and isinstance(ts, (int, float)):
        target["since"], target["duration"] = _ts(ts), _dur(now - ts)
    elif not a.get("targetCollected"):
        target["note"] = "수집기에서 이력을 모으지 않는 주소라 시작 시각을 알 수 없습니다"
    problems = [{"label": _nm(p["device"], p.get("comment")), "state": _st(p["device"], p["bad"]),
                 "since": f"{win} 내내" if p["since"] == "before" else f"{_ts(p['since'])}부터"}
                for p in (a.get("problemSince") or []) if p.get("since") is not None][:MAX_SIGNALS_PER_EPISODE]
    episodes = [{"start": _ts(e["start"]), "end": _ts_end(e["start"], e["end"]), "duration": _dur(e["end"] - e["start"]),
                 "signals": [{"label": _nm(s["device"], s.get("comment")), "state": _st(s["device"], s["value"]), "same": s.get("same"),
                              "before": _dur(s["changedBefore"]) + " 전 바뀜" if s.get("changedBefore") is not None else None}
                             for s in e["signals"]],
                 "more": e.get("more") or 0} for e in a.get("episodes") or []]
    note = None
    if not a.get("compared") and a.get("targetCollected") and not a.get("problems"):
        note = "지금 막고 있는 신호가 없어(래더 조건은 맞음) 과거와 비교할 신호가 없습니다."
    elif not a.get("compared"):
        note = "막고 있는 신호를 수집기에서 모으지 않아 과거와 비교하지 못했습니다." if a.get("targetCollected") else None
    elif not episodes:
        note = f"{win} 동안 같은 신호로 같은 상태가 된 적은 없습니다."
    return {"window": win, "target": target, "problems": problems, "compared": bool(a.get("compared")),
            "count": a.get("count") or 0, "episodes": episodes, "note": note,
            "timeline": timeline_view(a.get("timeline"), a.get("targetOn"))}


def brief_lines(data, device=None):
    """structure() 결과 → [관련 신호] 목록 머리에 붙이는 "문제신호 이력" 줄 (2026-12-31 사용자 요청)
       출력(OUT 코일 = 진단 대상) 기준으로 말한다 — "이 출력이 언제부터 OFF인지 / 무엇이 이 출력을 막고 있는지 / 전에 같은 일이 몇 번".
       대상이 ON이면 막는 신호가 아니라 ON으로 만들어 두는 신호다. data 가 없으면 []"""
    if not data:
        return []
    t = data.get("target") or {}
    st = t.get("state")
    who = device or "출력"
    lines = [f"문제신호 이력 (출력 {who} 기준)"]
    if st and t.get("since"):
        lines.append(f"  {t.get('label')} {st} — {t['since']}부터 ({t.get('duration')}째)")
    elif st and t.get("note"):
        lines.append(f"  {t.get('label')} {st} — {t['note']}")
    probs = data.get("problems") or []
    if probs:
        what = "ON으로 만들어 두는 신호" if st == "ON" else "막고 있는 신호"
        sig = ", ".join(f"{p['label']} {p['state']}({p['since']})" for p in probs)
        lines.append(f"  이 출력을 {what}: {sig}")
    if data.get("compared"):
        eps = data.get("episodes") or []
        if eps:
            lines.append(f"  같은 신호로 {who} {st or ''}였던 때: {data.get('window')} {data.get('count')}회 "
                         f"(마지막 {eps[0]['start']} ~ {eps[0]['end']}, {eps[0]['duration']})")
        else:
            lines.append(f"  같은 신호로 {who} {st or ''}였던 때: {data.get('window')} 동안 없음")
    return lines if len(lines) > 1 else []


MAX_TIMELINE_SPANS = 400


def timeline_view(tl, on):
    """시간 막대 화면용 — 위치·폭(%), 날짜 눈금, 구간 설명 문자열. 구간이 아주 많으면 짧은 것부터 합쳐 그린다."""
    if not tl or not tl.get("spans"):
        return None
    frm, to = tl["from"], tl["to"]
    total = max(1.0, to - frm)
    spans = sorted(tl["spans"], key=lambda x: x["start"])
    if len(spans) > MAX_TIMELINE_SPANS:     # 너무 잘게 바뀌면 화면 폭 1/400 단위로 묶는다
        step, merged = total / MAX_TIMELINE_SPANS, []
        for sp in spans:
            if merged and sp["start"] - merged[-1]["end"] < step:
                m = merged[-1]
                m["end"] = max(m["end"], sp["end"])
                m["match"] = m["match"] or sp["match"]
                m["current"] = m["current"] or sp["current"]
                m["n"] = m.get("n", 1) + 1
            else:
                merged.append(dict(sp))
        spans = merged
    out = []
    for sp in spans:
        a, b = max(sp["start"], frm), min(sp["end"], to)
        start_txt = "조회 기간 시작 전" if sp.get("before") else _ts(sp["start"])
        end_txt = "지금" if sp["current"] else _ts_end(sp["start"], sp["end"]) if not sp.get("before") else _ts(sp["end"])
        tip = f"{_onoff(on)} {start_txt} ~ {end_txt} ({_dur(sp['end'] - sp['start'])})"
        if sp.get("n", 1) > 1:
            tip += f" · 짧은 구간 {sp['n']}개 묶음"
        if sp["match"]:
            tip += " · 지금과 같은 신호로 막힘"
        out.append({"left": round((a - frm) / total * 100, 3), "width": round(max(0.0, b - a) / total * 100, 3),
                    "match": bool(sp["match"]), "current": bool(sp["current"]), "tip": tip})
    ticks = []
    d0 = _dt(frm).replace(hour=0, minute=0, second=0, microsecond=0)
    days = int(total // 86400) + 1
    every = 7 if days > 14 else 1 if days <= 3 else 2
    for i in range(1, days + 1, 1):
        t = (d0 - _EPOCH_LOCAL).total_seconds() + i * 86400
        if t >= to:
            break
        if i % every == 0:
            ticks.append({"left": round((t - frm) / total * 100, 3), "label": _dt(t).strftime("%m-%d")})
    return {"from": _ts(frm), "to": "지금", "state": _onoff(on), "spans": out, "ticks": ticks}


# =============================================
# 수집기 조회
# =============================================
async def _fetch(client, equip_id, addrs):
    """→ ({주소: 원본 점}, 실제 조회 기간) — 10만 점 한도에 걸리면 기간을 줄여 다시. 모든 주소를 같은 기간으로 맞춘다."""
    from app.core.bigdata_client import BigDataError
    last = None
    for win in WINDOWS:
        try:
            chunks = [addrs[i:i + CHUNK] for i in range(0, len(addrs), CHUNK)]
            hs = await asyncio.gather(*(client.history(equip_id, c, win, "now") for c in chunks))
            series = {}
            for h in hs:
                series.update(h["series"])
            return series, win
        except BigDataError as e:
            last = e
            if e.kind != "bad_request":
                raise
    raise last


def collector_address(dev, word=False):
    """래더 주소 → 수집기 주소 (값 읽기 plc_gateway 와 같은 규칙, 2026-12-31)
       앞자리 0 정리(X0BD → XBD, B0AAF → BAAF), 타이머·카운터는 접점 TS/CS/STS · 값(word=True)은 TN/CN/STN.
       해석할 수 없는 주소(K4M600 같은 비트 묶음 등)는 None — 이력에서 빠진다."""
    from app.core.plc_gateway import _BIGDATA_TIMER, parse_address
    a = parse_address(dev)
    if a is None:
        return None
    pair = _BIGDATA_TIMER.get(a.device)
    if pair:
        return f"{pair[1] if word else pair[0]}{a.number}"
    return a.text


async def _fetch_words(client, equip_id, addrs, win):
    """워드 과거값 — 비트와 같은 기간, 묶음 간격 WORD_EVERY. 실패하면 {} (비교 조건만 빠지고 비트 이력은 그대로 나간다)"""
    from app.core.bigdata_client import BigDataError
    try:
        chunks = [addrs[i:i + CHUNK] for i in range(0, len(addrs), CHUNK)]
        hs = await asyncio.gather(*(client.history(equip_id, c, win, "now", every=WORD_EVERY.get(win, "5m")) for c in chunks))
    except BigDataError as e:
        print(f"[PLC_HIST] 워드 이력 생략: {e.kind}")
        return {}
    out = {}
    for h in hs:
        for a, s in (h.get("series") or {}).items():
            out[a] = word_points(s.get("points"))
    return out


async def lookup(plc_code, res, signals, values, *, client=None, now=None):
    """진단 결과 → {"text": [이력] 칸 텍스트, "data": 화면용 항목(structure)} 또는 None
       (수집기에 없는 PLC·조회 실패도 None — 답변은 그대로 나간다)"""
    target = str(res.get("device") or "").upper()
    on = target_state(res, values)
    cmps, cmp_now = compare_signals(res, values)          # 워드 비교 조건도 신호처럼 (2026-12-31)
    signals = list(signals or []) + cmps
    values = {**(values or {}), **cmp_now}
    problems = problem_signals(on, signals, values)
    key = (plc_code, target, on, tuple(sorted((p["device"], p["bad"]) for p in problems)))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SEC:
        return hit[1]
    if client is None:
        from app.core.bigdata_client import get_bigdata_client
        client = get_bigdata_client()
    plc = await client.find_plc(plc_code)
    if not plc:
        return None
    cmp_of = {s["device"]: s["cmp"] for s in cmps}

    def addrs_of(dev):          # → [(래더 주소, 수집기 주소, "bit"|"word")] — 비교 신호는 양쪽 주소(상수 빼고)를 값(word)으로
        c = cmp_of.get(dev)
        if c:
            return [(x, collector_address(x, word=True), "word") for x in (c["a"], c["b"]) if not is_const_text(x)]
        return [(dev, collector_address(dev), "bit")]

    want = [(target, collector_address(target), "bit")] + [a for p in problems for a in addrs_of(p["device"])] + [
        a for s in signals if not s.get("target") and s.get("need") in ("on", "off") for a in addrs_of(s["device"])]
    req = list(dict.fromkeys(w for w in want if w[0] and w[1]))[:MAX_ADDRESSES]
    tags = await client.tags(plc["equipId"], addresses=list(dict.fromkeys(w[1] for w in req)))
    bit_mode, word = {}, set()
    for t in tags:
        a = str(t.get("address") or "").upper()
        if str(t.get("dataType") or "").upper() in ("BOOL", "BIT"):
            bit_mode[a] = t.get("storeMode")
        elif a:
            word.add(a)
    bit_req = [(o, c) for o, c, k in req if k == "bit" and c in bit_mode]
    word_req = [(o, c) for o, c, k in req if k == "word" and (c in word or c in bit_mode)]
    if not bit_req and not word_req:
        return None
    if bit_req:
        raw, win = await _fetch(client, plc["equipId"], list(dict.fromkeys(c for _, c in bit_req)))
    else:
        raw, win = {}, WINDOWS[0]
    series = {o: bit_points((raw.get(c) or {}).get("points"), bit_mode[c]) for o, c in bit_req}
    wraw = await _fetch_words(client, plc["equipId"], list(dict.fromkeys(c for _, c in word_req)), win) if word_req else {}
    words = {o: wraw[c] for o, c in word_req if c in wraw}
    for k, c in cmp_of.items():
        pts = compare_points(c, words)
        if pts is not None:
            series[k] = pts
    now = now or time.time()
    a = analyze(target, on, signals, problems, series, now, window=win)
    text = render(res, a, now)
    out = {"text": text, "data": structure(res, a, now)} if text else None
    _cache[key] = (time.time(), out)
    if len(_cache) > 200:
        for k in sorted(_cache, key=lambda k: _cache[k][0])[:100]:
            _cache.pop(k, None)
    return out


async def safe_lookup(plc_code, res, signals, values, **kw):
    """lookup + 시간 제한 + 예외 삼킴 — 진단 답변을 막지 않는다"""
    try:
        return await asyncio.wait_for(lookup(plc_code, res, signals, values, **kw), TIMEOUT_SEC)
    except Exception as e:
        print(f"[PLC_HIST] 이력 붙이기 생략: {type(e).__name__}")
        return None


__all__ = ["compare_signals", "compare_points", "word_points", "cmp_key", "bit_points", "state_at", "intervals", "since", "problem_signals", "target_state", "analyze", "render", "structure",
           "lookup", "safe_lookup"]
