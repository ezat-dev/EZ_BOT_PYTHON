-- PLC관리 > 시뮬레이터 값 변경 (시험용, 2026-12-03) — 수집기 /sim/ 화면 iframe
--   메뉴: frontend constants/botMenu.js plc_sim, API: /bot/adm/plc/sim/** (BotAccessRules)
-- ※ 192.168.1.19 에는 2026-12-03 에 넣었다. 운영에서는 .env BIGDATA_SIM_PANEL_KEY 를 비워 둔다.
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_sim', 'system_mgmt', '시뮬레이터 값 변경', 189);
