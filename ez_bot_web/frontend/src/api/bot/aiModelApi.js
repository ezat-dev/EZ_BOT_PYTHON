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
  testPeriods: (targetId) => botGet(`${BASE}/testPeriods/Q_S`, { targetId }),
  /** modelId 없으면 등록, 있으면 수정 → { model, created } */
  save: (body) => botPost(`${BASE}/save/Q_U`, body),
  remove: (modelId) => botPost(`${BASE}/delete/Q_D`, { modelId }),
  /** 테스트 실행(저장 안 함) → { result } */
  test: (body) => botPost(`${BASE}/test/Q_S`, body, { timeout: 60000 }),
};

export default aiModelApi;
