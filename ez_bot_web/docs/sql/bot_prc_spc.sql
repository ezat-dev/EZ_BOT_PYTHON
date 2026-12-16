-- =====================================================================
-- bot_prc_spc — 경도 검사 (SPC) 이력 (2026-12-03)
--
-- MES 경도 검사(표면 3점·심부·유효경화깊이)를 챗봇 DB 로 동기화해 두는 표.
-- 기준(하한·상한)은 검사 당시 제품 기준을 같이 복사해 둔다 → 경도값알람(bot_adm_banner_setting HARDNESS)이
-- 이 표 하나만 보고 판정한다 (table=bot_prc_spc, colValue=surf_hrc_avg, colMin/colMax=surf_hrc_min/max, colTime=insp_dt).
-- 동기화: 실적(bot_prc_*) 방식 — 설비를 골라 실행, fac_code 는 고른 설비, (fac_code, spc_code) 로 upsert.
-- 관리포털 목록(MES↔챗봇 연동·동기화 스케줄·테이블관리)은 information_schema 에서 bot_ 표를 읽으므로
-- 표 코멘트만 있으면 자동으로 나타난다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_prc_spc (
  `id`            BIGINT(20)    NOT NULL AUTO_INCREMENT COMMENT 'PK',
  `spc_code`      VARCHAR(50)   NOT NULL COMMENT '검사코드 (원천 검사번호)',
  `fac_code`      VARCHAR(50)   NOT NULL COMMENT '설비코드',
  `work_code`     VARCHAR(50)   DEFAULT NULL COMMENT '작업코드 FK (bot_prc_work.work_code)',
  `lot_no`        VARCHAR(100)  DEFAULT NULL COMMENT 'LOT번호',
  `prod_code`     VARCHAR(50)   DEFAULT NULL COMMENT '제품코드 FK',
  `insp_type`     VARCHAR(20)   DEFAULT NULL COMMENT '검사구분 (중간/최종/공정순회)',
  `insp_dt`       DATETIME      DEFAULT NULL COMMENT '측정일시',
  `surf_hrc_1`    DECIMAL(5,2)  DEFAULT NULL COMMENT '표면경도 1점 (HRC)',
  `surf_hrc_2`    DECIMAL(5,2)  DEFAULT NULL COMMENT '표면경도 2점 (HRC)',
  `surf_hrc_3`    DECIMAL(5,2)  DEFAULT NULL COMMENT '표면경도 3점 (HRC)',
  `surf_hrc_avg`  DECIMAL(5,2)  DEFAULT NULL COMMENT '표면경도 평균 (HRC)',
  `core_hrc`      DECIMAL(5,2)  DEFAULT NULL COMMENT '심부경도 (HRC)',
  `ecd_mm`        DECIMAL(5,3)  DEFAULT NULL COMMENT '유효경화깊이 (mm)',
  `judge`         VARCHAR(10)   DEFAULT NULL COMMENT '판정 (OK/NG)',
  `ng_reason`     VARCHAR(200)  DEFAULT NULL COMMENT 'NG 사유',
  `inspector`     VARCHAR(50)   DEFAULT NULL COMMENT '검사자',
  `surf_hrc_min`  DECIMAL(5,2)  DEFAULT NULL COMMENT '표면경도 기준 하한 (HRC)',
  `surf_hrc_max`  DECIMAL(5,2)  DEFAULT NULL COMMENT '표면경도 기준 상한 (HRC)',
  `core_hrc_min`  DECIMAL(5,2)  DEFAULT NULL COMMENT '심부경도 기준 하한 (HRC)',
  `core_hrc_max`  DECIMAL(5,2)  DEFAULT NULL COMMENT '심부경도 기준 상한 (HRC)',
  `ecd_min`       DECIMAL(5,3)  DEFAULT NULL COMMENT '유효경화깊이 기준 하한 (mm)',
  `ecd_max`       DECIMAL(5,3)  DEFAULT NULL COMMENT '유효경화깊이 기준 상한 (mm)',
  `use_yn`        CHAR(1)       NOT NULL DEFAULT 'Y' COMMENT '사용여부',
  `created_at`    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  `created_by`    VARCHAR(20)   DEFAULT NULL COMMENT '등록자',
  `updated_at`    DATETIME      DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  `updated_by`    VARCHAR(20)   DEFAULT NULL COMMENT '수정자',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE KEY `uq_fac_spc_code` (`fac_code`, `spc_code`),
  KEY `idx_fac_insp_dt` (`fac_code`, `insp_dt`),
  KEY `idx_lot_no` (`lot_no`),
  KEY `idx_work_code` (`work_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='경도 검사 (SPC)';
