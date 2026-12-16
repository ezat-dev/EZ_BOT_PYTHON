package com.mes.controller.bot;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;

/**
 * 챗봇 동작 설정(bot_adm_config) 조회/저장 전용 컨트롤러 — ez_bot BotAdmConfigController를 옮긴 것.
 * ── 지금은 "반복알람 매뉴얼 자동안내" 사용여부/기준건수 2개 + 알람별 개별 설정(bot_adm_alarm_config)을 다룬다.
 * ── 원본처럼 botJdbcTemplate으로 SQL을 직접 실행한다. URL·메서드(전부 POST)는 원본 그대로다.
 *
 * <p>
 * 원본은 {success, data, rows, message} Map을 직접 돌려주고 예외를 잡아 success=false로 바꿨다.
 * 여기서는 다른 bot API와 같이 ApiResponse로 돌려주고, 예외는 BotExceptionHandler가 받는다.
 * list/Q_S의 data는 원본과 같은 {config_key: config_value} 맵이다(원본의 rows는 화면이 쓰지 않아 뺐다).
 * </p>
 */
@RestController
@RequestMapping("/bot/adm/config")
public class BotAdmConfigController {

    @Autowired
    @Qualifier("botJdbcTemplate")
    private JdbcTemplate botJdbcTemplate;

    /** 전체 설정값 조회 → { "REPEATED_ALARM_MANUAL_ENABLED": "Y", "REPEATED_ALARM_THRESHOLD": "3" } */
    @PostMapping("/list/Q_S")
    public ApiResponse<Map<String, String>> getConfigList() {
        List<Map<String, Object>> rows = botJdbcTemplate.queryForList(
            "SELECT config_key, config_value, description FROM ez_bot_mes.bot_adm_config"
        );
        Map<String, String> values = new HashMap<>();
        for (Map<String, Object> row : rows) {
            values.put(String.valueOf(row.get("config_key")), String.valueOf(row.get("config_value")));
        }
        return ApiResponse.success(values);
    }

    /** 설정값 저장 — { "REPEATED_ALARM_MANUAL_ENABLED": "Y", "REPEATED_ALARM_THRESHOLD": "5" } 형태로 받음 */
    @PostMapping("/save/Q_U")
    public ApiResponse<String> saveConfig(@RequestBody Map<String, String> param) {
        for (Map.Entry<String, String> entry : param.entrySet()) {
            botJdbcTemplate.update(
                "INSERT INTO ez_bot_mes.bot_adm_config (config_key, config_value) VALUES (?, ?) " +
                "ON DUPLICATE KEY UPDATE config_value = VALUES(config_value)",
                entry.getKey(), entry.getValue()
            );
        }
        return ApiResponse.success("저장되었습니다.");
    }

    /** ✅ 알람별 개별 설정 목록 조회 (설비별 필터링)
     *  선택한 설비(fac_code)의 bot_prc_alarm 발생 이력을 alarm_cd별로 모아서,
     *  개별 설정(bot_adm_alarm_config)이 있으면 그 값을, 없으면 use_yn/threshold를 NULL로 반환한다
     *  (NULL이면 화면에서 "전역 기본값 사용중"으로 표시하면 됨). */
    @PostMapping("/alarm/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getAlarmConfigList(@RequestBody Map<String, String> param) {
        String facCode = param.get("facCode");
        List<Map<String, Object>> rows = botJdbcTemplate.queryForList(
            "SELECT d.fac_code, d.alarm_cd, " +
            "       MAX(d.alarm_nm) AS alarm_nm, " +
            "       COUNT(*)        AS total_occurred, " +
            "       c.use_yn        AS use_yn, " +
            "       c.threshold     AS threshold " +
            "FROM ez_bot_mes.bot_prc_alarm d " +
            "LEFT JOIN ez_bot_mes.bot_adm_alarm_config c " +
            "       ON c.fac_code = d.fac_code AND c.alarm_cd = d.alarm_cd " +
            "WHERE d.alarm_cd IS NOT NULL AND d.fac_code = ? " +
            "GROUP BY d.fac_code, d.alarm_cd, c.use_yn, c.threshold " +
            "ORDER BY total_occurred DESC",
            facCode
        );
        return ApiResponse.success(rows);
    }

    /** ✅ 알람별 개별 설정 저장 — { "facCode":"2420M001", "alarm_cd":"AL003", "alarm_nm":"히터 과부하 경고", "use_yn":"Y", "threshold":5 } */
    @PostMapping("/alarm/save/Q_U")
    public ApiResponse<String> saveAlarmConfig(@RequestBody Map<String, Object> param) {
        botJdbcTemplate.update(
            "INSERT INTO ez_bot_mes.bot_adm_alarm_config (fac_code, alarm_cd, alarm_nm, use_yn, threshold) " +
            "VALUES (?, ?, ?, ?, ?) " +
            "ON DUPLICATE KEY UPDATE alarm_nm = VALUES(alarm_nm), " +
            "                        use_yn   = VALUES(use_yn), " +
            "                        threshold = VALUES(threshold)",
            param.get("facCode"), param.get("alarm_cd"), param.get("alarm_nm"),
            param.get("use_yn"), param.get("threshold")
        );
        return ApiResponse.success("저장되었습니다.");
    }

    // ===================== 알람별 매뉴얼 요약 캐시(bot_adm_alarm_manual_cache) =====================
    // 원래 화면이 Python(/api/adm/alarm-manual-cache)을 바로 불렀는데, Python은 누가 부르는지 알 수 없어
    // 삭제가 누구에게나 열려 있었다(2026-10-25 E 보안 정리). 이제 화면은 여기를 부르고, 권한은 /bot/** 검사
    // (sys_settings.notify)가 본다. 캐시 키는 Python _alarm_cache_key 와 같게 알람명의 공백을 모두 뺀 값이다.

    /** 설비의 캐시 목록 → [{ cache_key, alarm_nm, manual_summary, updated_at }] (Python 응답과 같은 모양) */
    @PostMapping("/alarm/manualCache/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getAlarmManualCacheList(@RequestBody Map<String, String> param) {
        return ApiResponse.success(botJdbcTemplate.queryForList(
            "SELECT cache_key, alarm_nm, manual_summary, updated_at FROM ez_bot_mes.bot_adm_alarm_manual_cache " +
            "WHERE fac_code = ? ORDER BY updated_at DESC",
            param.get("facCode")
        ));
    }

    /** 캐시 한 건 삭제 — 다음 조회 때 새로 만들어진다 */
    @PostMapping("/alarm/manualCache/delete/Q_D")
    public ApiResponse<Integer> deleteAlarmManualCache(@RequestBody Map<String, String> param) {
        String alarmNm = param.get("alarmNm");
        if (param.get("facCode") == null || alarmNm == null) {
            throw new IllegalArgumentException("facCode와 alarmNm이 필요합니다.");
        }
        int deleted = botJdbcTemplate.update(
            "DELETE FROM ez_bot_mes.bot_adm_alarm_manual_cache WHERE fac_code = ? AND cache_key = ?",
            param.get("facCode"), alarmCacheKey(alarmNm)
        );
        return ApiResponse.success(deleted);
    }

    /** Python db_query._alarm_cache_key 와 같은 규칙 — 공백 문자를 모두 뺀다 */
    static String alarmCacheKey(String alarmNm) {
        StringBuilder sb = new StringBuilder(alarmNm.length());
        alarmNm.codePoints()
            .filter(c -> !Character.isWhitespace(c) && !Character.isSpaceChar(c))
            .forEach(sb::appendCodePoint);
        return sb.toString();
    }

    /** ✅ 알람별 개별 설정 삭제 — 다시 전역 기본값을 따르게 하고 싶을 때 */
    @PostMapping("/alarm/delete/Q_D")
    public ApiResponse<Void> deleteAlarmConfig(@RequestBody Map<String, String> param) {
        botJdbcTemplate.update(
            "DELETE FROM ez_bot_mes.bot_adm_alarm_config WHERE fac_code = ? AND alarm_cd = ?",
            param.get("facCode"), param.get("alarm_cd")
        );
        return ApiResponse.success();
    }
}
