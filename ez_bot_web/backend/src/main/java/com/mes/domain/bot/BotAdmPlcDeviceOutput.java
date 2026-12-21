package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_plc_device_output — 래더 출력 한 행.
 * 필드명은 컬럼 그대로(snake_case) — 다른 EZ BOT 도메인과 같은 규칙(매퍼 #{} 이름 = JSON 키).
 */
@Data
public class BotAdmPlcDeviceOutput {
    private Long id;
    private Long plc_id;
    private String device;
    private String control_type;  // OUT/SET/RST/FF/PLS/PLF
    private Long category_id;
    private String section;  // 줄 설명
    private Integer start_step_no;
    private Integer end_step_no;
    private String incomplete_yn;  // Y/N
}
