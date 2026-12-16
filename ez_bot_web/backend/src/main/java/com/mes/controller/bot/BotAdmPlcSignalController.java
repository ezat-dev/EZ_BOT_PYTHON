package com.mes.controller.bot;

import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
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
 * PLC관리 › 신호 의미 관리 (2026-11-30) — 신호가 "ON일 때" 이상(FAULT)인지 정상 동작(NORMAL)인지.
 * 판정 규칙(관리자 확정 > 수집기 ALARM 태그 > 코멘트 낱말 > 래더 b접점)은 Python app/core/signal_meaning.py 한 곳에 있고,
 * 여기서는 로그인·권한(sidebar.plc_signal_meaning)을 확인한 뒤 내부 토큰으로 Python을 부른다.
 * 챗봇은 확정값과 "확인 필요"가 아닌 자동 판정만으로 후보에 🔴 이상 / 🟢 동작 중 / ⚪ 꺼짐을 붙인다.
 */
@RestController
@RequestMapping("/bot/adm/plc/signal")
public class BotAdmPlcSignalController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcSignalController.class);
    private static final String RESOURCE = "sidebar.plc_signal_meaning";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** → { summary: {total, admin, alarm_tag, comment, ladder, check, fault, normal, none, unknown},
     *      items: [{device, comment, meaning, source, reason, check, admin, usage}] } */
    @GetMapping("/list/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> list(@RequestParam Long plcId,
                                                                 @RequestParam(defaultValue = "false") boolean force,
                                                                 HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.signalMeaningList(plcId, force));
    }

    /** 관리자 확정 — { plcId, items: [{device, meaning: FAULT|NORMAL|NONE|null(확정 취소)}] } → { saved } */
    @PostMapping("/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> save(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Object plcId = body.get("plcId");
        if (plcId == null || String.valueOf(plcId).isBlank() || !(body.get("items") instanceof List<?> items)) {
            return ResponseEntity.badRequest().body(ApiResponse.error("BAD_REQUEST", "plcId와 items가 필요합니다."));
        }
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.signalMeaningSave(Long.valueOf(String.valueOf(plcId)), items, loginId));
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(java.util.function.Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[PLC] 신호 의미 Python 응답 이상 status={}", r.status());
            String msg = r.body() != null && r.status() == 400 && r.body().get("message") != null
                    ? String.valueOf(r.body().get("message")) : "챗봇 서버 응답이 올바르지 않습니다.";
            return ResponseEntity.status(r.status() == 400 ? HttpStatus.BAD_REQUEST : HttpStatus.BAD_GATEWAY)
                    .body(ApiResponse.error("PYTHON_ERROR", msg));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] 신호 의미 — Python에 닿지 못함: {}", e.getMessage());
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
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "신호 의미 관리 화면의 권한이 없습니다."));
        }
        return null;
    }
}
