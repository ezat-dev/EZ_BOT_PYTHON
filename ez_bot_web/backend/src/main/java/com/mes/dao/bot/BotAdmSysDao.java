package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotAdmSys;

/**
 * MES↔챗봇 연동(소스·매핑·설비매핑·동기화 설정/이력) 데이터 접근. ez_bot_mes 스키마를 본다.
 * (원본의 권한 체크 countBotPermission은 /bot/adm/sys/permission/check/Q_S를 옮기지 않아 뺐다.)
 */
@Repository
public class BotAdmSysDao {

    private static final String NS = "BotAdmSysMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /* MES 소스 */
    public List<Map<String, Object>> getSourceList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getSourceList", param);
    }

    public List<Map<String, Object>> getSourceListAll(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getSourceListAll", param);
    }

    /** 비밀번호 포함 — 내부 동적 DataSource 구성 전용, 화면 응답에 쓰지 말 것 */
    public Map<String, Object> getSourceConnectionInfo(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getSourceConnectionInfo", param);
    }

    public void insertSource(Map<String, Object> param) {
        sqlSession.insert(NS + "insertSource", param);
    }

    public void updateSource(Map<String, Object> param) {
        sqlSession.update(NS + "updateSource", param);
    }

    /** 출처 키의 use_yn (없으면 null) — 삭제된 것까지 */
    public String getSourceUseYn(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getSourceUseYn", param);
    }

    public int restoreSource(Map<String, Object> param) {
        return sqlSession.update(NS + "restoreSource", param);
    }

    public void deleteSource(Map<String, Object> param) {
        sqlSession.update(NS + "deleteSource", param);
    }

    public void updateSourceConnection(Map<String, Object> param) {
        sqlSession.update(NS + "updateSourceConnection", param);
    }

    /* 설비 매핑 */


    public List<Map<String, Object>> getFacMappingList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getFacMappingList", param);
    }

    public void insertFacMapping(Map<String, Object> param) {
        sqlSession.insert(NS + "insertFacMapping", param);
    }

    public void updateFacMapping(Map<String, Object> param) {
        sqlSession.update(NS + "updateFacMapping", param);
    }

    public void deleteFacMapping(Map<String, Object> param) {
        sqlSession.update(NS + "deleteFacMapping", param);
    }

    /* 동기화 스케줄/이력 */
    public List<Map<String, Object>> getSyncScheduleList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getSyncScheduleList", param);
    }

    public List<Map<String, Object>> getSyncLogList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getSyncLogList", param);
    }

    /* 연동 매핑 */
    public List<Map<String, Object>> getMappingTables(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getMappingTables", param);
    }

    public List<Map<String, Object>> getMappingColumns(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getMappingColumns", param);
    }

    public List<Map<String, Object>> getMappingList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getMappingList", param);
    }

    public void insertMapping(BotAdmSys dto) {
        sqlSession.insert(NS + "insertMapping", dto);
    }

    public void updateMapping(BotAdmSys dto) {
        sqlSession.update(NS + "updateMapping", dto);
    }

    public void deleteMapping(Map<String, Object> param) {
        sqlSession.delete(NS + "deleteMapping", param);
    }

    /* 동기화 설정 */
    public Map<String, Object> getSyncConfig(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getSyncConfig", param);
    }

    public void upsertSyncConfig(Map<String, Object> param) {
        sqlSession.insert(NS + "upsertSyncConfig", param);
    }

    public void updateLastCode(Map<String, Object> param) {
        sqlSession.update(NS + "updateLastCode", param);
    }

    /* 동기화 실행 */
    public Long getLastTempCode(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getLastTempCode", param);
    }

    public Map<String, Object> getLastSyncTime(Map<String, Object> param) {
        return sqlSession.selectOne(NS + "getLastSyncTime", param);
    }

    public void insertSyncLog(Map<String, Object> param) {
        sqlSession.insert(NS + "insertSyncLog", param);
    }
}
