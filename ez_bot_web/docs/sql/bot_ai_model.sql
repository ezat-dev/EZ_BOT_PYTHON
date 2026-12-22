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
  source_type   VARCHAR(10) NULL COMMENT 'BIT / WORD / ALARM / BATCH',
  agg_method    VARCHAR(20) NULL COMMENT 'MEAN / STD / SLOPE / DIFF / ON_RATIO / CHANGE_COUNT / COUNT / DECAY_SUM / ELAPSED',
  agg_window    VARCHAR(10) NULL COMMENT '집계 구간: 1H / 24H / 7D 등',
  decay_half_life_hr INT NULL COMMENT '시간 감쇠 반감기(시간), DECAY_SUM일 때',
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

-- ===== v2 (2026-12-22) — 요청서 v2: 지표의 집계 구간·방식·시간 감쇠, 알람 지표를 구간별로 =====
--   v1 으로 이미 만든 DB 는 아래 ALTER 로 컬럼을 더한다(새로 만드는 DB 는 위 CREATE 에 이미 있음 — IF NOT EXISTS 라 다시 실행해도 됨).
--   학습 데이터 범위(train_window_type 등)는 새 컬럼 없이 bot_ai_model.params_json 에 같은 이름 키로 저장한다.
--   되돌리기: DELETE FROM ez_bot_mes.bot_ai_feature_master WHERE feature_code IN ('ALARM_1H','ALARM_24H','ALARM_DECAY','SINCE_LAST_ALARM');
--            ALTER TABLE ez_bot_mes.bot_ai_feature_master DROP COLUMN source_type, DROP COLUMN agg_method, DROP COLUMN agg_window, DROP COLUMN decay_half_life_hr;
ALTER TABLE ez_bot_mes.bot_ai_feature_master
  ADD COLUMN IF NOT EXISTS source_type VARCHAR(10) NULL COMMENT 'BIT / WORD / ALARM / BATCH' AFTER collected_yn,
  ADD COLUMN IF NOT EXISTS agg_method VARCHAR(20) NULL COMMENT 'MEAN / STD / SLOPE / DIFF / ON_RATIO / CHANGE_COUNT / COUNT / DECAY_SUM / ELAPSED' AFTER source_type,
  ADD COLUMN IF NOT EXISTS agg_window VARCHAR(10) NULL COMMENT '집계 구간: 1H / 24H / 7D 등' AFTER agg_method,
  ADD COLUMN IF NOT EXISTS decay_half_life_hr INT NULL COMMENT '시간 감쇠 반감기(시간), DECAY_SUM일 때' AFTER agg_window;

-- 알람 지표 — 알람 이력(bot_prc_alarm)이 있으므로 수집 중(Y). 모두 그 시간 이전 기록만 쓴다(미래 정보 금지).
INSERT IGNORE INTO ez_bot_mes.bot_ai_feature_master (feature_code, feature_name, description, collected_yn, sort_no) VALUES
  ('ALARM_1H',         '최근 1시간 알람 수',        '해당 설비 알람 이력',                          'Y', 6),
  ('ALARM_24H',        '최근 24시간 알람 수',       '해당 설비 알람 이력',                          'Y', 7),
  ('ALARM_DECAY',      '알람 감쇠 합',              '최근 알람일수록 크게 반영 (반감기 24시간)',     'Y', 9),
  ('SINCE_LAST_ALARM', '마지막 알람 이후 경과 시간', '해당 설비 알람 이력 (7일 안에 없으면 168시간)', 'Y', 10);

-- 집계 구간·방식 (화면은 읽기 전용 표시) + 표시 순서
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'WORD',  agg_method = 'MEAN',      agg_window = '1H', decay_half_life_hr = NULL, sort_no = 1  WHERE feature_code = 'DEV_MEAN';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'WORD',  agg_method = 'STD',       agg_window = '1H', decay_half_life_hr = NULL, sort_no = 2  WHERE feature_code = 'DEV_STD';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'WORD',  agg_method = 'SLOPE',     agg_window = '1H', decay_half_life_hr = NULL, sort_no = 3  WHERE feature_code = 'DEV_SLOPE';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'WORD',  agg_method = 'MEAN',      agg_window = '1H', decay_half_life_hr = NULL, sort_no = 4  WHERE feature_code = 'OUT_MEAN';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'WORD',  agg_method = 'DIFF',      agg_window = '1H', decay_half_life_hr = NULL, sort_no = 5  WHERE feature_code = 'ADJ_DIFF';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'ALARM', agg_method = 'COUNT',     agg_window = '1H', decay_half_life_hr = NULL, sort_no = 6  WHERE feature_code = 'ALARM_1H';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'ALARM', agg_method = 'COUNT',     agg_window = '24H', decay_half_life_hr = NULL, sort_no = 7 WHERE feature_code = 'ALARM_24H';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'ALARM', agg_method = 'COUNT',     agg_window = '7D', decay_half_life_hr = NULL, sort_no = 8  WHERE feature_code = 'ALARM_7D';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'ALARM', agg_method = 'DECAY_SUM', agg_window = '7D', decay_half_life_hr = 24,   sort_no = 9  WHERE feature_code = 'ALARM_DECAY';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'ALARM', agg_method = 'ELAPSED',   agg_window = '7D', decay_half_life_hr = NULL, sort_no = 10 WHERE feature_code = 'SINCE_LAST_ALARM';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'WORD',  agg_method = 'MEAN',      agg_window = '1H', decay_half_life_hr = NULL, sort_no = 11 WHERE feature_code = 'BELT_SPEED';
UPDATE ez_bot_mes.bot_ai_feature_master SET source_type = 'BIT',   agg_method = 'ON_RATIO',  agg_window = '1H', decay_half_life_hr = NULL, sort_no = 12 WHERE feature_code = 'DOOR_CLOSED';

-- 메뉴 권한 리소스 — 메인관리자는 이 행만으로 보이고, 다른 사용자는 권한 설정 화면에서 켜 준다
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.ai_model', 'system_mgmt', '추론모델관리', 195);

-- ===== 알람별 판단 지표 주소 (2026-12-22) — 추론모델관리 › 알람별 지표 주소 =====
--   알람(PLC + 알람 코일) 하나에 지표 주소 목록 1벌 — 격리·랜덤·부스팅이 같이 쓴다(모델 연결은 다음 단계).
--   주소는 수집기에 등록된 태그만 저장된다(화면·Python 에서 검사). 알람 자기 주소는 저장 안 됨.
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_alarm_feature (
  id          BIGINT AUTO_INCREMENT PRIMARY KEY,
  plc_code    VARCHAR(50)  NOT NULL COMMENT 'bot_adm_plc.plc_code (수집기 PLC)',
  alarm_tag   VARCHAR(30)  NOT NULL COMMENT '알람 코일 주소',
  alarm_nm    VARCHAR(200) NULL     COMMENT '저장할 때의 알람 코멘트(표시용)',
  address     VARCHAR(30)  NOT NULL COMMENT '지표 주소(수집기 태그)',
  addr_kind   VARCHAR(5)   NOT NULL COMMENT 'WORD / BIT',
  agg_method  VARCHAR(20)  NOT NULL COMMENT 'WORD: MEAN/STD/SLOPE/MAX/MIN · BIT: ON_RATIO/CHANGE_COUNT',
  agg_window  VARCHAR(10)  NOT NULL COMMENT '10M / 1H / 24H / 7D',
  note        VARCHAR(200) NULL,
  sort_no     INT NOT NULL DEFAULT 0,
  created_by  VARCHAR(50), created_at DATETIME,
  updated_by  VARCHAR(50), updated_at DATETIME,
  UNIQUE KEY uk_alarm_feat (plc_code, alarm_tag, address, agg_method, agg_window),
  KEY ix_alarm (plc_code, alarm_tag)
) COMMENT '알람별 판단 지표 주소';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_alarm_feature_audit (
  id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  plc_code   VARCHAR(50) NOT NULL,
  alarm_tag  VARCHAR(30) NOT NULL,
  summary    TEXT NULL COMMENT '추가·삭제·수정 요약',
  changed_by VARCHAR(50), changed_at DATETIME,
  KEY ix_alarm (plc_code, alarm_tag)
) COMMENT '알람별 지표 주소 변경 이력';
-- 되돌리기: DROP TABLE ez_bot_mes.bot_ai_alarm_feature_audit; DROP TABLE ez_bot_mes.bot_ai_alarm_feature;
