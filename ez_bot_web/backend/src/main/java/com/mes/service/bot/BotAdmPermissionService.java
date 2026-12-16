package com.mes.service.bot;

import java.util.List;
import java.util.Map;

public interface BotAdmPermissionService {

    /**
     * 이 사람이 이 리소스에 이 동작을 할 수 있는가.
     * 메인관리자(등급 3)는 항상 true, 그 외는 bot_adm_permission 기준(없으면 false).
     *
     * @param action read / create / update / delete
     */
    boolean hasPermission(String loginId, String resourceKey, String action);

    /** 읽기 허용된 리소스 키 → true. 사이드메뉴처럼 여러 화면을 한 번에 판단할 때 쓴다. */
    Map<String, Boolean> getReadPermissionMap(String loginId);

    // ===== 아래는 권한 설정 화면(adm_permission)용 =====

    /**
     * 이 사람이 권한을 관리할 수 있는 대상 사용자 목록(등급 위임 규칙).
     * 메인관리자(3) → 0/1/2, 관리자(2) → 0/1, 그 외 → 없음.
     */
    List<Map<String, Object>> getManageableUsers(String actorLoginId);

    /** 전체 리소스(resourceKey, category, label, sortOrder) */
    List<Map<String, Object>> getResourceList();

    /** 특정 사용자에게 부여된 권한(resourceKey, canRead, canCreate, canUpdate, canDelete) */
    List<Map<String, Object>> getPermissionsByUser(Long userId);

    /**
     * 권한 저장(upsert). 위임 자격(actor가 target을 관리할 수 있는지)을 서버에서 다시 검증한다.
     *
     * @param permissions [{resourceKey, canRead, canCreate, canUpdate, canDelete}] — 값은 true/"true"/"Y"면 Y
     * @throws IllegalStateException 로그인 정보가 없거나 자격이 없을 때
     * @throws IllegalArgumentException 대상 사용자가 없을 때
     */
    void savePermissions(String actorLoginId, Long targetUserId, List<Map<String, Object>> permissions);
}
