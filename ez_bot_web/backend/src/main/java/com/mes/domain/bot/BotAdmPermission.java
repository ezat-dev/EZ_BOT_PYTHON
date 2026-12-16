package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_permission — 사용자별 화면(리소스) 권한 한 줄.
 * 필드명(snake_case)은 ez_bot 원본 그대로다(매퍼 #{user_id} 등이 이 이름을 쓴다).
 */
@Data
public class BotAdmPermission {
    private Long   id;
    private Long   user_id;
    private String resource_key;
    private String can_read;
    private String can_create;
    private String can_update;
    private String can_delete;
    private String granted_by;
}
