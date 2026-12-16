-- =====================================================================
-- 알람 사전 경고 정의표 — EZ BigData 수집기를 시계열 출처로 (2026-11-28)
--   plc_code  : 값을 읽을 PLC (bot_adm_plc.plc_code = 수집기 PLC 코드, 예: BATCH-01-ACF)
--               pv_tag / sp_tag 는 이 PLC의 디바이스 주소(예: D2)로 쓴다.
--   alarm_tag : 이 규칙이 미리 알리려는 알람의 수집기 ALARM 태그 주소(예: M601)
--               — 빈도 규칙(FREQ)의 발생 이력, 백테스트의 정답(실제 알람)으로 쓴다.
-- 비어 있으면 예전 방식(2420M001 등, bot_prc_alarm 이력) 그대로다.
-- =====================================================================
ALTER TABLE ez_bot_mes.bot_adm_alarm_rule
  ADD COLUMN plc_code VARCHAR(50) NULL COMMENT '값 출처 PLC (bot_adm_plc.plc_code, 수집기 PLC 코드)' AFTER fac_code,
  ADD COLUMN alarm_tag VARCHAR(30) NULL COMMENT '대상 알람의 수집기 ALARM 태그 주소 (FREQ 발생 이력·백테스트 정답)' AFTER sp_tag;
