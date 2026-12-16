package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotAdmPermission;

/**
 * bot_adm_resource / bot_adm_permission(EZ BOT 화면별 권한) 데이터 접근. ez_bot_mes 스키마를 본다.
 */
@Repository
public class BotAdmPermissionDao {

    private static final String NS = "BotAdmPermissionMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    public List<Map<String, Object>> getResourceList() {
        return sqlSession.selectList(NS + "getResourceList");
    }

    public List<Map<String, Object>> getPermissionsByUser(Long userId) {
        return sqlSession.selectList(NS + "getPermissionsByUser", userId);
    }

    /** param: userId, resourceKey. 부여된 권한이 없으면 null. */
    public Map<String, Object> getPermission(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getPermission", param);
    }

    // ===== 아래는 권한 설정 화면(adm_permission)용 =====

    /** 등급코드 목록에 해당하는 사용 중 사용자(id, userName, buso, gradeCode, gradeName, loginId) */
    public List<Map<String, Object>> getUsersByGrades(List<String> grades) {
        return sqlSession.selectList(NS + "getUsersByGrades", grades);
    }

    /** 사용자 id로 등급(id, gradeCode). 없으면 null. */
    public Map<String, Object> getUserGradeById(Long userId) {
        return sqlSession.selectOne(NS + "getUserGradeById", userId);
    }

    /** 있으면 UPDATE, 없으면 INSERT(user_id + resource_key UNIQUE 기준) */
    public void upsertPermission(BotAdmPermission domain) {
        sqlSession.insert(NS + "upsertPermission", domain);
    }
}
