import { botGet, botPost } from './botApi';

// 기준관리 > 설비별 PLC (/bot/mst/plcFacility) — 백엔드 BotMstPlcFacilityController
// PLC·래더 업로드 화면의 "연결 설비"와 같은 테이블(bot_adm_plc_facility)을 설비 기준으로 본다.
const BASE = '/bot/mst/plcFacility';

const mstPlcFacilityApi = {
  /** params: { useYn, searchVal } → [{ fac_code, fac_name, fac_type, use_yn, plc_count, plc_names }] */
  summary: (params) => botGet(`${BASE}/summary/Q_S`, params),
  /** → [{ id, plc_code, plc_name, plc_type, instr_set, use_yn, sort_order, fac_count, io_doc_count }] (챗봇이 찾는 순서) */
  list: (facCode) => botGet(`${BASE}/list/Q_S`, { facCode }),
  /** 그 설비의 PLC 연결을 plcIds(순서 그대로)로 바꾼다 */
  save: (facCode, plcIds) => botPost(`${BASE}/save/Q_U`, { facCode, plcIds }),

  /* ── 통신 PLC (tb_plc — 연동 출처 PLC_API, C# 게이트웨이가 접속하는 PLC) ── */
  /** → { gatewayOnline, rows: [{ plc_id, label, plc_type, ip, port, enabled, updated_at, bot_plcs, gw_ok, gw_message }] } */
  commList: () => botGet(`${BASE}/commPlc/list/Q_S`),
  /** 이 서버에서 IP:포트로 TCP 접속만 해 본다 → { plc_id, ip, port, ok, ms, message, tested_at } */
  commTest: (plcId) => botPost(`${BASE}/commPlc/test/Q_S`, { plcId }),
};

export default mstPlcFacilityApi;
