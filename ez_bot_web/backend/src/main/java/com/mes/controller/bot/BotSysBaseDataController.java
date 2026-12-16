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
 * 시스템관리 › 기준데이터관리 (2026-12-03) — 101 서버 예시 MES 스키마(ez_bot_batch / ez_bot_mesh / ez_bot_cm)
 * 표를 직접 조회·추가·수정·삭제한다. 스키마 허용 목록·이름 검사·SQL 은 Python app/core/base_data.py 한 곳에 있고,
 * 여기서는 로그인·권한(sidebar.sys_base_data: read/create/update/delete)만 본다.
 */
@RestController
@RequestMapping("/bot/adm/sys/baseData")
public class BotSysBaseDataController {

    private static final Logger log = LoggerFactory.getLogger(BotSysBaseDataController.class);
    private static final String RESOURCE = "sidebar.sys_base_data";
    private static final String BASE = "/api/base-data";

    @Autowired
    private BotPlcPythonClient plcPythonClient;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    /** 스키마 목록 → { schemas: [{schema, label}] } */
    @GetMapping("/schemas/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> schemas(HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/schemas", Map.of()));
    }

    /** 표 목록 → { tables: [{name, type, comment, rows, readOnly}] } */
    @GetMapping("/tables/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> tables(@RequestParam String schema, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/tables", Map.of("schema", schema)));
    }

    /** 컬럼 정보 → { type, readOnly, pk: [..], columns: [...] } */
    @GetMapping("/columns/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> columns(@RequestParam String schema, @RequestParam String table,
                                                                    HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return relay(() -> plcPythonClient.getJson(BASE + "/columns", Map.of("schema", schema, "table", table)));
    }

    /** 행 조회 — schema, table, page, size(≤500), q, sort, dir → { total, page, size, rows } */
    @GetMapping("/rows/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> rows(@RequestParam Map<String, String> params, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> q = new HashMap<>();
        for (String k : new String[] {"schema", "table", "page", "size", "q", "sort", "dir"}) {
            String v = params.get(k);
            if (v != null && !v.isBlank()) q.put(k, v);
        }
        return relay(() -> plcPythonClient.getJson(BASE + "/rows", q));
    }

    /** 추가 — { schema, table, values: {컬럼: 값} } → { affected, insertId } */
    @PostMapping("/save/Q_I")
    public ResponseEntity<ApiResponse<Map<String, Object>>> insert(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "create");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/insert", req, loginId));
    }

    /** 수정 — { schema, table, pk: {기본키: 값}, values: {바뀐 컬럼: 값} } → { affected } */
    @PostMapping("/save/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> update(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/update", req, loginId));
    }

    /** 삭제 — { schema, table, keys: [{기본키: 값}, …] } (최대 200건) → { affected, requested } */
    @PostMapping("/delete/Q_D")
    public ResponseEntity<ApiResponse<Map<String, Object>>> delete(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "delete");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/delete", req, loginId));
    }

    /* ── 경도 입력 (2026-12-07) — LOT 목록: read, 저장: create ── */

    /** LOT 고르기 — schema, q, limit(≤300) → { facCode, now, nextInspNo, inspTypes, users, lots: [...] } */
    @GetMapping("/hardness/lots/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> hardnessLots(@RequestParam Map<String, String> params, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        Map<String, Object> q = new HashMap<>();
        for (String k : new String[] {"schema", "q", "limit"}) {
            String v = params.get(k);
            if (v != null && !v.isBlank()) q.put(k, v);
        }
        return relay(() -> plcPythonClient.getJson(BASE + "/hardness/lots", q));
    }

    /** 경도 검사 저장 — { schema, woNo, lotNo, inspType, inspDt, surf1..3, core, ecd, inspectorId, memo } → { inspNo, judge, … } */
    @PostMapping("/hardness/save/Q_I")
    public ResponseEntity<ApiResponse<Map<String, Object>>> hardnessInsert(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "create");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/hardness/insert", req, loginId));
    }

    /* ── 컬럼 관리 (2026-12-03) — 추가: create 권한, 설명 변경: update, 삭제: delete ── */

    /** 컬럼 추가 — { schema, table, column: {name, type, length?, precision?, scale?, nullable, default?, comment, after?} } */
    @PostMapping("/column/add/Q_I")
    public ResponseEntity<ApiResponse<Map<String, Object>>> columnAdd(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "create");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/column/add", req, loginId));
    }

    /** 컬럼 설명 변경 — { schema, table, column, comment } */
    @PostMapping("/column/comment/Q_U")
    public ResponseEntity<ApiResponse<Map<String, Object>>> columnComment(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "update");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/column/comment", req, loginId));
    }

    /** 컬럼 삭제 — { schema, table, column } */
    @PostMapping("/column/drop/Q_D")
    public ResponseEntity<ApiResponse<Map<String, Object>>> columnDrop(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "delete");
        if (denied != null) return denied;
        Map<String, Object> req = new HashMap<>(body);
        String loginId = BotLoginSession.getLoginId(session);
        return relay(() -> plcPythonClient.postJson(BASE + "/column/drop", req, loginId));
    }

    private ResponseEntity<ApiResponse<Map<String, Object>>> relay(Supplier<BotPlcPythonClient.Result> call) {
        try {
            BotPlcPythonClient.Result r = call.get();
            if (r.status() == 200 && r.body() != null) {
                return ResponseEntity.ok(ApiResponse.success(r.body()));
            }
            log.warn("[BASE_DATA] Python 응답 이상 status={}", r.status());
            String msg = r.body() != null && r.status() == 400 && r.body().get("message") != null
                    ? String.valueOf(r.body().get("message")) : "챗봇 서버 응답이 올바르지 않습니다.";
            return ResponseEntity.status(r.status() == 400 ? HttpStatus.BAD_REQUEST : HttpStatus.BAD_GATEWAY)
                    .body(ApiResponse.error("PYTHON_ERROR", msg));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[BASE_DATA] Python에 닿지 못함: {}", e.getMessage());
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
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "기준데이터관리 화면의 권한이 없습니다."));
        }
        return null;
    }
}
