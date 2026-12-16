import pyApiInstance from './pyApiInstance';

/* ===========================================================================
   매뉴얼 관리(adm_manual.jsp) — Python API 직통.
   원본은 PY_API("${EZBOT_PYTHON_URL}/api")로 $.ajax를 바로 불렀다. 자바를 거치지 않는다.
   Python 응답은 ApiResponse로 감싸여 있지 않으므로 res.data를 그대로 돌려준다.
   (원본 화면은 user_id를 어디에도 보내지 않는다 — 그대로 둔다.)
   =========================================================================== */

const admManualApi = {
  /** 파일 목록. params: { doc_type, category? } → [{ id, filename, doc_type, category, scope_type, fac_codes, product_name, status, ocr_used, file_size, created_at }] */
  listFiles: (params) => pyApiInstance.get('/files', { params }).then((r) => r.data),

  /**
   * 파일 한 개 업로드(+학습 시작). formData 필드: file, doc_type, scope_type, category?, product_name?, fac_codes?(JSON 문자열)
   * 원본은 타임아웃 없이 기다렸다 — 학습까지 하므로 오래 걸릴 수 있어 타임아웃을 끈다.
   */
  upload: (formData) => pyApiInstance.post('/files/upload', formData, { timeout: 0 }).then((r) => r.data),

  /** 부품매뉴얼 미분류 파일에 분류 지정 */
  updateCategory: (id, category) =>
    pyApiInstance.put(`/files/${id}/category`, { category }).then((r) => r.data),

  /** 파일 이름 바꾸기(확장자는 서버가 원래 것으로 고정, 재학습 없음) → { message, filename } | { error } */
  rename: (id, filename) =>
    pyApiInstance.put(`/files/${id}/name`, { filename }).then((r) => r.data),

  /** 파일 삭제(챗봇 지식에서도 제거됨) */
  remove: (id) => pyApiInstance.delete(`/files/${id}`).then((r) => r.data),

  /** 파일 보기 주소(iframe src / 새 창용) */
  viewUrl: (id) => `${String(pyApiInstance.defaults.baseURL).replace(/\/+$/, '')}/files/${id}/view`,

  /** 엑셀 미리보기용 — 파일 내용을 ArrayBuffer로 받는다 */
  fetchFileBuffer: (id) =>
    pyApiInstance.get(`/files/${id}/view`, { responseType: 'arraybuffer', timeout: 120000 }).then((r) => r.data),
};

export default admManualApi;
