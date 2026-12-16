import { botGet, botPost } from './botApi';

// PLC관리 › 알람 관리 › 알람테스트 · 기타설정(범위 ↔ 온도 주소) (2026-12-07)
// 백엔드 BotAdmPlcAlarmTestController(권한 sidebar.plc_alarm_plan, 설비 범위) → Python app/core/alarm_test.py · sim_control.py
// 시뮬레이터 값만 바꾼다. 실제 PLC 에는 아무것도 쓰지 않는다.
const BASE = '/bot/adm/plc/alarmTest';

const plcAlarmTestApi = {
  /** 패턴알람 → { prod: {lotNo, prodCode, prodName, ptrnCode, workStrt} | null, ptrnFound, columnReady, simConfigured,
   *   items: [{ item, category, lo, hi, unit, loCol, hiCol, tempCol, active, pointCode, pointSaved, point, current, setValue,
   *            judge: 'in'|'low'|'high'|null, simulator, override, series }], points, errors, now } */
  pattern: (facCode) => botGet(`${BASE}/pattern/Q_S`, { facCode }),
  /** 온도 주소 PV 값 — { facCode, pointCode, action: 'value'|'release', target, rate(분당, 0 = 바로) } */
  simPoint: (body) => botPost(`${BASE}/sim/point/Q_U`, body),
  /** 패턴알람 기준 바꾸기 — { facCode, item, lo, hi } → { item, ptrnCode, lo, hi, before: {lo, hi}, source } (2026-12-08)
   *  생산 중 패턴의 원본 MES 표 + bot_mst_pattern 을 고친다 (시뮬레이터가 아니라 실제 기준값) */
  rangeSave: (body) => botPost(`${BASE}/range/Q_U`, body),
  /** 알람 비트 — { facCode, plcCode, device, mode: 'on'|'off'|'release' } */
  simAlarm: (body) => botPost(`${BASE}/sim/alarm/Q_U`, body),
  /** 고른 알람 비트 상태 → { simulator, equipId, override } */
  simAlarmState: (facCode, plcCode, device) => botGet(`${BASE}/sim/alarm/Q_S`, { facCode, plcCode, device }),
  /** 경도알람 → { schema, running: { woNo, lotNo, prodCd, prodNm, startDt, spec }, work, recent, setting, inspTypes } */
  hardness: (facCode) => botGet(`${BASE}/hardness/Q_S`, { facCode }),
  /** { facCode, woNo, surf1, surf2, surf3, core, ecd, memo } → { save, sync, syncError, run, runError } (저장 → 동기화 → 판정) */
  hardnessSave: (body) => botPost(`${BASE}/hardness/save/Q_I`, body, { timeout: 60000 }),
  /** 범위 ↔ 온도 주소 → { columnReady, items: [{ item, category, tempCol, pointCode, suggest, reason }], points, errors } */
  pairing: (facCode) => botGet(`${BASE}/pairing/Q_S`, { facCode }),
  /** { facCode, items: [{ item, pointCode }] } → { updated } */
  pairingSave: (facCode, items) => botPost(`${BASE}/pairing/save/Q_U`, { facCode, items }),
  /** { facCode, apply, overwrite } → { changes: [{ item, from, to, reason }], updated } */
  pairingAuto: (facCode, apply, overwrite = false) => botPost(`${BASE}/pairing/auto/Q_U`, { facCode, apply, overwrite }),
};

export default plcAlarmTestApi;
