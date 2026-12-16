import { botGet } from './botApi';
import { botPostParams } from './botHttpExtra';

// 테이블 컬럼 라벨관리(sys_schema_column_comment) — /bot/sys/schemaColumnComment
// tableName은 서버 화이트리스트 4개(bot_prc_work_comment, bot_prc_temp_comment,
// bot_mst_facility_comment, bot_mst_pattern_comment)만 된다.
const BASE = '/bot/sys/schemaColumnComment';

const sysSchemaColumnCommentApi = {
  /** 사용 중 설비 [{ facCode, facName, facNo, facType }] */
  facilities: () => botGet(`${BASE}/facilities`),
  /** [{ id, facCode, colName, colComment, colUnit, scaleFactor, sortOrder, useYn }] */
  list: (tableName, facCode) => botGet(`${BASE}/list`, { tableName, facCode }),
  add: (tableName, dto) => botPostParams(`${BASE}/add`, { tableName }, dto),
  modify: (tableName, id, dto) => botPostParams(`${BASE}/modify`, { tableName, id }, dto),
  remove: (tableName, id) => botPostParams(`${BASE}/delete`, { tableName, id }),

  /**
   * MES↔챗봇 연동 매핑(시스템 설정 화면의 API — 다른 화면 담당이 옮긴다).
   * [{ srcTable, srcColumn, tgtTable, tgtColumn, ... }]
   */
  mesMapping: (tgtTable, facCode) => botGet('/bot/adm/sys/mapping/list/Q_S', { tgtTable, facCode }),
};

export default sysSchemaColumnCommentApi;
