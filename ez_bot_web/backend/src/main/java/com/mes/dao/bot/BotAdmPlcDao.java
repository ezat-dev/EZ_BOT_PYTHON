package com.mes.dao.bot;

import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotAdmPlc;
import com.mes.domain.bot.BotAdmPlcCategory;
import com.mes.domain.bot.BotAdmPlcConditionNode;
import com.mes.domain.bot.BotAdmPlcDeviceOutput;
import com.mes.domain.bot.BotAdmPlcInstruction;

/** PLC 래더 조건트리(bot_adm_plc_*) 데이터 접근. ez_bot_mes 스키마를 본다. */
@Repository
public class BotAdmPlcDao {

    private static final String NS = "BotAdmPlcMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    // ===================== 명령 사전 =====================

    /** param: instrSet, useYn, role, searchVal — 비어 있으면 조건 없음 */
    public List<Map<String, Object>> getInstructionList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getInstructionList", param);
    }

    /** 파서가 쓰는 사전 — 그 명령 세트의 사용 중인 명령 */
    public List<BotAdmPlcInstruction> getActiveInstructions(String instrSet) {
        return sqlSession.selectList(NS + "getActiveInstructions", instrSet);
    }

    /** 명령 세트별 명령 수 (instr_set, instr_count, active_count) */
    public List<Map<String, Object>> getInstructionSets() {
        return sqlSession.selectList(NS + "getInstructionSets");
    }

    /** 같은 명령 세트에 같은 명령이 있는지 — excludeId는 수정할 때 자기 자신 */
    public int countInstruction(String instrSet, String instr, Long excludeId) {
        Map<String, Object> p = new HashMap<>();
        p.put("instrSet", instrSet);
        p.put("instr", instr);
        p.put("excludeId", excludeId);
        return sqlSession.selectOne(NS + "countInstruction", p);
    }

    public void insertInstruction(BotAdmPlcInstruction domain) {
        sqlSession.insert(NS + "insertInstruction", domain);
    }

    public void updateInstruction(BotAdmPlcInstruction domain) {
        sqlSession.update(NS + "updateInstruction", domain);
    }

    public void toggleInstructionUseYn(BotAdmPlcInstruction domain) {
        sqlSession.update(NS + "toggleInstructionUseYn", domain);
    }

    // ===================== PLC =====================

    /** param: useYn, searchVal */
    public List<Map<String, Object>> getPlcList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getPlcList", param);
    }

    /** 없으면 null */
    public BotAdmPlc getPlc(Long id) {
        return sqlSession.selectOne(NS + "getPlc", id);
    }

    public int countPlcCode(String plcCode, Long excludeId) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcCode", plcCode);
        p.put("excludeId", excludeId);
        return sqlSession.selectOne(NS + "countPlcCode", p);
    }

    public void insertPlc(BotAdmPlc domain) {
        sqlSession.insert(NS + "insertPlc", domain);
    }

    public void updatePlc(BotAdmPlc domain) {
        sqlSession.update(NS + "updatePlc", domain);
    }

    /** 삭제 전 확인용 — category_count, output_count, comment_count, facility_count */
    public Map<String, Object> getPlcDeleteSummary(Long id) {
        return sqlSession.selectOne(NS + "getPlcDeleteSummary", id);
    }

    /** PLC 삭제 — 분류·출력·노드·코멘트·설비 연결은 FK CASCADE로 같이 지워진다 */
    public int deletePlc(Long id) {
        return sqlSession.delete(NS + "deletePlc", id);
    }

    /** 테스트 현재값(bot_adm_plc_test_value) — plc_code로 이어져 있어 따로 지운다 */
    public int deleteDeviceValuesByPlcCode(String plcCode) {
        return sqlSession.delete(NS + "deleteDeviceValuesByPlcCode", plcCode);
    }

    /** 이상현상(래더 진단) 설명 캐시 — 래더 업로드·다시 파싱·PLC 삭제 때 그 PLC 행을 지운다 */
    public int deleteSymptomCacheByPlcCode(String plcCode) {
        return sqlSession.delete(NS + "deleteSymptomCacheByPlcCode", plcCode);
    }

    /** param: plcId, plcCode, device(선택) */
    public List<Map<String, Object>> getSymptomCacheList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getSymptomCacheList", param);
    }

    /** param: id, plcCode, answer */
    public int updateSymptomAnswer(Map<String, Object> param) {
        return sqlSession.update(NS + "updateSymptomAnswer", param);
    }

    /** param: id, plcCode */
    public int deleteSymptomCacheById(Map<String, Object> param) {
        return sqlSession.delete(NS + "deleteSymptomCacheById", param);
    }

    /** param: plcCode, device */
    public int deleteSymptomCacheByDevice(Map<String, Object> param) {
        return sqlSession.delete(NS + "deleteSymptomCacheByDevice", param);
    }

    /** param: plcId, plcCode */
    public int deleteSymptomCacheOrphans(Map<String, Object> param) {
        return sqlSession.delete(NS + "deleteSymptomCacheOrphans", param);
    }

    /** PLC의 설비 연결을 고른 목록으로 맞춘다 — 남는 연결은 설비 안 PLC 순서를 유지하고, 새 연결은 그 설비의 맨 뒤 */
    public void replacePlcFacilities(Long plcId, List<String> facCodes, String createdBy) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("facCodes", facCodes);
        p.put("createdBy", createdBy);
        sqlSession.delete(NS + "deletePlcFacilitiesExcept", p);
        for (String fc : facCodes) {
            p.put("facCode", fc);
            sqlSession.insert(NS + "insertPlcFacilityAtEnd", p);
        }
    }

    // ===================== 설비별 PLC (기준관리) =====================

    public List<Map<String, Object>> getFacilityPlcSummary(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getFacilityPlcSummary", param);
    }

    public List<Map<String, Object>> getFacilityPlcs(String facCode) {
        return sqlSession.selectList(NS + "getFacilityPlcs", facCode);
    }

    public List<Long> getFacilityPlcIds(String facCode) {
        return sqlSession.selectList(NS + "getFacilityPlcIds", facCode);
    }

    public int countFacility(String facCode) {
        return sqlSession.selectOne(NS + "countFacility", facCode);
    }

    public int countPlcIds(List<Long> ids) {
        return sqlSession.selectOne(NS + "countPlcIds", ids);
    }

    /** 그 설비의 PLC 연결을 고른 목록으로 바꾼다(지우고 다시 넣기, 순서 = sort_order) */
    public void replaceFacilityPlcs(String facCode, List<Long> plcIds, String createdBy) {
        sqlSession.delete(NS + "deleteFacilityPlcs", facCode);
        if (plcIds.isEmpty()) return;
        Map<String, Object> p = new HashMap<>();
        p.put("facCode", facCode);
        p.put("plcIds", plcIds);
        p.put("createdBy", createdBy);
        sqlSession.insert(NS + "insertFacilityPlcs", p);
    }



    /** 그 PLC들의 I/O도면 대상 설비를 지금 PLC 설비 연결로 다시 맞춘다 */
    public void syncIoDocFacilities(Collection<Long> plcIds) {
        if (plcIds == null || plcIds.isEmpty()) return;
        List<Long> ids = List.copyOf(plcIds);
        sqlSession.delete(NS + "deleteIoDocFacilities", ids);
        sqlSession.insert(NS + "insertIoDocFacilities", ids);
    }

    public void togglePlcUseYn(BotAdmPlc domain) {
        sqlSession.update(NS + "togglePlcUseYn", domain);
    }

    // ===================== 분류 =====================

    /** 원본 CSV는 빼고 읽는다(has_raw_csv로 보관 여부만) */
    public List<Map<String, Object>> getCategoryList(Long plcId) {
        return sqlSession.selectList(NS + "getCategoryList", plcId);
    }

    /** 원본 CSV 포함. 없으면 null */
    public BotAdmPlcCategory getCategory(Long id) {
        return sqlSession.selectOne(NS + "getCategory", id);
    }

    /** 원본 CSV 제외. 없으면 null */
    public BotAdmPlcCategory getCategoryByCode(Long plcId, String categoryCode) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("categoryCode", categoryCode);
        return sqlSession.selectOne(NS + "getCategoryByCode", p);
    }

    public void insertCategory(BotAdmPlcCategory domain) {
        sqlSession.insert(NS + "insertCategory", domain);
    }

    public void updateCategoryUpload(BotAdmPlcCategory domain) {
        sqlSession.update(NS + "updateCategoryUpload", domain);
    }

    public void updateCategoryParseResult(BotAdmPlcCategory domain) {
        sqlSession.update(NS + "updateCategoryParseResult", domain);
    }

    // ===================== 출력 / 노드 =====================

    public int countOutputsByCategory(Long categoryId) {
        return sqlSession.selectOne(NS + "countOutputsByCategory", categoryId);
    }

    /** 분류 삭제 — 출력·노드는 FK CASCADE */
    public int deleteCategory(Long id) {
        return sqlSession.delete(NS + "deleteCategory", id);
    }

    /** 노드는 FK CASCADE로 같이 지워진다 */
    public int deleteOutputsByCategory(Long categoryId) {
        return sqlSession.delete(NS + "deleteOutputsByCategory", categoryId);
    }

    public void insertOutput(BotAdmPlcDeviceOutput domain) {
        sqlSession.insert(NS + "insertOutput", domain);
    }

    public void insertNode(BotAdmPlcConditionNode domain) {
        sqlSession.insert(NS + "insertNode", domain);
    }

    /** outputId, categoryId, categoryCode, categoryName, controlType, section, startStepNo, endStepNo, incompleteYn */
    public List<Map<String, Object>> getOutputsByDevice(Long plcId, String device) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("device", device);
        return sqlSession.selectList(NS + "getOutputsByDevice", p);
    }

    public List<BotAdmPlcConditionNode> getNodesByOutputIds(List<Long> outputIds) {
        if (outputIds.isEmpty()) return List.of();
        return sqlSession.selectList(NS + "getNodesByOutputIds", outputIds);
    }

    /**
     * 출력이 있는 디바이스별 요약 — device, output_count, control_types, category_codes, category_count, incomplete_yn.
     * @param multiCategory true면 두 개 이상의 분류(파일)에서 제어되는 디바이스만
     */
    public List<Map<String, Object>> getLadderDevices(Long plcId, String searchVal, boolean multiCategory, int limit) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("searchVal", searchVal);
        p.put("multiCategory", multiCategory);
        p.put("limit", limit);
        return sqlSession.selectList(NS + "getLadderDevices", p);
    }

    // ===================== 디바이스 현재값 (ez_scada, 테스트용) =====================

    /** device, value(BigDecimal) — 값이 없는 디바이스는 빠진다 */
    public List<Map<String, Object>> getDeviceValues(String plcCode, Collection<String> devices) {
        if (devices.isEmpty()) return List.of();
        Map<String, Object> p = new HashMap<>();
        p.put("plcCode", plcCode);
        p.put("devices", devices);
        return sqlSession.selectList(NS + "getDeviceValues", p);
    }

    public void upsertDeviceValue(String plcCode, String device, java.math.BigDecimal value, String updatedBy) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcCode", plcCode);
        p.put("device", device);
        p.put("value", value);
        p.put("updatedBy", updatedBy);
        sqlSession.insert(NS + "upsertDeviceValue", p);
    }

    // ===================== 디바이스 코멘트 =====================

    /** device, comment */
    public List<Map<String, Object>> getDeviceComments(Long plcId, Collection<String> devices) {
        if (devices.isEmpty()) return List.of();
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("devices", devices);
        return sqlSession.selectList(NS + "getDeviceComments", p);
    }

    public List<Map<String, Object>> getCommentList(Long plcId, String searchVal, int limit) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("searchVal", searchVal);
        p.put("limit", limit);
        return sqlSession.selectList(NS + "getCommentList", p);
    }

    public int countComments(Long plcId) {
        return sqlSession.selectOne(NS + "countComments", plcId);
    }

    /** rows: [{device, comment}] — 있으면 코멘트만 바꾼다 */
    public void upsertDeviceComments(Long plcId, List<Map<String, String>> rows, String updatedBy) {
        if (rows.isEmpty()) return;
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("rows", rows);
        p.put("updatedBy", updatedBy);
        sqlSession.insert(NS + "upsertDeviceComments", p);
    }

    public void deleteDeviceComment(Long plcId, String device) {
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("device", device);
        sqlSession.delete(NS + "deleteDeviceComment", p);
    }

    /** 주어진 디바이스들 중 이 PLC에서 출력으로 쓰이는 것 */
    public List<String> getDevicesHavingOutputs(Long plcId, Collection<String> devices) {
        if (devices.isEmpty()) return List.of();
        Map<String, Object> p = new HashMap<>();
        p.put("plcId", plcId);
        p.put("devices", devices);
        return sqlSession.selectList(NS + "getDevicesHavingOutputs", p);
    }
}
