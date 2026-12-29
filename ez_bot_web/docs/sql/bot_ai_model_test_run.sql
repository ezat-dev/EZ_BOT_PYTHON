-- =====================================================================
-- 부스팅 테스트 실행 이력 (2026-12-29 후속 F1 — 사용자 승인 "추천대로")
--   · [테스트 실행]마다 1행을 추가합니다. 모델·버전·결과·알림 표에는 여전히 쓰지 않습니다(이 표에만 씀).
--   · 대상(target_id) + 예측 종류(pred_kind)별로 최근 30건만 남기고 오래된 행은 저장할 때 지웁니다(이 표만).
--   · 저장 전 등록 창의 테스트도 남도록 모델이 아니라 대상 기준으로 묶습니다(model_id 는 참고용, 비어 있을 수 있음).
--   · 개발 DB에는 2026-12-29 적용. 운영 DB에는 담당자가 실행합니다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_model_test_run (
    run_id        BIGINT       NOT NULL AUTO_INCREMENT COMMENT '테스트 실행 번호',
    target_id     VARCHAR(100) NOT NULL COMMENT '대상(온도 존 또는 제품×설비)',
    pred_kind     VARCHAR(10)  NOT NULL COMMENT '예측 종류(EVENT/VALUE)',
    model_id      BIGINT       NULL     COMMENT '수정 창에서 돌렸으면 그 모델 번호(참고용)',
    trained_yn    CHAR(1)      NOT NULL COMMENT '학습함 Y / 평가 불가 N',
    settings_json MEDIUMTEXT   NULL     COMMENT '그때의 입력(지표·예측 기간·학습 범위·설정값 등)',
    result_json   MEDIUMTEXT   NULL     COMMENT '결과(요약·기준 확률별 표·지표 사용 현황 — 화면 표시용 그대로)',
    eval_note     VARCHAR(500) NULL     COMMENT '평가 메모 또는 평가 불가 사유',
    elapsed_ms    INT          NULL     COMMENT '걸린 시간(ms)',
    created_by    VARCHAR(50)  NULL     COMMENT '실행한 사람',
    created_at    DATETIME     NOT NULL COMMENT '실행 시각',
    PRIMARY KEY (run_id),
    KEY idx_test_run_target (target_id, pred_kind, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='추론모델 테스트 실행 이력';

-- 확인
-- SELECT run_id, target_id, pred_kind, trained_yn, eval_note, created_by, created_at
--   FROM ez_bot_mes.bot_ai_model_test_run ORDER BY created_at DESC LIMIT 50;

-- 되돌리기(표 삭제 — 이력도 함께 사라집니다)
-- DROP TABLE ez_bot_mes.bot_ai_model_test_run;
