import { botGet } from './botApi';
import { botPostParams } from './botHttpExtra';

// 테이블 스키마 관리(sys_schema) — /bot/sys/schema
// add/modify/drop은 실제 ALTER TABLE을 실행한다.
const BASE = '/bot/sys/schema';

const sysSchemaApi = {
  /** [{ TABLE_NAME, TABLE_COMMENT }] */
  tables: () => botGet(`${BASE}/tables`),
  /** [{ COLUMN_NAME, DATA_TYPE, length, num_precision, num_scale, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_COMMENT, COLUMN_KEY, ORDINAL_POSITION }] */
  columns: (tableName) => botGet(`${BASE}/columns`, { tableName }),
  /** dto: { columnName, dataType, length, nullable, defaultValue, comment } */
  addColumn: (tableName, dto) => botPostParams(`${BASE}/columns/add`, { tableName }, dto),
  modifyColumn: (tableName, columnName, dto) => botPostParams(`${BASE}/columns/modify`, { tableName, columnName }, dto),
  dropColumn: (tableName, columnName) => botPostParams(`${BASE}/columns/drop`, { tableName, columnName }),
  /** 최신순(id DESC) limit건. facCode를 주면 그 설비 것만. */
  preview: (tableName, limit, facCode) => botGet(`${BASE}/preview`, { tableName, limit, facCode }),
};

export default sysSchemaApi;
