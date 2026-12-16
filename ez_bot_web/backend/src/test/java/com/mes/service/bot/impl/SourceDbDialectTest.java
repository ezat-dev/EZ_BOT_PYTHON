package com.mes.service.bot.impl;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

import com.mes.service.bot.impl.SourceDbDialect.Kind;

/** 원천 DB 방언 — MariaDB는 기존 SQL과 같아야 하고, 나머지는 DB별 문법으로 바뀌어야 한다. */
class SourceDbDialectTest {

    @Test
    void kindFromDbType() {
        assertEquals(Kind.MARIADB, SourceDbDialect.kindOf("MARIADB_10"));
        assertEquals(Kind.MARIADB, SourceDbDialect.kindOf("MARIADB_5"));
        assertEquals(Kind.MARIADB, SourceDbDialect.kindOf(null));
        assertEquals(Kind.MARIADB, SourceDbDialect.kindOf(""));
        assertEquals(Kind.MSSQL, SourceDbDialect.kindOf("mssql_2008"));
        assertEquals(Kind.ORACLE, SourceDbDialect.kindOf("ORACLE_12"));
        assertEquals(Kind.POSTGRES, SourceDbDialect.kindOf("POSTGRES"));
    }

    @Test
    void mariadbSqlUnchanged() {
        SourceDbDialect d = SourceDbDialect.of("MARIADB_10");
        // 기존 BotAdmSysServiceImpl의 SQL 그대로
        assertEquals("SELECT TABLE_NAME AS tableName, TABLE_COMMENT AS tableComment "
                   + "FROM information_schema.TABLES WHERE TABLE_SCHEMA = ? ORDER BY TABLE_NAME", d.tableListSql());
        assertEquals("SELECT COLUMN_NAME AS columnName, COLUMN_COMMENT AS columnComment, DATA_TYPE AS dataType "
                   + "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? "
                   + "ORDER BY ORDINAL_POSITION", d.columnListSql());
        assertEquals("SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                   + "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ? AND COLUMN_NAME = 'updated_at'",
                     d.hasColumnSql("updated_at"));
        assertEquals("SELECT a FROM t ORDER BY a ASC LIMIT 1000", d.applyLimit("SELECT a FROM t ORDER BY a ASC", 1000));
        assertEquals("SELECT 1", d.testQuery());
    }

    @Test
    void applyLimitPerDb() {
        String sql = "SELECT snapshot_id, v FROM t WHERE snapshot_id > ? ORDER BY snapshot_id ASC";
        assertEquals("SELECT TOP (50) snapshot_id, v FROM t WHERE snapshot_id > ? ORDER BY snapshot_id ASC",
                     SourceDbDialect.of("MSSQL_2008").applyLimit(sql, 50));
        assertEquals(sql + " FETCH FIRST 50 ROWS ONLY", SourceDbDialect.of("ORACLE_12").applyLimit(sql, 50));
        assertEquals(sql + " LIMIT 50", SourceDbDialect.of("POSTGRES").applyLimit(sql, 50));
        assertEquals("SELECT TOP (0) * FROM t", SourceDbDialect.of("MSSQL_2022").applyLimit("SELECT * FROM t", -5));
        assertThrows(IllegalArgumentException.class,
                     () -> SourceDbDialect.of("MSSQL_2022").applyLimit("WITH x AS (SELECT 1) SELECT * FROM x", 5));
    }

    @Test
    void jdbcUrls() {
        assertEquals("jdbc:mariadb://h:3306/db", SourceDbDialect.jdbcUrl("MARIADB_10", "h", 3306, "db"));
        assertEquals("jdbc:sqlserver://h:1433;databaseName=db;encrypt=false;trustServerCertificate=true",
                     SourceDbDialect.jdbcUrl("MSSQL_2008", "h", 1433, "db"));
        assertEquals("jdbc:sqlserver://h:1433;databaseName=db;encrypt=true;trustServerCertificate=true",
                     SourceDbDialect.jdbcUrl("MSSQL_2022", "h", 1433, "db"));
        assertEquals("jdbc:oracle:thin:@//h:1521/ORCLPDB", SourceDbDialect.jdbcUrl("ORACLE_12", "h", 1521, "ORCLPDB"));
        assertEquals("jdbc:oracle:thin:@h:1521:ORCL", SourceDbDialect.jdbcUrl("ORACLE_12", "h", 1521, "SID:ORCL"));
        assertEquals("jdbc:postgresql://h:5432/db", SourceDbDialect.jdbcUrl("POSTGRES", "h", 5432, "db"));
        assertEquals("org.postgresql.Driver", SourceDbDialect.driverClass("POSTGRES"));
        assertEquals(5432, SourceDbDialect.defaultPort("POSTGRES"));
        assertEquals(1433, SourceDbDialect.defaultPort("MSSQL_2008"));
        assertEquals("SELECT 1 FROM DUAL", SourceDbDialect.of("ORACLE_21").testQuery());
    }

    @Test
    void metadataSqlKeepsCamelCaseKeys() {
        // Oracle/PG는 따옴표 별칭이어야 결과 키가 tableName 등으로 유지된다(대문자/소문자로 접히지 않게)
        for (String t : new String[] {"ORACLE_12", "POSTGRES"}) {
            SourceDbDialect d = SourceDbDialect.of(t);
            assertTrue(d.tableListSql().contains("AS \"tableName\""), t);
            assertTrue(d.columnListSql().contains("AS \"columnComment\""), t);
            assertFalse(d.tableListSql().contains("?"), t);
        }
        assertTrue(SourceDbDialect.of("MSSQL_2008").columnListSql().contains("MS_Description"));
    }

    @Test
    void tableNameValidation() {
        assertTrue(SourceDbDialect.isValidTableName("tb_temp_snapshot"));
        assertTrue(SourceDbDialect.isValidTableName("dbo.TB_WORK"));
        assertTrue(SourceDbDialect.isValidTableName("T$LOG#1"));
        assertFalse(SourceDbDialect.isValidTableName(null));
        assertFalse(SourceDbDialect.isValidTableName(""));
        assertFalse(SourceDbDialect.isValidTableName("t; DROP TABLE x"));
        assertFalse(SourceDbDialect.isValidTableName("t WHERE 1=1"));
        assertFalse(SourceDbDialect.isValidTableName("a.b.c"));
        assertFalse(SourceDbDialect.isValidTableName("t--"));
        assertThrows(IllegalArgumentException.class, () -> SourceDbDialect.requireValidTableName("x)"));
    }
}
