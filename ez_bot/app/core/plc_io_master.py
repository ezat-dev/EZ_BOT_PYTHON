"""
plc_io_master.py
=================
PLC I/O 마스터(bot_adm_plc_io_point) — 진단 답변의 "물리 층"
  래더(논리 층)는 "어떤 조건이 안 맞아서 꺼졌나"까지만 알려준다. 그 조건의 말단이 X/Y면
  이 표에서 기기·카드·단자·전원/COM·점검 메모를 찾아 "현장에서 어디를 보나"를 붙인다.
  (방향 문서: PLC 래더 + I/O도면 통합 답변 — 결론 → 래더 → I/O 순서로 한 답변에)

  · I/O는 막고 있는 말단 X/Y에만 펼친다. 막지 않는 X/Y는 접어 두라고 구조화 목록(io.items, blocked=False)으로만 준다.
  · 말단이 M/D/T/C·통신값이면 I/O 없이 래더 설명으로 끝낸다.
  · 꺼져서 막힌 입력이 같은 COM/전원 그룹에 여럿이면 "개별 센서보다 COM·전원 먼저" 한마디를 붙인다.
  · is_sample=1 행은 예시 데이터라 "(예시)"를 붙인다.
DDL: ez_bot_web/docs/sql/bot_adm_plc_io_point.sql
⚠️ 읽기 전용. 조회가 실패해도 진단 답변은 래더만으로 나가야 한다 — 호출하는 쪽에서 예외를 삼킨다.
"""
import re

from app.core.ladder_eval import describe, name_of

TABLE = "ez_bot_mes.bot_adm_plc_io_point"
IO_ADDR_RE = re.compile(r"^[XY][0-9A-F]+$")
MAX_IO_TEXT = 4          # 답변 텍스트에 펼치는 X/Y 수 (나머지는 "외 n건")
_ACTIVE = ("OUT", "SET")  # "왜 안 켜지나"를 따지는 출력 종류 (ladder_diagnosis 추적과 같음)


def is_io_address(dev):
    return bool(dev) and bool(IO_ADDR_RE.match(str(dev).upper()))


class IoMasterStore:
    def __init__(self, query=None):
        # ✅ 테스트에서 가짜 DB로 바꿔 끼우기 위한 것 — (sql, params) → [dict]
        self._q = query

    def _query(self, sql, params):
        if self._q is None:
            from app.core.db_query import execute_query
            return execute_query(sql, params)
        return self._q(sql, params) or []

    def points(self, plc_id, devices):
        """{주소: 행} — X/Y 행 + 그 X/Y를 linked_devices 로 가진 M 행(쓰는 내부 신호)은 linked_m 으로"""
        devs = sorted({str(d).upper() for d in devices if is_io_address(d)})
        if not devs:
            return {}
        binds = {f"d{i}": d for i, d in enumerate(devs)}
        rows = self._query(f"""
            SELECT device, io_kind, signal_name, device_name, location, contact_type, device_type, voltage,
                   slot_no, module_name, channel, terminal_no, cable_no, power_group, com_group, normal_state,
                   check_note, output_path, is_sample
            FROM {TABLE} WHERE plc_id = :p AND device IN ({', '.join(':' + k for k in binds)})
        """, {"p": plc_id, **binds})
        out = {str(r["device"]).upper(): dict(r, linked_m=[]) for r in rows}
        if out:
            # M 행은 한 PLC에 수십 개라 한 번에 받아서 거른다 (linked_devices 는 쉼표 목록)
            ms = self._query(f"""
                SELECT device, signal_name, linked_devices, link_dir FROM {TABLE}
                WHERE plc_id = :p AND io_kind = 'M' ORDER BY sort_order
            """, {"p": plc_id})
            for m in ms:
                for d in str(m.get("linked_devices") or "").upper().split(","):
                    if d.strip() in out:
                        out[d.strip()]["linked_m"].append({"device": m["device"], "comment": m.get("signal_name")})
        return out


# =============================================
# 진단 결과에서 말단 찾기
# =============================================
def _iter_leaves(reasons):
    for r in reasons:
        if r["kind"] == "any_of":
            for opt in r["options"]:
                yield from _iter_leaves(opt)
        else:
            yield r


def root_leaves(res):
    """막고 있는 경로의 끝(더 따라가지 않은 조건) — [(leaf, 막힌 디바이스)]. 추적(trace)이 있으면 그 안으로 내려간다."""
    out = []

    def walk(r):
        for e in r.get("outputs") or []:
            if e["control_type"] not in _ACTIVE or e["result"] is not False:
                continue
            for leaf in _iter_leaves(e["blockers"]):
                if leaf.get("trace"):
                    walk(leaf["trace"])
                elif not leaf.get("cycle"):
                    out.append((leaf, r["device"]))

    walk(res)
    return out


def tree_io_devices(res):
    """대상 디바이스 렁(직접 조건)에 들어 있는 X/Y — 막지 않는 것은 접어서 보여줄 후보"""
    found = []

    def walk(n):
        if not n:
            return
        d = str(n.get("device") or "").upper()
        if n.get("type") in ("CONTACT", "NOT_CONTACT") and is_io_address(d) and d not in found:
            found.append(d)
        for c in n.get("children") or []:
            walk(c)

    for e in res.get("outputs") or []:
        walk(e.get("tree"))
    return found


def _leaf_phrase(leaf):
    n = leaf.get("node") or {}
    who = name_of(n.get("device"), n.get("comment"))
    k = leaf["kind"]
    if k == "off":
        return f"{who}이(가) 꺼져 있어서"
    if k == "on":
        return f"{who}이(가) 켜져 있어서"
    return f"'{describe(n)}' 조건이 맞지 않아서"


def conclusion(res, roots):
    """결론 한 줄 — 막힌 원인이 있을 때만 (켜져 있거나 판정 불가면 None: 래더 첫 줄이 곧 결론)"""
    target = name_of(res["device"], res.get("comment"))
    if not res.get("found"):
        return None
    if res.get("value") not in (0, None) or not roots:
        return None
    # 현장 신호(X/Y)를 먼저 — 작업자가 가서 볼 수 있는 원인
    ordered = sorted(roots, key=lambda x: 0 if is_io_address((x[0].get("node") or {}).get("device")) else 1)
    first = _leaf_phrase(ordered[0][0])
    more = len({(x[0]["kind"], str((x[0].get("node") or {}).get("device"))) for x in roots}) - 1
    if more > 0:
        first = first.replace("있어서", f"있는 등 {more + 1}개 조건이 맞지 않아서", 1) \
            if first.endswith("있어서") else first.replace("맞지 않아서", f"맞지 않는 등 {more + 1}개 조건 때문에", 1)
    return f"결론: {first} {target}이(가) 켜지지 않습니다."


# =============================================
# I/O 묶음 (구조화 + 텍스트)
# =============================================
_POINT_KEYS = ("io_kind", "signal_name", "device_name", "location", "contact_type", "device_type", "voltage", "slot_no",
               "module_name", "channel", "terminal_no", "cable_no", "power_group", "com_group", "normal_state",
               "check_note", "output_path")


def build_io(res, roots, points, values=None):
    """→ {"items": [...], "hints": [...], "sample": bool} — 막힌 X/Y(blocked=True)가 앞, 렁의 나머지 X/Y는 뒤(접어 둠)"""
    items, seen = [], set()

    def add(dev, comment, blocked, need, value, self_=False):
        if dev in seen:
            return
        seen.add(dev)
        p = points.get(dev)
        items.append({
            "device": dev,
            "comment": (p or {}).get("signal_name") or comment,
            "blocked": blocked,
            "self": self_,            # 대상 자신(래더 출력이 아닌 X/Y를 물었을 때)
            "need": need,             # "on"=켜져 있어야 함 / "off"=꺼져 있어야 함 / None
            "value": value,
            "registered": p is not None,
            "sample": bool(p and p.get("is_sample")),
            "point": {k: p.get(k) for k in _POINT_KEYS if p.get(k) not in (None, "")} if p else None,
            "usedBy": (p or {}).get("linked_m") or [],
        })

    for leaf, _owner in roots:
        n = leaf.get("node") or {}
        d = str(n.get("device") or "").upper()
        if is_io_address(d) and leaf["kind"] in ("off", "on"):
            add(d, n.get("comment"), True, "on" if leaf["kind"] == "off" else "off", leaf.get("value"))
    # 대상 자체가 X/Y인데 래더 출력이 아니면(입력 등) 그 자체의 I/O를 보여준다
    if is_io_address(res["device"]):
        # 래더 출력이 아닌 X/Y를 물었으면 그 자체가 I/O 답 / Y 출력이면 자기 출력 경로를 접어서 준다
        add(res["device"], res.get("comment"), False, None, res.get("value"), self_=not res.get("found"))
    vals = values or {}
    for d in tree_io_devices(res):
        v = vals.get(d) or {}
        add(d, None, False, None, (1 if v.get("on") else 0) if isinstance(v.get("on"), bool) else None)

    return {"items": items, "hints": group_hints(items), "sample": any(i["sample"] for i in items)}


def group_hints(items):
    """꺼져서 막힌 입력(need=on) 중 같은 COM/전원 그룹이 여럿이면 COM·전원부터 — 켜져서 막힌 것(트립 접점 등)은 COM 탓이 아니다"""
    off = [i for i in items if i["blocked"] and i["need"] == "on" and i["point"]]
    hints = []
    by_com = {}
    for i in off:
        if i["point"].get("com_group"):
            by_com.setdefault(i["point"]["com_group"], []).append(i["device"])
    multi = {g: ds for g, ds in by_com.items() if len(ds) >= 2}
    for g, ds in multi.items():
        hints.append(f"{', '.join(ds)}이(가) 같은 COM({g})에서 함께 꺼져 있습니다. "
                     f"개별 센서보다 그 카드의 COM·전원을 먼저 확인하세요.")
    pw = {i["point"].get("power_group") for i in off}
    if not multi and len(off) >= 2 and len(pw) == 1 and None not in pw:
        hints.append(f"꺼진 입력 {', '.join(i['device'] for i in off)}이(가) 모두 같은 전원({pw.pop()})을 씁니다. "
                     f"전원(SMPS·차단기)을 먼저 확인하세요.")
    if not hints and len(off) == 1 and off[0]["point"].get("com_group"):
        hints.append(f"같은 COM({off[0]['point']['com_group']})의 다른 입력도 꺼져 있다면 COM·전원을, "
                     f"{off[0]['device']}만 꺼져 있다면 센서·배선을 먼저 확인하세요.")
    return hints


def _state(v):
    return "값 없음" if v is None else ("켜짐" if v not in (0, None) else "꺼짐")


def render_io(io):
    """[I/O] 텍스트 — 막힌 X/Y(또는 대상 자체)만 펼친다. 없으면 빈 문자열"""
    shown = [i for i in io["items"] if i["blocked"] or i["self"]]
    if not any(i["registered"] for i in shown):     # 이 PLC에 I/O도면 데이터가 없으면 래더 설명으로 끝낸다
        return ""
    lines = ["[I/O — 현장 점검]" + (" ※ 기기·단자·전원은 예시 데이터입니다(실제 도면 아님)" if io["sample"] else "")]
    for i in shown[:MAX_IO_TEXT]:
        lines.extend(_item_lines(i))
    if len(shown) > MAX_IO_TEXT:
        lines.append(f"• … 외 {len(shown) - MAX_IO_TEXT}건 (래더 보기에서 확인)")
    for h in io["hints"]:
        lines.append(f"주의: {h}")
    return "\n".join(lines)


def _item_lines(i):
    head = name_of(i["device"], i["comment"])
    if i["need"] == "on":
        head += f" — 켜져 있어야 하는데 {_state(i['value'])}"
    elif i["need"] == "off":
        head += f" — 꺼져 있어야 하는데 {_state(i['value'])}"
    else:
        head += f" — 현재 {_state(i['value'])}"
    out = [f"• {head}"]
    p = i["point"]
    if not p:
        out.append("  I/O도면 정보가 아직 등록되지 않았습니다 (코멘트만 있음).")
        return out
    spec = " · ".join(x for x in (p.get("device_name"), p.get("contact_type"), p.get("voltage"),
                                  f"정상 시 {p['normal_state']}" if p.get("normal_state") else None,
                                  p.get("location")) if x)
    if spec:
        out.append(f"  기기: {spec}")
    card = " ".join(x for x in (p.get("slot_no"), p.get("module_name"), p.get("channel")) if x)
    wire = " · ".join(x for x in (card or None,
                                  f"단자 {p['terminal_no']}" if p.get("terminal_no") else None,
                                  f"전선 {p['cable_no']}" if p.get("cable_no") else None,
                                  f"COM {p['com_group']}" if p.get("com_group") else None,
                                  f"전원 {p['power_group']}" if p.get("power_group") else None) if x)
    if wire:
        out.append(f"  배선: {wire}")
    if p.get("output_path"):
        out.append(f"  출력 경로: {p['output_path']}")
    if p.get("check_note"):
        out.append(f"  점검: {p['check_note']}")
    if i["usedBy"]:
        label = "이 출력을 만드는 내부 신호" if i["device"].startswith("Y") else "이 신호를 쓰는 내부 신호"
        out.append(f"  {label}: " + ", ".join(name_of(m["device"], m["comment"]) for m in i["usedBy"][:4])
                   + (f" 외 {len(i['usedBy']) - 4}개" if len(i["usedBy"]) > 4 else ""))
    return out


def compose(res, ladder_text, io, roots, signals_text=None):
    """결론 → [관련 신호] → [래더] → [I/O] 한 답변 (signals_text 가 없으면 예전처럼 결론 → [래더] → [I/O])"""
    return "\n\n".join(p for p in compose_parts(res, ladder_text, io, roots, signals_text).values() if p)


def compose_parts(res, ladder_text, io, roots, signals_text=None):
    """→ {conclusion, signals, ladder, io} — 모달은 칸별로 따로 그린다(래더 그림은 [래더 보기]를 눌러야 보인다)"""
    c = conclusion(res, roots)
    me = next((i for i in io["items"] if i["self"] and i["registered"]), None)
    if me:
        c = (f"결론: {name_of(res['device'], res.get('comment') or me['comment'])}은(는) 래더가 켜는 출력이 아니라 "
             f"현장 신호입니다. 현재 {_state(res.get('value'))} 상태입니다. 아래 I/O 정보로 현장을 확인하세요.")
    ladder = ("[래더 — 조건]\n" + ladder_text) if (c or signals_text) else ladder_text
    if not c and signals_text:
        # 결론 줄이 없으면(켜져 있음·판정 불가) 래더 첫 줄("M110은(는) 현재 켜져 있습니다")을 결론으로 쓴다
        first, _, rest = ladder_text.partition("\n")
        c, ladder = first, ("[래더 — 조건]\n" + rest.lstrip("\n")) if rest.strip() else None
    return {"conclusion": c, "signals": signals_text or None, "ladder": ladder, "io": render_io(io) or None}


__all__ = ["IoMasterStore", "root_leaves", "build_io", "compose", "compose_parts","conclusion", "group_hints", "render_io",
           "is_io_address"]
