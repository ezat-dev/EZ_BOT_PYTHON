package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/**
 * 설비별 기능 출처 (bot_adm_fac_source, 2026-11-28).
 * 지금은 REALTIME(챗봇 "설비상태조회": 알람·온도)만 — SCADA_DB 출처 / 수집기(BIGDATA_API) / NONE(연결 없음).
 * Python(app/core/scada_status.py)이 이 표를 보고 설비마다 다른 곳에서 값을 읽는다.
 */
@Service
public class BotFacSourceService {

    public static final String FUNC_REALTIME = "REALTIME";
    public static final String NONE = "NONE";
    private static final Set<String> REALTIME_KINDS = Set.of(BotSourceRegistry.KIND_SCADA, BotSourceRegistry.KIND_BIGDATA);

    @Autowired
    @Qualifier("botJdbcTemplate")
    private JdbcTemplate bot;

    @Autowired
    private BotSourceRegistry sources;

    /** 설비 전체 + 지금 출처 → [{ fac_code, fac_name, src_db, src_label, source_kind, note, updated_at, updated_by }] */
    public List<Map<String, Object>> list() {
        return bot.queryForList(
            "SELECT f.fac_code, f.fac_name, fs.src_db, s.src_label, s.source_kind, fs.note, "
            + "       DATE_FORMAT(fs.updated_at, '%Y-%m-%d %H:%i') AS updated_at, fs.updated_by, "
            + "       (SELECT COUNT(*) FROM ez_bot_mes.bot_adm_scada_mapping m WHERE m.fac_code = f.fac_code AND m.use_yn = 'Y') AS folder_count, "
            + "       (SELECT COUNT(*) FROM ez_bot_mes.bot_adm_plc_facility pf JOIN ez_bot_mes.bot_adm_plc p ON p.id = pf.plc_id "
            + "         WHERE pf.fac_code = f.fac_code AND pf.use_yn = 'Y' AND p.value_source = 'BIGDATA') AS bigdata_plc_count "
            + "  FROM ez_bot_mes.bot_mst_facility f "
            + "  LEFT JOIN ez_bot_mes.bot_adm_fac_source fs ON fs.fac_code = f.fac_code AND fs.func_code = 'REALTIME' "
            + "  LEFT JOIN ez_bot_mes.bot_adm_source s ON s.src_db = fs.src_db "
            + " WHERE f.use_yn = 'Y' "          // 2026-12-08 설비관리 사용 설비만
            + " ORDER BY f.sort_order, f.fac_code");
    }

    /** 설비 하나의 실시간 출처 저장 — srcDb 가 비었거나 NONE 이면 "연결 없음" */
    public void save(String facCode, String srcDb, String note, String loginId) {
        if (facCode == null || facCode.isBlank()) throw new IllegalArgumentException("설비를 선택해주세요.");
        Integer fac = bot.queryForObject("SELECT COUNT(*) FROM ez_bot_mes.bot_mst_facility WHERE fac_code = ?", Integer.class, facCode);
        if (fac == null || fac == 0) throw new IllegalArgumentException("없는 설비입니다: " + facCode);
        String src = srcDb == null || srcDb.isBlank() ? NONE : srcDb.trim();
        if (!NONE.equals(src)) {
            if (!sources.exists(src)) throw new IllegalArgumentException("등록되지 않은 출처입니다: " + src);
            String kind = sources.kindOf(src);
            if (!REALTIME_KINDS.contains(kind)) {
                throw new IllegalArgumentException("설비상태조회 출처는 SCADA DB 또는 수집기여야 합니다 (" + src + " = " + kind + ")");
            }
        }
        bot.update("INSERT INTO ez_bot_mes.bot_adm_fac_source (fac_code, func_code, src_db, use_yn, note, updated_by) "
                 + "VALUES (?, 'REALTIME', ?, 'Y', ?, ?) "
                 + "ON DUPLICATE KEY UPDATE src_db = VALUES(src_db), note = VALUES(note), updated_by = VALUES(updated_by), use_yn = 'Y'",
                 facCode, src, note == null || note.isBlank() ? null : note.trim(), loginId);
    }
}
