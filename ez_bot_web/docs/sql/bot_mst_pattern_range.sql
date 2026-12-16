-- =====================================================================
-- bot_mst_pattern_range — 기준 범위 항목 (2026-12-07)
--
-- 기준 알람(온도·CP·속도, ez_bot/app/core/notice.py)은 생산 중인 작업(bot_prc_work: 시작 있음·종료 없음)의
-- 패턴(bot_prc_work.ptrn_code → bot_mst_pattern) 에 들어 있는 "절대 하한·상한" 값으로 판정한다.
--   하한·상한 값은 MES(기준데이터관리)의 패턴 표에 넣고, MES↔챗봇 동기화로 bot_mst_pattern.ptrn_val_NNN 에 들어온다.
-- 이 표는 설비·항목마다
--   현재값 칸  temp_col (bot_prc_temp.temp_val_NNN, 이름 "X 현재값")
--   하한 칸    lo_col   (bot_mst_pattern.ptrn_val_NNN, 이름 "X … 하한")
--   상한 칸    hi_col   (bot_mst_pattern.ptrn_val_NNN, 이름 "X … 상한")
-- 을 짝지어 둔다. 범위 = [하한, 상한] (편차가 아니라 절대값). 한쪽 칸이 비면 그쪽은 보지 않는다.
-- 채우기: 칸 이름(코멘트)으로 자동 — ez_bot 에서
--   ..\venv\Scripts\python -X utf8 tools\sample_mes\build_sample_mes.py pattern-range           (미리 보기)
--   ..\venv\Scripts\python -X utf8 tools\sample_mes\build_sample_mes.py pattern-range --apply   (저장)
-- category: 이름에 CP → CP, 속도·mm/min → SPEED, 그 밖 → TEMP (알림 구분 = 온도 / CP / 속도)
-- 예전 편차 표(bot_mst_pattern_tol)는 판정에 쓰지 않지만 지우지 않는다.
-- 여러 번 실행해도 결과 같음.
-- =====================================================================
CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_mst_pattern_range (
  id          BIGINT       NOT NULL AUTO_INCREMENT,
  fac_code    VARCHAR(50)  NOT NULL COMMENT '설비코드',
  item        VARCHAR(50)  NOT NULL COMMENT '항목 (예: 소입1존, CP, 벨트속도)',
  category    VARCHAR(10)  NOT NULL DEFAULT 'TEMP' COMMENT '알림 구분 TEMP(온도)|CP|SPEED(속도)',
  temp_col    VARCHAR(20)  NULL     COMMENT '현재값 칸 (bot_prc_temp.temp_val_NNN)',
  lo_col      VARCHAR(20)  NULL     COMMENT '하한 칸 (bot_mst_pattern.ptrn_val_NNN)',
  hi_col      VARCHAR(20)  NULL     COMMENT '상한 칸 (bot_mst_pattern.ptrn_val_NNN)',
  sort_order  INT          NULL     COMMENT '보여 주는 순서',
  use_yn      CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT '판정 사용 여부',
  updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by  VARCHAR(50)  NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pattern_range (fac_code, item)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='기준 범위 항목 — 현재값 칸 ↔ 패턴 하한·상한 칸 (온도·CP·속도 알람)';
