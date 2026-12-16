package com.mes.service.bot.impl;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mes.dao.bot.BotAdmPlcDao;
import com.mes.domain.bot.BotAdmPlc;
import com.mes.domain.bot.BotAdmPlcCategory;
import com.mes.domain.bot.BotAdmPlcConditionNode;
import com.mes.domain.bot.BotAdmPlcDeviceOutput;
import com.mes.domain.bot.BotAdmPlcInstruction;
import com.mes.domain.bot.BotAdmPlcLadderView.DeviceView;
import com.mes.domain.bot.BotAdmPlcLadderView.NodeView;
import com.mes.domain.bot.BotAdmPlcLadderView.OutputView;
import com.mes.domain.bot.BotAdmPlcUploadResult;
import com.mes.service.bot.BotAdmPlcService;
import com.mes.service.bot.BotAdmPlcValueSource;
import com.mes.service.bot.ladder.DeviceCommentCsvReader;
import com.mes.service.bot.ladder.ConditionNode;
import com.mes.service.bot.ladder.Edge;
import com.mes.service.bot.ladder.InstructionDictionary;
import com.mes.service.bot.ladder.InstructionRole;
import com.mes.service.bot.ladder.InstructionRule;
import com.mes.service.bot.ladder.LadderCsvReader;
import com.mes.service.bot.ladder.LadderParseResult;
import com.mes.service.bot.ladder.LadderParseResult.UnknownInstruction;
import com.mes.service.bot.ladder.LadderParser;
import com.mes.service.bot.ladder.LadderRow;
import com.mes.service.bot.ladder.NodeType;
import com.mes.service.bot.ladder.ParsedOutput;

@Service
public class BotAdmPlcServiceImpl implements BotAdmPlcService {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcServiceImpl.class);

    private static final Pattern CODE = Pattern.compile("^[A-Za-z0-9_\\-]{1,30}$");
    private static final Set<String> COMPARE_OPS = Set.of("=", "<>", ">", "<", ">=", "<=");
    /** 비교 크기 — W 16비트 / D 32비트 / E 실수 / $ 문자열 */
    private static final Set<String> COMPARE_SIZES = Set.of("W", "D", "E", "$");
    private static final Set<String> OUTPUT_TYPES = Set.of("OUT", "SET", "RST", "FF", "PLS", "PLF");
    /** 조회 응답의 출력 종류 순서 */
    private static final List<String> OUTPUT_ORDER = List.of("OUT", "SET", "RST", "FF", "PLS", "PLF");
    private static final int MAX_DEPTH = 5;

    @Autowired
    private BotAdmPlcDao botAdmPlcDao;

    @Autowired
    private ObjectMapper objectMapper;

    /** 현재값 출처 — 지금은 테스트 테이블, 실제 PLC 연결 시 구현만 바꾼다 */
    @Autowired
    private BotAdmPlcValueSource valueSource;

    // ===================== 명령 사전 =====================

    @Override
    public List<Map<String, Object>> getInstructionList(Map<String, Object> param) {
        return botAdmPlcDao.getInstructionList(param);
    }

    @Override
    public List<Map<String, Object>> getInstructionSets() {
        return botAdmPlcDao.getInstructionSets();
    }

    @Override
    public void saveInstruction(BotAdmPlcInstruction d) {
        if (d.getId() != null) return;
        d.setInstr_set(required(d.getInstr_set(), "명령 세트").toUpperCase(Locale.ROOT));
        d.setInstr(required(d.getInstr(), "명령").toUpperCase(Locale.ROOT));
        if (!CODE.matcher(d.getInstr_set()).matches()) {
            throw new IllegalArgumentException("명령 세트는 영문·숫자·_·- 30자 이내로 입력해주세요.");
        }
        if (d.getInstr().length() > 20 || d.getInstr().contains(" ")) {
            throw new IllegalArgumentException("명령은 공백 없이 20자 이내로 입력해주세요.");
        }
        normalizeRule(d);
        if (botAdmPlcDao.countInstruction(d.getInstr_set(), d.getInstr(), null) > 0) {
            throw new IllegalArgumentException("이미 등록된 명령입니다: " + d.getInstr_set() + " / " + d.getInstr());
        }
        if (d.getSort_order() == null) d.setSort_order(9999);
        botAdmPlcDao.insertInstruction(d);
    }

    @Override
    public void updateInstruction(BotAdmPlcInstruction d) {
        if (d.getId() == null) return;
        normalizeRule(d);
        if (d.getSort_order() == null) d.setSort_order(9999);
        if (isBlank(d.getUse_yn())) d.setUse_yn("Y");
        botAdmPlcDao.updateInstruction(d);
    }

    @Override
    public void toggleInstruction(BotAdmPlcInstruction d) {
        if (d.getId() == null || isBlank(d.getUse_yn())) throw new IllegalArgumentException("id와 use_yn이 필요합니다.");
        botAdmPlcDao.toggleInstructionUseYn(d);
    }

    /** 역할에 맞지 않는 옵션은 비우고, 필요한 옵션이 빠졌으면 거부한다. */
    private void normalizeRule(BotAdmPlcInstruction d) {
        InstructionRole role = parseEnum(InstructionRole.class, d.getRole(), "역할");
        d.setRole(role.name());
        boolean contact = role == InstructionRole.LOAD || role == InstructionRole.AND || role == InstructionRole.OR;
        boolean compare = role == InstructionRole.COMPARE_LOAD || role == InstructionRole.COMPARE_AND
                || role == InstructionRole.COMPARE_OR;

        d.setNegated_yn(contact && "Y".equals(d.getNegated_yn()) ? "Y" : "N");
        if (contact || role == InstructionRole.PULSE) {
            d.setEdge(isBlank(d.getEdge()) ? null : parseEnum(Edge.class, d.getEdge(), "펄스").name());
            if (role == InstructionRole.PULSE && d.getEdge() == null) {
                throw new IllegalArgumentException("연산결과 펄스화(PULSE)는 펄스(RISING/FALLING)를 지정해야 합니다.");
            }
        } else {
            d.setEdge(null);
        }
        if (compare) {
            if (isBlank(d.getCompare_op()) || !COMPARE_OPS.contains(d.getCompare_op().trim())) {
                throw new IllegalArgumentException("비교 연산자는 = <> > < >= <= 중 하나여야 합니다.");
            }
            d.setCompare_op(d.getCompare_op().trim());
            String size = isBlank(d.getCompare_size()) ? "W" : d.getCompare_size().trim().toUpperCase(Locale.ROOT);
            if (!COMPARE_SIZES.contains(size)) {
                throw new IllegalArgumentException("비교 크기는 W(16비트) D(32비트) E(실수) $(문자열) 중 하나여야 합니다.");
            }
            d.setCompare_size(size);
        } else {
            d.setCompare_op(null);
            d.setCompare_size(null);
        }
        if (role == InstructionRole.OUTPUT) {
            String type = isBlank(d.getOutput_type()) ? d.getInstr() : d.getOutput_type().trim().toUpperCase(Locale.ROOT);
            if (type == null || !OUTPUT_TYPES.contains(type)) {
                throw new IllegalArgumentException("출력 종류는 " + OUTPUT_TYPES + " 중 하나여야 합니다.");
            }
            d.setOutput_type(type);
        } else {
            d.setOutput_type(null);
        }
    }

    /** 테이블 행 → 파서 규칙. 잘못된 값이 들어 있는 행은 건너뛴다(미등록으로 보고된다). */
    private InstructionDictionary loadDictionary(String instrSet) {
        List<InstructionRule> rules = new ArrayList<>();
        for (BotAdmPlcInstruction d : botAdmPlcDao.getActiveInstructions(instrSet)) {
            try {
                rules.add(new InstructionRule(
                        d.getInstr().trim(),
                        InstructionRole.valueOf(d.getRole()),
                        "Y".equals(d.getNegated_yn()),
                        isBlank(d.getEdge()) ? null : Edge.valueOf(d.getEdge()),
                        d.getCompare_op(),
                        d.getCompare_size(),
                        d.getOutput_type()));
            } catch (IllegalArgumentException e) {
                log.warn("[PLC] 명령 사전 행을 건너뜀(id={}, instr={}, role={}): {}", d.getId(), d.getInstr(), d.getRole(), e.getMessage());
            }
        }
        return InstructionDictionary.of(rules);
    }

    // ===================== PLC =====================

    /** fac_codes는 쉼표로 이은 문자열로 오므로 배열로 바꿔 돌려준다(연결이 없으면 빈 배열). */
    @Override
    public List<Map<String, Object>> getPlcList(Map<String, Object> param) {
        List<Map<String, Object>> rows = botAdmPlcDao.getPlcList(param);
        for (Map<String, Object> r : rows) {
            Object csv = r.get("fac_codes");
            r.put("fac_codes", csv == null || String.valueOf(csv).isBlank()
                    ? List.of() : List.of(String.valueOf(csv).split(",")));
        }
        return rows;
    }

    @Override
    @Transactional("botTransactionManager")
    public void savePlc(BotAdmPlc d) {
        if (d.getId() != null) return;
        validatePlc(d);
        if (d.getSort_order() == null) d.setSort_order(0);
        botAdmPlcDao.insertPlc(d);
        if (d.getFac_codes() != null) {
            botAdmPlcDao.replacePlcFacilities(d.getId(), normalizeFacCodes(d.getFac_codes()), d.getCreated_by());
            botAdmPlcDao.syncIoDocFacilities(List.of(d.getId()));
        }
    }

    @Override
    @Transactional("botTransactionManager")
    public void updatePlc(BotAdmPlc d) {
        if (d.getId() == null) return;
        validatePlc(d);
        if (d.getSort_order() == null) d.setSort_order(0);
        if (isBlank(d.getUse_yn())) d.setUse_yn("Y");
        botAdmPlcDao.updatePlc(d);
        if (d.getFac_codes() != null) {
            botAdmPlcDao.replacePlcFacilities(d.getId(), normalizeFacCodes(d.getFac_codes()), d.getCreated_by());
            botAdmPlcDao.syncIoDocFacilities(List.of(d.getId()));
        }
    }

    /** 빈 값 제거·앞뒤 공백 정리·중복 제거(고른 순서 유지) */
    private static List<String> normalizeFacCodes(List<String> codes) {
        LinkedHashSet<String> set = new LinkedHashSet<>();
        for (String c : codes) {
            if (c == null || c.isBlank()) continue;
            String v = c.trim();
            if (v.length() > 50) throw new IllegalArgumentException("설비 코드가 너무 깁니다: " + v);
            set.add(v);
        }
        return new ArrayList<>(set);
    }

    @Override
    public void togglePlc(BotAdmPlc d) {
        if (d.getId() == null || isBlank(d.getUse_yn())) throw new IllegalArgumentException("id와 use_yn이 필요합니다.");
        botAdmPlcDao.togglePlcUseYn(d);
    }

    @Override
    public Map<String, Object> getPlcDeleteSummary(Long id) {
        requirePlc(id);
        return botAdmPlcDao.getPlcDeleteSummary(id);
    }

    @Override
    @Transactional("botTransactionManager")
    public Map<String, Object> deletePlc(Long id) {
        BotAdmPlc plc = requirePlc(id);
        Map<String, Object> summary = new LinkedHashMap<>(botAdmPlcDao.getPlcDeleteSummary(id));
        long ioDocs = ((Number) summary.getOrDefault("io_doc_count", 0)).longValue();
        if (ioDocs > 0) {
            throw new IllegalArgumentException("이 PLC에 I/O도면 " + ioDocs
                    + "개가 연결되어 있습니다. PLC관리 > I/O도면 관리에서 먼저 삭제해주세요.");
        }
        // 같은 서버의 다른 스키마(ez_scada)라 같은 연결·트랜잭션으로 지워진다
        summary.put("value_count", botAdmPlcDao.deleteDeviceValuesByPlcCode(plc.getPlc_code()));
        summary.put("symptom_cache_count", botAdmPlcDao.deleteSymptomCacheByPlcCode(plc.getPlc_code()));
        botAdmPlcDao.deletePlc(id);
        log.info("[PLC] 삭제: id={} code={} {}", id, plc.getPlc_code(), summary);
        return summary;
    }

    // ===================== 설비별 PLC (기준관리) =====================

    @Override
    public List<Map<String, Object>> getFacilityPlcSummary(Map<String, Object> param) {
        return botAdmPlcDao.getFacilityPlcSummary(param);
    }

    @Override
    public List<Map<String, Object>> getFacilityPlcs(String facCode) {
        return botAdmPlcDao.getFacilityPlcs(required(facCode, "설비 코드"));
    }

    @Override
    @Transactional("botTransactionManager")
    public void saveFacilityPlcs(String facCode, List<Long> plcIds, String loginId) {
        String fc = required(facCode, "설비 코드");
        if (botAdmPlcDao.countFacility(fc) == 0) throw new IllegalArgumentException("없는 설비입니다: " + fc);
        List<Long> ids = new ArrayList<>(new LinkedHashSet<>(plcIds == null ? List.<Long>of() : plcIds));
        ids.removeIf(java.util.Objects::isNull);
        if (!ids.isEmpty() && botAdmPlcDao.countPlcIds(ids) != ids.size()) {
            throw new IllegalArgumentException("없는 PLC가 섞여 있습니다. 화면을 새로고침한 뒤 다시 저장해주세요.");
        }
        Set<Long> touched = new LinkedHashSet<>(botAdmPlcDao.getFacilityPlcIds(fc));
        touched.addAll(ids);
        botAdmPlcDao.replaceFacilityPlcs(fc, ids, loginId);
        botAdmPlcDao.syncIoDocFacilities(touched);
        log.info("[PLC] 설비별 PLC 저장: fac={} plcs={} by={}", fc, ids, loginId);
    }

    private void validatePlc(BotAdmPlc d) {
        d.setPlc_code(required(d.getPlc_code(), "PLC 코드"));
        d.setPlc_name(required(d.getPlc_name(), "PLC 이름"));
        d.setInstr_set(required(d.getInstr_set(), "명령 세트").toUpperCase(Locale.ROOT));
        if (!CODE.matcher(d.getPlc_code()).matches()) {
            throw new IllegalArgumentException("PLC 코드는 영문·숫자·_·- 30자 이내로 입력해주세요.");
        }
        if (botAdmPlcDao.countPlcCode(d.getPlc_code(), d.getId()) > 0) {
            throw new IllegalArgumentException("이미 사용 중인 PLC 코드입니다: " + d.getPlc_code());
        }
        if (isBlank(d.getFac_code())) d.setFac_code(null);
        // 현재값 출처 (2026-11-28) — 비우면 수정 시 그대로, 등록 시 PLC_API
        if (isBlank(d.getValue_source())) {
            d.setValue_source(null);
        } else {
            String vs = d.getValue_source().trim().toUpperCase(Locale.ROOT);
            if (!Set.of("PLC_API", "BIGDATA").contains(vs)) {
                throw new IllegalArgumentException("값 출처는 PLC_API 또는 BIGDATA 입니다: " + vs);
            }
            d.setValue_source(vs);
        }
    }

    @Override
    public List<Map<String, Object>> getCategoryList(Long plcId) {
        return botAdmPlcDao.getCategoryList(plcId);
    }

    @Override
    public Map<String, Object> getCategoryContent(Long id) {
        BotAdmPlcCategory c = id == null ? null : botAdmPlcDao.getCategory(id);
        if (c == null) throw new IllegalArgumentException("존재하지 않는 분류입니다: " + id);
        if (c.getRaw_csv() == null) {
            throw new IllegalArgumentException("원본 CSV가 보관되어 있지 않은 분류입니다: " + c.getCategory_code());
        }
        LadderCsvReader.Table t = LadderCsvReader.table(c.getRaw_csv());
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", c.getId());
        m.put("plc_id", c.getPlc_id());
        m.put("category_code", c.getCategory_code());
        m.put("category_name", c.getCategory_name());
        m.put("file_name", c.getFile_name());
        m.put("preamble", t.preamble());
        m.put("header", t.header());
        m.put("rows", t.rows());
        m.put("row_count", t.rows().size());
        m.put("raw_csv", c.getRaw_csv());
        return m;
    }

    // ===================== 업로드 / 다시 파싱 =====================

    @Override
    @Transactional("botTransactionManager")
    public BotAdmPlcUploadResult upload(Long plcId, String categoryCode, String categoryName,
                                        String fileName, byte[] content, String loginId) {
        BotAdmPlc plc = requirePlc(plcId);
        String code = required(categoryCode, "분류 코드").toUpperCase(Locale.ROOT);
        if (!CODE.matcher(code).matches()) {
            throw new IllegalArgumentException("분류 코드는 영문·숫자·_·- 30자 이내로 입력해주세요.");
        }
        if (content == null || content.length == 0) {
            throw new IllegalArgumentException("빈 파일입니다.");
        }

        String text = LadderCsvReader.decode(content);
        List<LadderRow> rows = LadderCsvReader.parseRows(text);
        if (rows.isEmpty()) {
            throw new IllegalArgumentException("래더 CSV 형식이 아닙니다. \"Step No.\" 머리줄을 찾지 못했습니다.");
        }

        BotAdmPlcCategory category = botAdmPlcDao.getCategoryByCode(plcId, code);
        String name = isBlank(categoryName) ? (category != null ? category.getCategory_name() : code) : categoryName.trim();
        if (category == null) {
            category = new BotAdmPlcCategory();
            category.setPlc_id(plcId);
            category.setCategory_code(code);
            category.setCategory_name(name);
            category.setSort_order((botAdmPlcDao.getCategoryList(plcId).size() + 1) * 10);
            category.setCreated_by(loginId);
            botAdmPlcDao.insertCategory(category);
        }
        category.setCategory_name(name);
        category.setFile_name(fileName);
        category.setRaw_csv(text);
        category.setUploaded_by(loginId);
        botAdmPlcDao.updateCategoryUpload(category);

        return parseAndStore(plc, category, rows);
    }

    @Override
    @Transactional("botTransactionManager")
    public List<BotAdmPlcUploadResult> reparse(Long plcId, Long categoryId) {
        BotAdmPlc plc = requirePlc(plcId);
        List<Long> ids = new ArrayList<>();
        if (categoryId != null) {
            ids.add(categoryId);
        } else {
            for (Map<String, Object> c : botAdmPlcDao.getCategoryList(plcId)) {
                if (truthy(c.get("has_raw_csv"))) ids.add(((Number) c.get("id")).longValue());
            }
        }
        if (ids.isEmpty()) {
            throw new IllegalArgumentException("다시 파싱할 원본 CSV가 없습니다. 먼저 업로드해주세요.");
        }

        List<BotAdmPlcUploadResult> results = new ArrayList<>();
        for (Long id : ids) {
            BotAdmPlcCategory category = botAdmPlcDao.getCategory(id);
            if (category == null || !plcId.equals(category.getPlc_id())) {
                throw new IllegalArgumentException("이 PLC의 분류가 아닙니다: " + id);
            }
            if (category.getRaw_csv() == null) {
                throw new IllegalArgumentException("원본 CSV가 보관되어 있지 않은 분류입니다: " + category.getCategory_code());
            }
            results.add(parseAndStore(plc, category, LadderCsvReader.parseRows(category.getRaw_csv())));
        }
        return results;
    }

    /** PLC 명령 사전으로 파싱 → 그 분류의 출력을 지우고 다시 저장 → 분류에 결과 요약 기록 */
    private BotAdmPlcUploadResult parseAndStore(BotAdmPlc plc, BotAdmPlcCategory category, List<LadderRow> rows) {
        long started = System.currentTimeMillis();
        LadderParseResult result = LadderParser.parse(rows, loadDictionary(plc.getInstr_set()));

        int replaced = botAdmPlcDao.countOutputsByCategory(category.getId());
        botAdmPlcDao.deleteOutputsByCategory(category.getId());
        // ✅ 출력을 새로 넣으면 출력 id가 바뀌어 이상현상 설명 캐시(Python)가 맞지 않게 된다 — 같은 트랜잭션에서 그 PLC 행을 지운다
        int symptomCleared = botAdmPlcDao.deleteSymptomCacheByPlcCode(plc.getPlc_code());
        if (symptomCleared > 0) {
            log.info("[PLC] 래더 변경으로 이상현상 캐시 {}건 삭제: code={}", symptomCleared, plc.getPlc_code());
        }

        int nodeCount = 0;
        for (ParsedOutput o : result.outputs()) {
            BotAdmPlcDeviceOutput row = new BotAdmPlcDeviceOutput();
            row.setPlc_id(plc.getId());
            row.setDevice(o.device());
            row.setControl_type(o.controlType());
            row.setCategory_id(category.getId());
            row.setSection(truncate(o.section(), 200));
            row.setStart_step_no(o.startStepNo());
            row.setEnd_step_no(o.endStepNo());
            row.setIncomplete_yn(o.incomplete() ? "Y" : "N");
            botAdmPlcDao.insertOutput(row);
            nodeCount += saveNode(row.getId(), null, o.tree(), 0);
        }

        int incomplete = (int) result.incompleteCount();
        category.setOutput_count(result.outputs().size());
        category.setNode_count(nodeCount);
        category.setIncomplete_count(incomplete);
        category.setUnknown_summary(result.unknownInstructions().isEmpty() ? null : toJson(result.unknownInstructions()));
        botAdmPlcDao.updateCategoryParseResult(category);

        log.info("[PLC] 래더 파싱 저장: plc={} category={} 출력 {}(이전 {}) 노드 {} 불완전 {} 미등록 {} — {}ms",
                plc.getPlc_code(), category.getCategory_code(), result.outputs().size(), replaced, nodeCount,
                incomplete, result.unknownInstructions().keySet(), System.currentTimeMillis() - started);

        return new BotAdmPlcUploadResult(category.getId(), category.getCategory_code(), category.getCategory_name(),
                category.getFile_name(), replaced, result.outputs().size(), nodeCount, incomplete,
                result.unknownInstructions(), summaryMessage(result, incomplete));
    }

    /** 노드를 부모 먼저 넣어 parent_node_id를 채운다. MPS로 공유된 노드도 자리마다 따로 저장된다. @return 저장한 노드 수 */
    private int saveNode(Long outputId, Long parentId, ConditionNode node, int seq) {
        BotAdmPlcConditionNode row = new BotAdmPlcConditionNode();
        row.setOutput_id(outputId);
        row.setParent_node_id(parentId);
        row.setNode_type(node.getType().name());
        row.setDevice(truncate(node.getDevice(), 50));
        row.setCompare_op(node.getCompareOp());
        row.setCompare_size(node.getCompareSize());
        row.setConst_value(truncate(node.getConstValue(), 50));
        row.setEdge(node.getEdge() == null ? null : node.getEdge().name());
        row.setSeq(seq);
        botAdmPlcDao.insertNode(row);
        int count = 1;
        List<ConditionNode> children = node.getChildren();
        for (int i = 0; i < children.size(); i++) {
            count += saveNode(outputId, row.getId(), children.get(i), i);
        }
        return count;
    }

    private static String summaryMessage(LadderParseResult result, int incomplete) {
        StringBuilder sb = new StringBuilder();
        sb.append("출력 ").append(result.outputs().size()).append("건을 저장했습니다.");
        if (!result.unknownInstructions().isEmpty()) {
            sb.append("\n다음 명령은 사전에 등록되지 않아 무시했습니다: ");
            List<String> parts = new ArrayList<>();
            result.unknownInstructions().forEach((instr, u) -> parts.add(instr + "(" + u.count() + "건, step "
                    + String.join(", ", u.sampleSteps().stream().map(String::valueOf).toList())
                    + (u.count() > u.sampleSteps().size() ? " …" : "") + ")"));
            sb.append(String.join(", ", parts));
            sb.append("\n해당 렁의 출력 ").append(incomplete).append("건은 조건이 불완전할 수 있어 표시해 두었습니다.")
                    .append(" 명령을 등록한 뒤 [다시 파싱]하면 반영됩니다.");
        }
        return sb.toString();
    }

    // ===================== 디바이스 조회 =====================

    @Override
    public List<Map<String, Object>> getLadderDevices(Long plcId, String searchVal, boolean multiCategory, int limit) {
        requirePlc(plcId);
        String search = isBlank(searchVal) ? null : searchVal.trim().toUpperCase(Locale.ROOT);
        return botAdmPlcDao.getLadderDevices(plcId, search, multiCategory, Math.max(1, Math.min(limit, 1000)));
    }

    @Override
    public DeviceView getDeviceLadder(Long plcId, String device, int depth) {
        requirePlc(plcId);
        String dev = required(device, "디바이스").toUpperCase(Locale.ROOT);
        int d = Math.max(0, Math.min(depth, MAX_DEPTH));
        Set<String> path = new HashSet<>();
        path.add(dev);
        return buildDeviceView(plcId, dev, d, path);
    }

    /** @param path 이 디바이스까지 펼쳐 온 경로 — 같은 디바이스가 다시 나오면(순환) 펼치지 않는다 */
    private DeviceView buildDeviceView(Long plcId, String device, int depth, Set<String> path) {
        DeviceView view = new DeviceView();
        view.setDevice(device);

        List<Map<String, Object>> outputs = botAdmPlcDao.getOutputsByDevice(plcId, device);
        if (outputs.isEmpty()) return view;

        List<Long> outputIds = outputs.stream().map(o -> ((Number) o.get("outputId")).longValue()).toList();
        Map<Long, NodeView> roots = assembleTrees(botAdmPlcDao.getNodesByOutputIds(outputIds));

        // 접점 디바이스 중 이 PLC에서 출력으로도 쓰이는 것 → expandable
        Set<String> contacts = new LinkedHashSet<>();
        roots.values().forEach(r -> collectContacts(r, contacts));
        Set<String> expandable = new HashSet<>(botAdmPlcDao.getDevicesHavingOutputs(plcId, contacts));

        // 코멘트 — 자기 자신, 접점, 비교의 양쪽(상수 K/H/E… 는 빼고)
        Set<String> named = new LinkedHashSet<>();
        named.add(device);
        roots.values().forEach(r -> collectNamed(r, named));
        Map<String, String> comments = new HashMap<>();
        for (Map<String, Object> c : botAdmPlcDao.getDeviceComments(plcId, named)) {
            comments.put(String.valueOf(c.get("device")), String.valueOf(c.get("comment")));
        }
        view.setComment(comments.get(device));
        roots.values().forEach(r -> applyComments(r, comments));

        Map<String, List<OutputView>> grouped = new LinkedHashMap<>();
        OUTPUT_ORDER.forEach(t -> grouped.put(t, new ArrayList<>()));
        for (Map<String, Object> o : outputs) {
            OutputView ov = new OutputView();
            ov.setOutputId(((Number) o.get("outputId")).longValue());
            ov.setCategoryId(((Number) o.get("categoryId")).longValue());
            ov.setCategoryCode((String) o.get("categoryCode"));
            ov.setCategoryName((String) o.get("categoryName"));
            ov.setSection((String) o.get("section"));
            ov.setStartStepNo(toInteger(o.get("startStepNo")));
            ov.setEndStepNo(toInteger(o.get("endStepNo")));
            ov.setIncomplete("Y".equals(o.get("incompleteYn")));
            ov.setTree(roots.get(ov.getOutputId()));
            if (ov.getTree() != null) markExpandable(plcId, ov.getTree(), expandable, depth, path);
            grouped.computeIfAbsent(String.valueOf(o.get("controlType")), k -> new ArrayList<>()).add(ov);
        }
        grouped.values().removeIf(List::isEmpty);
        view.setOutputs(grouped);
        return view;
    }

    /** 행 목록 → 출력 id별 루트 노드. 형제는 seq 순. */
    private static Map<Long, NodeView> assembleTrees(List<BotAdmPlcConditionNode> rows) {
        Map<Long, NodeView> byId = new HashMap<>();
        for (BotAdmPlcConditionNode r : rows) {
            NodeView n = new NodeView();
            n.setId(r.getId());
            n.setType(r.getNode_type());
            n.setDevice(r.getDevice());
            n.setCompareOp(r.getCompare_op());
            n.setCompareSize(r.getCompare_size());
            n.setConstValue(r.getConst_value());
            n.setEdge(r.getEdge());
            byId.put(r.getId(), n);
        }
        Map<Long, NodeView> roots = new HashMap<>();
        // 쿼리가 output_id, parent_node_id, seq 순이라 자식은 seq 순서대로 붙는다
        for (BotAdmPlcConditionNode r : rows) {
            NodeView n = byId.get(r.getId());
            if (r.getParent_node_id() == null) {
                roots.put(r.getOutput_id(), n);
            } else {
                NodeView parent = byId.get(r.getParent_node_id());
                if (parent != null) parent.getChildren().add(n);
            }
        }
        return roots;
    }

    /** 코멘트를 찾을 디바이스들 — 접점과 비교의 양쪽(디바이스 모양인 것만) */
    private static void collectNamed(NodeView n, Set<String> out) {
        if (n.getDevice() != null && looksLikeDevice(n.getDevice())) out.add(n.getDevice());
        if (n.getConstValue() != null && looksLikeDevice(n.getConstValue())) out.add(n.getConstValue());
        n.getChildren().forEach(c -> collectNamed(c, out));
    }

    private static void applyComments(NodeView n, Map<String, String> comments) {
        if (n.getDevice() != null) n.setComment(comments.get(n.getDevice()));
        if (n.getConstValue() != null) n.setConstComment(comments.get(n.getConstValue()));
        n.getChildren().forEach(c -> applyComments(c, comments));
    }

    /** 디바이스 모양: 영문 1~3자 + 숫자/16진수(+ .비트). K10·H1F·E1.5 같은 상수는 아니다. */
    private static final Pattern DEVICE_LIKE = Pattern.compile("^[A-Z]{1,3}[0-9A-F]+(\\.[0-9A-F])?$");
    private static final Pattern CONSTANT = Pattern.compile("^(K-?[0-9]+|H[0-9A-F]+|E-?[0-9.]+)$");

    private static boolean looksLikeDevice(String s) {
        return !CONSTANT.matcher(s).matches() && DEVICE_LIKE.matcher(s).matches();
    }

    private static void collectContacts(NodeView n, Set<String> out) {
        if (isContact(n) && n.getDevice() != null) out.add(n.getDevice());
        n.getChildren().forEach(c -> collectContacts(c, out));
    }

    private void markExpandable(Long plcId, NodeView n, Set<String> expandable, int depth, Set<String> path) {
        if (isContact(n) && expandable.contains(n.getDevice())) {
            n.setExpandable(true);
            if (depth > 0 && !path.contains(n.getDevice())) {
                Set<String> next = new HashSet<>(path);
                next.add(n.getDevice());
                n.setExpansion(buildDeviceView(plcId, n.getDevice(), depth - 1, next));
            }
        }
        n.getChildren().forEach(c -> markExpandable(plcId, c, expandable, depth, path));
    }

    private static boolean isContact(NodeView n) {
        return NodeType.CONTACT.name().equals(n.getType()) || NodeType.NOT_CONTACT.name().equals(n.getType());
    }

    // ===================== 현재값 (테스트) =====================

    private static final int MAX_VALUE_DEVICES = 500;

    @Override
    public Map<String, java.math.BigDecimal> getValues(Long plcId, List<String> devices) {
        BotAdmPlc plc = requirePlc(plcId);
        Set<String> set = new LinkedHashSet<>();
        for (String d : devices) {
            if (!isBlank(d)) set.add(d.trim().toUpperCase(Locale.ROOT));
        }
        if (set.isEmpty()) return Map.of();
        if (set.size() > MAX_VALUE_DEVICES) {
            throw new IllegalArgumentException("한 번에 조회할 수 있는 디바이스는 " + MAX_VALUE_DEVICES + "개까지입니다.");
        }
        return valueSource.read(plc, set);
    }

    @Override
    public void saveValue(Long plcId, String device, java.math.BigDecimal value, String loginId) {
        BotAdmPlc plc = requirePlc(plcId);
        String dev = required(device, "디바이스").toUpperCase(Locale.ROOT);
        if (!looksLikeDevice(dev)) throw new IllegalArgumentException("디바이스 형식이 아닙니다: " + dev);
        if (value == null) throw new IllegalArgumentException("값을 입력해주세요.");
        valueSource.write(plc, dev, value, loginId);
    }

    // ===================== 현재값 (실제 PLC: Python 경유, 읽기 전용) =====================

    /** Python 쪽 한 번에 읽는 주소 상한(PLC_MAX_ADDRESSES 기본값, 계약서 2-0b 5번)과 맞춘다. */
    private static final int MAX_PLC_READ_DEVICES = 100;

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Override
    public Map<String, Object> readPlcValues(Long plcId, List<String> devices, String loginId) {
        BotAdmPlc plc = requirePlc(plcId);
        Set<String> set = new LinkedHashSet<>();
        if (devices != null) {
            for (String d : devices) {
                if (!isBlank(d)) set.add(d.trim().toUpperCase(Locale.ROOT));
            }
        }
        if (set.isEmpty()) throw new IllegalArgumentException("읽을 디바이스가 없습니다.");

        // ✅ 상한을 넘으면 앞의 100개만 읽고 나머지 수를 알려 준다 — 나눠서 여러 번 부르면
        //    Python의 "PLC당 5초에 1번" 때문에 묶음마다 5초씩 기다리게 된다 (결정 J4)
        List<String> list = new ArrayList<>(set);
        int skipped = 0;
        if (list.size() > MAX_PLC_READ_DEVICES) {
            skipped = list.size() - MAX_PLC_READ_DEVICES;
            list = new ArrayList<>(list.subList(0, MAX_PLC_READ_DEVICES));
            log.info("[PLC] 디바이스 {}개 중 앞의 {}개만 읽음 plc={}", set.size(), MAX_PLC_READ_DEVICES, plc.getPlc_code());
        }

        BotPlcPythonClient.Result r = plcPythonClient.read(plc.getPlc_code(), list, loginId);
        Map<String, Object> body = r.body();
        // ✅ 200(정상·일부 실패)과 503(통신 불안정·복구 중 — 직전 값 포함)은 본문을 그대로 화면에 넘긴다 (결정 J5).
        //    Python이 이미 C# 원문(내부 IP·PLC 이름)을 걸러서 분류된 문구만 넣어 준다.
        if ((r.status() == 200 || r.status() == 503) && body != null && body.get("values") instanceof Map) {
            Map<String, Object> result = new LinkedHashMap<>(body);
            result.put("skippedCount", skipped);
            return result;
        }
        if (r.status() == 400 && body != null && body.get("message") != null) {
            // 등록되지 않은 PLC, 지원하지 않는 기종 등 — 사용자에게 보여도 되는 문구다
            throw new IllegalArgumentException(String.valueOf(body.get("message")));
        }
        // 403(토큰 불일치), 설정 누락(plc_not_configured) 등 — 원인은 로그에만
        log.warn("[PLC] Python 응답 이상 status={} error={} plc={}", r.status(),
                body == null ? null : body.get("error"), plc.getPlc_code());
        throw new BotPlcPythonClient.UnavailableException("Python status " + r.status(), null);
    }

    // ===================== 이상현상(래더 진단) 설명 캐시 — 관리 =====================

    /** 관리자가 고치는 설명 길이 상한 (챗봇 답변에 그대로 붙는다) */
    private static final int MAX_SYMPTOM_ANSWER = 1000;

    @Override
    public List<Map<String, Object>> getSymptomList(Long plcId, String device) {
        BotAdmPlc plc = requirePlc(plcId);
        Map<String, Object> param = new HashMap<>();
        param.put("plcId", plc.getId());
        param.put("plcCode", plc.getPlc_code());
        param.put("device", isBlank(device) ? null : device.trim().toUpperCase(Locale.ROOT));
        return botAdmPlcDao.getSymptomCacheList(param);
    }

    @Override
    @Transactional("botTransactionManager")
    public void saveSymptomAnswer(Long plcId, Long id, String answer, String loginId) {
        BotAdmPlc plc = requirePlc(plcId);
        if (id == null) throw new IllegalArgumentException("고칠 설명을 선택해주세요.");
        String text = answer == null ? "" : answer.trim();
        if (text.isEmpty()) throw new IllegalArgumentException("설명을 입력해주세요. 설명을 없애려면 삭제하세요.");
        if (text.length() > MAX_SYMPTOM_ANSWER) {
            throw new IllegalArgumentException("설명은 " + MAX_SYMPTOM_ANSWER + "자까지 입력할 수 있습니다.");
        }
        Map<String, Object> param = new HashMap<>();
        param.put("id", id);
        param.put("plcCode", plc.getPlc_code());
        param.put("answer", text);
        if (botAdmPlcDao.updateSymptomAnswer(param) == 0) {
            throw new IllegalArgumentException("이미 지워졌거나 이 PLC의 설명이 아닙니다.");
        }
        log.info("[PLC] 이상현상 설명 수정(관리자): code={} id={} by={}", plc.getPlc_code(), id, loginId);
    }

    @Override
    @Transactional("botTransactionManager")
    public int deleteSymptoms(Long plcId, String scope, Long id, String device, String loginId) {
        BotAdmPlc plc = requirePlc(plcId);
        Map<String, Object> param = new HashMap<>();
        param.put("plcId", plc.getId());
        param.put("plcCode", plc.getPlc_code());
        int deleted;
        switch (scope == null ? "" : scope) {
            case "one" -> {
                if (id == null) throw new IllegalArgumentException("지울 설명을 선택해주세요.");
                param.put("id", id);
                deleted = botAdmPlcDao.deleteSymptomCacheById(param);
            }
            case "device" -> {
                param.put("device", required(device, "디바이스").toUpperCase(Locale.ROOT));
                deleted = botAdmPlcDao.deleteSymptomCacheByDevice(param);
            }
            case "orphans" -> deleted = botAdmPlcDao.deleteSymptomCacheOrphans(param);
            case "all" -> deleted = botAdmPlcDao.deleteSymptomCacheByPlcCode(plc.getPlc_code());
            default -> throw new IllegalArgumentException("삭제 범위가 올바르지 않습니다: " + scope);
        }
        log.info("[PLC] 이상현상 설명 삭제: code={} scope={} id={} device={} → {}건 by={}",
                plc.getPlc_code(), scope, id, device, deleted, loginId);
        return deleted;
    }

    // ===================== 코멘트 =====================

    @Override
    public List<Map<String, Object>> getCommentList(Long plcId, String searchVal, int limit) {
        requirePlc(plcId);
        return botAdmPlcDao.getCommentList(plcId, isBlank(searchVal) ? null : searchVal.trim(), Math.max(1, Math.min(limit, 5000)));
    }

    @Override
    public void saveComment(Long plcId, String device, String comment, String loginId) {
        requirePlc(plcId);
        String dev = required(device, "디바이스").toUpperCase(Locale.ROOT);
        if (!looksLikeDevice(dev)) throw new IllegalArgumentException("디바이스 형식이 아닙니다: " + dev);
        if (isBlank(comment)) {
            botAdmPlcDao.deleteDeviceComment(plcId, dev);
            return;
        }
        botAdmPlcDao.upsertDeviceComments(plcId, List.of(Map.of("device", dev, "comment", truncate(comment.trim(), 200))), loginId);
    }

    @Override
    @Transactional("botTransactionManager")
    public Map<String, Object> uploadComments(Long plcId, byte[] content, String loginId) {
        requirePlc(plcId);
        if (content == null || content.length == 0) throw new IllegalArgumentException("빈 파일입니다.");
        DeviceCommentCsvReader.Result r = DeviceCommentCsvReader.read(content);
        if (r.entries().isEmpty()) {
            throw new IllegalArgumentException("코멘트를 찾지 못했습니다. 디바이스·코멘트 두 열(머리줄: Device / Comment)인 CSV인지 확인해주세요.");
        }
        List<Map<String, String>> rows = new ArrayList<>();
        for (DeviceCommentCsvReader.Entry e : r.entries()) {
            rows.add(Map.of("device", e.device(), "comment", e.comment()));
            if (rows.size() == 500) {
                botAdmPlcDao.upsertDeviceComments(plcId, rows, loginId);
                rows = new ArrayList<>();
            }
        }
        botAdmPlcDao.upsertDeviceComments(plcId, rows, loginId);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("total", r.entries().size());
        result.put("skipped", r.skipped());
        result.put("commentCount", botAdmPlcDao.countComments(plcId));
        return result;
    }

    // ===================== 도우미 =====================

    private BotAdmPlc requirePlc(Long plcId) {
        if (plcId == null) throw new IllegalArgumentException("PLC를 선택해주세요.");
        BotAdmPlc plc = botAdmPlcDao.getPlc(plcId);
        if (plc == null) throw new IllegalArgumentException("존재하지 않는 PLC입니다: " + plcId);
        return plc;
    }

    private String toJson(Map<String, UnknownInstruction> unknown) {
        try {
            return objectMapper.writeValueAsString(unknown);
        } catch (JsonProcessingException e) {
            return unknown.keySet().toString();
        }
    }

    private static <E extends Enum<E>> E parseEnum(Class<E> type, String value, String label) {
        if (isBlank(value)) throw new IllegalArgumentException(label + "을(를) 선택해주세요.");
        try {
            return Enum.valueOf(type, value.trim().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException e) {
            throw new IllegalArgumentException(label + " 값이 올바르지 않습니다: " + value
                    + " (가능한 값: " + Arrays.toString(type.getEnumConstants()) + ")");
        }
    }

    private static String required(String value, String label) {
        if (isBlank(value)) throw new IllegalArgumentException(label + "을(를) 입력해주세요.");
        return value.trim();
    }

    private static boolean isBlank(String s) {
        return s == null || s.trim().isEmpty();
    }

    private static boolean truthy(Object v) {
        if (v instanceof Boolean b) return b;
        if (v instanceof Number n) return n.intValue() != 0;
        return v != null && ("1".equals(v.toString()) || "true".equalsIgnoreCase(v.toString()));
    }

    private static Integer toInteger(Object v) {
        return v instanceof Number n ? n.intValue() : null;
    }

    private static String truncate(String s, int max) {
        return s == null || s.length() <= max ? s : s.substring(0, max);
    }
}
