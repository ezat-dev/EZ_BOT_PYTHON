import axiosInstance from '../axiosInstance';
import { botGet, botPost, BotApiError } from './botApi';

/* ===========================================================================
   공통코드 관리 API (BotMstCommCodeController)
     그룹(bot_mst_comm_code)          : /bot/mst/commCode/{list,add,modify,delete}
     코드값(bot_mst_comm_code_comment) : /bot/mst/commCode/codes/{list,add,modify,delete}

   원본 규칙 그대로:
     - modify는 ?id=xx (쿼리스트링) + JSON body
     - delete는 ?id=xx (쿼리스트링)만, body 없음
   그래서 modify/delete는 body(또는 id 숫자)에서 id를 꺼내 쿼리스트링으로 붙인다.
   =========================================================================== */

function idOf(arg) {
  if (arg == null) return undefined;
  if (typeof arg === 'object') return arg.id;
  return arg;
}

/** POST + 쿼리스트링 id. botPost와 같은 방식으로 ApiResponse의 data만 돌려준다. */
function postWithId(url, id, body) {
  return axiosInstance
    .post(url, body ?? null, { params: { id } })
    .then(
      (res) => {
        const b = res.data;
        if (b && b.success === false) throw new BotApiError(b.message || '요청을 처리하지 못했습니다.', b.code);
        return b?.data;
      },
      (err) => {
        const b = err?.response?.data;
        if (b && typeof b === 'object' && b.message) throw new BotApiError(b.message, b.code);
        if (!err?.response) throw new BotApiError('서버에 연결할 수 없습니다.', 'NETWORK');
        throw new BotApiError(`요청 실패 (HTTP ${err.response.status})`, String(err.response.status));
      },
    );
}

const BASE = '/bot/mst/commCode';

const mstCommCodeApi = {
  // ── 그룹(부모) ──
  /** 그룹 목록. params는 쓰지 않지만 시그니처 통일용. */
  groupList: (params) => botGet(`${BASE}/list`, params),
  /** body: { groupCode, groupName, exampleHint, useYn } */
  groupAdd: (body) => botPost(`${BASE}/add`, body),
  /** body: { id, groupName, exampleHint, useYn } */
  groupModify: (body) => postWithId(`${BASE}/modify`, idOf(body), body),
  /** body: { id } 또는 id 숫자 */
  groupDelete: (body) => postWithId(`${BASE}/delete`, idOf(body)),

  // ── 코드값(자식) ──
  /** params: { groupCode } — 필수 */
  codeList: (params) => botGet(`${BASE}/codes/list`, params),
  /** body: { groupCode, codeValue, codeName, sortOrder, useYn } */
  codeAdd: (body) => botPost(`${BASE}/codes/add`, body),
  /** body: { id, groupCode, codeValue, codeName, sortOrder, useYn } */
  codeModify: (body) => postWithId(`${BASE}/codes/modify`, idOf(body), body),
  /** body: { id } 또는 id 숫자 */
  codeDelete: (body) => postWithId(`${BASE}/codes/delete`, idOf(body)),
};

export { mstCommCodeApi };
export default mstCommCodeApi;
