package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstTechin;

/** bot_mst_techin(기술정보) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotMstTechinDao {

    private static final String NS = "BotMstTechinMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: techHt(techin_val_002), useYn, searchVal(기술번호·열처리종류·기술내용 부분일치) */
    public List<Map<String, Object>> getTechinList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getTechinList", param);
    }

    /** 열처리종류(techin_val_002) 중복 제거 목록 */
    public List<Map<String, Object>> getHtList() {
        return sqlSession.selectList(NS + "getHtList");
    }

    public void insertTechin(BotMstTechin domain) {
        sqlSession.insert(NS + "insertTechin", domain);
    }

    public void updateTechin(BotMstTechin domain) {
        sqlSession.update(NS + "updateTechin", domain);
    }

    public void toggleUseYn(BotMstTechin domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }
}
