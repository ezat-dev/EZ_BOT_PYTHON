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
 * 추론모델관리 (2026-12-21) — 격리(Isolation Forest) / 랜덤(Random Forest) / 부스팅(Gradient Boosting) 모델 정의와 테스트 실행.
 * 요청서: ez_bot/fererence/claude-code-prompt-ai-model-admin.md
 *
 * ⚠️ 요청서는 자바 MyBatis 로 CRUD 를 만들라고 했지만, 테스트 실행(scikit-learn)이 Python 에 있어
 *    검증·저장·계산을 Python(app/core/ai_model_store.py, ai_model_engine.py) 한 곳에 두고 여기서는 로그인·권한만 본다
 *    (설비 파라미터 화면과 같은 중계 방식). 저장한 사람은 X-EZBOT-User 로 넘겨 변경 이력에 남는다.
 * 권한: sidebar.ai_model — 조회 read, 등록 create, 수정 update, 삭제 delete, 테스트 실행은 read.
 */
@RestController
@RequestMapping("/bot/adm/ai/model")
public class BotAdmAiModelController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmAiModelController.class);
    private static final String RESOURCE = "sidebar.ai_model";
    private static final String BASE = "/api/ai-models";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 목록 — algo(ISOLATION/RANDOM/BOOSTING), 대상, 사용 여부, 모델명 검색, 페이지 */
    @GetMapping("/list/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> list(@RequestParam(required = false) String algo,
                                                                 @RequestParam(required = false) String target,
                                                                 @RequestParam(required = false) String useYn,
                                                                 @RequestParam(required = false) String q,
                                                                 @RequestParam(required = false) Integer page,
                                                                 @RequestParam(required = false) Integer size,
                                                                 HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> query = new HashMap<>();
        query.put("algo", blank(algo));
        query.put("target", blank(target));
        query.put("useYn", blank(useYn));
        query.put("q", blank(q));
        query.put("page", page);
        query.put("size", size);
        return relay(() -> plcPythonClient.getJson(BASE, query));
    }

    @GetMapping("/defaults/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> defaults(@RequestParam String algo, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/defaults", Map.of("algo", algo)));
    }

    @GetMapping("/features/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> features(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/features", null));
    }

    @GetMapping("/targets/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> targets(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/targets", null));
    }

    @GetMapping("/detail/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> detail(@RequestParam Long id, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/detail", Map.of("id", id)));
    }

    @GetMapping("/versions/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> versions(@RequestParam Long id, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/versions", Map.of("id", id)));
    }

    @GetMapping("/testPeriods/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> testPeriods(@RequestParam String targetId,
            @RequestParam(required = false) String horizonDays, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> query = new HashMap<>();
        query.put("targetId", targetId);
        if (horizonDays != null && !horizonDays.isBlank()) query.put("horizonDays", horizonDays);   // 부스팅: 예측 기간만큼 끝을 당김(12-28)
        return relay(() -> plcPythonClient.getJson(BASE + "/test-periods", query));
    }

    /** 등록(modelId 없음, create 권한) / 수정(update 권한) */
    @PostMapping("/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> save(@RequestBody Map<String, Object> body, HttpSession session) {
        Object id = body.get("modelId");
        boolean isNew = id == null || String.valueOf(id).isBlank() || "0".equals(String.valueOf(id));
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, isNew ? "create" : "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");                                  // 사용자는 세션에서만
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/save", req, loginId));
    }

    @PostMapping("/delete/Q_D")
    public ResponseEntity<ApiResponse<Map<String, Object>>> delete(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "delete");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>();
        req.put("modelId", body.get("modelId"));
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/delete", req, loginId));
    }

    /** 테스트 실행 — 저장하지 않는다(버전·상태 변화 없음) → read 권한 */
    @PostMapping("/test/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> test(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/test", req, loginId));
    }

    /** 부스팅 테스트 실행(2026-12-29, 6단계 B) — 저장 학습과 같은 코드로 학습만 하고 저장하지 않는다 → read 권한 */
    @PostMapping("/testRun/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> testRun(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJsonLong(BASE + "/test-run", req, loginId));
    }

    /** 자동 추천 지표(12-29 후속 F2·F3) — 한 번 학습해 추천만 돌려줌(저장 없음) → read 권한, 75초 */
    @PostMapping("/autoPick/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> autoPick(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJsonLong(BASE + "/auto-pick", req, loginId));
    }

    /** 테스트 실행 이력(12-29 후속 F1) — 대상별 최근 30건 → read 권한 */
    @GetMapping("/testRuns/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> testRuns(@RequestParam String targetId,
                                                                     @RequestParam(required = false) String predKind,
                                                                     HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> query = new HashMap<>();
        query.put("targetId", targetId);
        query.put("predKind", blank(predKind));
        return relay(() -> plcPythonClient.getJson(BASE + "/test-runs", query));
    }

    @GetMapping("/testRunDetail/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> testRunDetail(@RequestParam String id, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/test-run-detail", Map.of("id", id)));
    }

    /** 학습 실행(2026-12-28, 부스팅 통합 요청서 C) — 버전을 저장하므로 update 권한 */
    @PostMapping("/train/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> train(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJsonLong(BASE + "/train", req, loginId));   // 12-29: 학습이 20초를 넘어도 끊기지 않게(75초)
    }

    /** 운영 적용(2026-12-28 후속 3) — 버전 상태를 바꾸므로 update 권한 */
    @PostMapping("/activate/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> activate(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/activate", req, loginId));
    }

    /** 운영 해제 — 운영 버전을 학습됨으로, 열린 알림을 닫는다 → update 권한 */
    @PostMapping("/deactivate/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> deactivate(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/deactivate", req, loginId));
    }

    /** 운영 예측 최근 결과·알림 — 조회만 → read 권한 */
    @GetMapping("/oper/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> oper(@RequestParam Long id, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/oper", Map.of("id", id)));
    }

    /** 값 예측 제품별 모델 현황(12-29 파트 4 5c) — 조회만 → read 권한 */
    @GetMapping("/valueStatus/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> valueStatus(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/value-status", Map.of()));
    }

    /** 저장된 버전으로 최근 시간 다시 예측 — 저장하지 않는다(입력 항목 불일치면 모델 상태만 기록) → read 권한 */
    @PostMapping("/versionPredict/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> versionPredict(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/version-predict", req, loginId));
    }

    // 학습 가능 점검 경로(B-3)
    /** 저장 전 학습 가능 여부 점검(2026-12-28, 부스팅 통합 요청서 B-3) — 읽기만 하고 저장하지 않는다 → read 권한 */
    @PostMapping("/check/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> checkTrainable(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        req.remove("user");
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/check-trainable", req, loginId));
    }

    // ===== 지표 정의 (2026-12-29 후속 F4) — 이름·설명·추천 여부·순서만 고친다. 저장은 update 권한 =====

    @GetMapping("/featureDef/list/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> featureDefList(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/feature-defs", null));
    }

    @PostMapping("/featureDef/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> featureDefSave(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>();
        req.put("items", body.get("items"));
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/feature-defs/save", req, loginId));
    }

    // ===== 알람별 판단 지표 주소 (2026-12-22) — Python app/core/ai_alarm_feature.py. 저장은 update 권한 =====

    @GetMapping("/alarmAddr/plcs/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> alarmAddrPlcs(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/alarm-features/plcs", null));
    }

    @GetMapping("/alarmAddr/alarms/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> alarmAddrAlarms(@RequestParam String plcCode, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/alarm-features/alarms", Map.of("plcCode", plcCode)));
    }

    @GetMapping("/alarmAddr/tags/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> alarmAddrTags(@RequestParam String plcCode,
                                                                          @RequestParam(required = false) String q,
                                                                          @RequestParam(required = false) String kind,
                                                                          HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> query = new HashMap<>();
        query.put("plcCode", plcCode);
        query.put("q", blank(q));
        query.put("kind", blank(kind));
        return relay(() -> plcPythonClient.getJson(BASE + "/alarm-features/tags", query));
    }

    @GetMapping("/alarmAddr/detail/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> alarmAddrDetail(@RequestParam String plcCode,
                                                                            @RequestParam String alarmTag,
                                                                            HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/alarm-features/detail",
                Map.of("plcCode", plcCode, "alarmTag", alarmTag)));
    }

    @PostMapping("/alarmAddr/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> alarmAddrSave(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>();
        req.put("plcCode", body.get("plcCode"));
        req.put("alarmTag", body.get("alarmTag"));
        req.put("items", body.get("items"));
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/alarm-features/save", req, loginId));
    }

    private static String blank(String v) {
        return v == null || v.isBlank() ? null : v;
    }

    /** Python 응답 전달 — 입력 오류는 칸별 문구(fields)를 data 로 함께 보낸다 */
    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[AI] 추론모델 Python 응답 status={}", r.status());
            Object m = r.body() != null ? r.body().get("message") : null;
            String msg = m != null ? String.valueOf(m) : "챗봇 서버 응답이 올바르지 않습니다.";
            if (r.status() == 404 && m == null) {
                msg = "챗봇 서버에 추론모델 경로가 없습니다. 챗봇 서버(8082)를 다시 시작하세요.";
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
            log.warn("[AI] 추론모델 — Python에 닿지 못함: {}", e.getMessage());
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
