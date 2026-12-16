import { botGet, botPost } from './botApi';

// 알람 관리 › 기타설정 › 설비 파라미터 (/bot/adm/plc/tempPoint) — 백엔드 BotAdmPlcTempPointController → Python app/core/temp_points.py
// EZ BigData 수집기의 설비별 파라미터 표(temp_point: 온도·속도·CP·기타)를 조회·추가·변경·삭제한다 — 이것들은 PLC 에 쓰지 않는다.
// 2026-12-07 설정값(SV) 쓰기(writeSv) — PLC 에 씀. 메인관리자만, 시뮬레이터 PLC 만(실제 PLC 는 챗봇 서버가 막음).
const BASE = '/bot/adm/plc/tempPoint';

const plcTempPointApi = {
  /**
   * facCode 를 빼면 전체 → { canEdit, now,
   *   facilities: [{ facCode, facName, unitId, unitName, plcs: [{ equipId, code, name, connected }] }],
   *   points: [{ pointId, unitId, facCode, kind(TEMP|SPEED|CP|ETC), kindName, code, name, equipId, plcName, pvAddress, svAddress,
   *              dataType, scale, unitLabel, simMin, simMax, svMin, svMax, sortOrder, enabled, description, updatedAt, updatedBy,
   *              pv: null | { address, collected, tagId, value, quality, ts }, sv: (같은 모양) }] }
   */
  list: (facCode) => botGet(`${BASE}/list/Q_S`, { facCode }),
  /** 주소 고르기 → { items: [{ equipId, plcCode, address, comment, name, description, dataType, collected }], total, truncated } */
  tags: (facCode, q, equipId) => botGet(`${BASE}/tags/Q_S`, { facCode, q, equipId }),
  /** pointId 없으면 추가(facCode·code·name·equipId 필수), 있으면 보낸 항목만 변경(null = 비우기)
   *  → { point, tags: [{ role, address, tagId, dataType, scale, action }], note } */
  save: (body) => botPost(`${BASE}/save/Q_U`, body, { timeout: 30000 }),
  /** 표에서만 지움(태그는 계속 수집) */
  remove: (pointId) => botPost(`${BASE}/delete/Q_D`, { pointId }),
  /**
   * 설정값(SV) 쓰기 (메인관리자만). value 는 화면 단위(℃·%C·Hz …).
   * dryRun=true → 검사만 { address, before, value, raw, simulated, unitLabel, svMin, svMax, writeAllowed, blockReason }
   * dryRun=false → 챗봇 서버가 다시 검사 후 시뮬레이터 PLC 만 씀 { result: OK|MISMATCH|FAIL, readBack, before, value, raw, note, message }
   */
  writeSv: (pointId, value, dryRun) => botPost(`${BASE}/sv/Q_U`, { pointId, value, dryRun: Boolean(dryRun) }, { timeout: 30000 }),
  /** 설정값 쓰기 이력(최근 것부터) → { count, writes: [{ logId, ts, pointId, facCode, code, name, unitLabel, address, oldValue, newValue, raw, readBack, result, message, user }] } */
  writes: (params) => botGet(`${BASE}/writes/Q_S`, params || {}),
};

export default plcTempPointApi;
