-- =====================================================================
-- 비교 크기(compare_size) 추가 — ez_bot_mes
--   LD=/AND>(16비트) · LDD>(32비트) · ANDE<(실수) · LD$=(문자열)를 구분해 저장한다.
--   값: W = 16비트 워드, D = 32비트 더블워드, E = 실수, $ = 문자열 (비교 역할/COMPARE 노드만, 나머지는 NULL)
--   적용 뒤 PLC·래더 업로드 화면에서 [전체 다시 파싱]을 하면 기존 조건트리에도 채워진다.
-- ※ 192.168.1.19에는 2026-10-06에 적용함. 새 환경은 bot_adm_plc_ladder.sql에 이미 들어 있다.
-- =====================================================================

ALTER TABLE ez_bot_mes.bot_adm_plc_instruction
  ADD COLUMN compare_size VARCHAR(1) NULL COMMENT '비교 크기 (W 16비트 / D 32비트 / E 실수 / $ 문자열) — 비교 역할' AFTER compare_op;

ALTER TABLE ez_bot_mes.bot_adm_plc_condition_node
  ADD COLUMN compare_size VARCHAR(1) NULL COMMENT 'W / D / E / $ (COMPARE만)' AFTER compare_op;

-- 사전의 비교 명령에 크기를 채운다(명령 이름: LD|AND|OR + [D|E|$] + 연산자)
UPDATE ez_bot_mes.bot_adm_plc_instruction
   SET compare_size = CASE
         WHEN instr REGEXP '^(LD|AND|OR)D(=|<|>)' THEN 'D'
         WHEN instr REGEXP '^(LD|AND|OR)E(=|<|>)' THEN 'E'
         WHEN instr REGEXP '^(LD|AND|OR)[$](=|<|>)' THEN '$'
         ELSE 'W' END
 WHERE role IN ('COMPARE_LOAD', 'COMPARE_AND', 'COMPARE_OR');
