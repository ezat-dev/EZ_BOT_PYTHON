-- =====================================================================
-- 2026-12-29 파트 5 — 비가동 이력 (Rule 비가동 감지 → 자동 기록 → 사람 입력)
--   · 새 표만 추가합니다. 기존 표는 바꾸지 않습니다.
--   · 운영 DB에는 담당자가 직접 실행합니다(개발 DB에서만 시험함).
--   · 시스템은 INSERT 와 "종료 시각 갱신"만 합니다. 사람 입력 칸(원인·조치·결과·입력자·확인 일시·상태)은
--     비가동 이력 화면에서 사람이 바꿀 때만 바뀌고, 바꿀 때마다 bot_prc_downtime_hist 에 한 줄이 추가됩니다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_prc_downtime (
  dt_id         BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '기록 번호',
  model_id      BIGINT       NOT NULL COMMENT '만든 Rule 모델(bot_ai_model.model_id)',
  target_id     VARCHAR(80)  NOT NULL COMMENT 'PLC 코드',
  fac_code      VARCHAR(50)  NULL     COMMENT '설비 코드',
  started_at    DATETIME     NOT NULL COMMENT '비가동 시작(신호가 비가동 조건이 된 시각)',
  ended_at      DATETIME     NULL     COMMENT '비가동 종료(조건이 풀린 시각) — 진행 중이면 NULL',
  signal_json   TEXT         NULL     COMMENT '근거 신호 [{address, label, when, value}] — 시작 시각 값',
  status        VARCHAR(20)  NOT NULL DEFAULT 'AUTO' COMMENT 'AUTO 자동 감지 / CONFIRMED 확인됨 / PLANNED 계획 정지 / NOT_DT 비가동 아님',
  plan_cand_yn  CHAR(1)      NOT NULL DEFAULT 'N' COMMENT '계획 정지 시간대에 시작함(후보 표시, 최종은 사람이 정함)',
  cause_code    VARCHAR(50)  NULL     COMMENT '원인 분류(공통코드 그룹 DT_CAUSE)',
  action_text   TEXT         NULL     COMMENT '조치 내용',
  result_code   VARCHAR(20)  NULL     COMMENT '조치 결과 SOLVED 해결 / UNSOLVED 미해결',
  input_by      VARCHAR(50)  NULL     COMMENT '입력자(로그인 ID)',
  confirmed_at  DATETIME     NULL     COMMENT '확인 일시',
  created_at    DATETIME     NOT NULL,
  updated_at    DATETIME     NULL,
  UNIQUE KEY uq_prc_downtime (target_id, started_at),
  KEY ix_prc_downtime_time (started_at),
  KEY ix_prc_downtime_status (status, started_at),
  KEY ix_prc_downtime_model (model_id, started_at)
) COMMENT='비가동 이력';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_prc_downtime_hist (
  hist_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
  dt_id        BIGINT       NOT NULL COMMENT 'bot_prc_downtime.dt_id',
  action       VARCHAR(20)  NOT NULL COMMENT 'CONFIRM 확인 / PLANNED 계획 정지 / NOT_DT 비가동 아님 / EDIT 수정',
  before_json  TEXT         NULL     COMMENT '바꾸기 전 사람 입력 칸',
  after_json   TEXT         NULL     COMMENT '바꾼 뒤 사람 입력 칸',
  changed_by   VARCHAR(50)  NULL,
  changed_at   DATETIME     NOT NULL,
  KEY ix_prc_downtime_hist (dt_id, changed_at)
) COMMENT='비가동 이력 수정 이력(추가만)';

-- ---------------------------------------------------------------------
-- 4단계 — 메뉴 권한(비가동 이력). 메인관리자는 이 행만으로 보이고, 다른 사용자는 권한 설정 화면에서 켜 준다
-- ---------------------------------------------------------------------
INSERT IGNORE INTO ez_bot_mes.bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.det_downtime', 'system_mgmt', '비가동 이력', 196);

-- 원인 분류 — 공통코드 그룹 DT_CAUSE(공통코드 관리에서 고칠 수 있음). 초기 항목은 제안안, 현장 담당자 확인 후 확정
INSERT IGNORE INTO ez_bot_mes.bot_mst_comm_code (group_code, group_name, example_hint, use_yn, created_at)
  VALUES ('DT_CAUSE', '비가동 원인 분류', '비가동 이력 화면의 원인 분류 목록', 'Y', NOW());
INSERT INTO ez_bot_mes.bot_mst_comm_code_comment (group_code, code_value, code_name, sort_order, use_yn, is_fixed, created_at)
SELECT v.g, v.c, v.n, v.s, 'Y', 'N', NOW() FROM (
  SELECT 'DT_CAUSE' g, 'MECH' c, '기계 고장' n, 1 s UNION ALL
  SELECT 'DT_CAUSE', 'ELEC', '전기·제어 고장', 2 UNION ALL
  SELECT 'DT_CAUSE', 'UTIL', '유틸리티(가스·전기·냉각수)', 3 UNION ALL
  SELECT 'DT_CAUSE', 'WAIT', '자재·작업 대기', 4 UNION ALL
  SELECT 'DT_CAUSE', 'QUAL', '품질 확인 대기', 5 UNION ALL
  SELECT 'DT_CAUSE', 'CLEAN', '청소·점검', 6 UNION ALL
  SELECT 'DT_CAUSE', 'ETC', '기타', 7
) v WHERE NOT EXISTS (SELECT 1 FROM ez_bot_mes.bot_mst_comm_code_comment x WHERE x.group_code = v.g AND x.code_value = v.c);

-- =====================================================================
-- 되돌리기 (필요할 때만)
-- DROP TABLE ez_bot_mes.bot_prc_downtime_hist, ez_bot_mes.bot_prc_downtime;
-- DELETE FROM ez_bot_mes.bot_adm_resource WHERE resource_key = 'sidebar.det_downtime';
-- DELETE FROM ez_bot_mes.bot_mst_comm_code_comment WHERE group_code = 'DT_CAUSE';
-- DELETE FROM ez_bot_mes.bot_mst_comm_code WHERE group_code = 'DT_CAUSE';
-- =====================================================================
