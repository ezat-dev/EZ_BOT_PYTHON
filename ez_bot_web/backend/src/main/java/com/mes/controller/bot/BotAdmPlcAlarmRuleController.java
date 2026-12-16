package com.mes.controller.bot;

import java.util.HashMap;
import java.util.Map;
import java.util.function.Supplier;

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
 * PLC관리 › 알람 예상 규칙 (2026-12-02) — 알람 신호 ↔ 감시 값(아날로그) ↔ 한계.
 * 추천(래더 비교 조건 · 이름이 비슷한 값 · 과거 알람 때 값)과 미리보기·저장은 Python app/core/alarm_pairing.py 한 곳에 있고,
 * 여기서는 로그인·권한(sidebar.plc_alarm_rule)을 확인한 뒤 내부 토큰으로 Python을 부른다.
 * 확정(CONFIRMED)된 규칙만 챗봇의 "알람 예상" 배너에 쓰인다 — 한계를 추정해서 쓰지 않는다.
 */
@RestController
@RequestMapping("/bot/adm/plc/alarmRule")
public class BotAdmPlcAlarmRuleController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcAlarmRuleController.class);
    private static final String RESOURCE = "sidebar.plc_alarm_rule";
    private static final String BASE = "/api/plc/alarm-rules";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 이 PLC의 알람 신호(수집 중) + 저장된 규칙 → { items: [{device, comment, label, storeMode, rule}], ruleCount } */
    @GetMapping("/list/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> list(@RequestParam Long plcId, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE, Map.of("plcId", plcId)));
    }

    /** 추천 → { alarm, direction, ladder: [...], similar: [...], analogCount } */
    @GetMapping("/suggest/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> suggest(@RequestParam Long plcId, @RequestParam String device,
                                                                    HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/suggest", Map.of("plcId", plcId, "device", device)));
    }

    /** 미리보기 — { plcId, device, pvTag, rule? } → { series, onsets24h, onsetStats, current, evaluation } (값을 바꾸지 않으므로 조회 권한) */
    @PostMapping("/preview/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> preview(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.postJson(BASE + "/preview", body, BotLoginSession.getLoginId(session)));
    }

    /** 저장 — { plcId, device, rule_type, pv_tag, sp_tag, limit_value, dev_limit, unit, hold_sec, lead_min, status, note } → { id } */
    @PostMapping("/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> save(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE, req, loginId));
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[PLC] 알람 예상 규칙 Python 응답 이상 status={}", r.status());
            String msg = r.body() != null && r.status() == 400 && r.body().get("message") != null
                    ? String.valueOf(r.body().get("message")) : "챗봇 서버 응답이 올바르지 않습니다.";
            return ResponseEntity.status(r.status() == 400 ? HttpStatus.BAD_REQUEST : HttpStatus.BAD_GATEWAY)
                    .body(ApiResponse.error("PYTHON_ERROR", msg));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] 알람 예상 규칙 — Python에 닿지 못함: {}", e.getMessage());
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
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "알람 예상 규칙 화면의 권한이 없습니다."));
        }
        return null;
    }
}
