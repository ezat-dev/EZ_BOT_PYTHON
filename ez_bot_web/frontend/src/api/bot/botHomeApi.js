import pyApiInstance from './pyApiInstance';

/* ===========================================================================
   EZ BOT 메인화면(home.jsp) — Python API 직통. 원본과 같이 로그인 없이 부른다.
   =========================================================================== */

const body = (res) => res.data;

const botHomeApi = {
  /** 설비 현황 → { facilities: [{ fac_code, fac_name, active_lot_count, active_alarm_count }] } */
  /** userId 를 주면 그 사람이 볼 수 있는 설비만(사용자별 설비 제한, 2026-12-07) */
  facilitySummary: (userId) => pyApiInstance.get('/facility/summary-all', { params: userId ? { user_id: userId } : {} }).then(body),

  /** 시연 테스트 시나리오 → { text } */
  demoScript: () => pyApiInstance.get('/demo-script').then(body),
  saveDemoScript: (text) => pyApiInstance.post('/demo-script', { text }).then(body),
};

export default botHomeApi;
