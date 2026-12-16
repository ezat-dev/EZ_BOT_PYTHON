import { botGet, botPost } from './botApi';

// 시스템관리 › 기준데이터관리 (/bot/adm/sys/baseData) — 백엔드 BotSysBaseDataController → Python app/core/base_data.py
// 101 서버 예시 MES 스키마(ez_bot_batch / ez_bot_mesh / ez_bot_cm) 표를 직접 조회·추가·수정·삭제한다.
const BASE = '/bot/adm/sys/baseData';

const sysBaseDataApi = {
  /** → { schemas: [{ schema, label }] } */
  schemas: () => botGet(`${BASE}/schemas/Q_S`),
  /** → { tables: [{ name, type: TABLE|VIEW, comment, rows, readOnly }] } */
  tables: (schema) => botGet(`${BASE}/tables/Q_S`, { schema }),
  /** → { type, readOnly, pk: [컬럼], columns: [{ name, dataType, columnType, nullable, pk, autoInc, generated,
   *       default, hasDefault, comment, maxLen, isChar, isBinary }] } */
  columns: (schema, table) => botGet(`${BASE}/columns/Q_S`, { schema, table }),
  /** params: { schema, table, page, size(≤500), q, sort, dir: ASC|DESC } → { total, page, size, rows } */
  rows: (params) => botGet(`${BASE}/rows/Q_S`, params),
  /** { schema, table, values } → { affected, insertId } */
  insert: (body) => botPost(`${BASE}/save/Q_I`, body),
  /** { schema, table, pk, values(바뀐 컬럼만) } → { affected } */
  update: (body) => botPost(`${BASE}/save/Q_U`, body),
  /** { schema, table, keys: [{ 기본키: 값 }] } (최대 200건) → { affected, requested } */
  remove: (body) => botPost(`${BASE}/delete/Q_D`, body),
  /* 경도 입력 (2026-12-07) */
  /** { schema, q, limit } → { facCode, now, nextInspNo, inspTypes, users: [{ userId, userNm, deptNm }],
   *   lots: [{ woNo, lotNo, prodCd, prodNm, equipCd, startDt, endDt, workStatus, judge, inspCnt, lastInspDt,
   *            spec: { surfMin, surfMax, coreMin, coreMax, ecdMin, ecdMax, surfTxt, coreTxt, ecdTxt, treatType } }] } */
  hardnessLots: (params) => botGet(`${BASE}/hardness/lots/Q_S`, params),
  /** { schema, woNo, lotNo, inspType, inspDt, surf1, surf2, surf3, core, ecd, inspectorId, memo }
   *   → { inspNo, judge, surfAvg, surfPoints, ngReason, inspDt } */
  hardnessInsert: (body) => botPost(`${BASE}/hardness/save/Q_I`, body),
  /* 컬럼 관리 (2026-12-03) — 추가 / 설명 변경 / 삭제 */
  columnAdd: (body) => botPost(`${BASE}/column/add/Q_I`, body),
  columnComment: (body) => botPost(`${BASE}/column/comment/Q_U`, body),
  columnDrop: (body) => botPost(`${BASE}/column/drop/Q_D`, body),
};

export default sysBaseDataApi;
