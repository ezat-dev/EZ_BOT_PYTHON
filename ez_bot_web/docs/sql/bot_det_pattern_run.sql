-- =====================================================================
-- 2026-12-28 파트 3 R3 — Rule 패턴 규칙(LOT 단위) 운전 1회 결과
--   운전 1회 = 작업 기록(bot_prc_work) 한 줄의 시작 ~ 종료. 운전이 끝나면 한 줄 INSERT (UPDATE 없음)
--   같은 운전(모델·LOT·시작 시각)은 유일 키로 한 번만 저장된다(서버 재시작·재실행에도 중복 없음).
--   기존 테이블은 바꾸지 않는다(추가만). 운영 DB 적용은 사람이 한다.
-- 되돌리기: DROP TABLE IF EXISTS ez_bot_mes.bot_det_pattern_run;
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_det_pattern_run (
  run_id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  model_id       BIGINT        NOT NULL COMMENT 'bot_ai_model.model_id (Rule 패턴 규칙)',
  target_id      VARCHAR(80)   NOT NULL COMMENT '판정 대상(모델의 PLC)',
  fac_code       VARCHAR(50)   NOT NULL COMMENT '설비',
  lot_no         VARCHAR(100)  NOT NULL COMMENT '작업 LOT (bot_prc_work.lot_no)',
  ptrn_code      VARCHAR(100)  NULL     COMMENT '패턴 코드',
  started_at     DATETIME      NOT NULL COMMENT '운전 시작 (work_strt)',
  ended_at       DATETIME      NOT NULL COMMENT '운전 종료 (work_end)',
  overall_level  VARCHAR(10)   NOT NULL COMMENT 'NORMAL / OBSERVE(주의) / CAUTION(경고) / WARNING(심각) / NOEVAL(평가 불가) / UNKNOWN(알 수 없는 패턴)',
  worst_item     VARCHAR(100)  NULL     COMMENT '최대 편차 항목',
  worst_dev      DOUBLE        NULL     COMMENT '최대 편차(부호 있음)',
  items_json     TEXT          NULL     COMMENT '항목별 [{label, unit, tol, target, maxDev, outMin, n}]',
  note           VARCHAR(300)  NULL     COMMENT '평가 불가 사유 등(사용자 문구)',
  alert_id       BIGINT        NULL     COMMENT '묶인 알림 (bot_det_alert.alert_id)',
  created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_det_pattern_run (model_id, lot_no, started_at),
  KEY ix_det_pattern_run_fac (fac_code, started_at),
  KEY ix_det_pattern_run_ptrn (ptrn_code, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='감지 Rule 패턴 규칙 — 운전 1회 결과(INSERT 전용)';
