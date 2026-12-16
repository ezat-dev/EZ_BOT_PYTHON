package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

/** bot_adm_permission_template / _item(권한그룹) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotAdmPermissionTemplateDao {

    private static final String NS = "BotAdmPermissionTemplateMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    public List<Map<String, Object>> getTemplateList() {
        return sqlSession.selectList(NS + "getTemplateList");
    }

    public List<Map<String, Object>> getTemplateItems(Long templateId) {
        return sqlSession.selectList(NS + "getTemplateItems", templateId);
    }

    /** useGeneratedKeys — 넣은 뒤 param의 "id"에 새 키가 채워진다. */
    public void insertTemplate(Map<String, Object> param) {
        sqlSession.insert(NS + "insertTemplate", param);
    }

    public void insertTemplateItem(Map<String, Object> param) {
        sqlSession.insert(NS + "insertTemplateItem", param);
    }

    public void updateTemplateInfo(Map<String, Object> param) {
        sqlSession.update(NS + "updateTemplateInfo", param);
    }

    public void deleteTemplateItems(Long templateId) {
        sqlSession.delete(NS + "deleteTemplateItems", templateId);
    }

    public void deleteTemplate(Long id) {
        sqlSession.delete(NS + "deleteTemplate", id);
    }
}
