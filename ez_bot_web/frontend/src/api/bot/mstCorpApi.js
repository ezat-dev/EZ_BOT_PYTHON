import { botGet, createCrudApi } from './botApi';

// 거래처 마스터(bot_mst_corp)
//   list({ corpGubn, useYn, searchVal })
//   gubnList() → [{ corp_val_017 }] (거래처구분 드롭다운, 활성 거래처 기준)
//   insert({ corp_val_001.. }) / update({ id, ..., use_yn })
//   remove({ id, use_yn }) — 삭제가 아니라 활성/비활성 토글이다. corp_val_001을 실어 보내면 서버가 무시한다.
const mstCorpApi = {
  ...createCrudApi('/bot/mst/corp'),
  gubnList: () => botGet('/bot/mst/corp/gubn/Q_S'),
};

export default mstCorpApi;
