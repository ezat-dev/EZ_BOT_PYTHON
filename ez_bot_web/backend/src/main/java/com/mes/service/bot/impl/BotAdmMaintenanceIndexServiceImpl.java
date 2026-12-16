package com.mes.service.bot.impl;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotAdmMaintenanceIndexDao;
import com.mes.domain.bot.BotAdmMaintenanceIndex;
import com.mes.service.bot.BotAdmMaintenanceIndexService;

@Service
public class BotAdmMaintenanceIndexServiceImpl implements BotAdmMaintenanceIndexService {

    @Autowired
    private BotAdmMaintenanceIndexDao botAdmMaintenanceIndexDao;

    @Override
    public List<Map<String, Object>> getIndexList() {
        return botAdmMaintenanceIndexDao.getIndexList();
    }

    @Override
    public Map<String, Object> getIndexDetail(Long id) {
        return botAdmMaintenanceIndexDao.getIndexDetail(id);
    }

    @Override
    public void saveIndex(BotAdmMaintenanceIndex domain) {
        // 새로 추가하는 노드는 항상 "같은 부모 밑에서" 맨 뒤(가장 큰 sort_order + 10)에 배치
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", domain.getFac_code());
        param.put("parentId", domain.getParent_id());
        Integer maxOrder = botAdmMaintenanceIndexDao.getMaxSortOrder(param);
        domain.setSort_order((maxOrder == null ? 0 : maxOrder) + 10);
        botAdmMaintenanceIndexDao.insertIndex(domain);
    }

    @Override
    public void updateIndex(BotAdmMaintenanceIndex domain) {
        botAdmMaintenanceIndexDao.updateIndex(domain);
    }

    @Override
    public void renameIndex(Long id, String name) {
        BotAdmMaintenanceIndex domain = new BotAdmMaintenanceIndex();
        domain.setId(id);
        domain.setName(name);
        botAdmMaintenanceIndexDao.renameIndex(domain);
    }

    @Override
    public void deleteIndex(BotAdmMaintenanceIndex domain) {
        botAdmMaintenanceIndexDao.deleteIndex(domain);
    }

    @Override
    public void moveIndex(Long id, String direction) {
        Map<String, Object> current = botAdmMaintenanceIndexDao.getIndexById(id);
        if (current == null) return;

        String facCode = (String) current.get("fac_code");
        Object parentId = current.get("parent_id");  // null일 수 있음(최상위 노드)
        Number sortOrderNum = (Number) current.get("sort_order");
        Integer sortOrder = sortOrderNum == null ? 0 : sortOrderNum.intValue();

        Map<String, Object> siblingParam = new HashMap<>();
        siblingParam.put("facCode", facCode);
        siblingParam.put("parentId", parentId);
        siblingParam.put("sortOrder", sortOrder);
        siblingParam.put("direction", direction);

        Map<String, Object> sibling = botAdmMaintenanceIndexDao.getAdjacentSibling(siblingParam);
        if (sibling == null) return;  // 이미 맨 위/맨 아래라 더 옮길 데가 없음

        Long siblingId = ((Number) sibling.get("id")).longValue();
        Integer siblingOrder = ((Number) sibling.get("sort_order")).intValue();

        Map<String, Object> update1 = new HashMap<>();
        update1.put("id", id);
        update1.put("sortOrder", siblingOrder);
        botAdmMaintenanceIndexDao.updateSortOrder(update1);

        Map<String, Object> update2 = new HashMap<>();
        update2.put("id", siblingId);
        update2.put("sortOrder", sortOrder);
        botAdmMaintenanceIndexDao.updateSortOrder(update2);
    }
}
