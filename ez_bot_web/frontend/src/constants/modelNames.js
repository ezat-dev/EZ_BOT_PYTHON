/**
 * 모델 이름 문구 — 한 곳에서 관리 (2026-12-28 명명 규칙 보완, 통합 요청서 파트 1)
 *   사이드바 = 약칭, 화면 제목·선택 목록 = 정식 이름 + 한글 병기, 목록 종류 열·알림 근거 열 = 약칭(마우스를 올리면 정식 이름 + 한 줄 설명).
 *   ⚠️ 서버·DB 의 종류 값(RULE / TREND / ISOLATION / BOOSTING)은 그대로 — 화면에 보일 때만 여기서 바꾼다.
 *   ⚠️ 알림 메시지 본문에는 모델 이름을 넣지 않는다(현상 문장으로).
 */
export const MODEL_NAMES = {
  RULE: { full: 'Rule', short: 'Rule', ko: '규칙', desc: '정한 기준과 현재 값을 비교합니다. 기준을 벗어났는지 확인합니다.' },
  TREND: { full: 'Limit Approach', short: 'Limit', ko: '한계 접근', desc: '변화 속도로 계산해서 한계에 닿기까지 남은 시간을 알려 줍니다.' },
  ISOLATION: { full: 'Isolation Forest', short: 'Isolation', ko: '격리', desc: '평소 기간을 배우고, 값의 조합이 평소와 다른 정도를 점수로 보여 줍니다.' },
  BOOSTING: { full: 'Gradient Boosting', short: 'Boosting', ko: '부스팅', desc: '정답이 쌓인 기록으로 학습해서 문제 발생이나 경도를 미리 예측합니다.' },
};

/** 정식 이름 + 한글 병기 — 예: 'Limit Approach (한계 접근)' */
export const modelTitle = (code) => (MODEL_NAMES[code] ? `${MODEL_NAMES[code].full} (${MODEL_NAMES[code].ko})` : code ?? '');
/** 약칭 — 예: 'Limit' */
export const modelShort = (code) => MODEL_NAMES[code]?.short ?? code ?? '';
/** 마우스를 올렸을 때 — 정식 이름(한글) + 한 줄 설명 */
export const modelTip = (code) => (MODEL_NAMES[code] ? `${modelTitle(code)} — ${MODEL_NAMES[code].desc}` : '');
/** 여러 모델을 약칭으로 나열 — 예: 'Rule·Limit·Isolation' */
export const modelShorts = (codes) => codes.map(modelShort).join('·');
