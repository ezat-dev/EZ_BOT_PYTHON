package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_plc — PLC 마스터.
 * 필드명은 컬럼 그대로(snake_case) — 다른 EZ BOT 도메인과 같은 규칙(매퍼 #{} 이름 = JSON 키).
 */
@Data
public class BotAdmPlc {
    private Long id;
    private String plc_code;
    private String plc_name;
    private String instr_set;  // 명령 세트
    private String plc_type;  // CPU 형식
    private String value_source;  // 현재값 출처: PLC_API(C# PLC API) / BIGDATA(수집기 — plc_code = 수집기 PLC 코드)
    private String fac_code;  // 예전 단일 설비 — 호환용으로만 남김(수정 화면은 fac_codes를 쓴다)
    /** 연결 설비 목록(bot_adm_plc_facility) — 등록/수정 때 이 목록으로 통째로 바꾼다. null이면 연결을 건드리지 않는다. */
    private java.util.List<String> fac_codes;  // 연결 설비
    private Integer sort_order;
    private String use_yn;
    private String created_at;
    private String created_by;  // 등록자 — 컨트롤러가 세션 로그인 ID로 채운다
    private String updated_at;
    private String updated_by;
}
