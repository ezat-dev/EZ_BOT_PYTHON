import { botGet, botPost, createCrudApi } from './botApi';

// 패턴 관리(bot_mst_pattern)
//   list({ facCode, useYn, searchVal }) → [{ id, ptrn_code, prod_code, fac_code, fac_name, fac_no,
//                                          prod_name, prod_no, prod_model, prod_jai, prod_gyu, use_yn, ... }]
//   remove({ id, use_yn }) — 활성/비활성 토글
//   insert({ ptrn_code, fac_code, prod_code, ptrn_val_001~050, ptrn_note }) — 등록(패턴코드 중복 불가)
//   update({ id, fac_code, prod_code, ptrn_val_001~050, ptrn_note, use_yn }) — 수정(패턴코드는 안 바뀐다)
//   detail(id) → 패턴 1건 전체(ptrn_val_001~050, ptrn_note, fac_name, prod_name …)
//   prodList() → [{ prod_code, prod_name, prod_no }] (제품명 순)
//   facList() → [{ fac_code, fac_name, fac_no }] (설비명 순)
//   comment.* — 설비별 패턴 컬럼 정의(bot_mst_pattern_comment)
//     list({ facCode }) / insert({ fac_code, col_name, col_comment, col_unit, sort_order })
//     update({ id, ...같음 }) / remove({ id }) — 논리삭제
const base = createCrudApi('/bot/mst/pattern');

const mstPatternApi = {
  list: base.list,
  insert: base.insert,
  update: base.update,
  remove: base.remove,
  detail: (id) => botGet('/bot/mst/pattern/detail/Q_S', { id }),
  prodList: () => botGet('/bot/mst/pattern/prodList/Q_S'),
  facList: () => botGet('/bot/mst/pattern/facList/Q_S'),
  comment: createCrudApi('/bot/mst/pattern/comment', {
    insert: '/save/Q_I',
    update: '/save/Q_U',
    remove: '/delete/Q_D',
  }),
  // 기준 범위(bot_mst_pattern_range, 2026-12-07) — 온도·CP·속도 알람. 읽기 전용
  //   rangeList(facCode) → [{ item, category(TEMP|CP|SPEED), temp_col, lo_col, hi_col, use_yn,
  //                           temp_item, temp_unit, lo_label, lo_unit, hi_label, hi_unit }]
  rangeList: (facCode) => botGet('/bot/mst/pattern/range/list/Q_S', { facCode }),
  // (예전) 기준값·편차(bot_mst_pattern_tol) — 판정에는 더 이상 쓰지 않는다. API 만 남겨 둠
  //   tolList({ facCode, ptrnCode }) → [{ col_name, temp_col, tol_lower, tol_upper, use_yn, updated_at, updated_by }]
  //   tempCols(facCode) → [{ col_name(temp_val_NNN), col_comment, col_unit, scale_factor }] — 비교할 현재값 후보
  //   tolSave({ facCode, ptrnCode, rows: [{ col_name, temp_col, tol_lower, tol_upper, use_yn }] })
  tolList: (params) => botGet('/bot/mst/pattern/tol/list/Q_S', params),
  tempCols: (facCode) => botGet('/bot/mst/pattern/tempCols/Q_S', { facCode }),
  tolSave: (body) => botPost('/bot/mst/pattern/tol/save/Q_U', body),
};

export default mstPatternApi;
