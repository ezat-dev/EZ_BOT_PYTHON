package com.mes.domain.bot;

import lombok.Data;

/**
 * 공통코드 그룹 (bot_mst_comm_code, 부모)
 * 자식(코드값) 없이 그룹만 단독으로 존재할 수 있다.
 */
@Data
public class BotMstCommCode {
    private Long id;
    private String groupCode;
    private String groupName;
    private String exampleHint;
    private String useYn;
}
