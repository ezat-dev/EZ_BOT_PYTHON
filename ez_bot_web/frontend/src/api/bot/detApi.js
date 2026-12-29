import { botGet, botPost } from './botApi';

// 감지 모델 운영 (2026-12-23) — 규칙 / 추세 / 격리 모델, 감지 결과·알림, 사건
// 백엔드 BotAdmDetController(로그인·권한 sidebar.ai_model) → Python app/api/det.py
// 입력 오류는 BotApiError.data.fields = { 칸 이름: 문구 } 로 온다(칸 옆에 표시).
const BASE = '/bot/adm/det';
const get = (name, params) => botGet(`${BASE}/${name}/Q_S`, params);
const put = (name, body, config) => botPost(`${BASE}/${name}/Q_U`, body, config);

const detApi = {
  meta: () => get('meta'),
  plcs: () => get('plcs'),
  /** → { items: [{ address, kind(WORD/BIT/ALARM), comment, description, dataType }], total, truncated } */
  tags: (plc, { q, kind } = {}) => get('tags', { plc, q, kind }),
  /** 추세 모델 DB 지표 → { facCode, tables: [{ table, name, lastAt, columns: [{ column, label, unit, count30d, limitLo, limitHi }] }] } */
  dbCols: (plc) => get('dbCols', { plc }),
  /** 래더 연관 주소 → { address, items: [{ address, kind, comment, how, outputs }], skipped, ladder } */
  related: (plc, address) => get('related', { plc, address }),
  /** 12-28 파트 3 R1 지금 값·단위 → { values: { 주소: 값 }, units: { 주소: 단위 } } (주소 쉼표 구분) */
  tagValues: (plc, address) => get('tagValues', { plc, address }),
  /** 12-28 파트 3 R3 패턴 값 칸 → { facCode, items: [{ col, label, unit }] } */
  patternCols: (plc) => get('patternCols', { plc }),
  /** 12-28 파트 3 R3 패턴 운전 결과 → { items, byPattern, total } */
  patternRuns: (params) => get('patternRuns', params),
  models: (params) => get('models', params),
  /** → { model, periods, versions, audits, recent } */
  model: (id) => get('model', { id }),
  save: (body) => put('modelSave', body),
  remove: (modelId) => botPost(`${BASE}/modelDelete/Q_D`, { modelId }),
  periodSave: (body) => put('periodSave', body),
  periodDelete: (modelId, periodId) => put('periodDelete', { modelId, periodId }),
  train: (modelId) => put('train', { modelId }, { timeout: 180000 }),
  scoreDist: (id, days, source = 'operate') => get('scoreDist', { id, days, source }),
  results: (params) => get('results', params),
  status: () => get('status'),
  alerts: (params) => get('alerts', params),
  opinion: (body) => put('opinion', body),
  events: (params) => get('events', params),
  eventSave: (body) => put('eventSave', body),
  eventUpdate: (body) => put('eventUpdate', body),
  missed: (params) => get('missed', params),
  stats: (params) => get('stats', params),
  recalc: (body) => put('recalc', body, { timeout: 180000 }),
  runNow: () => put('runNow', {}, { timeout: 120000 }),
  /** 12-24 판정 주기 저장 { stepMin: 5|10|15|30 } → { stepMin, before } */
  stepSave: (stepMin) => put('stepSave', { stepMin }),
  /** 12-24 추세 "현재 판정 미리보기" — 저장 없이 지금 입력으로 한 번 계산 → { level, levelName, n, slope, now, lo, hi, direction, hours, detail } */
  trendPreview: (body) => put('trendPreview', body, { timeout: 90000 }),
};

// 12-29 파트 5 — 비가동 이력. 권한이 모델 관리와 따로라 중계 경로도 따로(BotAdmDowntimeController, sidebar.det_downtime)
const DT_BASE = '/bot/adm/downtime';
export const downtimeApi = {
  /** → { plcs, causes: [{ code, name }], statuses, results, maxDays } */
  meta: () => botGet(`${DT_BASE}/meta/Q_S`),
  /** → { items, total, unentered } — 미입력 건이 위 */
  list: (params) => botGet(`${DT_BASE}/list/Q_S`, params),
  /** → { item, history: [{ action, actionName, changedBy, changedAt, changes: [{ field, before, after }] }] } */
  detail: (id) => botGet(`${DT_BASE}/detail/Q_S`, { id }),
  /** { dtId, action: CONFIRM|PLANNED|NOT_DT|EDIT, causeCode, actionText, resultCode } */
  save: (body) => botPost(`${DT_BASE}/save/Q_U`, body),
};

export default detApi;

/** 'YYYY-MM-DDTHH:mm' (datetime-local) ↔ Date */
export function localInput(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function hoursAgo(h) {
  return localInput(new Date(Date.now() - h * 3600 * 1000));
}

export const LEVEL_NAME = { NORMAL: '정상', OBSERVE: '주의', CAUTION: '경고', WARNING: '심각', NODATA: '데이터 부족', SKIP: '대상 외' };

/** 12-24 시간(소수) → 'N시간 M분' (분 반올림) — 추세 도달 예상·알림 기준 */
export function fmtHours(h) {
  if (h === null || h === undefined || h === '' || !Number.isFinite(Number(h))) return '-';
  const m = Math.max(0, Math.round(Number(h) * 60));
  const hh = Math.floor(m / 60);
  const mm = m % 60;
  if (hh && mm) return `${hh}시간 ${mm}분`;
  return hh ? `${hh}시간` : `${mm}분`;
}

/** 숫자 보기 좋게 — 정수면 정수, 아니면 소수 3자리까지 */
export function fmtNum(v) {
  if (v === null || v === undefined || v === '') return '-';
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  if (Math.abs(n - Math.round(n)) < 1e-9) return String(Math.round(n));
  return Math.abs(n) < 100 ? String(Number(n.toFixed(3))) : n.toFixed(1);
}
