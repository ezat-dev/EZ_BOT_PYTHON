package com.mes.service.bot.impl;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.mes.dao.bot.BotAdmSysDao;
import com.mes.domain.bot.BotAdmSys;
import com.mes.service.bot.BotAdmSysService;
import com.zaxxer.hikari.HikariDataSource;

/**
 * MES↔챗봇 연동/동기화 서비스 — ez_bot BotAdmSysServiceImpl을 그대로 옮긴 것.
 *
 * <ul>
 *   <li>소스(srcDb)별 동적 DataSource는 commons-dbcp BasicDataSource 대신 HikariDataSource로 만든다
 *       (같은 설정: 드라이버/URL/계정, 최대 5·최소유휴 1, 대기 10초, 꺼낼 때 검증 쿼리).</li>
 *   <li>legacyMesJdbcTemplate(옛 MES 전용 DataSource)은 ez_mate에 빈이 없다. 원본 코드를 살려 두되
 *       required=false로 받아 null이면 원본의 폴백대로 botJdbcTemplate을 쓴다.</li>
 *   <li>원본의 hasBotPermission(권한 체크 API용)은 해당 API를 옮기지 않아 뺐다.</li>
 * </ul>
 */
@Service
public class BotAdmSysServiceImpl implements BotAdmSysService {

    @Autowired
    private BotAdmSysDao botAdmSysDao;

    @Autowired
    @Qualifier("botJdbcTemplate")
    private JdbcTemplate botJdbcTemplate;

    // ez_mate에는 이 빈이 없다(옛 MES 전용 DataSource). 있으면 쓰고, 없으면 null → botJdbcTemplate 폴백.
    @Autowired(required = false)
    @Qualifier("legacyMesJdbcTemplate")
    private JdbcTemplate legacyMesJdbcTemplate;

    // ✅ 2026-11-28 — 출처 연결(같은 서버 여부·스키마·출처별 풀·계정)은 BotSourceRegistry 가 맡는다.
    //    여기 있던 캐시·DataSource 생성 코드를 그쪽으로 옮겼고, 아래는 예전 이름을 그대로 쓰기 위한 위임이다.
    @Autowired
    private BotSourceRegistry sourceRegistry;

    @Autowired
    private com.mes.common.config.SourceSecret sourceSecret;

    private static String trimOrNull(Object o) {
        if (o == null) return null;
        String s = String.valueOf(o).trim();
        return s.isEmpty() ? null : s;
    }

    private SourceDbDialect dialectOf(String srcDb) {
        return sourceRegistry.dialect(srcDb);
    }

    private JdbcTemplate getMesJdbcTemplate(String srcDb) {
        return sourceRegistry.jdbc(srcDb);
    }

    /** 같은 서버 출처의 테이블 표기 — {db_schema}.{테이블} (출처 키를 스키마로 쓰지 않는다) */
    private String srcTableRef(String srcDb, String table) {
        return sourceRegistry.schemaOf(srcDb) + "." + table;
    }

    private void evictSourceCache(String srcDb) {
        sourceRegistry.evict(srcDb);
    }

    private static final Map<String, String> CONVERT_COLS = new HashMap<>();

    // ✅ 온도 고정 컬럼 (매핑에 있어도 스킵)
    private static final Set<String> TEMP_FIXED_COLS = new HashSet<>(
        Arrays.asList("temp_code", "fac_code", "measured_dt")
    );

    // ✅ 실적/기준정보 고정 컬럼 — fac_code는 매핑 대상에서 제외
    //    소스(기존MES/자체MES)마다 fac_code 값이 달라도 챗봇 DB에는
    //    드롭다운에서 선택한 facCode 파라미터 값으로 통일해서 저장
    private static final Set<String> PRC_FIXED_COLS = new HashSet<>(
        Arrays.asList("fac_code")
    );

    /** ✅ 테이블별로 "진짜 시간 순서"를 의미하는 챗봇 tgtColumn.
     *  updated_at이 소스에 없을 때, 이 컬럼에 매핑된 실제 소스 컬럼명으로 대신 정렬한다.
     *  (그냥 정렬 없이 LIMIT만 걸면 "최신순"이 전혀 보장이 안 돼서 추가함) */
    private static final Map<String, String> PRC_SORT_TARGET_COL = new HashMap<>();
    static {
        PRC_SORT_TARGET_COL.put("bot_prc_work",  "work_strt");
        PRC_SORT_TARGET_COL.put("bot_prc_alarm", "alarm_dt");
        PRC_SORT_TARGET_COL.put("bot_prc_spc",   "insp_dt");   // 2026-12-03 경도 검사 (SPC)
    }

    @Override
    public List<Map<String, Object>> getSourceList() {
        return botAdmSysDao.getSourceList(new HashMap<>());
    }

    @Override
    @Transactional("botTransactionManager")
    public void insertSource(Map<String, Object> param) {
        // ✅ srcDb는 같은 서버 동기화 SQL에 "srcDb.테이블"로 그대로 붙는다 — 이름 문자만 허용(SQL 주입 방지)
        SourceDbDialect.requireValidIdentifier(String.valueOf(param.get("srcDb")), "스키마명");
        // 2026-12-22: 같은 키가 이미 있으면 중복키 오류 대신 안내 — 삭제(숨김)된 것은 화면에서 복구한다
        String useYn = getSourceUseYn(String.valueOf(param.get("srcDb")));
        if ("Y".equals(useYn)) throw new IllegalArgumentException("이미 등록된 출처 키입니다: " + param.get("srcDb"));
        if (useYn != null) throw new IllegalArgumentException("예전에 등록했다 삭제한 출처 키입니다: " + param.get("srcDb") + " — 복구해서 쓰세요.");
        botAdmSysDao.insertSource(param);
        evictSourceCache(String.valueOf(param.get("srcDb")));
    }

    @Override
    @Transactional("botTransactionManager")
    public void updateSource(Map<String, Object> param) {
        botAdmSysDao.updateSource(param);
        evictSourceCache(String.valueOf(param.get("srcDb")));
    }

    @Override
    public String getSourceUseYn(String srcDb) {
        Map<String, Object> param = new HashMap<>();
        param.put("srcDb", srcDb);
        return botAdmSysDao.getSourceUseYn(param);
    }

    @Override
    @Transactional("botTransactionManager")
    public void restoreSource(String srcDb) {
        Map<String, Object> param = new HashMap<>();
        param.put("srcDb", srcDb);
        if (botAdmSysDao.restoreSource(param) == 0) throw new IllegalArgumentException("복구할 출처가 없습니다: " + srcDb);
        evictSourceCache(srcDb);
    }

    @Override
    @Transactional("botTransactionManager")
    public void deleteSource(String srcDb) {
        Map<String, Object> param = new HashMap<>();
        param.put("srcDb", srcDb);
        botAdmSysDao.deleteSource(param);
        evictSourceCache(srcDb);
    }

    @Override
    public List<Map<String, Object>> getMappingTables(String dbType, String srcDb) {
        if ("bot".equals(dbType)) {
            Map<String, Object> param = new HashMap<>();
            param.put("dbType", dbType);
            param.put("srcDb",  srcDb);
            return botAdmSysDao.getMappingTables(param);
        }
        JdbcTemplate jt = getMesJdbcTemplate(srcDb);
        SourceDbDialect dialect = dialectOf(srcDb);
        String sql = dialect.tableListSql();
        // MariaDB만 스키마(srcDb)를 바인딩한다 — 다른 DB는 접속한 DB/사용자 기준으로 조회
        return dialect.kind() == SourceDbDialect.Kind.MARIADB
             ? jt.queryForList(sql, sourceRegistry.schemaOf(srcDb))
             : jt.queryForList(sql);
    }

    @Override
    public List<Map<String, Object>> getMappingColumns(String dbType, String tableName, String srcDb) {
        if ("bot".equals(dbType)) {
            Map<String, Object> param = new HashMap<>();
            param.put("dbType",    dbType);
            param.put("tableName", tableName);
            param.put("srcDb",     srcDb);
            return botAdmSysDao.getMappingColumns(param);
        }
        JdbcTemplate jt = getMesJdbcTemplate(srcDb);
        SourceDbDialect dialect = dialectOf(srcDb);
        String sql = dialect.columnListSql();
        return dialect.kind() == SourceDbDialect.Kind.MARIADB
             ? jt.queryForList(sql, sourceRegistry.schemaOf(srcDb), tableName)
             : jt.queryForList(sql, tableName);
    }

    @Override
    public List<Map<String, Object>> getMappingList(String tgtTable, String facCode, String srcDb) {
        Map<String, Object> param = new HashMap<>();
        param.put("tgtTable", tgtTable);
        param.put("facCode",  facCode);
        param.put("srcDb",    srcDb);
        return botAdmSysDao.getMappingList(param);
    }

    @Override
    @Transactional("botTransactionManager")
    public void saveMapping(List<BotAdmSys> list, String empId) {
        // (tgtTable, facCode, srcDb) 조합 수집 — sync_config 자동 생성용
        java.util.Set<String> combos = new java.util.LinkedHashSet<>();

        // ✅ 매핑 값은 동기화 SQL에 그대로 붙으므로 저장 전에 이름 문자만 허용(SQL 주입 방지)
        for (BotAdmSys dto : list) validateMappingNames(dto.getSrcDb(), dto.getSrcTable(), dto.getSrcColumn(),
                                                        dto.getTgtTable(), dto.getTgtColumn());

        for (BotAdmSys dto : list) {
            dto.setUpdatedBy(empId);
            if (dto.getId() == null) {
                dto.setCreatedBy(empId);
                dto.setUseYn("Y");
                botAdmSysDao.insertMapping(dto);
            } else {
                botAdmSysDao.updateMapping(dto);
            }
            // 신규 매핑의 조합 수집
            if (dto.getTgtTable() != null && dto.getSrcDb() != null) {
                combos.add(dto.getTgtTable() + "||" + (dto.getFacCode() != null ? dto.getFacCode() : "") + "||" + dto.getSrcDb());
            }
        }

        // ✅ sync_config 없는 조합은 기본값으로 자동 생성
        for (String combo : combos) {
            String[] parts  = combo.split("\\|\\|", -1);
            String tgtTable = parts[0];
            String facCode  = parts[1].isEmpty() ? null : parts[1];
            String srcDb    = parts[2];

            Map<String, Object> existing = getSyncConfig(tgtTable, facCode, srcDb);
            if (existing == null) {
                Map<String, Object> param = new HashMap<>();
                param.put("tgtTable",  tgtTable);
                param.put("facCode",   facCode);
                param.put("srcDb",     srcDb);
                param.put("maxCount",  1000);
                param.put("syncCycle", 0);
                param.put("syncStart", null);
                param.put("lastCode",  null);
                param.put("empId",     empId);
                botAdmSysDao.upsertSyncConfig(param);
                System.out.println("[saveMapping] sync_config 자동 생성: " + tgtTable + " / " + facCode + " / " + srcDb);
            }
        }
    }

    @Override
    @Transactional("botTransactionManager")
    public void deleteMapping(Long id) {
        Map<String, Object> param = new HashMap<>();
        param.put("id", id);
        botAdmSysDao.deleteMapping(param);
    }

    @Override
    public Map<String, Object> getSyncConfig(String tgtTable, String facCode, String srcDb) {
        Map<String, Object> param = new HashMap<>();
        param.put("tgtTable", tgtTable);
        param.put("facCode",  facCode);
        param.put("srcDb",    srcDb);
        return botAdmSysDao.getSyncConfig(param);
    }

    @Override
    @Transactional("botTransactionManager")
    public void saveSyncConfig(String tgtTable, String facCode, String srcDb, int maxCount,
                               int syncCycle, String syncStart, String empId) {
        Map<String, Object> param = new HashMap<>();
        param.put("tgtTable",  tgtTable);
        param.put("facCode",   facCode);
        param.put("srcDb",     srcDb);
        param.put("maxCount",  maxCount);
        param.put("syncCycle", syncCycle);
        param.put("syncStart", syncStart);
        param.put("lastCode",  null);
        param.put("empId",     empId);
        botAdmSysDao.upsertSyncConfig(param);
    }

    @Override
    @Transactional("botTransactionManager")
    public int executeSync(String tgtTable, String facCode, String srcDb, String empId) {
        return executeSync(tgtTable, facCode, srcDb, empId, "ASC");
    }

    /** ✅ direction="DESC"면 최신순으로 maxCount건만 "추가로" 가져온다.
     *  ⚠️ DESC는 온도(temp)의 경우 커서(last_code)를 갱신하지 않는다 —
     *     최신 배치의 MAX값으로 커서를 올려버리면, 그 사이(예전 커서~이번 최신배치 시작점)
     *     구간이 통째로 스킵돼버리기 때문에, 기존 순차(ASC) 진행에는 영향을 안 주게 한다. */
    @Override
    @Transactional("botTransactionManager")
    public int executeSync(String tgtTable, String facCode, String srcDb, String empId, String direction) {
        List<Map<String, Object>> allMappings = getMappingList(tgtTable, facCode, srcDb);
        if (allMappings == null || allMappings.isEmpty()) {
            throw new IllegalArgumentException("매핑 정보가 없습니다: " + tgtTable);
        }

        boolean desc = "DESC".equalsIgnoreCase(direction);

        // ✅ 예전에 저장된 매핑도 실행 전에 한 번 더 확인(SQL에 그대로 붙는 값들)
        for (Map<String, Object> m : allMappings) {
            validateMappingNames((String) m.get("srcDb"), (String) m.get("srcTable"), (String) m.get("srcColumn"),
                                 tgtTable, (String) m.get("tgtColumn"));
        }

        Map<String, List<Map<String, Object>>> bySource = new java.util.LinkedHashMap<>();
        for (Map<String, Object> m : allMappings) {
            String db = (String) m.get("srcDb");
            bySource.computeIfAbsent(db, k -> new ArrayList<>()).add(m);
        }

        int total = 0;
        for (Map.Entry<String, List<Map<String, Object>>> entry : bySource.entrySet()) {
            total += runSyncForSource(tgtTable, facCode, entry.getKey(), entry.getValue(), empId, desc);
        }
        return total;
    }

    private static void validateMappingNames(String srcDb, String srcTable, String srcColumn,
                                             String tgtTable, String tgtColumn) {
        if (srcDb != null) SourceDbDialect.requireValidIdentifier(srcDb, "스키마명");
        if (srcTable != null) SourceDbDialect.requireValidTableName(srcTable);
        if (srcColumn != null) SourceDbDialect.requireValidIdentifier(srcColumn, "소스 컬럼명");
        if (tgtTable != null) SourceDbDialect.requireValidIdentifier(tgtTable, "대상 테이블명");
        if (tgtColumn != null) SourceDbDialect.requireValidIdentifier(tgtColumn, "대상 컬럼명");
    }

    private int runSyncForSource(String tgtTable, String facCode, String srcDb,
                                  List<Map<String, Object>> mappings, String empId, boolean desc) {
        String syncStatus = "SUCCESS";
        String errorMsg = null;
        int count = 0;
        try {
            if (tgtTable.startsWith("bot_prc_temp")) {
                count = executeTempSync(tgtTable, facCode, srcDb, mappings, empId, desc);
            } else if (tgtTable.startsWith("bot_mst_")) {
                count = executeMstSync(tgtTable, srcDb, mappings);
            } else {
                count = executePrcSync(tgtTable, facCode, srcDb, mappings, desc);
            }
        } catch (Exception e) {
            syncStatus = "FAIL";
            errorMsg = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            if (errorMsg.length() > 500) errorMsg = errorMsg.substring(0, 500);
            System.err.println("[SYNC] 오류 (srcDb=" + srcDb + "): " + e.getMessage());
            throw e;
        } finally {
            try {
                Map<String, Object> logParam = new HashMap<>();
                logParam.put("tgtTable",   tgtTable);
                logParam.put("srcDb",      srcDb);
                logParam.put("facCode",    facCode == null || facCode.isBlank() ? null : facCode);
                logParam.put("errorMsg",   errorMsg);
                logParam.put("syncCount",  count);
                logParam.put("syncStatus", syncStatus);
                logParam.put("empId",      empId);
                botAdmSysDao.insertSyncLog(logParam);
                
                // ✅ 추가 — 자동스케줄이 "마지막 실행 후 몇 시간 지났는지" 판단할 수 있도록 시각 기록
                //    (실패했을 땐 안 남김 — 실패는 즉시 재시도 대상으로 남아있어야 하므로)
                if ("SUCCESS".equals(syncStatus)) {
                    updateLastSyncAt(tgtTable, facCode, srcDb);
                }
                
            } catch (Exception logEx) {
                System.err.println("[SYNC] 이력 저장 실패: " + logEx.getMessage());
            }
        }
        return count;
    }
    
    /** ✅ 동기화 성공 시 sync_config.last_sync_at을 지금 시각으로 갱신.
     *  facCode가 NULL인 조합도 정확히 매칭되도록 널세이프 비교(<=>) 사용. */
    private void updateLastSyncAt(String tgtTable, String facCode, String srcDb) {
        try {
            String sql = "UPDATE ez_bot_mes.bot_adm_sync_config SET last_sync_at = NOW() "
                       + "WHERE tgt_table = ? AND src_db = ? AND fac_code <=> ?";
            botJdbcTemplate.update(sql, tgtTable, srcDb, facCode);
        } catch (Exception e) {
            System.err.println("[SYNC] last_sync_at 갱신 실패: " + e.getMessage());
        }
    }

    /** ✅ bot_adm_mapping_fac에서 (srcDb, fac_code)에 매핑된 PLC ID(src_fac_id) 목록을 조회.
     *  매핑이 없으면 빈 리스트 반환 (호출부에서 "필터 못 만듦" 경고 처리). */
    private List<String> getSourcePlcIds(String srcDb, String facCode) {
        if (facCode == null || facCode.isEmpty()) return new ArrayList<>();
        try {
            return botJdbcTemplate.queryForList(
                "SELECT src_fac_id FROM ez_bot_mes.bot_adm_mapping_fac " +
                "WHERE src_db = ? AND fac_code = ? AND use_yn = 'Y'",
                String.class, srcDb, facCode
            );
        } catch (Exception e) {
            System.err.println("[SYNC] PLC 매핑 조회 실패: " + e.getMessage());
            return new ArrayList<>();
        }
    }

    /** ✅ (설비 필터 SQL조각, 바인딩파라미터) 를 만들어준다.
     *  mappings 안에서 tgtColumn='fac_code'에 매핑된 실제 소스 컬럼명(예: plc_id)을 찾고,
     *  bot_adm_mapping_fac에서 그 설비(facCode)에 해당하는 PLC ID 목록을 조회해서
     *  "{소스컬럼} IN (?,?,...)" 형태의 WHERE 조각을 만든다.
     *  매핑을 못 찾으면 빈 문자열을 반환하고 경고 로그를 남긴다 (예전처럼 전체 데이터가 섞여 들어가는 걸 방지하기 위한 안전장치). */
    private String buildPlcFilterClause(List<Map<String, Object>> mappings, String srcDb, String facCode,
                                         List<Object> outParams) {
        if (facCode == null || facCode.isEmpty()) return "";

        String plcSrcCol = findSrcColumnForTgt(mappings, "fac_code");
        if (plcSrcCol == null) {
            System.out.println("[SYNC] ⚠️ fac_code에 매핑된 소스 컬럼(PLC 식별자)을 못 찾음 — 설비 필터 없이 진행됩니다");
            return "";
        }

        List<String> plcIds = getSourcePlcIds(srcDb, facCode);
        if (plcIds.isEmpty()) {
            System.out.println("[SYNC] ⚠️ bot_adm_mapping_fac에 (" + srcDb + ", " + facCode + ") 매핑이 없음 — 설비 필터 없이 진행됩니다 (여러 설비 데이터가 섞여 들어갈 수 있음)");
            return "";
        }

        String placeholders = String.join(",", Collections.nCopies(plcIds.size(), "?"));
        outParams.addAll(plcIds);
        System.out.println("[SYNC] 설비 필터 적용: " + plcSrcCol + " IN " + plcIds);
        return plcSrcCol + " IN (" + placeholders + ")";
    }

    private int executeTempSync(String tgtTable, String facCode, String srcDb,
                                 List<Map<String, Object>> mappings, String empId) {
        return executeTempSync(tgtTable, facCode, srcDb, mappings, empId, false);
    }

    private int executeTempSync(String tgtTable, String facCode, String srcDb,
                                 List<Map<String, Object>> mappings, String empId, boolean desc) {

        String srcTable = (String) mappings.get(0).get("srcTable");

        // ✅ DESC(최신순)면 커서(lastCode) 필터 자체를 안 씀 - 그냥 최신 maxCount건만 추가로 가져옴
        int maxCount;
        long lastCode = 0L;
        if (!desc) {
            Map<String, Object> config = getSyncConfig(tgtTable, facCode, srcDb);
            int cfgMaxCount = config != null && config.get("maxCount") != null
                           ? ((Number) config.get("maxCount")).intValue() : 1000;
            maxCount = cfgMaxCount;

            lastCode = config != null && config.get("lastCode") != null
                           ? ((Number) config.get("lastCode")).longValue() : 0L;

            // ✅ lastCode가 0이면 챗봇 DB의 MAX(temp_code)를 시작점으로 사용
            //    → sync_config가 새로 생성됐거나 last_code가 NULL인 경우 중복 방지
            if (lastCode == 0L && facCode != null && !facCode.isEmpty()) {
                try {
                    String maxSql = "SELECT IFNULL(MAX(CAST(temp_code AS UNSIGNED)), 0) " +
                                    "FROM ez_bot_mes." + tgtTable + " WHERE fac_code = ?";
                    Long dbMax = botJdbcTemplate.queryForObject(maxSql, Long.class, facCode);
                    if (dbMax != null && dbMax > 0L) {
                        lastCode = dbMax;
                        System.out.println("[SYNC-TEMP] lastCode 0 → DB MAX로 대체: " + lastCode);
                    }
                } catch (Exception e) {
                    System.err.println("[SYNC-TEMP] DB MAX 조회 실패 (무시): " + e.getMessage());
                }
            }
        } else {
            Map<String, Object> config = getSyncConfig(tgtTable, facCode, srcDb);
            maxCount = config != null && config.get("maxCount") != null
                       ? ((Number) config.get("maxCount")).intValue() : 1000;
            System.out.println("[SYNC-TEMP] DESC(최신순) 모드 - 커서 무시하고 최근 " + maxCount + "건만 추가 조회");
        }

        StringBuilder insertCols = new StringBuilder("temp_code, fac_code, measured_dt");
        StringBuilder selectCols = new StringBuilder("snapshot_id, ?, record_time");

        for (Map<String, Object> m : mappings) {
            String tgtCol = (String) m.get("tgtColumn");
            if (TEMP_FIXED_COLS.contains(tgtCol)) continue;
            insertCols.append(", ").append(tgtCol);
            selectCols.append(", ").append(m.get("srcColumn"));
        }

        String order = desc ? "DESC" : "ASC";

        // ✅ 설비(PLC) 필터 — 여러 설비 데이터가 섞인 소스에서 이 fac_code에 해당하는 것만 걸러냄
        List<Object> plcParams = new ArrayList<>();
        String plcFilter = buildPlcFilterClause(mappings, srcDb, facCode, plcParams);

        StringBuilder whereClauseBuf = new StringBuilder();
        List<Object> whereParams = new ArrayList<>();
        if (!desc) {
            whereClauseBuf.append("snapshot_id > ?");
            whereParams.add(lastCode);
        }
        if (!plcFilter.isEmpty()) {
            if (whereClauseBuf.length() > 0) whereClauseBuf.append(" AND ");
            whereClauseBuf.append(plcFilter);
            whereParams.addAll(plcParams);
        }
        String whereClause = whereClauseBuf.length() > 0 ? " WHERE " + whereClauseBuf : "";

        int count;
        if (isSameServer(srcDb)) {
            String sql = "INSERT INTO ez_bot_mes." + tgtTable
                       + " (" + insertCols + ") "
                       + "SELECT " + selectCols
                       + " FROM " + srcTableRef(srcDb, srcTable)
                       + whereClause
                       + " ORDER BY snapshot_id " + order + " LIMIT ?";
            System.out.println("[SYNC-TEMP] 같은서버 SQL(" + order + "): " + sql);

            List<Object> execParams = new ArrayList<>();
            execParams.add(facCode);           // selectCols의 "?, record_time" 자리
            execParams.addAll(whereParams);     // WHERE절 바인딩 (snapshot_id 커서 + PLC 필터)
            execParams.add(maxCount);           // LIMIT
            count = botJdbcTemplate.update(sql, execParams.toArray());
        } else {
            JdbcTemplate mesJt = getMesJdbcTemplate(srcDb);
            // ✅ 건수 제한은 원천 DB 종류에 맞춰 붙인다(MariaDB/PG LIMIT, MSSQL TOP, Oracle FETCH FIRST)
            String selectSql = dialectOf(srcDb).applyLimit(
                    // 2026-12-02 수정: 예전엔 "?, record_time, …" 의 '?'(같은서버 INSERT…SELECT 용 fac_code 자리)가
                    //   그대로 남아 "Parameter at position … is not set" 으로 실패했다 — 별도서버는 fac_code 를 자바에서 넣는다
                    "SELECT snapshot_id, " + selectCols.toString().substring(selectCols.indexOf("?, ") + 3)
                  + " FROM " + srcTable
                  + whereClause + " ORDER BY snapshot_id " + order, maxCount);
            System.out.println("[SYNC-TEMP] 별도서버 SELECT(" + order + "): " + selectSql);

            List<Object> selectParams = new ArrayList<>(whereParams);
            List<Map<String, Object>> rows = mesJt.queryForList(selectSql, selectParams.toArray());

            String insertSql = "INSERT INTO ez_bot_mes." + tgtTable
                             + " (" + insertCols + ") VALUES ("
                             + repeat("?", insertCols.toString().split(",").length) + ")";

            count = 0;
            List<Object[]> batchParams = new ArrayList<>();
            for (Map<String, Object> row : rows) {
                List<Object> params = new ArrayList<>();
                params.add(row.get("snapshot_id"));
                params.add(facCode);
                List<Object> vals = new ArrayList<>(row.values());
                for (int i = 1; i < vals.size(); i++) params.add(vals.get(i));
                batchParams.add(params.toArray());
                if (batchParams.size() >= 1000) {
                    botJdbcTemplate.batchUpdate(insertSql, batchParams);
                    count += batchParams.size();
                    batchParams.clear();
                }
            }
            if (!batchParams.isEmpty()) {
                botJdbcTemplate.batchUpdate(insertSql, batchParams);
                count += batchParams.size();
            }
        }

        // ✅ DESC(최신순) 모드는 커서를 절대 갱신하지 않는다.
        //    커서를 이 배치의 MAX로 올려버리면, 예전 커서~이번 최신배치 시작점 사이 구간이
        //    ASC(순차) 동기화에서 영원히 스킵돼버리기 때문.
        if (!desc && count > 0) {
            JdbcTemplate mesJt = getMesJdbcTemplate(srcDb);
            String plcFilterForMax = plcFilter.isEmpty() ? "" : " AND " + plcFilter;
            boolean same = isSameServer(srcDb);
            String maxSql = same
                ? "SELECT MAX(snapshot_id) FROM (SELECT snapshot_id FROM " + srcTableRef(srcDb, srcTable)
                  + " WHERE snapshot_id > ?" + plcFilterForMax + " ORDER BY snapshot_id ASC LIMIT ?) t"
                : "SELECT MAX(snapshot_id) FROM (" + dialectOf(srcDb).applyLimit(
                      "SELECT snapshot_id FROM " + srcTable
                    + " WHERE snapshot_id > ?" + plcFilterForMax + " ORDER BY snapshot_id ASC", maxCount) + ") t";
            List<Object> maxParams = new ArrayList<>();
            maxParams.add(lastCode);
            maxParams.addAll(plcParams);
            if (same) maxParams.add(maxCount);
            Long newLastCode = mesJt.queryForObject(maxSql, Long.class, maxParams.toArray());

            Map<String, Object> codeParam = new HashMap<>();
            codeParam.put("tgtTable", tgtTable);
            codeParam.put("facCode",  facCode);
            codeParam.put("srcDb",    srcDb);
            codeParam.put("lastCode", newLastCode);
            codeParam.put("empId",    empId);
            botAdmSysDao.updateLastCode(codeParam);
        } else if (desc) {
            System.out.println("[SYNC-TEMP] DESC 모드 — 커서(lastCode) 갱신 생략함 (순차 동기화 재개 지점 보존)");
        }

        return count;
    }

    private List<Map<String, Object>> sortMappings(List<Map<String, Object>> mappings) {
        List<Map<String, Object>> sorted = new ArrayList<>(mappings);
        sorted.sort(new Comparator<Map<String, Object>>() {
            @Override
            public int compare(Map<String, Object> a, Map<String, Object> b) {
                boolean aConvert = CONVERT_COLS.containsKey(a.get("tgtColumn"));
                boolean bConvert = CONVERT_COLS.containsKey(b.get("tgtColumn"));
                if (aConvert && !bConvert) return -1;
                if (!aConvert && bConvert) return  1;
                return 0;
            }
        });
        return sorted;
    }

    private static class ColSql {
        StringBuilder insertCols = new StringBuilder();
        StringBuilder selectCols = new StringBuilder();
        StringBuilder updateCols = new StringBuilder();
    }

    private ColSql buildColSql(List<Map<String, Object>> sorted) {
        ColSql col = new ColSql();
        for (int i = 0; i < sorted.size(); i++) {
            Map<String, Object> m = sorted.get(i);
            String tgtCol = (String) m.get("tgtColumn");
            String srcCol = (String) m.get("srcColumn");
            if (i > 0) {
                col.insertCols.append(", ");
                col.selectCols.append(", ");
            }
            if (CONVERT_COLS.containsKey(tgtCol)) {
                String mesCol = CONVERT_COLS.get(tgtCol);
                col.insertCols.append(mesCol).append(", ").append(tgtCol);
                col.selectCols.append(srcCol).append(", ").append(srcCol);
                if (i > 0) col.updateCols.append(", ");
                col.updateCols.append(mesCol).append(" = VALUES(").append(mesCol).append("), ")
                    .append(tgtCol).append(" = VALUES(").append(tgtCol).append(")");
            } else {
                col.insertCols.append(tgtCol);
                col.selectCols.append(srcCol);
                if (i > 0) {
                    if (col.updateCols.length() > 0) col.updateCols.append(", ");
                    col.updateCols.append(tgtCol).append(" = VALUES(").append(tgtCol).append(")");
                }
            }
        }
        return col;
    }

    private boolean isSameServer(String srcDb) {
        return sourceRegistry.isSameServer(srcDb);
    }

    /* ══ 기준정보 동기화 ══ */
    private int executeMstSync(String tgtTable, String srcDb,
                                List<Map<String, Object>> mappings) {
        List<Map<String, Object>> sorted = sortMappings(mappings);
        String srcTable = (String) sorted.get(0).get("srcTable");
        ColSql col = buildColSql(sorted);

        if (isSameServer(srcDb)) {
            String sql = "INSERT INTO ez_bot_mes." + tgtTable
                       + " (" + col.insertCols + ") "
                       + "SELECT " + col.selectCols
                       + " FROM " + srcTableRef(srcDb, srcTable)
                       + " ON DUPLICATE KEY UPDATE "
                       + col.updateCols + ", updated_at = NOW()";
            System.out.println("[SYNC-MST] 같은서버 SQL: " + sql);
            return botJdbcTemplate.update(sql);
        } else {
            return executeMstSyncTwoStep(tgtTable, srcDb, srcTable, sorted, col);
        }
    }

    /* ══ 기준정보 2단 동기화 (별도 서버) ══ */
    private int executeMstSyncTwoStep(String tgtTable, String srcDb, String srcTable,
                                       List<Map<String, Object>> sorted, ColSql col) {
        JdbcTemplate mesJt = getMesJdbcTemplate(srcDb);

        Map<String, Integer> colMaxLen = new HashMap<>();
        botJdbcTemplate.query(
            "SELECT COLUMN_NAME, CHARACTER_MAXIMUM_LENGTH " +
            "FROM information_schema.COLUMNS " +
            "WHERE TABLE_SCHEMA='ez_bot_mes' AND TABLE_NAME=? AND CHARACTER_MAXIMUM_LENGTH IS NOT NULL",
            new Object[]{tgtTable},
            rs -> { colMaxLen.put(rs.getString(1), rs.getInt(2)); }
        );

        String selectSql = "SELECT " + col.selectCols + " FROM " + srcTable;
        System.out.println("[SYNC-MST] 별도서버 SELECT: " + selectSql);
        List<Map<String, Object>> rows = mesJt.queryForList(selectSql);
        if (rows.isEmpty()) return 0;

        List<String> tgtCols = new ArrayList<>();
        for (Map<String, Object> m : sorted) tgtCols.add((String) m.get("tgtColumn"));

        String insertSql = "INSERT INTO ez_bot_mes." + tgtTable
                         + " (" + col.insertCols + ") VALUES ("
                         + repeat("?", tgtCols.size()) + ")"
                         + " ON DUPLICATE KEY UPDATE "
                         + col.updateCols + ", updated_at = NOW()";
        System.out.println("[SYNC-MST] 별도서버 INSERT: " + insertSql);

        int count = 0;
        List<Object[]> batchParams = new ArrayList<>();
        for (Map<String, Object> row : rows) {
            batchParams.add(extractParamsTrimmed(row, tgtCols, colMaxLen));
            if (batchParams.size() >= 1000) {
                botJdbcTemplate.batchUpdate(insertSql, batchParams);
                count += batchParams.size();
                batchParams.clear();
            }
        }
        if (!batchParams.isEmpty()) {
            botJdbcTemplate.batchUpdate(insertSql, batchParams);
            count += batchParams.size();
        }
        return count;
    }

    /* ══ 실적 동기화 ══ */
    private int executePrcSync(String tgtTable, String facCode, String srcDb,
                                List<Map<String, Object>> mappings) {
        return executePrcSync(tgtTable, facCode, srcDb, mappings, false);
    }

    private int executePrcSync(String tgtTable, String facCode, String srcDb,
                                List<Map<String, Object>> mappings, boolean desc) {
        List<Map<String, Object>> sorted = sortMappings(mappings);
        String srcTable = (String) sorted.get(0).get("srcTable");

        Map<String, Object> config = getSyncConfig(tgtTable, facCode, srcDb);
        int maxCount = config != null && config.get("maxCount") != null
                       ? ((Number) config.get("maxCount")).intValue() : 1000;

        // ✅ PRC_FIXED_COLS(fac_code)를 제외한 매핑만 사용
        List<Map<String, Object>> filtered = new ArrayList<>();
        boolean hasFacCode = false;
        for (Map<String, Object> m : sorted) {
            if (PRC_FIXED_COLS.contains(m.get("tgtColumn"))) {
                hasFacCode = true; // 매핑에 fac_code가 있었음 → 드롭다운 값으로 대체
                continue;
            }
            filtered.add(m);
        }

        ColSql col = buildColSql(filtered);

        // fac_code 컬럼이 챗봇 테이블에 있으면 INSERT 컬럼에 추가 (드롭다운 값으로)
        String facColInsert = "";
        String facColSelect = "";
        if (facCode != null && !facCode.isEmpty()) {
            facColInsert = ", fac_code";
            facColSelect = ", ?"; // 파라미터 바인딩
        }

        String order = desc ? "DESC" : "ASC";

        // ✅ 정렬 기준 컬럼 결정: updated_at 있으면 그걸로, 없으면 테이블별 실제 시간 컬럼(work_strt/alarm_dt)의
        //    매핑된 소스 컬럼명을 찾아서 그걸로 정렬. 둘 다 없으면 정렬 없음(최신순 보장 안 됨을 로그로 남김).
        String sortSrcCol = findSrcColumnForTgt(sorted, PRC_SORT_TARGET_COL.get(tgtTable));

        if (isSameServer(srcDb)) {
            String orderBy = "";
            try {
                List<Map<String, Object>> cols = botJdbcTemplate.queryForList(
                    "SELECT COLUMN_NAME FROM information_schema.COLUMNS " +
                    "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? AND COLUMN_NAME = 'updated_at'",
                    srcDb, srcTable
                );
                if (!cols.isEmpty()) {
                    orderBy = " ORDER BY updated_at " + order;
                } else if (sortSrcCol != null) {
                    orderBy = " ORDER BY " + sortSrcCol + " " + order;
                    System.out.println("[SYNC-PRC] updated_at 없음 → " + sortSrcCol + " 기준으로 정렬");
                } else {
                    System.out.println("[SYNC-PRC] ⚠️ 정렬 기준 컬럼을 못 찾음 — " + order + " 순서가 보장되지 않습니다");
                }
            } catch (Exception ignored) {}

            // ✅ 설비(PLC) 필터 — 여러 설비 데이터가 섞인 소스에서 이 fac_code에 해당하는 것만 걸러냄
            List<Object> plcParams = new ArrayList<>();
            String plcFilter = buildPlcFilterClause(sorted, srcDb, facCode, plcParams);
            String whereClause = plcFilter.isEmpty() ? "" : " WHERE " + plcFilter;

            String sql = "INSERT INTO ez_bot_mes." + tgtTable
                       + " (" + col.insertCols + facColInsert + ") "
                       + "SELECT " + col.selectCols + facColSelect
                       + " FROM " + srcTableRef(srcDb, srcTable)
                       + whereClause
                       + orderBy + " LIMIT ?"
                       + " ON DUPLICATE KEY UPDATE "
                       + col.updateCols
                       + (col.updateCols.length() > 0 ? ", " : "") + "fac_code = VALUES(fac_code)"
                       + ", updated_at = NOW()";
            System.out.println("[SYNC-PRC] 같은서버 SQL(" + order + "): " + sql);

            List<Object> execParams = new ArrayList<>();
            if (facCode != null && !facCode.isEmpty()) execParams.add(facCode); // facColSelect ", ?" 자리
            execParams.addAll(plcParams);                                       // WHERE절 바인딩
            execParams.add(maxCount);                                           // LIMIT
            return botJdbcTemplate.update(sql, execParams.toArray());
        } else {
            List<Object> plcParamsTwoStep = new ArrayList<>();
            String plcFilterTwoStep = buildPlcFilterClause(sorted, srcDb, facCode, plcParamsTwoStep);
            return executePrcSyncTwoStep(tgtTable, facCode, srcDb, srcTable, filtered, col, maxCount, desc,
                                          sortSrcCol, plcFilterTwoStep, plcParamsTwoStep);
        }
    }

    /** 매핑 목록에서 특정 tgtColumn에 대응하는 실제 소스 컬럼명을 찾는다. 없으면 null. */
    private String findSrcColumnForTgt(List<Map<String, Object>> mappings, String tgtCol) {
        if (tgtCol == null) return null;
        for (Map<String, Object> m : mappings) {
            if (tgtCol.equals(m.get("tgtColumn"))) {
                return (String) m.get("srcColumn");
            }
        }
        return null;
    }

    /* ══ 실적 2단 동기화 (별도 서버) ══ */
    private int executePrcSyncTwoStep(String tgtTable, String facCode, String srcDb,
                                       String srcTable, List<Map<String, Object>> sorted,
                                       ColSql col, int maxCount, boolean desc, String sortSrcCol,
                                       String plcFilter, List<Object> plcParams) {
        JdbcTemplate mesJt = getMesJdbcTemplate(srcDb);

        Map<String, Integer> colMaxLen = new HashMap<>();
        botJdbcTemplate.query(
            "SELECT COLUMN_NAME, CHARACTER_MAXIMUM_LENGTH " +
            "FROM information_schema.COLUMNS " +
            "WHERE TABLE_SCHEMA='ez_bot_mes' AND TABLE_NAME=? AND CHARACTER_MAXIMUM_LENGTH IS NOT NULL",
            new Object[]{tgtTable},
            rs -> { colMaxLen.put(rs.getString(1), rs.getInt(2)); }
        );

        String order = desc ? "DESC" : "ASC";

        // ✅ 소스 테이블에 updated_at 컬럼이 있는지 확인 후 정렬 컬럼 결정
        String orderBy = "";
        try {
            List<Map<String, Object>> cols = mesJt.queryForList(
                dialectOf(srcDb).hasColumnSql("updated_at"),
                srcTable
            );
            if (!cols.isEmpty()) {
                orderBy = " ORDER BY updated_at " + order;
            } else if (sortSrcCol != null) {
                orderBy = " ORDER BY " + sortSrcCol + " " + order;
                System.out.println("[SYNC-PRC] updated_at 없음 → " + sortSrcCol + " 기준으로 정렬");
            } else {
                System.out.println("[SYNC-PRC] ⚠️ 정렬 기준 컬럼을 못 찾음 — " + order + " 순서가 보장되지 않습니다");
            }
        } catch (Exception ignored) {}

        String whereClause = plcFilter.isEmpty() ? "" : " WHERE " + plcFilter;
        String selectSql = dialectOf(srcDb).applyLimit(
                "SELECT " + col.selectCols + " FROM " + srcTable + whereClause + orderBy, maxCount);
        System.out.println("[SYNC-PRC] 별도서버 SELECT(" + order + "): " + selectSql);

        List<Map<String, Object>> rows = mesJt.queryForList(selectSql, plcParams.toArray());
        if (rows.isEmpty()) return 0;

        List<String> tgtCols = new ArrayList<>();
        for (Map<String, Object> m : sorted) tgtCols.add((String) m.get("tgtColumn"));

        // ✅ fac_code 컬럼 추가 (드롭다운 선택값으로 고정)
        String insertColStr = col.insertCols.toString();
        String updateColStr = col.updateCols.toString();
        if (facCode != null && !facCode.isEmpty()) {
            insertColStr += ", fac_code";
            updateColStr += (updateColStr.length() > 0 ? ", " : "") + "fac_code = VALUES(fac_code)";
        }

        String insertSql = "INSERT INTO ez_bot_mes." + tgtTable
                         + " (" + insertColStr + ") VALUES ("
                         + repeat("?", tgtCols.size() + (facCode != null && !facCode.isEmpty() ? 1 : 0)) + ")"
                         + " ON DUPLICATE KEY UPDATE "
                         + updateColStr + ", updated_at = NOW()";
        System.out.println("[SYNC-PRC] 별도서버 INSERT: " + insertSql);

        int count = 0;
        List<Object[]> batchParams = new ArrayList<>();
        for (Map<String, Object> row : rows) {
            Object[] base = extractParamsTrimmed(row, tgtCols, colMaxLen);
            Object[] params;
            if (facCode != null && !facCode.isEmpty()) {
                // fac_code를 마지막 파라미터로 추가
                params = new Object[base.length + 1];
                System.arraycopy(base, 0, params, 0, base.length);
                params[base.length] = facCode;
            } else {
                params = base;
            }
            batchParams.add(params);
            if (batchParams.size() >= 1000) {
                botJdbcTemplate.batchUpdate(insertSql, batchParams);
                count += batchParams.size();
                batchParams.clear();
            }
        }
        if (!batchParams.isEmpty()) {
            botJdbcTemplate.batchUpdate(insertSql, batchParams);
            count += batchParams.size();
        }
        return count;
    }

    private String repeat(String s, int n) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            if (i > 0) sb.append(", ");
            sb.append(s);
        }
        return sb.toString();
    }

    private Object[] extractParams(Map<String, Object> row, List<String> tgtCols) {
        List<Object> vals = new ArrayList<>(row.values());
        Object[] params = new Object[tgtCols.size()];
        for (int i = 0; i < tgtCols.size() && i < vals.size(); i++) {
            params[i] = vals.get(i);
        }
        return params;
    }

    private Object[] extractParamsTrimmed(Map<String, Object> row, List<String> tgtCols,
                                           Map<String, Integer> colMaxLen) {
        List<Object> vals = new ArrayList<>(row.values());
        Object[] params = new Object[tgtCols.size()];
        for (int i = 0; i < tgtCols.size() && i < vals.size(); i++) {
            Object val = vals.get(i);
            String tgtCol = tgtCols.get(i);

            // ✅ Timestamp → "yyyy-MM-dd HH:mm:ss" 문자열 변환
            //    소스 DB DATETIME이 java.sql.Timestamp로 오는데
            //    챗봇 DB DATETIME 컬럼에 그대로 넣으면 형식 불일치 발생 가능
            if (val instanceof java.sql.Timestamp) {
                val = new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss")
                        .format((java.sql.Timestamp) val);
            }

            // String 타입이고 챗봇 컬럼 길이 정보가 있으면 자름
            if (val instanceof String && colMaxLen.containsKey(tgtCol)) {
                int maxLen = colMaxLen.get(tgtCol);
                String strVal = (String) val;
                if (strVal.length() > maxLen) {
                    System.out.println("[SYNC] 컬럼 길이 초과 트림: " + tgtCol
                        + " (" + strVal.length() + " → " + maxLen + ")");
                    val = strVal.substring(0, maxLen);
                }
            }
            params[i] = val;
        }
        return params;
    }

    @Override
    public Map<String, Object> getLastSyncTime(String tgtTable) {
        Map<String, Object> param = new HashMap<>();
        param.put("tgtTable", tgtTable);
        return botAdmSysDao.getLastSyncTime(param);
    }

    /* ══ MES 테이블 데이터 미리보기 (최근 N건) ══ */
    @Override
    public List<Map<String, Object>> previewMesTable(String srcDb, String tableName, int limit) {
        // ✅ 테이블명은 SQL에 그대로 붙으므로 허용 문자만 통과(SQL 주입 방지)
        SourceDbDialect.requireValidTableName(tableName);
        JdbcTemplate jt = getMesJdbcTemplate(srcDb);
        String tbl = isSameServer(srcDb) ? srcTableRef(srcDb, tableName) : tableName;
        String sql = dialectOf(srcDb).applyLimit("SELECT * FROM " + tbl, Math.min(limit, 100));
        return jt.queryForList(sql);
    }

    /* ══ 동기화 스케줄 목록 ══ */
    @Override
    public List<Map<String, Object>> getSyncScheduleList() {
        return botAdmSysDao.getSyncScheduleList(new HashMap<>());
    }

    /* ══ 동기화 이력 조회 ══ */
    @Override
    public List<Map<String, Object>> getSyncLogList(String tgtTable, String srcDb, String syncStatus, int limit) {
        Map<String, Object> param = new HashMap<>();
        param.put("tgtTable",   tgtTable);
        param.put("srcDb",      srcDb);
        param.put("syncStatus", syncStatus);
        param.put("limit",      limit > 0 ? limit : 50);
        return botAdmSysDao.getSyncLogList(param);
    }

    /* ══ PLC 목록 / 알람 폴더 그룹 — 설비 매핑 드롭다운 (2026-11-28)
     *   고른 출처(srcDb)의 연결로 그 출처의 tb_plc / tb_alarm_tag 를 읽는다. ez_scada 고정 없음.
     *   srcDb 가 없으면 SCADA_DB → MES_DB 순으로 첫 출처. 표가 없는 출처(다른 MES 등)는 빈 목록. ══ */
    @Override
    public List<Map<String, Object>> getPlcList(String srcDb) {
        String src = scadaListSource(srcDb);
        if (src == null) return List.of();
        try {
            return getMesJdbcTemplate(src).queryForList(
                "SELECT plc_id AS plcId, label AS label, plc_type AS plcType, enabled AS enabled FROM "
                + sourceRegistry.table(src, "tb_plc") + " ORDER BY plc_id");
        } catch (Exception e) {
            System.out.println("[getPlcList] " + src + " 에서 tb_plc 를 읽지 못함 — 빈 목록: " + e.getClass().getSimpleName());
            return List.of();
        }
    }

    @Override
    public List<Map<String, Object>> getAlarmFolderGroups(String srcDb) {
        String src = scadaListSource(srcDb);
        if (src == null) return List.of();
        try {
            return getMesJdbcTemplate(src).queryForList(
                "SELECT DISTINCT f.folder_id AS folderId, f.folder_name AS folderName, t.plc_id AS plcId, "
                + "p.label AS plcLabel, p.plc_type AS plcType, f.sort_order AS sortOrder "
                + "FROM " + sourceRegistry.table(src, "tb_alarm_tag") + " t "
                + "JOIN " + sourceRegistry.table(src, "tb_alarm_folder") + " f ON t.folder_id = f.folder_id "
                + "LEFT JOIN " + sourceRegistry.table(src, "tb_plc") + " p ON t.plc_id = p.plc_id "
                + "ORDER BY f.sort_order, f.folder_name");
        } catch (Exception e) {
            System.out.println("[getAlarmFolderGroups] " + src + " 에서 알람 폴더를 읽지 못함 — 빈 목록: " + e.getClass().getSimpleName());
            return List.of();
        }
    }

    private String scadaListSource(String srcDb) {
        if (srcDb != null && !srcDb.isBlank()) {
            if (!sourceRegistry.exists(srcDb)) throw new IllegalArgumentException("등록되지 않은 출처입니다: " + srcDb);
            return srcDb;
        }
        String s = sourceRegistry.firstOfKind(BotSourceRegistry.KIND_SCADA);
        return s != null ? s : sourceRegistry.firstOfKind(BotSourceRegistry.KIND_MES);
    }
    
    /* ══ 설비 매핑 목록 ══ */
    @Override
    public List<Map<String, Object>> getFacMappingList(String srcDb) {
        Map<String, Object> param = new HashMap<>();
        param.put("srcDb", srcDb);
        return botAdmSysDao.getFacMappingList(param);
    }

    /* ══ 설비 매핑 등록 ══ */
    @Override
    @Transactional("botTransactionManager")
    public void insertFacMapping(Map<String, Object> param) {
        botAdmSysDao.insertFacMapping(param);
    }

    /* ══ 설비 매핑 수정 ══ */
    @Override
    @Transactional("botTransactionManager")
    public void updateFacMapping(Map<String, Object> param) {
        botAdmSysDao.updateFacMapping(param);
    }

    /* ══ 설비 매핑 삭제 ══ */
    @Override
    @Transactional("botTransactionManager")
    public void deleteFacMapping(Long id) {
        Map<String, Object> param = new HashMap<>();
        param.put("id", id);
        botAdmSysDao.deleteFacMapping(param);
    }

    /* ══ 소스 전체 목록 (접속정보 포함) ══ */
    @Override
    public List<Map<String, Object>> getSourceListAll() {
        List<Map<String, Object>> rows = botAdmSysDao.getSourceListAll(new HashMap<>());
        for (Map<String, Object> r : rows) {
            // .env 에 계정 키가 있는지만 알려 준다 (값은 내보내지 않는다)
            Object key = r.get("credEnvKey");
            r.put("credStatus", sourceRegistry.credentialStatus(key == null ? null : String.valueOf(key),
                    String.valueOf(r.get("sourceKind"))));
            // 2026-12-22: 화면에서 저장한 계정 — 계정 이름만 풀어서 보여 주고 비밀번호는 있는지만
            Object enc = r.remove("dbUsernameEnc");
            String user = null;
            try {
                user = sourceSecret.decrypt(enc == null ? null : String.valueOf(enc));
            } catch (IllegalStateException e) {
                r.put("credError", e.getMessage());
            }
            r.put("dbUsername", user);
        }
        return rows;
    }

    /* ══ DB 접속 정보 저장 ══ */
    @Override
    @Transactional("botTransactionManager")
    public void saveSourceConnection(Map<String, Object> param) {
        // 2026-12-22: 계정·비밀번호는 화면에서 입력 → 암호화해 표에 저장. 비밀번호를 비워 두면 저장된 값을 그대로 둔다.
        Map<String, Object> p = new HashMap<>(param);
        p.remove("dbUsername");
        p.remove("dbPassword");
        if (param.containsKey("dbUsername")) {
            String user = trimOrNull(param.get("dbUsername"));
            String pass = param.get("dbPassword") == null ? "" : String.valueOf(param.get("dbPassword"));
            boolean clearPass = Boolean.TRUE.equals(param.get("clearPassword")) || "Y".equals(String.valueOf(param.get("clearPassword")));
            p.put("setUser", Boolean.TRUE);
            if (user == null) {
                // 계정을 비우면 비밀번호도 지운다 (.env 키가 있으면 그 계정을 쓴다)
                p.put("dbUsernameEnc", null);
                p.put("setPass", Boolean.TRUE);
                p.put("dbPasswordEnc", null);
            } else {
                p.put("dbUsernameEnc", sourceSecret.encrypt(user));
                if (!pass.isEmpty()) {
                    p.put("setPass", Boolean.TRUE);
                    p.put("dbPasswordEnc", sourceSecret.encrypt(pass));
                } else if (clearPass) {
                    p.put("setPass", Boolean.TRUE);
                    p.put("dbPasswordEnc", null);
                }
            }
        }
        botAdmSysDao.updateSourceConnection(p);
        // 접속정보(host/port/dbName/dbType/계정)가 바뀐 것이므로 캐시된 풀을 반드시 새로 만들어야 함
        evictSourceCache(String.valueOf(param.get("srcDb")));
    }

    /* ══ DB 연결 테스트 (5초 타임아웃으로 임시 DataSource 생성 후 즉시 해제) ══ */
    @Override
    public void testSourceConnection(Map<String, Object> param) {
        String dbType = String.valueOf(param.getOrDefault("dbType", "MARIADB_10")).trim().toUpperCase();
        String host   = String.valueOf(param.get("dbHost"));
        int    port   = sourceRegistry.port(param.get("dbPort"), dbType);
        String dbName = String.valueOf(param.get("dbName"));
        // 2026-12-22: 계정 — 화면에 입력한 값 → 저장된 값(암호문) → 예전 .env 키 순서. 비밀번호를 비워 두면 저장된 비밀번호.
        Object keyObj = param.get("credEnvKey");
        String key = keyObj == null ? null : String.valueOf(keyObj).trim();
        Map<String, Object> q = new HashMap<>();
        q.put("srcDb", param.get("srcDb"));
        Map<String, Object> saved = param.get("srcDb") == null ? null : botAdmSysDao.getSourceConnectionInfo(q);
        String[] savedCred = sourceRegistry.credentials(key,
                saved == null ? null : (String) saved.get("dbUsername"), saved == null ? null : (String) saved.get("dbPassword"));
        String typedUser = trimOrNull(param.get("dbUsername"));
        String typedPass = param.get("dbPassword") == null ? "" : String.valueOf(param.get("dbPassword"));
        String[] cred;
        if (typedUser != null) {
            cred = new String[] { typedUser, !typedPass.isEmpty() ? typedPass
                    : (typedUser.equals(savedCred[0]) ? savedCred[1] : "") };
        } else {
            cred = savedCred;
        }
        if (cred[0] == null) throw new IllegalArgumentException("계정을 입력해주세요.");
        String user = cred[0];
        String pass = cred[1] == null ? "" : cred[1];

        // ✅ 매번 새로 만들고 즉시 close (원본 dbcp: maxActive 1 / maxWait 5s → Hikari 최대 1 / 연결대기 5s)
        HikariDataSource ds = sourceRegistry.dataSource(dbType, host, port, dbName, user, pass);
        ds.setPoolName("bot-conn-test");
        ds.setMaximumPoolSize(1);
        ds.setMinimumIdle(0);
        ds.setConnectionTimeout(5000);
        ds.setValidationTimeout(3000);

        try {
            new JdbcTemplate(ds).queryForObject(SourceDbDialect.of(dbType).testQuery(), Integer.class);
        } finally {
            try { ds.close(); } catch (Exception ignored) {}
        }
    }
}