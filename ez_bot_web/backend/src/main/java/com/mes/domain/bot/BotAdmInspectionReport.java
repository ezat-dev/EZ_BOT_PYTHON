package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_inspection_report — 점검보고서 한 건. 필드명은 ez_bot 원본 그대로(snake_case).
 *
 * <p>
 * 저장 요청(JSON)과 매퍼 #{} 이름이 이것이다. 반대로 목록 조회는 매퍼가 camelCase 별칭
 * (inspectionDate, facCode …)으로 내려 주므로, 화면은 받을 때와 보낼 때 키 모양이 다르다(원본과 같다).
 * </p>
 */
@Data
public class BotAdmInspectionReport {
    private Long   id;
    private String inspection_date;
    private String fac_code;
    private String fac_name;
    private String inspector;
    private String content;
    private String abnormal_yn;
    private String action_taken;
    private String source;
    private String mes_source_id;
    private String use_yn;
    /** 등록자/수정자 — 화면이 보내지 않고 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
