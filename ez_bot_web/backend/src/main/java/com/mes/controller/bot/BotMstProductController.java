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
import com.mes.domain.bot.BotMstProduct;
import com.mes.service.bot.BotMstProductService;

import jakarta.servlet.http.HttpSession;

/**
 * 제품 관리(bot_mst_product). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 */
@RestController
@RequestMapping("/bot/mst/product")
public class BotMstProductController {

    @Autowired
    private BotMstProductService botMstProductService;

    // 목록 조회
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getProductList(
            @RequestParam(required = false) String corpCode,
            @RequestParam(required = false) String prodGubn,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("corpCode", corpCode);
        param.put("prodGubn", prodGubn);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botMstProductService.getProductList(param));
    }

    // 거래처 목록 (드롭다운용)
    @GetMapping("/corpList/Q_S")
    public ApiResponse<List<Map<String, Object>>> getCorpList() {
        return ApiResponse.success(botMstProductService.getCorpList());
    }

    // 제품구분 목록 (드롭다운용)
    @GetMapping("/gubn/Q_S")
    public ApiResponse<List<Map<String, Object>>> getGubnList() {
        return ApiResponse.success(botMstProductService.getGubnList());
    }

    // 등록
    @PostMapping("/save/Q_I")
    public ApiResponse<String> saveProduct(@RequestBody BotMstProduct domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstProductService.saveProduct(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 수정
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateProduct(@RequestBody BotMstProduct domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstProductService.updateProduct(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글 (단건 + 일괄 공통)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotMstProduct domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botMstProductService.deleteProduct(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
