-- PLC관리 > 온도 주소 관리 화면 권한 리소스 (2026-12-03)
--   메뉴: frontend constants/botMenu.js plc_temp_point, API: /bot/adm/plc/tempPoint/** (BotAccessRules)
--   화면은 EZ BigData 수집기의 온도 주소 표(temp_point)를 Python(app/core/temp_points.py) 경유로 고친다 — 챗봇 DB 에 새 표 없음.
--   메인관리자는 이 행만으로 보이고, 다른 사용자는 권한 설정 화면에서 이 리소스를 켜 준다.
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.plc_temp_point', 'system_mgmt', '온도 주소 관리', 191);
