package com.mes.dao.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

/** PLC I/O 마스터(bot_adm_plc_io_point) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotAdmPlcIoDao {

    private static final String NS = "BotAdmPlcIoMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    public List<Map<String, Object>> getIoPointList(Long plcId, String ioKind, String searchVal) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("ioKind", ioKind);
        p.put("searchVal", searchVal);
        return sqlSession.selectList(NS + "getIoPointList", p);
    }

    public Map<String, Object> getIoPoint(Long plcId, String device) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("device", device);
        return sqlSession.selectOne(NS + "getIoPoint", p);
    }

    public List<Map<String, Object>> getIoCandidates(Long plcId) {
        return sqlSession.selectList(NS + "getIoCandidates", plcId);
    }

    public int getMaxSortOrder(Long plcId) {
        Integer n = sqlSession.selectOne(NS + "getMaxSortOrder", plcId);
        return n == null ? 0 : n;
    }

    /** row: 컬럼명 그대로(io_kind, signal_name …) + plcId, device, updatedBy */
    public void upsertIoPoint(Map<String, Object> row) {
        sqlSession.insert(NS + "upsertIoPoint", row);
    }

    /** rows: [{device, io_kind, sort_order}] → 실제로 들어간 행 수 */
    public int insertIoPointStubs(Long plcId, List<Map<String, Object>> rows, String updatedBy) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("rows", rows);
        p.put("updatedBy", updatedBy);
        return sqlSession.insert(NS + "insertIoPointStubs", p);
    }

    public int deleteIoPoints(Long plcId, List<String> devices) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("devices", devices);
        return sqlSession.delete(NS + "deleteIoPoints", p);
    }

    public int clearSampleFlag(Long plcId, String updatedBy) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("updatedBy", updatedBy);
        return sqlSession.update(NS + "clearSampleFlag", p);
    }
}
