package com.mes.domain.bot;

import lombok.Data;

/**
 * 공통코드 값 (bot_mst_comm_code_comment, 자식)
 * group_code(FK)로 부모(bot_mst_comm_code)와 연결된다.
 */
@Data
public class BotMstCommCodeComment {
    private Long id;
    private String groupCode;
    private String codeValue;
    private String codeName;
    private Integer sortOrder;
    private String useYn;
    private String isFixed;  // 'Y'면 기본 제공 항목 — 이름은 수정 가능, 삭제는 불가
}
