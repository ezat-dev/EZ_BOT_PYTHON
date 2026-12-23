package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotAdmSys;

public interface BotAdmSysService {

    /* 동기화 스케줄/이력 */
    List<Map<String, Object>> getSyncScheduleList();
    List<Map<String, Object>> getSyncLogList(String tgtTable, String srcDb, String syncStatus, int limit);

    /* 설비 매핑 */
    List<Map<String, Object>> getPlcList(String srcDb);
    List<Map<String, Object>> getAlarmFolderGroups(String srcDb);
    List<Map<String, Object>> getFacMappingList(String srcDb);
    void insertFacMapping(Map<String, Object> param);
    void updateFacMapping(Map<String, Object> param);
    void deleteFacMapping(Long id);

    /* DB 접속 설정 */
    List<Map<String, Object>> getSourceList();
    List<Map<String, Object>> getSourceListAll();
    void saveSourceConnection(Map<String, Object> param);
    void testSourceConnection(Map<String, Object> param);
    void insertSource(Map<String, Object> param);
    void updateSource(Map<String, Object> param);
    void deleteSource(String srcDb);

    /** 출처 키 상태: "Y"(사용 중) / "N"(삭제됨 — 복구 가능) / null(없음) */
    String getSourceUseYn(String srcDb);

    /** 삭제했던 출처를 예전 설정 그대로 복구 */
    void restoreSource(String srcDb);

    /* MES 테이블 데이터 미리보기 */
    List<Map<String, Object>> previewMesTable(String srcDb, String tableName, int limit);

    /* 연동 매핑 */
    List<Map<String, Object>> getMappingTables(String dbType, String srcDb);
    List<Map<String, Object>> getMappingColumns(String dbType, String tableName, String srcDb);
    List<Map<String, Object>> getMappingList(String tgtTable, String facCode, String srcDb);
    void saveMapping(List<BotAdmSys> list, String empId);
    void deleteMapping(Long id);

    /* 동기화 설정 */
    Map<String, Object> getSyncConfig(String tgtTable, String facCode, String srcDb);
    void saveSyncConfig(String tgtTable, String facCode, String srcDb, int maxCount,
                        int syncCycle, String syncStart, String empId);

    /* 동기화 실행 (srcDb를 지정하면 그 소스만, null이면 매핑된 소스 전체 순차 실행) */
    int executeSync(String tgtTable, String facCode, String srcDb, String empId);

    /* ✅ direction: "ASC"(기본, 기존 순차 진행) 또는 "DESC"(최신순 maxCount건 추가 조회, 커서 미갱신) */
    int executeSync(String tgtTable, String facCode, String srcDb, String empId, String direction);

    /* 마지막 동기화 시간 */
    Map<String, Object> getLastSyncTime(String tgtTable);
}