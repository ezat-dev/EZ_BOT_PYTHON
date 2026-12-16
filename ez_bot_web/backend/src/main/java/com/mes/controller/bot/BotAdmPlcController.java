package com.mes.controller.bot;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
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
import org.springframework.web.multipart.MultipartFile;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.domain.bot.BotAdmPlc;
import com.mes.domain.bot.BotAdmPlcInstruction;
import com.mes.domain.bot.BotAdmPlcLadderView;
import com.mes.domain.bot.BotAdmPlcUploadResult;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.BotAdmPlcProjectService;
import com.mes.service.bot.BotAdmPlcService;
import com.mes.service.bot.impl.BotPlcPythonClient;

import jakarta.servlet.http.HttpSession;

/**
 * PLC 래더 조건트리 — PLC·명령 사전 관리, CSV 업로드/다시 파싱, 디바이스별 조건 조회.
 * URL 규칙은 다른 EZ BOT 화면과 같다(조회 Q_S, 등록 Q_I, 수정 Q_U, 토글 Q_D, 처리 P_IU).
 */
@RestController
@RequestMapping("/bot/adm/plc")
public class BotAdmPlcController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcController.class);

    @Autowired
    private BotAdmPlcService botAdmPlcService;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    @Autowired
    private BotAdmPlcProjectService botAdmPlcProjectService;

    // ===================== PLC =====================

    /**
     * PLC 목록 — facCode를 주면 그 설비에 연결된 PLC만(bot_adm_plc_facility), 없으면 전체(기존 화면 호환).
     * 응답 각 행에 fac_codes(연결 설비 코드 배열), fac_names(설비명)가 포함된다.
     */
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getPlcList(@RequestParam(required = false) String facCode,
                                                             @RequestParam(required = false) String useYn,
                                                             @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botAdmPlcService.getPlcList(param));
    }

    @PostMapping("/save/Q_I")
    public ApiResponse<String> savePlc(@RequestBody BotAdmPlc domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmPlcService.savePlc(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    @PostMapping("/save/Q_U")
    public ApiResponse<String> updatePlc(@RequestBody BotAdmPlc domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmPlcService.updatePlc(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 활성/비활성 토글 — {id, use_yn}
    @PostMapping("/save/Q_D")
    public ApiResponse<String> togglePlc(@RequestBody BotAdmPlc domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmPlcService.togglePlc(domain);
        return ApiResponse.success("처리되었습니다.");
    }

    /** 삭제 전 확인 — 같이 지워지는 건수 */
    @GetMapping("/delete/summary/Q_S")
    public ApiResponse<Map<String, Object>> getPlcDeleteSummary(@RequestParam Long id) {
        return ApiResponse.success(botAdmPlcService.getPlcDeleteSummary(id));
    }

    /** PLC 삭제 — {id}. 분류·래더·코멘트·설비 연결·테스트 현재값까지 같이 지워진다(되돌릴 수 없음). */
    @PostMapping("/delete/Q_D")
    public ApiResponse<Map<String, Object>> deletePlc(@RequestBody Map<String, Object> body) {
        return ApiResponse.success(botAdmPlcService.deletePlc(toLong(body.get("id"))));
    }

    // 분류 목록(원본 CSV 제외, 마지막 업로드·파싱 요약 포함)
    @GetMapping("/category/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getCategoryList(@RequestParam Long plcId) {
        return ApiResponse.success(botAdmPlcService.getCategoryList(plcId));
    }

    /** 업로드한 원본 CSV 보기 — 머리줄 앞 안내줄, 머리줄, 데이터 행(표) + 원문 */
    @GetMapping("/category/content/Q_S")
    public ApiResponse<Map<String, Object>> getCategoryContent(@RequestParam Long id) {
        return ApiResponse.success(botAdmPlcService.getCategoryContent(id));
    }

    // ===================== 래더 =====================

    /**
     * 분류별 CSV 업로드 → 파싱 → 그 분류의 트리를 통째로 교체.
     * 미등록 명령이 있어도 저장하고, 결과의 unknownInstructions·message로 알려 준다.
     */
    @PostMapping("/ladder/upload/P_IU")
    public ApiResponse<BotAdmPlcUploadResult> upload(@RequestParam Long plcId,
                                                     @RequestParam String categoryCode,
                                                     @RequestParam(required = false) String categoryName,
                                                     @RequestParam MultipartFile file,
                                                     HttpSession session) throws IOException {
        return ApiResponse.success(botAdmPlcService.upload(plcId, categoryCode, categoryName,
                file.getOriginalFilename(), file.getBytes(), BotLoginSession.getLoginId(session)));
    }

    /**
     * PLC 프로그램 파일(GX Works2 .gxw) 직접 업로드 — 프로그램(POU)마다 분류로 저장하고 디바이스 코멘트도 채운다.
     * overwriteComments=false(기본)면 코멘트가 비어 있는 디바이스만 채운다.
     */
    @PostMapping("/ladder/project/upload/P_IU")
    public ResponseEntity<ApiResponse<Map<String, Object>>> uploadProject(@RequestParam Long plcId,
                                                                          @RequestParam MultipartFile file,
                                                                          @RequestParam(defaultValue = "false") boolean overwriteComments,
                                                                          HttpSession session) throws IOException {
        try {
            return ResponseEntity.ok(ApiResponse.success(botAdmPlcProjectService.uploadProject(plcId,
                    file.getOriginalFilename(), file.getBytes(), overwriteComments, BotLoginSession.getLoginId(session))));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] 프로그램 파일 변환 실패 — Python에 닿지 못함: {}", e.getMessage());
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(ApiResponse.error("PLC_UNAVAILABLE", "챗봇 서버(Python)에 연결하지 못했습니다. 잠시 후 다시 시도해주세요."));
        }
    }

    /** 보관한 원본 CSV를 지금 명령 사전으로 다시 파싱 — categoryId가 없으면 그 PLC의 분류 전부 */
    @PostMapping("/ladder/reparse/P_IU")
    public ApiResponse<List<BotAdmPlcUploadResult>> reparse(@RequestParam Long plcId,
                                                            @RequestParam(required = false) Long categoryId) {
        return ApiResponse.success(botAdmPlcService.reparse(plcId, categoryId));
    }

    /** 래더 조회 화면 왼쪽 디바이스 목록 — multiCategory=true면 여러 분류(파일)에서 제어되는 것만 */
    @GetMapping("/ladder/devices/Q_S")
    public ApiResponse<List<Map<String, Object>>> getLadderDevices(@RequestParam Long plcId,
                                                                   @RequestParam(required = false) String searchVal,
                                                                   @RequestParam(defaultValue = "false") boolean multiCategory,
                                                                   @RequestParam(defaultValue = "300") int limit) {
        return ApiResponse.success(botAdmPlcService.getLadderDevices(plcId, searchVal, multiCategory, limit));
    }

    /** 디바이스의 출력(OUT/SET/RST …)별 조건 트리. depth&gt;0이면 하위 디바이스 트리를 그 깊이까지 붙인다(최대 5). */
    @GetMapping("/ladder/device/Q_S")
    public ApiResponse<BotAdmPlcLadderView.DeviceView> getDeviceLadder(@RequestParam Long plcId,
                                                                      @RequestParam String device,
                                                                      @RequestParam(defaultValue = "0") int depth) {
        return ApiResponse.success(botAdmPlcService.getDeviceLadder(plcId, device, depth));
    }

    // ===================== 현재값 (테스트: ez_scada.tb_plc_device_value) =====================

    /**
     * 디바이스 현재값 — devices는 쉼표로 이은 목록(최대 500개). 응답 {"M302": 1, "R712": 350}, 값이 없는 디바이스는 빠진다.
     * 지금은 테스트 테이블을 읽고, 실제 PLC를 붙이면 백엔드의 값 출처만 바뀐다(이 API는 그대로).
     */
    @GetMapping("/ladder/values/Q_S")
    public ApiResponse<Map<String, java.math.BigDecimal>> getValues(@RequestParam Long plcId, @RequestParam String devices) {
        return ApiResponse.success(botAdmPlcService.getValues(plcId, List.of(devices.split(","))));
    }

    /** 테스트용 값 쓰기 — {plcId, device, value} */
    @PostMapping("/ladder/value/save/Q_U")
    public ApiResponse<String> saveValue(@RequestBody Map<String, Object> body, HttpSession session) {
        Object value = body.get("value");
        botAdmPlcService.saveValue(toLong(body.get("plcId")), (String) body.get("device"),
                value == null ? null : new java.math.BigDecimal(String.valueOf(value)), BotLoginSession.getLoginId(session));
        return ApiResponse.success("저장되었습니다.");
    }

    // ===================== 현재값 (실제 PLC: Python(ez_bot) 경유, 읽기 전용) =====================

    /** PLC 래더 조회 화면 권한 — bot_adm_resource.resource_key */
    private static final String PLC_LADDER_RESOURCE = "sidebar.plc_ladder";

    /**
     * 실제 PLC 현재값 — {plcId, devices[]}. "새로고침"을 누를 때만 부른다(자동 반복 조회 금지, 계약서 §3).
     * 응답 data는 Python /api/plc/read 본문 그대로 + skippedCount. Python이 통신 불안정·복구 중이어도
     * success=true, data.ok=false 로 직전 값과 retryAfterSec를 넘긴다.
     *
     * <p>
     * ⚠️ /bot/** 에는 서버 쪽 로그인 검사가 따로 없어서 여기서 직접 확인한다. 이 경로는 Python 내부 토큰을 붙여
     * 전달하므로, 확인하지 않으면 관리 백엔드에 닿는 누구나 PLC 값을 읽을 수 있게 된다 (결정 J3).
     * </p>
     */
    @PostMapping("/ladder/read/Q_S")
    public ResponseEntity<ApiResponse<Map<String, Object>>> readPlcValues(@RequestBody Map<String, Object> body,
                                                                         HttpSession session) {
        ResponseEntity<ApiResponse<Map<String, Object>>> denied = deny(session, "read");
        if (denied != null) return denied;
        String loginId = BotLoginSession.getLoginId(session);
        List<String> devices = new ArrayList<>();
        if (body.get("devices") instanceof List<?> list) {
            for (Object o : list) {
                if (o != null) devices.add(String.valueOf(o));
            }
        }
        try {
            return ResponseEntity.ok(ApiResponse.success(botAdmPlcService.readPlcValues(toLong(body.get("plcId")), devices, loginId)));
        } catch (BotPlcPythonClient.UnavailableException e) {
            log.warn("[PLC] PLC 값 읽기 실패 — Python에 닿지 못함: {}", e.getMessage());
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(ApiResponse.error("PLC_UNAVAILABLE", "통신 불안정 — 잠시 후 다시 시도"));
        }
    }

    /**
     * 로그인·PLC 래더 조회 권한 확인 — 통과하면 null, 아니면 401/403 응답.
     * ⚠️ /bot/** 에는 서버 쪽 로그인 검사가 따로 없어서, 실제 PLC 값·이상현상 설명을 다루는 경로는 여기서 직접 확인한다.
     */
    private <T> ResponseEntity<ApiResponse<T>> deny(HttpSession session, String action) {
        String loginId = BotLoginSession.getLoginId(session);
        if (loginId == null || loginId.isBlank()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(ApiResponse.error("UNAUTHORIZED", "로그인이 필요합니다."));
        }
        if (!botAdmPermissionService.hasPermission(loginId, PLC_LADDER_RESOURCE, action)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", "PLC 래더 조회 화면의 권한이 없습니다."));
        }
        return null;
    }

    // ===================== 이상현상(래더 진단) 설명 캐시 — 관리 =====================
    // 챗봇이 래더 진단 설명을 저장해 두는 테이블(bot_adm_plc_symptom_cache)을 보고, 고치고(관리자 수정본은 LLM이 덮어쓰지 않음), 지운다.

    /** 목록 — device 를 비우면 그 PLC 전체 */
    @GetMapping("/symptom/list/Q_S")
    public ResponseEntity<ApiResponse<List<Map<String, Object>>>> getSymptomList(@RequestParam Long plcId,
                                                                                @RequestParam(required = false) String device,
                                                                                HttpSession session) {
        ResponseEntity<ApiResponse<List<Map<String, Object>>>> denied = deny(session, "read");
        if (denied != null) return denied;
        return ResponseEntity.ok(ApiResponse.success(botAdmPlcService.getSymptomList(plcId, device)));
    }

    /** 설명 직접 수정 — {plcId, id, answer} */
    @PostMapping("/symptom/save/Q_U")
    public ResponseEntity<ApiResponse<String>> saveSymptom(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<String>> denied = deny(session, "update");
        if (denied != null) return denied;
        botAdmPlcService.saveSymptomAnswer(toLong(body.get("plcId")), toLongOrNull(body.get("id")), (String) body.get("answer"),
                BotLoginSession.getLoginId(session));
        return ResponseEntity.ok(ApiResponse.success("저장되었습니다. 이 설명은 이제 LLM이 덮어쓰지 않습니다."));
    }

    /** 삭제 — {plcId, scope: one|device|orphans|all, id?, device?} → 지운 행 수 */
    @PostMapping("/symptom/delete/Q_D")
    public ResponseEntity<ApiResponse<Integer>> deleteSymptoms(@RequestBody Map<String, Object> body, HttpSession session) {
        ResponseEntity<ApiResponse<Integer>> denied = deny(session, "delete");
        if (denied != null) return denied;
        return ResponseEntity.ok(ApiResponse.success(botAdmPlcService.deleteSymptoms(toLong(body.get("plcId")),
                (String) body.get("scope"), toLongOrNull(body.get("id")), (String) body.get("device"),
                BotLoginSession.getLoginId(session))));
    }

    // ===================== 디바이스 코멘트 =====================

    @GetMapping("/comment/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getCommentList(@RequestParam Long plcId,
                                                                 @RequestParam(required = false) String searchVal,
                                                                 @RequestParam(defaultValue = "1000") int limit) {
        return ApiResponse.success(botAdmPlcService.getCommentList(plcId, searchVal, limit));
    }

    /** 코멘트 저장 — {plcId, device, comment}. comment가 비어 있으면 지운다. */
    @PostMapping("/comment/save/Q_U")
    public ApiResponse<String> saveComment(@RequestBody Map<String, Object> body, HttpSession session) {
        botAdmPlcService.saveComment(toLong(body.get("plcId")), (String) body.get("device"), (String) body.get("comment"),
                BotLoginSession.getLoginId(session));
        return ApiResponse.success("저장되었습니다.");
    }

    /** 코멘트 CSV 업로드(GX Works 디바이스 코멘트 내보내기 또는 디바이스·코멘트 2열 표) */
    @PostMapping("/comment/upload/P_IU")
    public ApiResponse<Map<String, Object>> uploadComments(@RequestParam Long plcId, @RequestParam MultipartFile file,
                                                           HttpSession session) throws IOException {
        return ApiResponse.success(botAdmPlcService.uploadComments(plcId, file.getBytes(), BotLoginSession.getLoginId(session)));
    }

    private static Long toLong(Object v) {
        if (v == null || String.valueOf(v).isBlank()) throw new IllegalArgumentException("plcId가 필요합니다.");
        return Long.valueOf(String.valueOf(v));
    }

    /** 없어도 되는 id — 비어 있으면 null (toLong 은 비어 있으면 "plcId가 필요합니다" 오류) */
    private static Long toLongOrNull(Object v) {
        return (v == null || String.valueOf(v).isBlank()) ? null : Long.valueOf(String.valueOf(v));
    }

    // ===================== 명령 사전 =====================

    @GetMapping("/instruction/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getInstructionList(@RequestParam(required = false) String instrSet,
                                                                     @RequestParam(required = false) String useYn,
                                                                     @RequestParam(required = false) String role,
                                                                     @RequestParam(required = false) String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("instrSet", instrSet);
        param.put("useYn", useYn);
        param.put("role", role);
        param.put("searchVal", searchVal);
        return ApiResponse.success(botAdmPlcService.getInstructionList(param));
    }

    @GetMapping("/instruction/sets/Q_S")
    public ApiResponse<List<Map<String, Object>>> getInstructionSets() {
        return ApiResponse.success(botAdmPlcService.getInstructionSets());
    }

    @PostMapping("/instruction/save/Q_I")
    public ApiResponse<String> saveInstruction(@RequestBody BotAdmPlcInstruction domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmPlcService.saveInstruction(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    @PostMapping("/instruction/save/Q_U")
    public ApiResponse<String> updateInstruction(@RequestBody BotAdmPlcInstruction domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmPlcService.updateInstruction(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    // 사용여부 토글 — {id, use_yn}
    @PostMapping("/instruction/save/Q_D")
    public ApiResponse<String> toggleInstruction(@RequestBody BotAdmPlcInstruction domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        botAdmPlcService.toggleInstruction(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
