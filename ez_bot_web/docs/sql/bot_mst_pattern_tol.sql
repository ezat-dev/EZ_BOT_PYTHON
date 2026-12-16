-- =====================================================================
-- bot_mst_pattern_tol — 패턴 값별 허용 편차 (2026-12-03)
--
-- 기준정보알람(ez_bot/app/core/notice.py)의 기준 = 생산 중인 작업(bot_prc_work: 시작 있음·종료 없음)의
-- 패턴(bot_prc_work.ptrn_code → bot_mst_pattern) 값. 이 표는 그 패턴 값마다
--   어느 현재값(bot_prc_temp.temp_val_NNN)과 비교할지, 아래·위로 얼마까지 벗어나도 되는지를 둔다.
--   허용 범위 = [패턴 값 - tol_lower, 패턴 값 + tol_upper]. 빈칸(NULL)이면 그쪽은 보지 않는다.
-- 패턴은 설비마다 따로라서 같은 제품이라도 설비마다 편차가 다를 수 있다.
-- 화면: 기준정보 › 패턴 관리 (선택한 패턴의 [기준값·편차] 탭)
-- 여러 번 실행해도 결과 같음.
-- =====================================================================
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_mst_pattern_tol (
  id          BIGINT       NOT NULL AUTO_INCREMENT,
  fac_code    VARCHAR(50)  NOT NULL COMMENT '설비코드',
  ptrn_code   VARCHAR(50)  NOT NULL COMMENT '패턴코드',
  col_name    VARCHAR(20)  NOT NULL COMMENT '패턴 값 칸 (ptrn_val_NNN)',
  temp_col    VARCHAR(20)  NULL     COMMENT '비교할 현재값 칸 (bot_prc_temp.temp_val_NNN) — 비우면 판정하지 않음',
  tol_lower   DOUBLE       NULL     COMMENT '아래 허용 편차(−) — 비우면 아래쪽은 보지 않음',
  tol_upper   DOUBLE       NULL     COMMENT '위 허용 편차(+) — 비우면 위쪽은 보지 않음',
  use_yn      CHAR(1)      NOT NULL DEFAULT 'Y',
  updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by  VARCHAR(50)  NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pattern_tol (fac_code, ptrn_code, col_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='패턴 값별 허용 편차 (기준정보알람)';
