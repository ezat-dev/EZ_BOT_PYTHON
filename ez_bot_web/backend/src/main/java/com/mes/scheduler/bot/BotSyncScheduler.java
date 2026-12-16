package com.mes.scheduler.bot;

import java.sql.Timestamp;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.mes.service.bot.BotAdmSysService;

/**
 * ✅ MES↔챗봇 동기화 자동스케줄 실행기 — ez_bot BotSyncScheduler를 그대로 옮긴 것.
 * - 5분마다 깨어나서, sync_config에 설정된 항목들 중 "주기(syncCycle 분)가 지난" 것만 골라 실행한다.
 * - syncCycle=0(수동)인 항목은 건너뛴다 — "실행" 버튼으로만 동작.
 * - 한 항목이 실패해도 나머지 항목 처리에 영향 안 주도록 항목별로 try-catch 처리.
 * MesApplication에 @EnableScheduling이 붙어 있어야 동작한다.
 *
 * 2026-11-29 변경
 *  - 켜고 끄기는 관리화면(동기화 스케줄)의 "자동 실행" 스위치 — bot_adm_config.SYNC_SCHEDULER_ENABLED = Y/N (기본 N).
 *    환경변수 BOT_SYNC_SCHEDULER_ENABLED=false 는 비상 정지(스위치와 상관없이 실행 안 함)로만 쓴다.
 *  - 1분마다 확인한다(주기를 1분 단위로 줄일 수 있게). 실제 실행은 "주기가 지난" 항목만.
 *  ⚠️ ez_bot(톰캣)이 같은 DB로 함께 돌고 있으면 동기화가 두 번 실행되므로 한쪽만 켜 둔다.
 */
@Component
public class BotSyncScheduler {

    public static final String SWITCH_KEY = "SYNC_SCHEDULER_ENABLED";

    @Autowired
    private BotAdmSysService botAdmSysService;

    @Autowired
    @Qualifier("botJdbcTemplate")
    private JdbcTemplate bot;

    @Value("${bot.sync.scheduler.enabled:true}")
    private boolean allowedByEnv;

    private static final long CHECK_INTERVAL_MS = 60 * 1000L;

    /** 관리화면 스위치 — 표가 없거나 값이 없으면 꺼짐 */
    private boolean switchOn() {
        try {
            List<String> v = bot.queryForList(
                "SELECT config_value FROM ez_bot_mes.bot_adm_config WHERE config_key = ?", String.class, SWITCH_KEY);
            return !v.isEmpty() && "Y".equalsIgnoreCase(String.valueOf(v.get(0)).trim());
        } catch (Exception e) {
            System.err.println("[SCHEDULER] 자동 실행 스위치 조회 실패 — 실행 안 함: " + e.getMessage());
            return false;
        }
    }

    @Scheduled(fixedDelay = CHECK_INTERVAL_MS, initialDelay = 30_000L)
    public void checkAndRunScheduledSync() {
        if (!allowedByEnv || !switchOn()) return;
        List<Map<String, Object>> schedules;
        try {
            schedules = botAdmSysService.getSyncScheduleList();
        } catch (Exception e) {
            System.err.println("[SCHEDULER] 스케줄 목록 조회 실패: " + e.getMessage());
            return;
        }
        if (schedules == null || schedules.isEmpty()) return;

        for (Map<String, Object> s : schedules) {
            try {
                processOne(s);
            } catch (Exception e) {
                // ✅ 한 항목이 실패해도 나머지는 계속 진행
                System.err.println("[SCHEDULER] 항목 처리 중 오류(건너뛰고 계속): " + e.getMessage());
            }
        }
    }

    private void processOne(Map<String, Object> s) {
        int syncCycle = toInt(s.get("syncCycle"), 0);
        if (syncCycle <= 0) return;  // 수동 설정이면 스킵

        String tgtTable = (String) s.get("tgtTable");
        String facCode  = (String) s.get("facCode");
        String srcDb    = (String) s.get("srcDb");

        LocalDateTime lastSyncAt = toLocalDateTime(s.get("lastSyncAt"));
        boolean due = (lastSyncAt == null)
            || Duration.between(lastSyncAt, LocalDateTime.now()).toMinutes() >= syncCycle;

        if (!due) return;

        System.out.println("[SCHEDULER] 자동 동기화 실행: tgtTable=" + tgtTable
            + ", facCode=" + facCode + ", srcDb=" + srcDb + ", 주기=" + syncCycle + "분"
            + (lastSyncAt == null ? " (최초 실행)" : ""));

        try {
            int count = botAdmSysService.executeSync(tgtTable, facCode, srcDb, "scheduler");
            System.out.println("[SCHEDULER] 완료: " + tgtTable + " " + count + "건");
        } catch (Exception e) {
            System.err.println("[SCHEDULER] 동기화 실패 (tgtTable=" + tgtTable + "): " + e.getMessage());
        }
    }

    private int toInt(Object v, int def) {
        if (v == null) return def;
        if (v instanceof Number) return ((Number) v).intValue();
        try { return Integer.parseInt(String.valueOf(v)); } catch (Exception e) { return def; }
    }

    private LocalDateTime toLocalDateTime(Object v) {
        if (v == null) return null;
        if (v instanceof Timestamp) return ((Timestamp) v).toLocalDateTime();
        if (v instanceof LocalDateTime) return (LocalDateTime) v;
        try {
            return LocalDateTime.parse(String.valueOf(v).replace(" ", "T"));
        } catch (Exception e) {
            System.err.println("[SCHEDULER] lastSyncAt 파싱 실패, null로 처리: " + v);
            return null;
        }
    }
}
