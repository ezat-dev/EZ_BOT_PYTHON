package com.mes.service.bot.impl;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.mes.dao.bot.BotAdmPermissionDao;
import com.mes.dao.bot.BotMstUserDao;
import com.mes.domain.bot.BotAdmPermission;
import com.mes.service.bot.BotAdmPermissionService;

@Service
public class BotAdmPermissionServiceImpl implements BotAdmPermissionService {

    @Autowired
    private BotAdmPermissionDao botAdmPermissionDao;

    @Autowired
    private BotMstUserDao botMstUserDao;

    @Override
    public boolean hasPermission(String loginId, String resourceKey, String action) {
        if (loginId == null || loginId.isEmpty()) return false;

        Map<String, Object> user = botMstUserDao.getUserByLoginId(loginId);
        if (user == null) return false;

        String gradeCode = String.valueOf(user.get("gradeCode"));
        if ("3".equals(gradeCode)) return true;  // ✅ 메인관리자는 항상 전체 허용

        Long userId = toLong(user.get("id"));
        if (userId == null) return false;

        Map<String, Object> param = new HashMap<>();
        param.put("userId", userId);
        param.put("resourceKey", resourceKey);
        Map<String, Object> perm = botAdmPermissionDao.getPermission(param);
        if (perm == null) return false;  // 부여된 권한 없으면 기본값: 접근 불가 (최소권한 원칙)

        switch (action) {
            case "read":   return "Y".equals(String.valueOf(perm.get("canRead")));
            case "create": return "Y".equals(String.valueOf(perm.get("canCreate")));
            case "update": return "Y".equals(String.valueOf(perm.get("canUpdate")));
            case "delete": return "Y".equals(String.valueOf(perm.get("canDelete")));
            default:       return false;
        }
    }

    @Override
    public Map<String, Boolean> getReadPermissionMap(String loginId) {
        Map<String, Boolean> result = new HashMap<>();
        if (loginId == null || loginId.isEmpty()) return result;

        Map<String, Object> user = botMstUserDao.getUserByLoginId(loginId);
        if (user == null) return result;

        String gradeCode = String.valueOf(user.get("gradeCode"));
        if ("3".equals(gradeCode)) {
            // ✅ 메인관리자 — 리소스 목록 전체를 허용으로 채운다.
            //    프론트에서도 isMainAdmin이면 이 맵과 별개로 전부 보여주므로,
            //    리소스 목록 조회가 깨져도 메인관리자는 영향을 받지 않는다.
            List<Map<String, Object>> resources = botAdmPermissionDao.getResourceList();
            for (Map<String, Object> r : resources) result.put(String.valueOf(r.get("resourceKey")), true);
            return result;
        }

        Long userId = toLong(user.get("id"));
        if (userId == null) return result;

        // ✅ 이 사람에게 실제로 부여된 것만 조회해서 true로 채움 (키가 없으면 프론트에서 false 취급)
        List<Map<String, Object>> myPerms = botAdmPermissionDao.getPermissionsByUser(userId);
        for (Map<String, Object> p : myPerms) {
            if ("Y".equals(String.valueOf(p.get("canRead")))) {
                result.put(String.valueOf(p.get("resourceKey")), true);
            }
        }
        return result;
    }

    // ===== 아래는 권한 설정 화면(adm_permission)용 — ez_bot 원본 로직 그대로 =====

    @Override
    public List<Map<String, Object>> getManageableUsers(String actorLoginId) {
        Map<String, Object> actor = botMstUserDao.getUserByLoginId(actorLoginId);
        if (actor == null) return Collections.emptyList();

        String actorGrade = String.valueOf(actor.get("gradeCode"));
        List<String> targetGrades;
        if ("3".equals(actorGrade)) {
            targetGrades = Arrays.asList("0", "1", "2");   // 메인관리자 → 방문자/사용자/관리자
        } else if ("2".equals(actorGrade)) {
            targetGrades = Arrays.asList("0", "1");        // 관리자 → 방문자/사용자만
        } else {
            targetGrades = Collections.emptyList();        // 그 외는 아무도 관리 못함
        }

        if (targetGrades.isEmpty()) return Collections.emptyList();
        return botAdmPermissionDao.getUsersByGrades(targetGrades);
    }

    @Override
    public List<Map<String, Object>> getResourceList() {
        return botAdmPermissionDao.getResourceList();
    }

    @Override
    public List<Map<String, Object>> getPermissionsByUser(Long userId) {
        return botAdmPermissionDao.getPermissionsByUser(userId);
    }

    // 리소스 여러 건을 upsert하므로 한 트랜잭션으로 묶는다(원본은 건별 자동커밋이었다 — 중간 실패 시 일부만 저장되던 것을 막음)
    @Override
    @Transactional("botTransactionManager")
    public void savePermissions(String actorLoginId, Long targetUserId, List<Map<String, Object>> permissions) {
        // ✅ 서버에서도 다시 한번 위임 자격 검증 (화면에서 대상 목록을 걸러줘도,
        //    요청 자체를 조작해서 보낼 수 있으니 서버에서 반드시 재검증해야 함)
        Map<String, Object> actor = botMstUserDao.getUserByLoginId(actorLoginId);
        if (actor == null) {
            throw new IllegalStateException("로그인 정보를 확인할 수 없습니다.");
        }
        String actorGrade = String.valueOf(actor.get("gradeCode"));

        Map<String, Object> target = botAdmPermissionDao.getUserGradeById(targetUserId);
        if (target == null) {
            throw new IllegalArgumentException("대상 사용자를 찾을 수 없습니다.");
        }
        String targetGrade = String.valueOf(target.get("gradeCode"));

        boolean allowed;
        if ("3".equals(actorGrade)) {
            allowed = Arrays.asList("0", "1", "2").contains(targetGrade);
        } else if ("2".equals(actorGrade)) {
            allowed = Arrays.asList("0", "1").contains(targetGrade);
        } else {
            allowed = false;
        }
        if (!allowed) {
            throw new IllegalStateException("이 계정의 권한을 수정할 자격이 없습니다.");
        }

        for (Map<String, Object> p : permissions) {
            BotAdmPermission domain = new BotAdmPermission();
            domain.setUser_id(targetUserId);
            domain.setResource_key(String.valueOf(p.get("resourceKey")));
            domain.setCan_read(truthy(p.get("canRead")) ? "Y" : "N");
            domain.setCan_create(truthy(p.get("canCreate")) ? "Y" : "N");
            domain.setCan_update(truthy(p.get("canUpdate")) ? "Y" : "N");
            domain.setCan_delete(truthy(p.get("canDelete")) ? "Y" : "N");
            domain.setGranted_by(actorLoginId);
            botAdmPermissionDao.upsertPermission(domain);
        }
    }

    private boolean truthy(Object v) {
        return v != null && (Boolean.TRUE.equals(v) || "true".equalsIgnoreCase(String.valueOf(v)) || "Y".equalsIgnoreCase(String.valueOf(v)));
    }

    private Long toLong(Object v) {
        if (v == null) return null;
        try { return Long.valueOf(String.valueOf(v)); } catch (NumberFormatException e) { return null; }
    }
}
