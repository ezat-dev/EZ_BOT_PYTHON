package com.mes.domain.bot;

import lombok.Data;

/**
 * bot_adm_chat_log — 챗봇 대화이력 한 건. 필드명은 ez_bot 원본 그대로(snake_case).
 *
 * <p>
 * 대화이력 화면은 조회 결과를 Map으로 받으므로 지금은 이 클래스를 쓰는 곳이 없다.
 * 원본에 있던 도메인이라 같이 옮겨 둔다.
 * </p>
 */
@Data
public class BotAdmChatLog {
    private Long   id;
    private String session_id;
    private String question;
    private String answer;
    private String source;
    private String created_at;
    private Double faq_score;
}
