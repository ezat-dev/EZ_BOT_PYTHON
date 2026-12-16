package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_maintenance_history — 설비 보전이력(수리/불량/부적합 등).
 * 필드명(snake_case)은 ez_bot 원본 그대로다 — 화면 JSON 키와 매퍼 #{} 이름이 이것이다.
 */
@Data
public class BotAdmMaintenanceHistory {
    private Long id;
    private String fac_code;
    private String history_type;

    private String mh_val_001;  // 발생일시
    private String mh_val_002;  // 제목
    private String mh_val_003;  // 상세내용
    private String mh_val_004;  // 처리자
    private String mh_val_005;  // 처리일시
    private String mh_val_006;  // 조치내용
    private String mh_val_007;
    private String mh_val_008;
    private String mh_val_009;
    private String mh_val_010;
    private String mh_val_011;
    private String mh_val_012;
    private String mh_val_013;
    private String mh_val_014;
    private String mh_val_015;
    private String mh_val_016;
    private String mh_val_017;
    private String mh_val_018;
    private String mh_val_019;
    private String mh_val_020;

    private String use_yn;
    /** 등록자/수정자 — 컨트롤러가 세션의 로그인 ID로 채운다. */
    private String created_by;
}
