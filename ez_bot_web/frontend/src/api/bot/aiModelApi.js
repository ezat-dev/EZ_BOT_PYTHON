import { botGet, botPost } from './botApi';

// 추론모델관리 (2026-12-21) — 격리 / 랜덤 / 부스팅 모델 화면 공통
// 백엔드 BotAdmAiModelController(로그인·권한 sidebar.ai_model) → Python app/api/ai_models.py
// 입력 오류는 BotApiError.data.fields = { 칸 이름: 문구 } 로 온다(칸 옆에 표시).
const BASE = '/bot/adm/ai/model';

const aiModelApi = {
  /** → { items: [{ no, modelId, modelName, algoType, targetId, targetName, stateName, activeVersion, status, statusName, useYn, updatedAt, updatedBy }], total, page, size } */
  list: (params) => botGet(`${BASE}/list/Q_S`, params),
  /** → { params: [{ code, label, type, default, min, max, help, choices }], eventTypes, states, levels, thresholdColumn, thresholdExample } */
  defaults: (algo) => botGet(`${BASE}/defaults/Q_S`, { algo }),
  features: () => botGet(`${BASE}/features/Q_S`),
  targets: () => botGet(`${BASE}/targets/Q_S`),
  /** → { model, audits } */
  detail: (id) => botGet(`${BASE}/detail/Q_S`, { id }),
  versions: (id) => botGet(`${BASE}/versions/Q_S`, { id }),
  /** horizonDays(부스팅)를 주면 끝을 '지금 − 예측 기간'으로 당긴다(그 뒤는 정답을 아직 모름) */
  testPeriods: (targetId, horizonDays) => botGet(`${BASE}/testPeriods/Q_S`, horizonDays ? { targetId, horizonDays } : { targetId }),
  /** modelId 없으면 등록, 있으면 수정 → { model, created } */
  save: (body) => botPost(`${BASE}/save/Q_U`, body),
  remove: (modelId) => botPost(`${BASE}/delete/Q_D`, { modelId }),
  /** 테스트 실행(저장 안 함) → { result } */
  test: (body) => botPost(`${BASE}/test/Q_S`, body, { timeout: 60000 }),
  /** 부스팅 테스트 실행(12-29 6단계 B) — 저장 학습과 같은 코드, 저장 안 함 → { result: { kind, trained, reason, valid, usage, evalNote, elapsedMs } } */
  testRun: (body) => botPost(`${BASE}/testRun/Q_S`, body, { timeout: 80000 }),
  /** 저장 전 학습 가능 여부 점검(읽기만, 서버 10초 제한) → { check: { verdict: OK|LACK_ROWS|LACK_EVENTS|UNKNOWN, rows, events, minRows, minEvents } } */
  check: (body) => botPost(`${BASE}/check/Q_S`, body, { timeout: 15000 }),
  /** 학습 실행(부스팅) → { train: { versionNo, status, statusName, evalNote, trained } } */
  train: (modelId) => botPost(`${BASE}/train/Q_U`, { modelId }, { timeout: 60000 }),
  /** 저장된 버전으로 최근 시간 다시 예측 → { predict: { status: OK|INPUT_MISMATCH|NO_ROW, t, value, level, levelName, message } } */
  versionPredict: (modelId, versionNo) => botPost(`${BASE}/versionPredict/Q_S`, { modelId, versionNo }, { timeout: 30000 }),
  /** 운영 적용(12-28 후속 3) — 이전 운영 버전은 보관 → { activate: { versionNo, message, warnings } } */
  activate: (modelId, versionNo) => botPost(`${BASE}/activate/Q_U`, { modelId, versionNo }),
  /** 운영 해제 — 열린 알림을 닫는다 → { deactivate: { versionNo, closedAlerts } } */
  deactivate: (modelId) => botPost(`${BASE}/deactivate/Q_U`, { modelId }),
  /** 운영 예측 최근 결과·알림 → { oper: { activeVersion, useYn, alert, results: [{ t, value, level, levelName, detail, versionNo }], alerts } } */
  oper: (id) => botGet(`${BASE}/oper/Q_S`, { id }),
  /** 값 예측 제품별 모델 현황(12-29 파트 4 5c) → { status: { items, rule } } */
  valueStatus: () => botGet(`${BASE}/valueStatus/Q_S`, {}),

  // 알람별 지표 주소 (2026-12-22) — 알람 하나에 주소 목록 1벌(격리·랜덤·부스팅 공통)
  /** → { items: [{ plcCode, plcName, facName, alarmsSet }], methods: { WORD, BIT }, windows, maxItems, defaultMethod, defaultWindow } */
  alarmAddrPlcs: () => botGet(`${BASE}/alarmAddr/plcs/Q_S`),
  /** → { items: [{ device, comment, label, count, missing? }], setCount } */
  alarmAddrAlarms: (plcCode) => botGet(`${BASE}/alarmAddr/alarms/Q_S`, { plcCode }),
  /** → { items: [{ address, kind, comment, description, dataType, isAlarm }], total, truncated } */
  alarmAddrTags: (plcCode, { q, kind } = {}) => botGet(`${BASE}/alarmAddr/tags/Q_S`, { plcCode, q, kind }),
  /** → { items: [{ address, kind, aggMethod, aggWindow, note, comment }], updatedBy, updatedAt, audits } */
  alarmAddrDetail: (plcCode, alarmTag) => botGet(`${BASE}/alarmAddr/detail/Q_S`, { plcCode, alarmTag }),
  /** 알람의 목록을 통째로 저장 → detail 과 같은 모양 + summary */
  alarmAddrSave: (body) => botPost(`${BASE}/alarmAddr/save/Q_U`, body),
};

export default aiModelApi;
