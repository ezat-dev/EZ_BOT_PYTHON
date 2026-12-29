-- =====================================================================
-- 감지 모델 운영 (규칙 / 추세 / 격리) — 10분 주기 판정과 결과 저장 (2026-12-23)
-- 요청서: ez_bot/fererence/추론모델/claude-code-prompt-detection-model.md
-- MariaDB 10.2 호환 (JSON 타입 없음 → TEXT). 개발/테스트 DB에서만 실행. 운영 반영은 이 파일로.
--
-- 기존 추론모델관리(bot_ai_model.sql) 표를 확장한다(같은 목적의 표를 새로 만들지 않음).
--   bot_ai_model            + det_yn(감지 모델 여부), plc_code(대상 PLC)  — algo_type 에 RULE / TREND 추가
--   bot_ai_model_threshold  + compare_op, th_value(관찰/주의/경고 기준 — 감지 모델은 이 두 칸을 쓴다)
--   bot_ai_model_version    + trained_rows, normal_period_ids, artifact_hash, params_text, features_text
--   bot_ai_model_audit      그대로 사용(정의·정상 구간·학습 변경 이력)
-- 새 표: bot_det_indicator, bot_det_rule_cond, bot_det_normal_period, bot_det_indicator_value,
--        bot_det_result, bot_det_run_log, bot_det_alert, bot_det_event
-- 되돌리기: 맨 아래 주석의 DROP / ALTER ... DROP COLUMN
-- =====================================================================

ALTER TABLE ez_bot_mes.bot_ai_model
  ADD COLUMN IF NOT EXISTS det_yn   CHAR(1)     NOT NULL DEFAULT 'N' COMMENT 'Y = 감지 모델(규칙/추세/격리, 10분 판정) / N = 예전 추론모델 테스트 정의',
  ADD COLUMN IF NOT EXISTS plc_code VARCHAR(50) NULL COMMENT '감지 모델 대상 PLC (bot_adm_plc.plc_code, 수집기 PLC)';
ALTER TABLE ez_bot_mes.bot_ai_model
  MODIFY COLUMN algo_type VARCHAR(20) NOT NULL COMMENT 'RULE(규칙) / TREND(추세) / ISOLATION(격리) / RANDOM(랜덤) / BOOSTING(부스팅)';

ALTER TABLE ez_bot_mes.bot_ai_model_threshold
  ADD COLUMN IF NOT EXISTS compare_op VARCHAR(2) NULL COMMENT '감지 모델: > >= < <= = != (결과값 비교)',
  ADD COLUMN IF NOT EXISTS th_value   DOUBLE     NULL COMMENT '감지 모델: 기준값';

-- 2026-12-24 추세 알림 기준은 단계마다 "도달 예상 N시간 이하"(compare_op '<=', th_value N) 하나뿐이다.
--   12-23 개발 DB에만 잠시 만든 범위 칸(compare_op2, th_value2)은 지운다. 운영 DB에는 만든 적 없음.
-- ALTER TABLE ez_bot_mes.bot_ai_model_threshold DROP COLUMN IF EXISTS compare_op2, DROP COLUMN IF EXISTS th_value2;

ALTER TABLE ez_bot_mes.bot_ai_model_version
  ADD COLUMN IF NOT EXISTS trained_rows      INT          NULL COMMENT '학습에 쓴 행 수',
  ADD COLUMN IF NOT EXISTS normal_period_ids VARCHAR(500) NULL COMMENT '학습에 쓴 정상 구간 id(콤마)',
  ADD COLUMN IF NOT EXISTS artifact_hash     CHAR(64)     NULL COMMENT '학습 산출물 파일 sha256 — 로드할 때 검증',
  ADD COLUMN IF NOT EXISTS params_text       TEXT         NULL COMMENT '학습 설정값(JSON 문자열)',
  ADD COLUMN IF NOT EXISTS features_text     TEXT         NULL COMMENT '쓴 지표·뺀 상수 지표·학습 점수 분포(JSON 문자열)';

-- 지표 정의 — 감지 모델마다. 정의를 바꾸면 예전 행은 del_yn='Y'(결과·지표 값 이력은 indicator_id 로 남는다)
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_indicator (
  indicator_id   BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id       BIGINT       NOT NULL,
  sort_no        INT          NOT NULL DEFAULT 0,
  label          VARCHAR(100) NULL COMMENT '화면 표시 이름(주소 코멘트)',
  source_type    VARCHAR(10)  NOT NULL COMMENT 'WORD / BIT / ALARM',
  address        VARCHAR(30)  NULL COMMENT '수집기 태그 주소 (ALARM 은 비우면 그 PLC 알람 전체)',
  ref_address    VARCHAR(30)  NULL COMMENT 'DEV_MEAN(편차)일 때 설정값 주소',
  agg_method     VARCHAR(20)  NOT NULL COMMENT 'WORD: MEAN/STD/SLOPE/MIN/MAX/LAST/DEV_MEAN · BIT: ON_RATIO/CHANGE_COUNT · ALARM: COUNT/SINCE_LAST',
  agg_window_min INT          NOT NULL COMMENT '집계 구간(분)',
  del_yn         CHAR(1)      NOT NULL DEFAULT 'N',
  created_at     DATETIME,
  KEY ix_det_ind_model (model_id, del_yn, sort_no)
) COMMENT='감지 모델 지표 정의';

-- 규칙 조건표 — 버전 관리(조건을 바꾸면 cond_ver + 1, 예전 버전은 남김). 결과값 = 성립 조건 수 / 전체 조건 수
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_rule_cond (
  model_id     BIGINT      NOT NULL,
  cond_ver     INT         NOT NULL,
  cond_no      INT         NOT NULL,
  indicator_id BIGINT      NOT NULL,
  compare_op   VARCHAR(2)  NOT NULL COMMENT '> >= < <= = !=',
  cond_value   DOUBLE      NOT NULL,
  created_by   VARCHAR(50), created_at DATETIME,
  PRIMARY KEY (model_id, cond_ver, cond_no)
) COMMENT='규칙 모델 조건표(버전)';

-- 정상 구간 — 격리가 "평소 모습"을 배울 기간(사람이 지정). 사용/제외
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_normal_period (
  period_id  BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id   BIGINT       NOT NULL,
  start_at   DATETIME     NOT NULL,
  end_at     DATETIME     NOT NULL,
  use_yn     CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT 'Y 사용 / N 제외',
  memo       VARCHAR(200) NULL,
  created_by VARCHAR(50), created_at DATETIME,
  updated_by VARCHAR(50), updated_at DATETIME,
  KEY ix_det_np_model (model_id, start_at)
) COMMENT='격리 모델 정상 구간';

-- 지표 요약값 (판정 입력 — 나중에 부스팅 입력으로 재사용). 원본 값은 옮기지 않는다
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_indicator_value (
  indicator_id BIGINT   NOT NULL,
  base_time    DATETIME NOT NULL,
  value        DOUBLE   NULL,
  sample_cnt   INT      NOT NULL DEFAULT 0 COMMENT '구간 내 원본 건수(워드=1분 묶음 수, 비트=변화+직전값, 알람=사건 수)',
  PRIMARY KEY (indicator_id, base_time),
  KEY ix_det_iv_time (base_time)
) COMMENT='감지 지표 요약값';

-- 판정 결과 — 10분마다 모델 × 대상 1행. INSERT 전용(같은 구간 재실행만 ON DUPLICATE KEY UPDATE)
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_result (
  result_id    BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id     BIGINT       NOT NULL,
  version_id   BIGINT       NULL COMMENT '격리는 학습 버전, 규칙/추세는 NULL',
  target_id    VARCHAR(80)  NOT NULL COMMENT '대상 = PLC 코드',
  base_time    DATETIME     NOT NULL COMMENT '이 결과가 설명하는 시점(10분 단위로 내림)',
  calc_time    DATETIME     NOT NULL COMMENT '실제 계산해서 넣은 시각',
  result_value DOUBLE       NULL COMMENT '격리=점수(0~1, 클수록 평소와 다름), 추세=한계 도달 예상 시간(시간), 규칙=성립 조건 비율',
  level_code   VARCHAR(10)  NOT NULL COMMENT 'NORMAL / OBSERVE(관찰) / CAUTION(주의) / WARNING(경고) / NODATA(데이터 부족) / SKIP(대상 외)',
  detail_text  VARCHAR(500) NULL COMMENT '근거 요약',
  direction    VARCHAR(5)   NULL COMMENT '추세: 도달 방향 UP(상한 쪽) / DOWN(하한 쪽), 도달 없음·다른 방식은 NULL',
  UNIQUE KEY uq_det_result (model_id, target_id, base_time),
  KEY ix_det_result_time (base_time)
) COMMENT='감지 판정 결과';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_run_log (
  run_id     BIGINT AUTO_INCREMENT PRIMARY KEY,
  base_time  DATETIME     NOT NULL,
  run_kind   VARCHAR(10)  NOT NULL DEFAULT 'AUTO' COMMENT 'AUTO(10분) / RECALC(수동 재계산)',
  started_at DATETIME, ended_at DATETIME,
  model_cnt  INT, ok_cnt INT, fail_cnt INT,
  message    VARCHAR(500) NULL,
  KEY ix_det_run_time (base_time)
) COMMENT='감지 실행 로그';

-- 알림 — 발생 시 INSERT, 이후 UPDATE(단계 갱신·해제·자동 판정·의견)
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_alert (
  alert_id       BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id       BIGINT       NOT NULL,
  target_id      VARCHAR(80)  NOT NULL,
  level_code     VARCHAR(10)  NOT NULL COMMENT '지금(마지막) 지속 단계',
  peak_level     VARCHAR(10)  NOT NULL COMMENT '최고 단계',
  opened_at      DATETIME     NOT NULL COMMENT '알림이 열린 판정 기준 시각',
  closed_at      DATETIME     NULL,
  last_value     DOUBLE       NULL,
  last_direction VARCHAR(5)   NULL COMMENT '추세: 최근 판정의 도달 방향 UP / DOWN',
  auto_judge     VARCHAR(10)  NOT NULL DEFAULT 'PENDING' COMMENT 'HIT / MISS / PENDING',
  auto_judged_at DATETIME     NULL,
  hit_event_id   BIGINT       NULL,
  user_opinion   VARCHAR(10)  NULL COMMENT 'OK(맞음) / NG(아님) / UNKNOWN(모름)',
  user_memo      VARCHAR(300) NULL,
  user_id        VARCHAR(50)  NULL,
  user_at        DATETIME     NULL,
  KEY ix_det_alert_open (model_id, target_id, closed_at),
  KEY ix_det_alert_time (opened_at),
  KEY ix_det_alert_judge (auto_judge, opened_at)
) COMMENT='감지 알림';

-- 사건 — 실제로 일어난 일. 출처 + 출처 ID 유일(같은 알람을 두 번 가져와도 한 번)
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_event (
  event_id     BIGINT AUTO_INCREMENT PRIMARY KEY,
  target_id    VARCHAR(80)  NOT NULL COMMENT 'PLC 코드',
  event_type   VARCHAR(30)  NOT NULL COMMENT 'PLC_ALARM / DOWNTIME_CONFIRMED / DOWNTIME_UNCONFIRMED / SPEC_OUT / MANUAL',
  started_at   DATETIME     NOT NULL,
  ended_at     DATETIME     NULL,
  source       VARCHAR(20)  NOT NULL COMMENT 'COLLECTOR(수집기 알람) / MANUAL(수동)',
  source_ref   VARCHAR(120) NOT NULL COMMENT '출처 ID — 수집기: PLC:주소:발생ms, 수동: M:일련',
  address      VARCHAR(30)  NULL COMMENT '알람 주소',
  title        VARCHAR(200) NULL COMMENT '알람 이름 등',
  confirmed_yn CHAR(1)      NOT NULL DEFAULT 'Y',
  cause_text   VARCHAR(300) NULL,
  created_by   VARCHAR(50), created_at DATETIME,
  UNIQUE KEY uq_det_event_src (source, source_ref),
  KEY ix_det_event_target (target_id, started_at),
  KEY ix_det_event_time (started_at)
) COMMENT='감지 사건 기록';

-- 2026-12-24 이미 만든 DB(위 CREATE 가 건너뛰어진 경우)에 도달 방향 칸 추가
ALTER TABLE ez_bot_mes.bot_det_result ADD COLUMN IF NOT EXISTS direction      VARCHAR(5) NULL COMMENT '추세: 도달 방향 UP / DOWN' AFTER detail_text;
ALTER TABLE ez_bot_mes.bot_det_alert  ADD COLUMN IF NOT EXISTS last_direction VARCHAR(5) NULL COMMENT '추세: 최근 판정의 도달 방향 UP / DOWN' AFTER last_value;

-- =====================================================================
-- 되돌리기 (필요할 때만)
-- DROP TABLE ez_bot_mes.bot_det_event, ez_bot_mes.bot_det_alert, ez_bot_mes.bot_det_run_log, ez_bot_mes.bot_det_result,
--            ez_bot_mes.bot_det_indicator_value, ez_bot_mes.bot_det_normal_period, ez_bot_mes.bot_det_rule_cond, ez_bot_mes.bot_det_indicator;
-- DELETE FROM ez_bot_mes.bot_ai_model_threshold WHERE model_id IN (SELECT model_id FROM ez_bot_mes.bot_ai_model WHERE det_yn = 'Y');
-- DELETE FROM ez_bot_mes.bot_ai_model_version   WHERE model_id IN (SELECT model_id FROM ez_bot_mes.bot_ai_model WHERE det_yn = 'Y');
-- DELETE FROM ez_bot_mes.bot_ai_model WHERE det_yn = 'Y';
-- ALTER TABLE ez_bot_mes.bot_ai_model DROP COLUMN det_yn, DROP COLUMN plc_code;
-- ALTER TABLE ez_bot_mes.bot_ai_model_threshold DROP COLUMN compare_op, DROP COLUMN th_value;
-- ALTER TABLE ez_bot_mes.bot_det_result DROP COLUMN direction;
-- ALTER TABLE ez_bot_mes.bot_det_alert  DROP COLUMN last_direction;
-- ALTER TABLE ez_bot_mes.bot_ai_model_version DROP COLUMN trained_rows, DROP COLUMN normal_period_ids, DROP COLUMN artifact_hash,
--                                              DROP COLUMN params_text, DROP COLUMN features_text;
-- =====================================================================
