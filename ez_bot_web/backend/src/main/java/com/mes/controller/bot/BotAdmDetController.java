package com.mes.controller.bot;

import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.impl.BotPlcPythonClient;

import jakarta.servlet.http.HttpSession;

/**
 * 감지 모델 운영 (2026-12-23) — 규칙 / 추세 / 격리 모델 정의, 정상 구간·학습, 판정 결과·알림, 사건.
 * 요청서: ez_bot/fererence/추론모델/claude-code-prompt-detection-model.md
 *
 * 추론모델관리와 같은 중계 방식 — 검증·저장·계산(10분 판정, scikit-learn 학습)은 Python(app/api/det.py) 한 곳,
 * 여기서는 로그인·권한만 본다. 경로는 허용 목록(GET_PATHS / POST_PATHS)에 있는 것만 넘긴다.
 * 권한: sidebar.ai_model — 조회 read, 등록 create, 수정·학습·재계산·의견·사건 update, 삭제 delete.
 */
@RestController
@RequestMapping("/bot/adm/det")
public class BotAdmDetController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmDetController.class);
    private static final String RESOURCE = "sidebar.ai_model";
    private static final String BASE = "/api/det/";

    /** 화면 이름 → Python 경로 (조회) */
    private static final Map<String, String> GET_PATHS = Map.ofEntries(
            Map.entry("meta", "meta"), Map.entry("plcs", "plcs"), Map.entry("tags", "tags"), Map.entry("dbCols", "dbcols"), Map.entry("related", "related"),
            Map.entry("models", "models"), Map.entry("model", "model"),
            Map.entry("scoreDist", "score-dist"), Map.entry("results", "results"), Map.entry("status", "status"),
            Map.entry("alerts", "alerts"), Map.entry("events", "events"), Map.entry("missed", "missed"),
            Map.entry("stats", "stats"), Map.entry("tagValues", "tag-values"),
            Map.entry("patternCols", "pattern-cols"), Map.entry("patternRuns", "pattern-runs"));   // 12-28 파트 3 R3 패턴 규칙(읽기)   // 12-28 파트 3 R1 지금 값·단위(읽기)
    /** 화면 이름 → (Python 경로, 권한 동작) (쓰기) */
    private static final Map<String, String[]> POST_PATHS = Map.ofEntries(
            Map.entry("modelSave", new String[] {"model/save", "save"}),
            Map.entry("modelDelete", new String[] {"model/delete", "delete"}),
            Map.entry("periodSave", new String[] {"period/save", "update"}),
            Map.entry("periodDelete", new String[] {"period/delete", "update"}),
            Map.entry("train", new String[] {"model/train", "update"}),
            Map.entry("opinion", new String[] {"alert/opinion", "update"}),
            Map.entry("eventSave", new String[] {"event/save", "update"}),
            Map.entry("eventUpdate", new String[] {"event/update", "update"}),
            Map.entry("recalc", new String[] {"recalc", "update"}),
            Map.entry("runNow", new String[] {"run-now", "update"}),
            Map.entry("stepSave", new String[] {"step/save", "update"}),          // 2026-12-24 판정 주기(5·10·15·30분)
            Map.entry("trendPreview", new String[] {"trend/preview", "read"}));   // 2026-12-24 저장 없이 지금 판정만 계산(읽기 전용)
    // 2026-12-24 source = 격리 점수 분포 종류(operate 운영 점수 / train 학습 기간 점수)
    private static final Set<String> QUERY_KEYS = Set.of("method", "q", "useYn", "plc", "id", "days", "from", "to",
            "modelId", "level", "state", "judge", "target", "type", "kind", "address", "source", "ptrn");

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    @GetMapping("/{name}/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> get(@PathVariable String name,
                                                                @RequestParam Map<String, String> params,
                                                                HttpSession session) {
        String path = GET_PATHS.get(name);
        if (path == null) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND).body(ApiResponse.error("NOT_FOUND", "없는 경로입니다."));
        }
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> query = new HashMap<>();
        params.forEach((k, v) -> {
            if (QUERY_KEYS.contains(k) && v != null && !v.isBlank()) query.put(k, v.length() > 100 ? v.substring(0, 100) : v);
        });
        return relay(() -> plcPythonClient.getJson(BASE + path, query));
    }

    /** 쓰기 — 이름 끝이 Q_U(등록·수정·학습 등) / Q_D(삭제). 모델 저장은 modelId 가 없으면 create 권한 */
    @PostMapping({"/{name}/Q_U", "/{name}/Q_D"})
    public ResponseEntity<ApiResponse<Map<String, Object>>> post(@PathVariable String name,
                                                                 @RequestBody(required = false) Map<String, Object> body,
                                                                 HttpSession session) {
        String[] p = POST_PATHS.get(name);
        if (p == null) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND).body(ApiResponse.error("NOT_FOUND", "없는 경로입니다."));
        }
        Map<String, Object> req = body == null ? new HashMap<>() : new HashMap<>(body);
        req.remove("user");                                  // 사용자는 세션에서만
        String action = p[1];
        if ("save".equals(action)) {
            Object id = req.get("modelId");
            action = id == null || String.valueOf(id).isBlank() || "0".equals(String.valueOf(id)) ? "create" : "update";
        }
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, action);
        if (denied != null) return denied;
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + p[0], req, loginId));
    }

    /** Python 응답 전달 — 입력 오류는 칸별 문구(fields)를 data 로 함께 보낸다 */
    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[DET] 감지 모델 Python 응답 status={}", r.status());
            Object m = r.body() != null ? r.body().get("message") : null;
            String msg = m != null ? String.valueOf(m) : "챗봇 서버 응답이 올바르지 않습니다.";
            if (r.status() == 404 && m == null) {
                msg = "챗봇 서버에 감지 모델 경로가 없습니다. 챗봇 서버(8082)를 다시 시작하세요.";
            }
            HttpStatus st = switch (r.status()) {
                case 400 -> HttpStatus.BAD_REQUEST;
                case 403 -> HttpStatus.FORBIDDEN;
                case 404 -> HttpStatus.NOT_FOUND;
                case 409 -> HttpStatus.CONFLICT;
                case 503 -> HttpStatus.SERVICE_UNAVAILABLE;
                case 504 -> HttpStatus.GATEWAY_TIMEOUT;
                default -> HttpStatus.BAD_GATEWAY;
            };
            Map<String, Object> extra = null;
            if (r.body() != null && r.body().get("fields") instanceof Map<?, ?> f && !f.isEmpty()) {
                extra = new HashMap<>();
                extra.put("fields", f);
            }
            return ResponseEntity.status(st).body(ApiResponse.error("PYTHON_ERROR", msg, extra));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[DET] 감지 모델 — Python에 닿지 못함: {}", e.getMessage());
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(ApiResponse.error("PYTHON_UNAVAILABLE", "챗봇 서버에 연결하지 못했습니다. 잠시 후 다시 시도하세요."));
        }
    }

    private <T> ResponseEntity<ApiResponse<T>> deny(HttpSession session, String action) {
        String loginId = BotLoginSession.getLoginId(session);
        if (loginId == null || loginId.isBlank()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(ApiResponse.error("UNAUTHORIZED", "로그인이 필요합니다."));
        }
        if (!botAdmPermissionService.hasPermission(loginId, RESOURCE, action)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "추론모델관리 화면의 권한이 없습니다."));
        }
        return null;
    }
}
