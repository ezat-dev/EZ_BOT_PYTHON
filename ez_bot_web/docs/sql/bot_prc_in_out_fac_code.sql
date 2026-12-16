-- =====================================================================
-- bot_prc_in / bot_prc_out — 설비코드(fac_code) 추가 (2026-12-03)
--
-- 실적 동기화는 설비를 골라 실행하면 INSERT 에 fac_code 를 붙이는데(bot_prc_work 와 같은 방식),
-- 입고·출고 표에는 이 컬럼이 없어서 설비 없이만 동기화할 수 있었다.
-- 이제 입고·출고도 설비별로 동기화한다(매핑의 fac_code ← 원천 설비코드 컬럼은 bot_adm_mapping_fac 필터에만 쓰이고,
-- 저장값은 동기화할 때 고른 설비코드).
-- 여러 번 실행해도 결과 같음.
-- =====================================================================

SET @has := (SELECT COUNT(*) FROM information_schema.COLUMNS
              WHERE TABLE_SCHEMA = 'ez_bot_mes' AND TABLE_NAME = 'bot_prc_in' AND COLUMN_NAME = 'fac_code');
SET @sql := IF(@has = 0,
    'ALTER TABLE ez_bot_mes.bot_prc_in ADD COLUMN fac_code VARCHAR(50) NULL COMMENT ''설비코드'' AFTER in_code, ADD KEY idx_fac_code (fac_code)',
    'SELECT ''bot_prc_in.fac_code 이미 있음''');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SET @has := (SELECT COUNT(*) FROM information_schema.COLUMNS
              WHERE TABLE_SCHEMA = 'ez_bot_mes' AND TABLE_NAME = 'bot_prc_out' AND COLUMN_NAME = 'fac_code');
SET @sql := IF(@has = 0,
    'ALTER TABLE ez_bot_mes.bot_prc_out ADD COLUMN fac_code VARCHAR(50) NULL COMMENT ''설비코드'' AFTER out_code, ADD KEY idx_fac_code (fac_code)',
    'SELECT ''bot_prc_out.fac_code 이미 있음''');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- 샘플 MES(ez_bot_batch / ez_bot_mesh / ez_bot_cm)에서 이미 들어온 행 채우기 — 코드 접두어로 설비를 안다
--   입고 IB… / IM… / IC… , 출고 SB… / SM… / SC…  →  BATCH-01 / MESH-01 / CONT-01
UPDATE ez_bot_mes.bot_prc_in
   SET fac_code = CASE SUBSTRING(in_code, 2, 1) WHEN 'B' THEN 'BATCH-01' WHEN 'M' THEN 'MESH-01' WHEN 'C' THEN 'CONT-01' END
 WHERE fac_code IS NULL AND in_code REGEXP '^I[BMC][0-9]{4}-[0-9]{4}$';

UPDATE ez_bot_mes.bot_prc_out
   SET fac_code = CASE SUBSTRING(out_code, 2, 1) WHEN 'B' THEN 'BATCH-01' WHEN 'M' THEN 'MESH-01' WHEN 'C' THEN 'CONT-01' END
 WHERE fac_code IS NULL AND out_code REGEXP '^S[BMC][0-9]{4}-[0-9]{4}$';
