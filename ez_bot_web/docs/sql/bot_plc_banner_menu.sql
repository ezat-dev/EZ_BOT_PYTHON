-- PLC관리 > 배너 알림 설정 화면 권한 리소스 (2026-12-02)
--   메뉴: frontend constants/botMenu.js plc_banner, API: /bot/adm/plc/banner/** (BotAccessRules)
--   표: bot_adm_banner_setting, bot_adm_banner_test (bot_adm_banner.sql)
-- ※ 192.168.1.19 에는 2026-12-02 에 넣었다.
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_banner', 'system_mgmt', '배너 알림 설정', 188);
