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
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.impl.BotPlcPythonClient;

import jakarta.servlet.http.HttpSession;

/**
 * PLC관리 › 알람 관리 (2026-12-03) — 설비 알람의 우선순위·알림 횟수, 알람 발생 달력(시뮬레이터 알람 비트를 날짜별 계획대로 켬).
 * 저장·판정·시뮬레이터 구동은 Python app/core/alarm_plan.py 한 곳에 있고, 여기서는 로그인·권한(sidebar.plc_alarm_plan)만 본다.
 */
@RestController
@RequestMapping("/bot/adm/plc/alarmPlan")
public class BotAdmPlcAlarmPlanController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcAlarmPlanController.class);
    private static final String RESOURCE = "sidebar.plc_alarm_plan";
    private static final String BASE = "/api/plc/alarm-plan";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 사용자별 설비 제한(2026-12-07). 쿼리 facCode 는 BotAuthInterceptor 가, 본문 facCode 는 여기서 본다. */
    @Autowired
    private BotFacilityScope botFacilityScope;

    /** 대상 설비 (수집기 PLC가 연결된 사용 설비) → { items: [{fac_code, fac_name, plc_count}] } */
    @GetMapping("/facilities/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> facilities(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> {
            BotPlcPythonClient.Result r = plcPythonClient.getJson(BASE + "/facilities", Map.of());
            if (r.status() == 200) botFacilityScope.filterIn(loginId, r.body(), "items", "fac_code");
            return r;
        });
    }

    /** 설비 알람 목록 + 우선순위 → { items, plcs, errors } */
    @GetMapping("/policy/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> policy(@RequestParam String facCode, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/policy", Map.of("facCode", facCode)));
    }

    /** 우선순위 저장 — { facCode, items: [{plcCode, device, name, priority, notifyCount, useYn}] } */
    @PostMapping("/policy/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> policySave(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/policy", body);
    }

    /** 달력 한 달 — { days: [{date, total, alarms}], maxPerDay } */
    @GetMapping("/month/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> month(@RequestParam String facCode, @RequestParam String month,
                                                                  HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/month", Map.of("facCode", facCode, "month", month)));
    }

    /** 하루 계획 — { items: [{plcCode, device, occurCount, durationMin, note}], total, maxPerDay, defaultDuration } */
    @GetMapping("/day/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> day(@RequestParam String facCode, @RequestParam String date,
                                                                HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/day", Map.of("facCode", facCode, "date", date)));
    }

    /** 하루 계획 저장 — { facCode, date, items } (합계 30 이하) */
    @PostMapping("/day/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> daySave(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/day", body);
    }

    /** 하루 복사 — { facCode, fromDate, toDates: [] } */
    @PostMapping("/copy/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> copy(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/copy", body);
    }

    /** 기간 적용 — { facCode, fromDate, start, end } */
    @PostMapping("/range/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> range(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/range", body);
    }

    /** 달력대로 알람 발생시키기 스위치·기본 지속 분·마지막 구동 상태 */
    @GetMapping("/switch/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> switchGet(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/switch", Map.of()));
    }

    /** 스위치 저장 — { enabled: true|false } (끄면 시뮬레이터 원래대로) */
    @PostMapping("/switch/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> switchSave(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/switch", body);
    }

    /** 기본 지속 분 + 오늘 이후 모든 설비 계획 행 일괄 — { minutes: 0|2 } */
    @PostMapping("/defaultDuration/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> defaultDuration(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/default-duration", body);
    }

    /** 실행 기록 — { items: [{onAt, offAt, plcCode, device, seq, status, message}] } */
    @GetMapping("/runs/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> runs(@RequestParam String facCode, @RequestParam String date,
                                                                 HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/runs", Map.of("facCode", facCode, "date", date)));
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> post(HttpSession session, String path, Map<String, Object> body) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        if (botFacilityScope.isRestricted(loginId)) {
            // 설비가 정해진 사용자: 모든 설비에 걸리는 설정(스위치·기본 지속 분)은 못 바꾸고, 본문 설비는 자기 설비만
            Object fac = req.get("facCode");
            boolean global = "/switch".equals(path) || "/default-duration".equals(path);
            if (global || fac == null || !botFacilityScope.allows(loginId, String.valueOf(fac))) {
                return ResponseEntity.status(HttpStatus.FORBIDDEN)
                        .body(ApiResponse.error("FORBIDDEN", global ? "모든 설비에 걸리는 설정은 메인관리자나 설비 제한이 없는 사용자만 바꿀 수 있습니다."
                                : "이 설비를 볼 수 있는 권한이 없습니다."));
            }
        }
        return relay(() -> plcPythonClient.postJson(BASE + path, req, loginId));

    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[PLC] 알람 관리 Python 응답 이상 status={}", r.status());
            String msg = r.body() != null && r.status() == 400 && r.body().get("message") != null
                    ? String.valueOf(r.body().get("message")) : "챗봇 서버 응답이 올바르지 않습니다.";
            return ResponseEntity.status(r.status() == 400 ? HttpStatus.BAD_REQUEST : HttpStatus.BAD_GATEWAY)
                    .body(ApiResponse.error("PYTHON_ERROR", msg));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] 알람 관리 — Python에 닿지 못함: {}", e.getMessage());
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
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "알람 관리 화면의 권한이 없습니다."));
        }
        return null;
    }
}
