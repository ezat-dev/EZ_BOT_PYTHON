package com.mes.common.session;

import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotAccessRules.Action;
import com.mes.common.session.BotAccessRules.Rule;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.BotMstUserService;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

/**
 * EZ BOT 관리 API(/bot/**) 서버 쪽 권한 검사(2026-10-25, E 보안 정리).
 * 그동안은 화면이 메뉴만 숨기고 API는 누구나 부를 수 있었다. 규칙은 {@link BotAccessRules}.
 *
 * <ol>
 *   <li>로그인 정보 조회·테스트 로그인은 통과</li>
 *   <li>세션에 로그인 ID가 없으면 401</li>
 *   <li>메인관리자(등급 3)는 통과</li>
 *   <li>관리 메뉴 조회 권한이 하나도 없으면 403</li>
 *   <li>URL 규칙의 화면 권한(동작별) 중 하나라도 있으면 통과, 아니면 403. 규칙이 없는 URL은 메인관리자만.</li>
 * </ol>
 */
@Component
public class BotAuthInterceptor implements HandlerInterceptor {

    private static final Logger log = LoggerFactory.getLogger(BotAuthInterceptor.class);

    @Autowired
    private BotMstUserService botMstUserService;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    @Autowired
    private BotFacilityScope botFacilityScope;

    @Autowired
    private BotScopeGuard botScopeGuard;

    @Autowired
    private ObjectMapper objectMapper;

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) throws Exception {
        if ("OPTIONS".equalsIgnoreCase(request.getMethod())) return true; // CORS 사전 요청
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if (BotAccessRules.isPublic(path)) return true;

        String loginId = BotLoginSession.getLoginId(request.getSession(false));
        if (loginId == null || loginId.isBlank()) {
            return reject(response, HttpStatus.UNAUTHORIZED, "UNAUTHORIZED", "로그인이 필요합니다.");
        }
        if (botMstUserService.isMainAdmin(loginId)) return true;

        // 사용자별 설비 제한(2026-12-07) — 쿼리·form 파라미터의 설비·PLC·데이터 출처·행 id 가 범위 밖이면 어느 화면이든 막는다.
        // (JSON 본문은 BotScopeBodyAdvice, 응답 목록은 BotScopeResponseAdvice — 규칙은 BotScopeGuard 한곳)
        BotFacilityScope.Scope scope = botFacilityScope.scope(loginId);
        if (scope != null) {
            boolean write = BotAccessRules.actionOf(request.getMethod(), path) != Action.READ;
            String denied = botScopeGuard.checkParams(request, path, write, scope);
            if (denied != null) return deny(response, loginId, path, denied);
        }


        Map<String, Boolean> readable = botAdmPermissionService.getReadPermissionMap(loginId);
        boolean portalUser = readable.entrySet().stream()
            .anyMatch(e -> Boolean.TRUE.equals(e.getValue()) && BotAccessRules.isAdminMenuKey(e.getKey()));
        if (!portalUser) {
            return deny(response, loginId, path, "관리 화면 사용 권한이 없습니다.");
        }
        if (BotAccessRules.isSelfChecked(path)) return true;

        Rule rule = BotAccessRules.ruleFor(path);
        if (rule == null) {
            return deny(response, loginId, path, "메인관리자만 사용할 수 있는 기능입니다.");
        }
        Action action = BotAccessRules.actionOf(request.getMethod(), path);
        if (action == Action.READ && rule.readOpen()) return true;

        String permAction = BotAccessRules.permAction(action);
        for (String resource : rule.resources()) {
            if (botAdmPermissionService.hasPermission(loginId, resource, permAction)) return true;
        }
        return deny(response, loginId, path, action == Action.READ
            ? "이 화면의 조회 권한이 없습니다."
            : "이 화면의 " + actionLabel(action) + " 권한이 없습니다.");
    }

    private boolean deny(HttpServletResponse response, String loginId, String path, String message) throws Exception {
        log.warn("[BOT-AUTH] 거부 loginId={} path={} — {}", loginId, path, message);
        return reject(response, HttpStatus.FORBIDDEN, "FORBIDDEN", message);
    }

    private boolean reject(HttpServletResponse response, HttpStatus status, String code, String message) throws Exception {
        response.setStatus(status.value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        response.getWriter().write(objectMapper.writeValueAsString(ApiResponse.error(code, message)));
        return false;
    }

    private static String actionLabel(Action a) {
        switch (a) {
            case CREATE: return "등록";
            case DELETE: return "삭제";
            default:     return "수정";
        }
    }
}
