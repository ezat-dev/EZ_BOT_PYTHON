package com.mes.controller.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.domain.bot.BotMstUser;
import com.mes.service.bot.BotFacilityScope;
import com.mes.service.bot.BotMstUserService;

import jakarta.servlet.http.HttpSession;

/**
 * 사용자 관리(bot_mst_user). URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 *
 * <p>
 * 원본의 /admins, /permission/save(권한설정 화면용)는 옮기지 않았다 — 권한은 bot_adm_permission으로 바뀌었다.
 * </p>
 */
@RestController
@RequestMapping("/bot/mst/user")
public class BotMstUserController {

    @Autowired
    private BotMstUserService botMstUserService;

    /** 볼 수 있는 설비(2026-12-07) — 지정은 메인관리자만 */
    @Autowired
    private BotFacilityScope botFacilityScope;

    // 목록 조회
    @GetMapping("/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getUserList(
            @RequestParam(required = false) String userBuso,
            @RequestParam(required = false) String useYn,
            @RequestParam(required = false) String searchVal,
            HttpSession session) {
        Map<String, Object> param = new HashMap<>();
        param.put("userBuso", userBuso);
        param.put("useYn", useYn);
        param.put("searchVal", searchVal);
        return ApiResponse.success(visibleUsers(BotLoginSession.getLoginId(session), botMstUserService.getUserList(param)));
    }

    // 부서 목록
    @GetMapping("/buso/Q_S")
    public ApiResponse<List<Map<String, Object>>> getBusoList(HttpSession session) {
        String loginId = BotLoginSession.getLoginId(session);
        if (!botFacilityScope.isRestricted(loginId)) return ApiResponse.success(botMstUserService.getBusoList());
        java.util.Set<Object> buso = new java.util.TreeSet<>();
        Map<String, Object> all = new HashMap<>();
        all.put("useYn", "Y");
        for (Map<String, Object> u : visibleUsers(loginId, botMstUserService.getUserList(all))) {
            if (u.get("user_val_003") != null && !String.valueOf(u.get("user_val_003")).isBlank()) buso.add(String.valueOf(u.get("user_val_003")));
        }
        List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (Object b : buso) out.add(Map.of("user_val_003", b));
        return ApiResponse.success(out);
    }

    /**
     * 설비가 정해진 사용자(2026-12-07)가 볼 수 있는 사용자 — 자기 자신 + 볼 수 있는 설비가 정해져 있고 그게 모두 내 설비 안인 사람.
     * 설비 미지정(전체) 사용자·메인관리자는 안 보인다. 제한 없는 사람은 그대로.
     */
    private List<Map<String, Object>> visibleUsers(String loginId, List<Map<String, Object>> rows) {
        java.util.Set<String> mine = botFacilityScope.allowed(loginId);
        if (mine == null || rows == null) return rows;
        List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (Map<String, Object> u : rows) {
            if (loginId.equals(u.get("user_val_011"))) {
                out.add(u);
                continue;
            }
            if ("3".equals(String.valueOf(u.get("user_val_009")))) continue;
            Object fc = u.get("fac_codes");
            if (fc == null || String.valueOf(fc).isBlank()) continue;
            boolean inside = true;
            for (String c : String.valueOf(fc).split(",")) {
                if (!mine.contains(c.trim())) inside = false;
            }
            if (inside) out.add(u);
        }
        return out;
    }

    /** 설비가 정해진 사용자가 고치려는 대상(id)이 볼 수 있는 사용자인가 — 아니면 그 행(지금 값) 대신 null */
    private Map<String, Object> visibleTarget(String loginId, Long id) {
        if (id == null) return null;
        Map<String, Object> all = new HashMap<>();
        for (Map<String, Object> u : visibleUsers(loginId, botMstUserService.getUserList(all))) {
            if (u.get("id") != null && id.equals(((Number) u.get("id")).longValue())) return u;
        }
        return null;
    }

    /**
     * 설비가 정해진 사용자의 저장 — 등급·볼 수 있는 설비는 못 바꾼다.
     * 새 사용자는 일반 사용자 + 내 설비로 만들어 진다(설비 미지정 = 전체 사용자가 생기지 않게).
     */
    private void applyRestrictedRules(BotMstUser domain, boolean isNew) {
        String loginId = domain.getCreated_by();
        java.util.Set<String> mine = botFacilityScope.allowed(loginId);
        if (mine == null) return;
        if (domain.getFac_codes() != null) throw new IllegalArgumentException("볼 수 있는 설비는 메인관리자만 지정할 수 있습니다.");
        if (isNew) {
            domain.setUser_val_008("일반 사용자");
            domain.setUser_val_009("1");
            domain.setFac_codes(new java.util.ArrayList<>(mine));
            return;
        }
        Map<String, Object> cur = visibleTarget(loginId, domain.getId());
        if (cur == null) throw new com.mes.common.exception.BotScopeDeniedException("이 사용자를 고칠 수 있는 권한이 없습니다.");
        domain.setUser_val_008(cur.get("user_val_008") == null ? null : String.valueOf(cur.get("user_val_008")));
        domain.setUser_val_009(cur.get("user_val_009") == null ? null : String.valueOf(cur.get("user_val_009")));
    }

    // 등록
    @PostMapping("/save/Q_I")
    public ApiResponse<String> saveUser(@RequestBody BotMstUser domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        boolean restricted = botFacilityScope.isRestricted(domain.getCreated_by());
        if (restricted) applyRestrictedRules(domain, true);
        else checkFacCodesAllowed(domain);
        botMstUserService.saveUser(domain);
        saveFacCodes(domain);
        return ApiResponse.success("저장되었습니다.");
    }

    // 수정
    @PostMapping("/save/Q_U")
    public ApiResponse<String> updateUser(@RequestBody BotMstUser domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (botFacilityScope.isRestricted(domain.getCreated_by())) applyRestrictedRules(domain, false);
        else checkFacCodesAllowed(domain);
        botMstUserService.updateUser(domain);
        saveFacCodes(domain);
        return ApiResponse.success("수정되었습니다.");
    }

    /** fac_codes 를 실어 보냈으면 메인관리자여야 한다(저장 전에 확인) */
    private void checkFacCodesAllowed(BotMstUser domain) {
        if (domain.getFac_codes() != null && !botMstUserService.isMainAdmin(domain.getCreated_by())) {
            throw new IllegalArgumentException("볼 수 있는 설비는 메인관리자만 지정할 수 있습니다.");
        }
    }

    /** 볼 수 있는 설비 저장 — fac_codes 가 null 이면 그대로 둔다, 빈 목록이면 전체 */
    private void saveFacCodes(BotMstUser domain) {
        if (domain.getFac_codes() != null && domain.getId() != null) {
            botFacilityScope.saveFacCodes(domain.getId(), domain.getFac_codes(), domain.getCreated_by());
        }
    }


    // 활성/비활성 토글 (단건 + 일괄 공통)
    @PostMapping("/save/Q_D")
    public ApiResponse<String> toggleActive(@RequestBody BotMstUser domain, HttpSession session) {
        domain.setCreated_by(BotLoginSession.getLoginId(session));
        if (botFacilityScope.isRestricted(domain.getCreated_by()) && visibleTarget(domain.getCreated_by(), domain.getId()) == null) {
            throw new com.mes.common.exception.BotScopeDeniedException("이 사용자를 고칠 수 있는 권한이 없습니다.");
        }

        botMstUserService.deleteUser(domain);
        return ApiResponse.success("처리되었습니다.");
    }
}
