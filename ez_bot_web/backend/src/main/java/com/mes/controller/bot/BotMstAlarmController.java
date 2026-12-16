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
import com.mes.domain.bot.BotMstAlarm;
import com.mes.service.bot.BotMstAlarmService;

import jakarta.servlet.http.HttpSession;

/**
 * 알람 마스터 관리(bot_mst_alarm). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 */
@RestController
@RequestMapping("/bot/mst/alarm")
public class BotMstAlarmController {

    @Autowired
    private BotMstAlarmService botMstAlarmService;

    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getAlarmList(
            @RequestParam(required = false) String facCode,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botMstAlarmService.getAlarmList(param));
    }

    @PostMapping("/save/Q_I")
    public ApiResponse<String> saveAlarm(@RequestBody BotMstAlarm domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstAlarmService.saveAlarm(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateAlarm(@RequestBody BotMstAlarm domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstAlarmService.updateAlarm(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotMstAlarm domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstAlarmService.deleteAlarm(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
