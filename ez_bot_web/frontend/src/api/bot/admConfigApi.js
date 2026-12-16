import { botPost } from './botApi';

/* 챗봇 동작 설정(bot_adm_config / bot_adm_alarm_config) — BotAdmConfigController.
   원본처럼 조회도 전부 POST다. */
const BASE = '/bot/adm/config';

const admConfigApi = {
  /** → { REPEATED_ALARM_MANUAL_ENABLED: 'Y', REPEATED_ALARM_THRESHOLD: '3', … } */
  list: () => botPost(`${BASE}/list/Q_S`),
  /** { 키: 값 } 를 그대로 upsert */
  save: (values) => botPost(`${BASE}/save/Q_U`, values),
  /** 설비의 알람(발생 이력 기준)별 개별 설정 → [{ fac_code, alarm_cd, alarm_nm, total_occurred, use_yn, threshold }] */
  alarmList: (facCode) => botPost(`${BASE}/alarm/list/Q_S`, { facCode }),
  /** { facCode, alarm_cd, alarm_nm, use_yn, threshold } */
  alarmSave: (body) => botPost(`${BASE}/alarm/save/Q_U`, body),
  /** { facCode, alarm_cd } — 개별 설정을 지워 전역 기본값으로 되돌린다 */
  alarmDelete: (body) => botPost(`${BASE}/alarm/delete/Q_D`, body),
  /** 알람별 매뉴얼 요약 캐시 → [{ cache_key, alarm_nm, manual_summary, updated_at }] (예전엔 Python 직통) */
  manualCacheList: (facCode) => botPost(`${BASE}/alarm/manualCache/list/Q_S`, { facCode }),
  /** 캐시 한 건 삭제 → 지운 건수 */
  manualCacheDelete: (facCode, alarmNm) => botPost(`${BASE}/alarm/manualCache/delete/Q_D`, { facCode, alarmNm }),
};

export default admConfigApi;
