import axiosInstance from '../axiosInstance';

/* ===========================================================================
   EZ BOT 자바 API 공통 호출부.

   백엔드는 항상 ApiResponse { success, code, message, data }로 답한다.
   - 성공이면 data만 꺼내 돌려준다.
   - success=false이거나 HTTP 오류(4xx/5xx)면 BotApiError를 던진다. 화면은 catch에서
     getErrorMessage(e)로 사람이 읽을 문구만 꺼내 토스트로 띄우면 된다.
   =========================================================================== */

export class BotApiError extends Error {
  constructor(message, code, data) {
    super(message);
    this.name = 'BotApiError';
    this.code = code;
    this.data = data; // 오류에 딸린 정보(예: 추론모델 입력 칸별 오류 { fields }) — 2026-12-21
  }
}

function unwrap(res) {
  const body = res.data;
  if (body && body.success === false) {
    throw new BotApiError(body.message || '요청을 처리하지 못했습니다.', body.code, body.data);
  }
  return body?.data;
}

function rethrow(err) {
  if (err instanceof BotApiError) throw err;
  const body = err?.response?.data;
  if (body && typeof body === 'object' && body.message) {
    throw new BotApiError(body.message, body.code, body.data);
  }
  if (err?.code === 'ECONNABORTED') throw new BotApiError('서버 응답이 너무 늦습니다.', 'TIMEOUT');
  if (!err?.response) throw new BotApiError('서버에 연결할 수 없습니다.', 'NETWORK');
  throw new BotApiError(`요청 실패 (HTTP ${err.response.status})`, String(err.response.status));
}

/** GET — params는 쿼리스트링으로 붙는다. 빈 문자열/null은 서버에서 "조건 없음"으로 본다. */
export function botGet(url, params) {
  return axiosInstance.get(url, { params }).then(unwrap, rethrow);
}

/** POST — body는 JSON으로 보낸다(@RequestBody). config는 axios 옵션(예: { timeout })으로, 생략하면 기본값. */
export function botPost(url, body, config) {
  return axiosInstance.post(url, body, config).then(unwrap, rethrow);
}

/** catch한 오류에서 화면에 보여줄 문구만 꺼낸다. */
export function getErrorMessage(err) {
  if (err instanceof BotApiError) return err.message;
  return err?.message || '알 수 없는 오류가 발생했습니다.';
}

/**
 * ez_bot의 마스터 화면 대부분이 쓰는 URL 규칙을 함수로 만든다.
 *   {base}/list/Q_S  조회(GET)
 *   {base}/save/Q_I  등록(POST)
 *   {base}/save/Q_U  수정(POST)
 *   {base}/save/Q_D  삭제·활성토글(POST)
 * 규칙에서 벗어나는 화면은 paths로 그 부분만 바꾼다(예: { remove: '/delete/Q_D' }).
 */
export function createCrudApi(base, paths = {}) {
  const p = {
    list: '/list/Q_S',
    insert: '/save/Q_I',
    update: '/save/Q_U',
    remove: '/save/Q_D',
    ...paths,
  };
  return {
    list: (params) => botGet(base + p.list, params),
    insert: (body) => botPost(base + p.insert, body),
    update: (body) => botPost(base + p.update, body),
    remove: (body) => botPost(base + p.remove, body),
  };
}
