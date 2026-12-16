package com.mes.controller.bot;

import java.util.HashMap;
import java.util.List;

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
import com.mes.service.bot.BotMstUserService;
import com.mes.service.bot.impl.BotPlcPythonClient;

import jakarta.servlet.http.HttpSession;

/**
 * PLC관리 › 온도 주소 관리 (2026-12-03) — EZ BigData 수집기의 설비별 온도 주소 표(temp_point)를 직접 고친다.
 * 수집기 호출·입력 검사는 Python app/core/temp_points.py 한 곳에 있고, 여기서는 로그인·권한(sidebar.plc_temp_point)만 본다.
 * 저장한 사람은 X-EZBOT-User 로 넘겨 수집기 updated_by / 감사 로그에 남는다.
 *
 * 2026-12-07 화면 이름 "설비 파라미터" — 설정값(SV) 쓰기(/sv/Q_U)와 쓰기 이력(/writes/Q_S) 추가.
 *   설정값 쓰기는 PLC 에 쓰므로 메인관리자만(설비 제한 계정 등 그 밖은 403). 시뮬레이터 PLC 만 쓰는 잠금은 Python 이 건다.
 */
@RestController
@RequestMapping("/bot/adm/plc/tempPoint")
public class BotAdmPlcTempPointController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcTempPointController.class);
    private static final String UNIFIED = "sidebar.plc_alarm_plan";   // 2026-12-07 알람 관리 한 화면으로 합침 — 그 권한이면 이 API 도 쓸 수 있다
    private static final String RESOURCE = "sidebar.plc_temp_point";
    private static final String BASE = "/api/plc/temp-points";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 사용자별 설비 제한(2026-12-07). 쿼리 facCode 는 BotAuthInterceptor 가, 본문·주소 id 는 여기서 본다. */
    @Autowired
    private BotFacilityScope botFacilityScope;

    @Autowired
    private BotMstUserService botMstUserService;

    /** 설비(수집기 unit = 챗봇 설비코드) + 온도 주소 + 현재값 → { canEdit, facilities, points } */
    @GetMapping("/list/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> list(@RequestParam(required = false) String facCode,
                                                                 HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> q = new HashMap<>();
        q.put("facCode", facCode == null || facCode.isBlank() ? null : facCode);
        q.put("values", 1);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> {
            BotPlcPythonClient.Result r = plcPythonClient.getJson(BASE, q);
            if (r.status() == 200) {
                botFacilityScope.filterIn(loginId, r.body(), "facilities", "facCode");
                botFacilityScope.filterIn(loginId, r.body(), "points", "facCode");
            }
            return r;
        });
    }

    /** 주소 고르기 — 설비 PLC 의 숫자(비트 아닌) 태그 + 래더 코멘트 → { items, total, truncated } */
    @GetMapping("/tags/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> tags(@RequestParam String facCode,
                                                                 @RequestParam(required = false) String q,
                                                                 @RequestParam(required = false) Integer equipId,
                                                                 HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> query = new HashMap<>();
        query.put("facCode", facCode);
        query.put("q", q == null || q.isBlank() ? null : q);
        query.put("equipId", equipId);
        return relay(() -> plcPythonClient.getJson(BASE + "/tags", query));
    }

    /** 추가(pointId 없음) / 변경(pointId 있음, 보낸 항목만) → { point, tags, note } */
    @PostMapping("/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> save(@RequestBody Map<String, Object> body, HttpSession session) {
        boolean isNew = body.get("pointId") == null || String.valueOf(body.get("pointId")).isBlank();
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, isNew ? "create" : "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");                                  // 사용자는 세션에서만
        String loginId = BotLoginSession.getLoginId(session);
        if (!pointAllowed(loginId, req.get("facCode"), isNew ? null : req.get("pointId"))) return facDenied();
        return relay(() -> plcPythonClient.postJson(BASE, req, loginId));
    }

    /** 삭제 — { pointId }. 수집기 표에서만 지우고 태그는 계속 수집된다. */
    @PostMapping("/delete/Q_D")
    public ResponseEntity<ApiResponse<Map<String, Object>>> delete(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "delete");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>();
        req.put("pointId", body.get("pointId"));
        String loginId = BotLoginSession.getLoginId(session);
        if (!pointAllowed(loginId, null, body.get("pointId"))) return facDenied();
        return relay(() -> plcPythonClient.postJson(BASE + "/delete", req, loginId));
    }

    /**
     * 설정값(SV) 쓰기 — { pointId, value, dryRun }. 메인관리자만.
     * dryRun=true 면 수집기 검사 결과(현재값·주소·원시값·시뮬레이터 여부)만, false 면 Python 이 dryRun 으로 다시 검사한 뒤
     * 시뮬레이터 PLC 일 때만 쓴다 → { result: OK|MISMATCH|FAIL, readBack, before, value, raw, address, note }
     */
    @PostMapping("/sv/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> writeSetpoint(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        String loginId = BotLoginSession.getLoginId(session);
        if (!botMstUserService.isMainAdmin(loginId)) {
            log.warn("[PLC] 설정값 쓰기 거부(메인관리자 아님) loginId={} pointId={}", loginId, body.get("pointId"));
            return ResponseEntity.status(HttpStatus.FORBIDDEN)
                    .body(ApiResponse.error("FORBIDDEN", "설정값 쓰기는 메인관리자만 할 수 있습니다."));
        }
        Map<String, Object> req = new HashMap<>();
        req.put("pointId", body.get("pointId"));
        req.put("value", body.get("value"));
        req.put("dryRun", Boolean.TRUE.equals(body.get("dryRun")) || "true".equals(String.valueOf(body.get("dryRun"))));
        log.info("[PLC] 설정값 쓰기{} loginId={} pointId={} value={}", Boolean.TRUE.equals(req.get("dryRun")) ? " 검사" : "",
                loginId, req.get("pointId"), req.get("value"));
        return relay(() -> plcPythonClient.postJson(BASE + "/sv", req, loginId));
    }

    /** 설정값 쓰기 이력 (최근 것부터) → { count, writes: [{ logId, ts, pointId, facCode, code, name, address, oldValue, newValue, raw, readBack, result, message, user }] } */
    @GetMapping("/writes/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> writes(@RequestParam(required = false) String facCode,
                                                                   @RequestParam(required = false) Integer pointId,
                                                                   @RequestParam(required = false) Integer limit,
                                                                   HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> q = new HashMap<>();
        q.put("facCode", facCode == null || facCode.isBlank() ? null : facCode);
        q.put("pointId", pointId);
        q.put("limit", limit == null ? 100 : Math.max(1, Math.min(500, limit)));
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> {
            BotPlcPythonClient.Result r = plcPythonClient.getJson(BASE + "/writes", q);
            if (r.status() == 200) botFacilityScope.filterIn(loginId, r.body(), "writes", "facCode");
            return r;
        });
    }

    /**
     * 설비가 정해진 사용자: 본문 facCode 가 있으면 그 설비, pointId 가 있으면 그 주소의 설비가 자기 설비여야 한다.
     * 둘 다 없으면(새 주소인데 설비 없음) 막는다. 주소 설비는 수집기 목록에서 찾는다(못 찾으면 막음).
     */
    private boolean pointAllowed(String loginId, Object facCode, Object pointId) {
        if (!botFacilityScope.isRestricted(loginId)) return true;
        boolean checked = false;
        if (facCode != null && !String.valueOf(facCode).isBlank()) {
            if (!botFacilityScope.allows(loginId, String.valueOf(facCode))) return false;
            checked = true;
        }
        if (pointId != null && !String.valueOf(pointId).isBlank()) {
            try {
                Map<String, Object> q = new HashMap<>();
                q.put("values", 0);
                BotPlcPythonClient.Result r = plcPythonClient.getJson(BASE, q);
                Object points = r.body() != null ? r.body().get("points") : null;
                if (r.status() != 200 || !(points instanceof List<?> list)) return false;
                String pid = String.valueOf(pointId);
                for (Object o : list) {
                    if (o instanceof Map<?, ?> p && pid.equals(String.valueOf(p.get("pointId")))) {
                        Object fc = p.get("facCode");
                        return fc != null && botFacilityScope.allows(loginId, String.valueOf(fc));
                    }
                }
                return false;
            } catch (BotPlcPythonClient.UnavailableException e) {
                return false;
            }
        }
        return checked;
    }

    private static <T> ResponseEntity<ApiResponse<T>> facDenied() {
        return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "이 설비를 볼 수 있는 권한이 없습니다."));
    }

    /** Python 응답을 그대로 전달 — 수집기·입력 오류 문구(message)는 화면에 보여 준다 */
    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[PLC] 설비 파라미터 Python 응답 status={}", r.status());
            Object m = r.body() != null ? r.body().get("message") : null;
            String msg = m != null ? String.valueOf(m) : "챗봇 서버 응답이 올바르지 않습니다.";
            if (r.status() == 404 && m == null) {
                msg = "챗봇 서버에 설비 파라미터 경로가 없습니다. 챗봇 서버(8082)를 다시 시작하세요.";
            }
            HttpStatus st = switch (r.status()) {
                case 400 -> HttpStatus.BAD_REQUEST;
                case 403 -> HttpStatus.FORBIDDEN;
                case 404 -> HttpStatus.NOT_FOUND;
                case 409 -> HttpStatus.CONFLICT;
                case 504 -> HttpStatus.GATEWAY_TIMEOUT;
                case 503 -> HttpStatus.SERVICE_UNAVAILABLE;
                default -> HttpStatus.BAD_GATEWAY;
            };
            return ResponseEntity.status(st).body(ApiResponse.error("PYTHON_ERROR", msg));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] 설비 파라미터 — Python에 닿지 못함: {}", e.getMessage());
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
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "설비 파라미터 화면의 권한이 없습니다."));
        }
        return null;
    }
}
