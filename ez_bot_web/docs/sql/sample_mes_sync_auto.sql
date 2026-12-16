-- =====================================================================
-- 샘플 MES(ez_bot_batch / ez_bot_mesh / ez_bot_cm) → 챗봇 자동 동기화 주기 (2026-12-03)
--
-- 관리포털 동기화 스케줄러(BotSyncScheduler)는 1분마다 깨어나 sync_cycle(분)이 지난 항목을 실행한다.
--   온도만 10분(스케줄러). 실적(입고·작업·출고·경도검사)·알람은 수동(0) — 매시간 daily-sync(최신순)가 맡는다.
--   기준정보(bot_mst_*)는 수동 그대로. (2026-12-07 갱신)
-- 스케줄러는 오름차순(ASC)으로 부른다:
--   * bot_prc_temp — snapshot_id 커서(last_code)로 새 행만 → 문제 없음 (max_count 10000)
--   * bot_prc_in / work / out / spc — 커서 없이 "정렬 오름차순 LIMIT max_count" 를 upsert.
--     90일 보관이면 행 수(LOT 약 500, 검사 약 1,500)가 max_count 안이라 매번 전체를 upsert → 새 행·진행→완료 반영 OK.
--     (그래서 spc 는 5000 으로 둔다)
--   * bot_prc_alarm — 하루 수백~수천 건이라 원천이 max_count(5000)를 넘으면 오름차순은 늘 가장 오래된 5000건만
--     다시 쓰고 새 알람을 못 가져온다. → 스케줄러로는 부족하다. run_daily.bat(daily-sync, 최신순 DESC)이 매시간
--     최근 5000건을 넣으므로 그쪽에 맡기거나, 관리포털 실적 동기화에 시간 커서를 넣는 Java 수정이 필요하다.
--     → 알람은 스케줄러에서 빼고(sync_cycle 0) 매시간 daily-sync 에 맡긴다.
-- 실행 전 확인: SELECT tgt_table, fac_code, src_db, max_count, sync_cycle FROM ez_bot_mes.bot_adm_sync_config
--               WHERE src_db IN ('ez_bot_batch','ez_bot_mesh','ez_bot_cm');
-- =====================================================================

-- 2026-12-07 변경: 매시간 LOT 약 5개(설비당 하루 약 120개, 1년 보관)로 바뀌어 입고·작업·출고·검사 행 수가
-- 몇 시간 만에 max_count(1000/5000)를 넘는다 → 오름차순 스케줄러는 늘 가장 오래된 행만 다시 쓰고 새 행·종료 시각을
-- 못 가져온다. 이 네 표도 스케줄러에서 빼고(sync_cycle 0) 매시간 run_daily.bat(daily-sync, 최신순 DESC)에 맡긴다.
-- (최신순 1000건 = 약 8시간치 LOT — 직전 진행 LOT 의 종료 갱신·새 검사·출고를 넉넉히 덮는다)
UPDATE ez_bot_mes.bot_adm_sync_config
   SET sync_cycle = 0, updated_by = 'sample_mes'
 WHERE src_db IN ('ez_bot_batch', 'ez_bot_mesh', 'ez_bot_cm')
   AND tgt_table IN ('bot_prc_in', 'bot_prc_work', 'bot_prc_out', 'bot_prc_spc');

UPDATE ez_bot_mes.bot_adm_sync_config
   SET sync_cycle = 10, updated_by = 'sample_mes'
 WHERE src_db IN ('ez_bot_batch', 'ez_bot_mesh', 'ez_bot_cm')
   AND tgt_table = 'bot_prc_temp';

-- 2026-12-03 결정: 알람은 스케줄러(오름차순)로 돌리지 않는다 — 매시간 run_daily.bat(daily-sync, 최신순)이 맡는다
UPDATE ez_bot_mes.bot_adm_sync_config
   SET sync_cycle = 0, updated_by = 'sample_mes'
 WHERE src_db IN ('ez_bot_batch', 'ez_bot_mesh', 'ez_bot_cm')
   AND tgt_table = 'bot_prc_alarm';

UPDATE ez_bot_mes.bot_adm_sync_config
   SET max_count = 5000, updated_by = 'sample_mes'
 WHERE src_db IN ('ez_bot_batch', 'ez_bot_mesh', 'ez_bot_cm')
   AND tgt_table = 'bot_prc_spc' AND max_count < 5000;

-- 자동 실행 스위치 켜기 (따로 실행 — 다른 출처의 sync_cycle>0 항목도 함께 돌기 시작한다)
-- UPDATE ez_bot_mes.bot_adm_config SET config_value = 'Y' WHERE config_key = 'SYNC_SCHEDULER_ENABLED';
