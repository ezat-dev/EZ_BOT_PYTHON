package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstProduct;

/** bot_mst_product(제품 마스터) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotMstProductDao {

    private static final String NS = "BotMstProductMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: corpCode, prodGubn(prd_val_007), useYn, searchVal(제품명·품번·모델명 부분일치) */
    public List<Map<String, Object>> getProductList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getProductList", param);
    }

    /** 거래처 드롭다운 — 활성 거래처 {corp_code, corp_name} */
    public List<Map<String, Object>> getCorpList() {
        return sqlSession.selectList(NS + "getCorpList");
    }

    /** 제품구분(prd_val_007) 중복 제거 목록 */
    public List<Map<String, Object>> getGubnList() {
        return sqlSession.selectList(NS + "getGubnList");
    }

    public void insertProduct(BotMstProduct domain) {
        sqlSession.insert(NS + "insertProduct", domain);
    }

    public void updateProduct(BotMstProduct domain) {
        sqlSession.update(NS + "updateProduct", domain);
    }

    public void toggleUseYn(BotMstProduct domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }
}
