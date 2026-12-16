package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotAdmInspectionReport;

/** bot_adm_inspection_report(점검보고서) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotAdmInspectionReportDao {

    private static final String NS = "BotAdmInspectionReportMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: facCode, startDate, endDate, searchVal(점검내용·점검자 부분일치) — use_yn='Y'만 */
    public List<Map<String, Object>> getList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getList", param);
    }

    /** source는 매퍼에서 'CHATBOT'으로 고정된다. */
    public void insertReport(BotAdmInspectionReport domain) {
        sqlSession.insert(NS + "insertReport", domain);
    }

    public void updateReport(BotAdmInspectionReport domain) {
        sqlSession.update(NS + "updateReport", domain);
    }

    /** 논리삭제(use_yn='N') */
    public void deleteReport(Long id) {
        sqlSession.update(NS + "deleteReport", id);
    }
}
