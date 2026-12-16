-- 챗봇 위젯 배너 알림 설정·테스트 (2026-12-02) — 화면: PLC관리 > 배너 알림 설정
-- 종류: ACTIVE(알람 발생) / REPEAT(알람 예상·반복) / TREND(문제 예상·값 추세) / HARDNESS(경도)
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_banner_setting (
  kind        VARCHAR(20)   NOT NULL COMMENT 'ACTIVE|REPEAT|TREND|HARDNESS',
  enabled     CHAR(1)       NOT NULL DEFAULT 'Y' COMMENT '배너에 띄울지',
  within_min  INT           NULL COMMENT '예상(REPEAT·TREND)은 N분 안에 올 것만',
  fac_codes   VARCHAR(1000) NULL COMMENT '비우면 전체 설비, 쉼표로 설비코드',
  options     JSON          NULL COMMENT 'HARDNESS: 테이블·컬럼·쏠림 기준',
  updated_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by  VARCHAR(50)   NULL,
  PRIMARY KEY (kind)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='챗봇 배너 알림 설정';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_banner_test (
  id          INT           NOT NULL AUTO_INCREMENT,
  fac_code    VARCHAR(50)   NOT NULL,
  kind        VARCHAR(20)   NOT NULL,
  level       VARCHAR(10)   NULL COMMENT 'fault|warning|watch',
  label       VARCHAR(200)  NULL,
  text        VARCHAR(500)  NULL,
  eta_min     INT           NULL COMMENT '예상이면 몇 분 뒤',
  expires_at  DATETIME      NOT NULL,
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by  VARCHAR(50)   NULL,
  PRIMARY KEY (id),
  KEY idx_banner_test_fac (fac_code, expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='챗봇 배너 테스트 (정한 시간 동안만 보임)';
