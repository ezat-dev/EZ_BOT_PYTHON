import { botGet, createCrudApi } from './botApi';

// 사용자 관리(bot_mst_user)
//   list({ userBuso, useYn, searchVal }) → [{ id, user_val_001..019, sort_order, use_yn, created_at }]
//   insert({ user_val_002 이름, user_val_011 아이디, user_val_003 부서, user_val_004 직책, user_val_013 핸드폰,
//            user_val_008 등급명, user_val_009 등급코드(0~3), user_val_005 비고, sort_order })
//   update({ id, ...위와 같음, use_yn })
//   remove({ id, use_yn }) — 삭제가 아니라 활성/비활성 토글이다.
//   busoList() → [{ user_val_003 }] (사용 중인 사용자의 부서)
const mstUserApi = {
  ...createCrudApi('/bot/mst/user'),
  busoList: () => botGet('/bot/mst/user/buso/Q_S'),
};

export default mstUserApi;
