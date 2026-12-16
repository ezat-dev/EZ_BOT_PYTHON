package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotSysSchemaColumn;

/** 테이블 스키마 관리 — 실제 DDL(ALTER TABLE)을 실행한다. */
public interface BotSysSchemaService {

    /** TABLE_NAME, TABLE_COMMENT */
    List<Map<String, Object>> getTables();

    /** COLUMN_NAME, DATA_TYPE, length, num_precision, num_scale, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_COMMENT, COLUMN_KEY, ORDINAL_POSITION */
    List<Map<String, Object>> getColumns(String tableName);

    void addColumn(String tableName, BotSysSchemaColumn dto);

    void modifyColumn(String tableName, String columnName, BotSysSchemaColumn dto);

    void dropColumn(String tableName, String columnName);

    /** facCode를 주면 그 설비 것만, 안 주면 최신순(id DESC) 상위 limit건(1~200, 범위 밖이면 20) */
    List<Map<String, Object>> previewData(String tableName, String facCode, int limit);
}
