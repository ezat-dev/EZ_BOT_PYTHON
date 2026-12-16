package com.mes.service.bot.impl;

import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotSysSchemaDao;
import com.mes.domain.bot.BotSysSchemaColumn;
import com.mes.service.bot.BotSysSchemaService;

/**
 * 테이블 스키마 관리 — 화면에서 ALTER TABLE(컬럼 추가/수정/삭제)을 실행한다.
 *
 * <p>
 * 매퍼(BotSysSchemaMapper.xml)는 DDL이라 바인딩(#{})을 못 쓰고 ${...} 문자열 치환으로 SQL을 만든다.
 * ez_bot 원본은 컬럼명만 검사해서 테이블명·타입·기본값·코멘트로 임의 SQL을 끼워 넣을 수 있었다.
 * 그래서 매퍼에 넘기기 전에 여기서 모든 값을 검사하거나 안전한 SQL 리터럴로 바꾼다:
 * </p>
 * <ul>
 *   <li>테이블명 — 형식 검사 + 현재 스키마(DATABASE())에 실제로 있는 테이블만</li>
 *   <li>컬럼명 — 형식 검사. 수정/삭제는 실제로 있는 컬럼만, PK 컬럼은 거부</li>
 *   <li>타입 — 허용 목록(ALLOWED_TYPES)만</li>
 *   <li>길이 — 1~65535 정수</li>
 *   <li>기본값 — 숫자·NULL·CURRENT_TIMESTAMP는 그대로, 그 외는 따옴표로 감싸 이스케이프한 문자열 리터럴</li>
 *   <li>코멘트 — 매퍼가 '...'로 감싸므로 안쪽의 ' 와 \ 를 이스케이프</li>
 * </ul>
 */
@Service
public class BotSysSchemaServiceImpl implements BotSysSchemaService {

    private static final Pattern NAME = Pattern.compile("^[a-zA-Z0-9_]+$");
    private static final Pattern NUMBER = Pattern.compile("^-?\\d+(\\.\\d+)?$");
    private static final Pattern CURRENT_TS = Pattern.compile("^(CURRENT_TIMESTAMP|NOW)(\\(\\d?\\))?$", Pattern.CASE_INSENSITIVE);

    /** ALTER TABLE에 넣을 수 있는 타입. 화면 선택지 + 기존 컬럼에 쓰이는 MariaDB 기본 타입. ENUM/SET은 값 목록이 필요해 뺐다. */
    private static final Set<String> ALLOWED_TYPES = Set.of(
            "VARCHAR", "CHAR", "TINYTEXT", "TEXT", "MEDIUMTEXT", "LONGTEXT",
            "TINYINT", "SMALLINT", "MEDIUMINT", "INT", "INTEGER", "BIGINT",
            "DECIMAL", "NUMERIC", "FLOAT", "DOUBLE",
            "DATE", "DATETIME", "TIMESTAMP", "TIME", "YEAR",
            "BOOLEAN", "BOOL", "BIT", "JSON",
            "BINARY", "VARBINARY", "TINYBLOB", "BLOB", "MEDIUMBLOB", "LONGBLOB");

    @Autowired
    private BotSysSchemaDao botSysSchemaDao;

    @Override
    public List<Map<String, Object>> getTables() {
        return botSysSchemaDao.getTables();
    }

    @Override
    public List<Map<String, Object>> getColumns(String tableName) {
        return botSysSchemaDao.getColumns(tableName);
    }

    @Override
    public void addColumn(String tableName, BotSysSchemaColumn dto) {
        validateTable(tableName);
        validateName(dto.getColumnName(), "컬럼명");
        if (findColumn(tableName, dto.getColumnName()) != null) {
            throw new IllegalArgumentException("이미 존재하는 컬럼명입니다.");
        }
        sanitizeDefinition(dto);
        botSysSchemaDao.addColumn(tableName, dto);
    }

    @Override
    public void modifyColumn(String tableName, String columnName, BotSysSchemaColumn dto) {
        validateTable(tableName);
        validateName(columnName, "컬럼명");
        requireEditableColumn(tableName, columnName);
        sanitizeDefinition(dto);
        botSysSchemaDao.modifyColumn(tableName, columnName, dto);
    }

    @Override
    public void dropColumn(String tableName, String columnName) {
        validateTable(tableName);
        validateName(columnName, "컬럼명");
        requireEditableColumn(tableName, columnName);
        botSysSchemaDao.dropColumn(tableName, columnName);
    }

    @Override
    public List<Map<String, Object>> previewData(String tableName, String facCode, int limit) {
        validateTable(tableName);
        if (limit <= 0 || limit > 200) limit = 20;  // 안전장치 — 너무 큰 값 요청 방지
        return botSysSchemaDao.previewData(tableName, facCode, limit);
    }

    // ===================== 검사 =====================

    private void validateName(String name, String label) {
        // 영문, 숫자, 언더바만 허용
        if (name == null || !NAME.matcher(name).matches()) {
            throw new IllegalArgumentException(label + "은 영문, 숫자, 언더바(_)만 사용 가능합니다.");
        }
    }

    /** 형식 검사 + 현재 스키마에 실제로 있는 테이블인지 */
    private void validateTable(String tableName) {
        validateName(tableName, "테이블명");
        boolean exists = botSysSchemaDao.getTables().stream()
                .anyMatch(t -> tableName.equalsIgnoreCase(String.valueOf(t.get("TABLE_NAME"))));
        if (!exists) {
            throw new IllegalArgumentException("존재하지 않는 테이블입니다: " + tableName);
        }
    }

    private Map<String, Object> findColumn(String tableName, String columnName) {
        return botSysSchemaDao.getColumns(tableName).stream()
                .filter(c -> columnName.equalsIgnoreCase(String.valueOf(c.get("COLUMN_NAME"))))
                .findFirst()
                .orElse(null);
    }

    /** 수정·삭제 대상은 실제로 있는 컬럼이어야 하고, PK는 건드리지 않는다(AUTO_INCREMENT·FK가 깨진다). */
    private void requireEditableColumn(String tableName, String columnName) {
        Map<String, Object> col = findColumn(tableName, columnName);
        if (col == null) {
            throw new IllegalArgumentException("존재하지 않는 컬럼입니다.");
        }
        if ("PRI".equals(String.valueOf(col.get("COLUMN_KEY")))) {
            throw new IllegalArgumentException("PK 컬럼은 수정하거나 삭제할 수 없습니다.");
        }
    }

    /** 타입·길이·기본값·코멘트를 검사하고, 매퍼에 그대로 넣어도 안전한 값으로 바꿔 dto에 다시 담는다. */
    private void sanitizeDefinition(BotSysSchemaColumn dto) {
        String type = dto.getDataType() == null ? "" : dto.getDataType().trim().toUpperCase(Locale.ROOT);
        if (!ALLOWED_TYPES.contains(type)) {
            throw new IllegalArgumentException("지원하지 않는 데이터 타입입니다: " + dto.getDataType());
        }
        dto.setDataType(type);

        if (dto.getLength() != null && (dto.getLength() < 1 || dto.getLength() > 65535)) {
            throw new IllegalArgumentException("길이는 1~65535 사이여야 합니다.");
        }

        dto.setDefaultValue(toDefaultLiteral(dto.getDefaultValue()));
        dto.setComment(escapeInsideQuotes(dto.getComment() == null ? "" : dto.getComment()));
    }

    /**
     * 기본값 → SQL 리터럴. 매퍼가 `DEFAULT ${defaultValue}`로 그대로 붙이므로 여기서 완성된 리터럴을 만든다.
     * 화면은 "0", "Y"처럼 따옴표 없이 보내고, 기존 컬럼을 수정할 때는 INFORMATION_SCHEMA 값
     * ("'Y'", "NULL", "current_timestamp()")을 그대로 돌려보낸다 — 둘 다 받아 준다.
     */
    private static String toDefaultLiteral(String raw) {
        if (raw == null) return null;
        String v = raw.trim();
        if (v.isEmpty()) return null;
        if (NUMBER.matcher(v).matches()) return v;
        if ("NULL".equalsIgnoreCase(v)) return "NULL";
        if (CURRENT_TS.matcher(v).matches()) return "CURRENT_TIMESTAMP";
        // 이미 '...'로 감싼 값이면 바깥 따옴표만 벗기고(안쪽 '' 는 ' 로) 다시 안전하게 감싼다
        if (v.length() >= 2 && v.startsWith("'") && v.endsWith("'")) {
            v = v.substring(1, v.length() - 1).replace("''", "'");
        }
        return "'" + escapeInsideQuotes(v) + "'";
    }

    /** '...' 안에 넣을 문자열 — 역슬래시와 작은따옴표를 이스케이프한다. */
    private static String escapeInsideQuotes(String s) {
        return s.replace("\\", "\\\\").replace("'", "''");
    }
}
