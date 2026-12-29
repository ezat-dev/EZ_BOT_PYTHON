-- =====================================================================
-- 지표 정의 관리 화면 (2026-12-29 후속 F4 — 사용자 승인 "추천대로")
--   · 추론모델관리 > 지표 정의 화면에서 이름·설명·추천 여부·순서를 고칩니다(코드·수집 여부·출처·집계 방식은 읽기 전용).
--   · 고친 내용은 아래 변경 이력 표에 한 칸씩 남깁니다(추가만, 고치거나 지우지 않음).
--   · 대상: ez_bot_mes.bot_ai_feature_master (이 프로젝트가 만든 표 — 기존 알람·비가동·경도 표는 건드리지 않음)
--   · 개발 DB에는 2026-12-29 적용. 운영 DB에는 담당자가 실행합니다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_ai_feature_audit (
    audit_id      BIGINT       NOT NULL AUTO_INCREMENT COMMENT '변경 이력 번호',
    feature_code  VARCHAR(50)  NOT NULL COMMENT '지표 코드(bot_ai_feature_master.feature_code)',
    field_name    VARCHAR(30)  NOT NULL COMMENT '바뀐 칸: feature_name / description / recommend_yn / sort_no',
    before_value  VARCHAR(300) NULL     COMMENT '바꾸기 전 값',
    after_value   VARCHAR(300) NULL     COMMENT '바꾼 뒤 값',
    changed_by    VARCHAR(50)  NULL     COMMENT '바꾼 사람(로그인 ID)',
    changed_at    DATETIME     NOT NULL COMMENT '바꾼 시각',
    PRIMARY KEY (audit_id),
    KEY idx_feature_audit_code (feature_code, changed_at),
    KEY idx_feature_audit_time (changed_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='추론모델 지표 정의 변경 이력';

-- 확인
-- SELECT * FROM ez_bot_mes.bot_ai_feature_audit ORDER BY changed_at DESC LIMIT 50;

-- 되돌리기(표 삭제 — 이력도 함께 사라집니다)
-- DROP TABLE ez_bot_mes.bot_ai_feature_audit;
