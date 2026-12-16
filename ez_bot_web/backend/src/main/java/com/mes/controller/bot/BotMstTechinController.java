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
import com.mes.domain.bot.BotMstTechin;
import com.mes.service.bot.BotMstTechinService;

import jakarta.servlet.http.HttpSession;

/**
 * 기술정보(설비기준) 관리(bot_mst_techin). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 */
@RestController
@RequestMapping("/bot/mst/techin")
public class BotMstTechinController {

    @Autowired
    private BotMstTechinService botMstTechinService;

    // 목록 조회
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getTechinList(
            @RequestParam(required = false) String techHt,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("techHt", techHt);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botMstTechinService.getTechinList(param));
    }

    // 열처리종류 목록 (드롭다운용)
    @GetMapping("/htList/Q_S")
    public ApiResponse<List<Map<String, Object>>> getHtList() {
        return ApiResponse.success(botMstTechinService.getHtList());
    }

    // 등록
    @PostMapping("/save/Q_I")
    public ApiResponse<String> saveTechin(@RequestBody BotMstTechin domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstTechinService.saveTechin(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 수정
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateTechin(@RequestBody BotMstTechin domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstTechinService.updateTechin(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글 (단건 + 일괄 공통)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotMstTechin domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstTechinService.deleteTechin(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
