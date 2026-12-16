package com.mes.dao.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotSysSchemaColumnComment;

/**
 * _comment 계열 테이블(설비별 컬럼 라벨) 공용 데이터 접근.
 * tableName은 BotSysSchemaColumnCommentServiceImpl의 화이트리스트를 통과한 값만 온다.
 */
@Repository
public class BotSysSchemaColumnCommentDao {

    private static final String NS = "BotSysSchemaColumnCommentMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    public List<Map<String, Object>> getFacilities() {
        return sqlSession.selectList(NS + "getFacilities");
    }

    public List<BotSysSchemaColumnComment> getComments(String tableName, String facCode) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("facCode", facCode);
        return sqlSession.selectList(NS + "getComments", param);
    }

    public void addComment(String tableName, BotSysSchemaColumnComment dto) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("dto", dto);
        sqlSession.insert(NS + "addComment", param);
    }

    public void modifyComment(String tableName, Long id, BotSysSchemaColumnComment dto) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("id", id);
        param.put("dto", dto);
        sqlSession.update(NS + "modifyComment", param);
    }

    public void deleteComment(String tableName, Long id) {
        Map<String, Object> param = new HashMap<>();
        param.put("tableName", tableName);
        param.put("id", id);
        sqlSession.delete(NS + "deleteComment", param);
    }
}
