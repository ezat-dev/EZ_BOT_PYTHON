package com.mes.service.bot.impl;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.mes.dao.bot.BotAdmPermissionTemplateDao;
import com.mes.dao.bot.BotMstUserDao;
import com.mes.service.bot.BotAdmPermissionService;
import com.mes.service.bot.BotAdmPermissionTemplateService;

@Service
public class BotAdmPermissionTemplateServiceImpl implements BotAdmPermissionTemplateService {

    @Autowired
    private BotAdmPermissionTemplateDao botAdmPermissionTemplateDao;

    @Autowired
    private BotMstUserDao botMstUserDao;

    @Autowired
    private BotAdmPermissionService botAdmPermissionService;  // ✅ applyTemplate에서 재사용 (위임검증+저장 로직 중복 안 만들려고)

    @Override
    public List<Map<String, Object>> getTemplateList() {
        return botAdmPermissionTemplateDao.getTemplateList();
    }

    @Override
    public List<Map<String, Object>> getTemplateItems(Long templateId) {
        return botAdmPermissionTemplateDao.getTemplateItems(templateId);
    }

    // 템플릿 + 항목 여러 건을 넣으므로 한 트랜잭션으로 묶는다(원본은 건별 자동커밋)
    @Override
    @Transactional("botTransactionManager")
    public Long createTemplate(String actorLoginId, String templateName, String description,
                               List<Map<String, Object>> items) {
        requireMainAdmin(actorLoginId);  // ✅ 템플릿 생성은 메인관리자만

        Map<String, Object> param = new HashMap<>();
        param.put("templateName", templateName);
        param.put("description", description);
        param.put("createdBy", actorLoginId);
        botAdmPermissionTemplateDao.insertTemplate(param);   // useGeneratedKeys라 param에 "id"가 채워져서 돌아옴

        Object idObj = param.get("id");
        Long templateId = idObj == null ? null : Long.valueOf(String.valueOf(idObj));

        if (templateId != null && items != null) {
            for (Map<String, Object> item : items) {
                botAdmPermissionTemplateDao.insertTemplateItem(toItemParam(templateId, item));
            }
        }
        return templateId;
    }

    // 항목 전체 삭제 후 재삽입 — 중간에 실패하면 항목이 비어 버리지 않게 한 트랜잭션으로 묶는다
    @Override
    @Transactional("botTransactionManager")
    public void updateTemplate(String actorLoginId, Long templateId, String templateName, String description,
                               List<Map<String, Object>> items) {
        requireMainAdmin(actorLoginId);  // ✅ 템플릿 수정도 메인관리자만

        Map<String, Object> param = new HashMap<>();
        param.put("id", templateId);
        param.put("templateName", templateName);
        param.put("description", description);
        botAdmPermissionTemplateDao.updateTemplateInfo(param);

        // ✅ 항목은 전체 삭제 후 재삽입 (부분 수정보다 훨씬 단순하고 안전함)
        botAdmPermissionTemplateDao.deleteTemplateItems(templateId);
        if (items != null) {
            for (Map<String, Object> item : items) {
                botAdmPermissionTemplateDao.insertTemplateItem(toItemParam(templateId, item));
            }
        }
    }

    @Override
    public void deleteTemplate(String actorLoginId, Long templateId) {
        requireMainAdmin(actorLoginId);  // ✅ 템플릿 삭제도 메인관리자만
        botAdmPermissionTemplateDao.deleteTemplate(templateId);
    }

    @Override
    public void applyTemplate(String actorLoginId, Long templateId, Long targetUserId) {
        List<Map<String, Object>> items = botAdmPermissionTemplateDao.getTemplateItems(templateId);
        if (items == null) items = new ArrayList<>();

        // ✅ 위임 자격 검증(actor가 target을 관리할 수 있는지)과 실제 저장은
        //    기존에 만든 savePermissions()를 그대로 재사용 — 로직 두 곳에 안 흩어지게
        botAdmPermissionService.savePermissions(actorLoginId, targetUserId, items);
    }

    // ── 내부 헬퍼 ──────────────────────────
    private void requireMainAdmin(String actorLoginId) {
        Map<String, Object> actor = botMstUserDao.getUserByLoginId(actorLoginId);
        String gradeCode = actor == null ? null : String.valueOf(actor.get("gradeCode"));
        if (!"3".equals(gradeCode)) {
            throw new IllegalStateException("템플릿 생성/삭제는 메인관리자만 가능합니다.");
        }
    }

    private Map<String, Object> toItemParam(Long templateId, Map<String, Object> item) {
        Map<String, Object> itemParam = new HashMap<>();
        itemParam.put("templateId", templateId);
        itemParam.put("resourceKey", item.get("resourceKey"));
        itemParam.put("canRead",   truthy(item.get("canRead"))   ? "Y" : "N");
        itemParam.put("canCreate", truthy(item.get("canCreate")) ? "Y" : "N");
        itemParam.put("canUpdate", truthy(item.get("canUpdate")) ? "Y" : "N");
        itemParam.put("canDelete", truthy(item.get("canDelete")) ? "Y" : "N");
        return itemParam;
    }

    private boolean truthy(Object v) {
        return v != null && (Boolean.TRUE.equals(v) || "true".equalsIgnoreCase(String.valueOf(v)) || "Y".equalsIgnoreCase(String.valueOf(v)));
    }
}
