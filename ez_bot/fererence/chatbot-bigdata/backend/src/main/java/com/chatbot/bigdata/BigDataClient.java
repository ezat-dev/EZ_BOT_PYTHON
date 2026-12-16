package com.chatbot.bigdata;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.StringJoiner;

/**
 * EZ BigData 수집기 읽기 전용 API(/api/v1) 클라이언트. JDK HttpClient + Jackson 만 사용합니다.
 * 스레드 안전 - 애플리케이션에서 하나만 만들어 공유하세요.
 *
 * <pre>
 *   BigDataClient c = new BigDataClient("http://192.168.1.102:8090", System.getenv("BIGDATA_API_KEY"));
 *   JsonNode v = c.values(Scope.equip(3), List.of("X8", "D100"));
 * </pre>
 */
public class BigDataClient {

    /** 조회 범위: 그룹 / 설비(unit) / PLC(equip). 비우면 전체. */
    public record Scope(Integer group, Integer unit, Integer equip) {
        public static Scope all() { return new Scope(null, null, null); }
        public static Scope group(int id) { return new Scope(id, null, null); }
        public static Scope unit(int id) { return new Scope(null, id, null); }
        public static Scope equip(int id) { return new Scope(null, null, id); }

        String query() {
            StringJoiner j = new StringJoiner("&");
            if (group != null) j.add("group=" + group);
            if (unit != null) j.add("unit=" + unit);
            if (equip != null) j.add("equip=" + equip);
            return j.toString();
        }
    }

    /** 수집기 API 오류 (status: 400 파라미터, 401 키, 403 쓰기 권한 없음, 404 없음, 503 키 미설정, 0 연결 실패). */
    public static class BigDataException extends IOException {
        private static final long serialVersionUID = 1L;
        private final int status;

        public BigDataException(int status, String message) {
            super(message);
            this.status = status;
        }

        public int status() { return status; }
    }

    private final HttpClient http;
    private final ObjectMapper om = new ObjectMapper();
    private final String baseUrl;
    private final String apiKey;
    private final Duration timeout;

    public BigDataClient(String baseUrl, String apiKey) {
        this(baseUrl, apiKey, Duration.ofSeconds(10));
    }

    public BigDataClient(String baseUrl, String apiKey, Duration timeout) {
        if (apiKey == null || apiKey.isBlank()) throw new IllegalArgumentException("BigData API key is empty");
        this.baseUrl = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        this.apiKey = apiKey.trim();
        this.timeout = timeout;
        this.http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
    }

    /** 그룹 -> 설비 -> PLC 구조와 PLC 연결 상태. */
    public JsonNode hierarchy() throws IOException, InterruptedException {
        return get("/api/v1/hierarchy");
    }

    /** 수집 중인 태그 목록 (address = 래더 디바이스 번호, name = 코멘트). text 는 이름/주소 부분 검색(null 가능). */
    public JsonNode tags(Scope scope, String text) throws IOException, InterruptedException {
        return get("/api/v1/tags?" + join(scope.query(), text == null || text.isBlank() ? "" : "q=" + enc(text)));
    }

    /** 현재값(수집기 메모리, 보통 1초 이내). addresses 가 비면 범위의 모든 태그. */
    public JsonNode values(Scope scope, Collection<String> addresses) throws IOException, InterruptedException {
        return get("/api/v1/values?" + join(scope.query(), addresses == null || addresses.isEmpty() ? "" : "address=" + enc(String.join(",", addresses))));
    }

    /** 현재값을 주소 -> 값 노드 맵으로 (래더 화면 매칭용). */
    public Map<String, JsonNode> valuesByAddress(int equipId, Collection<String> addresses) throws IOException, InterruptedException {
        Map<String, JsonNode> out = new LinkedHashMap<>();
        for (JsonNode v : values(Scope.equip(equipId), addresses).path("values")) out.put(v.path("address").asText(), v);
        return out;
    }

    /**
     * 과거값(InfluxDB). from/to: "now", "-1h", "-7d", "2026-11-27T09:00"(KST) 등. every: null(원시값) 또는 "10s","1m","1h".
     * PLC 하나, 주소 최대 50개, 결과 최대 100,000점.
     */
    public JsonNode history(int equipId, Collection<String> addresses, String from, String to, String every) throws IOException, InterruptedException {
        StringJoiner j = new StringJoiner("&");
        j.add("equip=" + equipId);
        j.add("address=" + enc(String.join(",", addresses)));
        if (from != null) j.add("from=" + enc(from));
        if (to != null) j.add("to=" + enc(to));
        if (every != null) j.add("every=" + enc(every));
        return get("/api/v1/history?" + j);
    }

    // ------------------------------------------------------------------ 온도 포인트 (설비별 온도 주소 표)

    /**
     * 설비별 온도 포인트 목록 + 현재값(pv / sv). withValues=false 면 값 없이 표만.
     * 각 포인트: pointId, unitId, unitName, code(Q1), name(소입1존), equipId, pvAddress, svAddress, dataType, scale,
     * unitLabel, simMin, simMax, sortOrder, enabled, description, updatedAt, updatedBy,
     * pv / sv: {address, collected, value, quality, ts} (주소가 없으면 null)
     */
    public JsonNode tempPoints(Scope scope, boolean withValues) throws IOException, InterruptedException {
        return params(scope, null, withValues);
    }

    /**
     * 설비 파라미터(온도 / 속도 / CP) 목록 + 현재값(pv) / 설정값(sv). kind: "TEMP", "SPEED", "CP", "ETC" 또는 "TEMP,CP" (null = 전체).
     * 각 항목에 kind(TEMP...) / kindName(온도...) 이 붙고 나머지는 tempPoints 와 같습니다. 예:
     * <pre>
     *   client.params(Scope.unit(1), "CP", true)    // 메시벨트로 1호기 CP 현재값/설정값
     * </pre>
     */
    public JsonNode params(Scope scope, String kind, boolean withValues) throws IOException, InterruptedException {
        if (kind != null && !kind.matches("(?i)(TEMP|SPEED|CP|ETC)(,(TEMP|SPEED|CP|ETC))*")) {
            throw new IllegalArgumentException("kind: TEMP | SPEED | CP | ETC");
        }
        return get("/api/v1/params?" + join(join(scope.query(), kind == null ? "" : "kind=" + kind.toUpperCase(java.util.Locale.ROOT)),
                withValues ? "" : "values=0"));
    }

    /**
     * 온도 포인트 추가(pointId 없음) 또는 변경(pointId 있음, 준 항목만 바뀜). 예:
     * <pre>
     *   client.saveTempPoint(Map.of("pointId", 1, "pvAddress", "D2311", "user", "홍길동"));
     *   client.saveTempPoint(Map.of("unitId", 1, "code", "Q6", "name", "소입6존", "equipId", 3, "pvAddress", "D2400",
     *                               "simMin", 840, "simMax", 860));
     * </pre>
     * 수집하지 않던 주소면 수집기가 태그로 등록해 1~2초 뒤부터 값이 들어옵니다. 키에 쓰기 권한(수집기 api.write.keys)이 필요합니다.
     */
    public JsonNode saveTempPoint(Map<String, ?> fields) throws IOException, InterruptedException {
        return send("POST", "/api/v1/temp-points", om.writeValueAsString(fields));
    }

    /**
     * 설정값(SV) 쓰기 — 시뮬레이터와 실제 PLC 모두 (수집기 plc.setpoint.write 가 sim 이면 시뮬레이터만).
     * value 는 화면 단위 그대로 (예: 850 ℃, 0.85 %C). 파라미터의 svMin~svMax 밖이면 400.
     * dryRun=true 면 검사만 하고 쓰지 않음 → 확인 창에 "현재 845 → 850 (PLC 3 R1171)" 를 보여 줄 때 사용.
     * 응답: ok, address, before, value, raw, readBack(다시 읽은 값), result(OK / MISMATCH), note
     * 오류: 400 범위·입력 / 403 쓰기 꺼짐·권한 / 409 수집 중 아님 / 502 PLC 거부 / 503 통신 끊김 / 504 PLC 응답 없음
     */
    public JsonNode writeSetpoint(int pointId, double value, String user, boolean dryRun) throws IOException, InterruptedException {
        Map<String, Object> b = new java.util.LinkedHashMap<>();
        b.put("pointId", pointId);
        b.put("value", value);
        if (user != null) b.put("user", user);
        if (dryRun) b.put("dryRun", true);
        return send("POST", "/api/v1/params/sv", om.writeValueAsString(b));
    }

    /** 설정값 쓰기 이력 (최근 것부터). pointId / unit 은 null 가능, limit 1~500. */
    public JsonNode setpointWrites(Integer pointId, Integer unit, int limit) throws IOException, InterruptedException {
        StringJoiner j = new StringJoiner("&");
        if (pointId != null) j.add("pointId=" + pointId);
        if (unit != null) j.add("unit=" + unit);
        j.add("limit=" + limit);
        return get("/api/v1/params/writes?" + j);
    }

    /** 온도 포인트 삭제 (태그는 그대로 수집). */
    public JsonNode deleteTempPoint(int pointId) throws IOException, InterruptedException {
        return send("DELETE", "/api/v1/temp-points?pointId=" + pointId, null);
    }

    // ------------------------------------------------------------------

    private JsonNode get(String pathAndQuery) throws IOException, InterruptedException {
        return send("GET", pathAndQuery, null);
    }

    private JsonNode send(String method, String pathAndQuery, String jsonBody) throws IOException, InterruptedException {
        HttpRequest req = HttpRequest.newBuilder(URI.create(baseUrl + pathAndQuery))
                .timeout(timeout)
                .header("Authorization", "Bearer " + apiKey)
                .header("Accept", "application/json")
                .header("Content-Type", "application/json; charset=utf-8")
                .method(method, jsonBody == null ? HttpRequest.BodyPublishers.noBody()
                        : HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();
        HttpResponse<String> r;
        try {
            r = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        } catch (IOException e) {
            throw new BigDataException(0, "수집기 연결 실패 (" + baseUrl + "): " + e.getMessage());
        }
        if (r.statusCode() != 200) {
            String msg = r.body();
            try {
                msg = om.readTree(r.body()).path("error").asText(msg);
            } catch (IOException ignored) {
                // not JSON
            }
            throw new BigDataException(r.statusCode(), "수집기 API " + r.statusCode() + ": " + msg);
        }
        return om.readTree(r.body());
    }

    private static String join(String a, String b) {
        if (a.isEmpty()) return b;
        return b.isEmpty() ? a : a + "&" + b;
    }

    private static String enc(String s) {
        return URLEncoder.encode(s, StandardCharsets.UTF_8);
    }
}
