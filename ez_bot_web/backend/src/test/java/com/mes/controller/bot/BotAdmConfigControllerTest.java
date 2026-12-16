package com.mes.controller.bot;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

/** 알람 매뉴얼 캐시 키 — Python db_query._alarm_cache_key("".join(alarm_nm.split()))와 같아야 한다 */
class BotAdmConfigControllerTest {

    @Test
    void cacheKeyRemovesAllWhitespace() {
        assertEquals("온도상한이상", BotAdmConfigController.alarmCacheKey("온도 상한이상"));
        assertEquals("온도상한이상", BotAdmConfigController.alarmCacheKey(" 온도상한 이상 "));
        assertEquals("히터과부하경고", BotAdmConfigController.alarmCacheKey("히터\t과부하\n경고"));
        assertEquals("AL003", BotAdmConfigController.alarmCacheKey("AL　003"));   // 전각 공백
        assertEquals("AL003", BotAdmConfigController.alarmCacheKey("AL 003"));   // NBSP
    }
}
