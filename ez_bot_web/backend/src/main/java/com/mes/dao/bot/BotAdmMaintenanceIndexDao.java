package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotAdmMaintenanceIndex;

/** bot_adm_maintenance_index(보전이력 인덱스 트리) 데이터 접근. */
@Repository
public class BotAdmMaintenanceIndexDao {

    private static final String NS = "BotAdmMaintenanceIndexMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    public List<Map<String, Object>> getIndexList() {
        return sqlSession.selectList(NS + "getIndexList");
    }

    public Map<String, Object> getIndexDetail(Long id) {
        return sqlSession.selectOne(NS + "getIndexDetail", id);
    }

    public void insertIndex(BotAdmMaintenanceIndex domain) {
        sqlSession.insert(NS + "insertIndex", domain);
    }

    public void updateIndex(BotAdmMaintenanceIndex domain) {
        sqlSession.update(NS + "updateIndex", domain);
    }

    public void renameIndex(BotAdmMaintenanceIndex domain) {
        sqlSession.update(NS + "renameIndex", domain);
    }

    public void deleteIndex(BotAdmMaintenanceIndex domain) {
        sqlSession.delete(NS + "deleteIndex", domain);
    }

    // ── 정렬순서 이동용 ──
    public Map<String, Object> getIndexById(Long id) {
        return sqlSession.selectOne(NS + "getIndexById", id);
    }

    public Map<String, Object> getAdjacentSibling(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getAdjacentSibling", param);
    }

    public void updateSortOrder(Map<String, Object> param) {
        sqlSession.update(NS + "updateSortOrder", param);
    }

    public Integer getMaxSortOrder(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getMaxSortOrder", param);
    }
}
