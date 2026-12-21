package com.mes.service.bot.ladder;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 래더 instruction-list → "출력(OUT/SET/RST …) 기준 조건트리" 파서.
 *
 * <p>
 * docs/parse_ladder_reference.py(실데이터로 검증한 파이썬 레퍼런스)를 옮긴 것이다. 스택 규칙과 예외 처리
 * (빈 스택일 때의 대체 동작 등)는 레퍼런스와 같고, 아래를 고치거나 더했다. 명령 이름은 코드에 박지 않고
 * {@link InstructionDictionary}(PLC 명령 세트별 사전)에서 역할을 찾아 처리한다.
 * </p>
 *
 * <h3>① 비교 명령</h3>
 * <p>
 * 레퍼런스는 한 글자 연산자(&gt;, &lt;)가 모두 '='가 됐고, "S2 op S1" 순서라 &gt;= / &lt;= 의 뜻이 뒤집혔다.
 * 미쓰비시 규칙대로 "S1 op S2"(예: AND&gt; R710 D710 → R710 &gt; D710)로 고치고 device=S1, compareOp, constValue=S2로 나눈다.
 * </p>
 *
 * <h3>② 한 줄의 출력이 여러 개일 때</h3>
 * <p>
 * 레퍼런스는 출력마다 결과 스택과 MPS 스택을 모두 비워 분기 출력(MRD/MPP 뒤)과 연속 출력이 조건을 잃었다.
 * 출력 뒤에도 스택을 두고(연속 출력은 같은 조건), MRD/MPP는 저장한 조건으로 "현재 결과"를 바꿔 끼운다.
 * 새 줄은 "출력·응용명령 뒤, MPS가 비어 있을 때 오는 LD"로 판단해 그때 결과 스택을 비운다.
 * </p>
 *
 * <h3>③ 레퍼런스가 무시하던 명령</h3>
 * <ul>
 *   <li>펄스 접점(LDP/ANDP/ORP, LDF …) — 접점으로 넣고 edge를 붙인다(레퍼런스는 접점이 빠지고 블록 짝이 어긋났다).</li>
 *   <li>INV → NOT 노드, MEP/MEF → PULSE 노드.</li>
 *   <li>MC/MCR — MC의 조건을 MCR까지의 모든 출력에 AND로 붙인다.</li>
 *   <li>FF/PLS/PLF — 출력으로 잡는다.</li>
 *   <li>응용명령(MOV, BMOVP, +, FLT …) — 줄 끝으로 본다(다음 줄에 이전 조건이 섞이지 않게).</li>
 * </ul>
 *
 * <h3>미등록 명령</h3>
 * <p>
 * 사전에 없는 명령은 건너뛰고 건수·Step No.를 결과에 남긴다. 그 명령이 접점이었는지 응용명령이었는지 알 수 없으므로,
 * 그 줄부터 스택이 깨끗하게 다시 시작될 때까지 나온 출력은 incomplete(조건이 불완전할 수 있음)로 표시한다.
 * </p>
 *
 * <p>스레드 안전하지 않다 — 파일 하나마다 {@link #parse}로 새 인스턴스를 쓴다.</p>
 */
public final class LadderParser {

    /** MC 하나 — 중첩 번호(N0, N1 …)와 그 조건 */
    private record MasterControl(String nest, ConditionNode condition, boolean incomplete) {
    }

    private final List<LadderRow> rows;
    private final InstructionDictionary dictionary;
    private final List<ConditionNode> resultStack = new ArrayList<>();
    private final List<ConditionNode> mpsStack = new ArrayList<>();
    private final List<MasterControl> masterControls = new ArrayList<>();
    private final List<ParsedOutput> outputs = new ArrayList<>();
    private final Map<String, Integer> unknownCounts = new LinkedHashMap<>();
    private final Map<String, List<Integer>> unknownSteps = new LinkedHashMap<>();

    private String currentSection = "";
    private Integer rungStartStep;
    /** 직전 명령이 출력·응용명령이었는지 — 다음 LD가 새 줄인지 판단한다 */
    private boolean afterTerminal;
    /** 이 줄(스택이 깨끗하게 다시 시작된 뒤)에 미등록 명령이 있었는지 */
    private boolean rungIncomplete;

    private LadderParser(List<LadderRow> rows, InstructionDictionary dictionary) {
        this.rows = rows;
        this.dictionary = dictionary;
    }

    /** CSV 한 파일(분류 하나)의 줄 목록을 그 PLC 명령 세트의 사전으로 파싱한다. */
    public static LadderParseResult parse(List<LadderRow> rows, InstructionDictionary dictionary) {
        LadderParser p = new LadderParser(rows, dictionary);
        p.run();
        Map<String, LadderParseResult.UnknownInstruction> unknown = new LinkedHashMap<>();
        p.unknownCounts.forEach((instr, count) ->
                unknown.put(instr, new LadderParseResult.UnknownInstruction(count, List.copyOf(p.unknownSteps.get(instr)))));
        return new LadderParseResult(List.copyOf(p.outputs), unknown);
    }

    private void run() {
        int n = rows.size();
        int i = 0;
        while (i < n) {
            LadderRow row = rows.get(i);
            String instr = row.instr();

            if (!row.lineStmt().isEmpty() && instr.isEmpty()) {
                currentSection = row.lineStmt();
                i++;
                continue;
            }
            if (instr.isEmpty()) {
                i++;
                continue;
            }

            InstructionRule rule = dictionary.get(instr);
            if (rule == null) {
                onUnknown(row);
                i++;
                continue;
            }
            switch (rule.role()) {
                case LOAD -> onLoad(row, ConditionNode.contact(row.device(), rule.negated(), rule.edge()));
                case AND -> onCombine(NodeType.AND, ConditionNode.contact(row.device(), false),
                        ConditionNode.contact(row.device(), rule.negated(), rule.edge()));
                case OR -> onCombine(NodeType.OR, ConditionNode.contact(row.device(), false),
                        ConditionNode.contact(row.device(), rule.negated(), rule.edge()));
                case COMPARE_LOAD, COMPARE_AND, COMPARE_OR -> i = onCompare(i, row, rule);
                case BLOCK_AND -> onBlock(NodeType.AND);
                case BLOCK_OR -> onBlock(NodeType.OR);
                case PUSH -> onMps();
                case READ -> onMrd();
                case POP -> onMpp();
                case OUTPUT -> onOutput(row, rule.outputType() == null ? instr : rule.outputType());
                case INVERT -> onModify(ConditionNode::not);
                case PULSE -> onModify(c -> ConditionNode.pulse(c, rule.edge()));
                case MASTER_ON -> onMasterOn(row);
                case MASTER_OFF -> onMasterOff(row);
                case APPLICATION -> afterTerminal = true;
                case IGNORE -> { /* 영향 없음 */ }
            }
            i++;
        }
    }

    // ===================== 접점 =====================

    /** LD 계열 — 새 블록을 연다. 출력 뒤 MPS가 비어 있으면 새 줄이라 이전 결과를 버린다. */
    private void onLoad(LadderRow row, ConditionNode node) {
        if (afterTerminal && mpsStack.isEmpty()) {
            resultStack.clear();
            rungIncomplete = false;
        }
        if (resultStack.isEmpty() && mpsStack.isEmpty()) {
            rungStartStep = row.stepNoAsInt();
            rungIncomplete = false;
        }
        afterTerminal = false;
        resultStack.add(node);
    }

    /**
     * AND/OR 계열 — 현재 결과에 직렬/병렬로 붙인다.
     * @param whenEmpty 스택이 비어 있을 때 왼쪽으로 쓸 노드(레퍼런스와 같음: 같은 디바이스의 a접점)
     */
    private void onCombine(NodeType op, ConditionNode whenEmpty, ConditionNode node) {
        afterTerminal = false;
        ConditionNode top = resultStack.isEmpty() ? whenEmpty : pop(resultStack);
        resultStack.add(ConditionNode.combine(op, top, node));
    }

    /** ANB/ORB — 블록 두 개를 합친다(둘 미만이면 무시, 레퍼런스와 같음). */
    private void onBlock(NodeType op) {
        afterTerminal = false;
        if (resultStack.size() >= 2) {
            ConditionNode b = pop(resultStack);
            ConditionNode a = pop(resultStack);
            resultStack.add(ConditionNode.combine(op, a, b));
        }
    }

    /**
     * 비교 명령. 다음 줄이 명령 없이 디바이스만 있으면 그게 두 번째 피연산자(S2)이고, 그 줄은 소비한다.
     * @return 마지막으로 처리한 줄 번호(다음 줄을 소비했으면 i+1)
     */
    private int onCompare(int i, LadderRow row, InstructionRule rule) {
        String right = null;
        if (i + 1 < rows.size()) {
            LadderRow next = rows.get(i + 1);
            if (next.instr().isEmpty() && !next.device().isEmpty()) {
                right = next.device();
                i++;
            }
        }
        ConditionNode node = ConditionNode.compare(row.device(), rule.compareOp(), rule.compareSize(), right);
        switch (rule.role()) {
            case COMPARE_LOAD -> onLoad(row, node);
            case COMPARE_AND -> onCombine(NodeType.AND, node, node);
            default -> onCombine(NodeType.OR, node, node);
        }
        return i;
    }

    /** INV/MEP/MEF — 현재 결과를 감싼다(비어 있으면 무시). */
    private void onModify(java.util.function.UnaryOperator<ConditionNode> wrap) {
        afterTerminal = false;
        if (!resultStack.isEmpty()) {
            resultStack.set(resultStack.size() - 1, wrap.apply(peek(resultStack)));
        }
    }

    // ===================== 분기(MPS/MRD/MPP) =====================

    /** 현재 결과를 저장한다(현재 결과는 그대로). */
    private void onMps() {
        afterTerminal = false;
        if (!resultStack.isEmpty()) {
            mpsStack.add(peek(resultStack));
        }
    }

    /** 저장한 조건으로 현재 결과를 바꿔 끼운다(저장은 유지). */
    private void onMrd() {
        afterTerminal = false;
        if (!mpsStack.isEmpty()) {
            replaceCurrent(peek(mpsStack));
        }
    }

    /** 저장한 조건으로 현재 결과를 바꿔 끼우고 저장을 꺼낸다. */
    private void onMpp() {
        afterTerminal = false;
        if (!mpsStack.isEmpty()) {
            replaceCurrent(pop(mpsStack));
        }
    }

    private void replaceCurrent(ConditionNode node) {
        if (resultStack.isEmpty()) {
            resultStack.add(node);
        } else {
            resultStack.set(resultStack.size() - 1, node);
        }
    }

    // ===================== 마스터 컨트롤(MC/MCR) =====================

    /** MC N0 M10 — 현재 조건을 MCR N0까지의 모든 출력에 건다. 출력 자리 명령이라 줄 끝이다. */
    private void onMasterOn(LadderRow row) {
        if (!resultStack.isEmpty()) {
            masterControls.add(new MasterControl(row.device(), peek(resultStack), rungIncomplete));
        }
        afterTerminal = true;
    }

    /** MCR N0 — N0과 그 안쪽(나중에 건) MC를 모두 푼다. 번호가 없거나 못 찾으면 가장 안쪽 하나만 푼다. */
    private void onMasterOff(LadderRow row) {
        int idx = -1;
        for (int k = masterControls.size() - 1; k >= 0; k--) {
            if (masterControls.get(k).nest().equals(row.device())) {
                idx = k;
                break;
            }
        }
        if (idx < 0) idx = masterControls.size() - 1;
        while (idx >= 0 && masterControls.size() > idx) {
            masterControls.remove(masterControls.size() - 1);
        }
        afterTerminal = true;
    }

    // ===================== 출력 =====================

    /** 출력 — 현재 결과(+ 걸려 있는 MC 조건)를 이 출력의 조건으로 확정한다. 스택은 비우지 않는다. */
    private void onOutput(LadderRow row, String controlType) {
        // 레퍼런스와 같음: 조건이 하나도 없으면 출력 디바이스 자신을 접점으로 둔다
        ConditionNode tree = resultStack.isEmpty() ? ConditionNode.contact(row.device(), false) : peek(resultStack);
        boolean incomplete = rungIncomplete;
        for (int k = masterControls.size() - 1; k >= 0; k--) {
            MasterControl mc = masterControls.get(k);
            tree = ConditionNode.combine(NodeType.AND, mc.condition(), tree);
            incomplete |= mc.incomplete();
        }
        outputs.add(new ParsedOutput(row.device(), controlType, currentSection, rungStartStep, row.stepNoAsInt(),
                incomplete, tree));
        afterTerminal = true;
    }

    // ===================== 미등록 명령 =====================

    private void onUnknown(LadderRow row) {
        unknownCounts.merge(row.instr(), 1, Integer::sum);
        List<Integer> steps = unknownSteps.computeIfAbsent(row.instr(), k -> new ArrayList<>());
        Integer step = row.stepNoAsInt();
        if (step != null && steps.size() < LadderParseResult.SAMPLE_STEPS) {
            steps.add(step);
        }
        rungIncomplete = true;
    }

    // ===================== 스택 =====================

    private static ConditionNode pop(List<ConditionNode> stack) {
        return stack.remove(stack.size() - 1);
    }

    private static ConditionNode peek(List<ConditionNode> stack) {
        return stack.get(stack.size() - 1);
    }
}
