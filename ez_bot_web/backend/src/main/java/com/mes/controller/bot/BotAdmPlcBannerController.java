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
 * PLC관리 › 배너 알림 설정 (2026-12-02) — 챗봇 위젯 상단 배너에 무엇을 띄울지(알람 발생·알람 예상·문제 예상·경도)와
 * 테스트 배너 보내기. 판정·저장은 Python app/core/banner.py 한 곳에 있고, 여기서는 로그인·권한(sidebar.plc_banner)만 본다.
 */
@RestController
@RequestMapping("/bot/adm/plc/banner")
public class BotAdmPlcBannerController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcBannerController.class);
    private static final String UNIFIED = "sidebar.plc_alarm_plan";   // 2026-12-07 알람 관리 한 화면으로 합침 — 그 권한이면 이 API 도 쓸 수 있다
    private static final String RESOURCE = "sidebar.plc_banner";
    private static final String BASE = "/api/plc/banner";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 사용자별 설비 제한(2026-12-07). 쿼리 facCode 는 BotAuthInterceptor 가, 본문 facCode 는 여기서 본다. */
    @Autowired
    private BotFacilityScope botFacilityScope;

    /** 종류별 설정 → { settings: {ACTIVE|REPEAT|TREND|HARDNESS: {enabled, withinMin, facCodes, options}}, kindLabel, hardnessDefault } */
    @GetMapping("/settings/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> settings(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/settings", Map.of()));
    }

    /** 설비 하나의 지금 배너 (실제 데이터 + 테스트) → { items, summary, errors, plcCount } */
    @GetMapping("/preview/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> preview(@RequestParam String facCode, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/preview", Map.of("facCode", facCode)));
    }

    /** 경도 테이블 고르기 — ez_bot_mes 테이블·컬럼 */
    @GetMapping("/tables/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> tables(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/tables", Map.of()));
    }

    /** 저장 — { kind, enabled, withinMin, facCodes, options } */
    @PostMapping("/settings/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> save(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        // 배너 설정은 모든 설비에 걸린다 — 설비가 정해진 사용자는 못 바꾼다
        if (botFacilityScope.isRestricted(loginId)) return facDenied();
        return relay(() -> plcPythonClient.postJson(BASE + "/settings", req, loginId));
    }

    /** 테스트 배너 보내기 — { facCode, kind, level, label, text, etaMin, minutes } */
    @PostMapping("/test/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> test(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        if (!bodyFacAllowed(loginId, req)) return facDenied();
        return relay(() -> plcPythonClient.postJson(BASE + "/test", req, loginId));
    }

    /** 이 설비의 테스트 배너 모두 내리기 — { facCode } */
    @PostMapping("/test/clear/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> clearTest(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        if (!bodyFacAllowed(loginId, req)) return facDenied();
        return relay(() -> plcPythonClient.postJson(BASE + "/test/clear", req, loginId));
    }

    /* ── 알림(설비알람·기준정보알람·경도값알람) — Python app/core/notice.py (2026-12-02) ── */

    /** 허용 편차를 넣을 항목(현재값/설정값 짝 이름) + 판정 상태 */
    @GetMapping("/notice/items/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> noticeItems(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson("/api/plc/notice/tolerance-items", Map.of()));
    }

    /** 알림 목록 — openOnly=true 면 설비의 발생 중만, 아니면 이력(기간·구분·상태) */
    @GetMapping("/notice/list/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> noticeList(@RequestParam Map<String, String> params, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> q = new HashMap<>(params);
        String loginId = BotLoginSession.getLoginId(session);
        // 설비를 안 고른 이력 조회면 볼 수 있는 설비의 알림만 남긴다(고른 설비는 BotAuthInterceptor 가 확인)
        return relay(() -> {
            BotPlcPythonClient.Result r = plcPythonClient.getJson("/api/plc/notice/list", q);
            if (r.status() == 200) botFacilityScope.filterIn(loginId, r.body(), "items", "facCode");
            return r;
        });
    }

    /** 테스트 알림 — { facCode, category, level, item, content, minutes, plcCode, device } */
    @PostMapping("/notice/test/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> noticeTest(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        if (!bodyFacAllowed(loginId, req)) return facDenied();
        return relay(() -> plcPythonClient.postJson("/api/plc/notice/test", req, loginId));
    }

    /** 지금 판정 한 번 — { facCode? } */
    @PostMapping("/notice/run/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> noticeRun(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        if (!bodyFacAllowed(loginId, req)) return facDenied();
        return relay(() -> plcPythonClient.postJson("/api/plc/notice/run", req, loginId));
    }

    /** 본문 facCode 확인 — 설비가 정해진 사용자는 facCode 가 있어야 하고 자기 설비여야 한다(없으면 전체 설비가 대상이라 막음) */
    private boolean bodyFacAllowed(String loginId, Map<String, Object> req) {
        if (!botFacilityScope.isRestricted(loginId)) return true;
        Object fac = req.get("facCode");
        return fac != null && !String.valueOf(fac).isBlank() && botFacilityScope.allows(loginId, String.valueOf(fac));
    }

    private static <T> ResponseEntity<ApiResponse<T>> facDenied() {
        return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "이 설비를 볼 수 있는 권한이 없습니다."));
    }


    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[PLC] 배너 알림 Python 응답 이상 status={}", r.status());
            String msg = r.body() != null && r.status() == 400 && r.body().get("message") != null
                    ? String.valueOf(r.body().get("message")) : "챗봇 서버 응답이 올바르지 않습니다.";
            return ResponseEntity.status(r.status() == 400 ? HttpStatus.BAD_REQUEST : HttpStatus.BAD_GATEWAY)
                    .body(ApiResponse.error("PYTHON_ERROR", msg));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] 배너 알림 — Python에 닿지 못함: {}", e.getMessage());
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(ApiResponse.error("PYTHON_UNAVAILABLE", "챗봇 서버에 연결하지 못했습니다. 잠시 후 다시 시도하세요."));
        }
    }

    private <T> ResponseEntity<ApiResponse<T>> deny(HttpSession session, String action) {
        String loginId = BotLoginSession.getLoginId(session);
        if (loginId == null || loginId.isBlank()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(ApiResponse.error("UNAUTHORIZED", "로그인이 필요합니다."));
        }
        if (!botAdmPermissionService.hasPermission(loginId, RESOURCE, action)
                && !botAdmPermissionService.hasPermission(loginId, UNIFIED, action)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "배너 알림 설정 화면의 권한이 없습니다."));
        }
        return null;
    }
}
