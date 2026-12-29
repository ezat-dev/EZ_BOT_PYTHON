package com.mes.common.session;

import java.util.List;

/**
 * EZ BOT 관리 API(/bot/**) 의 "어떤 URL에 어떤 화면 권한이 필요한가" 규칙 — 판정 재료만 만들고 DB는 보지 않는다
 * (2026-10-25, E 보안 정리). 실제 판정은 {@link BotAuthInterceptor}가 bot_adm_permission 으로 한다.
 *
 * <ul>
 *   <li>동작은 URL 끝 접미사로 정한다: Q_S=read, Q_I=create, Q_U=update, Q_D=delete, P_*=update.
 *       접미사가 없으면 GET=read, DELETE=delete, 끝이 add/insert/import=create, delete/drop/remove=delete, 그 외=update.
 *       (POST로 조회하는 /bot/adm/config/list/Q_S 같은 것도 read가 된다)</li>
 *   <li>규칙은 가장 긴 접두사가 이긴다. resources 중 하나라도 그 동작이 허용되면 통과(화면끼리 같은 API를 빌려 쓰는 경우).</li>
 *   <li>readOpen=true 면 조회는 "관리 화면 사용자"(메인관리자 또는 관리 메뉴 조회 권한이 하나라도 있는 사람)에게 열어 둔다
 *       — 설비/공통코드 드롭다운처럼 여러 화면이 같이 쓰는 목록 때문이다. 대화이력·사용자 등 민감한 것은 닫는다.</li>
 *   <li>규칙이 없는 URL은 메인관리자만(기본 거부).</li>
 * </ul>
 */
public final class BotAccessRules {

    public enum Action { READ, CREATE, UPDATE, DELETE }

    /** 판정 없이 통과(로그인 확인 전) — 로그인 정보 조회, 테스트 로그인(운영 전 유지 요청, 2026-10-25) */
    private static final List<String> PUBLIC_PATHS = List.of("/bot/main/me", "/bot/test/");

    /** 컨트롤러/서비스가 직접 자격을 검사하는 곳 — 여기서는 "관리 화면 사용자"인지만 본다 */
    private static final List<String> SELF_CHECKED = List.of("/bot/adm/permission");

    public record Rule(String prefix, List<String> resources, boolean readOpen) {
    }

    private static final List<Rule> RULES = List.of(
        rule("/bot/mst/facility", true, "sidebar.mst_facility"),
        rule("/bot/mst/plcFacility", false, "sidebar.mst_plc_facility"),
        rule("/bot/mst/pattern", true, "sidebar.mst_pattern"),
        rule("/bot/mst/product", true, "sidebar.mst_product"),
        rule("/bot/mst/corp", true, "sidebar.mst_corp"),
        rule("/bot/mst/techin", true, "sidebar.mst_techin"),
        rule("/bot/mst/alarm", true, "sidebar.mst_alarm"),
        // 매뉴얼 관리(분류 관리)·보전이력(추가 설비)도 공통코드를 고친다
        rule("/bot/mst/commCode", true, "sidebar.mst_comm_code", "sidebar.adm_manual", "sidebar.adm_maintenance_history"),
        rule("/bot/mst/user", false, "sidebar.mst_user"),
        rule("/bot/adm/chatlog", false, "sidebar.adm_chatlog"),
        rule("/bot/adm/inspectionReport", false, "sidebar.adm_inspection_report"),
        rule("/bot/adm/maintenanceHistory", false, "sidebar.adm_maintenance_history"),
        rule("/bot/adm/maintenanceIndex", false, "sidebar.adm_maintenance_history"),
        rule("/bot/adm/config", false, "sys_settings.notify"),
        // 시스템 설정 탭별 권한 — 소스 목록(비밀번호 없음)은 매핑/설정 화면 드롭다운이 같이 쓴다
        rule("/bot/adm/sys/source", true, "sys_settings.db"),
        rule("/bot/adm/sys/mapping/sources", true, "sys_settings.db"),
        rule("/bot/adm/sys/mapping/list", true, "sidebar.sys_mapping"),
        rule("/bot/adm/sys/mapping", false, "sidebar.sys_mapping"),
        rule("/bot/adm/sys/sync", false, "sys_settings.sync", "sidebar.sys_mapping"),
        rule("/bot/adm/sys/facmap", true, "sys_settings.mapping"),
        // 기준데이터관리(101 예시 MES 표 직접 수정) — 컨트롤러가 로그인·권한을 다시 확인한다
        rule("/bot/adm/sys/baseData", false, "sidebar.sys_base_data"),
        // I/O 마스터(bot_adm_plc_io_point) — 조회는 관리 화면 사용자에게 열고, 고치기는 I/O 마스터 관리 권한
        rule("/bot/adm/plc/io", true, "sidebar.plc_io_point"),
        // 신호 "ON일 때 의미" — 컨트롤러가 로그인·권한을 다시 확인한다
        rule("/bot/adm/plc/signal", false, "sidebar.plc_signal_meaning"),
        // 알람 예상 규칙(② 값 추세) — 컨트롤러가 로그인·권한을 다시 확인한다
        rule("/bot/adm/plc/alarmRule", false, "sidebar.plc_alarm_rule"),
        rule("/bot/adm/plc/banner", false, "sidebar.plc_banner", "sidebar.plc_alarm_plan"),
        rule("/bot/adm/plc/sim", false, "sidebar.plc_sim", "sidebar.plc_alarm_plan"),
        // 온도 주소 관리(수집기 temp_point 표) — 컨트롤러가 로그인·권한을 다시 확인한다
        rule("/bot/adm/plc/tempPoint", false, "sidebar.plc_temp_point", "sidebar.plc_alarm_plan"),
        // 알람 관리(우선순위·횟수, 발생 달력) — 컨트롤러가 로그인·권한을 다시 확인한다
        rule("/bot/adm/plc/alarmPlan", false, "sidebar.plc_alarm_plan"),
        // 2026-12-07 알람 관리 한 화면으로 합침 — 알람 이력·온도 주소·시뮬레이터 API 는 각자 권한 또는 알람 관리 권한.
        // 알람테스트(패턴·설비·경도)·범위↔온도 주소 짝 — 컨트롤러가 로그인·권한·설비 범위를 다시 확인한다
        rule("/bot/adm/plc/alarmTest", false, "sidebar.plc_alarm_plan"),
        // 추론모델관리(격리/랜덤/부스팅) — 컨트롤러가 로그인·권한을 다시 확인한다 (2026-12-21)
        rule("/bot/adm/ai/model", false, "sidebar.ai_model"),
        // 감지 모델(규칙/추세/격리) 운영 — 같은 권한 키, 컨트롤러가 로그인·권한을 다시 확인한다 (2026-12-23)
        rule("/bot/adm/det", false, "sidebar.ai_model"),
        // 비가동 이력(2026-12-29 파트 5) — 모델 관리와 따로 입력 권한, 컨트롤러가 로그인·권한을 다시 확인한다
        rule("/bot/adm/downtime", false, "sidebar.det_downtime"),
        rule("/bot/adm/plc", true, "sidebar.plc_ladder", "sidebar.plc_manage", "sidebar.plc_instruction"),
        rule("/bot/sys/schemaColumnComment", true, "sidebar.sys_schema_comment"),
        rule("/bot/sys/schema", true, "sidebar.sys_schema", "sidebar.sys_schema_comment")
    );

    private BotAccessRules() {
    }

    private static Rule rule(String prefix, boolean readOpen, String... resources) {
        return new Rule(prefix, List.of(resources), readOpen);
    }

    public static boolean isPublic(String path) {
        return PUBLIC_PATHS.stream().anyMatch(p -> p.endsWith("/") ? path.startsWith(p) : path.equals(p));
    }

    public static boolean isSelfChecked(String path) {
        return SELF_CHECKED.stream().anyMatch(p -> matches(path, p));
    }

    /** 가장 긴 접두사 규칙. 없으면 null(메인관리자만). */
    public static Rule ruleFor(String path) {
        Rule best = null;
        for (Rule r : RULES) {
            if (matches(path, r.prefix()) && (best == null || r.prefix().length() > best.prefix().length())) {
                best = r;
            }
        }
        return best;
    }

    public static Action actionOf(String method, String path) {
        // 접속 테스트는 조회 접미사지만 임의 호스트로 접속을 시도하므로 수정 권한으로 본다
        if (path.startsWith("/bot/adm/sys/source/conn/test")) return Action.UPDATE;
        String last = path.substring(path.lastIndexOf('/') + 1);
        if (last.equals("Q_S")) return Action.READ;
        if (last.equals("Q_I")) return Action.CREATE;
        if (last.equals("Q_U")) return Action.UPDATE;
        if (last.equals("Q_D")) return Action.DELETE;
        if (last.startsWith("P_")) return Action.UPDATE;
        if ("GET".equalsIgnoreCase(method)) return Action.READ;
        if ("DELETE".equalsIgnoreCase(method)) return Action.DELETE;
        // 접미사 규칙을 안 쓰는 화면(공통코드·스키마·보전이력 등)의 동사형 URL
        if (last.equals("add") || last.equals("insert") || last.equals("import")) return Action.CREATE;
        if (last.equals("delete") || last.equals("drop") || last.equals("remove")) return Action.DELETE;
        return Action.UPDATE;
    }

    /** bot_adm_permission 동작 이름(read/create/update/delete) */
    public static String permAction(Action a) {
        return a.name().toLowerCase();
    }

    /** 관리 메뉴 권한 키인가 — "관리 화면 사용자" 판정에 쓴다(chat.* 은 챗봇 위젯 권한이라 제외) */
    public static boolean isAdminMenuKey(String resourceKey) {
        return resourceKey != null && (resourceKey.startsWith("sidebar.") || resourceKey.startsWith("sys_settings."));
    }

    private static boolean matches(String path, String prefix) {
        return path.equals(prefix) || path.startsWith(prefix + "/");
    }
}
