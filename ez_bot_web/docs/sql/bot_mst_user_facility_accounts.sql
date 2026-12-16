-- 설비별 테스트 계정 3개 (2026-12-07) — bot_adm_user_facility.sql 을 먼저 적용한다.
--   batch → BATCH-01 배치로 1호기 / mesh → MESH-01 메시벨트로 1호기 / cont → CONT-01 공통연속로 1호기
--   등급은 hjko 와 같은 일반 사용자(1), 메뉴 권한은 권한 템플릿 "사용자"(id 4, hjko 와 같은 내용) 그대로.
--   비밀번호(user_val_012)는 비워 둔다 — 테스트 로그인(/bot/test/login?id=...)은 비밀번호를 보지 않는다.
--   여러 번 실행해도 된다(이미 있으면 건너뜀).

-- 1) 사용자
INSERT IGNORE INTO ez_bot_mes.bot_mst_user
  (user_code, user_val_002, user_val_003, user_val_005, user_val_008, user_val_009, user_val_011, sort_order, use_yn, created_by)
VALUES
  ('batch', '배치로 담당',     '생산팀', '설비별 테스트 계정 — 배치로 1호기만',     '일반 사용자', '1', 'batch', 0, 'Y', 'bot'),
  ('mesh',  '메시벨트로 담당', '생산팀', '설비별 테스트 계정 — 메시벨트로 1호기만', '일반 사용자', '1', 'mesh',  0, 'Y', 'bot'),
  ('cont',  '공통연속로 담당', '생산팀', '설비별 테스트 계정 — 공통연속로 1호기만', '일반 사용자', '1', 'cont',  0, 'Y', 'bot');

-- 2) 메뉴 권한 — 템플릿 "사용자"(일반 사용자 hjko 와 같은 항목) 복사
INSERT IGNORE INTO ez_bot_mes.bot_adm_permission
  (user_id, resource_key, can_read, can_create, can_update, can_delete, granted_by)
SELECT u.id, t.resource_key, t.can_read, t.can_create, t.can_update, t.can_delete, 'bot'
FROM ez_bot_mes.bot_mst_user u
JOIN ez_bot_mes.bot_adm_permission_template_item t ON t.template_id = 4
WHERE u.user_val_011 IN ('batch', 'mesh', 'cont');

-- 3) 볼 수 있는 설비
INSERT IGNORE INTO ez_bot_mes.bot_adm_user_facility (user_id, fac_code, created_by)
SELECT u.id, m.fac_code, 'bot'
FROM ez_bot_mes.bot_mst_user u
JOIN (SELECT 'batch' AS login_id, 'BATCH-01' AS fac_code
      UNION ALL SELECT 'mesh', 'MESH-01'
      UNION ALL SELECT 'cont', 'CONT-01') m ON m.login_id = u.user_val_011;

-- 확인
-- SELECT u.user_val_011, u.user_val_002, u.user_val_009, uf.fac_code,
--        (SELECT COUNT(*) FROM ez_bot_mes.bot_adm_permission p WHERE p.user_id = u.id AND p.can_read = 'Y') AS read_perms
-- FROM ez_bot_mes.bot_mst_user u LEFT JOIN ez_bot_mes.bot_adm_user_facility uf ON uf.user_id = u.id
-- WHERE u.user_val_011 IN ('batch', 'mesh', 'cont');
