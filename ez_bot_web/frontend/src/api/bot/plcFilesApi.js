import pyApiInstance from './pyApiInstance';

/* ===========================================================================
   PLC/도면 관리 (2026-12-14) — Python 직통. 파일은 수집기 보관소에 있고, 수집기 관리화면과 같이 쓴다.
   kind: PROGRAM(.gxw) · IO_PDF · IO_CAD · IO_TABLE(CSV)
   =========================================================================== */

const base = () => String(pyApiInstance.defaults.baseURL).replace(/\/+$/, '');

const plcFilesApi = {
  /** → { plc, equipId, kinds, files: [{ id, kind, label, name, size, sha256, uploadedAt, uploadedBy, active, note, sync }] } */
  list: (plcId, all = false) => pyApiInstance.get('/plc-files', { params: { plc_id: plcId, all: all ? 1 : 0 } }).then((r) => r.data),

  /** 올리고 바로 챗봇 자료에 반영 → { uploaded, rows?, problems, sync } */
  upload: ({ plcId, kind, files, note, userId }) => {
    const fd = new FormData();
    fd.append('plc_id', plcId);
    fd.append('kind', kind);
    if (note) fd.append('note', note);
    if (userId) fd.append('user_id', userId);
    for (const f of files) fd.append('files', f);
    return pyApiInstance.post('/plc-files/upload', fd, { timeout: 0 }).then((r) => r.data);
  },

  remove: (plcId, fileId, userId) =>
    pyApiInstance.post(`/plc-files/${fileId}/delete`, null, { params: { plc_id: plcId, user_id: userId }, timeout: 0 }).then((r) => r.data),

  /** 수집기에서 다시 받기(실패한 것 포함) */
  sync: (plcId) => pyApiInstance.post('/plc-files/sync', null, { params: { plc_id: plcId }, timeout: 0 }).then((r) => r.data),

  ioPoints: (plcId) => pyApiInstance.get('/plc-files/io-points', { params: { plc_id: plcId } }).then((r) => r.data),

  /** 내려받기 / PDF 보기 주소 */
  fileUrl: (plcId, fileId, inline = false) =>
    `${base()}/plc-files/${fileId}/download?plc_id=${encodeURIComponent(plcId)}${inline ? '&inline=1' : ''}`,
};

export default plcFilesApi;

/** Python 오류({error}) 문구 */
export function plcFilesError(e) {
  return e?.response?.data?.error || e?.message || '요청에 실패했습니다.';
}
