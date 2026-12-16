package com.mes.service.bot.ladder;

import java.util.List;

/**
 * 조건 트리 노드(불변).
 *
 * <ul>
 *   <li>AND / OR — children 2개, device 없음</li>
 *   <li>CONTACT / NOT_CONTACT — device(접점), children 없음. 펄스 접점(LDP/ANDF …)이면 edge</li>
 *   <li>COMPARE — device(S1) compareOp constValue(S2). 예: AND&gt; R710 D710 → R710 &gt; D710.
 *       compareSize = W(16비트) / D(32비트) / E(실수) / $(문자열)</li>
 *   <li>NOT — children 1개 (INV)</li>
 *   <li>PULSE — children 1개 + edge (MEP/MEF)</li>
 * </ul>
 *
 * <p>
 * MPS/MRD/MPP는 같은 조건 묶음을 여러 출력이 함께 쓴다 — 불변이라 같은 노드 객체를 여러 트리에서
 * 그대로 공유해도 안전하다. DB에 저장할 때는 나오는 자리마다 행을 따로 만든다.
 * </p>
 */
public final class ConditionNode {

    private final NodeType type;
    private final String device;
    private final String compareOp;
    private final String compareSize;
    private final String constValue;
    private final Edge edge;
    private final List<ConditionNode> children;

    private ConditionNode(NodeType type, String device, String compareOp, String compareSize, String constValue,
                          Edge edge, List<ConditionNode> children) {
        this.type = type;
        this.device = device;
        this.compareOp = compareOp;
        this.compareSize = compareSize;
        this.constValue = constValue;
        this.edge = edge;
        this.children = children == null ? List.of() : List.copyOf(children);
    }

    /** a접점(LD/AND/OR) 또는 b접점(LDI/ANI/ORI) */
    public static ConditionNode contact(String device, boolean negated) {
        return contact(device, negated, null);
    }

    /** 접점 — edge가 있으면 펄스 접점(LDP/LDF …) */
    public static ConditionNode contact(String device, boolean negated, Edge edge) {
        return new ConditionNode(negated ? NodeType.NOT_CONTACT : NodeType.CONTACT, device, null, null, null, edge, null);
    }

    /** 비교 접점 — left(S1) op right(S2), 16비트 */
    public static ConditionNode compare(String left, String op, String right) {
        return compare(left, op, "W", right);
    }

    /** 비교 접점 — left(S1) op right(S2). size: W(16비트) / D(32비트) / E(실수) / $(문자열) */
    public static ConditionNode compare(String left, String op, String size, String right) {
        return new ConditionNode(NodeType.COMPARE, left, op, size, right, null, null);
    }

    /** AND(a, b) 또는 OR(a, b) */
    public static ConditionNode combine(NodeType op, ConditionNode a, ConditionNode b) {
        if (op != NodeType.AND && op != NodeType.OR) {
            throw new IllegalArgumentException("combine은 AND/OR만 가능합니다: " + op);
        }
        return new ConditionNode(op, null, null, null, null, null, List.of(a, b));
    }

    /** 연산결과 반전 (INV) */
    public static ConditionNode not(ConditionNode child) {
        return new ConditionNode(NodeType.NOT, null, null, null, null, null, List.of(child));
    }

    /** 연산결과 펄스화 (MEP/MEF) */
    public static ConditionNode pulse(ConditionNode child, Edge edge) {
        return new ConditionNode(NodeType.PULSE, null, null, null, null, edge, List.of(child));
    }

    /** 값을 그대로 지정해 만든다(DB에서 다시 만들 때, 테스트 등). */
    public static ConditionNode of(NodeType type, String device, String compareOp, String compareSize,
                                   String constValue, Edge edge, List<ConditionNode> children) {
        return new ConditionNode(type, device, compareOp, compareSize, constValue, edge, children);
    }

    public NodeType getType() { return type; }
    public String getDevice() { return device; }
    public String getCompareOp() { return compareOp; }
    public String getCompareSize() { return compareSize; }
    public String getConstValue() { return constValue; }
    public Edge getEdge() { return edge; }
    public List<ConditionNode> getChildren() { return children; }

    /** 디버깅·테스트용 한 줄 표현. 예: AND(CONTACT X0, NOT_CONTACT M1↑) */
    @Override
    public String toString() {
        String e = edge == null ? "" : (edge == Edge.RISING ? "↑" : "↓");
        return switch (type) {
            case CONTACT, NOT_CONTACT -> type + " " + device + e;
            // 크기는 미쓰비시 표기처럼 연산자 앞에(16비트는 생략) — COMPARE[D0 D<> K0]
            case COMPARE -> "COMPARE[" + device + " "
                    + (compareSize == null || "W".equals(compareSize) ? "" : compareSize) + compareOp + " " + constValue + "]";
            case NOT -> "NOT(" + children.get(0) + ")";
            case PULSE -> "PULSE" + e + "(" + children.get(0) + ")";
            default -> type + "(" + children.get(0) + ", " + children.get(1) + ")";
        };
    }
}
