package com.mes.dao.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstCommCode;
import com.mes.domain.bot.BotMstCommCodeComment;

/** 공통코드 그룹(bot_mst_comm_code) + 코드값(bot_mst_comm_code_comment) 데이터 접근. */
@Repository
public class BotMstCommCodeDao {

    private static final String NS = "BotMstCommCodeMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    // ── 그룹(부모) ──────────────────────────

    public List<BotMstCommCode> getGroups() {
        return sqlSession.selectList(NS + "getGroups");
    }

    public void addGroup(BotMstCommCode dto) {
        sqlSession.insert(NS + "addGroup", dto);
    }

    public void modifyGroup(Long id, BotMstCommCode dto) {
        Map<String, Object> param = new HashMap<>();
        param.put("id", id);
        param.put("dto", dto);
        sqlSession.update(NS + "modifyGroup", param);
    }

    public void deleteGroup(Long id) {
        sqlSession.delete(NS + "deleteGroup", id);
    }

    // ── 코드값(자식) ────────────────────────

    public List<BotMstCommCodeComment> getCodes(String groupCode) {
        return sqlSession.selectList(NS + "getCodes", groupCode);
    }

    public void addCode(BotMstCommCodeComment dto) {
        sqlSession.insert(NS + "addCode", dto);
    }

    public void modifyCode(Long id, BotMstCommCodeComment dto) {
        Map<String, Object> param = new HashMap<>();
        param.put("id", id);
        param.put("dto", dto);
        sqlSession.update(NS + "modifyCode", param);
    }

    public void deleteCode(Long id) {
        sqlSession.delete(NS + "deleteCode", id);
    }

    /** 삭제/수정 전 고정 여부 확인용 */
    public String getCodeIsFixed(Long id) {
        return sqlSession.selectOne(NS + "getCodeIsFixed", id);
    }

    // ===== 매뉴얼 분류코드(DOC_TYPE / PROD_MANUAL_CAT) 연결 유지 =====

    /** → {group_code, code_value} (없으면 null) */
    public Map<String, Object> getCodeById(Long id) {
        return sqlSession.selectOne(NS + "getCodeById", id);
    }

    public int countFilesByDocType(String docType) {
        return sqlSession.selectOne(NS + "countFilesByDocType", docType);
    }

    public int countFilesByPartsCategory(String docType, String category) {
        Map<String, Object> p = new HashMap<>();
        p.put("docType", docType);
        p.put("category", category);
        return sqlSession.selectOne(NS + "countFilesByPartsCategory", p);
    }

    /** 문서종류 코드값을 바꿀 때 — 파일과 질문영역 칩의 doc_type 도 같이 바꾼다 → {files, chips} */
    public Map<String, Integer> renameDocType(String oldValue, String newValue) {
        Map<String, Object> p = new HashMap<>();
        p.put("oldValue", oldValue);
        p.put("newValue", newValue);
        Map<String, Integer> r = new HashMap<>();
        r.put("files", sqlSession.update(NS + "renameFileDocType", p));
        r.put("chips", sqlSession.update(NS + "renameChipDocType", p));
        return r;
    }

    /** 부품매뉴얼 분류 코드값을 바꿀 때 — 그 분류의 파일 category 도 같이 바꾼다 */
    public int renameFileCategory(String docType, String oldValue, String newValue) {
        Map<String, Object> p = new HashMap<>();
        p.put("docType", docType);
        p.put("oldValue", oldValue);
        p.put("newValue", newValue);
        return sqlSession.update(NS + "renameFileCategory", p);
    }
}
