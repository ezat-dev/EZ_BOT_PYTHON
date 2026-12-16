-- =====================================================================
-- PLC ↔ 설비 연결 (PLC 1대가 여러 설비, 설비 1개에 여러 PLC) — ez_bot_mes
--   bot_adm_plc.fac_code(단일)는 호환용으로 그대로 두고, 앞으로는 이 테이블을 기준으로 쓴다.
--   GET /bot/adm/plc/list/Q_S?facCode=… 가 이 테이블(use_yn='Y')로 "그 설비에 연결된 PLC"를 찾는다.
--   PLC 등록/수정 화면에서 고른 설비 목록으로 통째로 바꾼다(sort_order = 고른 순서).
-- ※ 192.168.1.19에는 이미 이 정의로 만들어져 있다(2026-10-04 확인). 새 환경에서만 실행한다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_plc_facility (
  plc_id      BIGINT       NOT NULL COMMENT 'PLC (bot_adm_plc.id)',
  fac_code    VARCHAR(50)  NOT NULL COMMENT '연결 설비 (bot_mst_facility.fac_code)',
  sort_order  INT          NOT NULL DEFAULT 0 COMMENT '정렬순서',
  use_yn      CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT '사용여부',
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  created_by  VARCHAR(20)  NULL     COMMENT '등록자',
  PRIMARY KEY (plc_id, fac_code),
  KEY idx_fac (fac_code),
  CONSTRAINT fk_plc_fac_plc FOREIGN KEY (plc_id) REFERENCES ez_bot_mes.bot_adm_plc (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='PLC-설비 연결 (PLC 1대가 여러 설비, 설비 1개에 여러 PLC)';

-- 기존 단일 설비(bot_adm_plc.fac_code)가 있으면 연결 테이블로 옮겨 둔다(이미 있으면 건너뜀)
INSERT IGNORE INTO ez_bot_mes.bot_adm_plc_facility (plc_id, fac_code, created_by)
SELECT id, fac_code, 'system' FROM ez_bot_mes.bot_adm_plc WHERE fac_code IS NOT NULL AND fac_code <> '';
