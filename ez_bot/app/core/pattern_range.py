"""
기준 범위 항목 (2026-12-07) — ez_bot_mes.bot_mst_pattern_range (DDL: ez_bot_web/docs/sql/bot_mst_pattern_range.sql)

설비·항목마다 현재값 칸(bot_prc_temp.temp_val_NNN)과 패턴의 절대 하한·상한 칸(bot_mst_pattern.ptrn_val_NNN)을 짝짓는다.
짝은 칸 이름(코멘트)으로 찾는다.
  온도 칸 코멘트   "X 현재값"                (bot_prc_temp_comment)
  패턴 칸 코멘트   "X … 하한" / "X … 상한"   (bot_mst_pattern_comment, 예: "소입1존 온도 하한", "CP 상한")
  X 가 여러 개 맞으면 가장 긴 X (예: "소입1존" 과 "소입" 이 있으면 "소입1존").
구분: 이름에 CP → CP, 속도 또는 단위 Hz·rpm·mm/min → SPEED, 그 밖 → TEMP.

실행 (ez_bot 폴더에서, 미리 보기가 기본)
  ..\\venv\\Scripts\\python -X utf8 -m app.core.pattern_range            # 설비마다 짝 결과만 출력
  ..\\venv\\Scripts\\python -X utf8 -m app.core.pattern_range --apply    # bot_mst_pattern_range 에 저장
  (tools/sample_mes/build_sample_mes.py pattern-range 도 같은 함수를 부른다)
"""
import re

SCHEMA = "ez_bot_mes"
RANGE_CATEGORIES = ("TEMP", "CP", "SPEED")
_COL_PTRN = re.compile(r"^ptrn_val_\d{3}$")
_COL_TEMP = re.compile(r"^temp_val_\d{3}$")
_CUR = re.compile(r"\s*현재값\s*$")
_BOUND = re.compile(r"\s*(하한|상한)\s*$")


def _query(sql, params=None):
    from app.core.db_query import execute_query
    return execute_query(sql, params or {})


def category_of(name, unit=""):
    n, u = str(name or ""), str(unit or "").lower()
    if "CP" in n.upper():
        return "CP"
    if "속도" in n or "mm/min" in u or u.strip().lower() in ("hz", "rpm"):
        return "SPEED"
    return "TEMP"


def match_ranges(ptrn_comments, temp_comments):
    """칸 이름으로 짝 찾기 (순수 함수).
       → (rows [{item, category, temp_col, lo_col, hi_col, unit, lo_label, hi_label, sort_order}],
          unmatched [하한·상한 코멘트 중 짝이 없는 'ptrn_val_NNN 이름'])"""
    items = {}
    for t in sorted(temp_comments or [], key=lambda r: str(r.get("col_name"))):
        col, nm = str(t.get("col_name") or ""), str(t.get("col_comment") or "").strip()
        if not _COL_TEMP.match(col) or not _CUR.search(nm):
            continue
        x = _CUR.sub("", nm).strip()
        if x and x not in items:
            items[x] = {"temp_col": col, "unit": t.get("col_unit") or ""}
    names = sorted(items, key=len, reverse=True)
    found, unmatched = {}, []
    for p in sorted(ptrn_comments or [], key=lambda r: str(r.get("col_name"))):
        col, nm = str(p.get("col_name") or ""), str(p.get("col_comment") or "").strip()
        if not _COL_PTRN.match(col) or str(p.get("use_yn") or "Y").upper() == "N":
            continue
        m = _BOUND.search(nm)
        if not m:
            continue
        head = _BOUND.sub("", nm).strip()
        x = next((n for n in names if head == n or head.startswith(n + " ")), None)
        if not x:
            unmatched.append(f"{col} {nm}")
            continue
        r = found.setdefault(x, {"item": x, "temp_col": items[x]["temp_col"], "lo_col": None, "hi_col": None,
                                 "lo_label": None, "hi_label": None, "unit": p.get("col_unit") or items[x]["unit"]})
        side = "lo" if m.group(1) == "하한" else "hi"
        if r[f"{side}_col"]:
            unmatched.append(f"{col} {nm} (이미 {r[f'{side}_col']})")
            continue
        r[f"{side}_col"], r[f"{side}_label"] = col, nm
    rows = sorted(found.values(), key=lambda r: r["temp_col"])
    for i, r in enumerate(rows, 1):
        r["category"] = category_of(r["item"], r["unit"])
        r["sort_order"] = i
    return rows, unmatched


def comments(fac_code, query=None):
    q = query or _query
    p = {"f": str(fac_code)}
    pc = q(f"SELECT col_name, col_comment, col_unit, use_yn FROM {SCHEMA}.bot_mst_pattern_comment WHERE fac_code = :f", p)
    tc = q(f"SELECT col_name, col_comment, col_unit FROM {SCHEMA}.bot_prc_temp_comment WHERE fac_code = :f AND use_yn = 'Y'", p)
    return pc, tc


def derive(fac_code, query=None, extra_ptrn_comments=None):
    """DB 코멘트로 짝 찾기. extra_ptrn_comments: 아직 DB 에 없는 패턴 코멘트(미리 보기용, 같은 칸이면 이것이 이긴다)"""
    pc, tc = comments(fac_code, query=query)
    if extra_ptrn_comments:
        by = {str(r.get("col_name")): r for r in pc}
        by.update({str(r["col_name"]): r for r in extra_ptrn_comments})
        pc = list(by.values())
    return match_ranges(pc, tc)


def facilities(query=None):
    rows = (query or _query)(f"SELECT DISTINCT fac_code FROM {SCHEMA}.bot_prc_temp_comment WHERE use_yn = 'Y' ORDER BY fac_code")
    return [r["fac_code"] for r in rows]


def save(fac_code, rows, who="pattern_range"):
    """짝을 표에 넣는다 — 같은 (설비, 항목)이면 칸·구분만 고치고 use_yn(사용 여부)은 그대로 둔다"""
    from sqlalchemy import text
    from app.core.db_query import engine
    with engine.begin() as c:
        for r in rows:
            c.execute(text(
                f"INSERT INTO {SCHEMA}.bot_mst_pattern_range (fac_code, item, category, temp_col, lo_col, hi_col, "
                " sort_order, use_yn, updated_by) VALUES (:f, :item, :cat, :t, :lo, :hi, :o, 'Y', :w) "
                "ON DUPLICATE KEY UPDATE category = VALUES(category), temp_col = VALUES(temp_col), lo_col = VALUES(lo_col), "
                " hi_col = VALUES(hi_col), sort_order = VALUES(sort_order), updated_by = VALUES(updated_by)"),
                {"f": str(fac_code), "item": r["item"], "cat": r["category"], "t": r["temp_col"], "lo": r["lo_col"],
                 "hi": r["hi_col"], "o": r.get("sort_order"), "w": who})
    return len(rows)


def describe(fac_code, rows, unmatched):
    out = [f"{fac_code}: 항목 {len(rows)}개"]
    for r in rows:
        out.append(f"  {r['category']:<5} {r['item']:<8} 현재값 {r['temp_col']}  하한 {r['lo_col'] or '-'} "
                   f"({r['lo_label'] or '-'})  상한 {r['hi_col'] or '-'} ({r['hi_label'] or '-'})  {r['unit']}")
    for u in unmatched:
        out.append(f"  짝 없음: {u}")
    return "\n".join(out)


def seed(fac_codes=None, apply=False, extra_by_fac=None, who="pattern_range"):
    """설비마다 짝 찾기 → 출력, apply 면 저장. → {fac: rows}"""
    res = {}
    for fac in fac_codes or facilities():
        rows, unmatched = derive(fac, extra_ptrn_comments=(extra_by_fac or {}).get(fac))
        print(describe(fac, rows, unmatched), flush=True)
        if apply and rows:
            print(f"  → bot_mst_pattern_range {save(fac, rows, who)}행 저장", flush=True)
        res[fac] = rows
    if not apply:
        print("(미리 보기 — 저장하려면 --apply)", flush=True)
    return res


if __name__ == "__main__":
    import argparse
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--fac", action="append", help="설비코드 (여러 번 가능, 없으면 전체)")
    a = ap.parse_args()
    seed(a.fac, a.apply)
