package com.mes.domain.bot;

import lombok.Data;

/** bot_mst_pattern_comment — 설비별 패턴 컬럼(ptrn_val_xxx) 정의. 필드명은 ez_bot 원본 그대로. */
@Data
public class BotMstPatternComment {
    private Long    id;
    private String  fac_code;
    private String  col_name;
    private String  col_comment;
    private String  col_unit;
    private Integer sort_order;
    private String  use_yn;
    /** 등록자/수정자 — 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String  created_by;
}
