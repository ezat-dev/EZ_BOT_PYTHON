-- =====================================================================
-- 연동 출처 일원화 (2026-11-28) — "ez_scada 가 항상 같은 서버에 있다"는 가정 없애기
--
-- 1) bot_adm_source 를 모든 외부 연동의 출처 목록으로 넓힌다.
--    source_kind  : MES_DB(MES 이력 동기화) / SCADA_DB(SCADA 태그 정의·실시간) / PLC_API(C# PLC 게이트웨이 목록) / BIGDATA_API(수집기)
--    db_schema    : 실제 스키마 이름. "같은 서버" 출처는 이 이름을 앞에 붙여 조회한다(없으면 src_db — 예전 방식).
--                   출처 키(src_db)와 스키마 이름을 분리한다(예: 키 ez_scada_global → 스키마 ez_scada).
--    cred_env_key : 계정·비밀번호는 표에 두지 않고 .env(ez_bot/.env 또는 실행 환경변수)에서 읽는다.
--                   DB 출처 → {KEY}_USERNAME / {KEY}_PASSWORD,  API 출처 → {KEY}_API_KEY
--    api_base_url : API 출처 주소(수집기, SCADA 실시간 poll API, C# PLC API)
--    ※ db_username / db_password 열은 옮긴 뒤 비운다(호환 때문에 열은 남겨 둠, 화면에서 더 이상 저장하지 않음).
-- 2) bot_adm_fac_source : 설비별 기능 출처. 지금은 REALTIME(설비상태조회: 알람·온도)만.
--    src_db 가 NONE 이거나 행이 없으면 "연결된 실시간 데이터 없음"으로 안내한다.
-- 3) 테스트 현재값 표(ez_scada.tb_plc_device_value)를 ez_bot_mes.bot_adm_plc_test_value 로 옮긴다.
-- 이관(비밀값 .env 이동 포함)은 ez_bot> python -m tools.migrate_sources 로 한다.
-- =====================================================================
ALTER TABLE ez_bot_mes.bot_adm_source
  ADD COLUMN source_kind  VARCHAR(20)  NOT NULL DEFAULT 'MES_DB' COMMENT 'MES_DB / SCADA_DB / PLC_API / BIGDATA_API' AFTER src_label,
  ADD COLUMN db_schema    VARCHAR(64)  NULL COMMENT '실제 스키마 이름 (같은 서버 조회 시 앞에 붙임)' AFTER db_name,
  ADD COLUMN cred_env_key VARCHAR(64)  NULL COMMENT '.env 키 접두어 — {KEY}_USERNAME/{KEY}_PASSWORD 또는 {KEY}_API_KEY' AFTER db_type,
  ADD COLUMN api_base_url VARCHAR(200) NULL COMMENT 'API 출처 주소 (수집기·SCADA poll·C# PLC API)' AFTER cred_env_key;

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_fac_source (
  fac_code   VARCHAR(50) NOT NULL COMMENT '설비 (bot_mst_facility.fac_code)',
  func_code  VARCHAR(20) NOT NULL COMMENT '기능: REALTIME(설비상태조회)',
  src_db     VARCHAR(50) NOT NULL COMMENT '출처 (bot_adm_source.src_db) 또는 NONE',
  use_yn     CHAR(1)     NOT NULL DEFAULT 'Y',
  note       VARCHAR(200) NULL,
  updated_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by VARCHAR(20) NULL,
  PRIMARY KEY (fac_code, func_code)
) COMMENT '설비별 기능 출처 (2026-11-28)';

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_plc_test_value (
  plc_code   VARCHAR(50)   NOT NULL,
  device     VARCHAR(20)   NOT NULL,
  value      DECIMAL(18,4) NULL,
  updated_at DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by VARCHAR(20)   NULL,
  PRIMARY KEY (plc_code, device)
) COMMENT 'PLC 래더 화면 테스트 현재값 (옛 ez_scada.tb_plc_device_value)';

-- (2026-11-29) 동기화 이력에 설비 기록 — 동기화 스케줄 화면의 설비별 결과
ALTER TABLE ez_bot_mes.bot_adm_sync_log ADD COLUMN fac_code VARCHAR(50) NULL COMMENT '설비 (2026-11-29 부터 기록)' AFTER src_db;
