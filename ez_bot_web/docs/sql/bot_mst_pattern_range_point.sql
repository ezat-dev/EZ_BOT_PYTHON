-- =====================================================================
-- bot_mst_pattern_range.point_code — 기준 범위 항목 ↔ 수집기 온도 주소(temp_point.code) 짝 (2026-12-07)
--
-- 온도·CP·속도 알람(ez_bot/app/core/notice.py)은 point_code 가 있으면 수집기 온도 주소의 "실시간" 현재값(PV)으로 판정한다.
--   (없으면 예전처럼 동기화된 bot_prc_temp.temp_val_NNN — 시간 단위 샘플 작업·수집기 이력에 매여 있음)
-- 화면: PLC관리 › 알람 관리 › 기타설정 › 범위↔온도 주소 (자동 채우기 미리 보기·저장, 하나씩 고치기)
-- 아래 UPDATE 는 2026-12-07 이름 맞추기 미리 보기 결과(22건 모두 맞음)다. 화면의 [이름으로 자동 채우기]와 같다.
-- 여러 번 실행해도 결과 같음 (MariaDB 10.2 ADD COLUMN IF NOT EXISTS).
-- 되돌리기: ALTER TABLE ez_bot_mes.bot_mst_pattern_range DROP COLUMN point_code;
-- =====================================================================
ALTER TABLE ez_bot_mes.bot_mst_pattern_range
  ADD COLUMN IF NOT EXISTS point_code VARCHAR(20) NULL COMMENT '수집기 온도 주소 코드 (temp_point.point_code, 예: Q1·CARB) — 있으면 실시간 PV 로 판정'
  AFTER temp_col;

-- 배치로 (BATCH-01)
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'CARB',   updated_by = 'point_seed' WHERE fac_code = 'BATCH-01' AND item = '침탄'     AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'DIFF',   updated_by = 'point_seed' WHERE fac_code = 'BATCH-01' AND item = '확산'     AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'CP',     updated_by = 'point_seed' WHERE fac_code = 'BATCH-01' AND item = 'CP'       AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'QUENCH', updated_by = 'point_seed' WHERE fac_code = 'BATCH-01' AND item = '소입유조' AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'TEMPER', updated_by = 'point_seed' WHERE fac_code = 'BATCH-01' AND item = '템퍼링'   AND point_code IS NULL;

-- 메시벨트로 (MESH-01)
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'Q1',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소입1존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'Q2',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소입2존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'Q3',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소입3존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'Q4',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소입4존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'Q5',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소입5존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'T1',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소려1존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'T2',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소려2존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'T3',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소려3존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'T4',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소려4존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'T5',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '소려5존'  AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'CP',   updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = 'CP'       AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'BELT', updated_by = 'point_seed' WHERE fac_code = 'MESH-01' AND item = '벨트속도' AND point_code IS NULL;

-- 공통연속로 (CONT-01)
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'HEAT', updated_by = 'point_seed' WHERE fac_code = 'CONT-01' AND item = '가열존' AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'CARB', updated_by = 'point_seed' WHERE fac_code = 'CONT-01' AND item = '침탄존' AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'DIFF', updated_by = 'point_seed' WHERE fac_code = 'CONT-01' AND item = '확산존' AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'CP',   updated_by = 'point_seed' WHERE fac_code = 'CONT-01' AND item = 'CP'     AND point_code IS NULL;
UPDATE ez_bot_mes.bot_mst_pattern_range SET point_code = 'WASH', updated_by = 'point_seed' WHERE fac_code = 'CONT-01' AND item = '세정조' AND point_code IS NULL;

-- 확인
SELECT fac_code, item, category, temp_col, point_code FROM ez_bot_mes.bot_mst_pattern_range ORDER BY fac_code, sort_order;
