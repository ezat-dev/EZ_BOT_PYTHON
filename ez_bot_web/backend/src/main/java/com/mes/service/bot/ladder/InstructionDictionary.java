package com.mes.service.bot.ladder;

import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * PLC 명령 세트 하나의 명령 사전 (명령 → 처리 규칙). 사전에 없는 명령은 파서가 "미등록"으로 보고한다.
 *
 * <p>운영에서는 bot_adm_plc_instruction(use_yn='Y')으로 만들고, 테스트·초기 데이터는 {@link DefaultInstructions}를 쓴다.</p>
 */
public final class InstructionDictionary {

    private final Map<String, InstructionRule> rules;

    private InstructionDictionary(Map<String, InstructionRule> rules) {
        this.rules = rules;
    }

    public static InstructionDictionary of(Collection<InstructionRule> rules) {
        Map<String, InstructionRule> map = new LinkedHashMap<>();
        for (InstructionRule r : rules) {
            map.put(r.instr().trim(), r);
        }
        return new InstructionDictionary(Map.copyOf(map));
    }

    /** 없으면 null */
    public InstructionRule get(String instr) {
        return rules.get(instr);
    }

    public Collection<InstructionRule> rules() {
        return rules.values();
    }
}
