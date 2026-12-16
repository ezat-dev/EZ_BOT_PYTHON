-- 사용자별 볼 수 있는 설비 (2026-12-07)
--   행이 없으면 전체 설비, 행이 있으면 그 설비만 — 챗봇 위젯(Python app/core/user_facility.py)과
--   관리 포털(Java BotFacilityScope)이 같은 기준으로 본다. 메인관리자(등급 3)는 행과 상관없이 항상 전체.
--   지정은 메인관리자가 사용자 관리 화면의 "볼 수 있는 설비"에서 한다.
--   user_id 는 bot_mst_user.id (bot_adm_permission 과 같은 방식 — 로그인 ID를 바꿔도 따라간다).
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_user_facility (
  `user_id`    bigint(20)  NOT NULL COMMENT 'bot_mst_user.id',
  `fac_code`   varchar(50) NOT NULL COMMENT 'bot_mst_facility.fac_code',
  `created_by` varchar(20) DEFAULT NULL COMMENT '지정한 사람(로그인 ID)',
  `created_at` datetime    NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`user_id`, `fac_code`),
  KEY `idx_fac_code` (`fac_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='사용자별 볼 수 있는 설비 (없으면 전체)';
