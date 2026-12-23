package com.mes.controller.bot;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.domain.bot.BotAdmSys;
import com.mes.service.bot.BotAdmSysService;
import com.mes.service.bot.impl.BotFacSourceService;

import jakarta.servlet.http.HttpSession;

/**
 * MES↔챗봇 연동 관리 / 시스템 설정(DB 접속·설비 매핑·동기화) API. URL은 ez_bot 시절 그대로다.
 * 예외는 BotExceptionHandler가 받으므로 여기서 try/catch 하지 않는다.
 * (원본의 /permission/check/Q_S는 옮기지 않았다 — 권한은 /bot/main/me의 perms로 판단한다.)
 */
@RestController
@RequestMapping("/bot/adm/sys")
public class BotAdmSysController {

    @Autowired
    private BotAdmSysService botAdmSysService;

    @Autowired
    private BotFacSourceService botFacSourceService;

    /* ══ 설비별 실시간(설비상태조회) 출처 — bot_adm_fac_source (2026-11-28) ══ */
    @GetMapping("/facsource/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getFacSourceList() {
        return ApiResponse.success(botFacSourceService.list());
    }

    /** {facCode, srcDb(비우거나 NONE이면 연결 없음), note} */
    @PostMapping("/facsource/save/Q_U")
    public ApiResponse<String> saveFacSource(@RequestBody Map<String, Object> body, HttpSession session) {
        botFacSourceService.save(str(body.get("facCode")), str(body.get("srcDb")), str(body.get("note")), empIdOrSystem(session));
        return ApiResponse.success("저장되었습니다.");
    }

    /* ══ 동기화 자동 실행 스위치 — bot_adm_config.SYNC_SCHEDULER_ENABLED (2026-11-29) ══ */
    @Autowired
    private com.mes.service.bot.impl.BotSyncSwitchService botSyncSwitchService;

    @GetMapping("/sync/switch/Q_S")
    public ApiResponse<Map<String, Object>> getSyncSwitch() {
        return ApiResponse.success(botSyncSwitchService.get());
    }

    /** {enabled: true|false} */
    @PostMapping("/sync/switch/Q_U")
    public ApiResponse<Map<String, Object>> setSyncSwitch(@RequestBody Map<String, Object> body) {
        return ApiResponse.success(botSyncSwitchService.set(Boolean.parseBoolean(String.valueOf(body.get("enabled")))));
    }

    private static String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }

    /** 원본: 세션에 로그인 정보가 없으면 "system"으로 기록했다. */
    private static String empIdOrSystem(HttpSession session) {
        String id = BotLoginSession.getLoginId(session);
        return id != null ? id : "system";
    }

    /* ══ MES 소스 목록 조회 ══ */
    @GetMapping("/mapping/sources/Q_S")
    public ApiResponse<List<Map<String, Object>>> getSourceList() {
        return ApiResponse.success(botAdmSysService.getSourceList());
    }

    /* ══ MES 소스 등록 ══ */
    @PostMapping("/mapping/sources/Q_I")
    public ApiResponse<String> insertSource(@RequestBody Map<String, Object> param) {
        botAdmSysService.insertSource(param);
        return ApiResponse.success("소스가 등록되었습니다.");
    }

    /* ══ MES 소스 수정 ══ */
    @PostMapping("/mapping/sources/Q_U")
    public ApiResponse<String> updateSource(@RequestBody Map<String, Object> param) {
        botAdmSysService.updateSource(param);
        return ApiResponse.success("소스가 수정되었습니다.");
    }

    /* ══ 출처 키 상태 — 다시 등록할 때 삭제된 출처 복구 안내 (2026-12-22) ══ */
    @GetMapping("/mapping/sources/status/Q_S")
    public ApiResponse<Map<String, Object>> sourceStatus(@RequestParam String srcDb) {
        Map<String, Object> m = new java.util.HashMap<>();
        m.put("useYn", botAdmSysService.getSourceUseYn(srcDb));
        return ApiResponse.success(m);
    }

    /* ══ 삭제했던 출처 복구 ══ */
    @PostMapping("/mapping/sources/restore/Q_U")
    public ApiResponse<String> restoreSource(@RequestParam String srcDb) {
        botAdmSysService.restoreSource(srcDb);
        return ApiResponse.success("이전에 등록했던 출처를 복구했습니다.");
    }

    /* ══ MES 소스 삭제 ══ */
    @PostMapping("/mapping/sources/Q_D")
    public ApiResponse<String> deleteSource(@RequestParam String srcDb) {
        botAdmSysService.deleteSource(srcDb);
        return ApiResponse.success("소스가 삭제되었습니다.");
    }

    /* ══ MES 테이블 데이터 미리보기 (최근 N건) ══ */
    @GetMapping("/mapping/preview/Q_S")
    public ApiResponse<List<Map<String, Object>>> previewMesTable(@RequestParam String srcDb,
                                                                 @RequestParam String tableName,
                                                                 @RequestParam(defaultValue = "20") int limit) {
        return ApiResponse.success(botAdmSysService.previewMesTable(srcDb, tableName, limit));
    }

    /* ══ 테이블 목록 조회 ══ */
    @GetMapping("/mapping/tables/Q_S")
    public ApiResponse<List<Map<String, Object>>> getMappingTables(@RequestParam String dbType,
                                                                  @RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getMappingTables(dbType, srcDb));
    }

    /* ══ 컬럼 목록 조회 ══ */
    @GetMapping("/mapping/columns/Q_S")
    public ApiResponse<List<Map<String, Object>>> getMappingColumns(@RequestParam String dbType,
                                                                   @RequestParam String tableName,
                                                                   @RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getMappingColumns(dbType, tableName, srcDb));
    }

    /* ══ 매핑 목록 조회 ══ */
    @GetMapping("/mapping/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getMappingList(@RequestParam(required = false) String tgtTable,
                                                                @RequestParam(required = false) String facCode,
                                                                @RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getMappingList(tgtTable, facCode, srcDb));
    }

    /* ══ 매핑 저장 ══ */
    @PostMapping("/mapping/save/Q_I")
    public ApiResponse<String> saveMapping(@RequestBody List<BotAdmSys> list, HttpSession session) {
        botAdmSysService.saveMapping(list, empIdOrSystem(session));
        return ApiResponse.success("저장되었습니다.");
    }

    /* ══ 매핑 삭제 ══ */
    @PostMapping("/mapping/delete/Q_D")
    public ApiResponse<String> deleteMapping(@RequestParam Long id) {
        botAdmSysService.deleteMapping(id);
        return ApiResponse.success("삭제되었습니다.");
    }

    /* ══ 동기화 설정 조회 ══ */
    @GetMapping("/sync/config/Q_S")
    public ApiResponse<Map<String, Object>> getSyncConfig(@RequestParam String tgtTable,
                                                         @RequestParam(required = false) String facCode,
                                                         @RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getSyncConfig(tgtTable, facCode, srcDb));
    }

    /* ══ 동기화 설정 저장 ══ */
    @PostMapping("/sync/config/Q_I")
    public ApiResponse<String> saveSyncConfig(@RequestParam String tgtTable,
                                              @RequestParam(required = false) String facCode,
                                              @RequestParam(required = false) String srcDb,
                                              @RequestParam(defaultValue = "1000") int maxCount,
                                              @RequestParam(defaultValue = "0") int syncCycle,
                                              @RequestParam(required = false) String syncStart,
                                              HttpSession session) {
        botAdmSysService.saveSyncConfig(tgtTable, facCode, srcDb, maxCount, syncCycle, syncStart,
                empIdOrSystem(session));
        return ApiResponse.success("설정이 저장되었습니다.");
    }

    /* ══ 동기화 실행 ══
       direction: "ASC"(기본, 기존 순차 진행) 또는 "DESC"(최신순 maxCount건 추가 조회, 커서 미갱신) */
    @PostMapping("/sync/execute/P_IU")
    public ApiResponse<String> executeSync(@RequestParam String tgtTable,
                                           @RequestParam(required = false) String facCode,
                                           @RequestParam(required = false) String srcDb,
                                           @RequestParam(required = false, defaultValue = "ASC") String direction,
                                           HttpSession session) {
        int count = botAdmSysService.executeSync(tgtTable, facCode, srcDb, empIdOrSystem(session), direction);
        String modeLabel = "DESC".equalsIgnoreCase(direction) ? " (최신순)" : "";
        return ApiResponse.success(count + "건 동기화 완료" + modeLabel);
    }

    /* ══ 마지막 동기화 시간 ══ */
    @GetMapping("/sync/last/Q_S")
    public ApiResponse<Map<String, Object>> getLastSyncTime(@RequestParam String tgtTable) {
        return ApiResponse.success(botAdmSysService.getLastSyncTime(tgtTable));
    }

    /* ══ 동기화 스케줄 목록 (전체 sync_config 조회) ══ */
    @GetMapping("/sync/schedule/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getSyncScheduleList() {
        return ApiResponse.success(botAdmSysService.getSyncScheduleList());
    }

    /* ══ 동기화 이력 조회 ══ */
    @GetMapping("/sync/log/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getSyncLogList(@RequestParam(required = false) String tgtTable,
                                                                @RequestParam(required = false) String srcDb,
                                                                @RequestParam(required = false) String syncStatus,
                                                                @RequestParam(defaultValue = "50") int limit) {
        return ApiResponse.success(botAdmSysService.getSyncLogList(tgtTable, srcDb, syncStatus, limit));
    }

    /* ══ PLC 목록 조회 (설비 매핑 드롭다운용) ══ */
    @GetMapping("/facmap/plc/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getPlcList(@RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getPlcList(srcDb));
    }

    /* ══ 알람 소스 설비(폴더) 그룹 목록 (설비 매핑 화면용) ══ */
    @GetMapping("/facmap/alarmFolders/Q_S")
    public ApiResponse<List<Map<String, Object>>> getAlarmFolderGroups(@RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getAlarmFolderGroups(srcDb));
    }

    /* ══ 설비 매핑 목록 ══ */
    @GetMapping("/facmap/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getFacMappingList(@RequestParam(required = false) String srcDb) {
        return ApiResponse.success(botAdmSysService.getFacMappingList(srcDb));
    }

    /* ══ 설비 매핑 등록 ══ */
    @PostMapping("/facmap/insert/Q_I")
    public ApiResponse<String> insertFacMapping(@RequestBody Map<String, Object> param) {
        botAdmSysService.insertFacMapping(param);
        return ApiResponse.success("등록되었습니다.");
    }

    /* ══ 설비 매핑 수정 ══ */
    @PostMapping("/facmap/update/Q_U")
    public ApiResponse<String> updateFacMapping(@RequestBody Map<String, Object> param) {
        botAdmSysService.updateFacMapping(param);
        return ApiResponse.success("수정되었습니다.");
    }

    /* ══ 설비 매핑 삭제 ══ */
    @PostMapping("/facmap/delete/Q_D")
    public ApiResponse<String> deleteFacMapping(@RequestParam Long id) {
        botAdmSysService.deleteFacMapping(id);
        return ApiResponse.success("삭제되었습니다.");
    }

    /* ══ DB 접속 정보 목록 (소스 전체, 접속정보 포함 — 비밀번호는 내려주지 않는다) ══ */
    @GetMapping("/source/conn/list/Q_S")
    public ApiResponse<List<Map<String, Object>>> getSourceConnList() {
        return ApiResponse.success(botAdmSysService.getSourceListAll());
    }

    /* ══ DB 접속 정보 저장 ══ */
    @PostMapping("/source/conn/save/Q_U")
    public ApiResponse<String> saveSourceConnection(@RequestBody Map<String, Object> param) {
        botAdmSysService.saveSourceConnection(param);
        return ApiResponse.success("저장되었습니다.");
    }

    /* ══ DB 연결 테스트 ══ */
    @PostMapping("/source/conn/test/Q_S")
    public ApiResponse<String> testSourceConnection(@RequestBody Map<String, Object> param) {
        botAdmSysService.testSourceConnection(param);
        return ApiResponse.success("연결 성공");
    }
}
