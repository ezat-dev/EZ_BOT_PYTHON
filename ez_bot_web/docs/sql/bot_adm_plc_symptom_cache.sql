-- =====================================================================
-- PLC 이상현상(래더 진단) 설명 캐시 — ez_bot_mes
--   반복알람 매뉴얼 요약 캐시(bot_adm_alarm_manual_cache)와 같은 방식이다.
--   챗봇이 "M601이 왜 안 켜져?"를 진단할 때, 출력(렁) 하나가 "어떤 조건 조합 때문에" 불성립인지는 코드가 판정하고,
--   그 조합에 대한 설명문만 LLM이 만든다. 같은 조합이 다시 나오면 LLM을 부르지 않고 이 행을 쓴다.
--
--   · 행 = PLC + 출력(output_id) + 불일치 조건 조합(state_key).
--     같은 SET 렁이어도 어떤 주소가 OFF인지에 따라 행이 따로 생긴다.
--     현재값 숫자(카운터 7인지 9인지)는 키에 넣지 않는다 — 행이 끝없이 늘어나기 때문.
--   · 래더를 다시 올리거나 다시 파싱하면 출력 행이 새로 만들어져 output_id가 바뀐다 → 옛 행은 더 이상 맞지 않는다.
--     자바(BotAdmPlcServiceImpl)가 업로드·다시 파싱 때 그 PLC의 행을 같이 지운다.
--     Python /api/plc/symptom-cache/orphans 로 "없어진 출력의 행"만 따로 정리할 수도 있다.
--   · 읽기·쓰기: Python(ez_bot) app/core/plc_symptom_cache.py
-- ※ 192.168.1.19 에는 2026-10-23 이 정의로 만들었다. 새 환경에서만 실행한다.
-- =====================================================================

CREATE TABLE IF NOT EXISTS ez_bot_mes.bot_adm_plc_symptom_cache (
  id            BIGINT         NOT NULL AUTO_INCREMENT COMMENT 'PK',
  plc_code      VARCHAR(50)    NOT NULL COMMENT 'PLC 코드 (bot_adm_plc.plc_code)',
  device        VARCHAR(50)    NOT NULL COMMENT '대상(출력) 디바이스 (M601 …)',
  output_id     BIGINT         NOT NULL COMMENT 'bot_adm_plc_device_output.id — 래더를 다시 올리면 바뀐다',
  control_type  VARCHAR(10)    NOT NULL COMMENT 'OUT / SET / RST …',
  cache_key     CHAR(40)       NOT NULL COMMENT 'SHA1(output_id + 불일치 조합) — 유일 키용',
  state_key     VARCHAR(2000)  NOT NULL COMMENT '불일치 조건 조합(정렬) — 예: M302=OFF | X20E=ON',
  facts         TEXT           NULL     COMMENT '판정 근거 (LLM에 준 내용 그대로, 현재값 숫자 없음)',
  answer        TEXT           NOT NULL COMMENT '설명문',
  source        VARCHAR(10)    NOT NULL DEFAULT 'LLM' COMMENT 'LLM / ADMIN(관리자가 직접 고침)',
  hit_count     INT            NOT NULL DEFAULT 0 COMMENT '캐시에서 꺼내 쓴 횟수',
  created_at    DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  updated_at    DATETIME       NULL     ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  PRIMARY KEY (id),
  UNIQUE KEY uk_plc_symptom (plc_code, cache_key),
  KEY idx_plc_symptom_device (plc_code, device),
  KEY idx_plc_symptom_output (output_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='PLC 이상현상(래더 진단) 설명 캐시';
