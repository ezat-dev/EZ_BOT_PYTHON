package com.mes.service.bot.impl;

import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import com.mes.common.config.SecretEnv;
import com.mes.common.config.SourceSecret;
import com.mes.dao.bot.BotAdmSysDao;
import com.zaxxer.hikari.HikariDataSource;

/**
 * 연동 출처(bot_adm_source) 연결 관리 — 2026-11-28 일원화.
 *
 * <ul>
 *   <li>출처 키(src_db)와 실제 스키마(db_schema)를 나눈다. "같은 서버" 출처는 봇 DB 풀로 {스키마}.{테이블} 을 읽고,
 *       별도 서버 출처는 출처별 풀(접속한 DB 기준)로 읽는다.</li>
 *   <li>계정·비밀번호는 cred_env_key 가 있으면 {@link SecretEnv}({KEY}_USERNAME / {KEY}_PASSWORD)에서,
 *       없으면 예전처럼 표의 db_username / db_password 에서 읽는다(이관 전 호환).</li>
 *   <li>"ez_scada 가 같은 서버에 있다"는 가정을 코드에 두지 않는다 — 기능은 출처 종류(source_kind)로 출처를 고른다.</li>
 * </ul>
 */
@Component
public class BotSourceRegistry {

    private static final Logger log = LoggerFactory.getLogger(BotSourceRegistry.class);
    private static final Pattern IDENT = Pattern.compile("^[A-Za-z0-9_]{1,64}$");

    public static final String KIND_MES = "MES_DB";
    public static final String KIND_SCADA = "SCADA_DB";
    public static final String KIND_PLC_API = "PLC_API";
    public static final String KIND_BIGDATA = "BIGDATA_API";

    @Autowired
    private BotAdmSysDao botAdmSysDao;

    @Autowired
    @Qualifier("botJdbcTemplate")
    private JdbcTemplate botJdbcTemplate;

    @Autowired(required = false)
    @Qualifier("legacyMesJdbcTemplate")
    private JdbcTemplate legacyMesJdbcTemplate;

    @Autowired
    private SecretEnv secretEnv;

    @Autowired
    private SourceSecret sourceSecret;

    private final Map<String, Map<String, Object>> infoCache = new ConcurrentHashMap<>();
    private final Map<String, HikariDataSource> dsCache = new ConcurrentHashMap<>();
    private final Map<String, JdbcTemplate> jtCache = new ConcurrentHashMap<>();
    private final Map<String, SourceDbDialect> dialectCache = new ConcurrentHashMap<>();

    /** 출처 한 행(비밀번호 열 제외) — 없으면 null */
    public Map<String, Object> info(String srcDb) {
        if (srcDb == null || srcDb.isBlank()) return null;
        return infoCache.computeIfAbsent(srcDb, k -> {
            Map<String, Object> p = new HashMap<>();
            p.put("srcDb", k);
            Map<String, Object> row = botAdmSysDao.getSourceConnectionInfo(p);
            if (row == null) return Map.of();
            Map<String, Object> copy = new HashMap<>(row);
            copy.remove("dbPassword");
            copy.remove("dbUsername");
            return copy;
        });
    }

    public boolean exists(String srcDb) {
        Map<String, Object> i = info(srcDb);
        return i != null && !i.isEmpty();
    }

    public boolean isSameServer(String srcDb) {
        Map<String, Object> i = info(srcDb);
        return i != null && "Y".equals(String.valueOf(i.get("isSameServer")));
    }

    public String kindOf(String srcDb) {
        Map<String, Object> i = info(srcDb);
        Object k = i == null ? null : i.get("sourceKind");
        return k == null ? KIND_MES : String.valueOf(k);
    }

    /** 실제 스키마 이름 — db_schema, 없으면 같은 서버는 src_db(예전 방식), 별도 서버는 db_name */
    public String schemaOf(String srcDb) {
        Map<String, Object> i = info(srcDb);
        String s = i == null ? null : str(i.get("dbSchema"));
        if (s == null) s = isSameServer(srcDb) ? srcDb : (i == null ? null : str(i.get("dbName")));
        if (s == null) s = srcDb;
        if (!IDENT.matcher(s).matches()) throw new IllegalArgumentException("스키마 이름이 올바르지 않습니다: " + s);
        return s;
    }

    /** SQL 에 넣을 테이블 표기 — 같은 서버면 {스키마}.{테이블}, 별도 서버면 접속한 DB 기준 테이블 이름 */
    public String table(String srcDb, String table) {
        SourceDbDialect.requireValidTableName(table);
        return isSameServer(srcDb) ? schemaOf(srcDb) + "." + table : table;
    }

    /** 종류가 kind 인 첫 출처(정렬 순서) — 없으면 null */
    public String firstOfKind(String kind) {
        for (Map<String, Object> s : botAdmSysDao.getSourceListAll(new HashMap<>())) {
            if (kind.equalsIgnoreCase(String.valueOf(s.get("sourceKind")))) return String.valueOf(s.get("srcDb"));
        }
        return null;
    }

    public List<Map<String, Object>> listAll() {
        return botAdmSysDao.getSourceListAll(new HashMap<>());
    }

    public SourceDbDialect dialect(String srcDb) {
        if (isSameServer(srcDb)) return SourceDbDialect.mariadb();
        if (!dialectCache.containsKey(srcDb)) jdbc(srcDb);
        return dialectCache.getOrDefault(srcDb, SourceDbDialect.mariadb());
    }

    public JdbcTemplate jdbc(String srcDb) {
        if (isSameServer(srcDb)) return botJdbcTemplate;
        JdbcTemplate cached = jtCache.get(srcDb);
        if (cached != null) return cached;
        JdbcTemplate built = build(srcDb);
        if (built != null) {
            jtCache.put(srcDb, built);
            return built;
        }
        // 접속정보가 아직 없는 출처(과거 방식) → legacy 빈, 없으면 봇 DB
        return legacyMesJdbcTemplate != null ? legacyMesJdbcTemplate : botJdbcTemplate;
    }

    /**
     * 계정 — {user, password} (값은 로그에 쓰지 않는다)
     * 2026-12-22: 화면에서 입력해 암호화 저장한 표의 값(db_username/db_password)이 먼저, 없으면 예전 .env {KEY}_USERNAME/_PASSWORD.
     */
    public String[] credentials(String credEnvKey, String tableUser, String tablePass) {
        if (tableUser != null && !tableUser.isBlank()) {
            try {
                String p = sourceSecret.decrypt(tablePass);
                return new String[] { sourceSecret.decrypt(tableUser), p == null ? "" : p };
            } catch (IllegalStateException e) {
                log.warn("[출처] 저장된 계정을 쓰지 못했습니다: {}", e.getMessage());
                return new String[] { null, null };
            }
        }
        if (credEnvKey != null && !credEnvKey.isBlank()) {
            return new String[] { secretEnv.get(credEnvKey + "_USERNAME"), secretEnv.get(credEnvKey + "_PASSWORD") };
        }
        return new String[] { null, null };
    }

    /** 화면용 — .env 에 계정 키가 있는지 (값은 돌려주지 않는다) */
    public Map<String, Boolean> credentialStatus(String credEnvKey, String kind) {
        Map<String, Boolean> m = new HashMap<>();
        if (credEnvKey == null || credEnvKey.isBlank()) return m;
        if (KIND_BIGDATA.equalsIgnoreCase(kind)) {
            m.put(credEnvKey + "_API_KEY", secretEnv.has(credEnvKey + "_API_KEY"));
        } else {
            m.put(credEnvKey + "_USERNAME", secretEnv.has(credEnvKey + "_USERNAME"));
            m.put(credEnvKey + "_PASSWORD", secretEnv.has(credEnvKey + "_PASSWORD"));
        }
        return m;
    }

    public HikariDataSource dataSource(String dbType, String host, int port, String dbName, String user, String pass) {
        HikariDataSource ds = new HikariDataSource();
        ds.setDriverClassName(SourceDbDialect.driverClass(dbType));
        ds.setJdbcUrl(SourceDbDialect.jdbcUrl(dbType, host, port, dbName));
        ds.setUsername(user);
        ds.setPassword(pass);
        return ds;
    }

    private JdbcTemplate build(String srcDb) {
        Map<String, Object> p = new HashMap<>();
        p.put("srcDb", srcDb);
        Map<String, Object> row;
        try {
            row = botAdmSysDao.getSourceConnectionInfo(p);
        } catch (Exception e) {
            log.warn("[출처] 접속정보 조회 실패 ({}): {}", srcDb, e.getMessage());
            return null;
        }
        if (row == null) return null;
        String host = str(row.get("dbHost"));
        String dbName = str(row.get("dbName"));
        String dbType = str(row.get("dbType"));
        if (host == null || dbName == null || dbType == null) return null;
        dbType = dbType.toUpperCase(Locale.ROOT);
        String[] cred = credentials(str(row.get("credEnvKey")), str(row.get("dbUsername")), str(row.get("dbPassword")));
        if (cred[0] == null) {
            log.warn("[출처] {} 계정이 없습니다 — 시스템 설정 › 연동 출처에서 계정을 입력해 주세요", srcDb);
            return null;
        }
        try {
            HikariDataSource ds = dataSource(dbType, host, port(row.get("dbPort"), dbType), dbName, cred[0], cred[1]);
            ds.setPoolName("bot-src-" + srcDb);
            ds.setMaximumPoolSize(5);
            ds.setMinimumIdle(1);
            ds.setConnectionTimeout(10000);
            SourceDbDialect dialect = SourceDbDialect.of(dbType);
            ds.setConnectionTestQuery(dialect.testQuery());
            dsCache.put(srcDb, ds);
            dialectCache.put(srcDb, dialect);
            return new JdbcTemplate(ds);
        } catch (Exception e) {
            log.warn("[출처] DataSource 생성 실패 ({}): {}", srcDb, e.getMessage());
            return null;
        }
    }

    public int port(Object portObj, String dbType) {
        try {
            return Integer.parseInt(String.valueOf(portObj));
        } catch (Exception e) {
            return SourceDbDialect.defaultPort(dbType);
        }
    }

    /** 접속정보가 바뀌면 캐시·풀을 모두 버린다. srcDb 가 null 이면 전부 */
    public void evict(String srcDb) {
        if (srcDb == null) {
            infoCache.clear();
            jtCache.clear();
            dialectCache.clear();
            dsCache.values().forEach(this::closeQuietly);
            dsCache.clear();
            return;
        }
        infoCache.remove(srcDb);
        jtCache.remove(srcDb);
        dialectCache.remove(srcDb);
        closeQuietly(dsCache.remove(srcDb));
    }

    private void closeQuietly(HikariDataSource ds) {
        if (ds != null) {
            try { ds.close(); } catch (Exception ignored) { }
        }
    }

    private static String str(Object o) {
        if (o == null) return null;
        String s = String.valueOf(o).trim();
        return s.isEmpty() ? null : s;
    }
}
