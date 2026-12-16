package com.chatbot.bigdata;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.security.Principal;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * React 가 부르는 챗봇 백엔드 엔드포인트. API 키는 이 서버에만 있고 브라우저로 나가지 않습니다.
 * 챗봇의 기존 로그인/권한(Spring Security 등)을 이 경로(/api/bigdata/**)에도 꼭 적용하세요.
 *
 * <pre>
 *   GET /api/bigdata/hierarchy
 *   GET /api/bigdata/tags?group=1&q=버킷
 *   GET /api/bigdata/plc/3/values?address=X8,D100
 *   GET /api/bigdata/plc/3/history?address=D100&from=-7d&every=10m
 *   GET    /api/bigdata/params?unit=1&kind=CP         설비 파라미터(온도·속도·CP) 현재값/설정값 (kind 생략 = 전체)
 *   GET    /api/bigdata/temp-points?unit=1            위와 같음 (예전 이름, kind 도 받음)
 *   POST   /api/bigdata/temp-points                   추가/변경 (JSON, 아래 TEMP_FIELDS 만 전달)
 *   DELETE /api/bigdata/temp-points/{pointId}
 *   POST   /api/bigdata/params/{pointId}/sv          설정값 쓰기 {"value":850, "dryRun":true|false} (PLC 에 씀!)
 *   GET    /api/bigdata/params/writes?pointId=&unit=&limit=50   설정값 쓰기 이력
 * </pre>
 * 온도 주소 변경(POST / DELETE)은 관리자만 하도록 챗봇의 권한 검사를 꼭 거세요.
 */
@RestController
@RequestMapping("/api/bigdata")
public class BigDataController {

    // 프런트에서 받는 값은 형식을 검사한 뒤에만 수집기로 넘깁니다
    private static final Pattern ADDRESS = Pattern.compile("[A-Za-z0-9.\\\\:_]{1,40}");
    private static final Pattern TIME = Pattern.compile("now|-\\d{1,5}[smhd]|\\d{4}-\\d{2}-\\d{2}(T\\d{2}:\\d{2}(:\\d{2})?)?");
    private static final Pattern EVERY = Pattern.compile("\\d{1,4}[smhd]");
    private static final int MAX_ADDRESSES = 500;

    private final BigDataClient client;

    public BigDataController(BigDataClient client) {
        this.client = client;
    }

    @GetMapping("/hierarchy")
    public JsonNode hierarchy() throws Exception {
        return client.hierarchy();
    }

    @GetMapping("/tags")
    public JsonNode tags(@RequestParam(required = false) Integer group, @RequestParam(required = false) Integer unit,
                         @RequestParam(required = false) Integer equip, @RequestParam(required = false) String q) throws Exception {
        if (q != null && q.length() > 50) throw new IllegalArgumentException("q 는 50자 이하");
        return client.tags(new BigDataClient.Scope(group, unit, equip), q);
    }

    /** 래더 화면 현재값. React 에서 1~2초마다 호출. */
    @GetMapping("/plc/{equipId}/values")
    public JsonNode values(@PathVariable int equipId, @RequestParam String address) throws Exception {
        return client.values(BigDataClient.Scope.equip(equipId), addresses(address, MAX_ADDRESSES));
    }

    @GetMapping("/plc/{equipId}/history")
    public JsonNode history(@PathVariable int equipId, @RequestParam String address,
                            @RequestParam(defaultValue = "-1h") String from, @RequestParam(defaultValue = "now") String to,
                            @RequestParam(required = false) String every) throws Exception {
        if (!TIME.matcher(from).matches() || !TIME.matcher(to).matches()) throw new IllegalArgumentException("from/to 형식: now, -1h, -7d, 2026-11-27T09:00");
        if (every != null && !EVERY.matcher(every).matches()) throw new IllegalArgumentException("every 형식: 10s, 1m, 1h");
        return client.history(equipId, addresses(address, 50), from, to, every);
    }

    // ------------------------------------------------------------------ 온도 포인트

    /** 프런트에서 받아 수집기로 넘기는 항목 (그 밖의 키는 버림). user 는 로그인 사용자로 서버가 채움. */
    private static final Set<String> TEMP_FIELDS = Set.of("pointId", "unitId", "kind", "code", "name", "equipId", "pvAddress", "svAddress",
            "dataType", "scale", "svDataType", "svScale", "unitLabel", "simMin", "simMax", "svMin", "svMax", "sortOrder", "enabled",
            "description");

    /** kind: TEMP(온도) | SPEED(속도) | CP | ETC, 쉼표로 여러 개 (생략 = 전체). */
    @GetMapping({"/params", "/temp-points"})
    public JsonNode params(@RequestParam(required = false) Integer group, @RequestParam(required = false) Integer unit,
                           @RequestParam(required = false) Integer equip, @RequestParam(required = false) String kind,
                           @RequestParam(defaultValue = "true") boolean values) throws Exception {
        return client.params(new BigDataClient.Scope(group, unit, equip), kind == null || kind.isBlank() ? null : kind.trim(), values);
    }

    @PostMapping("/temp-points")
    public JsonNode saveTempPoint(@RequestBody Map<String, Object> body, Principal principal) throws Exception {
        Map<String, Object> f = new LinkedHashMap<>();
        for (Map.Entry<String, Object> e : body.entrySet()) {
            if (!TEMP_FIELDS.contains(e.getKey())) continue;
            Object v = e.getValue();
            if (v != null && !(v instanceof String || v instanceof Number || v instanceof Boolean)) {
                throw new IllegalArgumentException(e.getKey() + ": 문자/숫자/참거짓만");
            }
            if (v instanceof String s && s.length() > 255) throw new IllegalArgumentException(e.getKey() + " 은(는) 255자 이하");
            if ((e.getKey().equals("pvAddress") || e.getKey().equals("svAddress")) && v instanceof String s && !s.isBlank()
                    && !ADDRESS.matcher(s.trim()).matches()) {
                throw new IllegalArgumentException("잘못된 주소: " + s);
            }
            f.put(e.getKey(), v);
        }
        if (principal != null) f.put("user", principal.getName());     // 수집기 updated_by / 감사 로그에 남음
        return client.saveTempPoint(f);
    }

    /**
     * 설정값 쓰기. 반드시 챗봇 관리자(권한 있는 사용자)만 부르게 하고, 화면에서는 dryRun 결과로 확인 창을 띄운 뒤 실제로 쓰세요.
     * 쓴 사람(로그인 사용자)은 수집기 이력(param_write_log)과 감사 로그에 남습니다.
     */
    @PostMapping("/params/{pointId}/sv")
    public JsonNode writeSetpoint(@PathVariable int pointId, @RequestBody Map<String, Object> body, Principal principal) throws Exception {
        if (!(body.get("value") instanceof Number n) || !Double.isFinite(n.doubleValue())) throw new IllegalArgumentException("value: 숫자");
        boolean dry = Boolean.TRUE.equals(body.get("dryRun"));
        return client.writeSetpoint(pointId, n.doubleValue(), principal == null ? null : principal.getName(), dry);
    }

    @GetMapping("/params/writes")
    public JsonNode setpointWrites(@RequestParam(required = false) Integer pointId, @RequestParam(required = false) Integer unit,
                                   @RequestParam(defaultValue = "50") int limit) throws Exception {
        return client.setpointWrites(pointId, unit, Math.max(1, Math.min(500, limit)));
    }

    @DeleteMapping("/temp-points/{pointId}")
    public JsonNode deleteTempPoint(@PathVariable int pointId) throws Exception {
        return client.deleteTempPoint(pointId);
    }

    private static List<String> addresses(String csv, int max) {
        List<String> list = Arrays.stream(csv.split(",")).map(String::trim).filter(s -> !s.isEmpty()).distinct().toList();
        if (list.isEmpty()) throw new IllegalArgumentException("address 가 필요합니다");
        if (list.size() > max) throw new IllegalArgumentException("address 는 최대 " + max + "개");
        for (String a : list) if (!ADDRESS.matcher(a).matches()) throw new IllegalArgumentException("잘못된 주소: " + a);
        return list;
    }

    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<Map<String, String>> badRequest(IllegalArgumentException e) {
        return ResponseEntity.badRequest().body(Map.of("error", e.getMessage()));
    }

    /** 수집기 오류: 400/404 는 그대로, 403(쓰기 권한 없음)은 403, 연결 실패/키 오류는 502 로 (키 문제를 브라우저에 자세히 알리지 않음). */
    @ExceptionHandler(BigDataClient.BigDataException.class)
    public ResponseEntity<Map<String, String>> upstream(BigDataClient.BigDataException e) {
        if (e.status() == 400) return ResponseEntity.badRequest().body(Map.of("error", e.getMessage()));
        if (e.status() == 404) return ResponseEntity.status(HttpStatus.NOT_FOUND).body(Map.of("error", e.getMessage()));
        if (e.status() == 403) return ResponseEntity.status(HttpStatus.FORBIDDEN).body(Map.of("error", e.getMessage()));
        // 설정값 쓰기: 409 수집 중 아님 / 502 PLC 거부 / 503 통신 끊김 / 504 PLC 응답 없음 → 이유를 그대로 화면에
        if (e.status() == 409 || e.status() == 503 || e.status() == 504 || (e.status() == 502 && e.getMessage().contains("PLC"))) {
            return ResponseEntity.status(e.status()).body(Map.of("error", e.getMessage()));
        }
        return ResponseEntity.status(HttpStatus.BAD_GATEWAY).body(Map.of("error", e.status() == 0 ? "수집기에 연결할 수 없습니다" : "수집기 응답 오류 (" + e.status() + ")"));
    }
}
