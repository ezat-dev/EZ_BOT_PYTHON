-- =====================================================================
-- 지표 추천 지정 (2026-12-29 부스팅 6단계 A — 사용 지표 선택 보강)
--   · 추천 여부는 담당자가 지정합니다(모델·코드가 자동으로 정하지 않음). 화면의 "추천" 표시와 [추천 지표 선택]에 씁니다.
--   · 칸: ez_bot_mes.bot_ai_feature_master.recommend_yn (Y/N, 기본 N) — bot_ai_value_predict.sql [1]에서 추가한 칸입니다.
--   · 예측 종류별 추천: 시간 지표(source_type WORD/ALARM/BIT) = 문제 발생 예측, 배치 지표(source_type BATCH) = 값 예측.
--   · 운영 DB에는 담당자가 아래 목록을 정해서 직접 실행합니다.
-- =====================================================================

-- [예] 문제 발생 예측 — 편차 평균, 편차 변동폭을 추천으로 (2026-12-29 개발 DB에만 적용)
UPDATE ez_bot_mes.bot_ai_feature_master SET recommend_yn = 'Y'
 WHERE feature_code IN ('DEV_MEAN', 'DEV_STD');

-- 확인
-- SELECT feature_code, feature_name, source_type, collected_yn, recommend_yn
--   FROM ez_bot_mes.bot_ai_feature_master ORDER BY sort_no;

-- 되돌리기 (문제 발생 예측 지표의 추천을 모두 해제)
-- UPDATE ez_bot_mes.bot_ai_feature_master SET recommend_yn = 'N' WHERE source_type <> 'BATCH';
