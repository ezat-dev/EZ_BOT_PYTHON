package com.mes.service.bot.ladder;

import static com.mes.service.bot.ladder.InstructionRole.*;

import java.util.ArrayList;
import java.util.List;

/**
 * 명령 세트별 기본 명령 사전 — bot_adm_plc_instruction 초기 데이터(docs/sql/bot_adm_plc_ladder.sql의 INSERT)와 같은 내용이다.
 *
 * <p>
 * MELSEC_Q: 미쓰비시 Q 시리즈. 실제 래더 CSV 4개(AUTO/MAIN/ALARM/DATA)에 나온 명령 전부 + 같은 계열(하강 펄스 등).
 * A/R 시리즈는 아직 확인하지 않았다 — 필요해지면 명령 세트를 새로 만들고 화면에서 등록한다.
 * </p>
 */
public final class DefaultInstructions {

    public static final String MELSEC_Q = "MELSEC_Q";

    private static final String[] COMPARE_OPS = {"=", "<>", ">", "<", ">=", "<="};
    /** 비교 명령의 데이터 크기 접두: 없음(16비트), D(32비트), E(실수), $(문자열) */
    private static final String[] COMPARE_SIZES = {"", "D", "E", "$"};

    private static final String[] APPLICATIONS = {
            "MOV", "MOVP", "DMOV", "DMOVP", "EMOV", "EMOVP", "FMOV", "FMOVP", "BMOV", "BMOVP",
            "+", "+P", "-", "-P", "*", "*P", "/", "/P",
            "D+", "D+P", "D-", "D-P", "D*", "D*P", "D/", "D/P",
            "E+", "E+P", "E-", "E-P", "E*", "E*P", "E/", "E/P",
            "INC", "INCP", "DEC", "DECP", "FLT", "FLTP", "INT", "INTP",
            "BIN", "BINP", "BCD", "BCDP", "BSFL", "BSFLP", "BSFR", "BSFRP", "END",
    };

    private DefaultInstructions() {
    }

    public static InstructionDictionary melsecQ() {
        return InstructionDictionary.of(melsecQRules());
    }

    public static List<InstructionRule> melsecQRules() {
        List<InstructionRule> r = new ArrayList<>();
        // 접점: (명령, 역할, b접점, 펄스)
        r.add(contact("LD", LOAD, false, null));
        r.add(contact("LDI", LOAD, true, null));
        r.add(contact("LDP", LOAD, false, Edge.RISING));
        r.add(contact("LDF", LOAD, false, Edge.FALLING));
        r.add(contact("AND", AND, false, null));
        r.add(contact("ANI", AND, true, null));
        r.add(contact("ANDP", AND, false, Edge.RISING));
        r.add(contact("ANDF", AND, false, Edge.FALLING));
        r.add(contact("OR", OR, false, null));
        r.add(contact("ORI", OR, true, null));
        r.add(contact("ORP", OR, false, Edge.RISING));
        r.add(contact("ORF", OR, false, Edge.FALLING));

        // 비교: LD/AND/OR × (없음=16비트 W, D 32비트, E 실수, $ 문자열) × 연산자
        for (String size : COMPARE_SIZES) {
            String compareSize = size.isEmpty() ? "W" : size;
            for (String op : COMPARE_OPS) {
                r.add(new InstructionRule("LD" + size + op, COMPARE_LOAD, false, null, op, compareSize, null));
                r.add(new InstructionRule("AND" + size + op, COMPARE_AND, false, null, op, compareSize, null));
                r.add(new InstructionRule("OR" + size + op, COMPARE_OR, false, null, op, compareSize, null));
            }
        }

        r.add(InstructionRule.of("ANB", BLOCK_AND));
        r.add(InstructionRule.of("ORB", BLOCK_OR));
        r.add(InstructionRule.of("MPS", PUSH));
        r.add(InstructionRule.of("MRD", READ));
        r.add(InstructionRule.of("MPP", POP));

        for (String out : new String[] {"OUT", "SET", "RST", "FF", "PLS", "PLF"}) {
            r.add(new InstructionRule(out, OUTPUT, false, null, null, null, out));
        }

        r.add(InstructionRule.of("INV", INVERT));
        r.add(new InstructionRule("MEP", PULSE, false, Edge.RISING, null, null, null));
        r.add(new InstructionRule("MEF", PULSE, false, Edge.FALLING, null, null, null));
        r.add(InstructionRule.of("MC", MASTER_ON));
        r.add(InstructionRule.of("MCR", MASTER_OFF));

        for (String app : APPLICATIONS) {
            r.add(InstructionRule.of(app, APPLICATION));
        }
        r.add(InstructionRule.of("NOP", IGNORE));
        return r;
    }

    private static InstructionRule contact(String instr, InstructionRole role, boolean negated, Edge edge) {
        return new InstructionRule(instr, role, negated, edge, null, null, null);
    }
}
