package com.mes.controller.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.BotAdmPermissionTemplateService;
import com.mes.service.bot.BotMstUserService;

import jakarta.servlet.http.HttpSession;

/**
 * 권한 설정(adm_permission) — 사용자별 화면 권한과 권한그룹(템플릿). URL은 ez_bot 그대로다.
 *
 * <p>
 * 위임 자격(메인관리자 → 관리자/사용자/방문자, 관리자 → 사용자/방문자)과 템플릿 생성·수정·삭제의
 * 메인관리자 검사는 원본처럼 서비스 안에서 한다. 서비스는 자격이 없으면 IllegalStateException을 던지는데,
 * 원본은 이것을 "알 수 없는 오류"로 돌려줬다 — 여기서는 권한 거부이므로 403 + 원래 문구로 돌려준다.
 * </p>
 */
@RestController
@RequestMapping("/bot/adm/permission")
public class BotAdmPermissionController {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPermissionController.class);

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;

    @Autowired
    private BotAdmPermissionTemplateService botAdmPermissionTemplateService;

    @Autowired
    private BotMstUserService botMstUserService;

    // 전체 리소스 목록 (체크박스 그리는 용도)
    @GetMapping("/resources")
    public ApiResponse<List<Map<String, Object>>> getResources() {
        return ApiResponse.success(botAdmPermissionService.getResourceList());
    }

    // ✅ 지금 로그인한 사람이 관리 가능한 대상 사용자 목록 (등급 위임 규칙 자동 반영됨)
    @GetMapping("/targets")
    public ApiResponse<List<Map<String, Object>>> getTargets(HttpSession session) {
        return ApiResponse.success(botAdmPermissionService.getManageableUsers(BotLoginSession.getLoginId(session)));
    }

    // 특정 사용자에게 지금 부여돼있는 권한 조회
    @GetMapping("/user/{userId}")
    public ApiResponse<List<Map<String, Object>>> getUserPermissions(@PathVariable Long userId) {
        return ApiResponse.success(botAdmPermissionService.getPermissionsByUser(userId));
    }

    // 권한 저장 — 위임 자격 검증은 Service 안에서 함
    @PostMapping("/save")
    public ApiResponse<String> savePermissions(@RequestBody Map<String, Object> body, HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        Long targetUserId = Long.valueOf(String.valueOf(body.get("userId")));
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> permissions = (List<Map<String, Object>>) body.get("permissions");
        botAdmPermissionService.savePermissions(loginId, targetUserId, permissions);
        return ApiResponse.success("저장되었습니다.");
    }

    // ── 템플릿 ──────────────────────────

    @GetMapping("/templates")
    public ApiResponse<List<Map<String, Object>>> getTemplates() {
        return ApiResponse.success(botAdmPermissionTemplateService.getTemplateList());
    }

    @GetMapping("/templates/{id}/items")
    public ApiResponse<List<Map<String, Object>>> getTemplateItems(@PathVariable Long id) {
        return ApiResponse.success(botAdmPermissionTemplateService.getTemplateItems(id));
    }

    // 템플릿 생성 — 메인관리자만(Service 안에서 검증)
    @PostMapping("/templates")
    public ApiResponse<Long> createTemplate(@RequestBody Map<String, Object> body, HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        String templateName = String.valueOf(body.get("templateName"));
        String description = body.get("description") == null ? null : String.valueOf(body.get("description"));
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> items = (List<Map<String, Object>>) body.get("items");
        Long id = botAdmPermissionTemplateService.createTemplate(loginId, templateName, description, items);
        return ApiResponse.success(id);
    }

    // 템플릿 수정 — 메인관리자만(Service 안에서 검증)
    @PutMapping("/templates/{id}")
    public ApiResponse<String> updateTemplate(@PathVariable Long id, @RequestBody Map<String, Object> body,
                                              HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        String templateName = String.valueOf(body.get("templateName"));
        String description = body.get("description") == null ? null : String.valueOf(body.get("description"));
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> items = (List<Map<String, Object>>) body.get("items");
        botAdmPermissionTemplateService.updateTemplate(loginId, id, templateName, description, items);
        return ApiResponse.success("수정되었습니다.");
    }

    // 템플릿 삭제 — 메인관리자만(Service 안에서 검증)
    @DeleteMapping("/templates/{id}")
    public ApiResponse<String> deleteTemplate(@PathVariable Long id, HttpSession session) {
        botAdmPermissionTemplateService.deleteTemplate(BotLoginSession.getLoginId(session), id);
        return ApiResponse.success("삭제되었습니다.");
    }

    // 템플릿을 특정 대상에게 적용 — 메인관리자든 현장관리자든, 자기가 관리 가능한 대상에게만 (Service에서 검증)
    @PostMapping("/templates/{id}/apply")
    public ApiResponse<String> applyTemplate(@PathVariable Long id, @RequestBody Map<String, Object> body,
                                             HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        Long targetUserId = Long.valueOf(String.valueOf(body.get("targetUserId")));
        botAdmPermissionTemplateService.applyTemplate(loginId, id, targetUserId);
        return ApiResponse.success("템플릿이 적용되었습니다.");
    }

    // ✅ 지금 로그인한 사람이 메인관리자인지 — 화면에서 "권한그룹 관리" 버튼 노출 여부 판단용
    @GetMapping("/whoami")
    public ApiResponse<Map<String, Object>> whoami(HttpSession session) {
        Map<String, Object> result = new HashMap<>();
        result.put("isMainAdmin", botMstUserService.isMainAdmin(BotLoginSession.getLoginId(session)));
        return ApiResponse.success(result);
    }

    /** 서비스의 자격 검사 실패(메인관리자 아님 / 위임 대상 아님 / 로그인 정보 없음) → 403 */
    @ExceptionHandler(IllegalStateException.class)
    public ResponseEntity<ApiResponse<Void>> handleForbidden(IllegalStateException e) {
        log.warn("[BOT] 권한 설정 거부: {}", e.getMessage());
        return ResponseEntity.status(HttpStatus.FORBIDDEN).body(ApiResponse.error("FORBIDDEN", e.getMessage()));
    }
}
