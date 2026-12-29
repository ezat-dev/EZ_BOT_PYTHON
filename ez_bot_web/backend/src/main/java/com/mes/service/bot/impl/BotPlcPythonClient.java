package com.mes.service.bot.impl;

import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Collection;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/**
 * EZ BOT Python(ez_bot)의 PLC 값 읽기 경로 {@code POST /api/plc/read}를 부르는 클라이언트.
 *
 * <p>
 * PLC 값 읽기의 관문은 Python이다 — 관리 백엔드는 C#·PLC와 직접 통신하지 않고, 로그인·권한을 확인한 뒤
 * Python에 요청만 전달한다 (md/plc-flow-contract.md §8 확정 1·2). 최소 간격·캐시·오류 뒤 복구는 Python이 한다.
 * </p>
 *
 * <p>
 * Python은 헤더 {@code X-EZBOT-Internal-Token}이 자기 .env의 PLC_INTERNAL_TOKEN과 같을 때만 받는다.
 * 같은 값을 이쪽 환경변수 PLC_INTERNAL_TOKEN(run-backend.bat)으로 넣는다 — application.yml 의 ezbot-python 참고.
 * </p>
 *
 * <p>
 * 응답 타임아웃은 20초다. Python은 같은 PLC에 5초에 한 번만 C#을 부르므로, 다른 요청 직후라면
 * 최대 5초를 기다렸다가 합쳐서 읽고, C# 첫 호출은 2초쯤 걸린다 (계약서 2-0b 5번: 호출하는 쪽은 20초 이상).
 * </p>
 */
@Component
public class BotPlcPythonClient {

    private static final Logger log = LoggerFactory.getLogger(BotPlcPythonClient.class);
    private static final String READ_PATH = "/api/plc/read";
    private static final ParameterizedTypeReference<Map<String, Object>> MAP_TYPE = new ParameterizedTypeReference<>() {
    };

    private final RestClient restClient;
    private final RestClient longClient;   // 오래 걸리는 계산(부스팅 테스트 실행, 2026-12-29) — Python 제한 60초 + 여유
    private final String token;

    public BotPlcPythonClient(@Value("${ezbot-python.base-url}") String baseUrl,
                              @Value("${ezbot-python.internal-token:}") String token) {
        // ⚠️ HTTP/1.1 고정 — JDK HttpClient 기본값(HTTP/2)은 http:// 에도 "Upgrade: h2c" 헤더를 붙이는데,
        //    uvicorn이 이 업그레이드 요청을 처리하지 못해 본문이 사라진다 (2026-10-23 확인: Python이 400 "JSON 객체여야 합니다")
        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(3))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofSeconds(20));
        this.restClient = RestClient.builder()
                .baseUrl(baseUrl.replaceAll("/+$", ""))
                .requestFactory(factory)
                .build();
        JdkClientHttpRequestFactory longFactory = new JdkClientHttpRequestFactory(http);
        longFactory.setReadTimeout(Duration.ofSeconds(75));
        this.longClient = RestClient.builder()
                .baseUrl(baseUrl.replaceAll("/+$", ""))
                .requestFactory(longFactory)
                .build();
        this.token = token == null ? "" : token.trim();
        if (this.token.isEmpty()) {
            log.warn("[PLC] ezbot-python.internal-token(환경변수 PLC_INTERNAL_TOKEN)이 비어 있다 — PLC 값 읽기가 모두 실패한다");
        }
    }

    /** Python 응답 — HTTP 상태와 JSON 본문(읽지 못했으면 null) */
    public record Result(int status, Map<String, Object> body) {
    }

    /** Python에 닿지 못했거나(연결 실패·타임아웃) 설정이 빠진 경우. 원인은 로그에만 남기고 화면에는 분류된 문구만 보낸다. */
    public static class UnavailableException extends RuntimeException {
        public UnavailableException(String message, Throwable cause) {
            super(message, cause);
        }
    }

    public Result read(String plcCode, Collection<String> addresses, String loginId) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        Map<String, Object> request = Map.of("plcCode", plcCode, "addresses", List.copyOf(addresses));
        try {
            return restClient.post()
                    .uri(READ_PATH)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header("X-EZBOT-Internal-Token", token)
                    // 헤더에는 ASCII만 안전하다 — 로그인 ID에 한글이 있어도 깨지지 않게 인코딩(영문·숫자 ID는 그대로)
                    .header("X-EZBOT-User", URLEncoder.encode(loginId == null ? "" : loginId, StandardCharsets.UTF_8))
                    .body(request)
                    .exchange((req, res) -> {
                        int status = res.getStatusCode().value();
                        Map<String, Object> body = null;
                        try {
                            body = res.bodyTo(MAP_TYPE);
                        } catch (RuntimeException e) {
                            log.warn("[PLC] Python 응답 본문을 읽지 못함 status={}: {}", status, e.getMessage());
                        }
                        return new Result(status, body);
                    });
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    /**
     * PLC 프로그램 파일(GX Works2 .gxw) → 프로그램별 래더 CSV 글 + 디바이스 코멘트 (Python /api/plc/project/convert).
     * 파일 해석은 Python 한 곳에서 한다. 응답 본문: {ok, cpu, plcInformation, programs:[{name, categoryCode, csv, …}], comments}
     */
    public Result convertProject(byte[] content, String fileName) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        try {
            return restClient.post()
                    .uri(CONVERT_PATH)
                    .contentType(MediaType.APPLICATION_OCTET_STREAM)
                    .header("X-EZBOT-Internal-Token", token)
                    .header("X-EZBOT-File-Name", URLEncoder.encode(fileName == null ? "" : fileName, StandardCharsets.UTF_8))
                    .body(content)
                    .exchange((req, res) -> {
                        int status = res.getStatusCode().value();
                        Map<String, Object> body = null;
                        try {
                            body = res.bodyTo(MAP_TYPE);
                        } catch (RuntimeException e) {
                            log.warn("[PLC] 프로그램 변환 응답 본문을 읽지 못함 status={}: {}", status, e.getMessage());
                        }
                        return new Result(status, body);
                    });
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    private static final String CONVERT_PATH = "/api/plc/project/convert";
    private static final String SIGNAL_MEANING_PATH = "/api/plc/signal-meaning";

    /** 신호 "ON일 때 의미" 목록 — 자동 판정 + 관리자 확정 (Python /api/plc/signal-meaning) */
    public Result signalMeaningList(Long plcId, boolean force) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        try {
            return restClient.get()
                    .uri(uri -> uri.path(SIGNAL_MEANING_PATH).queryParam("plcId", plcId).queryParam("force", force).build())
                    .header("X-EZBOT-Internal-Token", token)
                    .exchange((req, res) -> new Result(res.getStatusCode().value(), readBody(res)));
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    /** 신호 "ON일 때 의미" 관리자 확정 — items [{device, meaning: FAULT|NORMAL|NONE|null}] */
    public Result signalMeaningSave(Long plcId, List<?> items, String loginId) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        Map<String, Object> request = new java.util.HashMap<>();
        request.put("plcId", plcId);
        request.put("items", items);
        try {
            return restClient.post()
                    .uri(SIGNAL_MEANING_PATH)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header("X-EZBOT-Internal-Token", token)
                    .header("X-EZBOT-User", URLEncoder.encode(loginId == null ? "" : loginId, StandardCharsets.UTF_8))
                    .body(request)
                    .exchange((req, res) -> new Result(res.getStatusCode().value(), readBody(res)));
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    /** 내부 경로 GET — query 의 null 값은 빼고 보낸다 (알람 예상 규칙 등 관리 화면 프록시용) */
    public Result getJson(String path, Map<String, ?> query) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        try {
            return restClient.get()
                    .uri(uri -> {
                        uri.path(path);
                        if (query != null) query.forEach((k, v) -> { if (v != null) uri.queryParam(k, v); });
                        return uri.build();
                    })
                    .header("X-EZBOT-Internal-Token", token)
                    .exchange((req, res) -> new Result(res.getStatusCode().value(), readBody(res)));
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    /** 내부 경로 POST(JSON) — 로그인 ID를 X-EZBOT-User 로 함께 보낸다 */
    public Result postJson(String path, Map<String, ?> body, String loginId) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        try {
            return restClient.post()
                    .uri(path)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header("X-EZBOT-Internal-Token", token)
                    .header("X-EZBOT-User", URLEncoder.encode(loginId == null ? "" : loginId, StandardCharsets.UTF_8))
                    .body(body)
                    .exchange((req, res) -> new Result(res.getStatusCode().value(), readBody(res)));
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    /** postJson 과 같고 응답을 75초까지 기다린다(테스트 실행 — Python 쪽 제한 시간 60초) */
    public Result postJsonLong(String path, Map<String, ?> body, String loginId) {
        if (token.isEmpty()) {
            throw new UnavailableException("PLC_INTERNAL_TOKEN 미설정", null);
        }
        try {
            return longClient.post()
                    .uri(path)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header("X-EZBOT-Internal-Token", token)
                    .header("X-EZBOT-User", URLEncoder.encode(loginId == null ? "" : loginId, StandardCharsets.UTF_8))
                    .body(body)
                    .exchange((req, res) -> new Result(res.getStatusCode().value(), readBody(res)));
        } catch (RestClientException e) {
            throw new UnavailableException("Python 호출 실패: " + e.getMessage(), e);
        }
    }

    private static Map<String, Object> readBody(RestClient.RequestHeadersSpec.ConvertibleClientHttpResponse res) {
        try {
            return res.bodyTo(MAP_TYPE);
        } catch (RuntimeException e) {
            log.warn("[PLC] Python 응답 본문을 읽지 못함: {}", e.getMessage());
            return null;
        }
    }
}
