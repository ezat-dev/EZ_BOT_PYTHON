import { botGet, botPost } from './botApi';
import { botDownload, botUpload } from './botFile';

// 점검보고서(bot_adm_inspection_report)
//   list({ facCode, startDate, endDate, searchVal })
//     → [{ id, inspectionDate, facCode, facName, inspector, content, abnormalYn, actionTaken, source, createdAt }]  (camelCase)
//   save({ id|null, inspection_date, fac_code, fac_name, inspector, content, abnormal_yn, action_taken })  (snake_case)
//     id가 없으면 등록, 있으면 수정. 응답 "저장되었습니다."
//   remove(id) — 논리삭제. 서버가 @RequestParam으로 받으므로 폼 파라미터로 보낸다.
//   downloadExcel(list와 같은 조건) — 점검보고서.xlsx
//   uploadExcel(file) → "N건 등록되었습니다."
const BASE = '/bot/adm/inspectionReport';

const admInspectionReportApi = {
  list: (params) => botGet(`${BASE}/list`, params),
  save: (body) => botPost(`${BASE}/save`, body),
  remove: (id) => botPost(`${BASE}/delete`, new URLSearchParams({ id: String(id) })),
  downloadExcel: (params) => botDownload(`${BASE}/export`, params, '점검보고서.xlsx'),
  uploadExcel: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return botUpload(`${BASE}/import`, fd);
  },
};

export default admInspectionReportApi;
