package com.mes.service.bot;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.context.request.RequestAttributes;
import org.springframework.web.context.request.RequestContextHolder;

import com.mes.dao.bot.BotAdmUserFacilityDao;

/**
 * 사용자별 볼 수 있는 설비(2026-12-07) — bot_adm_user_facility.
 *
 * <ul>
 *   <li>메인관리자(등급 3)는 항상 전체</li>
 *   <li>그 외: 지정한 설비가 없으면 전체, 있으면 그 설비만</li>
 *   <li>표가 아직 없으면(SQL 적용 전) 막지 않고 전체로 본다</li>
 * </ul>
 * 챗봇 위젯(Python app/core/user_facility.py)도 같은 기준이다.
 */
@Service
public class BotFacilityScope {

    private static final Logger log = LoggerFactory.getLogger(BotFacilityScope.class);

    @Autowired
    private BotAdmUserFacilityDao dao;

    /** 모두가 같이 쓰는 가상 설비 — 조회 목록에는 남기고 고치기는 막는다 */
    public static final String COMMON = "COMMON";

    /**
     * 설비가 정해진 사용자의 범위 (2026-12-07).
     *
     * @param facs       볼 수 있는 설비
     * @param plcIds     그 설비에 딸린 PLC id (bot_adm_plc.fac_code 또는 bot_adm_plc_facility)
     * @param plcCodes   같은 PLC 의 plc_code
     * @param srcs       그 설비의 데이터 출처(src_db) — 설비 매핑·동기화 설정 기준, 고치기 가능
     * @param schemas    그 출처의 스키마 이름(src_db, db_schema, db_name) — 기준데이터관리용
     * @param globalSrcs 설비 하나에 매이지 않는 공용 출처(수집기·PLC 게이트웨이) — 조회만
     */
    public record Scope(Set<String> facs, Set<Long> plcIds, Set<String> plcCodes, Set<String> srcs,
                        Set<String> schemas, Set<String> globalSrcs) {

        public boolean fac(String c, boolean write) {
            if (c == null || c.isBlank()) return true;
            return facs.contains(c) || (!write && COMMON.equals(c));
        }

        public boolean plcId(Object id) {
            if (id == null || String.valueOf(id).isBlank()) return true;
            try {
                return plcIds.contains(Long.valueOf(String.valueOf(id).trim()));
            } catch (NumberFormatException e) {
                return false;
            }
        }

        public boolean plcCode(String c) {
            return c == null || c.isBlank() || plcCodes.contains(c);
        }

        public boolean src(String s, boolean write) {
            if (s == null || s.isBlank()) return true;
            return srcs.contains(s) || (!write && globalSrcs.contains(s));
        }

        public boolean schema(String s) {
            return s == null || s.isBlank() || schemas.contains(s);
        }
    }

    private static final String REQ_ATTR = BotFacilityScope.class.getName() + ".scope";
    private static final Scope NONE = new Scope(Set.of(), Set.of(), Set.of(), Set.of(), Set.of(), Set.of());

    /** 이 사람의 범위. null = 제한 없음. 한 요청 안에서는 한 번만 계산한다. */
    public Scope scope(String loginId) {
        RequestAttributes ra = RequestContextHolder.getRequestAttributes();
        String key = REQ_ATTR + ":" + loginId;
        if (ra != null) {
            Object cached = ra.getAttribute(key, RequestAttributes.SCOPE_REQUEST);
            if (cached != null) return cached == NONE ? null : (Scope) cached;
        }
        Scope s = computeScope(loginId);
        if (ra != null) ra.setAttribute(key, s == null ? NONE : s, RequestAttributes.SCOPE_REQUEST);
        return s;
    }

    private Scope computeScope(String loginId) {
        Set<String> facs = computeAllowed(loginId);
        if (facs == null) return null;
        Set<Long> plcIds = new LinkedHashSet<>();
        Set<String> plcCodes = new LinkedHashSet<>();
        Set<String> srcs = new LinkedHashSet<>();
        Set<String> schemas = new LinkedHashSet<>();
        Set<String> globals = new LinkedHashSet<>();
        try {
            for (Map<String, Object> r : dao.getPlcsOfFacilities(facs)) {
                if (r.get("id") != null) plcIds.add(((Number) r.get("id")).longValue());
                if (r.get("plcCode") != null) plcCodes.add(r.get("plcCode").toString());
            }
            srcs.addAll(dao.getSourcesOfFacilities(facs));
            schemas.addAll(srcs);
            if (!srcs.isEmpty()) schemas.addAll(dao.getSchemasOfSources(srcs));
            globals.addAll(dao.getGlobalSources());
        } catch (Exception e) {
            log.warn("[FAC-SCOPE] PLC·출처 범위 조회 실패(설비만 적용): {}", e.getMessage());
        }
        return new Scope(Set.copyOf(facs), Set.copyOf(plcIds), Set.copyOf(plcCodes), Set.copyOf(srcs),
                Set.copyOf(schemas), Set.copyOf(globals));
    }

    /** 볼 수 있는 설비 코드. null = 제한 없음(전체). */
    public Set<String> allowed(String loginId) {
        Scope s = scope(loginId);
        return s == null ? null : s.facs();
    }

    /** PLC id 를 볼 수 있는가 */
    public boolean allowsPlcId(String loginId, Object plcId) {
        Scope s = scope(loginId);
        return s == null || s.plcId(plcId);
    }

    private Set<String> computeAllowed(String loginId) {
        if (loginId == null || loginId.isBlank()) return null;

        List<Map<String, Object>> rows;
        try {
            rows = dao.getScopeByLoginId(loginId);
        } catch (Exception e) {
            log.warn("[FAC-SCOPE] 설비 제한 조회 실패(전체로 봄): {}", e.getMessage());
            return null;
        }
        if (rows == null || rows.isEmpty()) return null;
        if ("3".equals(String.valueOf(rows.get(0).get("gradeCode")))) return null;
        Set<String> codes = new LinkedHashSet<>();
        for (Map<String, Object> r : rows) {
            Object c = r.get("facCode");
            if (c != null && !c.toString().isBlank()) codes.add(c.toString());
        }
        return codes.isEmpty() ? null : codes;
    }

    /** 이 설비를 볼 수 있는가. 설비코드가 비어 있으면 true(조건 없음). */
    public boolean allows(String loginId, String facCode) {
        if (facCode == null || facCode.isBlank()) return true;
        Set<String> a = allowed(loginId);
        return a == null || a.contains(facCode);
    }

    /** 제한이 있는 사람인가 */
    public boolean isRestricted(String loginId) {
        return allowed(loginId) != null;
    }

    /** 목록에서 볼 수 있는 설비의 행만 남긴다. key = 행의 설비코드 키(fac_code / facCode). */
    public List<Map<String, Object>> filter(String loginId, List<Map<String, Object>> rows, String key) {
        Set<String> a = allowed(loginId);
        if (a == null || rows == null) return rows;
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> r : rows) {
            Object c = r.get(key);
            if (c != null && a.contains(c.toString())) out.add(r);
        }
        return out;
    }

    /** Python 응답 안의 목록(body[listKey])을 걸러 준다. 목록이 아니면 그대로. */
    @SuppressWarnings("unchecked")
    public void filterIn(String loginId, Map<String, Object> body, String listKey, String key) {
        if (body == null || !(body.get(listKey) instanceof List<?> list)) return;
        Set<String> a = allowed(loginId);
        if (a == null) return;
        List<Object> out = new ArrayList<>();
        for (Object o : list) {
            if (o instanceof Map<?, ?> m && m.get(key) != null && a.contains(m.get(key).toString())) out.add(o);
        }
        ((Map<String, Object>) body).put(listKey, out);
    }

    /** 설비 관리 화면 행(id)의 설비를 볼 수 있는가 — 없는 id 면 true(뒤에서 0건 처리) */
    public boolean allowsFacilityId(String loginId, Long id) {
        if (id == null || !isRestricted(loginId)) return true;
        return allows(loginId, dao.getFacCodeOfFacility(id));
    }

    public boolean allowsFacilityCommentId(String loginId, Long id) {
        if (id == null || !isRestricted(loginId)) return true;
        return allows(loginId, dao.getFacCodeOfFacilityComment(id));
    }

    // ===== 사용자 관리 화면(메인관리자만) =====

    public List<String> getFacCodes(Long userId) {
        return dao.getFacCodesByUserId(userId);
    }

    /** 지정 설비를 통째로 바꾼다. 빈 목록 = 전체. */
    @Transactional("botTransactionManager")
    public void saveFacCodes(Long userId, Collection<String> facCodes, String actor) {
        dao.deleteByUserId(userId);
        List<String> codes = new ArrayList<>();
        if (facCodes != null) {
            for (String c : facCodes) {
                if (c != null && !c.isBlank() && !codes.contains(c.trim())) codes.add(c.trim());
            }
        }
        if (!codes.isEmpty()) dao.insertFacCodes(userId, codes, actor);
    }
}
