package com.chatbot.bigdata;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.RequestEntity;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * 시험용: 수집기의 "시뮬레이터 값 변경" 화면(/sim/)을 챗봇 서버가 중계합니다.
 * 브라우저는 챗봇 주소(내부 192.168.1.103 이든 외부 ezat.iptime.org:1051 이든)만 보고, 수집기(192.168.1.102)는
 * 챗봇 서버만 접속합니다. 그래서 내부·외부 모두 같은 iframe 이 열리고, 수집기 포트를 인터넷에 열 필요가 없습니다.
 *
 * <pre>
 *   GET /api/bigdata/sim-panel-url?equip=7&amp;addr=D2  →  {"url": "/api/bigdata/sim-panel/#k=...&amp;equip=7&amp;addr=D2"}
 *   GET /api/bigdata/sim-panel-url?unit=1&amp;kind=CP   →  설비 파라미터 화면 (설비 1 의 CP 현재값/설정값)
 *   GET|POST /api/bigdata/sim-panel/**               →  수집기 http://192.168.1.102:8090/sim/** 로 중계
 * </pre>
 * bigdata.sim-panel-key 가 비어 있으면 둘 다 등록되지 않습니다 (운영에서는 비워 두세요).
 * 챗봇 로그인·권한을 /api/bigdata/** 에 걸었다면 이 화면도 같이 보호됩니다 (iframe 은 같은 출처라 로그인 쿠키가 그대로 갑니다).
 * Spring Security 를 쓰면 이 경로에 X-Frame-Options 가 DENY 로 붙지 않게 해 주세요 (sameOrigin 또는 이 경로 제외).
 */
@RestController
@ConditionalOnExpression("!'${bigdata.sim-panel-key:}'.isEmpty()")
public class SimPanelController {

    static final String PREFIX = "/api/bigdata/sim-panel";
    private static final Pattern SAFE_PATH = Pattern.compile("/[A-Za-z0-9_.\\-/]*");
    private static final Pattern SAFE_QUERY = Pattern.compile("[A-Za-z0-9_.,%=&+\\-]*");
    private static final List<String> PASS_RESPONSE = List.of("Content-Type", "Content-Security-Policy", "Cache-Control",
            "X-Content-Type-Options", "Referrer-Policy");

    private final String collectorUrl;
    private final String key;
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();

    public SimPanelController(@Value("${bigdata.base-url}") String baseUrl, @Value("${bigdata.sim-panel-key}") String key) {
        this.collectorUrl = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        this.key = key.trim();
    }

    /** iframe 주소 (챗봇 기준 상대 주소). 키가 들어 있으니 관리자·개발자만 부를 수 있게 하세요. */
    @GetMapping("/api/bigdata/sim-panel-url")
    public Map<String, String> url(@RequestParam(required = false) Integer equip, @RequestParam(required = false) String addr,
                                   @RequestParam(required = false) Integer unit, @RequestParam(required = false) String kind) {
        StringBuilder sb = new StringBuilder(PREFIX).append("/#k=").append(key);
        if (unit != null) sb.append("&view=params&unit=").append(unit);       // 설비 파라미터 화면 (온도·속도·CP)
        if (kind != null && !kind.isBlank()) {
            if (!kind.matches("(?i)TEMP|SPEED|CP|ETC")) throw new IllegalArgumentException("kind: TEMP | SPEED | CP | ETC");
            sb.append("&kind=").append(kind.toUpperCase(java.util.Locale.ROOT));
        }
        if (equip != null) sb.append("&equip=").append(equip);
        if (addr != null && !addr.isBlank()) {
            if (!addr.matches("[A-Za-z0-9.]{1,20}")) throw new IllegalArgumentException("addr 형식 오류");
            sb.append("&addr=").append(addr);
        }
        Map<String, String> m = new LinkedHashMap<>();
        m.put("url", sb.toString());
        return m;
    }

    /** 화면(html/js/css)과 화면의 API 호출을 수집기 /sim/** 로 그대로 넘깁니다. */
    @RequestMapping(value = {PREFIX, PREFIX + "/**"}, method = {RequestMethod.GET, RequestMethod.POST})
    public ResponseEntity<byte[]> proxy(RequestEntity<byte[]> req) throws InterruptedException {
        String path = req.getUrl().getRawPath();
        int i = path.indexOf(PREFIX);
        String rest = path.substring(i + PREFIX.length());
        if (rest.isEmpty()) {                       // 화면의 상대 경로(sim.js, api/...)가 맞으려면 끝에 / 가 필요
            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(path + "/")).build();
        }
        String query = req.getUrl().getRawQuery();
        if (!SAFE_PATH.matcher(rest).matches() || rest.contains("..") || (query != null && !SAFE_QUERY.matcher(query).matches())) {
            return ResponseEntity.notFound().build();
        }
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(collectorUrl + "/sim" + rest + (query == null ? "" : "?" + query)))
                .timeout(Duration.ofSeconds(15));
        String simKey = req.getHeaders().getFirst("X-Sim-Key");
        if (simKey != null) b.header("X-Sim-Key", simKey);
        if (req.getMethod() == HttpMethod.POST) {
            b.header("Content-Type", "application/x-www-form-urlencoded");
            byte[] body = req.getBody() == null ? new byte[0] : req.getBody();
            if (body.length > 16_384) return ResponseEntity.status(HttpStatus.PAYLOAD_TOO_LARGE).build();
            b.POST(HttpRequest.BodyPublishers.ofByteArray(body));
        } else {
            b.GET();
        }
        HttpResponse<byte[]> r;
        try {
            r = http.send(b.build(), HttpResponse.BodyHandlers.ofByteArray());
        } catch (IOException e) {
            return ResponseEntity.status(HttpStatus.BAD_GATEWAY).header("Content-Type", "application/json; charset=utf-8")
                    .body("{\"error\":\"수집기에 연결할 수 없습니다\"}".getBytes(java.nio.charset.StandardCharsets.UTF_8));
        }
        HttpHeaders h = new HttpHeaders();
        for (String name : PASS_RESPONSE) r.headers().firstValue(name).ifPresent(v -> h.set(name, v));
        return new ResponseEntity<>(r.body(), h, HttpStatus.valueOf(r.statusCode()));
    }
}
