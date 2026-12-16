-- 2026-11-09  PLC관리 > I/O도면 관리, 기준관리 > 설비별 PLC관리
--
-- 1) 메뉴 권한 키 (권한 설정 화면에 나온다). 메인관리자는 키와 상관없이 다 보인다.
-- 2) I/O도면은 uploaded_files(doc_type='I/O도면')에 ref_id = bot_adm_plc.id 로 PLC에 묶는다.
--    대상 설비(bot_adm_file_facility)는 그 PLC의 설비 연결(bot_adm_plc_facility)을 따라가고,
--    관리 백엔드가 연결이 바뀔 때마다 다시 맞춘다(BotAdmPlcMapper deleteIoDocFacilities / insertIoDocFacilities).
-- 3) bot_adm_plc_facility.sort_order 는 이제 "그 설비 안에서 PLC 순서"다(설비별 PLC관리 화면에서 정함).

INSERT INTO bot_adm_resource (resource_key, category, label, sort_order) VALUES
  ('sidebar.mst_plc_facility', 'standard_mgmt', '설비별 PLC관리', 15),
  ('sidebar.plc_io_doc',       'system_mgmt',   'I/O도면 관리', 180)
ON DUPLICATE KEY UPDATE label = VALUES(label), category = VALUES(category), sort_order = VALUES(sort_order);

-- 예전에 설비 기준으로 올린 예시 I/O도면(침탄로 6호, 2420M011)을 그 설비의 PLC에 묶는다 — 설비에 PLC가 하나일 때만
UPDATE uploaded_files u
   SET u.ref_id = (SELECT CAST(MIN(pf.plc_id) AS CHAR) FROM bot_adm_plc_facility pf WHERE pf.fac_code = '2420M011')
 WHERE u.doc_type = 'I/O도면' AND (u.ref_id IS NULL OR u.ref_id = '')
   AND u.id IN (SELECT ff.file_id FROM bot_adm_file_facility ff WHERE ff.fac_code = '2420M011')
   AND (SELECT COUNT(*) FROM bot_adm_plc_facility pf WHERE pf.fac_code = '2420M011') = 1;
