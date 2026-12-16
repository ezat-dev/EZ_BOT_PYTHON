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
import com.mes.domain.bot.BotMstCorp;
import com.mes.service.bot.BotMstCorpService;

import jakarta.servlet.http.HttpSession;

/**
 * 거래처 관리(bot_mst_corp). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 */
@RestController
@RequestMapping("/bot/mst/corp")
public class BotMstCorpController {

    @Autowired
    private BotMstCorpService botMstCorpService;

    // 목록 조회
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getCorpList(
            @RequestParam(required = false) String corpGubn,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("corpGubn", corpGubn);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botMstCorpService.getCorpList(param));
    }

    // 거래처구분 목록 (드롭다운용)
    @GetMapping("/gubn/Q_S")
    public ApiResponse<List<Map<String, Object>>> getGubnList() {
        return ApiResponse.success(botMstCorpService.getGubnList());
    }

    // 등록
    @PostMapping("/save/Q_I")
    public ApiResponse<String> saveCorp(@RequestBody BotMstCorp domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstCorpService.saveCorp(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 수정
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateCorp(@RequestBody BotMstCorp domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstCorpService.updateCorp(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글 (단건 + 일괄 공통)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotMstCorp domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstCorpService.deleteCorp(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
