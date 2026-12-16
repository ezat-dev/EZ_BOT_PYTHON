import pyApiInstance from './pyApiInstance';
import { BotApiError } from './botApi';

// FAQ 관리 — Python API만 쓴다(자바 /bot/adm/faq/* 는 옮기지 않았다).
//   candidates({ min_count, limit }) → { candidates: [{ question, count, example_answer, example_source, example_at }] }
// 실패하면 BotApiError로 바꿔 던진다(화면은 getErrorMessage로 문구만 꺼내 토스트).
const admFaqApi = {
  candidates: (params) => pyApiInstance.get('/adm/faq-candidates', { params }).then(
    (res) => res.data,
    (err) => {
      const detail = err?.response?.data?.detail;
      if (typeof detail === 'string') throw new BotApiError(detail, String(err.response.status));
      if (!err?.response) throw new BotApiError('챗봇(Python) 서버에 연결할 수 없습니다.', 'NETWORK');
      throw new BotApiError(`FAQ 후보 조회 실패 (HTTP ${err.response.status})`, String(err.response.status));
    },
  ),
};

export default admFaqApi;
