package com.mes.domain.bot;

import java.util.List;

import lombok.Data;

/**
 * bot_mst_user — EZ BOT 사용자.
 *
 * <p>
 * 필드명(user_val_0xx, snake_case)은 ez_bot 원본 그대로다. 매퍼 #{...}와 화면 JSON 키가 이 이름이다.
 * 화면에서 쓰는 칸: 001 사용자번호, 002 이름, 003 부서, 004 직책, 005 비고, 008 등급명, 009 등급코드(0~3),
 * 011 로그인ID, 013 전화번호.
 * </p>
 */
@Data
public class BotMstUser {
    private Long    id;
    private String  user_val_001;
    private String  user_val_002;
    private String  user_val_003;
    private String  user_val_004;
    private String  user_val_005;
    private String  user_val_006;
    private String  user_val_007;
    private String  user_val_008;
    private String  user_val_009;
    private String  user_val_010;
    private String  user_val_011;
    private String  user_val_012;
    private String  user_val_013;
    private String  user_val_014;
    private String  user_val_015;
    private String  user_val_016;
    private String  user_val_017;
    private String  user_val_018;
    private String  user_val_019;
    private Integer sort_order;
    private String  use_yn;
    private String  created_at;
    /** 등록자/수정자 — 화면이 보내지 않고 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String  created_by;
    /**
     * 볼 수 있는 설비(bot_adm_user_facility, 2026-12-07). null = 건드리지 않음, 빈 목록 = 전체.
     * 메인관리자만 보낼 수 있다(컨트롤러가 확인).
     */
    private List<String> fac_codes;

}
