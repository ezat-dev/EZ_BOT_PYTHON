-- =====================================================================
-- 신호의 "ON일 때 의미" (2026-11-30) — 관리자 확정 값
--   FAULT  : ON이면 이상 (트립·과부하·알람 …)
--   NORMAL : ON이면 정상 동작 (운전·RUN·ON …)
--   NONE   : 판정 안 함 (버튼·스위치, 설비마다 뜻이 갈리는 신호)
--   NULL   : 관리자 미확정 — 챗봇은 자동 판정(수집기 알람 태그 > 코멘트 낱말 > 래더 사용 형태)을 쓴다
-- 자동 판정 규칙: ez_bot/app/core/signal_meaning.py · 관리 화면: PLC관리 › 신호 의미 관리
-- 코멘트 업로드(ON DUPLICATE KEY UPDATE comment)는 이 열을 건드리지 않는다.
-- =====================================================================
ALTER TABLE ez_bot_mes.bot_adm_plc_device_comment
  ADD COLUMN on_meaning    VARCHAR(10) NULL COMMENT 'ON일 때 의미(관리자 확정): FAULT / NORMAL / NONE' AFTER comment,
  ADD COLUMN on_meaning_by VARCHAR(20) NULL COMMENT '확정한 사람' AFTER on_meaning,
  ADD COLUMN on_meaning_at DATETIME    NULL COMMENT '확정 시각' AFTER on_meaning_by;
