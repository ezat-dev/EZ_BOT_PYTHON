package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_plc_condition_node — 조건 트리 노드 한 행.
 * 필드명은 컬럼 그대로(snake_case) — 다른 EZ BOT 도메인과 같은 규칙(매퍼 #{} 이름 = JSON 키).
 */
@Data
public class BotAdmPlcConditionNode {
    private Long id;
    private Long output_id;
    private Long parent_node_id;  // NULL이면 루트
    private String node_type;
    private String device;
    private String compare_op;
    private String compare_size;  // W / D / E / $ (COMPARE만)
    private String const_value;
    private String edge;
    private Integer seq;
}
