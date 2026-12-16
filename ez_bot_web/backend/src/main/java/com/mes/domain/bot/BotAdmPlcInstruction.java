package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_plc_instruction — PLC 명령 사전 한 행(명령 세트별 명령 → 역할).
 * 필드명은 컬럼 그대로(snake_case) — 다른 EZ BOT 도메인과 같은 규칙(매퍼 #{} 이름 = JSON 키).
 */
@Data
public class BotAdmPlcInstruction {
    private Long id;
    private String instr_set;  // 명령 세트 (MELSEC_Q …)
    private String instr;  // 명령 (LD, LDP, AND>, MOV …)
    private String role;  // 역할 — com.mes.service.bot.ladder.InstructionRole 이름
    private String negated_yn;  // b접점 여부 Y/N
    private String edge;  // RISING / FALLING
    private String compare_op;  // = <> > < >= <=
    private String compare_size;  // W(16비트) / D(32비트) / E(실수) / $(문자열) — 비교 역할만
    private String output_type;  // OUT/SET/RST/FF/PLS/PLF
    private String description;
    private Integer sort_order;
    private String use_yn;
    private String created_at;
    private String created_by;  // 등록자 — 컨트롤러가 세션 로그인 ID로 채운다
    private String updated_at;
    private String updated_by;
}
