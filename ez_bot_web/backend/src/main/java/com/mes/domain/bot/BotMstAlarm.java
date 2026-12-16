package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_mst_alarm — 설비별 알람코드 ↔ 알람명.
 *
 * <p>
 * 필드명이 snake_case인 것은 ez_bot 원본 그대로다. 매퍼(#{fac_code})와 화면이 주고받는
 * JSON 키(fac_code)가 모두 이 이름이라, camelCase로 바꾸면 양쪽을 같이 고쳐야 한다.
 * </p>
 */
@Data
public class BotMstAlarm {
    private Long   id;
    private String fac_code;
    private String alarm_cd;
    private String alarm_nm;
    private String use_yn;
    private String created_at;
    /** 등록자/수정자 — 화면이 보내지 않고 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
