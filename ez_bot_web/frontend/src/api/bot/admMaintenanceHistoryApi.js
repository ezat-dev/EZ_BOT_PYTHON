import { botGet, botPost, createCrudApi } from './botApi';
import pyApiInstance from './pyApiInstance';

/* ===========================================================================
   보전이력관리(adm_maintenance_history) API

   자바(BotAdmMaintenanceHistoryController / BotAdmMaintenanceIndexController)
     이력   /bot/adm/maintenanceHistory/{list/Q_S, save/Q_I, save/Q_U, save/Q_D}
     인덱스 /bot/adm/maintenanceIndex/{list/Q_S, detail/Q_S, save/Q_I, save/Q_U, rename/Q_U, save/Q_D, move/Q_U}
       - rename/move는 원본처럼 @RequestParam이라 폼(x-www-form-urlencoded)으로 보낸다.

   Python(첨부파일) — 원본 PY_API + '/files...' 그대로
     GET    /files?doc_type=&ref_id=   목록 → [{ id, filename, ... }]
     POST   /files/upload              multipart: file, doc_type, scope_type='COMMON', ref_id
     DELETE /files/{id}
   =========================================================================== */

/** 이력 첨부파일의 doc_type (챗봇 RAG 검색 대상) */
export const HISTORY_DOC_TYPE = '보전이력';
/** 인덱스 첨부파일의 doc_type (RAG 제외 대상 — files.py에서 처리) */
export const INDEX_DOC_TYPE = '보전이력인덱스';

const HISTORY_BASE = '/bot/adm/maintenanceHistory';
const INDEX_BASE = '/bot/adm/maintenanceIndex';

/**
 * 보전이력
 *   list({ facCode, historyType, dateFrom, dateTo, searchVal })
 *   insert(body) → 새 id(Long)   update(body) → 메시지   remove({ id, use_yn }) → 활성/비활성 토글
 */
export const maintenanceHistoryApi = createCrudApi(HISTORY_BASE);

function form(params) {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => p.append(k, v == null ? '' : String(v)));
  return p;
}

/** 보전이력 인덱스 트리 */
export const maintenanceIndexApi = {
  /** 전체 노드(모든 설비) → [{ id, fac_code, parent_id, name, sort_order, summary, use_yn, created_at }] */
  list: () => botGet(`${INDEX_BASE}/list/Q_S`),
  /** 노드 1건 → { id, ..., summary } 또는 null */
  detail: (id) => botGet(`${INDEX_BASE}/detail/Q_S`, { id }),
  /** body: { fac_code, parent_id, name, summary } → 새 id */
  insert: (body) => botPost(`${INDEX_BASE}/save/Q_I`, body),
  /** 요약 저장 body: { id, summary } */
  update: (body) => botPost(`${INDEX_BASE}/save/Q_U`, body),
  rename: (id, name) => botPost(`${INDEX_BASE}/rename/Q_U`, form({ id, name })),
  /** 이 노드 한 건만 삭제 body: { id } */
  remove: (body) => botPost(`${INDEX_BASE}/save/Q_D`, body),
  /** direction: 'up' | 'down' */
  move: (id, direction) => botPost(`${INDEX_BASE}/move/Q_U`, form({ id, direction })),
};

/** Python 첨부파일 API */
export const maintenanceFileApi = {
  list: (docType, refId) => pyApiInstance
    .get('/files', { params: { doc_type: docType, ref_id: refId } })
    .then((res) => (Array.isArray(res.data) ? res.data : [])),

  upload: (file, docType, refId) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('doc_type', docType);
    fd.append('scope_type', 'COMMON');
    fd.append('ref_id', String(refId));
    return pyApiInstance.post('/files/upload', fd, { timeout: 300000 }).then((res) => res.data);
  },

  remove: (fileId) => pyApiInstance.delete(`/files/${fileId}`).then((res) => res.data),
};
