package com.mes.controller.bot;

import java.util.HashMap;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.BotMstUserService;

import jakarta.servlet.http.HttpSession;

/**
 * EZ BOT 관리 포털 공통.
 *
 * <p>
 * ez_bot(JSP)에서는 BotMainController.index()가 main.jsp에 ezBotUser / isAdmin / isMainAdmin /
 * perms를 모델로 실어 사이드메뉴를 그렸다. 리액트는 화면을 서버가 그리지 않으므로,
 * 같은 값을 이 엔드포인트 하나로 내려 준다. 화면 진입 URL(/bot/mst/user 등)은 이제 리액트 라우트다.
 * </p>
 */
@RestController
public class BotMainController {

    private static final Logger log = LoggerFactory.getLogger(BotMainController.class);

    @Autowired
    private BotMstUserService botMstUserService;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    @Autowired
    private BotFacilityScope botFacilityScope;

    /**
     * 현재 로그인 사용자의 EZ BOT 등급과 메뉴 권한.
     *
     * <p>
     * 세션에 로그인 ID가 없거나 bot_mst_user에 없는 사람은 게스트로 내려간다(에러가 아니다) —
     * ez_bot에서도 그런 사람은 일반사용자로 처리하고 메뉴만 비워 보여 줬다.
     * </p>
     *
     * @return loginId(없으면 "guest"), userName, gradeCode, isAdmin, isMainAdmin, perms(리소스 키 → true)
     */
    @GetMapping("/bot/main/me")
    public ApiResponse<Map<String, Object>> me(HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        Map<String, Object> user = botMstUserService.getUserByLoginId(loginId);

        Map<String, Object> data = new HashMap<>();
        data.put("loginId", loginId != null ? loginId : "guest");
        data.put("registered", user != null);
        data.put("userName", user != null ? user.get("userName") : null);
        data.put("gradeCode", user != null ? String.valueOf(user.get("gradeCode")) : null);
        data.put("isAdmin", botMstUserService.isAdmin(loginId));
        data.put("isMainAdmin", botMstUserService.isMainAdmin(loginId));
        data.put("perms", botAdmPermissionService.getReadPermissionMap(loginId));
        // 사용자별 설비 제한(2026-12-07) — null 이면 전체
        java.util.Set<String> facs = botFacilityScope.allowed(loginId);
        data.put("facCodes", facs == null ? null : new java.util.ArrayList<>(facs));
        data.put("restricted", facs != null);

        return ApiResponse.success(data);
    }

    // ══════════════════════════════════════════════════════
    // ⚠️ 테스트 전용 — ez_bot(JSP) main.jsp의 "테스트 계정 전환" 드롭다운이 쓰던 것을 URL 그대로 옮겼다.
    //    비밀번호 없이 세션의 loginEmp에 ID만 넣는다. 권한은 그 ID로 bot_mst_user를 찾아 판단하므로,
    //    MES 로그인을 붙이면(세션에 같은 loginEmp를 넣으면) 이 두 엔드포인트는 지워도 된다.
    //    누구나 메인관리자로 들어갈 수 있으니 운영 배포 전에 반드시 빼야 한다.
    //    원본은 "/"로 redirect 했지만 리액트가 화면을 다시 그리므로 JSON만 돌려준다.
    // ══════════════════════════════════════════════════════
    @GetMapping("/bot/test/login")
    public ApiResponse<String> testLogin(@RequestParam String id, HttpSession session) {
        session.setAttribute(BotLoginSession.ATTR, Map.of("id", id));
        log.info("[TEST-LOGIN] 세션에 loginEmp 강제 설정: id={}", id);
        return ApiResponse.success(id);
    }

    @GetMapping("/bot/test/logout")
    public ApiResponse<Void> testLogout(HttpSession session) {
        session.removeAttribute(BotLoginSession.ATTR);
        return ApiResponse.success();
    }
}
