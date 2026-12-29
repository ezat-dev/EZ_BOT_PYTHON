-- =====================================================================
-- 부스팅 통합 개선 (claude-code-prompt-boosting-unified.md) — DB 변경 스크립트
-- ⚠️ 운영 DB 는 사람이 직접 적용합니다. 컬럼 추가만 하고 기존 컬럼·키·값은 바꾸지 않습니다.
-- =====================================================================

-- [2단계 A] 예측 종류 — EVENT(문제 발생 예측) / VALUE(값 예측, 준비 중)
--   기본값 EVENT 이므로 기존 모든 모델은 문제 발생 예측이 됩니다(기존 행 UPDATE 불필요).
--   신규 등록 때만 고르고 저장 뒤에는 바꿀 수 없습니다(서버 검증).
ALTER TABLE ez_bot_mes.bot_ai_model
  ADD COLUMN IF NOT EXISTS pred_kind VARCHAR(20) NOT NULL DEFAULT 'EVENT'
      COMMENT '예측 종류: EVENT(문제 발생 예측) / VALUE(값 예측)' AFTER algo_type;

-- 확인
-- SELECT pred_kind, COUNT(*) FROM ez_bot_mes.bot_ai_model GROUP BY pred_kind;

-- 되돌리기(필요할 때만)
-- ALTER TABLE ez_bot_mes.bot_ai_model DROP COLUMN pred_kind;

-- [4단계 C] 학습 결과 — 버전에 입력 항목 목록·지표 사용 현황·평가 메모 추가
--   input_json : 학습 때 입력 항목 이름 목록(순서 포함) + 지표별 최솟값/최댓값 + 행 수. 운영 예측은 이 순서로 입력을 만든다.
--   usage_json : 지표 사용 현황(사용/미사용, 중요도, 값 범위, 값이 바뀐 시간, 같이 움직이는 지표, 구간별 문제 발생 비율, 미사용 이유 후보)
--   eval_note  : 평가 메모. 평가 불가(status = 'NO_EVAL') 버전은 그 사유
--   예전 버전은 세 컬럼이 NULL → 화면에 "이 버전에는 사용 현황이 없습니다. 재학습하면 표시됩니다"
--   bot_ai_model.status 에 'INPUT_MISMATCH'(입력 항목 불일치) 값이 추가로 쓰입니다(컬럼 변경 없음, VARCHAR(20)).
ALTER TABLE ez_bot_mes.bot_ai_model_version
  ADD COLUMN IF NOT EXISTS input_json LONGTEXT NULL COMMENT '입력 항목 목록(순서)·지표별 최솟값/최댓값(JSON)',
  ADD COLUMN IF NOT EXISTS usage_json LONGTEXT NULL COMMENT '지표 사용 현황(JSON)',
  ADD COLUMN IF NOT EXISTS eval_note  VARCHAR(500) NULL COMMENT '평가 메모 / 평가 불가 사유';

-- 확인
-- SELECT version_id, model_id, version_no, status, eval_note, input_json IS NOT NULL has_input FROM ez_bot_mes.bot_ai_model_version;

-- 되돌리기(필요할 때만)
-- ALTER TABLE ez_bot_mes.bot_ai_model_version DROP COLUMN input_json, DROP COLUMN usage_json, DROP COLUMN eval_note;

-- [후속 2] 시험 결과 표 — 검증 구간의 시간별 예측값(고장 확률 %)과 정답(0/1)
--   화면이 이 값으로 알림 기준 후보마다 주당 알림·오경보·잡은/놓친 문제 기록을 계산합니다(학습 데이터를 다시 읽지 않음).
ALTER TABLE ez_bot_mes.bot_ai_model_version
  ADD COLUMN IF NOT EXISTS valid_json LONGTEXT NULL COMMENT '검증 구간 시간별 예측값·정답(JSON) — 시험 결과 표';

-- 되돌리기(필요할 때만)
-- ALTER TABLE ez_bot_mes.bot_ai_model_version DROP COLUMN valid_json;
