package com.mes.common.session;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

import com.mes.common.session.BotAccessRules.Action;

class BotAccessRulesTest {

    @Test
    void publicPaths() {
        assertTrue(BotAccessRules.isPublic("/bot/main/me"));
        assertTrue(BotAccessRules.isPublic("/bot/test/login"));
        assertTrue(BotAccessRules.isPublic("/bot/test/logout"));
        assertFalse(BotAccessRules.isPublic("/bot/main/me2"));
        assertFalse(BotAccessRules.isPublic("/bot/mst/commCode/list/Q_S"));
    }

    @Test
    void actionFromSuffix() {
        assertEquals(Action.READ, BotAccessRules.actionOf("GET", "/bot/mst/corp/list/Q_S"));
        assertEquals(Action.READ, BotAccessRules.actionOf("POST", "/bot/adm/config/list/Q_S"));
        assertEquals(Action.CREATE, BotAccessRules.actionOf("POST", "/bot/mst/corp/save/Q_I"));
        assertEquals(Action.UPDATE, BotAccessRules.actionOf("POST", "/bot/mst/corp/save/Q_U"));
        assertEquals(Action.DELETE, BotAccessRules.actionOf("POST", "/bot/mst/corp/save/Q_D"));
        assertEquals(Action.UPDATE, BotAccessRules.actionOf("POST", "/bot/adm/sys/sync/execute/P_IU"));
        assertEquals(Action.READ, BotAccessRules.actionOf("GET", "/bot/adm/plc/ladder/view"));
        assertEquals(Action.UPDATE, BotAccessRules.actionOf("POST", "/bot/adm/plc/upload"));
        assertEquals(Action.UPDATE, BotAccessRules.actionOf("POST", "/bot/adm/sys/source/conn/test/Q_S"));
        assertEquals(Action.CREATE, BotAccessRules.actionOf("POST", "/bot/mst/commCode/codes/add"));
        assertEquals(Action.UPDATE, BotAccessRules.actionOf("POST", "/bot/mst/commCode/codes/modify"));
        assertEquals(Action.DELETE, BotAccessRules.actionOf("POST", "/bot/mst/commCode/codes/delete"));
        assertEquals(Action.DELETE, BotAccessRules.actionOf("POST", "/bot/sys/schema/columns/drop"));
        assertEquals(Action.CREATE, BotAccessRules.actionOf("POST", "/bot/adm/maintenanceHistory/import"));
        assertEquals(Action.DELETE, BotAccessRules.actionOf("DELETE", "/bot/adm/permission/templates/3"));
    }

    @Test
    void longestPrefixWins() {
        assertEquals("/bot/adm/sys/mapping/sources", BotAccessRules.ruleFor("/bot/adm/sys/mapping/sources/Q_S").prefix());
        assertEquals("/bot/adm/sys/mapping/list", BotAccessRules.ruleFor("/bot/adm/sys/mapping/list/Q_S").prefix());
        assertEquals("/bot/adm/sys/mapping", BotAccessRules.ruleFor("/bot/adm/sys/mapping/preview/Q_S").prefix());
        // 설비별 PLC는 설비 관리(/bot/mst/facility)와 따로 — 이름이 비슷해도 섞이지 않는다
        assertEquals("/bot/mst/plcFacility", BotAccessRules.ruleFor("/bot/mst/plcFacility/save/Q_U").prefix());
        assertEquals("/bot/mst/facility", BotAccessRules.ruleFor("/bot/mst/facility/list/Q_S").prefix());
        assertEquals("/bot/sys/schemaColumnComment", BotAccessRules.ruleFor("/bot/sys/schemaColumnComment/list/Q_S").prefix());
        assertEquals("/bot/sys/schema", BotAccessRules.ruleFor("/bot/sys/schema/list/Q_S").prefix());
        assertTrue(BotAccessRules.ruleFor("/bot/mst/commCode/code/add/Q_I").resources().contains("sidebar.adm_manual"));
        assertFalse(BotAccessRules.ruleFor("/bot/adm/chatlog/list/Q_S").readOpen());
        // 접두사 경계 — /bot/mst/userX 는 /bot/mst/user 규칙이 아니다
        assertNull(BotAccessRules.ruleFor("/bot/mst/userX/list/Q_S"));
        assertNull(BotAccessRules.ruleFor("/bot/unknown/Q_S"));
    }

    @Test
    void selfCheckedAndMenuKeys() {
        assertTrue(BotAccessRules.isSelfChecked("/bot/adm/permission/save"));
        assertFalse(BotAccessRules.isSelfChecked("/bot/adm/permissionX"));
        assertTrue(BotAccessRules.isAdminMenuKey("sidebar.adm_chatlog"));
        assertTrue(BotAccessRules.isAdminMenuKey("sys_settings.db"));
        assertFalse(BotAccessRules.isAdminMenuKey("chat.new_room"));
    }
}
