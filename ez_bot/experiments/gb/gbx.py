"""
gbx.py — 부스팅 오프라인 실험 공용 함수 (2026-12-21)
요청서: ez_bot/fererence/claude-code-prompt-gb-experiment.md

⚠️ 읽기 전용: DB 에는 SELECT 만 보낸다(select_df 가 SELECT 가 아니면 거부). 접속 정보는 ez_bot/.env 의 DATABASE_URL 을
   app.db.database 가 읽는다 — 이 폴더의 코드·파일·로그에 접속 정보를 쓰지 않는다.
⚠️ PLC·수집기·기존 알람 로직은 부르지 않는다(기존 규칙 상수와 순수 함수만 가져다 쓴다).

실행은 ez_bot 폴더에서:  ..\\venv\\Scripts\\python -X utf8 -m experiments.gb.<스크립트>
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
DATA, MODELS, RESULTS = HERE / "data", HERE / "models", HERE / "results"
FACS = ("BATCH-01", "CONT-01", "MESH-01")


def config() -> dict:
    with open(HERE / "gb_experiment_config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


_SELECT = re.compile(r"^\s*(SELECT|WITH)\b", re.I)


def select_df(sql: str, params: dict | None = None) -> pd.DataFrame:
    """읽기 전용 조회 — SELECT/WITH 로 시작하지 않으면 거부"""
    if not _SELECT.match(sql) or re.search(r"\b(INSERT|UPDATE|DELETE|REPLACE|ALTER|DROP|CREATE|TRUNCATE)\b", sql, re.I):
        raise ValueError("읽기 전용 실험 — SELECT 만 허용합니다.")
    from sqlalchemy import text
    from app.db.database import engine
    with engine.connect() as c:
        return pd.read_sql(text(sql), c, params=params or {})


def save(df: pd.DataFrame, name: str) -> Path:
    DATA.mkdir(exist_ok=True)
    p = DATA / f"{name}.parquet"
    df.to_parquet(p, index=False)
    return p


def load(name: str) -> pd.DataFrame:
    return pd.read_parquet(DATA / f"{name}.parquet")


def write_json(obj, path: Path):
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=_jsonable)


def read_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _jsonable(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (pd.Timestamp,)):
        return o.strftime("%Y-%m-%d %H:%M")
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def time_split(keys: pd.Series, ratios) -> pd.Series:
    """시간순 정렬된 키(시각·날짜)를 앞에서부터 학습/검증/테스트로 — 같은 키는 한 구간에만"""
    uniq = np.array(sorted(pd.unique(keys)))
    n = len(uniq)
    a = int(round(n * ratios[0]))
    b = int(round(n * (ratios[0] + ratios[1])))
    part = {k: ("train" if i < a else "valid" if i < b else "test") for i, k in enumerate(uniq)}
    return keys.map(part)


def versions() -> dict:
    import sklearn
    import pyarrow
    return {"python": sys.version.split()[0], "scikit-learn": sklearn.__version__, "pandas": pd.__version__,
            "numpy": np.__version__, "pyarrow": pyarrow.__version__}


def r(v, n=3):
    try:
        return None if v is None or (isinstance(v, float) and np.isnan(v)) else round(float(v), n)
    except (TypeError, ValueError):
        return None
