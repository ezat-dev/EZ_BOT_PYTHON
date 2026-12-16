package com.mes.service.bot.ladder;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * 테스트 전용 — docs/parse_ladder_reference.py의 parse_category를 버그까지 한 줄씩 그대로 옮긴 것.
 *
 * <p>
 * 이 파서가 reference_output.json과 100% 같다는 것으로 CSV 읽기·스택 처리·트리 모양이 레퍼런스와 같음을 확인하고,
 * 그다음 고친 {@link LadderParser}와 비교해 "달라진 곳은 ①②번 버그 케이스뿐"임을 확인한다.
 * 비교 노드는 레퍼런스처럼 문자열 하나("S2 op S1")를 device에 담는다.
 * </p>
 */
final class LegacyPythonParser {

    static final Set<String> COMPARE_OPS = Set.of(
            "AND=", "AND<>", "AND>", "AND<", "AND>=", "AND<=",
            "LD=", "LD<>", "LD>", "LD<", "LD>=", "LD<=",
            "OR=", "OR<>", "OR>", "OR<", "OR>=", "OR<=",
            "ANDD<>", "ORD<>", "LDD<>");

    private LegacyPythonParser() {
    }

    static List<ParsedOutput> parse(List<LadderRow> rows) {
        List<ParsedOutput> outputs = new ArrayList<>();
        List<ConditionNode> resultStack = new ArrayList<>();
        List<ConditionNode> mpsStack = new ArrayList<>();
        String currentSection = "";

        int i = 0;
        int n = rows.size();
        while (i < n) {
            LadderRow r = rows.get(i);
            String instr = r.instr();
            String device = r.device();
            if (!r.lineStmt().isEmpty() && instr.isEmpty()) {
                currentSection = r.lineStmt();
                i++;
                continue;
            }
            if (instr.isEmpty()) {
                i++;
                continue;
            }

            if (instr.equals("LD") || instr.equals("LDI")) {
                resultStack.add(ConditionNode.contact(device, instr.equals("LDI")));
            } else if (instr.equals("AND") || instr.equals("ANI")) {
                ConditionNode top = !resultStack.isEmpty() ? pop(resultStack) : ConditionNode.contact(device, false);
                resultStack.add(ConditionNode.combine(NodeType.AND, top, ConditionNode.contact(device, instr.equals("ANI"))));
            } else if (instr.equals("OR") || instr.equals("ORI")) {
                ConditionNode top = !resultStack.isEmpty() ? pop(resultStack) : ConditionNode.contact(device, false);
                resultStack.add(ConditionNode.combine(NodeType.OR, top, ConditionNode.contact(device, instr.equals("ORI"))));
            } else if (instr.equals("ANB")) {
                if (resultStack.size() >= 2) {
                    ConditionNode b = pop(resultStack);
                    ConditionNode a = pop(resultStack);
                    resultStack.add(ConditionNode.combine(NodeType.AND, a, b));
                }
            } else if (instr.equals("ORB")) {
                if (resultStack.size() >= 2) {
                    ConditionNode b = pop(resultStack);
                    ConditionNode a = pop(resultStack);
                    resultStack.add(ConditionNode.combine(NodeType.OR, a, b));
                }
            } else if (instr.equals("MPS")) {
                if (!resultStack.isEmpty()) mpsStack.add(resultStack.get(resultStack.size() - 1));
            } else if (instr.equals("MRD")) {
                if (!mpsStack.isEmpty()) resultStack.add(mpsStack.get(mpsStack.size() - 1));
            } else if (instr.equals("MPP")) {
                if (!mpsStack.isEmpty()) resultStack.add(pop(mpsStack));
            } else if (instr.equals("OUT") || instr.equals("SET") || instr.equals("RST")) {
                ConditionNode tree = !resultStack.isEmpty()
                        ? resultStack.get(resultStack.size() - 1)
                        : ConditionNode.contact(device, false);
                outputs.add(new ParsedOutput(device, instr, currentSection,
                        null, r.stepNoAsInt(), false, tree));
                resultStack = new ArrayList<>();
                mpsStack = new ArrayList<>();
            } else if (COMPARE_OPS.contains(instr)) {
                String operand1 = device;
                String operand2 = null;
                if (i + 1 < n && rows.get(i + 1).instr().isEmpty() && !rows.get(i + 1).device().isEmpty()) {
                    operand2 = rows.get(i + 1).device();
                    i++;
                }
                char c = instr.charAt(instr.length() - 2);
                String op = (c == '<' || c == '>' || c == '=') ? instr.substring(instr.length() - 2) : "=";
                String text = ((operand2 == null ? "" : operand2) + " " + op + " " + operand1).strip();
                ConditionNode cmp = ConditionNode.of(NodeType.COMPARE, text, null, null, null, null, null);
                if (instr.startsWith("LD")) {
                    resultStack.add(cmp);
                } else if (instr.startsWith("AND")) {
                    ConditionNode top = !resultStack.isEmpty() ? pop(resultStack) : cmp;
                    resultStack.add(ConditionNode.combine(NodeType.AND, top, cmp));
                } else if (instr.startsWith("OR")) {
                    ConditionNode top = !resultStack.isEmpty() ? pop(resultStack) : cmp;
                    resultStack.add(ConditionNode.combine(NodeType.OR, top, cmp));
                }
            }
            i++;
        }
        return outputs;
    }

    private static ConditionNode pop(List<ConditionNode> s) {
        return s.remove(s.size() - 1);
    }
}
