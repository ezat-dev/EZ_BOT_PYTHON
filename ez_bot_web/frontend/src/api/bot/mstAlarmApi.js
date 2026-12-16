import { createCrudApi } from './botApi';

// 알람 마스터(bot_mst_alarm)
//   list({ facCode, useYn, searchVal })
//   insert({ fac_code, alarm_cd, alarm_nm })
//   update({ id, fac_code, alarm_cd, alarm_nm, use_yn })
//   remove({ id, use_yn }) — 삭제가 아니라 활성/비활성 토글이다. alarm_nm을 실어 보내면 서버가 무시한다.
const mstAlarmApi = createCrudApi('/bot/mst/alarm');

export default mstAlarmApi;
