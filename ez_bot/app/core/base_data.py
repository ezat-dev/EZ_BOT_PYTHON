"""
base_data.py — 시스템관리 › 기준데이터관리 (2026-12-03)

101 서버(192.168.1.101)의 예시 MES 스키마 3개(ez_bot_batch / ez_bot_mesh / ez_bot_cm)의 표를
관리 화면에서 직접 조회·추가·수정·삭제한다. 챗봇 DB(ez_bot_mes)에는 동기화 때 반영된다.

접속: ez_bot_mes.bot_adm_source 의 src_db 행(서버·포트·DB 이름·cred_env_key) + .env 계정
      — scada_status._source_db_url() 과 같은 규칙. 스키마마다 엔진 하나를 만들어 재사용한다.

⚠️ 안전 규칙
   - 스키마는 SCHEMAS 의 세 개만. 그 밖의 이름은 조회·쓰기 모두 거부.
   - 표·컬럼 이름은 모두 information_schema 에 실제로 있는 것과 맞춰 본 뒤 백틱으로 감싼다. 값은 항상 바인드 변수.
   - 만드는 SQL 은 SELECT / INSERT / UPDATE / DELETE 뿐 (DDL 없음). 뷰는 보기 전용.
   - 쓰기는 한 번에 트랜잭션 하나(engine.begin). 수정·삭제는 기본키로만, 기본키 없는 표는 거부.
"""
import datetime as _dt
import decimal
import re
import threading
import time

from sqlalchemy import create_engine, text

from app.core import mes_tables as mt

SCHEMAS = {
    "ez_bot_batch": "배치로",
    "ez_bot_mesh": "메시벨트로",
    "ez_bot_cm": "연속로",
}

MAX_PAGE_SIZE = 500
MAX_DELETE = 200
_META_TTL = 30          # 초 — 다른 사람이 표를 고칠 수 있어서 컬럼 정보는 잠깐만 기억한다

CHAR_TYPES = {"char", "varchar", "tinytext", "text", "mediumtext", "longtext", "enum", "set"}
BINARY_TYPES = {"binary", "varbinary", "tinyblob", "blob", "mediumblob", "longblob", "bit", "geometry"}

_engines = {}
_engine_lock = threading.Lock()
_meta_cache = {}        # (schema, table) → (시각, 컬럼 목록)


class BaseDataError(ValueError):
    """화면에 그대로 보여 줄 수 있는 잘못된 요청"""


# ─────────────────────────── 접속 ───────────────────────────
def _check_schema(schema):
    s = str(schema or "").strip()
    if s not in SCHEMAS:
        raise BaseDataError("허용되지 않은 스키마입니다.")
    return s


def _engine(schema):
    schema = _check_schema(schema)
    eng = _engines.get(schema)
    if eng is not None:
        return eng
    with _engine_lock:
        eng = _engines.get(schema)
        if eng is not None:
            return eng
        from app.core.db_query import execute_query
        from app.core.scada_status import _source_db_url
        rows = execute_query("""
            SELECT src_db, db_host, db_port, db_name, db_schema, db_type, cred_env_key, db_username, db_password
            FROM ez_bot_mes.bot_adm_source WHERE src_db = :s
        """, {"s": schema})
        if not rows:
            raise BaseDataError(f"출처({schema})가 bot_adm_source 에 없습니다.")
        r = dict(rows[0])
        url = _source_db_url({**r, "schema": r.get("db_schema") or schema})
        if not url:
            raise BaseDataError(f"출처({schema})의 접속 정보를 만들 수 없습니다(계정 확인).")
        eng = create_engine(url, pool_pre_ping=True, pool_recycle=1800, pool_size=3, max_overflow=2)
        _engines[schema] = eng
        return eng


def _q(name):
    """식별자 백틱 감싸기 — information_schema 와 맞춰 본 이름만 들어온다"""
    s = str(name)
    if "`" in s or not s:
        raise BaseDataError("이름이 올바르지 않습니다.")
    return f"`{s}`"


# ─────────────────────────── 메타 정보 ───────────────────────────
def list_tables(schema):
    """[{name, type: TABLE|VIEW, comment, rows, readOnly}] — 백업 표는 빼고"""
    schema = _check_schema(schema)
    eng = _engine(schema)
    with eng.connect() as c:
        tabs = c.execute(text("""
            SELECT TABLE_NAME AS name, TABLE_TYPE AS ttype, TABLE_COMMENT AS cmt, TABLE_ROWS AS est
            FROM information_schema.TABLES WHERE TABLE_SCHEMA = :s ORDER BY TABLE_NAME
        """), {"s": schema}).mappings().all()
        out = []
        for t in tabs:
            if mt.is_backup(t["name"]):     # 12-08 백업 표(*_bak_20261208)는 목록에서만 숨김 (2026-12-22 사용자 요청)
                continue
            is_view = t["ttype"] != "BASE TABLE"
            cnt = None
            if not is_view:
                try:
                    cnt = c.execute(text(f"SELECT COUNT(*) FROM {_q(schema)}.{_q(t['name'])}")).scalar()
                except Exception:
                    cnt = t["est"]
            cmt = t["cmt"] or ""
            if is_view and cmt.upper() == "VIEW":
                cmt = ""
            out.append({"name": t["name"], "type": "VIEW" if is_view else "TABLE", "comment": cmt,
                        "rows": int(cnt) if cnt is not None else None, "readOnly": is_view})
    return out


def _table_type(schema, table):
    with _engine(schema).connect() as c:
        r = c.execute(text("""
            SELECT TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA = :s AND TABLE_NAME = :t
        """), {"s": schema, "t": table}).scalar()
    if r is None:
        raise BaseDataError("없는 표입니다.")
    return "TABLE" if r == "BASE TABLE" else "VIEW"


def get_columns(schema, table, force=False):
    """[{name, dataType, columnType, nullable, pk, autoInc, generated, default, hasDefault, comment, maxLen, isChar, isBinary}]"""
    schema = _check_schema(schema)
    table = str(table or "").strip()
    key = (schema, table)
    hit = _meta_cache.get(key)
    if hit and not force and time.time() - hit[0] < _META_TTL:
        return hit[1]
    with _engine(schema).connect() as c:
        rows = c.execute(text("""
            SELECT COLUMN_NAME, DATA_TYPE, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY, EXTRA, COLUMN_DEFAULT,
                   COLUMN_COMMENT, CHARACTER_MAXIMUM_LENGTH
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = :s AND TABLE_NAME = :t ORDER BY ORDINAL_POSITION
        """), {"s": schema, "t": table}).mappings().all()
    if not rows:
        raise BaseDataError("없는 표입니다.")
    cols = []
    for r in rows:
        dt = str(r["DATA_TYPE"] or "").lower()
        extra = str(r["EXTRA"] or "").lower()
        default = r["COLUMN_DEFAULT"]
        # MariaDB 10.2+ 는 기본값 없음을 NULL, 문자열 NULL 기본값을 'NULL' 로 준다
        has_default = default is not None
        cols.append({
            "name": r["COLUMN_NAME"],
            "dataType": dt,
            "columnType": r["COLUMN_TYPE"],
            "nullable": r["IS_NULLABLE"] == "YES",
            "pk": r["COLUMN_KEY"] == "PRI",
            "autoInc": "auto_increment" in extra,
            "generated": "generated" in extra or "virtual" in extra or "stored" in extra or "persistent" in extra,
            "default": None if default is None or str(default).upper() == "NULL" else str(default).strip("'"),
            "hasDefault": has_default,
            "comment": r["COLUMN_COMMENT"] or "",
            "maxLen": int(r["CHARACTER_MAXIMUM_LENGTH"]) if r["CHARACTER_MAXIMUM_LENGTH"] is not None else None,
            "isChar": dt in CHAR_TYPES,
            "isBinary": dt in BINARY_TYPES,
        })
    _meta_cache[key] = (time.time(), cols)
    return cols


def table_info(schema, table):
    schema = _check_schema(schema)
    cols = get_columns(schema, table, force=True)
    ttype = _table_type(schema, table)
    pk = [c["name"] for c in cols if c["pk"]]
    return {"schema": schema, "table": table, "type": ttype, "readOnly": ttype != "TABLE",
            "pk": pk, "columns": cols}


# ─────────────────────────── 값 변환 ───────────────────────────
def _out(v):
    if v is None:
        return None
    if isinstance(v, _dt.datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, _dt.date):
        return v.isoformat()
    if isinstance(v, _dt.timedelta):
        secs = int(v.total_seconds())
        sign = "-" if secs < 0 else ""
        secs = abs(secs)
        return f"{sign}{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}"
    if isinstance(v, decimal.Decimal):
        return format(v, "f")
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"(이진 {len(bytes(v))}바이트)"
    return v


def _in(col, v):
    """화면에서 온 값 → DB 바인드 값"""
    if v is None:
        return None
    if isinstance(v, bool):
        v = 1 if v else 0
    if isinstance(v, (dict, list)):
        raise BaseDataError(f"{col['name']}: 값 형식이 올바르지 않습니다.")
    if isinstance(v, str):
        if v == "" and not col["isChar"]:
            return None
        if col["dataType"] in ("datetime", "timestamp") and "T" in v:
            v = v.replace("T", " ")
            if len(v) == 16:
                v += ":00"
    return v


def _cols_map(schema, table):
    cols = get_columns(schema, table, force=True)
    return cols, {c["name"]: c for c in cols}


def _require_table(schema, table):
    if _table_type(schema, table) != "TABLE":
        raise BaseDataError("뷰는 보기 전용입니다.")


# ─────────────────────────── 조회 ───────────────────────────
def list_rows(schema, table, page=1, size=50, search=None, sort=None, direction="ASC"):
    schema = _check_schema(schema)
    cols, cmap = _cols_map(schema, table)
    try:
        page = max(1, int(page or 1))
        size = max(1, min(MAX_PAGE_SIZE, int(size or 50)))
    except (TypeError, ValueError):
        raise BaseDataError("페이지 값이 올바르지 않습니다.")
    params = {}
    where = ""
    q = str(search or "").strip()
    if q:
        char_cols = [c["name"] for c in cols if c["isChar"]]
        if char_cols:
            esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params["q"] = f"%{esc}%"
            where = " WHERE " + " OR ".join(f"{_q(n)} LIKE :q" for n in char_cols)
        else:
            where = " WHERE 1=0"
    order = ""
    sort = str(sort or "").strip()
    d = "DESC" if str(direction or "").upper() == "DESC" else "ASC"
    if sort:
        if sort not in cmap:
            raise BaseDataError("정렬 컬럼이 올바르지 않습니다.")
        order = f" ORDER BY {_q(sort)} {d}"
    else:
        pk = [c["name"] for c in cols if c["pk"]]
        if pk:
            order = " ORDER BY " + ", ".join(f"{_q(n)} {d}" for n in pk)
    src = f"{_q(schema)}.{_q(table)}"
    with _engine(schema).connect() as c:
        total = c.execute(text(f"SELECT COUNT(*) FROM {src}{where}"), params).scalar() or 0
        params2 = dict(params, lim=size, off=(page - 1) * size)
        rows = c.execute(text(f"SELECT * FROM {src}{where}{order} LIMIT :lim OFFSET :off"), params2).mappings().all()
    return {"total": int(total), "page": page, "size": size,
            "rows": [{k: _out(v) for k, v in r.items()} for r in rows]}


# ─────────────────────────── 쓰기 ───────────────────────────
def _user(user):
    return user or "-"


def insert_row(schema, table, values, user=None):
    schema = _check_schema(schema)
    _require_table(schema, table)
    cols, cmap = _cols_map(schema, table)
    if not isinstance(values, dict) or not values:
        raise BaseDataError("넣을 값이 없습니다.")
    names, params = [], {}
    for k, v in values.items():
        col = cmap.get(k)
        if col is None:
            raise BaseDataError(f"없는 컬럼입니다: {k}")
        if col["autoInc"] or col["generated"] or col["isBinary"]:
            continue
        val = _in(col, v)
        if val is None:
            if col["nullable"] or col["hasDefault"]:
                continue        # 비운 칸은 넣지 않는다 — 기본값 또는 NULL
            raise BaseDataError(f"{col['comment'] or col['name']}: 값이 필요합니다.")
        p = f"p{len(names)}"
        names.append(col["name"])
        params[p] = val
    missing = [c for c in cols if not c["nullable"] and not c["hasDefault"] and not c["autoInc"]
               and not c["generated"] and c["name"] not in names]
    if missing:
        raise BaseDataError("필수 값이 비어 있습니다: " + ", ".join(c["comment"] or c["name"] for c in missing))
    if not names:
        raise BaseDataError("넣을 값이 없습니다.")
    sql = (f"INSERT INTO {_q(schema)}.{_q(table)} ({', '.join(_q(n) for n in names)}) "
           f"VALUES ({', '.join(':p' + str(i) for i in range(len(names)))})")
    with _engine(schema).begin() as c:
        res = c.execute(text(sql), params)
        affected, new_id = res.rowcount, getattr(res, "lastrowid", None)
    print(f"[BASE_DATA] INSERT {schema}.{table} rows={affected} id={new_id or '-'} cols={len(names)} user={_user(user)}")
    return {"affected": affected, "insertId": new_id}


def _pk_where(cols, pk_values, prefix="k"):
    pk = [c for c in cols if c["pk"]]
    if not pk:
        raise BaseDataError("기본키가 없는 표는 수정·삭제할 수 없습니다.")
    if not isinstance(pk_values, dict):
        raise BaseDataError("기본키 값이 올바르지 않습니다.")
    parts, params = [], {}
    for i, c in enumerate(pk):
        if c["name"] not in pk_values or pk_values[c["name"]] is None or pk_values[c["name"]] == "":
            raise BaseDataError(f"기본키 값이 없습니다: {c['name']}")
        p = f"{prefix}{i}"
        parts.append(f"{_q(c['name'])} = :{p}")
        params[p] = _in(c, pk_values[c["name"]])
    return " AND ".join(parts), params


def update_row(schema, table, pk_values, values, user=None):
    schema = _check_schema(schema)
    _require_table(schema, table)
    cols, cmap = _cols_map(schema, table)
    if not isinstance(values, dict) or not values:
        raise BaseDataError("바뀐 값이 없습니다.")
    where, params = _pk_where(cols, pk_values)
    sets = []
    for k, v in values.items():
        col = cmap.get(k)
        if col is None:
            raise BaseDataError(f"없는 컬럼입니다: {k}")
        if col["pk"] or col["autoInc"] or col["generated"] or col["isBinary"]:
            raise BaseDataError(f"고칠 수 없는 컬럼입니다: {k}")
        val = _in(col, v)
        if val is None and not col["nullable"]:
            raise BaseDataError(f"{col['comment'] or col['name']}: 값이 필요합니다.")
        p = f"v{len(sets)}"
        sets.append(f"{_q(k)} = :{p}")
        params[p] = val
    sql = f"UPDATE {_q(schema)}.{_q(table)} SET {', '.join(sets)} WHERE {where}"
    with _engine(schema).begin() as c:
        affected = c.execute(text(sql), params).rowcount
        if affected > 1:            # 기본키라 1건을 넘을 수 없다 — 넘으면 되돌린다
            raise BaseDataError("여러 행이 바뀌려 해서 취소했습니다.")
    print(f"[BASE_DATA] UPDATE {schema}.{table} rows={affected} cols={','.join(values.keys())} user={_user(user)}")
    return {"affected": affected}


def delete_rows(schema, table, keys, user=None):
    schema = _check_schema(schema)
    _require_table(schema, table)
    cols, _ = _cols_map(schema, table)
    if not isinstance(keys, list) or not keys:
        raise BaseDataError("지울 행이 없습니다.")
    if len(keys) > MAX_DELETE:
        raise BaseDataError(f"한 번에 {MAX_DELETE}건까지 지울 수 있습니다.")
    stmts = [_pk_where(cols, k) for k in keys]
    affected = 0
    with _engine(schema).begin() as c:
        for where, params in stmts:
            n = c.execute(text(f"DELETE FROM {_q(schema)}.{_q(table)} WHERE {where}"), params).rowcount
            if n > 1:
                raise BaseDataError("여러 행이 지워지려 해서 취소했습니다.")
            affected += n
    print(f"[BASE_DATA] DELETE {schema}.{table} rows={affected}/{len(keys)} user={_user(user)}")
    return {"affected": affected, "requested": len(keys)}


# ─────────────────────────── 경도 입력 (2026-12-07 사용자 요청) ───────────────────────────
# "경도값을 추가할 때는 LOT 선택 후 선택한 로트에 경도값을 저장" — 작업지시(LOT)를 고르고 측정값만 넣으면
# 검사번호·평균·판정·설비/제품 코드는 여기서 채워 경도 검사 표(예: mesh_prc_hardness)에 한 줄 넣는다.
# 표 이름은 스키마마다 접두어가 다르다(app/core/mes_tables.py, 2026-12-22).
# 세 스키마의 표 구조가 같다(tools/sample_mes/build_sample_mes.py). 판정 규칙도 그 스크립트와 같다:
#   표면경도 평균이 제품 기준(surf_hrc_min~max) 밖이면 NG, 심부경도·유효경화깊이는 값과 기준이 있을 때만 본다.
HARD_FAC = {"ez_bot_batch": "BATCH-01", "ez_bot_mesh": "MESH-01", "ez_bot_cm": "CONT-01"}
_INSP_PREFIX = {"ez_bot_batch": "QB", "ez_bot_mesh": "QM", "ez_bot_cm": "QC"}
INSP_TYPES = ["공정순회", "중간", "최종"]
HRC_RANGE = (10.0, 70.0)
ECD_RANGE = (0.0, 5.0)
_INSP_NO = re.compile(r"^([A-Z]+)(\d{4})-(\d+)$")


def _f(v):
    return None if v is None else float(v)


def _spec_out(r):
    return {
        "surfMin": _f(r.get("surf_hrc_min")), "surfMax": _f(r.get("surf_hrc_max")),
        "coreMin": _f(r.get("core_hrc_min")), "coreMax": _f(r.get("core_hrc_max")),
        "ecdMin": _f(r.get("ecd_min_mm")), "ecdMax": _f(r.get("ecd_max_mm")),
        "surfTxt": r.get("surf_spec_txt"), "coreTxt": r.get("core_spec_txt"), "ecdTxt": r.get("ecd_spec_txt"),
        "treatType": r.get("treat_type"),
    }


def _tables(schema):
    """경도 입력에 쓰는 표 이름 — (경도, 작업지시, 제품, 사용자)"""
    return tuple(mt.name(schema, o) for o in ("tb_hardness_inspect", "tb_work_order", "tb_product", "tb_user"))


def _next_insp_no(c, schema, when):
    """지금 있는 검사번호 중 일련번호가 가장 큰 것 + 1. 형식은 Q{설비 글자}{YYMM}-{5자리} (YYMM 은 측정 시각)"""
    H = _tables(schema)[0]
    last = c.execute(text(
        f"SELECT insp_no FROM {H} WHERE insp_no LIKE 'Q%-%' "
        "ORDER BY CAST(SUBSTRING_INDEX(insp_no, '-', -1) AS UNSIGNED) DESC LIMIT 1")).scalar()
    m = _INSP_NO.match(last or "")
    prefix = m.group(1) if m else _INSP_PREFIX[schema]
    seq = int(m.group(3)) if m else 0
    width = len(m.group(3)) if m else 5
    return f"{prefix}{when:%y%m}-{seq + 1:0{width}d}"


def _insp_types(c, schema):
    have = [r[0] for r in c.execute(text(
        f"SELECT insp_type FROM {_tables(schema)[0]} GROUP BY insp_type ORDER BY COUNT(*) DESC")).all() if r[0]]
    return [t for t in INSP_TYPES if t in have or not have] + [t for t in have if t not in INSP_TYPES]


def hardness_lots(schema, q=None, limit=100):
    """LOT 고르기 목록 — 진행 중(시작했고 끝나지 않음) 먼저, 그다음 시작 시각 최근 순. 계획(시작 전) LOT 은 뺀다.
    → {facCode, now, nextInspNo, inspTypes, users, lots: [{woNo, lotNo, prodCd, prodNm, equipCd, startDt, endDt,
       workStatus, judge, inspCnt, lastInspDt, spec}]}"""
    schema = _check_schema(schema)
    try:
        limit = max(1, min(300, int(limit or 100)))
    except (TypeError, ValueError):
        limit = 100
    params = {"lim": limit}
    where = "w.start_dt IS NOT NULL"
    qs = str(q or "").strip()
    if qs:
        esc = qs.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["q"] = f"%{esc}%"
        where += " AND (w.lot_no LIKE :q OR w.wo_no LIKE :q OR w.prod_cd LIKE :q OR p.prod_nm LIKE :q)"
    H, W, P, U = _tables(schema)
    with _engine(schema).connect() as c:
        now = c.execute(text("SELECT NOW()")).scalar()
        rows = c.execute(text(f"""
            SELECT w.wo_no, w.lot_no, w.prod_cd, w.equip_cd, w.start_dt, w.end_dt, w.work_status, w.judge AS wo_judge,
                   p.prod_nm, p.treat_type, p.surf_hrc_min, p.surf_hrc_max, p.core_hrc_min, p.core_hrc_max,
                   p.ecd_min_mm, p.ecd_max_mm, p.surf_spec_txt, p.core_spec_txt, p.ecd_spec_txt,
                   (SELECT COUNT(*) FROM {H} h WHERE h.wo_no = w.wo_no) AS insp_cnt,
                   (SELECT MAX(h.insp_dt) FROM {H} h WHERE h.wo_no = w.wo_no) AS last_insp
            FROM {W} w LEFT JOIN {P} p ON p.prod_cd = w.prod_cd
            WHERE {where}
            ORDER BY (w.end_dt IS NULL) DESC, w.start_dt DESC, w.wo_no DESC
            LIMIT :lim
        """), params).mappings().all()
        users = c.execute(text(
            f"SELECT user_id, user_nm, dept_nm FROM {U} WHERE use_yn = 'Y' ORDER BY user_id")).mappings().all()
        types = _insp_types(c, schema)
        next_no = _next_insp_no(c, schema, now)
    lots = [{
        "woNo": r["wo_no"], "lotNo": r["lot_no"], "prodCd": r["prod_cd"], "prodNm": r["prod_nm"],
        "equipCd": r["equip_cd"], "startDt": _out(r["start_dt"]), "endDt": _out(r["end_dt"]),
        "workStatus": r["work_status"], "judge": r["wo_judge"], "inspCnt": int(r["insp_cnt"] or 0),
        "lastInspDt": _out(r["last_insp"]), "spec": _spec_out(r),
    } for r in rows]
    return {"facCode": HARD_FAC[schema], "now": _out(now), "nextInspNo": next_no, "inspTypes": types,
            "users": [{"userId": u["user_id"], "userNm": u["user_nm"], "deptNm": u["dept_nm"]} for u in users],
            "lots": lots}


def _num(v, label, lo, hi, digits, required=False):
    if v is None or (isinstance(v, str) and not v.strip()):
        if required:
            raise BaseDataError(f"{label}: 값을 넣어 주세요.")
        return None
    if isinstance(v, bool):
        raise BaseDataError(f"{label}: 숫자가 아닙니다.")
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        raise BaseDataError(f"{label}: 숫자가 아닙니다.")
    if x != x or not (lo <= x <= hi):
        raise BaseDataError(f"{label}: {lo:g}~{hi:g} 사이여야 합니다.")
    return round(x, digits)


def _parse_dt(v):
    s = str(v or "").strip().replace("T", " ")
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return _dt.datetime.strptime(s[:19], fmt)
        except ValueError:
            pass
    raise BaseDataError("측정 시각 형식이 올바르지 않습니다(YYYY-MM-DD HH:MM).")


def hardness_judge(spec, avg, core, ecd):
    """→ (OK|NG, [사유…]) — build_sample_mes.py 의 사유 문구와 같은 모양"""
    why = []
    s_lo, s_hi = spec.get("surfMin"), spec.get("surfMax")
    if s_lo is not None and s_hi is not None:
        if avg > s_hi:
            why.append(f"표면경도 상한 초과 (기준 {s_lo:g}~{s_hi:g} HRC)")
        elif avg < s_lo:
            why.append(f"표면경도 하한 미달 (기준 {s_lo:g}~{s_hi:g} HRC)")
    c_lo, c_hi = spec.get("coreMin"), spec.get("coreMax")
    if core is not None and c_lo is not None and c_hi is not None:
        if core > c_hi:
            why.append(f"심부경도 상한 초과 (기준 {c_lo:g}~{c_hi:g} HRC)")
        elif core < c_lo:
            why.append(f"심부경도 하한 미달 (기준 {c_lo:g}~{c_hi:g} HRC)")
    e_lo, e_hi = spec.get("ecdMin"), spec.get("ecdMax")
    if ecd is not None and e_lo is not None and e_hi is not None:
        if ecd > e_hi:
            why.append(f"유효경화깊이 초과 (기준 {e_lo:g}~{e_hi:g} mm)")
        elif ecd < e_lo:
            why.append(f"유효경화깊이 미달 (기준 {e_lo:g}~{e_hi:g} mm)")
    return ("NG" if why else "OK"), why


def insert_hardness(schema, body, user=None):
    """body: {woNo, lotNo?, inspType, inspDt?(기본 지금), surf1, surf2?, surf3?, core?, ecd?, inspectorId?, memo?}
    표면경도는 1~3점 — 비운 점은 넣은 점들의 평균으로 채운다(세 컬럼 모두 NOT NULL).
    → {inspNo, woNo, lotNo, judge, surfAvg, ngReason}"""
    schema = _check_schema(schema)
    if not isinstance(body, dict):
        raise BaseDataError("요청 형식이 올바르지 않습니다.")
    wo_no = str(body.get("woNo") or "").strip()
    if not wo_no:
        raise BaseDataError("LOT(작업지시)를 골라 주세요.")
    insp_type = str(body.get("inspType") or "").strip()
    pts = [_num(body.get(k), f"표면경도 {i + 1}", *HRC_RANGE, 1) for i, k in enumerate(("surf1", "surf2", "surf3"))]
    given = [p for p in pts if p is not None]
    if not given:
        raise BaseDataError("표면경도를 한 점 이상 넣어 주세요.")
    core = _num(body.get("core"), "심부경도", *HRC_RANGE, 1)
    ecd = _num(body.get("ecd"), "유효경화깊이", *ECD_RANGE, 2)
    if ecd is not None and ecd <= 0:
        raise BaseDataError("유효경화깊이: 0보다 커야 합니다.")
    avg = round(sum(given) / len(given), 1)
    pts = [p if p is not None else avg for p in pts]
    memo = str(body.get("memo") or "").strip()
    inspector = str(body.get("inspectorId") or "").strip() or None
    insp_dt = _parse_dt(body.get("inspDt"))

    from sqlalchemy.exc import IntegrityError
    for attempt in range(3):
        try:
            H, W, P, U = _tables(schema)
            with _engine(schema).begin() as c:
                now = c.execute(text("SELECT NOW()")).scalar()
                when = (insp_dt or now).replace(second=0, microsecond=0)
                if when > now + _dt.timedelta(minutes=1):
                    raise BaseDataError("측정 시각이 지금보다 뒤입니다.")
                if insp_type not in _insp_types(c, schema):
                    raise BaseDataError("검사 종류를 목록에서 골라 주세요.")
                wo = c.execute(text(f"""
                    SELECT w.wo_no, w.lot_no, w.prod_cd, w.equip_cd, w.start_dt,
                           p.treat_type, p.surf_hrc_min, p.surf_hrc_max, p.core_hrc_min, p.core_hrc_max,
                           p.ecd_min_mm, p.ecd_max_mm, p.surf_spec_txt, p.core_spec_txt, p.ecd_spec_txt
                    FROM {W} w LEFT JOIN {P} p ON p.prod_cd = w.prod_cd
                    WHERE w.wo_no = :w
                """), {"w": wo_no}).mappings().first()
                if wo is None:
                    raise BaseDataError(f"없는 작업지시입니다: {wo_no}")
                lot_given = str(body.get("lotNo") or "").strip()
                if lot_given and lot_given != wo["lot_no"]:
                    raise BaseDataError("LOT 번호가 작업지시와 맞지 않습니다.")
                if wo["start_dt"] is None:
                    raise BaseDataError("아직 시작하지 않은 LOT 입니다.")
                if when < wo["start_dt"].replace(second=0, microsecond=0):
                    raise BaseDataError(f"측정 시각이 작업 시작({wo['start_dt']:%Y-%m-%d %H:%M})보다 앞입니다.")
                if wo["surf_hrc_min"] is None:
                    raise BaseDataError(f"제품({wo['prod_cd']})의 경도 기준이 제품 표({P})에 없습니다.")
                if inspector and not c.execute(text(f"SELECT 1 FROM {U} WHERE user_id = :u"), {"u": inspector}).first():
                    raise BaseDataError(f"없는 검사자입니다: {inspector}")
                judge, why = hardness_judge(_spec_out(wo), avg, core, ecd)
                reason = memo or ("; ".join(why) if why else "")
                reason = reason[:100] or None
                insp_no = _next_insp_no(c, schema, when)
                c.execute(text(f"""
                    INSERT INTO {H}
                      (insp_no, wo_no, lot_no, prod_cd, equip_cd, insp_type, insp_dt,
                       surf_hrc_1, surf_hrc_2, surf_hrc_3, surf_hrc_avg, core_hrc, ecd_mm, judge, ng_reason, inspector_id)
                    VALUES (:no, :wo, :lot, :prod, :eq, :typ, :dt, :s1, :s2, :s3, :avg, :core, :ecd, :judge, :why, :insp)
                """), {"no": insp_no, "wo": wo["wo_no"], "lot": wo["lot_no"], "prod": wo["prod_cd"],
                       "eq": wo["equip_cd"] or HARD_FAC[schema], "typ": insp_type, "dt": when,
                       "s1": pts[0], "s2": pts[1], "s3": pts[2], "avg": avg, "core": core, "ecd": ecd,
                       "judge": judge, "why": reason, "insp": inspector})
            break
        except IntegrityError as e:
            # 같은 순간 다른 곳(예시 데이터 생성기)이 같은 번호를 쓴 경우만 다시 — 그 밖의 제약 오류는 그대로
            if attempt == 2 or "1062" not in str(getattr(e, "orig", e)):
                raise
    print(f"[BASE_DATA] HARDNESS {schema} {insp_no} wo={wo_no} avg={avg} judge={judge} user={_user(user)}")
    return {"inspNo": insp_no, "woNo": wo_no, "lotNo": wo["lot_no"], "judge": judge, "surfAvg": avg,
            "surfPoints": pts, "ngReason": reason, "inspDt": _out(when)}


def db_error_message(e):
    """DB 오류 → 화면용 짧은 문구(접속 정보는 담지 않는다)"""
    orig = getattr(e, "orig", None)
    args = getattr(orig, "args", None)
    if args and len(args) >= 2:
        return f"DB 오류({args[0]}): {args[1]}"
    return f"DB 오류: {type(e).__name__}"


# ─────────────────────────── 컬럼 관리 (2026-12-03 사용자 요청) ───────────────────────────
# 예: 메시벨트로 패턴에 "소입 6존 온도" 컬럼을 늘릴 때. 세 예시 스키마의 일반 표(TABLE)만, 보기(VIEW)는 안 됨.
# 형식은 정해진 목록에서만 고른다 — 사용자가 SQL 조각을 넣을 수 없다.
_COL_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
COLUMN_TYPES = {
    "INT": "INT", "BIGINT": "BIGINT", "DOUBLE": "DOUBLE",
    "DECIMAL": "DECIMAL({p},{s})", "VARCHAR": "VARCHAR({n})", "CHAR": "CHAR({n})",
    "TEXT": "TEXT", "DATE": "DATE", "DATETIME": "DATETIME",
}


def _col_type_sql(spec):
    t = str((spec or {}).get("type") or "").upper()
    if t not in COLUMN_TYPES:
        raise BaseDataError("형식을 목록에서 골라 주세요.")
    if t == "DECIMAL":
        p, s = int(spec.get("precision") or 10), int(spec.get("scale") or 2)
        if not (1 <= p <= 30 and 0 <= s <= min(p, 10)):
            raise BaseDataError("DECIMAL 자릿수가 올바르지 않습니다(전체 1~30, 소수 0~10).")
        return COLUMN_TYPES[t].format(p=p, s=s)
    if t in ("VARCHAR", "CHAR"):
        n = int(spec.get("length") or (100 if t == "VARCHAR" else 1))
        if not (1 <= n <= (2000 if t == "VARCHAR" else 50)):
            raise BaseDataError("길이가 올바르지 않습니다(VARCHAR 1~2000, CHAR 1~50).")
        return COLUMN_TYPES[t].format(n=n)
    return COLUMN_TYPES[t]


def _require_base_table(schema, table):
    _require_table(schema, table)
    if _table_type(schema, table) != "TABLE":
        raise BaseDataError("보기(VIEW)는 컬럼을 바꿀 수 없습니다.")


def add_column(schema, table, spec, user=None):
    """spec: {name, type, length?, precision?, scale?, nullable(bool, 기본 true), default?, comment, after?}"""
    schema = _check_schema(schema)
    _require_base_table(schema, table)
    cols, cmap = _cols_map(schema, table)
    name = str((spec or {}).get("name") or "").strip().lower()
    if not _COL_NAME.match(name):
        raise BaseDataError("컬럼 이름은 영문 소문자로 시작하고 영문 소문자·숫자·밑줄만 쓸 수 있습니다(최대 64자).")
    if name in cmap:
        raise BaseDataError(f"이미 있는 컬럼입니다: {name}")
    type_sql = _col_type_sql(spec)
    comment = str(spec.get("comment") or "").strip()[:200]
    if not comment:
        raise BaseDataError("설명(코멘트)을 넣어 주세요 — 화면과 챗봇 연동에서 이 이름으로 보입니다.")
    nullable = spec.get("nullable", True) not in (False, "N", "n", 0, "0")
    params = {"cmt": comment}
    default_sql = ""
    dv = spec.get("default")
    if dv not in (None, ""):
        default_sql = " DEFAULT :dflt"
        params["dflt"] = str(dv)
    if not nullable and not default_sql and cols and list_rows(schema, table, 1, 1)["total"] > 0:
        raise BaseDataError("이미 행이 있는 표에 '필수' 컬럼을 넣으려면 기본값을 함께 넣어 주세요.")
    after = str(spec.get("after") or "").strip()
    after_sql = ""
    if after:
        if after not in cmap:
            raise BaseDataError(f"'뒤에 넣을 컬럼'이 없습니다: {after}")
        after_sql = f" AFTER {_q(after)}"
    sql = (f"ALTER TABLE {_q(schema)}.{_q(table)} ADD COLUMN {_q(name)} {type_sql} "
           f"{'NULL' if nullable else 'NOT NULL'}{default_sql} COMMENT :cmt{after_sql}")
    with _engine(schema).begin() as c:
        c.execute(text(sql), params)
    _meta_cache.pop((schema, table), None)
    print(f"[BASE_DATA] ADD COLUMN {schema}.{table}.{name} {type_sql} null={nullable} user={_user(user)}")
    return {"column": name, "type": type_sql}


def comment_column(schema, table, column, comment, user=None):
    """설명(코멘트)만 바꾼다 — 형식·값은 그대로 (MODIFY 에 지금 정의를 그대로 다시 쓴다)"""
    schema = _check_schema(schema)
    _require_base_table(schema, table)
    _cols, cmap = _cols_map(schema, table)
    col = cmap.get(str(column or ""))
    if col is None:
        raise BaseDataError(f"없는 컬럼입니다: {column}")
    comment = str(comment or "").strip()[:200]
    if not comment:
        raise BaseDataError("설명을 넣어 주세요.")
    with _engine(schema).connect() as c:
        row = c.execute(text("""
            SELECT COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA FROM information_schema.columns
            WHERE TABLE_SCHEMA = :s AND TABLE_NAME = :t AND COLUMN_NAME = :c
        """), {"s": schema, "t": table, "c": col["name"]}).mappings().first()
    if row is None:
        raise BaseDataError("컬럼 정보를 읽지 못했습니다.")
    if "GENERATED" in str(row["EXTRA"] or "").upper():
        raise BaseDataError("계산 컬럼은 설명을 바꿀 수 없습니다.")
    parts = [str(row["COLUMN_TYPE"]), "NULL" if row["IS_NULLABLE"] == "YES" else "NOT NULL"]
    params = {"cmt": comment}
    d = row["COLUMN_DEFAULT"]
    if d is not None:
        ds = str(d)
        # MariaDB 10.2+ 는 기본값을 식 그대로 돌려준다 ('abc', 0, current_timestamp(), NULL)
        if ds.upper() == "NULL":
            pass
        elif re.match(r"^(current_timestamp(\(\d*\))?|curdate\(\)|now\(\))$", ds, re.I):
            parts.append(f"DEFAULT {ds}")
        else:
            params["dflt"] = ds[1:-1].replace("''", "'") if len(ds) >= 2 and ds[0] == ds[-1] == "'" else ds
            parts.append("DEFAULT :dflt")
    extra = str(row["EXTRA"] or "")
    if "auto_increment" in extra.lower():
        parts.append("AUTO_INCREMENT")
    m = re.search(r"on update (current_timestamp(\(\d*\))?)", extra, re.I)
    if m:
        parts.append(f"ON UPDATE {m.group(1)}")
    sql = f"ALTER TABLE {_q(schema)}.{_q(table)} MODIFY COLUMN {_q(col['name'])} {' '.join(parts)} COMMENT :cmt"
    with _engine(schema).begin() as c:
        c.execute(text(sql), params)
    _meta_cache.pop((schema, table), None)
    print(f"[BASE_DATA] COMMENT COLUMN {schema}.{table}.{col['name']} user={_user(user)}")
    return {"column": col["name"]}


def drop_column(schema, table, column, user=None):
    """컬럼 삭제 — 기본키·자동번호 컬럼은 안 된다. 그 컬럼의 값이 모두 지워진다"""
    schema = _check_schema(schema)
    _require_base_table(schema, table)
    cols, cmap = _cols_map(schema, table)
    col = cmap.get(str(column or ""))
    if col is None:
        raise BaseDataError(f"없는 컬럼입니다: {column}")
    if col["pk"] or col["autoInc"]:
        raise BaseDataError("기본키·자동번호 컬럼은 지울 수 없습니다.")
    if len(cols) <= 2:
        raise BaseDataError("컬럼이 너무 적어 지울 수 없습니다.")
    with _engine(schema).begin() as c:
        c.execute(text(f"ALTER TABLE {_q(schema)}.{_q(table)} DROP COLUMN {_q(col['name'])}"))
    _meta_cache.pop((schema, table), None)
    print(f"[BASE_DATA] DROP COLUMN {schema}.{table}.{col['name']} user={_user(user)}")
    return {"column": col["name"]}
