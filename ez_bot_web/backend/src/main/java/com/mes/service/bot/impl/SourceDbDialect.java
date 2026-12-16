package com.mes.service.bot.impl;

import java.util.regex.Pattern;

/**
 * 원천(소스) DB 종류별 SQL 차이를 한곳에 모은 것 — 챗봇 DB(ez_bot_mes)는 MariaDB 그대로이고,
 * 여기는 "원천 DB에서 읽는 SQL"만 다룬다(2026-10-25, D 2단계).
 *
 * <ul>
 *   <li>db_type 앞부분으로 종류를 정한다: MSSQL_* / ORACLE_* / POSTGRES* / 그 외(MARIADB_*) = MariaDB.</li>
 *   <li>MariaDB 결과는 기존 코드의 SQL과 글자까지 같게 유지한다(동작 변경 없음).</li>
 *   <li>지원 하한: MSSQL 2008(TOP), Oracle 12c(FETCH FIRST), PostgreSQL 9.x.</li>
 * </ul>
 */
public final class SourceDbDialect {

    public enum Kind { MARIADB, MSSQL, ORACLE, POSTGRES }

    /** 테이블명 허용 문자 — 영문/숫자/_/$/#, 스키마.테이블 한 단계까지. SQL 문자열에 그대로 붙이므로 꼭 검사한다. */
    private static final Pattern TABLE_NAME = Pattern.compile("^[A-Za-z0-9_$#]+(\\.[A-Za-z0-9_$#]+)?$");
    private static final Pattern IDENTIFIER = Pattern.compile("^[A-Za-z0-9_$#]+$");

    /** Oracle db_name 앞에 "SID:"를 붙이면 옛 SID 형식 URL로 접속한다(기본은 서비스명). */
    private static final String ORACLE_SID_PREFIX = "SID:";

    private final Kind kind;

    private SourceDbDialect(Kind kind) {
        this.kind = kind;
    }

    public static SourceDbDialect of(String dbType) {
        return new SourceDbDialect(kindOf(dbType));
    }

    public static SourceDbDialect mariadb() {
        return new SourceDbDialect(Kind.MARIADB);
    }

    public static Kind kindOf(String dbType) {
        String t = dbType == null ? "" : dbType.trim().toUpperCase();
        if (t.startsWith("MSSQL"))    return Kind.MSSQL;
        if (t.startsWith("ORACLE"))   return Kind.ORACLE;
        if (t.startsWith("POSTGRES")) return Kind.POSTGRES;
        return Kind.MARIADB;
    }

    public Kind kind() {
        return kind;
    }

    /* ── 접속 ── */

    public static int defaultPort(String dbType) {
        switch (kindOf(dbType)) {
            case MSSQL:    return 1433;
            case ORACLE:   return 1521;
            case POSTGRES: return 5432;
            default:       return 3306;
        }
    }

    public static String driverClass(String dbType) {
        switch (kindOf(dbType)) {
            case MSSQL:    return "com.microsoft.sqlserver.jdbc.SQLServerDriver";
            case ORACLE:   return "oracle.jdbc.OracleDriver";
            case POSTGRES: return "org.postgresql.Driver";
            default:       return "org.mariadb.jdbc.Driver";
        }
    }

    public static String jdbcUrl(String dbType, String host, int port, String dbName) {
        String t = dbType == null ? "" : dbType.trim().toUpperCase();
        switch (kindOf(t)) {
            case MSSQL: {
                String base = "jdbc:sqlserver://" + host + ":" + port + ";databaseName=" + dbName;
                if (t.equals("MSSQL_2022")) return base + ";encrypt=true;trustServerCertificate=true";
                return base + ";encrypt=false;trustServerCertificate=true";
            }
            case ORACLE:
                if (dbName.toUpperCase().startsWith(ORACLE_SID_PREFIX)) {
                    return "jdbc:oracle:thin:@" + host + ":" + port + ":" + dbName.substring(ORACLE_SID_PREFIX.length()).trim();
                }
                return "jdbc:oracle:thin:@//" + host + ":" + port + "/" + dbName;
            case POSTGRES:
                return "jdbc:postgresql://" + host + ":" + port + "/" + dbName;
            default:
                return "jdbc:mariadb://" + host + ":" + port + "/" + dbName;
        }
    }

    public String testQuery() {
        return kind == Kind.ORACLE ? "SELECT 1 FROM DUAL" : "SELECT 1";
    }

    /* ── 테이블/컬럼 목록 (키: tableName/tableComment, columnName/columnComment/dataType) ── */

    /** 바인딩: MariaDB만 (스키마명) 1개, 나머지는 접속한 DB/사용자 기준이라 없음. */
    public String tableListSql() {
        switch (kind) {
            case MSSQL:
                return "SELECT t.TABLE_NAME AS tableName, "
                     + "CAST(ep.value AS NVARCHAR(4000)) AS tableComment "
                     + "FROM INFORMATION_SCHEMA.TABLES t "
                     + "LEFT JOIN sys.extended_properties ep "
                     + "ON ep.major_id = OBJECT_ID(QUOTENAME(t.TABLE_SCHEMA) + '.' + QUOTENAME(t.TABLE_NAME)) "
                     + "AND ep.minor_id = 0 AND ep.class = 1 AND ep.name = 'MS_Description' "
                     + "WHERE t.TABLE_TYPE = 'BASE TABLE' "
                     + "ORDER BY t.TABLE_NAME";
            case ORACLE:
                return "SELECT t.TABLE_NAME AS \"tableName\", c.COMMENTS AS \"tableComment\" "
                     + "FROM USER_TABLES t "
                     + "LEFT JOIN USER_TAB_COMMENTS c ON c.TABLE_NAME = t.TABLE_NAME "
                     + "ORDER BY t.TABLE_NAME";
            case POSTGRES:
                return "SELECT t.table_name AS \"tableName\", "
                     + "obj_description(format('%I.%I', t.table_schema, t.table_name)::regclass, 'pg_class') AS \"tableComment\" "
                     + "FROM information_schema.tables t "
                     + "WHERE t.table_schema = current_schema() AND t.table_type = 'BASE TABLE' "
                     + "ORDER BY t.table_name";
            default:
                return "SELECT TABLE_NAME AS tableName, TABLE_COMMENT AS tableComment "
                     + "FROM information_schema.TABLES "
                     + "WHERE TABLE_SCHEMA = ? "
                     + "ORDER BY TABLE_NAME";
        }
    }

    /** 바인딩: MariaDB는 (스키마명, 테이블명), 나머지는 (테이블명). */
    public String columnListSql() {
        switch (kind) {
            case MSSQL:
                return "SELECT c.COLUMN_NAME AS columnName, "
                     + "CAST(ep.value AS NVARCHAR(4000)) AS columnComment, "
                     + "c.DATA_TYPE AS dataType "
                     + "FROM INFORMATION_SCHEMA.COLUMNS c "
                     + "LEFT JOIN sys.extended_properties ep "
                     + "ON ep.major_id = OBJECT_ID(QUOTENAME(c.TABLE_SCHEMA) + '.' + QUOTENAME(c.TABLE_NAME)) "
                     + "AND ep.minor_id = COLUMNPROPERTY(ep.major_id, c.COLUMN_NAME, 'ColumnId') "
                     + "AND ep.class = 1 AND ep.name = 'MS_Description' "
                     + "WHERE c.TABLE_NAME = ? "
                     + "ORDER BY c.ORDINAL_POSITION";
            case ORACLE:
                return "SELECT c.COLUMN_NAME AS \"columnName\", m.COMMENTS AS \"columnComment\", "
                     + "c.DATA_TYPE AS \"dataType\" "
                     + "FROM USER_TAB_COLUMNS c "
                     + "LEFT JOIN USER_COL_COMMENTS m ON m.TABLE_NAME = c.TABLE_NAME AND m.COLUMN_NAME = c.COLUMN_NAME "
                     + "WHERE c.TABLE_NAME = ? "
                     + "ORDER BY c.COLUMN_ID";
            case POSTGRES:
                return "SELECT c.column_name AS \"columnName\", "
                     + "col_description(format('%I.%I', c.table_schema, c.table_name)::regclass, c.ordinal_position::int) AS \"columnComment\", "
                     + "c.data_type AS \"dataType\" "
                     + "FROM information_schema.columns c "
                     + "WHERE c.table_schema = current_schema() AND c.table_name = ? "
                     + "ORDER BY c.ordinal_position";
            default:
                return "SELECT COLUMN_NAME AS columnName, COLUMN_COMMENT AS columnComment, "
                     + "DATA_TYPE AS dataType "
                     + "FROM information_schema.COLUMNS "
                     + "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? "
                     + "ORDER BY ORDINAL_POSITION";
        }
    }

    /** 접속한 DB에서 테이블(바인딩 1개)에 해당 컬럼이 있는지 — 결과 행이 있으면 있음. columnName은 코드 상수만 넘긴다. */
    public String hasColumnSql(String columnName) {
        switch (kind) {
            case MSSQL:
                return "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
                     + "WHERE TABLE_NAME = ? AND COLUMN_NAME = '" + columnName + "'";
            case ORACLE:
                return "SELECT COLUMN_NAME FROM USER_TAB_COLUMNS "
                     + "WHERE TABLE_NAME = ? AND LOWER(COLUMN_NAME) = '" + columnName.toLowerCase() + "'";
            case POSTGRES:
                return "SELECT column_name FROM information_schema.columns "
                     + "WHERE table_schema = current_schema() AND table_name = ? AND column_name = '" + columnName + "'";
            default:
                return "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                     + "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ? AND COLUMN_NAME = '" + columnName + "'";
        }
    }

    /* ── 건수 제한 ── */

    /**
     * "SELECT ..." 문장에 최대 n건 제한을 붙인다(n은 정수로 직접 넣는다 — MSSQL TOP은 바인딩이 까다로워서).
     * MSSQL은 맨 앞 SELECT를 "SELECT TOP (n)"으로 바꾸므로 sql은 반드시 SELECT로 시작해야 한다.
     */
    public String applyLimit(String sql, int n) {
        int limit = Math.max(0, n);
        switch (kind) {
            case MSSQL: {
                String trimmed = sql.trim();
                if (!trimmed.regionMatches(true, 0, "SELECT ", 0, 7)) {
                    throw new IllegalArgumentException("SELECT로 시작하지 않는 SQL에는 TOP을 붙일 수 없습니다: " + sql);
                }
                return "SELECT TOP (" + limit + ") " + trimmed.substring(7);
            }
            case ORACLE:
                return sql + " FETCH FIRST " + limit + " ROWS ONLY";
            default:
                return sql + " LIMIT " + limit;
        }
    }

    /* ── 입력 검사 ── */

    public static boolean isValidTableName(String tableName) {
        return tableName != null && TABLE_NAME.matcher(tableName).matches();
    }

    public static String requireValidTableName(String tableName) {
        if (!isValidTableName(tableName)) {
            throw new IllegalArgumentException("허용되지 않는 테이블명입니다: " + tableName);
        }
        return tableName;
    }

    /** 컬럼명·스키마명(srcDb)처럼 점 없는 이름 — 영문/숫자/_/$/# 만 */
    public static boolean isValidIdentifier(String name) {
        return name != null && IDENTIFIER.matcher(name).matches();
    }

    public static String requireValidIdentifier(String name, String label) {
        if (!isValidIdentifier(name)) {
            throw new IllegalArgumentException("허용되지 않는 " + label + "입니다: " + name);
        }
        return name;
    }
}
