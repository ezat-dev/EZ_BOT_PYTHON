-- PLC관리 > 알람 예상 규칙 화면 권한 리소스 (2026-12-02)
--   메뉴: frontend constants/botMenu.js plc_alarm_rule, API: /bot/adm/plc/alarmRule/** (BotAccessRules)
--   표: bot_adm_alarm_rule (bot_adm_alarm_rule.sql, bot_adm_alarm_rule_bigdata.sql) — plc_code + alarm_tag 로 한 알람에 규칙 하나
-- ※ 192.168.1.19 에는 2026-12-02 에 넣었다.
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_alarm_rule', 'system_mgmt', '알람 예상 규칙', 187);
