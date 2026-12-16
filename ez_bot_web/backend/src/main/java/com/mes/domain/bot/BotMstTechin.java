package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_mst_techin — 기술정보(설비기준) 마스터.
 * 필드명(snake_case)은 ez_bot 원본 그대로다 — 화면 JSON 키와 매퍼 #{} 이름이 이것이다.
 */
@Data
public class BotMstTechin {
    private Long   id;
    private String tech_no;
    private String techin_val_001;
    private String techin_val_002;
    private String techin_val_003;
    private String use_yn;
    private String created_at;
    /** 등록자/수정자 — 화면이 보내지 않고 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
