-- PLC관리 > 알람 관리 화면 권한 리소스 (2026-12-03)
--   메뉴: frontend constants/botMenu.js plc_alarm_plan, API: /bot/adm/plc/alarmPlan/** (BotAccessRules)
--   표: bot_adm_alarm_policy, bot_adm_alarm_plan, bot_adm_alarm_plan_run (bot_adm_alarm_policy.sql)
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_alarm_plan', 'system_mgmt', '알람 관리', 190);
