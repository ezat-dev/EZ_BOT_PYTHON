-- =====================================================================
-- 샘플 MES 스키마 DDL (자동차 볼트 열처리 회사, 가상 데이터) — 2026-12-02
--
-- 같은 구조를 세 스키마에 만든다 (192.168.1.101, MariaDB 10.2):
--   ez_bot_batch ↔ 챗봇 설비 BATCH-01 (배치로 1호기)
--   ez_bot_mesh  ↔ 챗봇 설비 MESH-01  (메시벨트로 1호기)
--   ez_bot_cm    ↔ 챗봇 설비 CONT-01  (공통연속로 1호기)
--
-- 이 파일에는 스키마 이름을 쓰지 않는다. build_sample_mes.py 가
--   CREATE SCHEMA IF NOT EXISTS <스키마> DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
-- 를 실행한 뒤 그 스키마에 접속해서 아래 문장을 차례로 실행한다(다시 실행하면 표를 지우고 새로 만든다).
-- 손으로 실행할 때도 반드시 먼저  USE ez_bot_batch;  (또는 mesh / cm) 를 하고 실행할 것.
--
-- ⚠️ 2026-12-22 표 이름 변경: 실제 표는 스키마마다 접두어+대분류 이름이다(app/core/mes_tables.py).
--   예) tb_pattern → mesh_mst_pattern / batch_mst_pattern / comm_mst_pattern,  vw_bot_hardness → mesh_vw_hardness
--   이 파일의 tb_*·vw_bot_* 는 "논리 이름"이고, build_sample_mes.py 가 실행 직전에 실제 이름으로 바꾼다.
--   손으로 실행하면 예전 이름으로 만들어지므로 반드시 build_sample_mes.py 로 실행할 것.
--
-- 이름 규칙: tb_ 접두어 + 짧은 영문(…_cd 코드, …_nm 이름, …_dt 일시) — 챗봇 DB(bot_*)와 일부러 다르게.
-- ⚠️ tb_temp_log 의 snapshot_id / record_time 이름은 바꾸지 말 것
--    (챗봇 관리포털 온도 동기화가 이 두 컬럼 이름을 고정으로 읽는다).
-- ⚠️ 동기화 정렬이 updated_at 을 먼저 찾으므로 원천 표에는 updated_at 대신 upd_dt 를 쓴다.
-- =====================================================================

DROP VIEW IF EXISTS vw_bot_work_order;
DROP VIEW IF EXISTS vw_bot_hardness;
DROP VIEW IF EXISTS vw_bot_receipt;
DROP VIEW IF EXISTS vw_bot_shipment;
DROP TABLE IF EXISTS tb_hardness_inspect;
DROP TABLE IF EXISTS tb_alarm_log;
DROP TABLE IF EXISTS tb_alarm_master;
DROP TABLE IF EXISTS tb_temp_log;
DROP TABLE IF EXISTS tb_collect_tag;
DROP TABLE IF EXISTS tb_shipment;
DROP TABLE IF EXISTS tb_work_order;
DROP TABLE IF EXISTS tb_receipt;
DROP TABLE IF EXISTS tb_pattern;
DROP TABLE IF EXISTS tb_product;
DROP TABLE IF EXISTS tb_customer;
DROP TABLE IF EXISTS tb_equipment;
DROP TABLE IF EXISTS tb_user;

CREATE TABLE tb_user (
  user_id     VARCHAR(20)  NOT NULL COMMENT '사용자ID(사번)',
  emp_no      VARCHAR(14)  NOT NULL COMMENT '사원번호',
  user_nm     VARCHAR(20)  NOT NULL COMMENT '사용자명',
  dept_nm     VARCHAR(20)  NULL     COMMENT '부서명',
  duty_nm     VARCHAR(20)  NULL     COMMENT '직책명',
  phone_no    VARCHAR(20)  NULL     COMMENT '연락처(가상)',
  hire_dt     DATE         NULL     COMMENT '입사일',
  use_yn      CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT '사용여부(Y/N)',
  reg_dt      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt      DATETIME     NULL     COMMENT '수정일시',
  PRIMARY KEY (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='사용자';

CREATE TABLE tb_equipment (
  equip_cd    VARCHAR(20)  NOT NULL COMMENT '설비코드 (챗봇 bot_mst_facility.fac_code 와 같은 코드)',
  equip_nm    VARCHAR(50)  NOT NULL COMMENT '설비명',
  equip_type  VARCHAR(20)  NOT NULL COMMENT '설비유형 (배치로/메시벨트로/공통연속로)',
  zone_cnt    INT          NULL     COMMENT '존(구역) 수',
  zone_desc   VARCHAR(200) NULL     COMMENT '존 구성 설명',
  capa_kg_h   DECIMAL(8,1) NULL     COMMENT '시간당 처리능력(kg/h) 또는 1회 장입량(kg, 배치로)',
  plc_codes   VARCHAR(100) NULL     COMMENT '연결 PLC 코드 (수집기 기준, 콤마 구분)',
  maker_nm    VARCHAR(50)  NULL     COMMENT '제작사(가상)',
  install_dt  DATE         NULL     COMMENT '설치일',
  use_yn      CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT '사용여부(Y/N)',
  reg_dt      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt      DATETIME     NULL     COMMENT '수정일시',
  PRIMARY KEY (equip_cd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='설비';

CREATE TABLE tb_customer (
  cust_cd     INT          NOT NULL COMMENT '거래처코드 (숫자)',
  cust_nm     VARCHAR(50)  NOT NULL COMMENT '거래처명 (가상 회사)',
  biz_no      VARCHAR(12)  NULL     COMMENT '사업자번호(가상)',
  ceo_nm      VARCHAR(20)  NULL     COMMENT '대표자명(가상)',
  addr        VARCHAR(100) NULL     COMMENT '주소(가상)',
  tel_no      VARCHAR(20)  NULL     COMMENT '전화번호(가상)',
  use_yn      CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT '사용여부(Y/N)',
  reg_dt      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt      DATETIME     NULL     COMMENT '수정일시',
  PRIMARY KEY (cust_cd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='거래처';

CREATE TABLE tb_product (
  prod_cd        VARCHAR(20)  NOT NULL COMMENT '제품코드',
  prod_nm        VARCHAR(100) NOT NULL COMMENT '제품명',
  cust_cd        INT          NOT NULL COMMENT '거래처코드 (tb_customer)',
  cust_part_no   VARCHAR(30)  NULL     COMMENT '고객 품번',
  bolt_type      VARCHAR(20)  NOT NULL COMMENT '볼트 종류 (플랜지볼트/육각볼트)',
  spec           VARCHAR(50)  NOT NULL COMMENT '규격 (호칭×피치×길이)',
  size_cd        VARCHAR(5)   NOT NULL COMMENT '호칭경 (M8~M16)',
  grade          VARCHAR(10)  NOT NULL COMMENT '강도 등급 (10.9 / 12.9)',
  material       VARCHAR(20)  NOT NULL COMMENT '재질 (SCM435 / SWCH45K / 10B21)',
  treat_type     VARCHAR(20)  NOT NULL COMMENT '열처리 구분 (침탄소입 / 조질(QT))',
  unit_wt_g      DECIMAL(8,1) NOT NULL COMMENT '단중(g/EA)',
  surf_hrc_min   DECIMAL(4,1) NOT NULL COMMENT '표면경도 기준 하한 (HRC)',
  surf_hrc_max   DECIMAL(4,1) NOT NULL COMMENT '표면경도 기준 상한 (HRC)',
  core_hrc_min   DECIMAL(4,1) NOT NULL COMMENT '심부경도 기준 하한 (HRC)',
  core_hrc_max   DECIMAL(4,1) NOT NULL COMMENT '심부경도 기준 상한 (HRC)',
  ecd_min_mm     DECIMAL(4,2) NULL     COMMENT '유효경화깊이 기준 하한 (mm, 550HV) — 침탄품만',
  ecd_max_mm     DECIMAL(4,2) NULL     COMMENT '유효경화깊이 기준 상한 (mm, 550HV) — 침탄품만',
  surf_spec_txt  VARCHAR(50)  NULL     COMMENT '표면경도 기준 (표시용 문자열)',
  core_spec_txt  VARCHAR(50)  NULL     COMMENT '심부경도 기준 (표시용 문자열)',
  ecd_spec_txt   VARCHAR(50)  NULL     COMMENT '유효경화깊이 기준 (표시용 문자열)',
  use_yn         CHAR(1)      NOT NULL DEFAULT 'Y' COMMENT '사용여부(Y/N)',
  reg_dt         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt         DATETIME     NULL     COMMENT '수정일시',
  PRIMARY KEY (prod_cd),
  KEY idx_prod_cust (cust_cd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='제품 (볼트 사양·경도 기준)';

CREATE TABLE tb_pattern (
  ptrn_cd          VARCHAR(20)   NOT NULL COMMENT '열처리 패턴코드',
  ptrn_nm          VARCHAR(100)  NOT NULL COMMENT '패턴명',
  prod_cd          VARCHAR(20)   NOT NULL COMMENT '제품코드 (tb_product)',
  equip_cd         VARCHAR(20)   NOT NULL COMMENT '설비코드 (tb_equipment)',
  heat_temp        DECIMAL(6,1)  NULL COMMENT '가열(메시벨트로 소입1존 / 연속로 가열존) 온도 (℃)',
  heat_time_min    INT           NULL COMMENT '가열 시간 (분)',
  carb_temp        DECIMAL(6,1)  NULL COMMENT '침탄 온도 (℃)',
  carb_time_min    INT           NULL COMMENT '침탄 시간 (분)',
  carb_cp          DECIMAL(4,2)  NULL COMMENT '침탄 CP (%C)',
  diff_temp        DECIMAL(6,1)  NULL COMMENT '확산 온도 (℃)',
  diff_time_min    INT           NULL COMMENT '확산 시간 (분)',
  diff_cp          DECIMAL(4,2)  NULL COMMENT '확산 CP (%C)',
  atm_cp           DECIMAL(4,2)  NULL COMMENT '분위기 CP (%C, 조질 탈탄방지)',
  quench_temp      DECIMAL(6,1)  NULL COMMENT '소입(메시벨트로 소입2존) 온도 (℃)',
  quench_z3_temp   DECIMAL(6,1)  NULL COMMENT '소입3존 온도 (℃, 메시벨트로)',
  quench_z4_temp   DECIMAL(6,1)  NULL COMMENT '소입4존 온도 (℃, 메시벨트로)',
  quench_z5_temp   DECIMAL(6,1)  NULL COMMENT '소입5존 온도 (℃, 메시벨트로)',
  quench_oil_temp  DECIMAL(6,1)  NULL COMMENT '소입유 온도 (℃)',
  temper_temp      DECIMAL(6,1)  NULL COMMENT '템퍼링(소려, 메시벨트로는 소려1존) 온도 (℃)',
  temper_z2_temp   DECIMAL(6,1)  NULL COMMENT '소려2존 온도 (℃, 메시벨트로)',
  temper_z3_temp   DECIMAL(6,1)  NULL COMMENT '소려3존 온도 (℃, 메시벨트로)',
  temper_z4_temp   DECIMAL(6,1)  NULL COMMENT '소려4존 온도 (℃, 메시벨트로)',
  temper_z5_temp   DECIMAL(6,1)  NULL COMMENT '소려5존 온도 (℃, 메시벨트로)',
  temper_time_min  INT           NULL COMMENT '템퍼링(소려) 시간 (분)',
  belt_speed       DECIMAL(6,1)  NULL COMMENT '메시벨트 소입속도 (Hz)',
  temper_speed     DECIMAL(7,2)  NULL COMMENT '메시벨트 소려속도 (Hz)',
  agit_speed       DECIMAL(7,2)  NULL COMMENT '교반기 속도 (Hz)',
  wash_temp        DECIMAL(6,1)  NULL COMMENT '세정조 온도 (℃)',
  cycle_min        INT           NULL COMMENT '총 사이클/택트 (분)',
  -- 기준 범위 (2026-12-07): 절대 하한·상한 — 챗봇 온도·CP·속도 알람 기준 (설비마다 판정 항목만 값, 그 밖 NULL)
  heat_temp_lo     DECIMAL(6,1)  NULL COMMENT '가열(메시벨트로 소입1존 / 연속로 가열존) 온도 하한 (℃)',
  heat_temp_hi     DECIMAL(6,1)  NULL COMMENT '가열(메시벨트로 소입1존 / 연속로 가열존) 온도 상한 (℃)',
  carb_temp_lo     DECIMAL(6,1)  NULL COMMENT '침탄(침탄존) 온도 하한 (℃)',
  carb_temp_hi     DECIMAL(6,1)  NULL COMMENT '침탄(침탄존) 온도 상한 (℃)',
  carb_cp_lo       DECIMAL(4,2)  NULL COMMENT '침탄 CP 하한 (%C)',
  carb_cp_hi       DECIMAL(4,2)  NULL COMMENT '침탄 CP 상한 (%C)',
  diff_temp_lo     DECIMAL(6,1)  NULL COMMENT '확산(확산존) 온도 하한 (℃)',
  diff_temp_hi     DECIMAL(6,1)  NULL COMMENT '확산(확산존) 온도 상한 (℃)',
  atm_cp_lo        DECIMAL(4,2)  NULL COMMENT '분위기 CP 하한 (%C)',
  atm_cp_hi        DECIMAL(4,2)  NULL COMMENT '분위기 CP 상한 (%C)',
  quench_temp_lo   DECIMAL(6,1)  NULL COMMENT '소입(메시벨트로 소입2존) 온도 하한 (℃)',
  quench_temp_hi   DECIMAL(6,1)  NULL COMMENT '소입(메시벨트로 소입2존) 온도 상한 (℃)',
  quench_z3_temp_lo DECIMAL(6,1)  NULL COMMENT '소입3존 온도 하한 (℃)',
  quench_z3_temp_hi DECIMAL(6,1)  NULL COMMENT '소입3존 온도 상한 (℃)',
  quench_z4_temp_lo DECIMAL(6,1)  NULL COMMENT '소입4존 온도 하한 (℃)',
  quench_z4_temp_hi DECIMAL(6,1)  NULL COMMENT '소입4존 온도 상한 (℃)',
  quench_z5_temp_lo DECIMAL(6,1)  NULL COMMENT '소입5존 온도 하한 (℃)',
  quench_z5_temp_hi DECIMAL(6,1)  NULL COMMENT '소입5존 온도 상한 (℃)',
  quench_oil_temp_lo DECIMAL(6,1)  NULL COMMENT '소입유(소입유조) 온도 하한 (℃)',
  quench_oil_temp_hi DECIMAL(6,1)  NULL COMMENT '소입유(소입유조) 온도 상한 (℃)',
  temper_temp_lo   DECIMAL(6,1)  NULL COMMENT '템퍼링(메시벨트로 소려1존) 온도 하한 (℃)',
  temper_temp_hi   DECIMAL(6,1)  NULL COMMENT '템퍼링(메시벨트로 소려1존) 온도 상한 (℃)',
  temper_z2_temp_lo DECIMAL(6,1)  NULL COMMENT '소려2존 온도 하한 (℃)',
  temper_z2_temp_hi DECIMAL(6,1)  NULL COMMENT '소려2존 온도 상한 (℃)',
  temper_z3_temp_lo DECIMAL(6,1)  NULL COMMENT '소려3존 온도 하한 (℃)',
  temper_z3_temp_hi DECIMAL(6,1)  NULL COMMENT '소려3존 온도 상한 (℃)',
  temper_z4_temp_lo DECIMAL(6,1)  NULL COMMENT '소려4존 온도 하한 (℃)',
  temper_z4_temp_hi DECIMAL(6,1)  NULL COMMENT '소려4존 온도 상한 (℃)',
  temper_z5_temp_lo DECIMAL(6,1)  NULL COMMENT '소려5존 온도 하한 (℃)',
  temper_z5_temp_hi DECIMAL(6,1)  NULL COMMENT '소려5존 온도 상한 (℃)',
  belt_speed_lo    DECIMAL(7,2)  NULL COMMENT '메시벨트 속도 하한 (Hz)',
  belt_speed_hi    DECIMAL(7,2)  NULL COMMENT '메시벨트 속도 상한 (Hz)',
  temper_speed_lo  DECIMAL(7,2)  NULL COMMENT '소려속도 하한 (Hz)',
  temper_speed_hi  DECIMAL(7,2)  NULL COMMENT '소려속도 상한 (Hz)',
  agit_speed_lo    DECIMAL(7,2)  NULL COMMENT '교반기 속도 하한 (Hz)',
  agit_speed_hi    DECIMAL(7,2)  NULL COMMENT '교반기 속도 상한 (Hz)',
  wash_temp_lo     DECIMAL(6,1)  NULL COMMENT '세정조 온도 하한 (℃)',
  wash_temp_hi     DECIMAL(6,1)  NULL COMMENT '세정조 온도 상한 (℃)',
  note             VARCHAR(200)  NULL COMMENT '특이사항',
  use_yn           CHAR(1)       NOT NULL DEFAULT 'Y' COMMENT '사용여부(Y/N)',
  reg_dt           DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt           DATETIME      NULL COMMENT '수정일시',
  PRIMARY KEY (ptrn_cd),
  KEY idx_ptrn_prod (prod_cd),
  KEY idx_ptrn_equip (equip_cd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='열처리 패턴 (제품×설비 레시피)';

CREATE TABLE tb_receipt (
  rcv_no        VARCHAR(20)   NOT NULL COMMENT '입고번호',
  rcv_dt        DATETIME      NOT NULL COMMENT '입고일시',
  equip_cd      VARCHAR(20)   NOT NULL COMMENT '처리 설비코드 (챗봇 동기화 설비 필터용)',
  cust_cd       INT           NOT NULL COMMENT '거래처코드',
  prod_cd       VARCHAR(20)   NOT NULL COMMENT '제품코드',
  lot_no        VARCHAR(30)   NOT NULL COMMENT '입고 LOT 번호',
  qty           INT           NOT NULL COMMENT '입고 수량',
  unit          VARCHAR(10)   NOT NULL DEFAULT 'EA' COMMENT '단위',
  weight_kg     DECIMAL(10,1) NOT NULL COMMENT '입고 중량 (kg)',
  spec          VARCHAR(50)   NULL COMMENT '규격',
  due_dt        DATETIME      NULL COMMENT '납기일시',
  recv_user_id  VARCHAR(20)   NULL COMMENT '입고 담당자ID',
  recv_user_nm  VARCHAR(20)   NULL COMMENT '입고 담당자명',
  remark        VARCHAR(200)  NULL COMMENT '비고',
  reg_dt        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt        DATETIME      NULL COMMENT '수정일시',
  PRIMARY KEY (rcv_no),
  UNIQUE KEY uk_rcv_lot (lot_no),
  KEY idx_rcv_dt (rcv_dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='입고';

CREATE TABLE tb_work_order (
  wo_no          VARCHAR(20)   NOT NULL COMMENT '작업지시번호',
  wo_dt          DATETIME      NOT NULL COMMENT '작업지시 일시',
  rcv_no         VARCHAR(20)   NOT NULL COMMENT '입고번호 (tb_receipt)',
  lot_no         VARCHAR(30)   NOT NULL COMMENT '입고 LOT 번호',
  charge_no      VARCHAR(20)   NULL COMMENT '장입(차지) 번호 — 배치로는 여러 LOT 를 한 번에 장입',
  prod_cd        VARCHAR(20)   NOT NULL COMMENT '제품코드',
  ptrn_cd        VARCHAR(20)   NOT NULL COMMENT '열처리 패턴코드',
  equip_cd       VARCHAR(20)   NOT NULL COMMENT '설비코드',
  qty            INT           NOT NULL COMMENT '작업 수량',
  unit           VARCHAR(10)   NOT NULL DEFAULT 'EA' COMMENT '단위',
  weight_kg      DECIMAL(10,1) NOT NULL COMMENT '작업 중량 (kg)',
  plan_start_dt  DATETIME      NULL COMMENT '계획 시작일시',
  start_dt       DATETIME      NULL COMMENT '작업 시작일시 (실적)',
  end_dt         DATETIME      NULL COMMENT '작업 종료일시 (실적 — 진행 중이면 NULL)',
  plan_end_dt    DATETIME      NULL COMMENT '예정 종료일시',
  work_status    VARCHAR(10)   NOT NULL COMMENT '작업상태 (계획/진행/완료)',
  user_id        VARCHAR(20)   NULL COMMENT '작업자ID',
  judge          VARCHAR(10)   NULL COMMENT '판정 (OK/NG, 경도검사 결과)',
  remark         VARCHAR(200)  NULL COMMENT '비고',
  reg_dt         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt         DATETIME      NULL COMMENT '수정일시',
  PRIMARY KEY (wo_no),
  KEY idx_wo_lot (lot_no),
  KEY idx_wo_start (start_dt),
  KEY idx_wo_rcv (rcv_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='작업지시 (LOT 단위)';

CREATE TABLE tb_shipment (
  ship_no       VARCHAR(20)   NOT NULL COMMENT '출고번호',
  ship_dt       DATETIME      NOT NULL COMMENT '출고일시',
  equip_cd      VARCHAR(20)   NOT NULL COMMENT '처리 설비코드 (챗봇 동기화 설비 필터용)',
  rcv_no        VARCHAR(20)   NOT NULL COMMENT '입고번호',
  wo_no         VARCHAR(20)   NOT NULL COMMENT '작업지시번호',
  cust_cd       INT           NOT NULL COMMENT '거래처코드',
  lot_no        VARCHAR(30)   NOT NULL COMMENT 'LOT 번호',
  qty           INT           NOT NULL COMMENT '출고 수량',
  unit          VARCHAR(10)   NOT NULL DEFAULT 'EA' COMMENT '단위',
  weight_kg     DECIMAL(10,1) NOT NULL COMMENT '출고 중량 (kg)',
  ship_type     CHAR(1)       NOT NULL DEFAULT '1' COMMENT '출고구분 (1:정상, 2:재작업후)',
  ship_user_nm  VARCHAR(20)   NULL COMMENT '출고 담당자명',
  remark        VARCHAR(200)  NULL COMMENT '비고',
  reg_dt        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt        DATETIME      NULL COMMENT '수정일시',
  PRIMARY KEY (ship_no),
  KEY idx_ship_dt (ship_dt),
  KEY idx_ship_wo (wo_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='출고';

CREATE TABLE tb_collect_tag (
  tag_seq      INT           NOT NULL AUTO_INCREMENT COMMENT '일련번호',
  equip_cd     VARCHAR(20)   NOT NULL COMMENT '설비코드',
  plc_cd       VARCHAR(30)   NOT NULL COMMENT 'PLC 코드 (수집기 hierarchy 의 code)',
  bd_equip_id  INT           NOT NULL COMMENT '수집기 equipId (참고용 — 바뀔 수 있으니 plc_cd 로 찾는다)',
  address      VARCHAR(20)   NOT NULL COMMENT 'PLC 디바이스 주소 (예: D2002, M601)',
  tag_nm       VARCHAR(50)   NOT NULL COMMENT 'MES 표시 이름 (예: 침탄 현재값)',
  plc_comment  VARCHAR(100)  NULL COMMENT '수집기 태그 이름/설명 (PLC 코멘트)',
  data_type    VARCHAR(10)   NULL COMMENT '데이터형 (INT16/FLOAT32/BOOL)',
  kind         VARCHAR(10)   NOT NULL COMMENT '수집 종류 (TEMP: 온도·CP·속도 주기값 / ALARM: 알람 이벤트)',
  value_role   VARCHAR(10)   NULL COMMENT '값 역할 (PV 현재값 / SP 설정값)',
  sp_source    VARCHAR(10)   NULL COMMENT '설정값 출처 (TAG: PLC 태그 / PATTERN: 태그가 없어 열처리 패턴 값을 상수로 기록)',
  pattern_col  VARCHAR(30)   NULL COMMENT 'sp_source=PATTERN 일 때 tb_pattern 컬럼',
  unit         VARCHAR(10)   NULL COMMENT '단위 (수집기 unit 이 비어 있어 MES 에서 관리)',
  scale        DECIMAL(14,8) NOT NULL DEFAULT 1 COMMENT '환산 배율 (원시값 × scale + offset_val = 기록값)',
  offset_val   DECIMAL(12,4) NOT NULL DEFAULT 0 COMMENT '환산 오프셋 (원시값 × scale + offset_val = 기록값)',
  target_col   VARCHAR(30)   NULL COMMENT '기록 대상 컬럼 (tb_temp_log.tag_val_NN)',
  sort_no      INT           NULL COMMENT '정렬순서',
  use_yn       CHAR(1)       NOT NULL DEFAULT 'Y' COMMENT '수집 여부 (MES 에서 선택한 항목만 Y)',
  remark       VARCHAR(200)  NULL COMMENT '비고',
  reg_dt       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt       DATETIME      NULL COMMENT '수정일시',
  PRIMARY KEY (tag_seq),
  UNIQUE KEY uk_collect_tag (plc_cd, address, value_role)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='수집 항목 (MES 에서 수집기의 어떤 값을 가져올지 선택)';

CREATE TABLE tb_temp_log (
  snapshot_id  BIGINT        NOT NULL AUTO_INCREMENT COMMENT '스냅샷 번호 (동기화 커서 — 이름 고정)',
  record_time  DATETIME      NOT NULL COMMENT '측정 시각 (1분 평균 구간 시작, KST — 이름 고정)',
  equip_cd     VARCHAR(20)   NOT NULL COMMENT '설비코드',
  wo_no        VARCHAR(20)   NULL COMMENT '그 시각 진행 중이던 작업지시번호',
  lot_no       VARCHAR(30)   NULL COMMENT '그 시각 진행 중이던 LOT 번호',
  tag_val_01   DECIMAL(10,4) NULL COMMENT '수집값 01 (tb_collect_tag 참조)',
  tag_val_02   DECIMAL(10,4) NULL COMMENT '수집값 02',
  tag_val_03   DECIMAL(10,4) NULL COMMENT '수집값 03',
  tag_val_04   DECIMAL(10,4) NULL COMMENT '수집값 04',
  tag_val_05   DECIMAL(10,4) NULL COMMENT '수집값 05',
  tag_val_06   DECIMAL(10,4) NULL COMMENT '수집값 06',
  tag_val_07   DECIMAL(10,4) NULL COMMENT '수집값 07',
  tag_val_08   DECIMAL(10,4) NULL COMMENT '수집값 08',
  tag_val_09   DECIMAL(10,4) NULL COMMENT '수집값 09',
  tag_val_10   DECIMAL(10,4) NULL COMMENT '수집값 10',
  tag_val_11   DECIMAL(10,4) NULL COMMENT '수집값 11 (예비)',
  tag_val_12   DECIMAL(10,4) NULL COMMENT '수집값 12 (예비)',
  tag_val_13   DECIMAL(10,4) NULL COMMENT '수집값 13 (예비)',
  tag_val_14   DECIMAL(10,4) NULL COMMENT '수집값 14 (예비)',
  tag_val_15   DECIMAL(10,4) NULL COMMENT '수집값 15 (예비)',
  tag_val_16   DECIMAL(10,4) NULL COMMENT '수집값 16 (예비)',
  tag_val_17   DECIMAL(10,4) NULL COMMENT '수집값 17 (예비)',
  tag_val_18   DECIMAL(10,4) NULL COMMENT '수집값 18 (예비)',
  tag_val_19   DECIMAL(10,4) NULL COMMENT '수집값 19 (예비)',
  tag_val_20   DECIMAL(10,4) NULL COMMENT '수집값 20 (예비)',
  tag_val_21   DECIMAL(10,4) NULL COMMENT '수집값 21 (예비)',
  tag_val_22   DECIMAL(10,4) NULL COMMENT '수집값 22 (예비)',
  tag_val_23   DECIMAL(10,4) NULL COMMENT '수집값 23 (예비)',
  tag_val_24   DECIMAL(10,4) NULL COMMENT '수집값 24 (예비)',
  reg_dt       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  PRIMARY KEY (snapshot_id),
  UNIQUE KEY uk_temp_time (equip_cd, record_time),
  KEY idx_temp_wo (wo_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='온도·CP·속도 기록 (수집기 1분 평균)';

CREATE TABLE tb_alarm_master (
  equip_cd     VARCHAR(20)   NOT NULL COMMENT '설비코드',
  alarm_cd     VARCHAR(20)   NOT NULL COMMENT '알람코드 (PLC 주소, 예: M601)',
  alarm_nm     VARCHAR(100)  NOT NULL COMMENT '알람명',
  plc_cd       VARCHAR(30)   NOT NULL COMMENT 'PLC 코드',
  bd_equip_id  INT           NULL COMMENT '수집기 equipId (참고용)',
  alarm_grade  VARCHAR(10)   NULL COMMENT '알람 등급 (중알람/경알람)',
  action_guide VARCHAR(200)  NULL COMMENT '조치 안내',
  use_yn       CHAR(1)       NOT NULL DEFAULT 'Y' COMMENT '사용여부(Y/N)',
  reg_dt       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  upd_dt       DATETIME      NULL COMMENT '수정일시',
  PRIMARY KEY (equip_cd, alarm_cd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='알람 코드 마스터';

-- alarm_seq 시작값은 스키마마다 다르게 둔다(챗봇 bot_prc_alarm.alarm_code 가 전체에서 유일해야 함)
CREATE TABLE tb_alarm_log (
  alarm_seq    BIGINT        NOT NULL AUTO_INCREMENT COMMENT '알람 이력 번호 (스키마별 시작값 다름)',
  equip_cd     VARCHAR(20)   NOT NULL COMMENT '설비코드',
  plc_cd       VARCHAR(30)   NOT NULL COMMENT 'PLC 코드',
  alarm_cd     VARCHAR(20)   NOT NULL COMMENT '알람코드 (tb_alarm_master)',
  alarm_nm     VARCHAR(100)  NULL COMMENT '알람명 (발생 당시)',
  alarm_grade  VARCHAR(10)   NULL COMMENT '알람 등급',
  occur_dt     DATETIME      NOT NULL COMMENT '발생일시',
  clear_dt     DATETIME      NULL COMMENT '해제일시 (없으면 발생 중)',
  alarm_state  CHAR(1)       NOT NULL COMMENT '상태 (Y:발생 중 / N:해제)',
  duration_sec INT           NULL COMMENT '지속시간 (초)',
  wo_no        VARCHAR(20)   NULL COMMENT '발생 당시 작업지시번호',
  lot_no       VARCHAR(30)   NULL COMMENT '발생 당시 LOT 번호',
  reg_dt       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  PRIMARY KEY (alarm_seq),
  KEY idx_alarm_occur (occur_dt),
  KEY idx_alarm_cd (alarm_cd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='알람 이력 (수집기 알람 이벤트)';

CREATE TABLE tb_hardness_inspect (
  insp_no       VARCHAR(20)   NOT NULL COMMENT '검사번호',
  wo_no         VARCHAR(20)   NOT NULL COMMENT '작업지시번호',
  lot_no        VARCHAR(30)   NOT NULL COMMENT 'LOT 번호',
  prod_cd       VARCHAR(20)   NOT NULL COMMENT '제품코드',
  equip_cd      VARCHAR(20)   NOT NULL COMMENT '설비코드',
  insp_type     VARCHAR(10)   NOT NULL COMMENT '검사구분 (중간/최종/공정순회)',
  insp_dt       DATETIME      NOT NULL COMMENT '측정 시각',
  surf_hrc_1    DECIMAL(4,1)  NOT NULL COMMENT '표면경도 1점 (HRC)',
  surf_hrc_2    DECIMAL(4,1)  NOT NULL COMMENT '표면경도 2점 (HRC)',
  surf_hrc_3    DECIMAL(4,1)  NOT NULL COMMENT '표면경도 3점 (HRC)',
  surf_hrc_avg  DECIMAL(4,1)  NOT NULL COMMENT '표면경도 평균 (HRC)',
  core_hrc      DECIMAL(4,1)  NULL COMMENT '심부경도 (HRC)',
  ecd_mm        DECIMAL(4,2)  NULL COMMENT '유효경화깊이 (mm, 550HV — 침탄품)',
  judge         VARCHAR(5)    NOT NULL COMMENT '판정 (OK/NG)',
  ng_reason     VARCHAR(100)  NULL COMMENT 'NG 사유',
  inspector_id  VARCHAR(20)   NULL COMMENT '검사자ID',
  reg_dt        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  PRIMARY KEY (insp_no),
  KEY idx_hard_wo (wo_no),
  KEY idx_hard_dt (insp_dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='경도 검사 (표면 3점·심부·유효경화깊이)';

-- 챗봇 동기화용 작업지시 뷰 — 계획(미착수) LOT 는 뺀다
-- (챗봇은 work_end 가 NULL 인 행을 "진행 중"으로 보므로, 시작 전 계획 LOT 를 넘기면 진행 중 LOT 수가 틀어진다)
CREATE VIEW vw_bot_work_order AS
SELECT wo_no, wo_dt, rcv_no, lot_no, charge_no, prod_cd, ptrn_cd, equip_cd, qty, unit, weight_kg,
       plan_start_dt, start_dt, end_dt, plan_end_dt, work_status, user_id, judge, remark
  FROM tb_work_order
 WHERE work_status IN ('진행', '완료');

-- 챗봇 동기화용 경도 검사 뷰 — 검사값 + 그 제품의 경도 기준(하한·상한) + 검사자 이름
-- (챗봇 bot_prc_spc 는 기준을 같이 들고 있어야 경도값알람이 표 하나로 판정한다)
CREATE VIEW vw_bot_hardness AS
SELECT h.insp_no, h.wo_no, h.lot_no, h.prod_cd, h.equip_cd, h.insp_type, h.insp_dt,
       h.surf_hrc_1, h.surf_hrc_2, h.surf_hrc_3, h.surf_hrc_avg, h.core_hrc, h.ecd_mm, h.judge, h.ng_reason,
       h.inspector_id, u.user_nm AS inspector_nm,
       p.surf_hrc_min, p.surf_hrc_max, p.core_hrc_min, p.core_hrc_max, p.ecd_min_mm, p.ecd_max_mm
  FROM tb_hardness_inspect h
  JOIN tb_product p ON p.prod_cd = h.prod_cd
  LEFT JOIN tb_user u ON u.user_id = h.inspector_id;

-- 챗봇 동기화용 입고·출고 뷰 (2026-12-07) — 관리포털 실적 동기화는 최신순 LIMIT 로 읽는데 원천에 updated_at 이
-- 있으면 그것으로 정렬한다. 입고·출고 표에는 정렬 기준이 없어 PK 순으로 잘려 새 행을 못 가져왔다.
CREATE VIEW vw_bot_receipt AS
SELECT rcv_no, rcv_dt, equip_cd, cust_cd, prod_cd, lot_no, qty, unit, weight_kg, spec, due_dt,
       recv_user_id, recv_user_nm, remark, rcv_dt AS updated_at
  FROM tb_receipt;

CREATE VIEW vw_bot_shipment AS
SELECT ship_no, ship_dt, equip_cd, rcv_no, wo_no, cust_cd, lot_no, qty, unit, weight_kg,
       ship_type, ship_user_nm, remark, ship_dt AS updated_at
  FROM tb_shipment;
