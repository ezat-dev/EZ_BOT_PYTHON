package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstCorp;

/** bot_mst_corp(거래처 마스터) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotMstCorpDao {

    private static final String NS = "BotMstCorpMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: corpGubn(corp_val_017), useYn, searchVal(거래처명·사업자번호·대표자 부분일치) */
    public List<Map<String, Object>> getCorpList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getCorpList", param);
    }

    /** 거래처구분(corp_val_017) 중복 제거 목록 — 활성 거래처 기준 */
    public List<Map<String, Object>> getGubnList() {
        return sqlSession.selectList(NS + "getGubnList");
    }

    public void insertCorp(BotMstCorp domain) {
        sqlSession.insert(NS + "insertCorp", domain);
    }

    public void updateCorp(BotMstCorp domain) {
        sqlSession.update(NS + "updateCorp", domain);
    }

    public void toggleUseYn(BotMstCorp domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }
}
