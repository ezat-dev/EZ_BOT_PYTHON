"""
scada_status.py
=================
"설비상태조회" 전용 — ez_scada(내부 개발 SCADA)의 실시간 태그값을 가져와서
지금 알람이 켜져있는지 / 존별 온도가 몇 도인지에 답한다.

✅ 2026-11-28 — "ez_scada 가 같은 서버에 항상 있다"는 가정을 없앴다.
   설비마다 실시간 출처를 bot_adm_fac_source(REALTIME)에서 고른다:
     - SCADA_DB 출처(bot_adm_source): 그 출처의 서버·스키마(db_schema)로 태그 정의를 읽고, api_base_url 로 실시간 값을 poll
       계정은 .env 의 {cred_env_key}_USERNAME / _PASSWORD (같은 서버 출처는 챗봇 DB 연결 + 스키마 이름)
     - BIGDATA_API(수집기): app/core/bigdata_status.py 가 답한다
     - NONE / 행 없음: "연결된 실시간 데이터 없음" 안내
   표에 행이 없고 옛 bot_adm_scada_source 에만 있으면 예전 방식(.env 의 DB URL, 스키마 ez_scada)으로 동작한다.
"""

import os
import re
import requests
from sqlalchemy import create_engine, text

DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SCADA_POLL_TIMEOUT = 3  # 초 — 스카다 서버가 응답 안 하면 오래 안 기다리게

# ✅ 설비별로 만든 SCADA용 SQLAlchemy engine을 재사용하기 위한 캐시
#    (매 질문마다 새로 연결 안 만들게)
_scada_engine_cache = {}


def execute_query(sql, params=None):
    """ez_bot_mes(192.168.1.19) 쪽 조회 — 매핑/접속정보 테이블 등"""
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params or {}).mappings().all()
        return [dict(r) for r in rows]


# =============================================
# ✅ 설비(fac_code)의 SCADA 접속정보 조회 — poll URL은 DB에서, 실제 DB 접속정보는
#    .env의 환경변수명(db_env_key)을 통해서만 가져옴(계정/비번을 DB에 저장 안 함)
# =============================================
KIND_SCADA = "SCADA_DB"
KIND_BIGDATA = "BIGDATA_API"
LEGACY_SCHEMA = "ez_scada"          # 옛 설정(bot_adm_scada_source)의 스키마 — 새 출처는 db_schema 를 쓴다
_IDENT = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def get_scada_source(fac_code: str):
    """설비의 실시간(설비상태조회) 출처 → dict 또는 None(연결 없음)
       {kind, src_db, poll_base_url, schema, same_server, db_host, db_port, db_name, db_type, cred_env_key}"""
    try:
        rows = execute_query("""
            SELECT fs.src_db, s.source_kind, s.is_same_server, s.db_host, s.db_port, s.db_name, s.db_schema,
                   s.db_type, s.cred_env_key, s.api_base_url, s.use_yn, s.db_username, s.db_password
            FROM ez_bot_mes.bot_adm_fac_source fs
            LEFT JOIN ez_bot_mes.bot_adm_source s ON s.src_db = fs.src_db
            WHERE fs.fac_code = :fac_code AND fs.func_code = 'REALTIME' AND fs.use_yn = 'Y'
        """, {"fac_code": fac_code})
    except Exception as e:                       # 새 표가 아직 없는 DB
        print(f"[scada_status] bot_adm_fac_source 조회 실패 — 옛 설정으로: {type(e).__name__}")
        rows = None
    if rows:
        r = rows[0]
        if r["src_db"] == "NONE" or not r.get("source_kind") or r.get("use_yn") != "Y":
            return None
        same = r.get("is_same_server") == "Y"
        return {
            "kind": r["source_kind"], "src_db": r["src_db"], "poll_base_url": r.get("api_base_url"),
            "schema": r.get("db_schema") or (r["src_db"] if same else r.get("db_name")),
            "same_server": same, "db_host": r.get("db_host"), "db_port": r.get("db_port"),
            "db_name": r.get("db_name"), "db_type": r.get("db_type"), "cred_env_key": r.get("cred_env_key"),
            "db_username": r.get("db_username"), "db_password": r.get("db_password"),   # 암호문 — source_secret 이 푼다
        }
    rows = execute_query("""
        SELECT poll_base_url, db_env_key
        FROM ez_bot_mes.bot_adm_scada_source
        WHERE fac_code = :fac_code AND use_yn = 'Y'
    """, {"fac_code": fac_code})
    if not rows:
        return None
    return dict(rows[0], kind=KIND_SCADA, src_db=None, schema=LEGACY_SCHEMA, legacy=True)


def is_scada_kind(source) -> bool:
    """SCADA 방식(폴더·태그 정의·poll API) 출처인지 — 종류가 없는 옛 설정도 SCADA"""
    return bool(source) and (source.get("kind") or KIND_SCADA) == KIND_SCADA


def _schema(fac_code: str) -> str:
    """이 설비의 SCADA 스키마 이름 — 출처의 db_schema (옛 설정·조회 실패면 ez_scada)"""
    try:
        s = (get_scada_source(fac_code) or {}).get("schema") or LEGACY_SCHEMA
    except Exception:
        s = LEGACY_SCHEMA
    if not _IDENT.match(s):
        raise ValueError(f"스키마 이름이 올바르지 않습니다: {s}")
    return s


def _tbl(fac_code: str, table: str) -> str:
    return f"{_schema(fac_code)}.{table}"


def _source_db_url(source):
    """출처의 DB 접속 URL — 계정은 화면에서 저장한 암호문(db_username/db_password), 없으면 .env({cred_env_key}_USERNAME/_PASSWORD).
       MariaDB/MySQL 만 지원 (2026-12-22 source_secret)"""
    from urllib.parse import quote_plus
    if source.get("legacy"):
        return os.getenv(source.get("db_env_key") or "")
    db_type = str(source.get("db_type") or "").upper()
    if db_type and not db_type.startswith("MARIADB"):
        print(f"[scada_status] 출처 {source.get('src_db')} 의 DB 종류({db_type})는 설비상태조회에서 아직 지원하지 않습니다.")
        return None
    from app.core.source_secret import credentials
    user, pw = credentials(source)
    if not user:
        print(f"[scada_status] 출처 {source.get('src_db')} 의 계정이 없습니다(시스템 설정 › 연동 출처에서 입력).")
        return None
    return (f"mysql+pymysql://{quote_plus(user)}:{quote_plus(pw or '')}@{source.get('db_host')}:"
            f"{source.get('db_port') or 3306}/{source.get('db_name') or source.get('schema')}?charset=utf8mb4")


def get_scada_engine(fac_code: str):
    """설비별 SCADA DB 커넥션 — 출처마다 한 번 만들어 재사용. 같은 서버 출처는 챗봇 DB 연결을 쓴다."""
    source = get_scada_source(fac_code)
    if not source:
        print(f"[scada_status] '{fac_code}' 설비의 실시간 출처가 없습니다(시스템설정 › 설비 실시간 출처).")
        return None
    if not is_scada_kind(source):
        return None
    if source.get("same_server"):
        return engine
    key = source.get("src_db") or f"legacy:{source.get('db_env_key')}"
    if key in _scada_engine_cache:
        return _scada_engine_cache[key]
    db_url = _source_db_url(source)
    if not db_url:
        return None
    eng = create_engine(db_url, pool_pre_ping=True)
    _scada_engine_cache[key] = eng
    return eng


def execute_scada_query(fac_code: str, sql, params=None):
    """설비에 매핑된 SCADA 서버 쪽 조회 — 알람정의(tb_alarm_tag) 등.
       ⚠️ 반드시 이 함수를 써야 함 — execute_query()는 ez_bot_mes(192.168.1.19)만 봄."""
    eng = get_scada_engine(fac_code)
    if eng is None:
        return []
    with eng.connect() as conn:
        rows = conn.execute(text(sql), params or {}).mappings().all()
        return [dict(r) for r in rows]


# =============================================
# [TEST_PLC] ✅ DB 테스트 모드 — PLC 연결 전에 "값 읽기/쓰기"를 DB 테이블로 확인하기 위한 모드
#   · bot_adm_scada_source.poll_base_url 이 "db://" 로 시작하는 설비만 이 모드로 동작 (예: db://tb_test_plc)
#     → 스카다 API(requests)를 부르지 않고, 아래 tb_test_plc_* 테이블에서 읽고 쓴다.
#   · 그 외 설비(poll_base_url 이 http://… 인 설비)는 기존 동작 그대로.
#   · 태그 정의: tb_test_plc_folders / tb_test_plc_folders_tags,  값: tb_test_plc_tag_value
#   · 설비에 매핑된 폴더 id 는 bot_adm_scada_mapping 에 그대로 등록 (12번 SQL 참고)
#   · 알람/온도 조회(get_active_alarms, get_zone_temp …)도 fetch_scada_folder_values 를 거치므로
#     같은 테이블 값을 보게 된다.
# =============================================
TEST_SOURCE_PREFIX = "db://"
# 테스트 표 이름 — 스키마는 설비 출처의 db_schema 를 앞에 붙인다(_tbl)
_T_FOLDERS = "tb_test_plc_folders"
_T_TAGS = "tb_test_plc_folders_tags"
_T_VALUE = "tb_test_plc_tag_value"
_warned_no_comment = False

# 조회 모달(확대)에 엑셀 입출력 테스트 목록을 어떻게 보여줄지 — 모달 목록에만 적용 (자유 입력 조회/쓰기는 영향 없음)
#   "commented" = 코멘트 있는 것만 보여줌 (샘플 확인용, 기본)
#   "first"     = 코멘트 있는 것을 위에, 없는 것은 그 아래에
#   "all"       = 전부 (주소 순서)
TEST_LIST_MODE = "commented"

# 조회 모달의 탭 순서 — True 면 엑셀 입출력 탭(입력, 출력)을 맨 앞에, 그 뒤에 기존 폴더(D 등)를 보여줌.
# (각 묶음 안에서는 입력→출력 순 / 기존 폴더는 매핑된 원래 순서 그대로)
TEST_FOLDERS_FIRST = True


def is_test_source(source) -> bool:
    return bool(source) and str(source.get("poll_base_url") or "").startswith(TEST_SOURCE_PREFIX)


def execute_scada_write(fac_code: str, sql, params=None):
    """설비에 매핑된 SCADA DB 쪽 쓰기(INSERT/UPDATE) — 테스트 모드의 값 쓰기 전용.
       ⚠️ SCADA DB 계정(db_env_key)에 tb_test_plc_tag_value 쓰기 권한이 있어야 함."""
    eng = get_scada_engine(fac_code)
    if eng is None:
        raise RuntimeError("SCADA DB 접속정보를 찾을 수 없습니다")
    with eng.begin() as conn:
        conn.execute(text(sql), params or {})


def _to_number(v):
    """DECIMAL/문자 → int 또는 float (JSON으로 바로 내려가게). 못 바꾸면 None"""
    if v is None or isinstance(v, bool):
        return None if v is None else int(v)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


def _test_folder_ids(fac_code: str, folder_ids) -> set:
    """매핑된 폴더 중 tb_test_plc_folders 에 있는 것(= 엑셀 입출력 테스트 폴더).
       값은 mock/HTTP 로 받더라도, 이 폴더들의 "태그 목록(주소·코멘트)"은 tb_test_plc_* 에서 읽는다.
       테이블이 없는 서버(기존 설비)면 빈 집합 → 기존 동작 그대로."""
    ids = list(folder_ids or [])
    if not ids:
        return set()
    ph = ", ".join(f":p{i}" for i in range(len(ids)))
    try:
        rows = execute_scada_query(fac_code, f"SELECT id FROM {_tbl(fac_code, _T_FOLDERS)} WHERE id IN ({ph})",
                                   {f"p{i}": v for i, v in enumerate(ids)})
    except Exception:
        return set()
    return {r["id"] for r in rows}


def _test_folders_for(fac_code: str, folder_ids) -> set:
    """이 설비에서 "테스트 태그 테이블을 쓸" 폴더 집합 — db:// 모드면 전부, 아니면 tb_test_plc_folders 에 있는 것만"""
    if is_test_source(get_scada_source(fac_code)):
        return set(folder_ids or [])
    return _test_folder_ids(fac_code, folder_ids)


def _tag_defs(fac_code: str, folder_id: int, test: bool, ordered: bool = False) -> list:
    """폴더 하나의 태그 정의. 테스트 모드면 tb_test_plc_*(주소의 16진수 순서), 아니면 기존 {스키마}.folders_tags"""
    if test:
        sql = f"""
            SELECT name, address, comment, type
            FROM {_tbl(fac_code, _T_TAGS)}
            WHERE folder_id = :fid AND enabled = 1
            ORDER BY addr_no, name
        """
        return execute_scada_query(fac_code, sql, {"fid": folder_id})

    base = """
            SELECT name, address, {c}
            FROM """ + _tbl(fac_code, "folders_tags") + """
            WHERE folder_id = :fid AND enabled = 1
        """
    tail = "            ORDER BY name\n        " if ordered else ""
    try:
        return execute_scada_query(fac_code, base.format(c="comment") + tail, {"fid": folder_id})
    except Exception as e:
        # 서버에 따라 folders_tags 에 comment 컬럼이 없는 경우가 있음(신규 MES 구조) →
        # 500 오류 대신 코멘트 없이 조회. (그 설비에서 코멘트를 쓰려면 folders_tags 에 comment 컬럼이 필요)
        global _warned_no_comment
        if "1054" not in str(e) or "comment" not in str(e):
            raise
        if not _warned_no_comment:
            print(f"[scada_status] '{fac_code}' 설비의 folders_tags 에 comment 컬럼이 없어 코멘트 없이 조회합니다.")
            _warned_no_comment = True
        return execute_scada_query(fac_code, base.format(c="NULL AS comment") + tail, {"fid": folder_id})


def _test_folder_values(fac_code: str, folder_id: int) -> dict:
    """테스트 모드의 fetch_scada_folder_values — {태그명: 값} (값이 아직 없는 태그는 None)"""
    rows = execute_scada_query(fac_code, f"""
        SELECT t.name, v.value
        FROM {_tbl(fac_code, _T_TAGS)} t
        LEFT JOIN {_tbl(fac_code, _T_VALUE)} v ON v.tag_id = t.id
        WHERE t.folder_id = :fid AND t.enabled = 1
    """, {"fid": folder_id})
    return {r["name"]: _to_number(r["value"]) for r in rows}


def _test_write(fac_code: str, tag_name: str, value) -> dict:
    """테스트 모드의 write_tag_value — tb_test_plc_tag_value 에 값을 씀 (PLC에는 쓰지 않음)"""
    folders = get_scada_mapping(fac_code)["monitor_folder"]
    if not folders:
        return {"success": False, "message": "이 설비는 SCADA 폴더 매핑이 설정되지 않았습니다."}
    try:
        v = float(value)
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError
    except (TypeError, ValueError):
        return {"success": False, "message": "적용할 값이 올바른 숫자가 아닙니다."}

    ph = ", ".join(f":f{i}" for i in range(len(folders)))
    params = {f"f{i}": fid for i, fid in enumerate(folders)}
    params["n"] = tag_name
    rows = execute_scada_query(fac_code, f"""
        SELECT id, name, address, type
        FROM {_tbl(fac_code, _T_TAGS)}
        WHERE folder_id IN ({ph}) AND name = :n AND enabled = 1
    """, params)
    if not rows:
        return {"success": False, "message": f"'{tag_name}' 태그를 찾을 수 없습니다."}
    if len(rows) > 1:
        return {"success": False, "message": f"'{tag_name}' 이름의 태그가 여러 폴더에 있어요. 폴더를 지정해주세요."}

    t = rows[0]
    if str(t.get("type") or "").upper() == "BIT" and v not in (0, 1):
        return {"success": False, "message": f"비트 주소({t.get('address') or t['name']})라서 0 또는 1만 적용할 수 있어요."}
    num = int(v) if v.is_integer() else v
    try:
        execute_scada_write(fac_code, f"""
            INSERT INTO {_tbl(fac_code, _T_VALUE)} (tag_id, value) VALUES (:tid, :v)
            ON DUPLICATE KEY UPDATE value = VALUES(value)
        """, {"tid": t["id"], "v": num})
    except Exception as e:
        print(f"[scada_status] '{fac_code}' 태그 '{tag_name}' 테스트 모드 값 쓰기 실패: {e}")
        return {"success": False, "message": "값 쓰기 중 오류가 발생했습니다."}
    return {"success": True}


# =============================================
# ✅ 설비(fac_code)에 매핑된 ez_scada 폴더 조회
# =============================================
def get_scada_mapping(fac_code: str) -> dict:
    """{'monitor_folder': [6, 7, 8], 'alarm_folder': [54]} 형태로 반환"""
    rows = execute_query("""
        SELECT source_type, folder_id
        FROM ez_bot_mes.bot_adm_scada_mapping
        WHERE fac_code = :fac_code AND use_yn = 'Y'
    """, {"fac_code": fac_code})

    result = {"monitor_folder": [], "alarm_folder": []}
    for r in rows:
        result.setdefault(r["source_type"], []).append(r["folder_id"])
    return result


# =============================================
# ✅ ez_scada 실시간 태그값 poll — folder_id 하나에 대해 {태그명: 값} 딕셔너리로 반환
#    poll URL은 설비별 접속정보(bot_adm_scada_source)에서 가져옴
# =============================================
def fetch_scada_folder_values(fac_code: str, folder_id: int) -> dict:
    source = get_scada_source(fac_code)
    if not source:
        return {}
    if is_test_source(source):          # [TEST_PLC] DB 테스트 모드 — API 대신 DB 테이블 값
        return _test_folder_values(fac_code, folder_id)
    try:
        res = requests.get(
            f"{source['poll_base_url']}/api/foldertag/values",
            params={"folderId": folder_id},
            timeout=SCADA_POLL_TIMEOUT
        )
        res.raise_for_status()
        data = res.json()
        return {t["name"]: t["value"] for t in data.get("tags", [])}
    except Exception as e:
        print(f"[scada_status] '{fac_code}' 폴더 {folder_id} 실시간값 조회 실패: {e}")
        return {}


# =============================================
# ✅ 알람 상태 — 설비에 매핑된 alarm_folder의 알람정의(tb_alarm_tag)와,
#    monitor_folder 중 "_lamp" 접미사로 이름이 일치하는 램프 태그의 실시간값을 매칭해서
#    지금 켜져있는(값!=0) 알람만 추림.
# =============================================
def get_active_alarms(fac_code: str) -> list:
    mapping = get_scada_mapping(fac_code)
    if not mapping["alarm_folder"] or not mapping["monitor_folder"]:
        return []

    # ① 알람 정의(태그명 → 메시지) 조회
    placeholders = ", ".join([f":af{i}" for i in range(len(mapping["alarm_folder"]))])
    af_params = {f"af{i}": v for i, v in enumerate(mapping["alarm_folder"])}
    alarm_defs = execute_scada_query(fac_code, f"""
        SELECT tag_name, alarm_msg
        FROM {_tbl(fac_code, "tb_alarm_tag")}
        WHERE folder_id IN ({placeholders}) AND enabled = 1
    """, af_params)
    if not alarm_defs:
        return []

    # ② 램프 태그 실시간값 — 알람 정의가 들어있는 모든 monitor_folder에서 값을 모아옴
    lamp_values = {}
    for folder_id in mapping["monitor_folder"]:
        lamp_values.update(fetch_scada_folder_values(fac_code, folder_id))

    # ③ 매칭 — PLC 구조에 따라 두 가지 방식이 있어서 둘 다 지원함:
    #    (a) 알람 주소 자체가 곧 상태비트 (동우당진 등 — tag_name과 값 태그명이 동일)
    #    (b) 알람명과 "별도 램프 태그"가 있고 이름이 "태그명_lamp"로 붙는 경우 (dreamsteel 등)
    #    → 먼저 (a)로 시도해보고, 없으면 (b)로 폴백
    active = []
    for d in alarm_defs:
        val = lamp_values.get(d["tag_name"])
        if val is None:
            val = lamp_values.get(f"{d['tag_name']}_lamp")
        if val is not None and val != 0:
            active.append({"alarm_msg": d["alarm_msg"], "tag_name": d["tag_name"]})
    return active


# =============================================
# ✅ 존별 온도 — monitor_folder(온도화면) 태그 중 tic_z{N}_pv/sv/mv 패턴을 찾아서
#    실시간값을 반환. kind: 'pv'(현재값, 기본) / 'sv'(설정값) / 'mv'(출력값)
# =============================================
_TEMP_KIND_LABEL = {"pv": "현재온도", "sv": "설정온도", "mv": "출력값(MV)"}

def get_zone_temp(fac_code: str, zone_num: int, kind: str = "pv"):
    mapping = get_scada_mapping(fac_code)
    if not mapping["monitor_folder"]:
        return None

    tag_name = f"tic_z{zone_num}_{kind}"
    for folder_id in mapping["monitor_folder"]:
        values = fetch_scada_folder_values(fac_code, folder_id)
        if tag_name in values:
            return {"zone": zone_num, "kind": kind, "label": _TEMP_KIND_LABEL.get(kind, kind), "value": values[tag_name]}
    return None


def get_all_zone_temps(fac_code: str, kind: str = "pv") -> list:
    """존 번호를 콕 집지 않은 질문("지금 온도 어때?")용 — 존재하는 존 전체를 훑어서 반환"""
    mapping = get_scada_mapping(fac_code)
    results = []
    for folder_id in mapping["monitor_folder"]:
        values = fetch_scada_folder_values(fac_code, folder_id)
        for name, val in values.items():
            m = re.match(rf"tic_z(\d+)_{kind}$", name)
            if m:
                results.append({"zone": int(m.group(1)), "kind": kind,
                                 "label": _TEMP_KIND_LABEL.get(kind, kind), "value": val})
    return sorted(results, key=lambda r: r["zone"])


# =============================================
# ✅ 질문 해석 — "1존 온도 몇도야?", "지금 알람 몇개 켜져있어?" 같은 자연어를
#    존 번호/온도종류/알람질문 여부로 파싱
# =============================================
def extract_zone_number(question: str):
    m = re.search(r'(\d+)\s*(?:존|zone|z)\b', question, re.IGNORECASE)
    return int(m.group(1)) if m else None


def extract_temp_kind(question: str) -> str:
    if "설정" in question or "sv" in question.lower():
        return "sv"
    if "출력" in question or "mv" in question.lower():
        return "mv"
    return "pv"  # 기본은 현재값


def is_alarm_status_question(question: str) -> bool:
    return any(k in question for k in ["알람", "이상"]) and any(
        k in question for k in ["몇", "있어", "켜져", "발생", "상태", "어때"]
    )


def is_temp_status_question(question: str) -> bool:
    return "온도" in question or "존" in question


# =============================================
# ✅ 최상위 진입점 — "설비상태조회" 칩에서 들어온 질문에 답함
# =============================================
def answer_equipment_status(fac_code: str, question: str) -> str:
    source = get_scada_source(fac_code)
    if not source:
        return ("이 설비는 실시간 상태 데이터(SCADA·수집기)가 연결되어 있지 않습니다. "
                "관리자에게 시스템설정 › 설비 실시간 출처 설정을 요청해주세요.")
    if source.get("kind") == KIND_BIGDATA:
        from app.core.bigdata_status import answer_bigdata_status
        return answer_bigdata_status(fac_code, question)
    if not is_scada_kind(source):
        return "이 설비의 실시간 출처 종류를 설비상태조회에서 지원하지 않습니다. 관리자에게 문의해주세요."

    mapping = get_scada_mapping(fac_code)
    if not mapping["monitor_folder"] and not mapping["alarm_folder"]:
        return "이 설비는 아직 설비상태조회(폴더 매핑)가 설정되지 않았습니다. 관리자에게 문의해주세요."

    wants_alarm = is_alarm_status_question(question)
    wants_temp = is_temp_status_question(question)

    # 둘 다 아니면(막연한 질문) 둘 다 요약해서 보여줌
    if not wants_alarm and not wants_temp:
        wants_alarm = wants_temp = True

    parts = []

    if wants_alarm:
        active = get_active_alarms(fac_code)
        if active:
            lines = "\n".join(f"- {a['alarm_msg']}" for a in active)
            parts.append(f"현재 발생중인 알람 {len(active)}건:\n{lines}")
        else:
            parts.append("현재 발생중인 알람이 없습니다.")

    if wants_temp:
        zone = extract_zone_number(question)
        kind = extract_temp_kind(question)
        if zone is not None:
            t = get_zone_temp(fac_code, zone, kind)
            if t:
                parts.append(f"{zone}존 {t['label']}: {t['value']}")
            else:
                parts.append(f"{zone}존의 온도 태그를 찾을 수 없습니다.")
        else:
            temps = get_all_zone_temps(fac_code, kind)
            if temps:
                lines = "\n".join(f"- {t['zone']}존: {t['value']}" for t in temps)
                parts.append(f"존별 {_TEMP_KIND_LABEL.get(kind, kind)}:\n{lines}")
            else:
                parts.append("온도 태그를 찾을 수 없습니다.")

    return "\n\n".join(parts)


# =============================================
# ✅ "폴더별 구분 + 태그목록(주소/코멘트/조회된값/적용할값)" 확대 모달용
# =============================================
def can_write_scada(user_id: str) -> bool:
    """SCADA 값 쓰기(적용) 권한 확인 — 메인관리자(등급코드 3)이거나
       resource_key 'chat.scada_write' 권한이 있으면 True"""
    from app.core.permissions import is_main_admin, has_permission
    if is_main_admin(user_id):
        return True
    return has_permission(user_id, "chat.scada_write", "can_update")


def get_folder_tags_with_values(fac_code: str) -> list:
    """설비에 매핑된 monitor_folder들을 폴더별로 묶어서, 태그목록+현재값과 함께 반환.
       (확대 모달에서 폴더=탭, 태그=행으로 보여주기 위함)"""
    mapping = get_scada_mapping(fac_code)
    if not mapping["monitor_folder"]:
        return []

    test_folders = _test_folders_for(fac_code, mapping["monitor_folder"])      # [TEST_PLC]

    folder_ids = list(mapping["monitor_folder"])
    if TEST_FOLDERS_FIRST:                                  # [TEST_PLC] 엑셀 탭(입력→출력)을 앞으로, 기존 폴더는 그 뒤에 원래 순서대로
        folder_ids = sorted(f for f in folder_ids if f in test_folders) + [f for f in folder_ids if f not in test_folders]

    result = []
    for folder_id in folder_ids:
        test = folder_id in test_folders
        folders_table = _tbl(fac_code, _T_FOLDERS if test else "folders")
        folder_rows = execute_scada_query(
            fac_code, f"SELECT name FROM {folders_table} WHERE id = :fid", {"fid": folder_id}
        )
        folder_name = folder_rows[0]["name"] if folder_rows else f"폴더 {folder_id}"

        tag_defs = _tag_defs(fac_code, folder_id, test, ordered=True)
        if test and TEST_LIST_MODE == "commented":                      # [TEST_PLC] 코멘트 있는 것만
            tag_defs = [t for t in tag_defs if str(t.get("comment") or "").strip()]
        elif test and TEST_LIST_MODE == "first":                        # [TEST_PLC] 코멘트 있는 것을 위로(주소 순서는 유지)
            tag_defs = sorted(tag_defs, key=lambda t: 0 if str(t.get("comment") or "").strip() else 1)

        values = fetch_scada_folder_values(fac_code, folder_id)

        tags = [{
            "name":    t["name"],
            "address": t["address"],
            "comment": t.get("comment") or "",
            "value":   values.get(t["name"])
        } for t in tag_defs]

        result.append({"folder_id": folder_id, "folder_name": folder_name, "tags": tags})

    return result


def write_tag_value(fac_code: str, tag_name: str, value) -> dict:
    """태그값 쓰기 — 설비별 poll_base_url의 쓰기 API를 호출함"""
    source = get_scada_source(fac_code)
    if not source:
        return {"success": False, "message": "이 설비는 SCADA 연동이 설정되지 않았습니다."}
    if not is_scada_kind(source):
        return {"success": False, "message": "이 설비의 실시간 출처(수집기 등)는 읽기 전용이라 값을 쓸 수 없습니다."}
    if is_test_source(source):          # [TEST_PLC] DB 테스트 모드 — PLC 대신 DB 값 테이블에 씀
        return _test_write(fac_code, tag_name, value)
    try:
        res = requests.get(
            f"{source['poll_base_url']}/api/foldertag/write/by-name",
            params={"name": tag_name, "value": value},
            timeout=SCADA_POLL_TIMEOUT
        )
        res.raise_for_status()
        try:
            body = res.json()
        except ValueError:
            body = None
        # 서버가 200 으로 "거부"를 알려주는 경우(예: 비트에 5를 쓰려 함)도 성공으로 보이지 않게
        if isinstance(body, dict) and body.get("success") is False:
            return {"success": False, "message": body.get("message") or "값 쓰기가 거부되었습니다."}
        return {"success": True}
    except Exception as e:
        print(f"[scada_status] '{fac_code}' 태그 '{tag_name}' 쓰기 실패: {e}")
        return {"success": False, "message": "값 쓰기 중 오류가 발생했습니다."}


# =============================================
# ✅ 주소 표기 정리 — 엑셀/래더와 같은 표기로 맞춰서 비교 (X041→X41, x0a→X0A, M0100→M100)
#    X/Y/B/W는 16진수(첫 글자가 A~F면 앞에 0), 나머지는 10진수. 주소가 아니면 None.
# =============================================
_ADDR_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])(SM|SD|[XYMLBFVSTCDWRZ])(?=[0-9A-F]*[0-9])([0-9A-F]+)(?![A-Za-z0-9])", re.IGNORECASE)


def _canon_address(prefix: str, rest: str):
    prefix, rest = prefix.upper(), rest.upper()
    if prefix in ("X", "Y", "B", "W"):
        h = format(int(rest, 16), "X")
        return prefix + ("0" + h if h[0] in "ABCDEF" else h)
    return prefix + str(int(rest)) if rest.isdigit() else None


def _canon_text(addr: str):
    m = re.fullmatch(r"(SM|SD|[XYMLBFVSTCDWRZ])([0-9A-F]+)", (addr or "").strip(), re.IGNORECASE)
    return _canon_address(m.group(1), m.group(2)) if m else None


def _first_address(text_: str):
    for m in _ADDR_TOKEN.finditer(text_ or ""):
        a = _canon_address(m.group(1), m.group(2))
        if a:
            return a
    return None


def _squash(s_) -> str:
    return re.sub(r"\s+", " ", str(s_ or "")).strip()


def find_tags_by_query(fac_code: str, query: str) -> list:
    """자유 텍스트(주소 또는 코멘트 일부)로 태그를 찾아 "일치하는 모두"를 돌려줌.
       ① 주소/이름이 정확히 일치  ② 코멘트 전체가 질문 안에 들어있음(가장 긴 코멘트만)  ③ 낱말 부분 일치
       ⚠️ 같은 코멘트가 여러 주소에 있을 수 있어서(예: 입력 X47 / 출력 Y0C6) 하나만 돌려주면
          엉뚱한 주소에 값을 쓰게 될 수 있음 → 호출하는 쪽에서 2개 이상이면 되묻는다."""
    mapping = get_scada_mapping(fac_code)
    if not mapping["monitor_folder"]:
        return []

    test_folders = _test_folders_for(fac_code, mapping["monitor_folder"])      # [TEST_PLC]
    q = _squash(query)
    ql = q.lower()
    q_addr = _first_address(q)

    all_tags, exact, by_comment = [], [], []
    for folder_id in mapping["monitor_folder"]:
        for t in _tag_defs(fac_code, folder_id, folder_id in test_folders):
            item = {**t, "folder_id": folder_id}
            all_tags.append(item)
            addr = t.get("address") or ""
            if (addr and (addr.lower() == ql or (q_addr and _canon_text(addr) == q_addr))) or \
               (t.get("name") and t["name"].lower() == ql):
                exact.append(item)
            elif t.get("comment") and _squash(t["comment"]) in q:
                by_comment.append(item)

    tokens = [w.lower() for w in q.split() if len(w) >= 2]
    partial = [t for t in all_tags
               if t.get("comment") and tokens and all(w in _squash(t["comment"]).lower() for w in tokens)]

    if exact:
        return exact
    if by_comment:
        longest = max(len(_squash(t["comment"])) for t in by_comment)
        best = [t for t in by_comment if len(_squash(t["comment"])) == longest]
        # 질문 전체가 그 코멘트면 확정. 질문에 코멘트로 설명 안 되는 낱말이 남아 있으면(예: "입구문폐 유조"처럼
        # 순서를 바꿔 입력 → 더 짧은 코멘트 '유조'만 걸림) 엉뚱한 태그로 확정하지 않고 낱말이 전부 들어간 쪽을 우선
        leftover = _squash(q.replace(_squash(best[0]["comment"]), " "))
        if len(leftover) >= 2 and partial:
            return partial
        return best
    return partial


def find_tag_by_query(fac_code: str, query: str):
    """(호환용) 첫 번째 일치 태그 하나 — 새 코드는 find_tags_by_query 를 쓰세요"""
    found = find_tags_by_query(fac_code, query)
    return found[0] if found else None


# =============================================
# ✅ "예(주소/코멘트를 압니다)" 프롬프트 입력 — 조회/쓰기 자연어 처리
# =============================================
_WRITE_HINT_WORDS = ["써줘", "써주세요", "입력해줘", "입력해주세요", "설정해줘", "설정해주세요", "바꿔줘", "바꿔주세요"]

def is_tag_write_request(question: str) -> bool:
    return any(w in question for w in _WRITE_HINT_WORDS)


# 쓸 값 = "850으로 써줘"의 850. 주소(X41)·이름(1존) 안의 숫자는 앞에 영문/숫자가 붙어있거나 뒤에 명령어가 안 와서 제외됨
_VERBS = r"(?:써|쓰|입력|설정|바꿔|바꾸|변경|적용)"
_VALUE_PHRASE = re.compile(r"(?<![A-Za-z0-9.])[-+]?\d+(?:\.\d+)?\s*(?:으로|로|을|를)?(?=\s*" + _VERBS + ")")
_VALUE_BEFORE_VERB = re.compile(r"(?<![A-Za-z0-9.])([-+]?\d+(?:\.\d+)?)\s*(?:으로|로|을|를)?\s*" + _VERBS)
_NUMBER = re.compile(r"(?<![A-Za-z0-9.])([-+]?\d+(?:\.\d+)?)")


def extract_write_value(question: str):
    """"850으로 써줘", "값 1 써줘" 같은 문장에서 쓸 값(숫자)을 추출.
       명령어 바로 앞의 숫자를 우선하고, 없으면 마지막 숫자 (주소/이름 안의 숫자는 제외)"""
    m = _VALUE_BEFORE_VERB.search(question)
    if m:
        return float(m.group(1))
    nums = _NUMBER.findall(question)
    return float(nums[-1]) if nums else None


def extract_tag_query_text(question: str) -> str:
    """질문에서 값/명령어를 걷어내고, 태그를 찾는 데 쓸 순수 텍스트만 남김.
       ⚠️ 예전엔 숫자를 전부 지워서 "M300", "1존 SV"처럼 숫자가 든 주소/이름을 못 찾았음 →
          쓸 값("850으로")만 지우고 나머지 숫자는 남김."""
    q = question
    if is_tag_write_request(q):
        q = _VALUE_PHRASE.sub(" ", q, count=1)
    for w in _WRITE_HINT_WORDS + ["보여줘", "보여주세요", "몇이야", "몇이에요", "값", "얼마야", "얼마예요",
                                  "알려줘", "알려주세요"]:
        q = q.replace(w, " ")
    return _squash(q)


def answer_tag_query(fac_code: str, question: str, user_id: str) -> str:
    """"M300값 보여줘", "1존 SV 850으로 써줘" 같은, 주소/코멘트를 직접 언급한 질문에 답함"""
    tag_query = extract_tag_query_text(question)
    tags = find_tags_by_query(fac_code, tag_query) if tag_query else []

    if not tags:
        return f"'{tag_query or question}' 에 해당하는 태그를 찾을 수 없습니다. 정확한 주소나 명칭으로 다시 말씀해주시겠어요?"

    # 같은 이름/코멘트의 태그가 여러 개면 조회든 쓰기든 임의로 하나를 고르지 않고 되묻는다
    if len(tags) > 1:
        lines = [f"'{tag_query}' 와 일치하는 태그가 {len(tags)}개예요. 주소를 포함해서 다시 말씀해주세요:"]
        lines += [f"- {t.get('comment') or t['name']} ({t.get('address')})" for t in tags[:10]]
        if len(tags) > 10:
            lines.append(f"… 외 {len(tags) - 10}개")
        return "\n".join(lines)
    tag = tags[0]

    if is_tag_write_request(question):
        if not can_write_scada(user_id):
            return "값 쓰기(적용)는 권한이 있는 계정만 가능합니다. 관리자에게 문의해주세요."
        value = extract_write_value(question)
        if value is None:
            return f"'{tag['comment'] or tag['name']}' 에 쓸 값을 찾지 못했습니다. 숫자를 포함해서 다시 말씀해주세요."
        result = write_tag_value(fac_code, tag["name"], value)
        if result["success"]:
            return f"'{tag['comment'] or tag['name']}' ({tag['address']})에 {value}(을)를 적용했습니다."
        return result.get("message", "값 쓰기에 실패했습니다.")

    # 조회
    values = fetch_scada_folder_values(fac_code, tag["folder_id"])
    value = values.get(tag["name"])
    if value is None:
        return f"'{tag['comment'] or tag['name']}' ({tag['address']}) 현재값: 없음 (값이 아직 등록되지 않았거나 읽지 못했어요)"
    return f"'{tag['comment'] or tag['name']}' ({tag['address']}) 현재값: {value}"