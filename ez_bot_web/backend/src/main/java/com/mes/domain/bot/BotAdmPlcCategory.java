package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_plc_category — 래더 분류(CSV 업로드 단위) + 마지막 업로드/파싱 정보.
 * 필드명은 컬럼 그대로(snake_case) — 다른 EZ BOT 도메인과 같은 규칙(매퍼 #{} 이름 = JSON 키).
 */
@Data
public class BotAdmPlcCategory {
    private Long id;
    private Long plc_id;
    private String category_code;  // AUTO, MAIN …
    private String category_name;
    private String file_name;
    private String raw_csv;  // 원본 CSV 문자열 — 목록 조회에서는 읽지 않는다
    private Integer output_count;
    private Integer node_count;
    private Integer incomplete_count;
    private String unknown_summary;  // 미등록 명령 JSON
    private String uploaded_at;
    private String uploaded_by;
    private String parsed_at;
    private Integer sort_order;
    private String use_yn;
    private String created_at;
    private String created_by;  // 등록자 — 컨트롤러가 세션 로그인 ID로 채운다
    private String updated_at;
    private String updated_by;
}
