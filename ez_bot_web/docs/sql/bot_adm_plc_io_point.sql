-- =====================================================================
-- PLC I/O 마스터 (I/O도면의 데이터판) — ez_bot_mes
--   챗봇 진단 답변에서 "래더(논리 층) → I/O(물리 층)"를 잇는 표다 (md: PLC 래더 + I/O도면 통합 답변 방향).
--   래더 조건 트리의 말단이 X/Y면 이 표에서 주소로 찾아 기기·카드·단자·전원/COM·점검 메모를 보여준다.
--   M/D/T/C·통신값은 I/O가 아니므로 X/Y 행만 물리 정보를 갖는다.
--
--   · 행 = PLC + 주소.  io_kind: IN(입력) / OUT(출력) / AI(아날로그 입력) / AO(아날로그 출력) / M(내부 릴레이)
--   · M 행은 "X/Y에서 한 단계"인 것만 둔다 — X를 받아 만드는 M(link_dir=IN), Y를 직접 켜는 M(link_dir=OUT).
--     M 행은 linked_devices(연결된 X/Y)와 signal_name(의미)만 채운다.
--   · 처음에는 X/Y의 signal_name만 채워도 된다. 나머지 칸은 비어 있어도 챗봇이 있는 칸만 보여준다.
--   · 래더를 다시 올려도 이 표는 지우지 않는다 (래더 출력 id와 무관, 주소 기준).
--   · is_sample=1 은 실제 도면이 아니라 예시로 채운 행 — 챗봇 답변에 "(예시)"를 붙인다.
--   · 읽기: Python(ez_bot) app/core/plc_io_master.py
-- ※ 192.168.1.19 에는 2026-11-10 이 정의로 만들었다. 새 환경에서만 실행한다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_plc_io_point (
  plc_id          BIGINT        NOT NULL COMMENT 'bot_adm_plc.id',
  device          VARCHAR(50)   NOT NULL COMMENT '주소 (X0F, Y40, M110 …) — 대문자',
  io_kind         VARCHAR(5)    NOT NULL COMMENT 'IN / OUT / AI / AO / M',
  signal_name     VARCHAR(200)  NULL     COMMENT '의미(코멘트). 비면 bot_adm_plc_device_comment 를 쓴다',
  device_name     VARCHAR(200)  NULL     COMMENT '현장 기기명 (예: 비상정지 릴레이 EMR-01)',
  location        VARCHAR(200)  NULL     COMMENT '설치 위치',
  contact_type    VARCHAR(10)   NULL     COMMENT 'NO / NC',
  device_type     VARCHAR(100)  NULL     COMMENT '센서·기기 타입 (광전센서 PNP, 푸시버튼, 릴레이 …)',
  voltage         VARCHAR(30)   NULL     COMMENT '신호 전압 (DC24V …)',
  slot_no         VARCHAR(30)   NULL     COMMENT '슬롯/국 (슬롯0, CC-Link 1국 …)',
  module_name     VARCHAR(100)  NULL     COMMENT '모듈 형명 (QX41 …)',
  channel         VARCHAR(30)   NULL     COMMENT '채널/핀 (B20, TB X0, RX00h …)',
  terminal_no     VARCHAR(50)   NULL     COMMENT '단자대 번호 (TB-I0-1 …)',
  cable_no        VARCHAR(50)   NULL     COMMENT '케이블/전선 번호',
  power_group     VARCHAR(50)   NULL     COMMENT '전원 그룹 (같은 SMPS 등)',
  com_group       VARCHAR(50)   NULL     COMMENT 'COM 그룹 (같은 커먼을 쓰는 점끼리 같은 값)',
  normal_state    VARCHAR(5)    NULL     COMMENT '정상 운전 시 상태 ON / OFF (비면 모름)',
  check_note      VARCHAR(1000) NULL     COMMENT '점검 메모 (카드 LED → 단자 전압 → 센서 …)',
  output_path     VARCHAR(500)  NULL     COMMENT '출력(Y) 경로 (릴레이/SSR → 부하 → 차단기)',
  linked_devices  VARCHAR(500)  NULL     COMMENT 'M 행: 연결된 X/Y 주소 (쉼표 구분)',
  link_dir        VARCHAR(5)    NULL     COMMENT 'M 행: IN(X를 받아 만듦) / OUT(Y를 켬) / BOTH',
  is_sample       TINYINT(1)    NOT NULL DEFAULT 0 COMMENT '1=예시 데이터 (실제 도면 아님)',
  sort_order      INT           NOT NULL DEFAULT 0 COMMENT '도면 순서',
  updated_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  updated_by      VARCHAR(20)   NULL     COMMENT '수정자',
  PRIMARY KEY (plc_id, device),
  KEY idx_plc_io_kind (plc_id, io_kind, sort_order),
  KEY idx_plc_io_com (plc_id, com_group),
  CONSTRAINT fk_plc_io_point_plc FOREIGN KEY (plc_id) REFERENCES ez_bot_mes.bot_adm_plc (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='PLC I/O 마스터 (I/O도면 데이터)';
