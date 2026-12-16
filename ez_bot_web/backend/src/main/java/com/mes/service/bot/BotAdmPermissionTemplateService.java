package com.mes.service.bot;

import java.util.List;
import java.util.Map;

/** 권한그룹(템플릿) — 리소스별 CRUD 권한 묶음을 저장해 두고 사용자에게 한 번에 적용한다. */
public interface BotAdmPermissionTemplateService {

    /** id, templateName, description, createdBy, createdAt (최근 생성순) */
    List<Map<String, Object>> getTemplateList();

    /** resourceKey, canRead, canCreate, canUpdate, canDelete */
    List<Map<String, Object>> getTemplateItems(Long templateId);

    /** 생성 — 메인관리자만. 새 템플릿 id를 돌려준다. */
    Long createTemplate(String actorLoginId, String templateName, String description, List<Map<String, Object>> items);

    /** 수정(이름/설명 갱신 + 항목 전체 삭제 후 재삽입) — 메인관리자만 */
    void updateTemplate(String actorLoginId, Long templateId, String templateName, String description,
                        List<Map<String, Object>> items);

    /** 삭제 — 메인관리자만(항목은 FK CASCADE) */
    void deleteTemplate(String actorLoginId, Long templateId);

    /** 템플릿 항목을 대상 사용자 권한으로 저장 — 위임 자격 검증은 savePermissions가 한다 */
    void applyTemplate(String actorLoginId, Long templateId, Long targetUserId);
}
