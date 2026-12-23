import { botGet, botPost } from './botApi';

/* ===========================================================================
   MES↔챗봇 연동 / 시스템 설정 공통 API (/bot/adm/sys/*, BotAdmSysController).
   MES↔챗봇 연동 관리(SysMappingPage)와 시스템 설정(SysSettingsPage)이 같이 쓴다.

   원본 JSP가 $.post(url, {…})(form 전송)로 보내던 것은 서버가 @RequestParam으로 받는다 →
   URLSearchParams를 body로 보내면 axios가 form(x-www-form-urlencoded)으로 보낸다.
   null/undefined는 원본처럼 ''로 보낸다(URLSearchParams는 null을 "null" 문자열로 바꿔 버린다).
   =========================================================================== */

const BASE = '/bot/adm/sys';

function form(obj) {
  const p = new URLSearchParams();
  Object.entries(obj).forEach(([k, v]) => p.append(k, v == null ? '' : String(v)));
  return p;
}

const admSysApi = {
  /* ── MES 소스 ── */
  /** 사용 중인 소스 [{ srcDb, srcLabel, accessType, isSameServer, sortOrder, useYn }] */
  sources: () => botGet(`${BASE}/mapping/sources/Q_S`),
  insertSource: (body) => botPost(`${BASE}/mapping/sources/Q_I`, body),
  updateSource: (body) => botPost(`${BASE}/mapping/sources/Q_U`, body),
  deleteSource: (srcDb) => botPost(`${BASE}/mapping/sources/Q_D`, form({ srcDb })),
  /** 출처 키 상태 { useYn: 'Y' | 'N'(삭제됨 — 복구 가능) | null } (2026-12-22) */
  sourceStatus: (srcDb) => botGet(`${BASE}/mapping/sources/status/Q_S`, { srcDb }),
  /** 삭제했던 출처를 예전 설정 그대로 복구 */
  restoreSource: (srcDb) => botPost(`${BASE}/mapping/sources/restore/Q_U`, form({ srcDb })),
  /** 소스 + 접속정보(비밀번호 제외) [{ …, dbHost, dbPort, dbName, dbType, dbUsername }] */
  sourceConnList: () => botGet(`${BASE}/source/conn/list/Q_S`),
  saveSourceConn: (body) => botPost(`${BASE}/source/conn/save/Q_U`, body),
  testSourceConn: (body) => botPost(`${BASE}/source/conn/test/Q_S`, body),

  /* ── 연동 매핑 ── */
  /** dbType: 'bot'(ez_bot_mes의 bot_% 테이블) | 'mes'(srcDb 스키마) → [{ tableName, tableComment }] */
  tables: (dbType, srcDb) => botGet(`${BASE}/mapping/tables/Q_S`, { dbType, srcDb }),
  /** → [{ columnName, columnComment, dataType }] */
  columns: (dbType, tableName, srcDb) => botGet(`${BASE}/mapping/columns/Q_S`, { dbType, tableName, srcDb }),
  /** → [{ id, mapGroupNm, facCode, srcDb, srcTable, srcColumn, tgtTable, tgtColumn, useYn, … }] */
  mappingList: ({ tgtTable = '', facCode = '', srcDb } = {}) =>
    botGet(`${BASE}/mapping/list/Q_S`, { tgtTable, facCode, srcDb }),
  /** 신규 매핑 배열(JSON). 서버가 없는 sync_config 조합을 기본값으로 자동 생성한다. */
  saveMapping: (list) => botPost(`${BASE}/mapping/save/Q_I`, list),
  deleteMapping: (id) => botPost(`${BASE}/mapping/delete/Q_D`, form({ id })),
  /** MES 테이블 최근 N건(최대 100) */
  preview: (srcDb, tableName, limit) => botGet(`${BASE}/mapping/preview/Q_S`, { srcDb, tableName, limit }),

  /* ── 동기화 ── */
  syncConfig: ({ tgtTable, facCode = '', srcDb = '' }) =>
    botGet(`${BASE}/sync/config/Q_S`, { tgtTable, facCode, srcDb }),
  /** { tgtTable, facCode, srcDb, maxCount?, syncCycle } — maxCount를 빼면 서버 기본값 1000 */
  saveSyncConfig: (params) => botPost(`${BASE}/sync/config/Q_I`, form(params)),
  /** { tgtTable, facCode, srcDb, direction: 'ASC'(기본) | 'DESC'(최신순 추가 조회) } → "N건 동기화 완료" 문구 */
  executeSync: (params) => botPost(`${BASE}/sync/execute/P_IU`, form(params)),
  lastSync: (tgtTable) => botGet(`${BASE}/sync/last/Q_S`, { tgtTable }),
  scheduleList: () => botGet(`${BASE}/sync/schedule/list/Q_S`),
  /** 자동 실행 스위치 → { enabled, allowedByEnv, checkIntervalSec } */
  syncSwitch: () => botGet(`${BASE}/sync/switch/Q_S`),
  setSyncSwitch: (enabled) => botPost(`${BASE}/sync/switch/Q_U`, { enabled }),
  /** { tgtTable, srcDb, syncStatus, limit } */
  syncLogList: (params) => botGet(`${BASE}/sync/log/list/Q_S`, params),

  /* ── 설비 매핑 ── */
  /** srcDb 출처의 tb_plc / 알람 폴더 — 그 출처의 연결(서버·스키마)로 읽는다. 없으면 빈 목록 */
  plcList: (srcDb) => botGet(`${BASE}/facmap/plc/list/Q_S`, srcDb ? { srcDb } : undefined),
  alarmFolders: (srcDb) => botGet(`${BASE}/facmap/alarmFolders/Q_S`, srcDb ? { srcDb } : undefined),
  /** 설비별 실시간(설비상태조회) 출처 → [{ fac_code, fac_name, src_db, src_label, source_kind, folder_count, bigdata_plc_count, updated_at, updated_by }] */
  facSourceList: () => botGet(`${BASE}/facsource/list/Q_S`),
  /** { facCode, srcDb(NONE=연결 없음) } */
  saveFacSource: (body) => botPost(`${BASE}/facsource/save/Q_U`, body),
  facMapList: (srcDb) => botGet(`${BASE}/facmap/list/Q_S`, { srcDb }),
  insertFacMap: (body) => botPost(`${BASE}/facmap/insert/Q_I`, body),
  updateFacMap: (body) => botPost(`${BASE}/facmap/update/Q_U`, body),
  deleteFacMap: (id) => botPost(`${BASE}/facmap/delete/Q_D`, form({ id })),
};

export default admSysApi;
