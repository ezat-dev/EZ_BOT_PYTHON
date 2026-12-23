import { botGet, createCrudApi } from './botApi';

// 설비 마스터(bot_mst_facility)
//   list({ facType, useYn, searchVal }) → [{ id, fac_code, fac_name, fac_type, fac_no, sort_order, use_yn, created_at }]
//     — 설비 드롭다운(components/bot/FacilitySelect)도 이것을 쓴다. 설비를 저장한 뒤엔 refreshFacilities().
//   insert({ fac_code, fac_name, fac_type, fac_no, sort_order })
//   update({ id, fac_name, fac_type, fac_no, sort_order, use_yn })
//   remove({ id, use_yn }) — 삭제가 아니라 활성/비활성 토글이다. fac_name을 실어 보내면 서버가 무시한다.
//   typeList() → [{ fac_type }]
//   comment.* — 설비 상세 스펙(bot_mst_facility_comment)
//     list({ facCode }) / insert({ fac_code, col_comment, col_value, col_unit, sort_order })
//     update({ id, ...같음 }) / remove({ id }) — 논리삭제
const mstFacilityApi = {
  ...createCrudApi('/bot/mst/facility'),
  typeList: () => botGet('/bot/mst/facility/typeList/Q_S'),
  comment: createCrudApi('/bot/mst/facility/comment', {
    insert: '/save/Q_I',
    update: '/save/Q_U',
    remove: '/delete/Q_D',
  }),
};

export default mstFacilityApi;

