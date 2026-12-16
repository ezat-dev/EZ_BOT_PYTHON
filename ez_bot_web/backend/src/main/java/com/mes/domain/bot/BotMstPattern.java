package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_mst_pattern — 작업표준패턴. 필드명은 ez_bot 원본 그대로(snake_case) — JSON 키와 매퍼 #{} 이름이다.
 *
 * <p>
 * ptrn_val_001~050 칸의 의미(라벨·단위)는 설비마다 bot_mst_pattern_comment에 정의한다(패턴 관리 화면 오른쪽).
 * ez_bot 원본 도메인은 일부 칸(001~003 일부, 008, 016~029)과 ptrn_note가 빠져 있어 등록 쿼리가
 * #{ptrn_val_008}에서 실패했다 — 테이블의 칸을 전부 둔다.
 * fac_code는 원본이 Long이었지만 DB는 varchar(50)이고 값도 'COMMON', '2420M001' 같은 문자열이라 String으로 바로잡았다.
 * </p>
 */
@Data
public class BotMstPattern {
    private Long   id;
    private String ptrn_code;
    private String prod_code;
    private String fac_code;
    private String ptrn_val_001;
    private String ptrn_val_002;
    private String ptrn_val_003;
    private String ptrn_val_004;
    private String ptrn_val_005;
    private String ptrn_val_006;
    private String ptrn_val_007;
    private String ptrn_val_008;
    private String ptrn_val_009;
    private String ptrn_val_010;
    private String ptrn_val_011;
    private String ptrn_val_012;
    private String ptrn_val_013;
    private String ptrn_val_014;
    private String ptrn_val_015;
    private String ptrn_val_016;
    private String ptrn_val_017;
    private String ptrn_val_018;
    private String ptrn_val_019;
    private String ptrn_val_020;
    private String ptrn_val_021;
    private String ptrn_val_022;
    private String ptrn_val_023;
    private String ptrn_val_024;
    private String ptrn_val_025;
    private String ptrn_val_026;
    private String ptrn_val_027;
    private String ptrn_val_028;
    private String ptrn_val_029;
    private String ptrn_val_030;
    private String ptrn_val_031;
    private String ptrn_val_032;
    private String ptrn_val_033;
    private String ptrn_val_034;
    private String ptrn_val_035;
    private String ptrn_val_036;
    private String ptrn_val_037;
    private String ptrn_val_038;
    private String ptrn_val_039;
    private String ptrn_val_040;
    private String ptrn_val_041;
    private String ptrn_val_042;
    private String ptrn_val_043;
    private String ptrn_val_044;
    private String ptrn_val_045;
    private String ptrn_val_046;
    private String ptrn_val_047;
    private String ptrn_val_048;
    private String ptrn_val_049;
    private String ptrn_val_050;
    /** 특이사항 */
    private String ptrn_note;
    private String use_yn;
    private String created_at;
    /** 등록자/수정자 — 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
