package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotAdmMaintenanceHistory;

/** bot_adm_maintenance_history(보전이력) 데이터 접근. */
@Repository
public class BotAdmMaintenanceHistoryDao {

    private static final String NS = "BotAdmMaintenanceHistoryMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: facCode, historyType, dateFrom, dateTo, searchVal(제목·상세내용 부분일치) */
    public List<Map<String, Object>> getHistoryList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getHistoryList", param);
    }

    public void insertHistory(BotAdmMaintenanceHistory domain) {
        sqlSession.insert(NS + "insertHistory", domain);
    }

    public void updateHistory(BotAdmMaintenanceHistory domain) {
        sqlSession.update(NS + "updateHistory", domain);
    }

    public void toggleUseYn(BotAdmMaintenanceHistory domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }

    public void deleteHistory(BotAdmMaintenanceHistory domain) {
        sqlSession.update(NS + "deleteHistory", domain);
    }
}
