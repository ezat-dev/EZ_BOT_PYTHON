package com.mes.common.session;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.MethodParameter;
import org.springframework.http.MediaType;
import org.springframework.http.converter.HttpMessageConverter;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.http.server.ServletServerHttpRequest;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.servlet.mvc.method.annotation.ResponseBodyAdvice;

import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.BotFacilityScope.Scope;

import jakarta.servlet.http.HttpServletRequest;

/**
 * EZ BOT 관리 API 응답에서 범위 밖 설비·PLC·출처 행을 뺀다 (2026-12-07) — 설비가 정해진 사용자만.
 * 목록 화면마다 따로 고치지 않고 여기 한곳에서 거른다. 규칙은 {@link BotScopeGuard}.
 */
@ControllerAdvice(basePackages = "com.mes.controller.bot")
public class BotScopeResponseAdvice implements ResponseBodyAdvice<Object> {

    @Autowired
    private BotFacilityScope botFacilityScope;

    @Autowired
    private BotScopeGuard guard;

    @Override
    public boolean supports(MethodParameter returnType, Class<? extends HttpMessageConverter<?>> converterType) {
        return true;
    }

    @Override
    public Object beforeBodyWrite(Object body, MethodParameter returnType, MediaType selectedContentType,
                                  Class<? extends HttpMessageConverter<?>> selectedConverterType,
                                  ServerHttpRequest request, ServerHttpResponse response) {
        if (body == null || !(request instanceof ServletServerHttpRequest sr)) return body;
        HttpServletRequest req = sr.getServletRequest();
        String path = req.getRequestURI().substring(req.getContextPath().length());
        if (!guard.filtersResponse(path)) return body;
        Scope s = botFacilityScope.scope(BotLoginSession.getLoginId(req.getSession(false)));
        if (s == null) return body;
        return guard.filterResponse(body, path, s);
    }
}
