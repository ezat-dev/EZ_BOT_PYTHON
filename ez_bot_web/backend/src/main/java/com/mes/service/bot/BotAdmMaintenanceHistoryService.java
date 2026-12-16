package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotAdmMaintenanceHistory;

public interface BotAdmMaintenanceHistoryService {

    List<Map<String, Object>> getHistoryList(Map<String, Object> param);

    /** 등록 — 실행 후 domain.id에 새 id가 채워진다(useGeneratedKeys). */
    void saveHistory(BotAdmMaintenanceHistory domain);

    void updateHistory(BotAdmMaintenanceHistory domain);

    /** 활성/비활성 토글({id, use_yn}) */
    void deleteHistory(BotAdmMaintenanceHistory domain);
}
