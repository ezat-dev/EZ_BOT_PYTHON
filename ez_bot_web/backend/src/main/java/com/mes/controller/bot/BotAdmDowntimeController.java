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
 * 비가동 이력 (2026-12-29 파트 5) — Rule 비가동 감지가 자동으로 남긴 기록을 보고, 사람이 원인·조치·결과를 입력한다.
 *
 * 감지 모델과 같은 중계 방식(검증·저장은 Python app/api/det.py 한 곳). 권한은 모델 관리(sidebar.ai_model)와 따로
 * sidebar.det_downtime — 현장 담당자가 모델 관리 권한 없이 입력할 수 있게. 조회 read, 입력·수정 update.
 * 입력자는 세션 로그인 ID 만 쓴다(본문 user 는 버림).
 */
@RestController
@RequestMapping("/bot/adm/downtime")
public class BotAdmDowntimeController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmDowntimeController.class);
    private static final String RESOURCE = "sidebar.det_downtime";
    private static final String BASE = "/api/det/downtime/";

    /** 화면 이름 → Python 경로 (조회) */
    private static final Map<String, String> GET_PATHS = Map.of(
            "meta", "meta", "list", "list", "detail", "detail", "confirmed", "confirmed");
    /** 화면 이름 → (Python 경로, 권한 동작) (쓰기) */
    private static final Map<String, String[]> POST_PATHS = Map.of(
            "save", new String[] {"save", "update"});
    private static final Set<String> QUERY_KEYS = Set.of("from", "to", "plc", "status", "unentered", "id", "limit");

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

    @PostMapping("/{name}/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> post(@PathVariable String name,
                                                                 @RequestBody(required = false) Map<String, Object> body,
                                                                 HttpSession session) {
        String[] p = POST_PATHS.get(name);
        if (p == null) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND).body(ApiResponse.error("NOT_FOUND", "없는 경로입니다."));
        }
        Map<String, Object> req = body == null ? new HashMap<>() : new HashMap<>(body);
        req.remove("user");                                  // 입력자는 세션에서만
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, p[1]);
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
            log.warn("[DOWNTIME] 비가동 이력 Python 응답 status={}", r.status());
            Object m = r.body() != null ? r.body().get("message") : null;
            String msg = m != null ? String.valueOf(m) : "챗봇 서버 응답이 올바르지 않습니다.";
            if (r.status() == 404 && m == null) {
                msg = "챗봇 서버에 비가동 이력 경로가 없습니다. 챗봇 서버(8082)를 다시 시작하세요.";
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
            log.warn("[DOWNTIME] 비가동 이력 — Python에 닿지 못함: {}", e.getMessage());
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
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "비가동 이력 화면의 권한이 없습니다."));
        }
        return null;
    }
}
