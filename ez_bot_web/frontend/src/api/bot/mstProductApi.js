import { botGet, createCrudApi } from './botApi';

// 제품 마스터(bot_mst_product)
//   list({ corpCode, prodGubn, useYn, searchVal }) → 행마다 corp_name(거래처명 JOIN) 포함
//   corpList() → [{ corp_code, corp_name }] (활성 거래처)
//   gubnList() → [{ prd_val_007 }] (제품구분)
//   insert / update({ id, ..., use_yn })
//   remove({ id, use_yn }) — 활성/비활성 토글. prd_val_001을 실어 보내면 서버가 무시한다.
const mstProductApi = {
  ...createCrudApi('/bot/mst/product'),
  corpList: () => botGet('/bot/mst/product/corpList/Q_S'),
  gubnList: () => botGet('/bot/mst/product/gubn/Q_S'),
};

export default mstProductApi;
