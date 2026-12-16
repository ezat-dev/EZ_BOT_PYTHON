package com.mes.controller.bot;

import java.util.List;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.domain.bot.BotMstCommCode;
import com.mes.domain.bot.BotMstCommCodeComment;
import com.mes.service.bot.BotMstCommCodeService;

/**
 * 공통코드 관리 (그룹 + 코드값 통합 컨트롤러). URL은 ez_bot 시절 그대로다.
 *  - bot_mst_comm_code         (그룹, 부모) : /bot/mst/commCode/*
 *  - bot_mst_comm_code_comment (코드값, 자식) : /bot/mst/commCode/codes/*
 * modify/delete는 원본처럼 id를 쿼리스트링(?id=)으로 받는다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 */
@RestController
@RequestMapping("/bot/mst/commCode")
public class BotMstCommCodeController {

    @Autowired
    private BotMstCommCodeService botMstCommCodeService;

    // ── 그룹(부모) ──────────────────────────

    @GetMapping("/list")
    public ApiResponse<List<BotMstCommCode>> getGroups() {
        return ApiResponse.success(botMstCommCodeService.getGroups());
    }

    @PostMapping("/add")
    public ApiResponse<String> addGroup(@RequestBody BotMstCommCode dto) {
        botMstCommCodeService.addGroup(dto);
        return ApiResponse.success("그룹이 추가되었습니다.");
    }

    @PostMapping("/modify")
    public ApiResponse<String> modifyGroup(@RequestParam Long id, @RequestBody BotMstCommCode dto) {
        botMstCommCodeService.modifyGroup(id, dto);
        return ApiResponse.success("그룹이 수정되었습니다.");
    }

    @PostMapping("/delete")
    public ApiResponse<String> deleteGroup(@RequestParam Long id) {
        botMstCommCodeService.deleteGroup(id);
        return ApiResponse.success("그룹이 삭제되었습니다.");
    }

    // ── 코드값(자식) ────────────────────────

    @GetMapping("/codes/list")
    public ApiResponse<List<BotMstCommCodeComment>> getCodes(@RequestParam String groupCode) {
        return ApiResponse.success(botMstCommCodeService.getCodes(groupCode));
    }

    @PostMapping("/codes/add")
    public ApiResponse<String> addCode(@RequestBody BotMstCommCodeComment dto) {
        botMstCommCodeService.addCode(dto);
        return ApiResponse.success("코드가 추가되었습니다.");
    }

    @PostMapping("/codes/modify")
    public ApiResponse<String> modifyCode(@RequestParam Long id, @RequestBody BotMstCommCodeComment dto) {
        botMstCommCodeService.modifyCode(id, dto);
        return ApiResponse.success("코드가 수정되었습니다.");
    }

    @PostMapping("/codes/delete")
    public ApiResponse<String> deleteCode(@RequestParam Long id) {
        botMstCommCodeService.deleteCode(id);
        return ApiResponse.success("코드가 삭제되었습니다.");
    }
}
