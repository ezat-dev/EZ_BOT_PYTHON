-- =====================================================================
-- PLC 디바이스 현재값(테스트용) + 디바이스 코멘트
-- =====================================================================

-- ---------------------------------------------------------------------
-- [ez_scada @ 192.168.1.19] 디바이스 현재값 — 실제 PLC 연결 전 테스트용.
-- 래더 조회 화면의 점등(일치/불일치)이 이 값을 읽는다(백엔드 BotAdmPlcValueSource).
-- 실제 PLC를 붙이면 백엔드에서 값 출처만 C# PLC API로 바꾸고 화면·API는 그대로 쓴다.
-- ---------------------------------------------------------------------
CREATE TABLE ez_scada.tb_plc_device_value (
  plc_code    VARCHAR(50)    NOT NULL COMMENT 'PLC 코드 (ez_bot_mes.bot_adm_plc.plc_code, 예: TEST_PLC)',
  device      VARCHAR(50)    NOT NULL COMMENT '디바이스 (M302, X20, R712 …)',
  value       DECIMAL(20,4)  NOT NULL DEFAULT 0 COMMENT '비트는 0/1, 워드는 숫자(비교 조건용)',
  updated_at  DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '마지막 변경',
  updated_by  VARCHAR(20)    NULL     COMMENT '마지막 변경자(테스트 화면에서 바꾼 경우)',
  PRIMARY KEY (plc_code, device)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='PLC 디바이스 현재값 — 실제 PLC 연결 전 테스트용';

-- ---------------------------------------------------------------------
-- [ez_bot_mes] 디바이스 코멘트 — 래더에 주소 대신 보여 줄 이름.
-- GX Works "디바이스 코멘트" CSV 업로드 또는 화면에서 직접 입력.
-- ---------------------------------------------------------------------
CREATE TABLE ez_bot_mes.bot_adm_plc_device_comment (
  plc_id      BIGINT        NOT NULL COMMENT 'bot_adm_plc.id',
  device      VARCHAR(50)   NOT NULL COMMENT '디바이스 (M170, X4A …)',
  comment     VARCHAR(200)  NOT NULL COMMENT '코멘트 (예: 1실 자동운전 중)',
  updated_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  updated_by  VARCHAR(20)   NULL     COMMENT '수정자',
  PRIMARY KEY (plc_id, device),
  KEY idx_plc_comment (plc_id, comment),
  CONSTRAINT fk_plc_comment_plc FOREIGN KEY (plc_id) REFERENCES ez_bot_mes.bot_adm_plc (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='PLC 디바이스 코멘트';
