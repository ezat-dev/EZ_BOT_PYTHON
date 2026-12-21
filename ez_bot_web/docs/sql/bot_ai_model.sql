-- 추론모델관리 (2026-12-21) — 요청서 ez_bot/fererence/claude-code-prompt-ai-model-admin.md 5번
--   화면: 관리 웹 "추론모델관리" 그룹 › 격리 모델 / 랜덤 모델 / 부스팅 모델 (알고리즘마다 한 화면)
--   API : 자바 /bot/adm/ai/model/** (BotAdmAiModelController, 로그인·권한) → Python /api/ai-models/** (app/api/ai_models.py)
--   MariaDB 10.2 호환 — JSON 타입 대신 TEXT. 운영 DB 반영은 이 파일을 그대로 실행한다(테스트 데이터 없음).
--   되돌리기: DROP TABLE ez_bot_mes.bot_ai_model_audit, ez_bot_mes.bot_ai_model_version, ez_bot_mes.bot_ai_model_threshold, ez_bot_mes.bot_ai_model_feature, ez_bot_mes.bot_ai_feature_master, ez_bot_mes.bot_ai_model;
--            DELETE FROM ez_bot_mes.bot_adm_resource WHERE resource_key = 'sidebar.ai_model';
--   (2026-12-21 사용자 요청으로 ai_* → bot_ai_* 이름 변경. 예전 이름으로 만든 DB는 RENAME TABLE ez_bot_mes.ai_model TO ez_bot_mes.bot_ai_model, … 로 옮긴다)

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_model (
  model_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_name    VARCHAR(100) NOT NULL,
  algo_type     VARCHAR(20)  NOT NULL COMMENT 'ISOLATION(격리) / RANDOM(랜덤) / BOOSTING(부스팅)',
  target_id     VARCHAR(80)  NOT NULL COMMENT '대상 = 설비코드:존코드 (수집기 설비 파라미터 temp_point, 예 MESH-01:Q1)',
  state_cond    VARCHAR(10)  NOT NULL DEFAULT 'HOLD' COMMENT 'HOLD(유지) / RISE(승온) / FALL(강온)',
  horizon_days  INT NULL COMMENT '예측 기간(일), 랜덤/부스팅만',
  event_types   VARCHAR(100) NULL COMMENT '사건 정의, 콤마 구분: PLC_ALARM, DOWNTIME_CONFIRMED, DOWNTIME_OTHER',
  params_json   TEXT NULL COMMENT '알고리즘별 설정값(JSON 문자열)',
  description   VARCHAR(500) NULL,
  status        VARCHAR(20)  NOT NULL DEFAULT 'DEFINED' COMMENT 'DEFINED / TRAINED / ACTIVE / RETRAIN_NEEDED',
  use_yn        CHAR(1) NOT NULL DEFAULT 'Y',
  del_yn        CHAR(1) NOT NULL DEFAULT 'N',
  del_token     BIGINT NOT NULL DEFAULT 0 COMMENT '삭제 시 model_id — 삭제된 이름을 다시 쓸 수 있게(같은 이름 여러 번 삭제 허용)',
  created_by    VARCHAR(50), created_at DATETIME,
  updated_by    VARCHAR(50), updated_at DATETIME,
  UNIQUE KEY uk_model_name (model_name, del_token)
) COMMENT '추론모델 정의';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_feature_master (
  feature_code  VARCHAR(50) PRIMARY KEY,
  feature_name  VARCHAR(100) NOT NULL,
  description   VARCHAR(300) NULL,
  collected_yn  CHAR(1) NOT NULL DEFAULT 'N' COMMENT '수집 중 여부',
  sort_no       INT DEFAULT 0
) COMMENT '추론모델 지표 마스터';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_model_feature (
  model_id      BIGINT NOT NULL,
  feature_code  VARCHAR(50) NOT NULL,
  PRIMARY KEY (model_id, feature_code)
) COMMENT '모델별 사용 지표';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_model_threshold (
  model_id   BIGINT NOT NULL,
  level_code VARCHAR(10) NOT NULL COMMENT 'OBSERVE / CAUTION / WARNING',
  score_min  DECIMAL(6,3) NULL COMMENT '격리 점수 기준',
  prob_min   DECIMAL(5,2) NULL COMMENT '고장 확률(%) 기준',
  source     VARCHAR(10) NOT NULL DEFAULT 'MANUAL' COMMENT 'MANUAL / AUTO',
  PRIMARY KEY (model_id, level_code)
) COMMENT '모델별 알림 기준';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_model_version (
  version_id    BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id      BIGINT NOT NULL,
  version_no    INT NOT NULL,
  train_from    DATETIME NULL, train_to DATETIME NULL,
  valid_from    DATETIME NULL, valid_to DATETIME NULL,
  false_alarm_per_week DECIMAL(6,2) NULL,
  missed_events INT NULL,
  file_path     VARCHAR(300) NULL,
  status        VARCHAR(10) NOT NULL DEFAULT 'TRAINED' COMMENT 'TRAINED / ACTIVE / ARCHIVED',
  created_at    DATETIME,
  UNIQUE KEY uk_model_ver (model_id, version_no)
) COMMENT '모델 버전 이력 (이번에는 조회만)';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_model_audit (
  audit_id   BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id   BIGINT NOT NULL,
  action     VARCHAR(10) NOT NULL COMMENT 'CREATE / UPDATE / DELETE',
  summary    TEXT NULL COMMENT '변경 전후 요약',
  changed_by VARCHAR(50), changed_at DATETIME,
  KEY ix_model (model_id)
) COMMENT '추론모델 변경 이력';

-- 지표 마스터 — collected_yn: 수집기 설비 파라미터에 주소가 있는 것만 Y (2026-12-21 확인: 히터 출력·문 센서 주소 없음)
INSERT IGNORE INTO ez_bot_mes.bot_ai_feature_master (feature_code, feature_name, description, collected_yn, sort_no) VALUES
  ('DEV_MEAN',    '편차 평균',         '설정값 대비 현재값 평균 차이',          'Y', 1),
  ('DEV_STD',     '편차 변동폭',       '편차가 흔들리는 정도',                  'Y', 2),
  ('DEV_SLOPE',   '편차 기울기',       '편차가 커지는 속도',                    'Y', 3),
  ('OUT_MEAN',    '출력 평균(%)',      '같은 온도 유지에 쓰는 히터 출력',        'N', 4),
  ('ADJ_DIFF',    '인접 존 차이',      '옆 존과의 온도 차이',                    'Y', 5),
  ('ALARM_7D',    '최근 7일 알람 수',  '해당 설비 알람 이력',                    'Y', 6),
  ('BELT_SPEED',  '벨트 속도',         '벨트 인버터 주파수 (속도 주소가 있는 설비만)', 'Y', 7),
  ('DOOR_CLOSED', '문 닫힘 상태',      '투입구 문 센서',                         'N', 8);

-- 메뉴 권한 리소스 — 메인관리자는 이 행만으로 보이고, 다른 사용자는 권한 설정 화면에서 켜 준다
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.ai_model', 'system_mgmt', '추론모델관리', 195);
