package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstFacility;
import com.mes.domain.bot.BotMstFacilityComment;

/** bot_mst_facility(설비 마스터) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotMstFacilityDao {

    private static final String NS = "BotMstFacilityMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: facType, useYn, searchVal(설비명·번호·유형 부분일치) — 비어 있으면 조건 없음 */
    public List<Map<String, Object>> getFacilityList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getFacilityList", param);
    }

    // ===== 설비 관리 화면(mst_facility) =====

    /** 사용 중인 설비유형(fac_type) 목록 — 필터 드롭다운용 */
    public List<Map<String, Object>> getFacTypeList() {
        return sqlSession.selectList(NS + "getFacTypeList");
    }

    /** 같은 설비코드 수(비활성 포함) */
    public int countByFacCode(String facCode) {
        Integer n = sqlSession.selectOne(NS + "countByFacCode", facCode);
        return n == null ? 0 : n;
    }

    public void insertFacility(BotMstFacility domain) {
        sqlSession.insert(NS + "insertFacility", domain);
    }

    public void updateFacility(BotMstFacility domain) {
        sqlSession.update(NS + "updateFacility", domain);
    }

    public void toggleUseYn(BotMstFacility domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }

    // ===== 설비 상세 스펙(bot_mst_facility_comment) =====

    /** param: facCode */
    public List<Map<String, Object>> getCommentList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getCommentList", param);
    }

    public void insertComment(BotMstFacilityComment domain) {
        sqlSession.insert(NS + "insertComment", domain);
    }

    public void updateComment(BotMstFacilityComment domain) {
        sqlSession.update(NS + "updateComment", domain);
    }

    /** 논리삭제(use_yn='N') */
    public void deleteComment(BotMstFacilityComment domain) {
        sqlSession.update(NS + "deleteComment", domain);
    }
}
