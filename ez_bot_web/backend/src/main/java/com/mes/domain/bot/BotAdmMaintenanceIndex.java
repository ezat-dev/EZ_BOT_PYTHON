package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_maintenance_index — 보전이력 인덱스 트리 노드(설비 아래 parent_id로 연결되는 항목 + 요약).
 * 필드명(snake_case)은 ez_bot 원본 그대로다.
 */
@Data
public class BotAdmMaintenanceIndex {
    private Long id;
    private String fac_code;
    private Long parent_id;
    private String name;
    private Integer sort_order;
    private String summary;
    private String use_yn;
    /** 등록자/수정자 — 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
