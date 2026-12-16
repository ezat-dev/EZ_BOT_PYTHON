package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstAlarm;

/** bot_mst_alarm(알람 마스터) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotMstAlarmDao {

    private static final String NS = "BotMstAlarmMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: facCode, useYn, searchVal(알람코드·알람명 부분일치) — 비어 있으면 조건 없음 */
    public List<Map<String, Object>> getAlarmList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getAlarmList", param);
    }

    public void insertAlarm(BotMstAlarm domain) {
        sqlSession.insert(NS + "insertAlarm", domain);
    }

    public void updateAlarm(BotMstAlarm domain) {
        sqlSession.update(NS + "updateAlarm", domain);
    }

    public void toggleUseYn(BotMstAlarm domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }
}
