-- =====================================================================
-- 빅데이터 수집기(EZ BigData, 192.168.1.102:8090) 설비 3개를 이지봇 설비로 추가 (2026-11-27)
--   설비코드 = 수집기 unit code 그대로 (MESH-01 / BATCH-01 / CONT-01) — 수집기 hierarchy 와 짝을 맞춘다.
--   기존 설비(침탄로 1~12호 등)는 건드리지 않는다. 이미 있으면 넣지 않는다.
-- ※ 192.168.1.19 에는 2026-11-27 에 넣었다.
-- =====================================================================
INSERT INTO ez_bot_mes.bot_mst_facility (fac_code, fac_name, fac_type, fac_no, sort_order, use_yn, created_by)
SELECT s.fac_code, s.fac_name, s.fac_type, s.fac_no, s.sort_order, 'Y', 'system'
FROM (
  SELECT 'MESH-01' AS fac_code, '메시벨트로 1호기' AS fac_name, '메시벨트로' AS fac_type, '1호기' AS fac_no, 13 AS sort_order
  UNION ALL SELECT 'BATCH-01', '배치로 1호기', '배치로', '1호기', 14
  UNION ALL SELECT 'CONT-01', '공통연속로 1호기', '공통연속로', '1호기', 15
) s
WHERE NOT EXISTS (SELECT 1 FROM ez_bot_mes.bot_mst_facility f WHERE f.fac_code = s.fac_code);
