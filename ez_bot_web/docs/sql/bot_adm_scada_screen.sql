-- =====================================================================
-- SCADA 화면(/scada) 연결 설정 (2026-11-29) — ez_scada 스키마·폴더 번호 고정을 없앤다
--   screen_key : ALARM_DEF(알람 정의 폴더 — tb_alarm_tag.folder_id)
--                ALARM_LAMP(알람 램프 폴더) / COMBUSTION(연소화면 폴더) / TEMP(온도화면 폴더) — folders.id
--   src_db     : 연동 출처(bot_adm_source.src_db) — 그 출처의 서버·스키마에서 tb_alarm_tag / folders_tags /
--                vw_alarm_history / tb_temp_snapshot 을 읽는다
-- 관리: EZ BOT 관리화면 › 시스템설정 › SCADA 화면 연결
-- =====================================================================
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_scada_screen (
  screen_key VARCHAR(20)  NOT NULL COMMENT 'ALARM_DEF / ALARM_LAMP / COMBUSTION / TEMP',
  src_db     VARCHAR(50)  NOT NULL COMMENT '연동 출처 (bot_adm_source.src_db)',
  folder_id  INT          NULL     COMMENT '폴더 번호 (ALARM_DEF 는 tb_alarm_tag.folder_id, 나머지는 folders.id)',
  use_yn     CHAR(1)      NOT NULL DEFAULT 'Y',
  updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by VARCHAR(20)  NULL,
  PRIMARY KEY (screen_key)
) COMMENT 'SCADA 화면 연결 설정 (2026-11-29)';

-- (2026-11-29) 알람 정의·램프·연소·온도 화면의 폴더(54/6/7/8)는 드림스틸용이라 넣지 않는다 — 관리화면에서 지정

-- 알람 이력(vw_alarm_history)·온도 트렌드(tb_temp_snapshot) 출처
INSERT IGNORE INTO ez_bot_mes.bot_adm_scada_screen (screen_key, src_db, folder_id, updated_by) VALUES
  ('ALARM_HIST', 'ez_scada', NULL, 'migrate'),
  ('TREND',      'ez_scada', NULL, 'migrate');
