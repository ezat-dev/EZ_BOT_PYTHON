package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

/** bot_adm_chat_log(대화이력) 조회. 대화방(bot_adm_chat_room)·설비 이름을 붙여 준다. */
@Repository
public class BotAdmChatLogDao {

    private static final String NS = "BotAdmChatLogMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: source, searchVal(질문·답변 부분일치), dateFrom, dateTo(yyyy-MM-dd) — 비어 있으면 조건 없음 */
    public List<Map<String, Object>> getChatLogList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getChatLogList", param);
    }
}
