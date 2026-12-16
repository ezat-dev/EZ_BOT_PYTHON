import { botGet } from './botApi';
import { botDownload } from './botFile';

// 대화이력(bot_adm_chat_log)
//   list({ source, searchVal, dateFrom, dateTo }) → [{ id, session_id, question, answer, source, created_at('YYYY-MM-DD HH:mm:ss'),
//                                                     faq_score, ref_manual(JSON 문자열), room_name, fac_name }]
//   downloadExcel(같은 조건) — 대화이력.xlsx
const BASE = '/bot/adm/chatlog';

const admChatLogApi = {
  list: (params) => botGet(`${BASE}/list/Q_S`, params),
  downloadExcel: (params) => botDownload(`${BASE}/excel/Q_S`, params, '대화이력.xlsx'),
};

export default admChatLogApi;
