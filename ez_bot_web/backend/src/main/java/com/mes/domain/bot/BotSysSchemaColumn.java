package com.mes.domain.bot;

import lombok.Data;

/**
 * 스키마 관리(BotSysSchema) 전용 도메인
 * - 물리적 DB 컬럼 정의(DDL: ADD/MODIFY/DROP COLUMN)를 다룬다.
 * - 데이터(로우) 관리용 BotSysSchemaColumnComment와는 별개.
 * 필드명은 원본 그대로(camelCase) — 화면이 보내는 JSON 키다.
 */
@Data
public class BotSysSchemaColumn {
    private String  columnName;
    private String  dataType;
    private Integer length;
    private Integer precision;
    private Integer scale;
    private boolean nullable;
    private String  defaultValue;
    private String  comment;
}
