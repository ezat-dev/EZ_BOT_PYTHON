package com.mes.domain.bot;

import lombok.Data;

/** bot_mst_facility — 설비 마스터. 필드명은 ez_bot 원본 그대로(snake_case). */
@Data
public class BotMstFacility {
    private Long    id;
    private String  fac_code;
    private String  fac_name;
    private String  fac_type;
    private String  fac_no;
    private Integer sort_order;
    private String  use_yn;
    private String  created_at;
    /** 등록자/수정자 — 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String  created_by;
}
