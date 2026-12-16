package com.mes.common.session;

import java.io.IOException;
import java.lang.reflect.Type;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.MethodParameter;
import org.springframework.http.HttpInputMessage;
import org.springframework.http.converter.HttpMessageConverter;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;
import org.springframework.web.servlet.mvc.method.annotation.RequestBodyAdviceAdapter;

import com.mes.common.exception.BotScopeDeniedException;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.BotFacilityScope.Scope;

import jakarta.servlet.http.HttpServletRequest;

/**
 * EZ BOT 관리 API 요청 본문(JSON)의 설비·PLC·출처 범위 검사 (2026-12-07).
 * 쿼리·form 파라미터는 {@link BotAuthInterceptor} 가 본다. 규칙은 {@link BotScopeGuard}.
 */
@ControllerAdvice(basePackages = "com.mes.controller.bot")
public class BotScopeBodyAdvice extends RequestBodyAdviceAdapter {

    @Autowired
    private BotFacilityScope botFacilityScope;

    @Autowired
    private BotScopeGuard guard;

    @Override
    public boolean supports(MethodParameter methodParameter, Type targetType,
                            Class<? extends HttpMessageConverter<?>> converterType) {
        return true;
    }

    @Override
    public Object afterBodyRead(Object body, HttpInputMessage inputMessage, MethodParameter parameter, Type targetType,
                                Class<? extends HttpMessageConverter<?>> converterType) {
        if (!(RequestContextHolder.getRequestAttributes() instanceof ServletRequestAttributes sra)) return body;
        HttpServletRequest req = sra.getRequest();
        Scope s = botFacilityScope.scope(BotLoginSession.getLoginId(req.getSession(false)));
        if (s == null) return body;
        String path = req.getRequestURI().substring(req.getContextPath().length());
        boolean write = BotAccessRules.actionOf(req.getMethod(), path) != BotAccessRules.Action.READ;
        String denied = guard.checkBody(body, req, path, write, s);
        if (denied != null) throw new BotScopeDeniedException(denied);
        return body;
    }

    @Override
    public HttpInputMessage beforeBodyRead(HttpInputMessage inputMessage, MethodParameter parameter, Type targetType,
                                           Class<? extends HttpMessageConverter<?>> converterType) throws IOException {
        return inputMessage;
    }
}
