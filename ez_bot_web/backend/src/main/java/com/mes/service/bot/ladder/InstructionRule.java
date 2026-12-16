package com.mes.service.bot.ladder;

/**
 * 명령 하나의 처리 규칙 — bot_adm_plc_instruction 한 행.
 *
 * @param instr      명령 (LD, LDP, AND&gt;, MOV …)
 * @param role       역할
 * @param negated    b접점 여부 (LDI/ANI/ORI) — 접점 역할에만 의미가 있다
 * @param edge       펄스 종류 (LDP/MEP → RISING, LDF/MEF → FALLING), 없으면 null
 * @param compareOp  비교 연산자 (= &lt;&gt; &gt; &lt; &gt;= &lt;=) — 비교 역할에만
 * @param compareSize 비교 크기 (W 16비트 / D 32비트 / E 실수 / $ 문자열) — 비교 역할에만
 * @param outputType 출력 종류 (OUT/SET/RST/FF/PLS/PLF) — OUTPUT 역할에만
 */
public record InstructionRule(String instr, InstructionRole role, boolean negated, Edge edge,
                              String compareOp, String compareSize, String outputType) {

    public static InstructionRule of(String instr, InstructionRole role) {
        return new InstructionRule(instr, role, false, null, null, null, null);
    }
}
