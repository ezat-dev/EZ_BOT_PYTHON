-- 설비별 테스트 계정(batch / mesh / cont) — 메인관리자와 같은 메뉴, 단 자기 설비만 (2026-12-07 사용자 요청)
-- 등급 2(관리자) + 모든 화면 권한(조회·등록·수정·삭제). 설비 제한은 bot_adm_user_facility 그대로.
-- 메인관리자 전용(권한 설정)은 등급 3만 보이므로 이 계정들에는 나오지 않는다.
UPDATE ez_bot_mes.bot_mst_user SET user_val_009 = '2'
 WHERE user_val_011 IN ('batch', 'mesh', 'cont');

INSERT INTO ez_bot_mes.bot_adm_permission (user_id, resource_key, can_read, can_create, can_update, can_delete, granted_by)
SELECT u.id, r.resource_key, 'Y', 'Y', 'Y', 'Y', 'bot'
  FROM ez_bot_mes.bot_mst_user u
  CROSS JOIN ez_bot_mes.bot_adm_resource r
 WHERE u.user_val_011 IN ('batch', 'mesh', 'cont')
ON DUPLICATE KEY UPDATE can_read = 'Y', can_create = 'Y', can_update = 'Y', can_delete = 'Y', granted_by = 'bot';
