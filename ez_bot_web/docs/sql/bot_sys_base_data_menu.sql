-- 시스템관리 > 기준데이터관리 화면 권한 리소스 (2026-12-03)
--   메뉴: frontend constants/botMenu.js sys_base_data, API: /bot/adm/sys/baseData/** (BotAccessRules)
--   대상: 101 서버 예시 MES 스키마 ez_bot_batch / ez_bot_mesh / ez_bot_cm (Python app/core/base_data.py)
--   권한 동작: read(조회) / create(추가) / update(수정) / delete(삭제) — 메인관리자는 항상 전체 허용
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.sys_base_data', 'system_mgmt', '기준데이터관리', 145);
