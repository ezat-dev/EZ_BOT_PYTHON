-- 2026-12-14 수집기 보관소(PLC 파일) → 이지봇 동기화 상태.
-- 수집기 /api/v1/files 의 파일 하나당 한 줄. sha256이 바뀌거나 파일이 빠지면 다시 받는다/지운다.
--   PROGRAM : Java 내부 통로로 래더 교체 (bot_adm_plc_category …)
--   IO_PDF  : uploaded_files(doc_type='I/O도면', ref_id=plc_id) 로 넣고 RAG 처리 → local_file_id
--   IO_TABLE: bot_adm_plc_io_point 를 그 PLC 기준으로 다시 채움
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_plc_file_sync (
  plc_id         BIGINT        NOT NULL COMMENT 'bot_adm_plc.id',
  file_id        BIGINT        NOT NULL COMMENT '수집기 파일 id',
  kind           VARCHAR(20)   NOT NULL COMMENT 'PROGRAM / IO_PDF / IO_CAD / IO_TABLE',
  file_name      VARCHAR(255)  NULL,
  sha256         CHAR(64)      NOT NULL,
  local_file_id  INT           NULL     COMMENT 'IO_PDF: uploaded_files.id',
  status         VARCHAR(10)   NOT NULL DEFAULT 'OK' COMMENT 'OK / ERR',
  message        VARCHAR(500)  NULL,
  synced_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (plc_id, file_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='수집기 PLC 파일 동기화 상태';
