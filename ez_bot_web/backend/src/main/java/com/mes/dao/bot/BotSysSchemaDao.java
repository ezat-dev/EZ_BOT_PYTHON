package com.mes.dao.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotSysSchemaColumn;

/**
 * 테이블 스키마 관리 — INFORMATION_SCHEMA 조회와 ALTER TABLE(DDL).
 * 대상은 bot 데이터소스의 현재 DATABASE()(ez_bot_mes)다.
 * 식별자(${...}) 검증은 BotSysSchemaServiceImpl에서 한다.
 */
@Repository
public class BotSysSchemaDao {

    private static final String NS = "BotSysSchemaMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    public List<Map<String, Object>> getTables() {
        return sqlSession.selectList(NS + "getTables");
    }

    public List<Map<String, Object>> getColumns(String tableName) {
        return sqlSession.selectList(NS + "getColumns", tableName);
    }

    public void addColumn(String tableName, BotSysSchemaColumn dto) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("dto", dto);
        sqlSession.update(NS + "addColumn", param);
    }

    public void modifyColumn(String tableName, String columnName, BotSysSchemaColumn dto) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("columnName", columnName);
        param.put("dto", dto);
        sqlSession.update(NS + "modifyColumn", param);
    }

    public void dropColumn(String tableName, String columnName) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("columnName", columnName);
        sqlSession.update(NS + "dropColumn", param);
    }

    public List<Map<String, Object>> previewData(String tableName, String facCode, int limit) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("facCode", facCode);
        param.put("limit", limit);
        return sqlSession.selectList(NS + "previewData", param);
    }
}
