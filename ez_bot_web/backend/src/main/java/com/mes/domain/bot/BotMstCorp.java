package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_mst_corp — 거래처 마스터.
 * 필드명(snake_case)은 ez_bot 원본 그대로다 — 화면 JSON 키와 매퍼 #{} 이름이 이것이다.
 */
@Data
public class BotMstCorp {
    private Long   id;
    private String corp_code;
    private String corp_val_001;
    private String corp_val_002;
    private String corp_val_003;
    private String corp_val_004;
    private String corp_val_005;
    private String corp_val_006;
    private String corp_val_007;
    private String corp_val_008;
    private String corp_val_009;
    private String corp_val_010;
    private String corp_val_011;
    private String corp_val_012;
    private String corp_val_013;
    private String corp_val_014;
    private String corp_val_015;
    private String corp_val_016;
    private String corp_val_017;
    private String corp_val_018;
    private String corp_val_019;
    private String corp_val_020;
    private String corp_val_021;
    private String corp_val_022;
    private String corp_val_023;
    private String use_yn;
    private String created_at;
    /** 등록자/수정자 — 화면이 보내지 않고 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
