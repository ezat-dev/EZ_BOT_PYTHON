package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstPattern;
import com.mes.domain.bot.BotMstPatternComment;

/**
 * bot_mst_pattern(작업표준패턴) / bot_mst_pattern_comment 데이터 접근. ez_bot_mes 스키마를 본다.
 *
 * <p>
 * mst_pattern.jsp가 실제로 쓰는 것만 옮겼다(목록·설비 드롭다운·활성 토글·코멘트 CRUD).
 * 패턴 등록/수정·상세·제품 목록 관련 쿼리는 옮기지 않았다.
 * </p>
 */
@Repository
public class BotMstPatternDao {

    private static final String NS = "BotMstPatternMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** param: facCode, useYn, searchVal(제품명·품번·설비명 부분일치) — 비어 있으면 조건 없음 */
    public List<Map<String, Object>> getPatternList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getPatternList", param);
    }

    /** 사용 중인 설비(fac_code, fac_name, fac_no) — 설비명 순 */
    public List<Map<String, Object>> getFacList() {
        return sqlSession.selectList(NS + "getFacList");
    }

    /** param: id → 패턴 1건 전체(ptrn_val_001~050, ptrn_note 포함) + 설비명·제품명. 없으면 null */
    public Map<String, Object> getPatternDetail(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getPatternDetail", param);
    }

    /** 사용 중인 제품(prod_code, prod_name, prod_no) — 제품명 순 */
    public List<Map<String, Object>> getProdList() {
        return sqlSession.selectList(NS + "getProdList");
    }

    public int countByPtrnCode(String ptrnCode) {
        return sqlSession.selectOne(NS + "countByPtrnCode", ptrnCode);
    }

    public void insertPattern(BotMstPattern domain) {
        sqlSession.insert(NS + "insertPattern", domain);
    }

    public void updatePattern(BotMstPattern domain) {
        sqlSession.update(NS + "updatePattern", domain);
    }

    public void toggleUseYn(BotMstPattern domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }

    /** param: facCode */
    public List<Map<String, Object>> getPatternCommentList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getPatternCommentList", param);
    }

    public void insertPatternComment(BotMstPatternComment domain) {
        sqlSession.insert(NS + "insertPatternComment", domain);
    }

    public void updatePatternComment(BotMstPatternComment domain) {
        sqlSession.update(NS + "updatePatternComment", domain);
    }

    /** 논리삭제(use_yn='N') */
    public void deletePatternComment(BotMstPatternComment domain) {
        sqlSession.update(NS + "deletePatternComment", domain);
    }

    /** param: facCode, ptrnCode → bot_mst_pattern_tol 줄 */
    public List<Map<String, Object>> getPatternTolList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getPatternTolList", param);
    }

    /** param: facCode → bot_prc_temp_comment (col_name, col_comment, col_unit) */
    public List<Map<String, Object>> getTempColList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getTempColList", param);
    }

    /** param: facCode → bot_mst_pattern_range 줄 + 현재값·하한·상한 칸 이름 */
    public List<Map<String, Object>> getPatternRangeList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getPatternRangeList", param);
    }

    /** param: facCode, ptrnCode, colName, tempCol, tolLower, tolUpper, useYn, user */
    public int upsertPatternTol(Map<String, Object> param) {
        return sqlSession.insert(NS + "upsertPatternTol", param);
    }

    /** param: facCode, ptrnCode, colName */
    public int deletePatternTol(Map<String, Object> param) {
        return sqlSession.delete(NS + "deletePatternTol", param);
    }
}
