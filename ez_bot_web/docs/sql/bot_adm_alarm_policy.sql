-- =====================================================================
-- PLC관리 > 알람 관리 (2026-12-03)
--   1) bot_adm_alarm_policy    설비별 알람 우선순위·알림 횟수 (알림 판정 app/core/notice.py 가 읽는다)
--   2) bot_adm_alarm_plan      알람 발생 달력 — 날짜별로 어떤 알람을 몇 번, 몇 분씩 켤지
--   3) bot_adm_alarm_plan_run  달력대로 실제로 켜고 끈 기록 (스케줄러가 같은 발생을 두 번 만들지 않게)
--   4) bot_adm_config          ALARM_PLAN_ENABLED(달력대로 알람 발생시키기), ALARM_PLAN_DEFAULT_DURATION(새 행 기본 지속 분)
--   스케줄러: ez_bot/app/core/alarm_plan.py (Python 서버가 1분마다, ALARM_PLAN_LOOP=0 이면 끔)
--   화면·권한: bot_plc_alarm_plan_menu.sql (sidebar.plc_alarm_plan)
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_alarm_policy (
  id            BIGINT        NOT NULL AUTO_INCREMENT,
  fac_code      VARCHAR(50)   NOT NULL COMMENT '설비코드',
  plc_code      VARCHAR(50)   NOT NULL COMMENT 'PLC 코드 (bot_adm_plc.plc_code)',
  device        VARCHAR(30)   NOT NULL COMMENT '알람 주소 (수집기 ALARM 태그, 예: M601)',
  alarm_name    VARCHAR(200)  NULL     COMMENT '알람 이름 (저장 당시 코멘트, 표시용)',
  priority      VARCHAR(10)   NOT NULL DEFAULT 'NORMAL' COMMENT 'CRITICAL(긴급: 한 번이라도 발생하면 알림) | NORMAL(일반)',
  notify_count  INT           NOT NULL DEFAULT 1 COMMENT 'NORMAL: 그날 0시부터 N번째 발생부터 알림 / CRITICAL: 항상 1',
  use_yn        CHAR(1)       NOT NULL DEFAULT 'Y' COMMENT '사용여부',
  updated_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by    VARCHAR(50)   NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_alarm_policy (fac_code, plc_code, device)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='설비별 알람 우선순위·알림 횟수 (행이 없으면 NORMAL·1회)';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_alarm_plan (
  id            BIGINT        NOT NULL AUTO_INCREMENT,
  fac_code      VARCHAR(50)   NOT NULL COMMENT '설비코드',
  plan_date     DATE          NOT NULL COMMENT '발생 날짜',
  plc_code      VARCHAR(50)   NOT NULL COMMENT 'PLC 코드',
  device        VARCHAR(30)   NOT NULL COMMENT '알람 주소',
  occur_count   INT           NOT NULL DEFAULT 1 COMMENT '그날 발생 횟수 (설비·날짜 합계 30 이하)',
  duration_min  INT           NULL     DEFAULT 2 COMMENT '한 번 켜 둘 분. NULL=조치완료(ACKED)될 때까지(최대 60분), 0=끄지 않음(실제 설비)',
  note          VARCHAR(200)  NULL     COMMENT '메모',
  updated_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by    VARCHAR(50)   NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_alarm_plan (fac_code, plan_date, plc_code, device),
  KEY idx_alarm_plan_date (plan_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='알람 발생 달력 (시뮬레이터 알람 비트를 날짜별 계획대로 켠다)';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_alarm_plan_run (
  id            BIGINT        NOT NULL AUTO_INCREMENT,
  fac_code      VARCHAR(50)   NOT NULL,
  plan_date     DATE          NOT NULL,
  plc_code      VARCHAR(50)   NOT NULL,
  device        VARCHAR(30)   NOT NULL,
  seq           INT           NOT NULL COMMENT '그 알람의 그날 몇 번째 발생',
  on_at         DATETIME      NOT NULL COMMENT '켜는(켠) 시각',
  off_at        DATETIME      NULL     COMMENT '끈 시각',
  status        VARCHAR(10)   NOT NULL DEFAULT 'PLANNED' COMMENT 'PLANNED|ON|OFF|SKIPPED|ERROR',
  message       VARCHAR(300)  NULL,
  created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_alarm_plan_run (fac_code, plan_date, plc_code, device, seq),
  KEY idx_alarm_plan_run_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='알람 발생 달력 실행 기록';

INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value, description)
VALUES ('ALARM_PLAN_ENABLED', 'N', '알람 발생 달력대로 시뮬레이터 알람 비트를 켜고 끔 (Y/N, N이면 시뮬레이터 자동 신호)')
ON DUPLICATE KEY UPDATE description = VALUES(description);

INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value, description)
VALUES ('ALARM_PLAN_DEFAULT_DURATION', '2', '알람 발생 달력 새 행의 지속 분 (시험 2, 실제 설비 연동 0=끄지 않음)')
ON DUPLICATE KEY UPDATE description = VALUES(description);
