import pyApiInstance from './pyApiInstance';

/* ===========================================================================
   시스템 설정·질문영역(칩) 관리 화면이 부르는 Python(FastAPI) API.
   원본 JSP는 PY_API로 $.ajax를 직접 불렀다. 응답 본문을 그대로 돌려준다.

   원본의 DELETE는 jQuery가 data를 form 본문으로 보냈다. Python 쪽이 쿼리로 받는지 form으로 받는지
   여기서 확인할 수 없어서, 같은 값을 쿼리스트링과 form 본문 둘 다에 싣는다.
   =========================================================================== */

const body = (res) => res.data;

function deleteWith(url, values) {
  return pyApiInstance
    .delete(url, {
      params: values,
      data: new URLSearchParams(values),
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    })
    .then(body);
}

/** Python 오류 응답에서 보여줄 문구(FastAPI는 detail을 쓴다) */
export function pyErrorMessage(err, fallback) {
  const d = err?.response?.data;
  if (d?.detail) return `${fallback}: ${typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail)}`;
  if (d?.message) return `${fallback}: ${d.message}`;
  if (!err?.response) return `${fallback} (파이썬 API 확인 필요)`;
  return `${fallback} (HTTP ${err.response.status})`;
}

/* ── 로고/아이콘 ── */
export const logoIconApi = {
  /** → { logo: { exists }, icon: { exists } } */
  config: () => pyApiInstance.get('/logo-icon/config').then(body),
  /** 이미지 주소(브라우저 캐시를 피하려고 t를 붙인다) */
  imageUrl: (type) => `${pyApiInstance.defaults.baseURL}/logo-icon/${type}?t=${Date.now()}`,
  upload: (type, file) => {
    const fd = new FormData();
    fd.append('type', type);
    fd.append('file', file);
    return pyApiInstance.post('/logo-icon/upload', fd).then(body);
  },
};

/* 알람별 매뉴얼 요약 캐시는 자바(admConfigApi.manualCacheList/manualCacheDelete)로 옮겼다 — 2026-10-25 E 보안 정리 */

/* ── 질문영역(칩) ── */
export const quickChipApi = {
  /** → { can_manage, is_main_admin } */
  permission: (userId) => pyApiInstance.get('/quick-chips/permission', { params: { user_id: userId } }).then(body),
  /** 관리 권한이 있으면 관리용 목록, 없으면 공개 목록 → { chips: [...] } */
  list: (userId, canManage) => (canManage
    ? pyApiInstance.get('/adm/quick-chips', { params: { user_id: userId } }).then(body)
    : pyApiInstance.get('/quick-chips').then(body)),
  /** extra: { sort_order, use_yn } — 자동(분류코드) 칩을 처음 저장할 때 화면의 순서·사용여부를 함께 넘긴다 */
  create: (userId, label, docType, extra = {}) =>
    pyApiInstance.post('/adm/quick-chips', { user_id: userId, label, doc_type: docType, ...extra }).then(body),
  /** fields: { label } / { sort_order } / { use_yn } (use_yn 은 커스텀 칩만) */
  update: (userId, id, fields) =>
    pyApiInstance.put(`/adm/quick-chips/${id}`, { user_id: userId, ...fields }).then(body),
  remove: (userId, id) => deleteWith(`/adm/quick-chips/${id}`, { user_id: userId }),
};
