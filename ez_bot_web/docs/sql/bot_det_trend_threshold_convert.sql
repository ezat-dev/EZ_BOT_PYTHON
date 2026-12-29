-- =====================================================================
-- 추세 모델 알림 기준 변환 (2026-12-24)
--   새 기준: 단계마다 "도달 예상 N시간 이하" 하나 = compare_op '<=' , th_value N
--   3단계 모두 필수, 0 < 심각(WARNING) < 경고(CAUTION) < 주의(OBSERVE)
--   ⚠️ 운영 DB 에서는 직접 실행하지 말고, 1) 확인 → 2) 담당자 검토 → 3) 화면에서 모델을 열어 다시 저장하는 것을 권장한다.
--      (화면 저장은 서버 검증을 거치고 변경 이력이 남는다. 아래 UPDATE 는 검증·이력이 없다.)
-- =====================================================================

-- 1) 확인: 새 규칙에 안 맞는 추세 모델 알림 기준 (비교가 '<=' 가 아니거나 0 이하)
SELECT m.model_id, m.model_name, t.level_code, t.compare_op, t.th_value
  FROM ez_bot_mes.bot_ai_model m
  JOIN ez_bot_mes.bot_ai_model_threshold t ON t.model_id = m.model_id
 WHERE m.det_yn = 'Y' AND m.algo_type = 'TREND'
   AND (t.compare_op IS NULL OR t.compare_op <> '<=' OR t.th_value IS NULL OR t.th_value <= 0)
 ORDER BY m.model_id, t.level_code;

-- 2) 확인: 3단계가 다 있지 않은 추세 모델 (빠진 단계는 화면에서 넣어야 함)
SELECT m.model_id, m.model_name, COUNT(t.level_code) AS level_cnt,
       GROUP_CONCAT(CONCAT(t.level_code, ' ', t.compare_op, ' ', t.th_value) ORDER BY t.level_code SEPARATOR ', ') AS now_rule
  FROM ez_bot_mes.bot_ai_model m
  LEFT JOIN ez_bot_mes.bot_ai_model_threshold t ON t.model_id = m.model_id AND t.compare_op IS NOT NULL
 WHERE m.det_yn = 'Y' AND m.algo_type = 'TREND' AND m.del_yn = 'N'
 GROUP BY m.model_id, m.model_name
HAVING COUNT(t.level_code) < 3;

-- 3) 변환(선택): '<' 는 같은 뜻의 '<=' 로만 바꾼다. '>' '>=' 처럼 뜻이 반대인 것은 자동으로 바꾸지 않는다(사람이 판단).
-- UPDATE ez_bot_mes.bot_ai_model_threshold t
--   JOIN ez_bot_mes.bot_ai_model m ON m.model_id = t.model_id
--    SET t.compare_op = '<='
--  WHERE m.det_yn = 'Y' AND m.algo_type = 'TREND' AND t.compare_op = '<';

-- 4) 되돌리기: 3) 을 실행하기 전에 아래로 백업해 두고, 필요하면 백업에서 되돌린다.
-- CREATE TABLE ez_bot_mes.bot_ai_model_threshold_bak_20261224 AS
--   SELECT t.* FROM ez_bot_mes.bot_ai_model_threshold t JOIN ez_bot_mes.bot_ai_model m ON m.model_id = t.model_id
--    WHERE m.det_yn = 'Y' AND m.algo_type = 'TREND';
-- UPDATE ez_bot_mes.bot_ai_model_threshold t JOIN ez_bot_mes.bot_ai_model_threshold_bak_20261224 b
--     ON b.model_id = t.model_id AND b.level_code = t.level_code
--    SET t.compare_op = b.compare_op, t.th_value = b.th_value;
