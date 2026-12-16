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
import com.mes.domain.bot.BotMstFacility;
import com.mes.domain.bot.BotMstFacilityComment;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.BotMstFacilityService;

import jakarta.servlet.http.HttpSession;

/**
 * 설비 관리(bot_mst_facility). URL은 ez_bot 시절 그대로다.
 *
 * <p>
 * 설비 목록은 알람·점검보고서·보전이력 등 여러 화면의 설비 드롭다운이 같이 쓴다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 * 원본의 /delete/Q_D(화면에서 쓰지 않던 삭제)는 옮기지 않았다 — 활성/비활성은 /save/Q_D.
 * </p>
 */
@RestController
@RequestMapping("/bot/mst/facility")
public class BotMstFacilityController {

    @Autowired
    private BotMstFacilityService botMstFacilityService;

    /** 사용자별 설비 제한(2026-12-07) — 목록은 볼 수 있는 설비만, 고치기는 그 설비만 */
    @Autowired
    private BotFacilityScope botFacilityScope;

    private static final String FAC_DENIED = "이 설비를 볼 수 있는 권한이 없습니다.";

    // 설비 목록
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getFacilityList(
            @RequestParam(required = false) String facType,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal,
            HttpSession session) {
        Map<String, Object> param = new HashMap<>();
        param.put("facType", facType);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        String loginId = BotLoginSession.getLoginId(session);
        return ApiResponse.success(botFacilityScope.filter(loginId, botMstFacilityService.getFacilityList(param), "fac_code"));
    }

    // 설비유형 드롭다운
    @GetMapping("/typeList/Q_S")
    public ApiResponse<List<Map<String, Object>>> getFacTypeList(HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        if (!botFacilityScope.isRestricted(loginId)) return ApiResponse.success(botMstFacilityService.getFacTypeList());
        // 설비가 정해진 사용자 — 자기 설비의 유형만
        java.util.Set<Object> types = new java.util.LinkedHashSet<>();
        for (Map<String, Object> f : botFacilityScope.filter(loginId, botMstFacilityService.getFacilityList(new HashMap<>()), "fac_code")) {
            if (f.get("fac_type") != null) types.add(f.get("fac_type"));
        }
        List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (Object t : types) out.add(Map.of("fac_type", t));
        return ApiResponse.success(out);
    }


    // 설비 등록
    @PostMapping("/save/Q_I")
    public ApiResponse<String> saveFacility(@RequestBody BotMstFacility domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        // 설비가 정해진 사용자는 새 설비를 만들 수 없다(만들어도 못 본다)
        if (botFacilityScope.isRestricted(domain.getCreated_by())) throw new IllegalArgumentException(FAC_DENIED);
        botMstFacilityService.saveFacility(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 설비 수정
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateFacility(@RequestBody BotMstFacility domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (!botFacilityScope.allowsFacilityId(domain.getCreated_by(), domain.getId())) throw new IllegalArgumentException(FAC_DENIED);
        botMstFacilityService.updateFacility(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 설비 활성/비활성 토글 (단건 + 일괄 공통)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleFacility(@RequestBody BotMstFacility domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (!botFacilityScope.allowsFacilityId(domain.getCreated_by(), domain.getId())) throw new IllegalArgumentException(FAC_DENIED);
        botMstFacilityService.deleteFacility(domain); // use_yn 변경 처리
        return ApiResponse.success("처리되었습니다.");
    }

    // 코멘트(상세 스펙) 목록
    @GetMapping("/comment/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getCommentList(@RequestParam String facCode) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        return ApiResponse.success(botMstFacilityService.getCommentList(param));
    }

    // 코멘트 등록
    @PostMapping("/comment/save/Q_I")
    public ApiResponse<String> saveComment(@RequestBody BotMstFacilityComment domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (!botFacilityScope.allows(domain.getCreated_by(), domain.getFac_code())) throw new IllegalArgumentException(FAC_DENIED);
        botMstFacilityService.saveComment(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 코멘트 수정
    // ez_bot 원본은 여기서 saveComment(id가 없을 때만 등록)를 불러 수정이 아무 일도 하지 않았다 — updateComment로 바로잡았다.
    @PostMapping("/comment/save/Q_U")
    public ApiResponse<String> updateComment(@RequestBody BotMstFacilityComment domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (!botFacilityScope.allowsFacilityCommentId(domain.getCreated_by(), domain.getId())) throw new IllegalArgumentException(FAC_DENIED);
        botMstFacilityService.updateComment(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 코멘트 삭제(논리삭제)
    @PostMapping("/comment/delete/Q_D")
    public ApiResponse<String> deleteComment(@RequestBody BotMstFacilityComment domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (!botFacilityScope.allowsFacilityCommentId(domain.getCreated_by(), domain.getId())) throw new IllegalArgumentException(FAC_DENIED);

        botMstFacilityService.deleteComment(domain);
        return ApiResponse.success("삭제되었습니다.");
    }
}
