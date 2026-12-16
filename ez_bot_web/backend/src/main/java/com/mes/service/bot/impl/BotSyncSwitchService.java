package com.mes.service.bot.impl;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import com.mes.scheduler.bot.BotSyncScheduler;

/**
 * 동기화 자동 실행 스위치 (2026-11-29) — bot_adm_config.SYNC_SCHEDULER_ENABLED (Y/N).
 * BotSyncScheduler 가 1분마다 이 값을 보고, Y 일 때만 주기가 지난 항목을 실행한다.
 */
@Service
public class BotSyncSwitchService {

    @Autowired
    @Qualifier("botJdbcTemplate")
    private JdbcTemplate bot;

    @Value("${bot.sync.scheduler.enabled:true}")
    private boolean allowedByEnv;

    /** → { enabled: bool, allowedByEnv: bool(false 면 비상 정지 중), checkIntervalSec: 60 } */
    public Map<String, Object> get() {
        List<String> v = bot.queryForList("SELECT config_value FROM ez_bot_mes.bot_adm_config WHERE config_key = ?",
                String.class, BotSyncScheduler.SWITCH_KEY);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("enabled", !v.isEmpty() && "Y".equalsIgnoreCase(String.valueOf(v.get(0)).trim()));
        out.put("allowedByEnv", allowedByEnv);
        out.put("checkIntervalSec", 60);
        return out;
    }

    public Map<String, Object> set(boolean enabled) {
        bot.update("INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value, description) VALUES (?, ?, ?) "
                 + "ON DUPLICATE KEY UPDATE config_value = VALUES(config_value)",
                 BotSyncScheduler.SWITCH_KEY, enabled ? "Y" : "N",
                 "MES→챗봇 동기화 자동 실행 (Y/N) — 관리화면 동기화 스케줄에서 켜고 끈다");
        return get();
    }
}
