-- =====================================================================
-- bot_mst_pattern — (설비, 패턴코드) 유일 키 (2026-12-03)
--
-- 기준정보 동기화는 INSERT … ON DUPLICATE KEY UPDATE 로 쓰는데, 이 표에는 PK(id) 말고
-- 유일 키가 없어서 다시 동기화할 때마다 패턴이 한 벌씩 더 쌓였다.
-- 같은 패턴코드가 설비마다 따로 있을 수 있어 (fac_code, ptrn_code) 로 묶는다.
-- 키가 생기면 동기화 코드는 바꾸지 않아도 같은 (설비, 패턴) 행을 고쳐 쓴다(upsert).
-- ⚠️ fac_code 가 NULL 인 행은 유일 키가 막지 못한다 — 패턴 매핑에는 fac_code 를 꼭 넣을 것.
-- 여러 번 실행해도 결과 같음.
-- =====================================================================

-- 1) 중복 정리 — (fac_code, ptrn_code) 마다 가장 최근 행(id 가장 큰 것)만 남긴다
DELETE p
  FROM ez_bot_mes.bot_mst_pattern p
  JOIN (SELECT fac_code, ptrn_code, MAX(id) AS keep_id
          FROM ez_bot_mes.bot_mst_pattern
         WHERE fac_code IS NOT NULL
         GROUP BY fac_code, ptrn_code
        HAVING COUNT(*) > 1) k
    ON k.fac_code = p.fac_code AND k.ptrn_code = p.ptrn_code AND p.id < k.keep_id;

-- 2) 유일 키 (이미 있으면 건너뜀)
SET @has := (SELECT COUNT(*) FROM information_schema.STATISTICS
              WHERE TABLE_SCHEMA = 'ez_bot_mes' AND TABLE_NAME = 'bot_mst_pattern' AND INDEX_NAME = 'uq_fac_ptrn');
SET @sql := IF(@has = 0,
    'ALTER TABLE ez_bot_mes.bot_mst_pattern ADD UNIQUE KEY uq_fac_ptrn (fac_code, ptrn_code)',
    'SELECT ''uq_fac_ptrn 이미 있음''');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;
