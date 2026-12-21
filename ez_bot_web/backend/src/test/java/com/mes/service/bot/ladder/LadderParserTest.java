package com.mes.service.bot.ladder;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;

/** 작은 래더 예제로 파서·CSV 리더의 규칙을 하나씩 고정한다. */
class LadderParserTest {

    private static final InstructionDictionary DICT = DefaultInstructions.melsecQ();

    // ===================== 기본 접점 / 블록 =====================

    @Test
    void seriesAndParallelContacts() {
        List<ParsedOutput> out = parse(
                "0|LD|X0", "1|AND|X1", "2|ANI|M1", "3|OR|M5", "4|OUT|Y0");
        assertEquals(1, out.size());
        assertEquals("OR(AND(AND(CONTACT X0, CONTACT X1), NOT_CONTACT M1), CONTACT M5)", out.get(0).tree().toString());
        assertEquals("OUT", out.get(0).controlType());
        assertEquals(0, out.get(0).startStepNo());
        assertEquals(4, out.get(0).endStepNo());
    }

    @Test
    void blocksWithAnbOrb() {
        // (X0 OR X1) AND (X2 OR NOT X3)
        List<ParsedOutput> out = parse(
                "0|LD|X0", "1|OR|X1", "2|LD|X2", "3|ORI|X3", "4|ANB|", "5|SET|M10");
        assertEquals("AND(OR(CONTACT X0, CONTACT X1), OR(CONTACT X2, NOT_CONTACT X3))", out.get(0).tree().toString());
        assertEquals("SET", out.get(0).controlType());
    }

    // ===================== ② 다중출력 =====================

    @Test
    void mpsMrdMppBranchesKeepCommonCondition() {
        List<ParsedOutput> out = parse(
                "10|LD|X0", "11|MPS|", "12|AND|X1", "13|OUT|Y1",
                "14|MRD|", "15|AND|X2", "16|OUT|Y2",
                "17|MPP|", "18|ANI|X3", "19|RST|Y3");
        assertEquals(3, out.size());
        assertEquals("AND(CONTACT X0, CONTACT X1)", out.get(0).tree().toString());
        assertEquals("AND(CONTACT X0, CONTACT X2)", out.get(1).tree().toString());
        assertEquals("AND(CONTACT X0, NOT_CONTACT X3)", out.get(2).tree().toString());
        out.forEach(o -> assertEquals(10, o.startStepNo(), "같은 줄"));
    }

    @Test
    void consecutiveOutputsShareCondition() {
        List<ParsedOutput> out = parse(
                "0|LD|X0", "1|RST|L1024", "2|RST|M410", "3|AND|X1", "4|OUT|Y1");
        assertEquals("CONTACT X0", out.get(0).tree().toString());
        assertEquals("CONTACT X0", out.get(1).tree().toString(), "레퍼런스는 여기서 CONTACT M410(자기 자신)이 됐다");
        assertEquals("AND(CONTACT X0, CONTACT X1)", out.get(2).tree().toString(), "출력 뒤 AND는 같은 줄의 연속");
    }

    @Test
    void loadAfterOutputStartsNewRung() {
        List<ParsedOutput> out = parse(
                "0|LD|X0", "1|OUT|Y0", "2|LD|X1", "3|LD|X2", "4|ORB|", "5|OUT|Y1");
        assertEquals("OR(CONTACT X1, CONTACT X2)", out.get(1).tree().toString(), "이전 줄의 X0이 섞이면 안 된다");
        assertEquals(0, out.get(0).startStepNo());
        assertEquals(2, out.get(1).startStepNo());
    }

    @Test
    void applicationInstructionEndsRung() {
        LadderParseResult r = LadderParser.parse(rows(
                "0|LD|X0", "1|BMOVP|R2000", "|  |R300", "3|LD|X1", "4|LD|X2", "5|ORB|", "6|OUT|Y0"), DICT);
        assertEquals("OR(CONTACT X1, CONTACT X2)", r.outputs().get(0).tree().toString(), "BMOVP 줄의 X0이 ORB에 섞이면 안 된다");
        assertTrue(r.unknownInstructions().isEmpty());
    }

    // ===================== ① 비교 =====================

    @Test
    void compareKeepsOperandOrderAndOperator() {
        List<ParsedOutput> out = parse(
                "0|LD|X0", "1|AND>|R710", "|  |D710", "4|OUT|Y0",
                "5|LDD<>|D0", "|  |K0", "8|OR<=|D1", "|  |K5", "11|OUT|Y1");
        assertEquals("AND(CONTACT X0, COMPARE[R710 > D710])", out.get(0).tree().toString());
        assertEquals("OR(COMPARE[D0 D<> K0], COMPARE[D1 <= K5])", out.get(1).tree().toString());
        ConditionNode cmp = out.get(0).tree().getChildren().get(1);
        assertEquals("R710", cmp.getDevice());
        assertEquals(">", cmp.getCompareOp());
        assertEquals("W", cmp.getCompareSize());
        assertEquals("D710", cmp.getConstValue());
    }

    @Test
    void compareKeepsSize() {
        // 16비트(LD>) · 32비트(ANDD<>) · 실수(ANDE<) · 문자열(OR$=)을 구분해 남긴다
        List<ParsedOutput> out = parse(
                "0|LD>|D0", "|  |K1", "3|ANDD<>|D10", "|  |K0", "6|ANDE<|D20", "|  |E1.5",
                "9|OR$=|D30", "|  |D40", "12|OUT|Y0");
        assertEquals("OR(AND(AND(COMPARE[D0 > K1], COMPARE[D10 D<> K0]), COMPARE[D20 E< E1.5]), COMPARE[D30 $= D40])",
                out.get(0).tree().toString());
        ConditionNode or = out.get(0).tree();
        ConditionNode and2 = or.getChildren().get(0);
        ConditionNode and1 = and2.getChildren().get(0);
        assertEquals("W", and1.getChildren().get(0).getCompareSize());
        assertEquals("D", and1.getChildren().get(1).getCompareSize());
        assertEquals("E", and2.getChildren().get(1).getCompareSize());
        assertEquals("$", or.getChildren().get(1).getCompareSize());
    }

    @Test
    void compareWithoutSecondOperand() {
        List<ParsedOutput> out = parse("0|LD=|D0", "1|OUT|Y0");
        ConditionNode cmp = out.get(0).tree();
        assertEquals("D0", cmp.getDevice());
        assertNull(cmp.getConstValue());
    }

    // ===================== ③ 레퍼런스가 무시하던 명령 =====================

    @Test
    void pulseContactsOpenBlocksAndKeepEdge() {
        // 03_DATA.csv step 1017~1027 그대로: SM401 AND ((R400 <> R420) OR (M302↑ AND NOT M132))
        List<ParsedOutput> out = parse(
                "1017|LD|SM401", "1018|MPS|", "1019|LD<>|R400", "|  |R420", "1022|LDP|M302", "1024|ANI|M132",
                "1025|ORB|", "1026|ANB|", "1027|SET|M130");
        assertEquals("AND(CONTACT SM401, OR(COMPARE[R400 <> R420], AND(CONTACT M302↑, NOT_CONTACT M132)))",
                out.get(0).tree().toString());
        assertEquals("OR(CONTACT X0, CONTACT X1↓)", parse("0|LD|X0", "1|ORF|X1", "2|OUT|Y0").get(0).tree().toString());
    }

    @Test
    void invertAndPulseWrapCurrentResult() {
        assertEquals("NOT(AND(CONTACT X0, CONTACT X1))",
                parse("0|LD|X0", "1|AND|X1", "2|INV|", "3|OUT|Y0").get(0).tree().toString());
        assertEquals("PULSE↑(AND(CONTACT X0, COMPARE[C190 = K1]))",
                parse("0|LD|X0", "1|AND=|C190", "|  |K1", "4|MEP|", "5|SET|M302").get(0).tree().toString());
    }

    @Test
    void masterControlAppliesToOutputsUntilMcr() {
        List<ParsedOutput> out = parse(
                "0|LD|X0", "1|MC|N0", "|  |M10",
                "4|LD|X1", "5|OUT|Y1",
                "6|LD|X2", "7|OUT|Y2",
                "8|MCR|N0",
                "9|LD|X3", "10|OUT|Y3");
        assertEquals("AND(CONTACT X0, CONTACT X1)", out.get(0).tree().toString());
        assertEquals("AND(CONTACT X0, CONTACT X2)", out.get(1).tree().toString());
        assertEquals("CONTACT X3", out.get(2).tree().toString(), "MCR 뒤에는 MC 조건이 없다");
    }

    @Test
    void ffAndPlsAreOutputs() {
        List<ParsedOutput> out = parse("0|LDP|X0", "1|FF|Y0", "2|LD|X1", "3|PLS|M5");
        assertEquals("FF", out.get(0).controlType());
        assertEquals("PLS", out.get(1).controlType());
        assertEquals("CONTACT X1", out.get(1).tree().toString(), "FF 뒤 LD는 새 줄");
    }

    // ===================== 미등록 명령 =====================

    @Test
    void unknownInstructionMarksRungIncompleteUntilCleanRestart() {
        List<InstructionRule> rules = new java.util.ArrayList<>(DefaultInstructions.melsecQRules());
        rules.removeIf(r -> r.instr().equals("LDP"));
        InstructionDictionary withoutLdp = InstructionDictionary.of(rules);

        LadderParseResult r = LadderParser.parse(rows(
                "10|LD|X0", "11|LDP|M302", "12|ANI|M132", "13|ORB|", "14|SET|M130", "15|RST|M131",
                "16|LD|X1", "17|OUT|Y1",
                "20|LDP|M5", "21|OUT|Y2"), withoutLdp);

        assertEquals(1, r.unknownInstructions().size());
        assertEquals(2, r.unknownInstructions().get("LDP").count());
        assertEquals(List.of(11, 20), r.unknownInstructions().get("LDP").sampleSteps());

        List<ParsedOutput> out = r.outputs();
        assertTrue(out.get(0).incomplete(), "LDP가 빠진 줄");
        assertTrue(out.get(1).incomplete(), "같은 줄의 연속 출력도");
        assertFalse(out.get(2).incomplete(), "출력 뒤 LD로 깨끗하게 새 줄이 시작됨");
        assertTrue(out.get(3).incomplete(), "LDP 자리만 남고 이전 줄 조건이 남아 있을 수 있어 불완전");
        assertEquals(3, r.incompleteCount());
    }

    // ===================== 섹션 / 기타 =====================

    @Test
    void lineStatementBecomesSection() {
        List<LadderRow> rows = new ArrayList<>();
        rows.add(new LadderRow("0", "[Title]히터 제어", "", ""));
        rows.addAll(rows("8|LD|X0", "9|OUT|Y0"));
        rows.add(new LadderRow("10", "냉각", "", ""));
        rows.addAll(rows("12|LD|X1", "13|OUT|Y1"));
        List<ParsedOutput> out = LadderParser.parse(rows, DICT).outputs();
        assertEquals("[Title]히터 제어", out.get(0).section());
        assertEquals("냉각", out.get(1).section());
    }

    @Test
    void timerSetValueRowIsIgnored() {
        List<ParsedOutput> out = parse("0|LD|X0", "1|OUT|T0", "|  |K10", "4|LD|T0", "5|OUT|Y0");
        assertEquals("T0", out.get(0).device());
        assertEquals("CONTACT T0", out.get(1).tree().toString());
    }

    // ===================== CSV 리더 =====================

    private static final String SAMPLE = "\"(Untitled Project)\"\r\n"
            + "\"PLC Information:\"\t\"QCPU (Q mode) Q03UDV\"\r\n"
            + "\"Step No.\"\t\"Line Statement\"\t\"Instruction\"\t\"I/O(Device)\"\t\"Blank\"\t\"PI Statement\"\t\"Note\"\r\n"
            + "\"0\"\t\"[Title]자동 \"\"운전\"\"\"\t\"\"\t\"\"\t\"\"\t\"\"\t\"\"\r\n"
            + "\"8\"\t\"\"\t\"LD\"\t\"X0F\"\t\"\"\t\"\"\t\"\"\r\n"
            + "\"9\"\t\"\"\t\"OUT\"\t\"M110\"\t\"\"\t\"\"\t\"\"\r\n";

    @Test
    void readsUtf16LeWithBom() throws IOException {
        byte[] body = SAMPLE.getBytes(StandardCharsets.UTF_16LE);
        byte[] bytes = new byte[body.length + 2];
        bytes[0] = (byte) 0xFF;
        bytes[1] = (byte) 0xFE;
        System.arraycopy(body, 0, bytes, 2, body.length);
        assertSampleRows(LadderCsvReader.read(new ByteArrayInputStream(bytes)));
    }

    @Test
    void readsUtf8WithoutBomAndMs949() throws IOException {
        assertSampleRows(LadderCsvReader.read(new ByteArrayInputStream(SAMPLE.getBytes(StandardCharsets.UTF_8))));
        assertSampleRows(LadderCsvReader.read(new ByteArrayInputStream(SAMPLE.getBytes(Charset.forName("MS949")))));
    }

    private static void assertSampleRows(List<LadderRow> rows) {
        assertEquals(3, rows.size(), "머리줄 이전과 머리줄은 빠진다");
        assertEquals("[Title]자동 \"운전\"", rows.get(0).lineStmt(), "따옴표 이스케이프");
        assertEquals(new LadderRow("8", "", "LD", "X0F"), rows.get(1));
        assertEquals("M110", LadderParser.parse(rows, DICT).outputs().get(0).device());
    }

    // ===================== 도우미 =====================

    /** "step|instr|device" 줄들 → 출력 목록 */
    private static List<ParsedOutput> parse(String... lines) {
        return LadderParser.parse(rows(lines), DICT).outputs();
    }

    private static List<LadderRow> rows(String... lines) {
        List<LadderRow> rows = new ArrayList<>();
        for (String line : lines) {
            String[] p = line.split("\\|", -1);
            rows.add(new LadderRow(p[0], "", p[1], p[2]));
        }
        return rows;
    }
}
