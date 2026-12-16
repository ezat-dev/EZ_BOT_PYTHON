package com.mes.controller.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.service.bot.BotAdmChatLogService;
import com.mes.service.bot.BotFacilityScope;

import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;

/**
 * 대화이력 관리(bot_adm_chat_log) — ez_bot adm_chatlog.jsp의 API. URL은 원본 그대로다.
 * 예외는 BotExceptionHandler가 받는다.
 */
@RestController
@RequestMapping("/bot/adm/chatlog")
public class BotAdmChatLogController {

    @Autowired
    private BotAdmChatLogService botAdmChatLogService;

    /** 사용자별 설비 제한(2026-12-07) — 설비가 정해진 사용자는 그 설비의 대화만 본다 */
    @Autowired
    private BotFacilityScope botFacilityScope;

    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getChatLogList(
            @RequestParam(required = false) String source,
            @RequestParam(required = false) String searchVal,
            @RequestParam(required = false) String dateFrom,
            @RequestParam(required = false) String dateTo,
            HttpSession session) {
        Map<String, Object> param = buildParam(source, searchVal, dateFrom, dateTo);
        param.put("facCodes", botFacilityScope.allowed(BotLoginSession.getLoginId(session)));
        return ApiResponse.success(botAdmChatLogService.getChatLogList(param));
    }

    /** 엑셀 내려받기 — 지금 조회 조건 그대로. 응답 본문이 xlsx 파일(대화이력.xlsx)이다. */
    @GetMapping("/excel/Q_S")
    public void exportExcel(@RequestParam(required = false) String source,
                            @RequestParam(required = false) String searchVal,
                            @RequestParam(required = false) String dateFrom,
                            @RequestParam(required = false) String dateTo,
                            HttpServletResponse response, HttpSession session) throws Exception {
        Map<String, Object> param = buildParam(source, searchVal, dateFrom, dateTo);
        param.put("facCodes", botFacilityScope.allowed(BotLoginSession.getLoginId(session)));
        botAdmChatLogService.exportExcel(param, response);

    }

    private static Map<String, Object> buildParam(String source, String searchVal, String dateFrom, String dateTo) {
        Map<String, Object> param = new HashMap<>();
        param.put("source",    source);
        param.put("searchVal", searchVal);
        param.put("dateFrom",  dateFrom);
        param.put("dateTo",    dateTo);
        return param;
    }
}
