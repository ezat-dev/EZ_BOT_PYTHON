package com.chatbot.bigdata;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.time.Duration;

/**
 * Spring Boot 설정. application.yml (config/application-bigdata.yml 참고):
 * <pre>
 * bigdata:
 *   base-url: http://192.168.1.102:8090
 *   api-key: ${BIGDATA_API_KEY}      # 환경 변수로 주입 (yml/깃에 키를 직접 쓰지 말 것)
 *   timeout-sec: 10
 * </pre>
 */
@Configuration
public class BigDataConfig {

    @Bean
    public BigDataClient bigDataClient(@Value("${bigdata.base-url}") String baseUrl,
                                       @Value("${bigdata.api-key}") String apiKey,
                                       @Value("${bigdata.timeout-sec:10}") long timeoutSec) {
        return new BigDataClient(baseUrl, apiKey, Duration.ofSeconds(timeoutSec));
    }
}
