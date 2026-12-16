package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotAdmPlc;
import com.mes.domain.bot.BotAdmPlcInstruction;
import com.mes.domain.bot.BotAdmPlcLadderView;
import com.mes.domain.bot.BotAdmPlcUploadResult;

/** PLC 래더 조건트리 — PLC·명령 사전 관리, CSV 업로드/다시 파싱, 디바이스별 조건 조회. */
public interface BotAdmPlcService {

    // ===================== 명령 사전 =====================

    List<Map<String, Object>> getInstructionList(Map<String, Object> param);

    /** 명령 세트별 명령 수 */
    List<Map<String, Object>> getInstructionSets();

    /** 등록 — 역할·펄스·연산자·출력 종류 값을 검사한다. 같은 세트에 같은 명령이 있으면 거부. */
    void saveInstruction(BotAdmPlcInstruction domain);

    /** 수정 — 명령 세트·명령 이름은 바꾸지 않는다 */
    void updateInstruction(BotAdmPlcInstruction domain);

    /** 사용여부 토글 — {id, use_yn} */
    void toggleInstruction(BotAdmPlcInstruction domain);

    // ===================== PLC =====================

    /**
     * PLC 목록. param: facCode(그 설비에 연결된 PLC만 — bot_adm_plc_facility 기준), useYn, searchVal.
     * 각 행에 fac_codes(연결 설비 코드 배열)와 fac_names(설비명, 쉼표로 이은 문자열)가 붙는다.
     */
    List<Map<String, Object>> getPlcList(Map<String, Object> param);

    void savePlc(BotAdmPlc domain);

    void updatePlc(BotAdmPlc domain);

    void togglePlc(BotAdmPlc domain);

    /** 삭제하면 같이 지워지는 건수 — {category_count, output_count, comment_count, facility_count, io_doc_count} */
    Map<String, Object> getPlcDeleteSummary(Long id);

    /**
     * PLC 삭제 — 분류(원본 CSV 포함)·출력·조건 트리·코멘트·설비 연결이 FK CASCADE로 같이 지워지고,
     * 테스트 현재값(ez_scada.tb_plc_device_value)도 plc_code로 지운다. 되돌릴 수 없다.
     * I/O도면이 남아 있으면 지우지 않는다(파일·챗봇 지식은 Python이 지워야 해서 — I/O도면 화면에서 먼저 삭제).
     * @return 지운 것 요약(삭제 전 건수 + value_count)
     */
    Map<String, Object> deletePlc(Long id);

    // ===================== 설비별 PLC (기준관리) =====================

    /** 설비 목록 + 연결된 PLC 수·이름. param: useYn, searchVal */
    List<Map<String, Object>> getFacilityPlcSummary(Map<String, Object> param);

    /** 그 설비에 연결된 PLC(챗봇이 찾는 순서대로) */
    List<Map<String, Object>> getFacilityPlcs(String facCode);

    /** 그 설비의 PLC 연결을 plcIds(순서 그대로)로 바꾸고, 바뀐 PLC들의 I/O도면 대상 설비도 맞춘다 */
    void saveFacilityPlcs(String facCode, List<Long> plcIds, String loginId);

    List<Map<String, Object>> getCategoryList(Long plcId);

    /**
     * 업로드한 원본 CSV 보기 — { id, plc_id, category_code, category_name, file_name,
     *   preamble[], header[], rows[[...]], row_count, raw_csv }. 원본을 보관하지 않은 분류면 오류.
     */
    Map<String, Object> getCategoryContent(Long id);

    // ===================== 래더 =====================

    /**
     * 분류 하나의 CSV를 올린다 — 원본을 보관하고, PLC의 명령 사전으로 파싱해 그 분류의 출력을 통째로 바꾼다.
     * 분류가 없으면 만든다. 미등록 명령이 있어도 저장하고 결과에 알려 준다(해당 출력은 불완전 표시).
     */
    BotAdmPlcUploadResult upload(Long plcId, String categoryCode, String categoryName,
                                 String fileName, byte[] content, String loginId);

    /**
     * 보관한 원본 CSV를 지금 명령 사전으로 다시 파싱한다(명령을 등록한 뒤 쓰는 용도).
     * @param categoryId null이면 그 PLC의 원본이 있는 분류 전부
     */
    List<BotAdmPlcUploadResult> reparse(Long plcId, Long categoryId);

    /**
     * 래더 조회 화면의 디바이스 목록(출력이 있는 디바이스만).
     * @param multiCategory true면 두 개 이상의 분류에서 제어되는 디바이스만(추천 목록)
     * @param limit 최대 개수(1~1000)
     */
    List<Map<String, Object>> getLadderDevices(Long plcId, String searchVal, boolean multiCategory, int limit);

    /**
     * 디바이스의 출력별 조건 트리.
     * @param depth 0이면 접점에 expandable만 표시, 1 이상이면 그 깊이까지 하위 디바이스 트리를 붙인다(최대 5, 순환은 펼치지 않음)
     */
    BotAdmPlcLadderView.DeviceView getDeviceLadder(Long plcId, String device, int depth);

    // ===================== 현재값 (테스트: ez_scada.tb_plc_device_value) =====================

    /** 디바이스별 현재값 — 값이 없는 디바이스는 빠진다. 최대 500개. */
    Map<String, java.math.BigDecimal> getValues(Long plcId, List<String> devices);

    /** 테스트용 값 쓰기 */
    void saveValue(Long plcId, String device, java.math.BigDecimal value, String loginId);

    // ===================== 현재값 (실제 PLC: Python(ez_bot) 경유, 읽기 전용) =====================

    /**
     * 실제 PLC 현재값 — Python의 POST /api/plc/read 응답(ok, readAt, fromCache, retryAfterSec, state, message,
     * warnings, values …)을 그대로 돌려주고 skippedCount(상한 100개를 넘어 읽지 않은 수)를 붙인다.
     * Python이 503(통신 불안정·복구 중)이어도 본문(ok=false, 직전 값)을 그대로 돌려준다.
     * Python에 닿지 못하면 {@link com.mes.service.bot.impl.BotPlcPythonClient.UnavailableException}.
     */
    Map<String, Object> readPlcValues(Long plcId, List<String> devices, String loginId);

    // ===================== 이상현상(래더 진단) 설명 캐시 — 관리 =====================
    // 챗봇이 래더 진단 설명을 저장해 두는 테이블(bot_adm_plc_symptom_cache, Python이 쓰고 읽는다)을 관리 화면에서 보고 고친다.

    /** 목록 — device 를 비우면 그 PLC 전체. 각 행 output_exists=0 이면 래더가 바뀌어 없어진 출력 */
    List<Map<String, Object>> getSymptomList(Long plcId, String device);

    /** 설명 직접 수정 — 저장하면 source=ADMIN 이 되어 LLM이 덮어쓰지 않는다 */
    void saveSymptomAnswer(Long plcId, Long id, String answer, String loginId);

    /**
     * 삭제 — scope: "one"(id 하나) / "device"(그 디바이스 전부) / "orphans"(없어진 출력의 행) / "all"(그 PLC 전부).
     * @return 지운 행 수
     */
    int deleteSymptoms(Long plcId, String scope, Long id, String device, String loginId);

    // ===================== 코멘트 =====================

    List<Map<String, Object>> getCommentList(Long plcId, String searchVal, int limit);

    /** 코멘트 저장 — 비어 있으면 지운다 */
    void saveComment(Long plcId, String device, String comment, String loginId);

    /** 코멘트 CSV 업로드 → {total(파일의 코멘트 수), saved, skipped(형식이 맞지 않아 건너뛴 줄), commentCount(저장 후 PLC 전체)} */
    Map<String, Object> uploadComments(Long plcId, byte[] content, String loginId);
}
