-- PLC관리 > I/O 마스터 관리 화면 권한 리소스 (2026-11-13)
--   메뉴: frontend constants/botMenu.js plc_io_point, API: /bot/adm/plc/io/** (BotAccessRules)
-- ※ 192.168.1.19 에는 2026-11-13 에 넣었다.
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_io_point', 'system_mgmt', 'I/O 마스터 관리', 185);
