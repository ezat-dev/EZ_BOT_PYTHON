"""
plc_ladder_db.py
=================
PLC 래더 조건 트리·디바이스 코멘트를 ez_bot_mes DB에서 **읽기 전용으로 직접** 조회한다
(md/plc-flow-contract.md §5, §8 확정 4 — 챗봇 모달에서도 래더를 보여줘야 하므로 자바 API를 거치지 않는다).

트리 모양은 자바 관리 화면(BotAdmPlcServiceImpl.getDeviceLadder, depth=0)과 같다 —
ladder_eval / ladder_diagnosis 가 그 모양을 그대로 쓴다.
  view = { device, comment, outputs: { "OUT": [ {outputId, categoryId, categoryCode, categoryName, section,
                                                  startStepNo, endStepNo, incomplete, tree}, … ], "SET": … } }
  node = { id, type, device, compareOp, compareSize, constValue, edge, comment, constComment, expandable, children }

⚠️ 읽기 전용 — 이 모듈은 SELECT만 한다.
⚠️ bot_adm_plc_* 테이블 구조가 바뀌면 자바와 같이 고쳐야 한다 (DDL: ez_bot_web/docs/sql/bot_adm_plc_ladder.sql).
   예전 ladder_source_db.py 는 옛 구조 기준이라 쓰지 않는다.
"""
import re

from app.core.ladder_eval import is_const_text, needed_devices

# 자바 BotAdmPlcServiceImpl.OUTPUT_ORDER 와 같은 순서
OUTPUT_ORDER = ("OUT", "SET", "RST", "FF", "PLS", "PLF")
_CONTACT_TYPES = ("CONTACT", "NOT_CONTACT")
# 디바이스 모양: 영문 1~3자 + 숫자/16진수(+ .비트). K10·H1F·E1.5 같은 상수는 아니다 (자바 looksLikeDevice 와 같음)
_DEVICE_LIKE = re.compile(r"^[A-Z]{1,3}[0-9A-F]+(\.[0-9A-F])?$")


def looks_like_device(text) -> bool:
    t = str(text or "").strip().upper()
    return bool(t) and not is_const_text(t) and bool(_DEVICE_LIKE.match(t))


def _default_query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def _in_clause(prefix, values):
    """IN (:p0, :p1 …) 와 바인드 값 — 값은 항상 바인드로 넘긴다"""
    names = [f"{prefix}{i}" for i in range(len(values))]
    return "(" + ", ".join(f":{n}" for n in names) + ")", dict(zip(names, values))


def _like(keyword):
    """LIKE 검색어 — % _ \\ 는 글자 그대로 찾도록 이스케이프"""
    k = str(keyword).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{k}%"


class LadderDb:
    def __init__(self, query=None):
        # ✅ query 는 테스트에서 가짜 DB로 바꿔 끼우기 위한 것 — (sql, params) → [dict]
        self._q = query or _default_query

    # ---------------------------------------------
    # PLC
    # ---------------------------------------------
    def plcs_for_facility(self, fac_code):
        """설비에 연결된(사용 중인) PLC 목록 — 결정 K1: 대화방 설비 → PLC"""
        return self._q("""
            SELECT p.id, p.plc_code, p.plc_name, p.instr_set, p.value_source
            FROM ez_bot_mes.bot_adm_plc p
            JOIN ez_bot_mes.bot_adm_plc_facility f ON f.plc_id = p.id
            JOIN ez_bot_mes.bot_mst_facility mf ON mf.fac_code = f.fac_code AND mf.use_yn = 'Y'   -- 설비관리 사용 설비만 (2026-12-08)
            WHERE f.fac_code = :fac AND f.use_yn = 'Y' AND p.use_yn = 'Y'
            ORDER BY f.sort_order, p.sort_order, p.plc_code
        """, {"fac": str(fac_code)})

    def get_plc(self, plc_code):
        rows = self._q("""
            SELECT id, plc_code, plc_name, instr_set
            FROM ez_bot_mes.bot_adm_plc WHERE plc_code = :c AND use_yn = 'Y'
        """, {"c": plc_code})
        return rows[0] if rows else None

    # ---------------------------------------------
    # 주소 / 코멘트 검색 (결정 K2: 낱말 포함 검색)
    # ---------------------------------------------
    def search_devices(self, plc_id, keyword, limit=20):
        """문장·낱말로 주소 찾기 (2026-11-30: "모터가 안돌아" → 모터/MOTOR …, plc_search_terms 참고)
           맞은 낱말 묶음이 많은 것 → 래더 출력이 있는 것(켜고 끄는 대상) → 주소 순.
           → [{device, comment, output_count}] — output_count 0 이면 래더에서 출력으로 쓰이지 않는 디바이스(입력 X 등)"""
        from app.core.plc_search_terms import intent_bonus, intent_of, score, search_terms
        groups = search_terms(keyword)
        intent = intent_of(keyword)
        if not groups:
            return []
        limit = max(1, min(int(limit), 100))
        alts = list(dict.fromkeys(str(a) for g in groups for a in g))[:40]
        params = {"p": plc_id}
        conds = []
        for i, a in enumerate(alts):
            params[f"k{i}"] = _like(a)
            conds.append(f"(c.device LIKE :k{i} OR UPPER(c.comment) LIKE UPPER(:k{i}))")
        where = " OR ".join(conds)
        # 코멘트 표 기준으로 넓게 받고(출력 수 포함), 점수는 파이썬에서 매긴다
        rows = self._q(f"""
            SELECT c.device, c.comment,
                   (SELECT COUNT(*) FROM ez_bot_mes.bot_adm_plc_device_output o
                      JOIN ez_bot_mes.bot_adm_plc_category ct ON ct.id = o.category_id AND ct.use_yn = 'Y'
                     WHERE o.plc_id = c.plc_id AND o.device = c.device) AS output_count
            FROM ez_bot_mes.bot_adm_plc_device_comment c
            WHERE c.plc_id = :p AND ({where})
            LIMIT 400
        """, params)
        out = {str(r["device"]).upper(): {"device": str(r["device"]).upper(), "comment": r.get("comment"),
                                          "output_count": int(r.get("output_count") or 0)} for r in rows}
        # 코멘트가 없는 주소를 주소로 직접 물은 경우(X20 등) — 래더 출력에서
        devs = [a.upper() for a in alts if re.fullmatch(r"[A-Z]{1,3}[0-9A-F]+(\.[0-9A-F])?", a.upper())]
        if devs:
            clause, ps = _in_clause("d", devs)
            for r in self._q(f"""
                SELECT o.device, COUNT(*) AS output_count FROM ez_bot_mes.bot_adm_plc_device_output o
                WHERE o.plc_id = :p AND o.device IN {clause} GROUP BY o.device
            """, {"p": plc_id, **ps}):
                d = str(r["device"]).upper()
                out.setdefault(d, {"device": d, "comment": None, "output_count": int(r.get("output_count") or 0)})
        scored = []
        for r in out.values():
            s = score(groups, r["device"], r["comment"])
            if s > 0:
                scored.append((s + intent_bonus(intent, r["device"], r["comment"]), r))
        scored.sort(key=lambda x: (-x[0], x[1]["output_count"] == 0, x[1]["device"]))
        return [r for _, r in scored[:limit]]

    def get_comments(self, plc_id, devices):
        devs = sorted({str(d).upper() for d in devices if d and looks_like_device(d)})
        if not devs:
            return {}
        clause, params = _in_clause("d", devs)
        rows = self._q(f"""
            SELECT device, comment FROM ez_bot_mes.bot_adm_plc_device_comment
            WHERE plc_id = :p AND device IN {clause}
        """, {"p": plc_id, **params})
        return {str(r["device"]).upper(): r.get("comment") for r in rows if r.get("comment")}

    # ---------------------------------------------
    # 조건 트리 (자바 getDeviceLadder depth=0 과 같은 모양)
    # ---------------------------------------------
    def device_view(self, plc_id, device):
        dev = str(device or "").strip().upper()
        view = {"device": dev, "comment": None, "outputs": {}}
        if not dev:
            return view
        outputs = self._q("""
            SELECT o.id AS outputId, o.category_id AS categoryId,
                   c.category_code AS categoryCode, c.category_name AS categoryName,
                   o.control_type AS controlType, o.section, o.start_step_no AS startStepNo,
                   o.end_step_no AS endStepNo, o.incomplete_yn AS incompleteYn
            FROM ez_bot_mes.bot_adm_plc_device_output o
            JOIN ez_bot_mes.bot_adm_plc_category c ON c.id = o.category_id
            WHERE o.plc_id = :p AND o.device = :d AND c.use_yn = 'Y'
            ORDER BY c.sort_order, c.category_code, o.end_step_no, o.id
        """, {"p": plc_id, "d": dev})
        if not outputs:
            view["comment"] = self.get_comments(plc_id, [dev]).get(dev)
            return view

        ids = [int(o["outputId"]) for o in outputs]
        clause, params = _in_clause("o", ids)
        node_rows = self._q(f"""
            SELECT id, output_id, parent_node_id, node_type, device, compare_op, compare_size, const_value, edge, seq
            FROM ez_bot_mes.bot_adm_plc_condition_node
            WHERE output_id IN {clause}
            ORDER BY output_id, parent_node_id, seq
        """, params)
        roots = assemble_trees(node_rows)

        # 접점 디바이스 중 이 PLC에서 출력으로도 쓰이는 것 → expandable (내부릴레이 추적 대상)
        contacts = set()
        for r in roots.values():
            _walk(r, lambda n: contacts.add(n["device"]) if n["type"] in _CONTACT_TYPES and n.get("device") else None)
        expandable = self._devices_having_outputs(plc_id, contacts)

        named = {dev}
        for r in roots.values():
            _walk(r, lambda n: named.update(x for x in (n.get("device"), n.get("constValue")) if x and looks_like_device(x)))
        comments = self.get_comments(plc_id, named)
        view["comment"] = comments.get(dev)

        grouped = {t: [] for t in OUTPUT_ORDER}
        for o in outputs:
            tree = roots.get(int(o["outputId"]))
            if tree is not None:
                _walk(tree, lambda n: _decorate(n, comments, expandable))
            grouped.setdefault(str(o["controlType"]), []).append({
                "outputId": int(o["outputId"]),
                "categoryId": o.get("categoryId"),
                "categoryCode": o.get("categoryCode"),
                "categoryName": o.get("categoryName"),
                "section": o.get("section"),
                "startStepNo": o.get("startStepNo"),
                "endStepNo": o.get("endStepNo"),
                "incomplete": o.get("incompleteYn") == "Y",
                "tree": tree,
            })
        view["outputs"] = {t: lst for t, lst in grouped.items() if lst}
        return view

    def device_usage(self, plc_id, device, limit=30):
        """주소 설명용 — 래더에서 이 주소가 어떻게 쓰이는지(2026-11-01, "X20 뭐야?").
           → {"driven": [{control_type, section, file_name, start_step_no}],      이 주소를 켜고 끄는 명령(OUT/SET/RST…)
               "used_by": [{device, comment, control_type, section, file_name}], 이 주소를 조건으로 쓰는 출력
               "used_by_total": n}"""
        dev = str(device or "").strip().upper()
        driven = self._q("""
            SELECT o.control_type, o.section, c.file_name, o.start_step_no
            FROM ez_bot_mes.bot_adm_plc_device_output o
            JOIN ez_bot_mes.bot_adm_plc_category c ON c.id = o.category_id AND c.use_yn = 'Y'
            WHERE o.plc_id = :p AND o.device = :d
            ORDER BY c.sort_order, o.start_step_no
        """, {"p": plc_id, "d": dev})
        limit = max(1, min(int(limit), 100))
        used = self._q(f"""
            SELECT o.device, o.control_type, MIN(o.section) AS section, MIN(c.file_name) AS file_name,
                   MIN(o.start_step_no) AS start_step_no
            FROM ez_bot_mes.bot_adm_plc_condition_node n
            JOIN ez_bot_mes.bot_adm_plc_device_output o ON o.id = n.output_id
            JOIN ez_bot_mes.bot_adm_plc_category c ON c.id = o.category_id AND c.use_yn = 'Y'
            WHERE o.plc_id = :p AND n.device = :d AND o.device <> :d
            GROUP BY o.device, o.control_type
            ORDER BY MIN(c.sort_order), MIN(o.start_step_no)
        """, {"p": plc_id, "d": dev})
        comments = self.get_comments(plc_id, [r["device"] for r in used[:limit]])
        used_by = [{"device": str(r["device"]).upper(), "comment": comments.get(str(r["device"]).upper()),
                    "control_type": r.get("control_type"), "section": r.get("section"), "file_name": r.get("file_name")}
                   for r in used[:limit]]
        return {"driven": driven, "used_by": used_by, "used_by_total": len(used)}

    def _devices_having_outputs(self, plc_id, devices):
        devs = sorted({str(d).upper() for d in devices if d})
        if not devs:
            return set()
        clause, params = _in_clause("d", devs)
        rows = self._q(f"""
            SELECT DISTINCT o.device FROM ez_bot_mes.bot_adm_plc_device_output o
            JOIN ez_bot_mes.bot_adm_plc_category c ON c.id = o.category_id
            WHERE o.plc_id = :p AND c.use_yn = 'Y' AND o.device IN {clause}
        """, {"p": plc_id, **params})
        return {str(r["device"]).upper() for r in rows}

    # ---------------------------------------------
    # 진단 준비 — 따라갈 트리를 DB에서 먼저 모으고, 읽어야 할 주소를 한 번에 정한다
    # ---------------------------------------------
    def collect_for_diagnosis(self, plc_id, device, max_depth=2, max_devices=8, limit=100):
        """⚠️ PLC 값은 PLC당 5초에 한 번만 읽힌다(plc_gateway). 진단이 내부릴레이를 따라갈 때마다 값을 따로 읽으면
              단계마다 5초씩 기다리게 되므로, 따라갈 수 있는 트리를 DB에서 먼저 모은 뒤 필요한 주소를 한 번에 읽는다.
           → (views {디바이스: view}, needed [주소…] (limit 개까지, 대상 디바이스와 가까운 것부터))"""
        root = str(device).strip().upper()
        views, needed = {}, [root]
        frontier = [root]
        for depth in range(max_depth + 1):
            nxt = []
            for dev in frontier:
                if dev in views or len(views) >= max_devices:
                    continue
                view = self.device_view(plc_id, dev)
                views[dev] = view
                for lst in view["outputs"].values():
                    for o in lst:
                        for d in sorted(needed_devices(o.get("tree"))):
                            if d not in needed:
                                needed.append(d)
                        if depth < max_depth and o.get("tree"):
                            _walk(o["tree"], lambda n: nxt.append(str(n["device"]).upper())
                                  if n.get("expandable") and n.get("device") else None)
            frontier = [d for d in dict.fromkeys(nxt) if d not in views]
            if not frontier:
                break
        return views, needed[:limit]


def assemble_trees(rows):
    """노드 행 → {output_id: 루트 노드}. 형제는 seq 순 (쿼리가 output_id, parent_node_id, seq 순)"""
    by_id, roots = {}, {}
    for r in rows:
        by_id[r["id"]] = {
            "id": r["id"],
            "type": r.get("node_type"),
            "device": (str(r["device"]).upper() if r.get("device") else None),
            "compareOp": r.get("compare_op"),
            "compareSize": r.get("compare_size"),
            "constValue": (str(r["const_value"]).upper() if r.get("const_value") else None),
            "edge": r.get("edge"),
            "comment": None,
            "constComment": None,
            "expandable": False,
            "children": [],
        }
    for r in sorted(rows, key=lambda x: (x["output_id"], x["parent_node_id"] is not None,
                                         x["parent_node_id"] or 0, x.get("seq") or 0)):
        n = by_id[r["id"]]
        if r.get("parent_node_id") is None:
            roots[int(r["output_id"])] = n
        else:
            parent = by_id.get(r["parent_node_id"])
            if parent is not None:
                parent["children"].append(n)
    return roots


def _walk(node, fn):
    if not node:
        return
    fn(node)
    for c in node.get("children") or []:
        _walk(c, fn)


def _decorate(n, comments, expandable):
    if n.get("device"):
        n["comment"] = comments.get(n["device"])
    if n.get("constValue"):
        n["constComment"] = comments.get(n["constValue"])
    n["expandable"] = n["type"] in _CONTACT_TYPES and n.get("device") in expandable


class SnapshotSource:
    """ladder_diagnosis 용 데이터 출처 — 트리는 DB(collect_for_diagnosis 로 미리 읽은 것),
       값은 plc_gateway 로 한 번 읽어 둔 스냅샷({주소: 게이트웨이 정규화 값}). 진단 중에는 네트워크를 쓰지 않는다."""

    def __init__(self, db: LadderDb, plc_id, views=None, values=None):
        self.db = db
        self.plc_id = plc_id
        self.views = dict(views or {})
        self.values = {str(k).upper(): v for k, v in (values or {}).items()}

    def get_device(self, plc_id, device):
        dev = str(device).upper()
        if dev not in self.views:
            self.views[dev] = self.db.device_view(self.plc_id, dev)
        return self.views[dev]

    def get_values(self, plc_id, devices):
        # 스냅샷에 없는 주소는 빼서 돌려준다 → 래더 엔진에서 "모름"
        return {d: self.values[str(d).upper()] for d in devices if str(d).upper() in self.values}
