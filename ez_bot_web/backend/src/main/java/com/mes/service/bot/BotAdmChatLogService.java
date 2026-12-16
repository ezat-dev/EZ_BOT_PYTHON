package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import jakarta.servlet.http.HttpServletResponse;

public interface BotAdmChatLogService {

    List<Map<String, Object>> getChatLogList(Map<String, Object> param);

    /** 조회 조건 그대로 엑셀(xlsx)을 만들어 응답에 바로 쓴다. 파일명: 대화이력.xlsx */
    void exportExcel(Map<String, Object> param, HttpServletResponse response) throws Exception;
}
