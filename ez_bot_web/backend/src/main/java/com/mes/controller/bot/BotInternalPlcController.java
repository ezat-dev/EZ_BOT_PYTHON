package com.mes.controller.bot;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.service.bot.BotAdmPlcProjectService;

/**
 * 내부 호출 전용 (2026-12-14) — Python 수집기 동기화(plc_files_sync)가 수집기 보관소의 래더를 받아 이리로 넘긴다.
 * /bot/** 밖이라 로그인 세션 대신 헤더 X-EZBOT-Internal-Token(= PLC_INTERNAL_TOKEN)으로만 받는다. 토큰이 비면 모두 거부.
 */
@RestController
@RequestMapping("/internal/plc")
public class BotInternalPlcController {

    private static final Logger log = LoggerFactory.getLogger(BotInternalPlcController.class);

    @Autowired
    private BotAdmPlcProjectService projectService;

    @Value("${ezbot-python.internal-token:}")
    private String internalToken;

    /** body: {"plcId": 12, "user": "...", "files": [{"name": "MAIN.gxw", "data": "<base64>"}]} */
    @SuppressWarnings("unchecked")
    @PostMapping("/project/replace")
    public ResponseEntity<ApiResponse<Map<String, Object>>> replace(
            @RequestHeader(value = "X-EZBOT-Internal-Token", required = false) String token,
            @RequestBody Map<String, Object> body) {
        if (!tokenOk(token)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "내부 호출만 받습니다."));
        }
        try {
            Long plcId = body.get("plcId") instanceof Number n ? n.longValue() : null;
            if (plcId == null) throw new IllegalArgumentException("plcId가 필요합니다.");
            List<Map<String, Object>> files = new ArrayList<>();
            for (Object o : (List<Object>) body.getOrDefault("files", List.of())) {
                Map<String, Object> f = (Map<String, Object>) o;
                Map<String, Object> one = new HashMap<>();
                one.put("name", String.valueOf(f.get("name")));
                one.put("data", Base64.getDecoder().decode(String.valueOf(f.get("data"))));
                files.add(one);
            }
            String user = body.get("user") == null ? "collector-sync" : String.valueOf(body.get("user"));
            return ResponseEntity.ok(ApiResponse.success(projectService.replaceFromCollector(plcId, files, user)));
        } catch (IllegalArgumentException e) {
            return ResponseEntity.badRequest().body(ApiResponse.error("BAD_REQUEST", e.getMessage()));
        } catch (Exception e) {
            log.warn("[PLC] 수집기 래더 교체 실패", e);
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR).body(ApiResponse.error("ERROR", e.getMessage()));
        }
    }

    private boolean tokenOk(String token) {
        String want = internalToken == null ? "" : internalToken.trim();
        if (want.isEmpty() || token == null) return false;
        return MessageDigest.isEqual(want.getBytes(StandardCharsets.UTF_8), token.trim().getBytes(StandardCharsets.UTF_8));
    }
}
