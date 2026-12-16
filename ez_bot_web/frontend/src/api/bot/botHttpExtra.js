import axiosInstance from '../axiosInstance';
import { BotApiError } from './botApi';

/* ===========================================================================
   botApi.js(botGet/botPost)에 없는 호출 모양을 같은 규칙으로 보탠다.
   - PUT / DELETE (권한그룹 수정·삭제)
   - POST인데 값을 @RequestParam(쿼리스트링)으로 받는 것
     (스키마 관리 /columns/add?tableName=…, 컬럼 라벨 /delete 등 — 원본은 URL에 붙이거나 form으로 보냈다)
   응답 처리(성공이면 data만, 실패면 BotApiError)는 botApi.js와 똑같다.
   botApi.js를 고칠 수 있게 되면 이 파일 내용을 그쪽으로 옮기면 된다.
   =========================================================================== */

function unwrap(res) {
  const body = res.data;
  if (body && body.success === false) {
    throw new BotApiError(body.message || '요청을 처리하지 못했습니다.', body.code);
  }
  return body?.data;
}

function rethrow(err) {
  if (err instanceof BotApiError) throw err;
  const body = err?.response?.data;
  if (body && typeof body === 'object' && body.message) {
    throw new BotApiError(body.message, body.code);
  }
  if (err?.code === 'ECONNABORTED') throw new BotApiError('서버 응답이 너무 늦습니다.', 'TIMEOUT');
  if (!err?.response) throw new BotApiError('서버에 연결할 수 없습니다.', 'NETWORK');
  throw new BotApiError(`요청 실패 (HTTP ${err.response.status})`, String(err.response.status));
}

/** PUT — body는 JSON */
export function botPut(url, body) {
  return axiosInstance.put(url, body).then(unwrap, rethrow);
}

/** DELETE */
export function botDelete(url, params) {
  return axiosInstance.delete(url, { params }).then(unwrap, rethrow);
}

/**
 * POST — params는 쿼리스트링(@RequestParam), body가 있으면 JSON(@RequestBody).
 * body 없이 params만 보내면 원본의 form 전송(@RequestParam)과 같은 결과다.
 */
export function botPostParams(url, params, body) {
  return axiosInstance.post(url, body ?? null, { params }).then(unwrap, rethrow);
}
