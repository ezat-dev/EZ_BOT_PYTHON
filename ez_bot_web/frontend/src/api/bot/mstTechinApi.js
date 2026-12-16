import { botGet, createCrudApi } from './botApi';

// 기술정보(설비기준) 마스터(bot_mst_techin)
//   list({ techHt, useYn, searchVal })
//   htList() → [{ techin_val_002 }] (열처리종류 드롭다운)
//   insert({ tech_no, techin_val_001~003 }) / update({ id, techin_val_001~003, use_yn }) — 수정 시 tech_no는 바뀌지 않는다
//   remove({ id, use_yn }) — 활성/비활성 토글. techin_val_001을 실어 보내면 서버가 무시한다.
const mstTechinApi = {
  ...createCrudApi('/bot/mst/techin'),
  htList: () => botGet('/bot/mst/techin/htList/Q_S'),
};

export default mstTechinApi;
