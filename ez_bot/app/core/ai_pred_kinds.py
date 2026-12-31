"""
ai_pred_kinds.py — 추론모델 "예측 종류"별 구현 (2026-12-28 사용자 요청: claude-code-prompt-boosting-unified.md 2단계 A)
  예측 종류 = 이 모델이 무엇을 맞히는지.
    EVENT  문제 발생 예측 — 앞으로 N시간(일) 안에 문제 기록(PLC 알람 등)이 날 확률. 지금 화면의 기능 그대로.
    VALUE  값 예측        — 경도 같은 수치(12-29 파트 4 단계 5a). 부스팅만. 학습 한 줄 = 배치.

  ✅ 공통 코드(ai_model_engine.run_on_rows, ai_model_store)는 종류 이름으로 KINDS 에서 구현을 골라 같은 약속(PredKind)만 부른다.
     종류별 차이(정답 만들기, 학습 가능 조건, 값의 의미, 알림 기준 칸, 시험 지표)는 이 파일 안에만 둔다.
  ⚠️ 알고리즘(격리/랜덤/부스팅)별 모델 만들기는 엔진의 make_model/_fit/_predict 그대로 쓴다(이번에 학습 동작은 바꾸지 않음).
     격리는 정답 없이 학습하므로 EVENT 안에서도 정답을 만들지 않는다 — 기존 동작 그대로.

  값 예측(후속) 설계 방침(요청서 5-4): 모델 단위 = 제품(품번 × 설비), 학습 한 줄 = 배치, 정답 = 측정 경도,
     최소 200배치 미만 "평가 불가", 판정 = 규격 상·하한 + 여유선, 학습 범위 밖 조건 표시. → ValueKind 에 채운다.
"""
from __future__ import annotations


class PredKind:
    """예측 종류의 약속 — 공통 코드는 이 메서드만 부른다"""
    code = ""
    name = ""
    available = False
    algos: tuple = ()          # 이 종류를 쓸 수 있는 알고리즘
    row_unit = "HOUR"          # 학습 한 줄의 단위 — HOUR(시간 행, 수집기) / BATCH(배치, MES 작업)

    def param_features(self, algo) -> bool:
        """12-31: 대상 칸 없이 파라미터별 지표(ai_param_features)로 대상 설비를 정하는지"""
        return False
    operable = True            # [운영 적용]을 지금 지원하는지
    hour_predict = True        # 정시 운영 예측·[다시 예측](시간 행)을 쓰는지 — 배치 단위 종류는 operate_tick 으로 따로 돈다

    def validate_ctx(self):
        """저장 검증에 필요한 재료(대상·지표 목록). 공통 검증만 쓰면 None"""
        return None

    def validate_model(self, body: dict, clean: dict, errors: dict, algo: str, ctx):
        """종류만의 저장 검증 → (정리된 값, 오류). 공통 검증을 그대로 쓰면 None"""
        return None

    async def check_trainable(self, body: dict, now=None):
        """종류만의 학습 가능 점검. 공통 점검(시간 행)을 쓰면 None"""
        return None

    async def operate_tick(self, now):
        """감지 판정 루프마다(10분) 하는 종류만의 운영 예측. 없으면 None(정시 시간 예측만)"""
        return None

    def oper_view(self, model: dict):
        """모델 편집 창의 운영 예측 조회. 공통(시간 결과)을 쓰면 None"""
        return None

    def latest(self, ids: list) -> dict:
        """목록 '최근 예측'에 덧붙일 종류만의 결과 {model_id: {...}}"""
        return {}

    def alert_messages(self, alert_ids: list) -> dict:
        """감지 알림 이력의 '내용' 중 이 종류 알림의 문구 {alert_id: 문구}"""
        return {}

    def supervised(self, algo: str) -> bool:
        """정답(label)을 만들어 학습하는지"""
        raise NotImplementedError

    def threshold_col(self, algo: str) -> str:
        """알림 기준을 담는 칸 — bot_ai_model_threshold 의 score_min('score') / prob_min('prob')"""
        raise NotImplementedError

    def digits(self, algo: str) -> int:
        """화면에 내보낼 값의 소수 자릿수"""
        raise NotImplementedError

    def make_labels(self, c: dict, rows: list, alarms: list) -> None:
        """시간 행에 정답(label) 채우기. c 에 정한 값(minAlarms 등)을 적어 둔다."""
        raise NotImplementedError

    def check_train(self, algo: str, y: list) -> None:
        """학습 기록의 정답이 학습할 수 있는 모양인지 — 아니면 EngineError"""
        raise NotImplementedError

    def fit(self, algo: str, params: dict, X: list, y: list):
        raise NotImplementedError

    def predict(self, algo: str, model, X: list) -> list:
        raise NotImplementedError

    def test_metrics(self, c: dict, model, test: list, vals: list, alert: list, y: list, yt: list) -> dict:
        """시험 구간 지표(종류별)"""
        raise NotImplementedError

    def test_warnings(self, c: dict, metrics: dict) -> list:
        raise NotImplementedError

    async def train_job(self, model: dict, now) -> tuple:
        """[학습] — 기록을 읽어 학습. → (결과|None, 평가 불가 사유|None, 시작, 끝). 버전 저장은 공통(ai_model_train)."""
        raise NotImplementedError

    def note(self, metrics: dict) -> str:
        """버전 목록의 평가 메모"""
        raise NotImplementedError

    def trainable(self, c: dict, usable: list) -> dict:
        """저장 전 학습 가능 여부 점검(3단계 B-3) — usable = 이 설정으로 학습에 쓸 수 있는 시간 행.
           → {verdict: OK | LACK_ROWS | LACK_EVENTS, rows, events, minRows, minEvents}. 읽기만 한다."""
        raise NotImplementedError


class EventKind(PredKind):
    """문제 발생 예측 — 기존 ai_model_engine.run_on_rows 의 동작을 그대로 옮긴 것(2단계: 동작 변경 없음)"""
    code = "EVENT"
    name = "문제 발생 예측"
    available = True
    algos = ("ISOLATION", "RANDOM", "BOOSTING")

    def supervised(self, algo):
        return algo != "ISOLATION"

    def param_features(self, algo):
        # 12-31 사용자 승인: 부스팅 문제 발생 예측만 먼저(격리·랜덤은 확인 뒤 옮김)
        return str(algo or "").upper() == "BOOSTING"

    async def train_job(self, model, now):
        from app.core import ai_model_train as tr
        return await tr.event_train_job(model, now)

    def note(self, metrics):
        from app.core import ai_model_train as tr
        return tr._note(metrics)

    def threshold_col(self, algo):
        return "score" if algo == "ISOLATION" else "prob"

    def digits(self, algo):
        return 4 if algo == "ISOLATION" else 2

    def make_labels(self, c, rows, alarms):
        from app.core import ai_model_engine as eng
        if not self.supervised(c["algo"]):
            return
        if c.get("horizonHours"):
            # 부스팅(12-28 사용자 결정 B): 예측 기간 안에 새 문제 기록이 시작되면 1, 미래를 모르는 끝부분은 뺌
            c["labelRule"] = "START"
            eng.add_start_labels(rows, alarms, c["horizonHours"], c.get("labelKnownUntil"))
            return
        c["minAlarmsAuto"] = c.get("minAlarms") is None
        if c["minAlarmsAuto"]:
            c["minAlarms"] = eng.auto_min_alarms(rows, alarms, c["labelHours"], c["trainFrom"], c["trainTo"])
        eng.add_labels(rows, alarms, c["labelHours"], c["minAlarms"])

    def check_train(self, algo, y):
        from app.core import ai_model_engine as eng
        if self.supervised(algo) and len(set(y)) < 2:
            what = "사건이 없습니다" if sum(y) == 0 else "모든 시간이 사건입니다"
            raise eng.EngineError(400, "no_data", f"학습 기간에 {what}. 랜덤·부스팅은 사건 있는 시간과 없는 시간이 모두 필요합니다 — "
                                                  "기간이나 사건 판정 구간(부스팅은 예측 기간)을 바꾸세요.")

    def fit(self, algo, params, X, y):
        from app.core import ai_model_engine as eng
        return eng._fit(algo, params, X, y)

    def predict(self, algo, model, X):
        from app.core import ai_model_engine as eng
        return eng._predict(algo, model, X)

    def test_metrics(self, c, model, test, vals, alert, y, yt):
        algo = c["algo"]
        m = {}
        if self.supervised(algo):
            pos = sum(yt)
            hit = sum(1 for a, l in zip(alert, yt) if a and l)
            rule = ({"labelRule": "START", "horizonDays": c["horizonHours"] // 24} if c.get("labelRule") == "START" else
                    {"labelHours": c["labelHours"], "minAlarms": c["minAlarms"], "minAlarmsAuto": c["minAlarmsAuto"]})
            m.update({**rule,
                      "trainEventRate": round(sum(y) / len(y) * 100, 1),
                      "testEventHours": pos, "hit": hit, "missed": pos - hit,
                      "recall": round(hit / pos * 100, 1) if pos else None,
                      "precision": round(hit / sum(alert) * 100, 1) if sum(alert) else None})
            if len(set(yt)) == 2:
                from sklearn.metrics import roc_auc_score
                m["auc"] = round(float(roc_auc_score(yt, vals)), 3)
            if algo == "BOOSTING":
                m["iterations"] = int(getattr(model, "n_iter_", 0) or 0)
        else:
            # 격리는 정답 없이 학습 — 참고로 알람 난 시간 중 알림이 걸린 비율만
            ah = [a for a, r in zip(alert, test) if r["alarmCount"] > 0]
            m["alarmHoursFlagged"] = sum(ah)
        return m

    def test_warnings(self, c, metrics):
        if self.supervised(c["algo"]) and metrics.get("testEventHours") == 0:
            return ["테스트 기간에 사건이 없어 적중·놓침을 계산할 수 없습니다."]
        return []

    def trainable(self, c, usable):
        """학습 기록 = 쓸 수 있는 시간 수, 문제 기록 = 서로 다른 알람 건수(이어진 알람 시간은 1건 — eng.count_events,
           학습 때 최소 사건 수를 셀 때도 같은 함수). 학습 기록을 먼저 본다. 격리는 정답이 없어 문제 기록을 보지 않는다."""
        from app.core import ai_model_engine as eng
        n = len(usable)
        sup = self.supervised(c["algo"])
        ev = eng.count_events(usable) if sup else None
        min_rows = c["minRows"]
        min_ev = c.get("minEvents") if sup else None
        if n < min_rows:
            verdict = "LACK_ROWS"
        elif sup and ev < min_ev:
            verdict = "LACK_EVENTS"
        else:
            verdict = "OK"
        return {"verdict": verdict, "rows": n, "events": ev, "minRows": min_rows, "minEvents": min_ev}


class ValueKind(PredKind):
    """값 예측(경도 등, 2026-12-29 파트 4 단계 5a) — 학습 한 줄 = 배치, 정답 = 최종 경도 검사, 모델 = 부스팅 회귀.
       데이터·학습은 ai_value_data / ai_value_train 에 있다(공통 코드에 종류 분기를 퍼뜨리지 않음).
       운영 예측(5b)은 ai_value_runner — 배치가 끝나면 예측(감지 판정 루프마다). 시험 결과 화면(5c)은 다음 단계."""
    code = "VALUE"
    name = "값 예측"
    available = True
    algos = ("BOOSTING",)
    row_unit = "BATCH"
    operable = True            # 5b — 운영 적용 가능
    hour_predict = False       # 정시 시간 예측·[다시 예측] 없음(배치 종료 때 예측)

    async def operate_tick(self, now):
        from app.core import ai_value_runner as vr
        return await vr.run_tick(now)

    def oper_view(self, model):
        from app.core import ai_value_runner as vr
        return vr.oper_view(model)

    def latest(self, ids):
        from app.core import ai_value_runner as vr
        return vr.latest(ids)

    def alert_messages(self, alert_ids):
        from app.core import ai_value_runner as vr
        return vr.alert_messages(alert_ids)

    def validate_ctx(self):
        from app.core import ai_model_store as st
        return st._value_ctx()

    def validate_model(self, body, clean, errors, algo, ctx):
        from app.core import ai_model_store as st
        return st._validate_value(body, clean, errors, algo, ctx or {})

    async def check_trainable(self, body, now=None):
        from app.core import ai_model_engine as eng
        return await eng._check_value(body, now)

    def _not_here(self, *_a, **_k):
        from app.core import ai_model_engine as eng
        raise eng.EngineError(400, "not_ready", "값 예측은 이 기능을 쓰지 않습니다.")

    def supervised(self, algo):
        return True

    async def train_job(self, model, now):
        from app.core import ai_value_train as vt
        return await vt.train_job(model, now)

    def note(self, metrics):
        from app.core import ai_value_train as vt
        return vt.note(metrics)

    def threshold_col(self, algo):
        return "margin"            # 여유선(경도 단위) — bot_ai_model_threshold.th_value

    def digits(self, algo):
        return 2

    def check_train(self, algo, y):
        return None

    def fit(self, algo, params, X, y):
        from app.core import ai_value_train as vt
        return vt.fit(params, X, y)

    def predict(self, algo, model, X):
        from app.core import ai_value_train as vt
        return vt.predict(model, X)

    def trainable(self, c, usable):
        n = len(usable)
        return {"verdict": "OK" if n >= c["minRows"] else "LACK_ROWS", "rows": n, "minRows": c["minRows"]}

    make_labels = test_metrics = test_warnings = _not_here


KINDS = {k.code: k for k in (EventKind(), ValueKind())}
DEFAULT_KIND = "EVENT"   # 예측 종류 컬럼이 생기기 전 모델·값이 비어 있는 모델 = 문제 발생 예측


def get(code) -> PredKind:
    """종류 이름 → 구현. 비어 있으면 문제 발생 예측. 모르는 이름은 None(검증에서 거른다)."""
    s = str(code or "").strip().upper() or DEFAULT_KIND
    return KINDS.get(s)


def spec() -> list:
    """화면 선택지 — [{code, name, available, algos}]"""
    return [{"code": k.code, "name": k.name, "available": k.available, "algos": list(k.algos)} for k in KINDS.values()]


__all__ = ["PredKind", "EventKind", "ValueKind", "KINDS", "DEFAULT_KIND", "get", "spec"]
