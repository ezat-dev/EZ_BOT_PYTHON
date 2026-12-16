package com.mes.dao.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

/** bot_adm_user_facility(사용자별 볼 수 있는 설비) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotAdmUserFacilityDao {

    private static final String NS = "BotAdmUserFacilityMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** [{gradeCode, facCode(없으면 null)}] — 사용 중인 사용자가 없으면 빈 목록 */
    public List<Map<String, Object>> getScopeByLoginId(String loginId) {
        return sqlSession.selectList(NS + "getScopeByLoginId", loginId);
    }

    public List<String> getFacCodesByUserId(Long userId) {
        return sqlSession.selectList(NS + "getFacCodesByUserId", userId);
    }

    public void deleteByUserId(Long userId) {
        sqlSession.delete(NS + "deleteByUserId", userId);
    }

    public void insertFacCodes(Long userId, List<String> facCodes, String createdBy) {
        Map<String, Object> p = new HashMap<>();
        p.put("userId", userId);
        p.put("facCodes", facCodes);
        p.put("createdBy", createdBy);
        sqlSession.insert(NS + "insertFacCodes", p);
    }

    public String getFacCodeOfFacility(Long id) {
        return sqlSession.selectOne(NS + "getFacCodeOfFacility", id);
    }

    public String getFacCodeOfFacilityComment(Long id) {
        return sqlSession.selectOne(NS + "getFacCodeOfFacilityComment", id);
    }

    public List<Map<String, Object>> getPlcsOfFacilities(java.util.Collection<String> facCodes) {
        return sqlSession.selectList(NS + "getPlcsOfFacilities", Map.of("facCodes", facCodes));
    }

    public List<String> getSourcesOfFacilities(java.util.Collection<String> facCodes) {
        return sqlSession.selectList(NS + "getSourcesOfFacilities", Map.of("facCodes", facCodes));
    }

    public List<String> getSchemasOfSources(java.util.Collection<String> srcs) {
        return sqlSession.selectList(NS + "getSchemasOfSources", Map.of("srcs", srcs));
    }

    public List<String> getGlobalSources() {
        return sqlSession.selectList(NS + "getGlobalSources");
    }

    /** table 은 호출하는 쪽이 고정 목록·이름 검사로 정한 것만 */
    public String getFacCodeOfRow(String table, Long id) {
        return sqlSession.selectOne(NS + "getFacCodeOfRow", Map.of("table", table, "id", id));
    }

    public Long getPlcIdOfCategory(Long id) {
        return sqlSession.selectOne(NS + "getPlcIdOfCategory", id);
    }

}
