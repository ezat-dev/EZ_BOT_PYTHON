"""
매시간 LOT 계획(plan_hour / chain_lots) 순수 함수 시험 — DB 에 쓰지 않는다.
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\test_hour_plan.py
  (pytest 가 있으면) ..\\venv\\Scripts\\python -X utf8 -m pytest tools\\sample_mes\\test_hour_plan.py -q
"""
import pathlib
import random
import sys
from datetime import datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
for p in (str(HERE.parent.parent), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_sample_mes as b  # noqa: E402

SEED = "20261202"
NOWS = [datetime(2026, 12, 7, h, m) for h in range(24) for m in (0, 5, 31, 59)]


def _simulate(schema, start, hours, minute=5):
    """매시 minute 분에 한 번 돈다고 보고 쌓는다. 진행 LOT 의 공정순회가 '지금-1분' 까지 있다고 본다.
    → (모든 시작, 실행별 [(now, 새 시작들)])"""
    all_starts, runs = [], []
    after = None
    for h in range(hours):
        now = start + timedelta(hours=h, minutes=minute)
        new = b.plan_hour(SEED, schema, now, after)
        runs.append((now, new))
        all_starts += new
        last_start = all_starts[-1] if all_starts else None
        after = max(t for t in (last_start, now - timedelta(minutes=1)) if t is not None)   # 공정순회 지금 직전까지
    return all_starts, runs


def test_count_and_times_not_future():
    for schema in b.SCHEMAS:
        for now in NOWS:
            for after in (None, now - timedelta(hours=1, minutes=1), now - timedelta(days=2)):
                starts = b.plan_hour(SEED, schema, now, after)
                assert 4 <= len(starts) <= 6, (schema, now, after, starts)
                assert all(t <= now - timedelta(minutes=15) for t in starts)       # 진행 LOT 는 15분 이상 지남
                assert all(t >= now - timedelta(hours=1, minutes=1) for t in starts)
                assert after is None or all(t > after for t in starts)
                assert all(t.second == 0 and t.microsecond == 0 for t in starts)
                assert starts == sorted(starts) and len(set(starts)) == len(starts)
                gaps = [(y - x).total_seconds() / 60 for x, y in zip(starts, starts[1:])]
                assert all(g >= 1 for g in gaps)


def test_deterministic_once_per_hour_and_after_activity():
    for schema in b.SCHEMAS:
        now = datetime(2026, 12, 7, 10, 5)
        a = b.plan_hour(SEED, schema, now, None)
        assert a == b.plan_hour(SEED, schema, now, None)
        assert b.plan_hour(SEED, schema, now, None, made_this_hour=True) == []      # 이번 시에 이미 만듦
        # 공정순회가 지금 직전까지 있으면 그보다 앞에는 끼우지 않는다 → 30분 뒤 다시 돌려도 창이 짧아 없음
        assert b.plan_hour(SEED, schema, now + timedelta(minutes=30), now - timedelta(minutes=1)) == []
        nxt = b.plan_hour(SEED, schema, now + timedelta(hours=1), now - timedelta(minutes=1))
        assert 4 <= len(nxt) <= 6 and nxt[0] > now - timedelta(minutes=1)


def test_short_window_shrinks_or_skips():
    now = datetime(2026, 12, 7, 12, 25)
    s = b.plan_hour(SEED, "ez_bot_batch", now, datetime(2026, 12, 7, 11, 46))    # 창 11:47~12:10 (23분)
    assert 1 <= len(s) <= 5 and s[0] >= datetime(2026, 12, 7, 11, 47) and s[-1] <= datetime(2026, 12, 7, 12, 10)
    assert b.plan_hour(SEED, "ez_bot_batch", datetime(2026, 12, 7, 12, 5), datetime(2026, 12, 7, 11, 46)) == []


def test_window_capped_after_downtime():
    now = datetime(2026, 12, 7, 15, 10)
    starts = b.plan_hour(SEED, "ez_bot_mesh", now, datetime(2026, 12, 6, 9, 0))   # 하루 넘게 멈춤
    assert 4 <= len(starts) <= 6
    assert starts[0] >= datetime(2026, 12, 7, 14, 10) and starts[-1] <= datetime(2026, 12, 7, 14, 55)


def test_chain_back_to_back_one_open():
    for schema in b.SCHEMAS:
        t0 = datetime(2026, 12, 7, 0, 0)
        starts, runs = _simulate(schema, t0, 30)
        now = t0 + timedelta(hours=29, minutes=5)
        assert all(4 <= len(new) <= 6 for _, new in runs[1:]), [len(n) for _, n in runs]
        lots = b.chain_lots(starts)
        assert [e for _, e in lots].count(None) == 1 and lots[-1][1] is None       # 진행 중 = 가장 최근 하나
        for (s1, e1), (s2, _) in zip(lots, lots[1:]):
            assert e1 == s2 and s1 < e1                                            # 앞 종료 = 다음 시작
        assert all(s <= now and (e is None or e <= now) for s, e in lots)          # 미래 없음
        # 각 실행의 새 LOT 는 직전 실행 시각 뒤에서만 시작 (닫힌 LOT 뒤에 검사가 남지 않음)
        for (prev_now, _), (_, new) in zip(runs, runs[1:]):
            assert all(t >= prev_now for t in new)


# 2026-12-08 경도 샘플을 기준 가운데로 바꾼 뒤(상한 쪽 상승 끔) 맞지 않게 된 시험 — 실행하지 않음
def _skip_test_surf_drift_band():
    rng = random.Random(1)
    for lo, hi in ((52, 58), (33, 39), (39, 44)):
        vals = [b.surf_for_progress(rng, lo, hi, p) for p in (0.1, 0.35, 0.5, 0.7, 0.9)]
        band = hi - (hi - lo) * 0.25
        assert sum(band <= v <= hi for v in vals[1:]) == 4
        assert vals[1] < vals[2] < vals[3] < vals[4]


def test_grid_lots_3h_4h():
    """2026-12-16: 칸 LOT — 배치 180분(하루 8개), 메시·연속 240분(하루 6개), 시작은 칸 + 2~18분, 같은 입력 = 같은 결과"""
    for lot_min, per_day in ((180, 8), (240, 6)):
        a = datetime(2026, 12, 9, 0, 0)
        st = b.grid_starts(SEED, "s", lot_min, a - timedelta(minutes=1), a + timedelta(days=2) - timedelta(minutes=1))
        assert len(st) == per_day * 2, len(st)
        assert st == b.grid_starts(SEED, "s", lot_min, a - timedelta(minutes=1), a + timedelta(days=2) - timedelta(minutes=1))
        for i, t in enumerate(st):
            off = (t - a).total_seconds() / 60 - (i * lot_min)
            assert 2 <= off <= 18, (i, off)
        lens = [(y - x).total_seconds() / 60 for x, y in zip(st, st[1:])]
        assert all(lot_min - 16 <= L <= lot_min + 16 for L in lens), lens
        # 이어서 부르면(매시간) 겹치지 않고 이어짐
        half = b.grid_starts(SEED, "s", lot_min, a - timedelta(minutes=1), a + timedelta(hours=13))
        rest = b.grid_starts(SEED, "s", lot_min, half[-1], a + timedelta(days=2) - timedelta(minutes=1))
        assert half + rest == st


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
