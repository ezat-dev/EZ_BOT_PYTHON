-- 알람 관리 › 기타설정 › "온도 주소 관리" → "설비 파라미터" 이름 바꾸기 (2026-12-07, 선택 사항)
--   권한 설정 화면에 보이는 리소스 이름만 바꾼다. 권한 키(sidebar.plc_temp_point)·API 경로는 그대로.
--   설정값(SV) 쓰기는 새 권한 행이 필요 없다 — 자바 BotAdmPlcTempPointController 가 메인관리자만 허용한다.
UPDATE ez_bot_mes.bot_adm_resource SET label = '설비 파라미터'
 WHERE resource_key = 'sidebar.plc_temp_point' AND label = '온도 주소 관리';
