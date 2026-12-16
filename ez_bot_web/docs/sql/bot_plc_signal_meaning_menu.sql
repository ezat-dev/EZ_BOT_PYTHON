-- PLC관리 > 신호 의미 관리 화면 권한 리소스 (2026-11-30)
--   메뉴: frontend constants/botMenu.js plc_signal_meaning, API: /bot/adm/plc/signal/** (BotAccessRules)
--   열: bot_adm_plc_signal_meaning.sql (bot_adm_plc_device_comment.on_meaning)
-- ※ 192.168.1.19 에는 2026-11-30 에 넣었다.
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_signal_meaning', 'system_mgmt', '신호 의미 관리', 186);
