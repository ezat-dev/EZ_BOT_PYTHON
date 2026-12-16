package com.mes.common.config;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class CorsConfig implements WebMvcConfigurer {

    /** 내부망(localhost, 192.168.x.x) + 외부 접속 주소(ezat.iptime.org, 공유기 포트포워딩) */
    private static final String[] ALLOWED_ORIGINS = {
            "http://localhost:*", "http://192.168.*.*:*", "http://ezat.iptime.org:*",
    };

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/api/**")
                .allowedOriginPatterns(ALLOWED_ORIGINS)
                .allowedMethods("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS")
                .allowedHeaders("*")
                .allowCredentials(true);
        // EZ BOT 관리화면 — URL을 ez_bot(JSP) 시절 그대로(/bot/...) 유지해서 /api 밑이 아니다.
        registry.addMapping("/bot/**")
                .allowedOriginPatterns(ALLOWED_ORIGINS)
                .allowedMethods("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS")
                .allowedHeaders("*")
                .exposedHeaders("Content-Disposition")
                .allowCredentials(true);
    }
}
