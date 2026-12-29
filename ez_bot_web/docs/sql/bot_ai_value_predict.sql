-- =====================================================================
-- 값 예측(경도) — 파트 4 단계 5a DB 변경 스크립트 (2026-12-29)
-- ⚠️ 운영 DB 는 사람이 직접 적용합니다. 컬럼·행 추가만 하고 기존 컬럼·키·값은 바꾸지 않습니다.
--    여러 번 실행해도 됩니다(IF NOT EXISTS / INSERT IGNORE).
--
-- 그대로 쓰는 것(변경 없음)
--   · bot_ai_model.pred_kind = 'VALUE', target_id = '설비코드:제품코드'
--   · 값 예측 설정(맞힐 값)은 bot_ai_model.params_json 의 "value": {"measure": "SURF"|"CORE"|"ECD"}
--   · 여유선(경도 단위)은 bot_ai_model_threshold.th_value (기존 칸)
--   · 학습 결과는 bot_ai_model_version 의 input_json / usage_json / valid_json / eval_note (기존 칸)
--   · 모델 지표는 bot_ai_model_feature.feature_code = '요약방법:온도칸' (예 B_MEAN:TEMP_VAL_001), 작업 시간은 B_DUR
-- =====================================================================

-- [1] 지표 정의의 추천 여부 — 등록 화면에서 "추천" 표시와 [추천 지표 고르기]에 씁니다.
ALTER TABLE ez_bot_mes.bot_ai_feature_master
  ADD COLUMN IF NOT EXISTS recommend_yn CHAR(1) NOT NULL DEFAULT 'N' COMMENT '추천 지표 여부(Y/N)' AFTER collected_yn;

-- [2] 배치 요약 지표(값 예측 전용, source_type = 'BATCH', 집계 구간 = 배치 시작~종료)
--     온도 칸(bot_prc_temp_comment 의 "이름 현재값/설정값")마다 아래 방법을 조합해 고릅니다.
INSERT IGNORE INTO ez_bot_mes.bot_ai_feature_master
  (feature_code, feature_name, description, collected_yn, recommend_yn, source_type, agg_method, agg_window, decay_half_life_hr, sort_no)
VALUES
  ('B_MEAN',  '평균',             '배치 시간 동안 현재값 평균',                          'Y', 'Y', 'BATCH', 'MEAN',  'BATCH', NULL, 101),
  ('B_MAX',   '최댓값',           '배치 시간 동안 현재값 최댓값',                        'Y', 'N', 'BATCH', 'MAX',   'BATCH', NULL, 102),
  ('B_MIN',   '최솟값',           '배치 시간 동안 현재값 최솟값',                        'Y', 'N', 'BATCH', 'MIN',   'BATCH', NULL, 103),
  ('B_STD',   '변동폭',           '배치 시간 동안 현재값 표준편차',                      'Y', 'N', 'BATCH', 'STD',   'BATCH', NULL, 104),
  ('B_DEV',   '평균 편차',        '현재값 − 설정값의 평균(설정값 칸이 있을 때)',         'Y', 'Y', 'BATCH', 'DEV',   'BATCH', NULL, 105),
  ('B_REACH', '설정값 도달 시간', '작업 시작부터 현재값이 설정값 근처에 든 때까지(분)',  'Y', 'N', 'BATCH', 'REACH', 'BATCH', NULL, 106),
  ('B_DUR',   '작업 시간',        '작업 시작~종료(분)',                                  'Y', 'Y', 'BATCH', 'DUR',   'BATCH', NULL, 107);

-- 확인
-- SELECT feature_code, feature_name, recommend_yn, source_type FROM ez_bot_mes.bot_ai_feature_master ORDER BY sort_no;

-- 되돌리기(필요할 때만)
-- DELETE FROM ez_bot_mes.bot_ai_feature_master WHERE source_type = 'BATCH';
-- ALTER TABLE ez_bot_mes.bot_ai_feature_master DROP COLUMN recommend_yn;


-- =====================================================================
-- 5b 운영 예측 결과 (2026-12-29 파트 4 단계 5b)
--   · 배치가 끝나면(감지 판정 루프, 10분마다) 운영 버전으로 그 배치의 경도를 예측해 한 줄 저장합니다.
--   · INSERT 전용 — 같은 모델·같은 배치는 한 번만(UNIQUE). 저장 뒤 고치지 않습니다.
--   · 실제 경도는 이 표에 쓰지 않습니다. 화면은 bot_prc_spc(최종 검사)를 work_code 로 연결해 읽기만 합니다.
--   · 알림은 기존 감지 알림 표(bot_det_alert)에 배치마다 한 건 — 이 표의 alert_id 로 잇습니다.
-- =====================================================================
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_value_result (
  result_id       BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id        BIGINT       NOT NULL,
  version_id      BIGINT       NULL     COMMENT '예측에 쓴 운영 버전',
  target_id       VARCHAR(110) NOT NULL COMMENT '설비코드:제품코드',
  work_code       VARCHAR(50)  NOT NULL COMMENT '배치 키(bot_prc_work.work_code)',
  lot_no          VARCHAR(100) NULL,
  work_end        DATETIME     NULL     COMMENT '배치 종료 시각',
  measure_code    VARCHAR(10)  NOT NULL COMMENT 'SURF / CORE / ECD',
  pred_at         DATETIME     NOT NULL COMMENT '예측 시각',
  pred_value      DOUBLE       NULL     COMMENT '예측값(예측 못 하면 NULL)',
  spec_lo         DOUBLE       NULL     COMMENT '예측 때 규격 하한',
  spec_hi         DOUBLE       NULL     COMMENT '예측 때 규격 상한',
  level_code      VARCHAR(10)  NOT NULL COMMENT 'NORMAL / OBSERVE(주의) / CAUTION(경고) / WARNING(심각) / NODATA',
  status_code     VARCHAR(20)  NOT NULL COMMENT 'OK / OUT_OF_RANGE(학습 범위 밖) / INPUT_MISMATCH(입력 항목 불일치) / NODATA(기록 부족)',
  mismatch_yn     CHAR(1)      NOT NULL DEFAULT 'N' COMMENT '입력 항목 불일치',
  out_of_range_yn CHAR(1)      NOT NULL DEFAULT 'N' COMMENT '학습 범위 밖',
  detail_text     VARCHAR(500) NULL,
  alert_id        BIGINT       NULL     COMMENT '이 배치로 연 알림(bot_det_alert)',
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_ai_value_result (model_id, work_code),
  KEY ix_ai_value_result_time (model_id, work_end),
  KEY ix_ai_value_result_alert (alert_id)
) COMMENT='값 예측 운영 결과(INSERT 전용)';

-- 확인
-- SELECT * FROM ez_bot_mes.bot_ai_value_result ORDER BY result_id DESC LIMIT 20;

-- 되돌리기(필요할 때만)
-- DROP TABLE ez_bot_mes.bot_ai_value_result;
