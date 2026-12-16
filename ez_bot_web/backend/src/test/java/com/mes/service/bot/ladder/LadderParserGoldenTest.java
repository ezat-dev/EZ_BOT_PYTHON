package com.mes.service.bot.ladder;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 실제 래더 CSV 4개(src/test/resources/ladder)로 하는 검증.
 *
 * <ol>
 *   <li>레퍼런스 그대로 옮긴 {@link LegacyPythonParser} 결과 == reference_output.json (100%)
 *       → CSV 읽기(UTF-16LE, 따옴표 TSV)와 스택 처리가 레퍼런스와 같다.</li>
 *   <li>고친 {@link LadderParser}(기본 명령 사전 MELSEC_Q)와 레거시 결과를 출력마다 비교:
 *       다른 출력은 모두 아래 사유로 설명돼야 하고, 그 외(단일출력 + AND/OR)는 레퍼런스와 똑같아야 한다.
 *       <ul>
 *         <li>① 비대칭 비교(&gt; &lt; &gt;= &lt;=)</li>
 *         <li>② 같은 렁의 두 번째 이후 출력 / MPS 분기</li>
 *         <li>③ 레퍼런스가 무시하던 명령(LDP, MEP, INV, BMOVP …)이 렁 안이나 바로 앞 렁에 있음 / MC 구간</li>
 *       </ul>
 *   </li>
 * </ol>
 */
class LadderParserGoldenTest {

    /** 레퍼런스 FILES와 같은 순서. 01AUTO.csv는 다른 프로젝트 파일이라 뺐다(reference_output.json에서도 AUTO 출력을 뺐다). */
    private static final String[][] FILES = {
            {"MAIN", "01_MAIN.csv"}, {"ALARM", "02_ALARM.csv"}, {"DATA", "03_DATA.csv"},
    };
    private static final Set<String> SYMMETRIC_OPS = Set.of("=", "<>");
    private static final Set<String> BRANCH_INSTR = Set.of("MPS", "MRD", "MPP");
    /** 레퍼런스가 출력으로 잡던 종류 — FF/PLS/PLF는 레퍼런스에 없다 */
    private static final Set<String> LEGACY_OUTPUTS = Set.of("OUT", "SET", "RST");
    /** 레퍼런스가 알던 명령(나머지는 레퍼런스가 통째로 무시했다) */
    private static final Set<String> LEGACY_KNOWN = new HashSet<>();

    static {
        LEGACY_KNOWN.addAll(List.of("LD", "LDI", "AND", "ANI", "OR", "ORI", "ANB", "ORB", "MPS", "MRD", "MPP",
                "OUT", "SET", "RST", "MOV", "MOVP", "FMOV", "FMOVP", "PLS", "INCP", "+P", "*", "BIN", "-", "BSFLP", "END"));
        LEGACY_KNOWN.addAll(LegacyPythonParser.COMPARE_OPS);
        LEGACY_KNOWN.remove("PLS"); // 레퍼런스는 건너뛰었지만 이제 출력으로 잡는다
    }

    private static final InstructionDictionary DICT = DefaultInstructions.melsecQ();
    private static final Map<String, List<LadderRow>> rowsByCategory = new LinkedHashMap<>();
    private static JsonNode reference;

    @BeforeAll
    static void load() throws IOException {
        for (String[] f : FILES) {
            try (InputStream in = LadderParserGoldenTest.class.getResourceAsStream("/ladder/" + f[1])) {
                rowsByCategory.put(f[0], LadderCsvReader.read(Objects.requireNonNull(in, f[1])));
            }
        }
        try (InputStream in = LadderParserGoldenTest.class.getResourceAsStream("/ladder/reference_output.json")) {
            reference = new ObjectMapper().readTree(in);
        }
    }

    private static List<ParsedOutput> fixed(String category) {
        return LadderParser.parse(rowsByCategory.get(category), DICT).outputs();
    }

    /** 레퍼런스와 비교할 수 있는 출력만(OUT/SET/RST) */
    private static List<ParsedOutput> fixedLegacyKinds(String category) {
        return fixed(category).stream().filter(o -> LEGACY_OUTPUTS.contains(o.controlType())).toList();
    }

    // ===================== 1. 레거시 == 레퍼런스 =====================

    @Test
    void legacyPortMatchesReferenceExactly() {
        Map<String, List<String>> legacyIndex = new LinkedHashMap<>();
        for (String[] f : FILES) {
            for (ParsedOutput o : LegacyPythonParser.parse(rowsByCategory.get(f[0]))) {
                legacyIndex.computeIfAbsent(o.device(), k -> new ArrayList<>())
                        .add(entryKey(o.controlType(), f[0], f[1], o.section(), legacyCanon(o.tree())));
            }
        }

        Map<String, List<String>> refIndex = new LinkedHashMap<>();
        for (Iterator<Map.Entry<String, JsonNode>> it = reference.fields(); it.hasNext(); ) {
            Map.Entry<String, JsonNode> e = it.next();
            List<String> list = new ArrayList<>();
            for (JsonNode x : e.getValue()) {
                list.add(entryKey(x.get("control_type").asText(), x.get("category_code").asText(),
                        x.get("category_name").asText(), x.get("section").asText(), jsonCanon(x.get("tree"))));
            }
            refIndex.put(e.getKey(), list);
        }

        assertEquals(refIndex.keySet(), legacyIndex.keySet(), "디바이스 목록");
        int total = 0;
        for (String device : refIndex.keySet()) {
            assertEquals(refIndex.get(device), legacyIndex.get(device), "디바이스 " + device);
            total += refIndex.get(device).size();
        }
        assertEquals(476, total, "레퍼런스 출력 수");
    }

    // ===================== 2. 고친 파서 vs 레퍼런스 =====================

    @Test
    void defaultDictionaryCoversAllInstructionsInFixtures() {
        for (String[] f : FILES) {
            LadderParseResult r = LadderParser.parse(rowsByCategory.get(f[0]), DICT);
            assertTrue(r.unknownInstructions().isEmpty(), f[0] + " 미등록 명령: " + r.unknownInstructions().keySet());
            assertEquals(0, r.incompleteCount(), f[0] + " 불완전 출력");
        }
    }

    @Test
    void fixedParserDiffersOnlyOnKnownCases() {
        Map<String, Integer> reasons = new TreeMap<>();
        List<String> unexplained = new ArrayList<>();
        List<String> samples = new ArrayList<>();
        int same = 0;
        int total = 0;

        for (String[] f : FILES) {
            List<LadderRow> rows = rowsByCategory.get(f[0]);
            List<ParsedOutput> legacy = LegacyPythonParser.parse(rows);
            // 사유 판단(앞 출력과 같은 렁인지 등)에 같은 객체를 써야 하므로 한 번만 파싱해서 걸러 쓴다
            List<ParsedOutput> fixedAll = fixed(f[0]);
            List<ParsedOutput> fixed = fixedAll.stream().filter(o -> LEGACY_OUTPUTS.contains(o.controlType())).toList();
            assertEquals(legacy.size(), fixed.size(), f[0] + " OUT/SET/RST 출력 수");

            for (int k = 0; k < fixed.size(); k++) {
                ParsedOutput fo = fixed.get(k);
                ParsedOutput lo = legacy.get(k);
                total++;
                assertEquals(lo.device(), fo.device(), f[0] + "#" + k + " 디바이스");
                assertEquals(lo.controlType(), fo.controlType(), f[0] + "#" + k + " 종류");
                assertEquals(lo.section(), fo.section(), f[0] + "#" + k + " 섹션");

                if (legacyCanon(lo.tree()).equals(fixedAsLegacyCanon(fo.tree()))) {
                    same++;
                    continue;
                }
                List<String> why = explain(rows, fixedAll, fo);
                if (why.isEmpty()) {
                    unexplained.add(f[0] + " " + fo.device() + " step " + fo.endStepNo()
                            + "\n    legacy: " + lo.tree() + "\n    fixed : " + fo.tree());
                } else {
                    why.forEach(w -> reasons.merge(w, 1, Integer::sum));
                    if (samples.size() < 4 || why.stream().anyMatch(w -> w.startsWith("③")) && samples.size() < 8) {
                        samples.add(f[0] + " " + fo.controlType() + " " + fo.device() + " step " + fo.endStepNo() + " " + why
                                + "\n    legacy: " + lo.tree() + "\n    fixed : " + fo.tree());
                    }
                }
            }
        }

        System.out.printf("[golden] OUT/SET/RST %d개 중 레퍼런스와 같음 %d, 다름 %d — 사유별 %s%n",
                total, same, total - same, reasons);
        samples.forEach(s -> System.out.println("[golden] 예) " + s));
        unexplained.forEach(s -> System.out.println("[golden] 설명 안 됨) " + s));
        assertTrue(unexplained.isEmpty(), "①②③ 사유로 설명되지 않는 차이 " + unexplained.size() + "건");
    }

    /**
     * 지목한 디바이스 확인.
     * <ul>
     *   <li>M601 — 단일출력 + AND/OR만 쓴다 → 레퍼런스와 같아야 한다.</li>
     *   <li>M302 — 출력 2개 중 MAIN의 RST는 단순 렁이라 같아야 하고,
     *       DATA의 SET은 MRD 분기(②)라 레퍼런스(같은 비교를 자기 자신과 AND한 모양)와 달라야 맞다.</li>
     * </ul>
     */
    @Test
    void namedDevicesBehaveAsExpected() {
        List<String[]> m601Ref = refEntries("M601");
        List<String[]> m601Got = fixedEntries("M601");
        assertFalse(m601Ref.isEmpty(), "M601 레퍼런스 없음");
        assertEquals(m601Ref.size(), m601Got.size(), "M601 출력 수");
        for (int i = 0; i < m601Ref.size(); i++) {
            assertEquals(String.join("|", m601Ref.get(i)), String.join("|", m601Got.get(i)), "M601 #" + i);
        }

        List<String[]> m302Ref = refEntries("M302");
        List<String[]> m302Got = fixedEntries("M302");
        assertEquals(2, m302Got.size(), "M302 출력 수");
        for (int i = 0; i < 2; i++) {
            String[] ref = m302Ref.get(i);
            String[] got = m302Got.get(i);
            assertEquals(ref[0] + "|" + ref[1], got[0] + "|" + got[1], "M302 #" + i + " 종류/분류");
            if ("MAIN".equals(got[1])) {
                assertEquals(ref[2], got[2], "M302 RST(MAIN) — 단순 렁이라 같아야 함");
            } else {
                assertFalse(ref[2].equals(got[2]), "M302 " + got[0] + "(" + got[1] + ") — 분기 출력이라 달라야 함");
            }
        }
    }

    /** 파일별 출력 수(종류별)를 보여 준다(검증이 아니라 확인용). */
    @Test
    void printSummary() {
        for (String[] f : FILES) {
            LadderParseResult r = LadderParser.parse(rowsByCategory.get(f[0]), DICT);
            Map<String, Integer> byType = new TreeMap<>();
            r.outputs().forEach(o -> byType.merge(o.controlType(), 1, Integer::sum));
            System.out.printf("[summary] %s rows=%d outputs=%s unknown=%s%n",
                    f[0], rowsByCategory.get(f[0]).size(), byType, r.unknownInstructions().keySet());
        }
    }

    // ===================== 차이 사유 =====================

    private static List<String> explain(List<LadderRow> rows, List<ParsedOutput> fixedAll, ParsedOutput o) {
        List<String> why = new ArrayList<>();
        if (hasAsymmetricCompare(o.tree())) why.add("①비대칭비교");
        int idx = fixedAll.indexOf(o);
        if (idx > 0 && Objects.equals(fixedAll.get(idx - 1).startStepNo(), o.startStepNo())) why.add("②연속출력");
        if (rangeHas(rows, o.startStepNo(), o.endStepNo(), BRANCH_INSTR::contains)) why.add("②MPS분기");
        if (rangeHas(rows, o.startStepNo(), o.endStepNo(), i -> !LEGACY_KNOWN.contains(i))) why.add("③신규명령(렁)");
        Integer prevEnd = idx > 0 ? fixedAll.get(idx - 1).endStepNo() : Integer.valueOf(-1);
        if (o.startStepNo() != null && prevEnd != null
                && rangeHas(rows, prevEnd + 1, o.startStepNo() - 1, i -> !LEGACY_KNOWN.contains(i))) {
            why.add("③신규명령(앞렁)");
        }
        if (inMasterControl(rows, o.endStepNo())) why.add("③MC구간");
        return why;
    }

    private static boolean hasAsymmetricCompare(ConditionNode n) {
        if (n.getType() == NodeType.COMPARE && !SYMMETRIC_OPS.contains(n.getCompareOp())) return true;
        return n.getChildren().stream().anyMatch(LadderParserGoldenTest::hasAsymmetricCompare);
    }

    private static boolean rangeHas(List<LadderRow> rows, Integer from, Integer to, java.util.function.Predicate<String> instr) {
        if (from == null || to == null) return false;
        for (LadderRow r : rows) {
            Integer s = r.stepNoAsInt();
            if (s != null && s >= from && s <= to && !r.instr().isEmpty() && instr.test(r.instr())) return true;
        }
        return false;
    }

    private static boolean inMasterControl(List<LadderRow> rows, Integer step) {
        if (step == null) return false;
        int depth = 0;
        for (LadderRow r : rows) {
            Integer s = r.stepNoAsInt();
            if (s != null && s >= step) break;
            if ("MC".equals(r.instr())) depth++;
            if ("MCR".equals(r.instr()) && depth > 0) depth--;
        }
        return depth > 0;
    }

    // ===================== 비교용 정규형 =====================

    private static String entryKey(String type, String catCode, String catName, String section, String tree) {
        return type + "|" + catCode + "|" + catName + "|" + section + "|" + tree;
    }

    /** {종류, 분류, 트리 정규형} */
    private static List<String[]> refEntries(String device) {
        List<String[]> list = new ArrayList<>();
        for (JsonNode x : reference.get(device)) {
            list.add(new String[] {x.get("control_type").asText(), x.get("category_code").asText(), jsonCanon(x.get("tree"))});
        }
        return list;
    }

    private static List<String[]> fixedEntries(String device) {
        List<String[]> list = new ArrayList<>();
        for (String[] f : FILES) {
            for (ParsedOutput o : fixedLegacyKinds(f[0])) {
                if (o.device().equals(device)) {
                    list.add(new String[] {o.controlType(), f[0], fixedAsLegacyCanon(o.tree())});
                }
            }
        }
        return list;
    }

    /** 레거시(레퍼런스) 트리 정규형 — id는 빼고 type/device/children만 */
    private static String legacyCanon(ConditionNode n) {
        StringBuilder sb = new StringBuilder(n.getType().name()).append(':').append(n.getDevice() == null ? "" : n.getDevice());
        appendChildren(sb, n, LadderParserGoldenTest::legacyCanon);
        return sb.toString();
    }

    /**
     * 고친 트리를 레퍼런스 표기로 바꾼 정규형. 비교 노드는 레퍼런스처럼 "S2 op S1" 문자열로 만든다 —
     * 대칭 연산자(=, &lt;&gt;)는 레퍼런스와 같은 문자열이 되고, 비대칭 연산자는 달라지는 게 맞다(①).
     * 펄스·NOT·PULSE처럼 레퍼런스에 없는 표기는 그대로 둬서 다르게 나온다(③).
     */
    private static String fixedAsLegacyCanon(ConditionNode n) {
        if (n.getType() == NodeType.COMPARE) {
            return "COMPARE:" + ((n.getConstValue() == null ? "" : n.getConstValue()) + " " + n.getCompareOp() + " " + n.getDevice()).strip();
        }
        StringBuilder sb = new StringBuilder(n.getType().name()).append(':').append(n.getDevice() == null ? "" : n.getDevice());
        if (n.getEdge() != null) sb.append('@').append(n.getEdge());
        appendChildren(sb, n, LadderParserGoldenTest::fixedAsLegacyCanon);
        return sb.toString();
    }

    private static void appendChildren(StringBuilder sb, ConditionNode n, java.util.function.Function<ConditionNode, String> f) {
        if (n.getChildren().isEmpty()) return;
        sb.append('(');
        for (int i = 0; i < n.getChildren().size(); i++) {
            if (i > 0) sb.append(',');
            sb.append(f.apply(n.getChildren().get(i)));
        }
        sb.append(')');
    }

    private static String jsonCanon(JsonNode n) {
        StringBuilder sb = new StringBuilder(n.get("type").asText()).append(':')
                .append(n.get("device").isNull() ? "" : n.get("device").asText());
        JsonNode children = n.get("children");
        if (children != null && children.size() > 0) {
            sb.append('(');
            for (int i = 0; i < children.size(); i++) {
                if (i > 0) sb.append(',');
                sb.append(jsonCanon(children.get(i)));
            }
            sb.append(')');
        }
        return sb.toString();
    }
}
