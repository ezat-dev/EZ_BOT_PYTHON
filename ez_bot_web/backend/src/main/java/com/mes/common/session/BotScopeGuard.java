package com.mes.common.session;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.BeanWrapperImpl;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import com.mes.common.response.ApiResponse;
import com.mes.dao.bot.BotAdmUserFacilityDao;
import com.mes.service.bot.BotFacilityScope.Scope;

import jakarta.servlet.http.HttpServletRequest;

/**
 * 설비가 정해진 사용자(bot_adm_user_facility)의 관리 API 범위 검사 — 한곳에 모았다 (2026-12-07).
 *
 * <ul>
 *   <li>요청 파라미터·본문의 설비(facCode/fac_code), PLC(plcId/plc_id/plcIds, plcCode/plc_code),
 *       데이터 출처(srcDb/src_db) — 범위 밖이면 거부. 출처는 공용(수집기·PLC 게이트웨이)을 조회만 허용.</li>
 *   <li>id 로 고치는 API — {@link #ID_RULES} 의 표에서 그 행의 설비(또는 PLC)를 찾아 확인</li>
 *   <li>응답 — 목록의 행 중 범위 밖 설비·PLC·출처 행을 뺀다({@link #RESPONSE_SKIP} 경로는 그대로 — 공용 기준정보)</li>
 * </ul>
 * 메인관리자·설비 미지정 사용자는 여기까지 오지 않는다(scope == null).
 */
@Component
public class BotScopeGuard {

    private static final Logger log = LoggerFactory.getLogger(BotScopeGuard.class);

    public static final String DENIED = "이 설비(또는 PLC·데이터 출처)를 볼 수 있는 권한이 없습니다.";

    private static final String[] FAC_KEYS = { "facCode", "fac_code" };
    private static final String[] PLC_ID_KEYS = { "plcId", "plc_id" };
    private static final String[] PLC_CODE_KEYS = { "plcCode", "plc_code" };
    private static final String[] SRC_KEYS = { "srcDb", "src_db" };

    /** 기준데이터관리 — schema 파라미터·본문·응답 행은 자기 출처의 스키마만 */
    private static final String BASE_DATA = "/bot/adm/sys/baseData";

    /** 응답을 거르지 않는 곳 — 공용 기준정보(제품·거래처·설비기준·알람 마스터·공통코드), 내 정보 */
    private static final List<String> RESPONSE_SKIP = List.of(
        "/bot/main/", "/bot/test/", "/bot/mst/product", "/bot/mst/corp", "/bot/mst/techin",
        "/bot/mst/alarm", "/bot/mst/commCode", "/bot/adm/faq", "/bot/mst/user");

    /** 설비가 정해진 사용자가 못 쓰는 곳 — 모든 설비에 걸리는 설정, 새 출처 만들기 */
    private static final List<String> RESTRICTED_DENY = List.of(
        "/bot/adm/sys/sync/switch/Q_U", "/bot/adm/sys/mapping/sources/Q_I");

    private enum IdMode { FAC, PLC, PLC_CATEGORY }

    private record IdRule(String table, IdMode mode) {
    }

    /** id 로 행을 고치는/여는 API → 그 행의 설비를 찾는 표. 표 이름은 이 고정 목록에서만 SQL 에 들어간다. */
    private static final Map<String, IdRule> ID_RULES = new LinkedHashMap<>();
    static {
        fac("bot_mst_facility", "/bot/mst/facility/save/Q_U", "/bot/mst/facility/save/Q_D");
        fac("bot_mst_facility_comment", "/bot/mst/facility/comment/save/Q_U", "/bot/mst/facility/comment/delete/Q_D");
        fac("bot_mst_pattern", "/bot/mst/pattern/save/Q_U", "/bot/mst/pattern/save/Q_D", "/bot/mst/pattern/detail/Q_S");
        fac("bot_mst_pattern_comment", "/bot/mst/pattern/comment/save/Q_U", "/bot/mst/pattern/comment/delete/Q_D");
        fac("bot_adm_mapping", "/bot/adm/sys/mapping/delete/Q_D", "/bot/adm/sys/mapping/save/Q_I");
        fac("bot_adm_mapping_fac", "/bot/adm/sys/facmap/update/Q_U", "/bot/adm/sys/facmap/delete/Q_D");
        fac("bot_adm_maintenance_history", "/bot/adm/maintenanceHistory/save/Q_U", "/bot/adm/maintenanceHistory/save/Q_D");
        fac("bot_adm_maintenance_index", "/bot/adm/maintenanceIndex/detail/Q_S", "/bot/adm/maintenanceIndex/save/Q_U",
            "/bot/adm/maintenanceIndex/rename/Q_U", "/bot/adm/maintenanceIndex/save/Q_D", "/bot/adm/maintenanceIndex/move/Q_U");
        fac("bot_adm_inspection_report", "/bot/adm/inspectionReport/save", "/bot/adm/inspectionReport/delete");
        for (String p : new String[] { "/bot/adm/plc/save/Q_U", "/bot/adm/plc/save/Q_D", "/bot/adm/plc/delete/Q_D",
                                       "/bot/adm/plc/delete/summary/Q_S" }) {
            ID_RULES.put(p, new IdRule(null, IdMode.PLC));
        }
        ID_RULES.put("/bot/adm/plc/category/content/Q_S", new IdRule(null, IdMode.PLC_CATEGORY));
    }

    private static void fac(String table, String... paths) {
        for (String p : paths) ID_RULES.put(p, new IdRule(table, IdMode.FAC));
    }

    /** 챗봇 테이블관리상세 — tableName 파라미터의 *_comment 표(id 로 수정·삭제) */
    private static final String SCHEMA_COMMENT = "/bot/sys/schemaColumnComment/";
    private static final Pattern SAFE_TABLE = Pattern.compile("^bot_[a-z0-9_]+$");

    @Autowired
    private BotAdmUserFacilityDao dao;

    // ===================================================================== 요청

    /** 요청 파라미터(쿼리·form) 검사. 거부면 문구, 통과면 null. */
    public String checkParams(HttpServletRequest req, String path, boolean write, Scope s) {
        if (RESTRICTED_DENY.contains(path)) return "모든 설비에 걸리는 설정은 설비가 정해진 사용자가 바꿀 수 없습니다.";
        for (String k : FAC_KEYS) {
            for (String v : values(req, k)) if (!s.fac(v, write)) return DENIED;
        }
        for (String k : PLC_ID_KEYS) {
            for (String v : values(req, k)) if (!s.plcId(v)) return DENIED;
        }
        for (String v : values(req, "plcIds")) if (!s.plcId(v)) return DENIED;
        for (String k : PLC_CODE_KEYS) {
            for (String v : values(req, k)) if (!s.plcCode(v)) return DENIED;
        }
        for (String k : SRC_KEYS) {
            for (String v : values(req, k)) if (!s.src(v, write)) return DENIED;
        }
        if (path.startsWith(BASE_DATA)) {
            for (String v : values(req, "schema")) if (!s.schema(v)) return DENIED;
        }
        String id = req.getParameter("id");
        if (id != null && !id.isBlank() && !idAllowed(req, path, id, write, s)) return DENIED;
        return null;
    }

    /** 요청 본문 검사(Map·List·도메인 객체, 안쪽 목록까지). 거부면 문구, 통과면 null. */
    public String checkBody(Object body, HttpServletRequest req, String path, boolean write, Scope s) {
        String m = walkBody(body, path, write, s, 0);
        if (m != null) return m;
        Object id = topLevel(body, "id");
        if (id != null && !String.valueOf(id).isBlank() && !idAllowed(req, path, String.valueOf(id), write, s)) return DENIED;
        // 본문이 목록이면(매핑 저장 등) 행마다 id 확인
        if (body instanceof Collection<?> c) {
            for (Object o : c) {
                Object rid = topLevel(o, "id");
                if (rid != null && !String.valueOf(rid).isBlank() && !idAllowed(req, path, String.valueOf(rid), write, s)) return DENIED;
            }
        }
        return null;
    }

    private String walkBody(Object o, String path, boolean write, Scope s, int depth) {
        if (o == null || depth > 4) return null;
        if (o instanceof Map<?, ?> m) {
            for (Map.Entry<?, ?> e : m.entrySet()) {
                String m2 = checkKey(String.valueOf(e.getKey()), e.getValue(), path, write, s);
                if (m2 != null) return m2;
                if (e.getValue() instanceof Map<?, ?> || e.getValue() instanceof Collection<?>) {
                    m2 = walkBody(e.getValue(), path, write, s, depth + 1);
                    if (m2 != null) return m2;
                }
            }
            return null;
        }
        if (o instanceof Collection<?> c) {
            for (Object x : c) {
                String m2 = walkBody(x, path, write, s, depth + 1);
                if (m2 != null) return m2;
            }
            return null;
        }
        if (o instanceof String || o instanceof Number || o instanceof Boolean || o.getClass().isArray()) return null;
        // 도메인 객체(BotMstPattern 등) — 같은 이름의 속성만 본다
        try {
            BeanWrapperImpl bw = new BeanWrapperImpl(o);
            for (String k : allKeys(path)) {
                if (bw.isReadableProperty(k)) {
                    String m2 = checkKey(k, bw.getPropertyValue(k), path, write, s);
                    if (m2 != null) return m2;
                }
            }
        } catch (Exception e) {
            log.debug("[SCOPE] 본문 속성 읽기 건너뜀: {}", e.getMessage());
        }
        return null;
    }

    private static List<String> allKeys(String path) {
        List<String> keys = new ArrayList<>(List.of(FAC_KEYS));
        keys.addAll(List.of(PLC_ID_KEYS));
        keys.addAll(List.of(PLC_CODE_KEYS));
        keys.addAll(List.of(SRC_KEYS));
        keys.add("plcIds");
        if (path.startsWith(BASE_DATA)) keys.add("schema");
        return keys;
    }

    private String checkKey(String k, Object v, String path, boolean write, Scope s) {
        if (v == null) return null;
        if (v instanceof Collection<?> c && (k.equals("plcIds") || k.equals("facCodes"))) {
            for (Object x : c) {
                if (k.equals("plcIds") && !s.plcId(x)) return DENIED;
                if (k.equals("facCodes") && x != null && !s.fac(String.valueOf(x), true)) return DENIED;
            }
            return null;
        }
        if (v instanceof Map<?, ?> || v instanceof Collection<?>) return null;
        String sv = String.valueOf(v);
        for (String f : FAC_KEYS) if (f.equals(k) && !s.fac(sv, write)) return DENIED;
        for (String f : PLC_ID_KEYS) if (f.equals(k) && !s.plcId(sv)) return DENIED;
        for (String f : PLC_CODE_KEYS) if (f.equals(k) && !s.plcCode(sv)) return DENIED;
        for (String f : SRC_KEYS) if (f.equals(k) && !s.src(sv, write)) return DENIED;
        if (k.equals("schema") && path.startsWith(BASE_DATA) && !s.schema(sv)) return DENIED;
        return null;
    }

    private static Object topLevel(Object body, String key) {
        if (body instanceof Map<?, ?> m) return m.get(key);
        if (body == null || body instanceof Collection<?> || body instanceof String) return null;
        try {
            BeanWrapperImpl bw = new BeanWrapperImpl(body);
            return bw.isReadableProperty(key) ? bw.getPropertyValue(key) : null;
        } catch (Exception e) {
            return null;
        }
    }

    /** id 로 여는·고치는 행이 범위 안인가 — 규칙이 없는 경로면 true */
    private boolean idAllowed(HttpServletRequest req, String path, String id, boolean write, Scope s) {
        Long lid;
        try {
            lid = Long.valueOf(id.trim());
        } catch (NumberFormatException e) {
            return true; // 숫자 id 가 아닌 곳은 이 규칙 대상이 아니다
        }
        try {
            if (path.startsWith(SCHEMA_COMMENT)) {
                String table = req.getParameter("tableName");
                if (table == null || !SAFE_TABLE.matcher(table).matches()) return true;
                try {
                    return s.fac(dao.getFacCodeOfRow(table, lid), true);
                } catch (Exception e) {
                    return true; // fac_code 칸이 없는 표 — 설비와 무관
                }
            }
            IdRule r = ID_RULES.get(path);
            if (r == null) return true;
            switch (r.mode()) {
                case PLC:
                    return s.plcId(lid);
                case PLC_CATEGORY:
                    Long plc = dao.getPlcIdOfCategory(lid);
                    return plc == null || s.plcId(plc);
                default:
                    String fac = dao.getFacCodeOfRow(r.table(), lid);
                    if (fac == null) return true; // 없는 행 — 뒤에서 0건
                    return s.fac(fac, write);
            }
        } catch (Exception e) {
            log.warn("[SCOPE] id 범위 확인 실패 path={} id={} — 거부: {}", path, id, e.getMessage());
            return false;
        }
    }

    private static List<String> values(HttpServletRequest req, String name) {
        String[] v = req.getParameterValues(name);
        if (v == null) return List.of();
        List<String> out = new ArrayList<>();
        for (String x : v) {
            if (x == null) continue;
            for (String part : x.split(",")) if (!part.isBlank()) out.add(part.trim());
        }
        return out;
    }

    // ===================================================================== 응답

    public boolean filtersResponse(String path) {
        return RESPONSE_SKIP.stream().noneMatch(path::startsWith);
    }

    /** 응답에서 범위 밖 행을 뺀 사본. ApiResponse 면 data 만 바꿔 새로 만든다. */
    public Object filterResponse(Object body, String path, Scope s) {
        if (body instanceof ApiResponse<?> ar) {
            if (!ar.isSuccess() || ar.getData() == null) return body;
            Object d = filterValue(ar.getData(), path, s, 0);
            return d == ar.getData() ? body : ApiResponse.success(d);
        }
        return filterValue(body, path, s, 0);
    }

    private Object filterValue(Object o, String path, Scope s, int depth) {
        if (o == null || depth > 6) return o;
        if (o instanceof List<?> list) {
            List<Object> out = new ArrayList<>(list.size());
            boolean changed = false;
            for (Object x : list) {
                if (x instanceof Map<?, ?> m && !rowAllowed(m, path, s)) {
                    changed = true;
                    continue;
                }
                Object fx = filterValue(x, path, s, depth + 1);
                if (fx != x) changed = true;
                out.add(fx);
            }
            return changed ? out : o;
        }
        if (o instanceof Map<?, ?> m) {
            Map<Object, Object> out = null;
            for (Map.Entry<?, ?> e : m.entrySet()) {
                Object v = e.getValue();
                Object fv = (v instanceof List<?> || v instanceof Map<?, ?>) ? filterValue(v, path, s, depth + 1) : v;
                if (fv != v) {
                    if (out == null) out = new LinkedHashMap<>(m);
                    out.put(e.getKey(), fv);
                }
            }
            return out == null ? o : out;
        }
        return o;
    }

    private static boolean rowAllowed(Map<?, ?> row, String path, Scope s) {
        for (String k : FAC_KEYS) {
            Object v = row.get(k);
            if (v != null && !s.fac(String.valueOf(v), false)) return false;
        }
        for (String k : PLC_ID_KEYS) {
            Object v = row.get(k);
            if (v != null && !s.plcId(v)) return false;
        }
        for (String k : PLC_CODE_KEYS) {
            Object v = row.get(k);
            if (v != null && !s.plcCode(String.valueOf(v))) return false;
        }
        for (String k : SRC_KEYS) {
            Object v = row.get(k);
            if (v != null && !s.src(String.valueOf(v), false)) return false;
        }
        if (path.startsWith(BASE_DATA)) {
            Object v = row.get("schema");
            if (v != null && !s.schema(String.valueOf(v))) return false;
        }
        return true;
    }
}
