-- =====================================================================
-- PLC 현재값 출처 (2026-11-28) — EZ BigData 수집기 연동
--   PLC_API : 기존 C# PLC API (POST {PLC_API_URL}/api/ezat_bot/read)
--   BIGDATA : EZ BigData 수집기 읽기 전용 API (GET /api/v1/values)
--             plc_code 를 수집기의 PLC 코드(hierarchy.plcs[].code, 예: BATCH-01-ACF)와 같게 둔다.
--             equipId 는 저장하지 않는다 — 실행할 때 hierarchy 에서 코드로 찾는다.
-- 등록·코멘트 가져오기: ez_bot> python -m tools.import_bigdata_plcs  (수집기 hierarchy 기준, 여러 번 실행해도 됨)
-- =====================================================================
ALTER TABLE ez_bot_mes.bot_adm_plc
  ADD COLUMN value_source VARCHAR(20) NOT NULL DEFAULT 'PLC_API'
      COMMENT '현재값 출처: PLC_API(C# PLC API) / BIGDATA(EZ BigData 수집기 — plc_code = 수집기 PLC 코드)'
      AFTER fac_code;
