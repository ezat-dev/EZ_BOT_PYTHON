-- =====================================================================
-- 알람 사전 경고 정의표 (ez_bot_mes) — 설계: ez_bot_master/md/alarm-early-warning.md
--   알람 ↔ 감시 태그 ↔ 한계·지속시간 ↔ 예측 파라미터. 판정 코드: ez_bot/app/core/alarm_risk.py
--
--   · 행 = 설비 + 알람명. 알람명은 bot_prc_alarm.alarm_nm 과 같은 값(공백·유니코드 정규화 후 비교 — 반복알람과 같은 규칙).
--   · rule_type
--       UPPER    pv 가 limit_value 를 넘으면 알람 (상한 접근을 미리 본다)
--       LOWER    pv 가 limit_value 아래로 내려가면 알람
--       DEV_HIGH pv 가 설정값(sp) + dev_limit 를 넘으면 알람
--       DEV_LOW  pv 가 설정값(sp) - dev_limit 아래로 내려가면 알람
--       FREQ     아날로그 신호가 없는 알람 — 발생 빈도·간격으로만 "주의"를 낸다(경고는 내지 않음)
--   · pv_tag / sp_tag : 시계열 DB 의 태그 키(측정값/필드). 출처(InfluxDB, 사내 수집 시스템 …)와 무관한 이름.
--   · status: DRAFT(초안 — 판정에 쓰지 않음) / CONFIRMED(확정 — 판정에 씀) / OFF(사용 안 함)
--     ⚠️ 모르는 값은 비워 둔다. 후보는 note 에만 적는다(미확정 값을 추정해서 판정에 쓰지 않는다).
--   · 파라미터 칸이 NULL 이면 alarm_risk.DEFAULTS 를 쓴다.
-- ※ 192.168.1.19 에는 2026-11-26 이 정의로 만들었다. 새 환경에서만 실행한다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_alarm_rule (
  id              BIGINT        NOT NULL AUTO_INCREMENT,
  fac_code        VARCHAR(20)   NOT NULL COMMENT '설비코드',
  alarm_nm        VARCHAR(200)  NOT NULL COMMENT '알람명 (bot_prc_alarm.alarm_nm)',
  rule_type       VARCHAR(10)   NOT NULL COMMENT 'UPPER / LOWER / DEV_HIGH / DEV_LOW / FREQ',
  pv_tag          VARCHAR(200)  NULL     COMMENT '감시 태그(현재값) — 시계열 DB 태그 키',
  sp_tag          VARCHAR(200)  NULL     COMMENT '설정값 태그 (DEV_* 규칙)',
  limit_value     DOUBLE        NULL     COMMENT '절대 한계값 (UPPER/LOWER)',
  dev_limit       DOUBLE        NULL     COMMENT '설정값 대비 허용 편차 (DEV_*)',
  unit            VARCHAR(20)   NULL     COMMENT '단위 (℃ …)',
  hold_sec        INT           NULL     COMMENT '알람 조건 지속시간(초) — 래더 타이머 설정값',
  lookback_min    INT           NULL     COMMENT '기울기를 보는 창(분), 기본 30',
  smooth_n        INT           NULL     COMMENT '중앙값 필터 창(점 수), 기본 5',
  lead_min        INT           NULL     COMMENT '이 시간 안에 한계 도달 예상이면 경고(분), 기본 15',
  watch_frac      DOUBLE        NULL     COMMENT '허용 편차의 이 비율 이상이면 주의, 기본 0.5',
  max_gap_sec     INT           NULL     COMMENT '직전 값 이어 채우기 최대 간격(초), 기본 180',
  min_coverage    DOUBLE        NULL     COMMENT '창 안 값 있는 비율 하한, 기본 0.8',
  freq_window_h   INT           NULL     COMMENT 'FREQ: 최근 몇 시간, 기본 24',
  freq_threshold  INT           NULL     COMMENT 'FREQ: 반복 기준 횟수, 기본 3',
  status          VARCHAR(10)   NOT NULL DEFAULT 'DRAFT' COMMENT 'DRAFT / CONFIRMED / OFF',
  source          VARCHAR(20)   NULL     COMMENT '초안 출처 (REPEATED_ALARM, LADDER, MANUAL …)',
  note            VARCHAR(1000) NULL     COMMENT '확인 필요 사항·후보 태그 메모',
  updated_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by      VARCHAR(20)   NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_alarm_rule (fac_code, alarm_nm)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='알람 사전 경고 정의표';

-- 초안 — 반복알람으로 저장된 4종(bot_adm_alarm_manual_cache) × 설비 2곳. 모두 DRAFT, 태그·한계는 비움.
INSERT INTO ez_bot_mes.bot_adm_alarm_rule (fac_code, alarm_nm, rule_type, unit, status, source, note, updated_by)
SELECT s.fac_code, s.alarm_nm, s.rule_type, s.unit, 'DRAFT', 'REPEATED_ALARM', s.note, 'system'
FROM (
  SELECT '2420M001' AS fac_code, '침탄1실 온도 저하' AS alarm_nm, 'DEV_LOW' AS rule_type, '℃' AS unit,
         '(확인 필요) 후보: ez_scada.tb_temp_tag BCF_n_CT_PV / CT_SP. 1실·2실 태그 구분, 설비(BCFn) 대응, 허용 편차, 래더 타이머 지속시간' AS note
  UNION ALL SELECT '2420M001', '침탄2실 온도 저하', 'DEV_LOW', '℃',
         '(확인 필요) 후보: BCF_n_CT_PV / CT_SP. 1실·2실 태그 구분, 설비 대응, 허용 편차, 지속시간'
  UNION ALL SELECT '2420M001', '유조 과열 이상', 'UPPER', '℃',
         '(확인 필요) 후보: BCF_n_UJ_PV (유조 온도) — 상한값 또는 UJ_SP 대비 편차(DEV_HIGH)인지, 지속시간'
  UNION ALL SELECT '2420M001', '입구배기 파이로트 실화이상', 'FREQ', NULL,
         '아날로그 신호 없음(화염 검지 비트) — 빈도·간격 규칙. 반복 기준 횟수·창 확인'
  UNION ALL SELECT '2420M011', '침탄1실 온도 저하', 'DEV_LOW', '℃',
         '(확인 필요) 후보: BCF_n_CT_PV / CT_SP. 1실·2실 태그 구분, 설비 대응, 허용 편차, 지속시간'
  UNION ALL SELECT '2420M011', '침탄2실 온도 저하', 'DEV_LOW', '℃',
         '(확인 필요) 후보: BCF_n_CT_PV / CT_SP. 1실·2실 태그 구분, 설비 대응, 허용 편차, 지속시간'
  UNION ALL SELECT '2420M011', '유조 과열 이상', 'UPPER', '℃',
         '(확인 필요) 후보: BCF_n_UJ_PV (유조 온도) — 상한값 또는 UJ_SP 대비 편차(DEV_HIGH)인지, 지속시간'
  UNION ALL SELECT '2420M011', '입구배기 파이로트 실화이상', 'FREQ', NULL,
         '아날로그 신호 없음(화염 검지 비트) — 빈도·간격 규칙. 반복 기준 횟수·창 확인'
) s
WHERE NOT EXISTS (SELECT 1 FROM ez_bot_mes.bot_adm_alarm_rule r WHERE r.fac_code = s.fac_code AND r.alarm_nm = s.alarm_nm);
