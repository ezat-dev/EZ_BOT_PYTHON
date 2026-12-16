package com.mes.controller.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.domain.bot.BotAdmMaintenanceHistory;
import com.mes.service.bot.BotAdmMaintenanceHistoryService;

import jakarta.servlet.http.HttpSession;

/**
 * 보전이력(bot_adm_maintenance_history). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받는다.
 */
@RestController
@RequestMapping("/bot/adm/maintenanceHistory")
public class BotAdmMaintenanceHistoryController {

    @Autowired
    private BotAdmMaintenanceHistoryService botAdmMaintenanceHistoryService;

    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getHistoryList(
            @RequestParam(required = false) String facCode,
            @RequestParam(required = false) String historyType,
            @RequestParam(required = false) String dateFrom,
            @RequestParam(required = false) String dateTo,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        param.put("historyType", historyType);
        param.put("dateFrom", dateFrom);
        param.put("dateTo", dateTo);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botAdmMaintenanceHistoryService.getHistoryList(param));
    }

    /** 저장 직후 화면이 첨부파일을 이 이력(ref_id)에 바로 올려야 해서, 새로 생성된 id를 돌려준다. */
    @PostMapping("/save/Q_I")
    public ApiResponse<Long> saveHistory(@RequestBody BotAdmMaintenanceHistory domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmMaintenanceHistoryService.saveHistory(domain);
        return ApiResponse.success(domain.getId());
    }

    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateHistory(@RequestBody BotAdmMaintenanceHistory domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmMaintenanceHistoryService.updateHistory(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotAdmMaintenanceHistory domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmMaintenanceHistoryService.deleteHistory(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
