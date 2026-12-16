package com.mes.common.config;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import com.mes.common.session.BotAuthInterceptor;

/** EZ BOT 관리 API(/bot/**)에 서버 쪽 권한 검사를 건다 — 규칙은 BotAccessRules. */
@Configuration
public class BotAuthConfig implements WebMvcConfigurer {

    @Autowired
    private BotAuthInterceptor botAuthInterceptor;

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(botAuthInterceptor).addPathPatterns("/bot/**");
    }
}
