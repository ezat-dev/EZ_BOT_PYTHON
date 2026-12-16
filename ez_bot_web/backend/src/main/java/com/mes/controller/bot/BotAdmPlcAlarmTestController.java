package com.mes.controller.bot;

import java.util.HashMap;
import java.util.LinkedHashMap;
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
import com.mes.service.bot.BotAdmSysService;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.impl.BotPlcPythonClient;

import jakarta.servlet.http.HttpSession;

/**
 * PLC관리 › 알람 관리 › 알람테스트(설비·패턴·경도) · 기타설정(범위 ↔ 온도 주소) (2026-12-07).
 * 판정·시뮬레이터·저장은 Python app/core/alarm_test.py · sim_control.py 에 있고, 여기서는 로그인·권한(sidebar.plc_alarm_plan)과
 * 설비 범위만 본다. 쿼리 facCode 는 BotAuthInterceptor, 본문 facCode·plcCode 는 BotScopeBodyAdvice 가 먼저 보고 여기서 한 번 더 본다.
 *
 * <ul>
 *   <li>패턴알람 — 생산 중 LOT·패턴 기준 범위·짝지은 온도 주소 실시간 값, 시뮬레이터로 PV 값 바꾸기/원래대로</li>
 *   <li>설비알람 — 시뮬레이터 알람 비트 ON/OFF/원래대로 (설비의 수집기 ALARM 태그, 시뮬레이터 PLC 만)</li>
 *   <li>경도알람 — 예시 MES 진행 중 LOT 에 '공정순회' 경도 저장 → bot_prc_spc 최신순 동기화 → 그 설비 지금 판정 (한 번에)</li>
 *   <li>범위 ↔ 온도 주소 — bot_mst_pattern_range.point_code 조회·저장·이름으로 자동 채우기</li>
 * </ul>
 * 시뮬레이터 값만 바꾼다. 실제 PLC 에는 아무것도 쓰지 않는다.
 */
@RestController
@RequestMapping("/bot/adm/plc/alarmTest")
public class BotAdmPlcAlarmTestController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcAlarmTestController.class);
    private static final String RESOURCE = "sidebar.plc_alarm_plan";
    private static final String BASE = "/api/plc/alarm-test";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    @Autowired
    private BotFacilityScope botFacilityScope;

    @Autowired
    private BotAdmSysService botAdmSysService;

    /** 패턴알람 화면 — { prod, items, points, simConfigured, columnReady, errors } */
    @GetMapping("/pattern/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> pattern(@RequestParam String facCode, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read", facCode);
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/pattern", Map.of("facCode", facCode)));
    }

    /** 온도 주소 PV 값 바꾸기 — { facCode, pointCode, action: value|release, target, rate } */
    @PostMapping("/sim/point/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> simPoint(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/sim/point", body);
    }

    /** 패턴알람 기준(하한·상한) 바꾸기 — { facCode, item, lo, hi } → { item, ptrnCode, lo, hi, before, source } (2026-12-08)
     *  생산 중 패턴의 원본 MES 표(매핑) + bot_mst_pattern 을 같이 고친다 — 권한 update, 설비 범위 */
    @PostMapping("/range/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> rangeSave(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/range", body);
    }

    /** 알람 비트 — { facCode, plcCode, device, mode: on|off|release } */
    @PostMapping("/sim/alarm/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> simAlarm(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/sim/alarm", body);
    }

    /** 고른 알람 비트의 시뮬레이터 상태 — { simulator, equipId, override } */
    @GetMapping("/sim/alarm/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> simAlarmState(@RequestParam String facCode, @RequestParam String plcCode,
                                                                         @RequestParam String device, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read", facCode);
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/sim/alarm", Map.of("facCode", facCode, "plcCode", plcCode, "device", device)));
    }

    /** 경도알람 화면 — { schema, running(진행 중 LOT + 기준), work, recent, setting } */
    @GetMapping("/hardness/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> hardness(@RequestParam String facCode, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read", facCode);
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/hardness", Map.of("facCode", facCode)));
    }

    /**
     * 경도 저장 → 동기화 → 판정을 한 번에 — { facCode, woNo, surf1, surf2, surf3, core, ecd, memo }
     * → { save: {inspNo, judge, surfAvg, …}, sync: "N건 동기화 완료" | null, syncError, run: {conditions, actions, errors} | null, runError }
     */
    @PostMapping("/hardness/save/Q_I")
    public ResponseEntity<ApiResponse<Map<String, Object>>> hardnessSave(@RequestBody Map<String, Object> body, HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        Object fac = body.get("facCode");
        String facCode = fac == null ? "" : String.valueOf(fac).trim();
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "create", facCode);
        if (denied != null) return denied;
        if (facCode.isBlank()) return bad("설비를 골라 주세요.");

        Map<String, Object> req = new HashMap<>(body);
        BotPlcPythonClient.Result saved;
        try {
            saved = plcPythonClient.postJson(BASE + "/hardness", req, loginId);
        } catch (BotPlcPythonClient.UnavailableException e) {
            return unavailable(e);
        }
        if (saved.status() != 200 || saved.body() == null) return fail(saved);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("save", saved.body());
        String schema = saved.body().get("schema") == null ? null : String.valueOf(saved.body().get("schema"));
        try {
            int n = botAdmSysService.executeSync("bot_prc_spc", facCode, schema, loginId, "DESC");
            out.put("sync", n + "건 동기화 완료 (최신순)");
        } catch (Exception e) {
            log.warn("[PLC] 알람테스트 경도 동기화 실패 fac={} schema={}: {}", facCode, schema, e.getMessage());
            out.put("syncError", "동기화하지 못했습니다: " + e.getMessage());
        }
        try {
            BotPlcPythonClient.Result run = plcPythonClient.postJson("/api/plc/notice/run", Map.of("facCode", facCode), loginId);
            if (run.status() == 200) out.put("run", run.body());
            else out.put("runError", "판정 응답 오류 (" + run.status() + ")");
        } catch (BotPlcPythonClient.UnavailableException e) {
            out.put("runError", "챗봇 서버에 연결하지 못해 판정하지 못했습니다.");
        }
        return ResponseEntity.ok(ApiResponse.success(out));
    }

    /** 범위 ↔ 온도 주소 — { columnReady, items: [{item, category, pointCode, suggest, reason}], points, errors } */
    @GetMapping("/pairing/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> pairing(@RequestParam String facCode, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read", facCode);
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/pairing", Map.of("facCode", facCode)));
    }

    /** 짝 저장 — { facCode, items: [{item, pointCode}] } → { updated } */
    @PostMapping("/pairing/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> pairingSave(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/pairing", body);
    }

    /** 이름으로 자동 채우기 — { facCode, apply: false(미리 보기)|true, overwrite } → { changes, updated } */
    @PostMapping("/pairing/auto/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> pairingAuto(@RequestBody Map<String, Object> body, HttpSession session) {
        return post(session, "/pairing/auto", body);
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> post(HttpSession session, String path, Map<String, Object> body) {
        Object fac = body.get("facCode");
        String facCode = fac == null ? "" : String.valueOf(fac).trim();
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update", facCode);
        if (denied != null) return denied;
        if (facCode.isBlank()) return bad("설비를 골라 주세요.");
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + path, req, loginId));
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            return fail(r);
        } catch (BotPlcPythonClient.UnavailableException e) {
            return unavailable(e);
        }
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> fail(BotPlcPythonClient.Result r) {
        log.warn("[PLC] 알람테스트 Python 응답 status={}", r.status());
        Object m = r.body() != null ? r.body().get("message") : null;
        String msg = m != null ? String.valueOf(m) : "챗봇 서버 응답이 올바르지 않습니다.";
        if (r.status() == 404 && m == null) {
            msg = "챗봇 서버에 알람테스트 경로가 없습니다. 챗봇 서버(8082)를 다시 시작하세요.";
        }
        HttpStatus st = switch (r.status()) {
            case 400 -> HttpStatus.BAD_REQUEST;
            case 403 -> HttpStatus.FORBIDDEN;
            case 404 -> HttpStatus.NOT_FOUND;
            default -> HttpStatus.BAD_GATEWAY;
        };
        return ResponseEntity.status(st).body(ApiResponse.error("PYTHON_ERROR", msg));
    }

    private static ResponseEntity<ApiResponse<Map<String, Object>>> unavailable(Exception e) {
        log.warn("[PLC] 알람테스트 — Python에 닿지 못함: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .body(ApiResponse.error("PYTHON_UNAVAILABLE", "챗봇 서버에 연결하지 못했습니다. 잠시 후 다시 시도하세요."));
    }

    private static ResponseEntity<ApiResponse<Map<String, Object>>> bad(String msg) {
        return ResponseEntity.badRequest().body(ApiResponse.error("BAD_REQUEST", msg));
    }

    /** 로그인·권한 + 설비 범위(설비가 정해진 사용자는 자기 설비만) */
    private <T> ResponseEntity<ApiResponse<T>> deny(HttpSession session, String action, String facCode) {
        String loginId = BotLoginSession.getLoginId(session);
        if (loginId == null || loginId.isBlank()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(ApiResponse.error("UNAUTHORIZED", "로그인이 필요합니다."));
        }
        if (!botAdmPermissionService.hasPermission(loginId, RESOURCE, action)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "알람 관리 화면의 권한이 없습니다."));
        }
        if (botFacilityScope.isRestricted(loginId)
                && (facCode == null || facCode.isBlank() || !botFacilityScope.allows(loginId, facCode))) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "이 설비를 볼 수 있는 권한이 없습니다."));
        }
        return null;
    }
}
