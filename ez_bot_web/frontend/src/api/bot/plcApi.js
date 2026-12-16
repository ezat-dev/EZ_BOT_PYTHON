import { botGet, botPost } from './botApi';
import { botUpload } from './botFile';

// PLC 래더 조건트리 (/bot/adm/plc) — 백엔드 BotAdmPlcController
const BASE = '/bot/adm/plc';

const plcApi = {
  /* ── PLC ── */
  /** params: { facCode(그 설비에 연결된 PLC만), useYn, searchVal }
   *  → [{ id, plc_code, plc_name, instr_set, plc_type, fac_codes: ['2420M011', …], fac_names('침탄로 6호, …'),
   *       sort_order, use_yn, category_count, comment_count }] */
  list: (params) => botGet(`${BASE}/list/Q_S`, params),
  /** fac_codes: 연결 설비 배열(고른 순서) — 그 목록으로 통째로 바꾼다. 빼고 보내면 연결은 그대로. */
  insert: (body) => botPost(`${BASE}/save/Q_I`, body),
  update: (body) => botPost(`${BASE}/save/Q_U`, body),
  /** { id, use_yn } */
  toggle: (body) => botPost(`${BASE}/save/Q_D`, body),
  /** 삭제하면 같이 지워지는 건수 → { category_count, output_count, comment_count, facility_count } */
  deleteSummary: (id) => botGet(`${BASE}/delete/summary/Q_S`, { id }),
  /** PLC 삭제(되돌릴 수 없음) — 분류·래더·코멘트·설비 연결·테스트 현재값까지 같이 지워진다 */
  remove: (id) => botPost(`${BASE}/delete/Q_D`, { id }),

  /** → [{ id, category_code, category_name, file_name, output_count, node_count, incomplete_count,
   *       unknown_summary(JSON 문자열), uploaded_at, uploaded_by, parsed_at, has_raw_csv }] */
  categoryList: (plcId) => botGet(`${BASE}/category/list/Q_S`, { plcId }),
  /** 업로드한 원본 CSV 보기 → { id, category_code, category_name, file_name, preamble[], header[], rows[[...]], row_count, raw_csv } */
  categoryContent: (id) => botGet(`${BASE}/category/content/Q_S`, { id }),

  /* ── 래더 ── */
  /** → { categoryId, categoryCode, categoryName, fileName, replacedOutputCount, outputCount, nodeCount,
   *       incompleteCount, unknownInstructions: { LDP: { count, sampleSteps } }, message } */
  upload: ({ plcId, categoryCode, categoryName, file }) => {
    const fd = new FormData();
    fd.append('plcId', plcId);
    fd.append('categoryCode', categoryCode);
    if (categoryName) fd.append('categoryName', categoryName);
    fd.append('file', file);
    return botUpload(`${BASE}/ladder/upload/P_IU`, fd);
  },
  /**
   * PLC 프로그램 파일(GX Works2 .gxw) 직접 업로드 — 프로그램(POU)마다 분류로 저장 + 디바이스 코멘트 채우기
   * → { cpu, plcInformation, programs: [{ program, categoryCode, instructionCount, inferred, ok, result(upload 결과) | message }],
   *     commentTotal, commentSaved, commentCount }
   */
  uploadProject: ({ plcId, file, overwriteComments = false }) => {
    const fd = new FormData();
    fd.append('plcId', plcId);
    fd.append('overwriteComments', overwriteComments ? 'true' : 'false');
    fd.append('file', file);
    return botUpload(`${BASE}/ladder/project/upload/P_IU`, fd);
  },
  /** categoryId를 빼면 그 PLC의 분류 전부 → [결과…] (upload와 같은 모양) */
  reparse: (plcId, categoryId) => {
    const q = new URLSearchParams({ plcId });
    if (categoryId != null) q.append('categoryId', categoryId);
    return botPost(`${BASE}/ladder/reparse/P_IU?${q.toString()}`);
  },
  /** → [{ device, output_count, control_types("OUT,SET"), category_codes("AUTO,DATA"), category_count, incomplete_yn }] */
  devices: ({ plcId, searchVal, multiCategory, limit }) =>
    botGet(`${BASE}/ladder/devices/Q_S`, { plcId, searchVal, multiCategory, limit }),
  /** → { device, outputs: { OUT: [{ outputId, categoryCode, categoryName, section, startStepNo, endStepNo, incomplete, tree }] … } } */
  device: (plcId, device, depth = 0) => botGet(`${BASE}/ladder/device/Q_S`, { plcId, device, depth }),

  /* ── 현재값 (지금은 테스트 테이블 bot_adm_plc_test_value, 나중에 실제 PLC — API는 그대로) ── */
  /** devices: 배열 → { M302: 1, R712: 350 } (값이 없는 디바이스는 빠진다) */
  values: (plcId, devices) => botGet(`${BASE}/ladder/values/Q_S`, { plcId, devices: devices.join(',') }),
  /** 테스트용 값 쓰기 */
  saveValue: (plcId, device, value) => botPost(`${BASE}/ladder/value/save/Q_U`, { plcId, device, value }),

  /* ── 실제 PLC 현재값 (자바 → Python(ez_bot) → PLC 값 출처: 수집기(BIGDATA) 또는 C# → PLC(PLC_API), 읽기 전용) ── */
  /**
   * "새로고침"을 누를 때만 부른다(자동 반복 조회 금지). 최대 100개.
   * → { ok, readAt, fromCache, retryAfterSec, state, message, warnings[], skippedCount,
   *     values: { M302: { ok, on }, C190: { ok, on, current }, D100: { ok, value, judgeable:false },
   *               Q5: { ok:false, reason, message } … }, lastReadAt? }
   * ⚠️ 타임아웃 30초 — Python이 같은 PLC를 5초에 한 번만 읽어서 최대 5초를 기다렸다 합쳐 읽고,
   *    자바는 Python을 20초까지 기다린다 (기본 10초로는 모자랄 수 있다).
   */
  readPlc: (plcId, devices) => botPost(`${BASE}/ladder/read/Q_S`, { plcId, devices }, { timeout: 30000 }),

  /* ── 이상현상(래더 진단) 설명 — 챗봇이 저장해 둔 설명을 보고·고치고·지운다 ── */
  /** device 를 비우면 그 PLC 전체 → [{ id, device, output_id, control_type, state_key, facts, answer, source, hit_count,
   *   created_at, updated_at, output_exists }] (output_exists=0 이면 래더가 바뀌어 없어진 출력) */
  /* ── 신호 "ON일 때 의미" (/bot/adm/plc/signal) ── */
  /** → { summary: {total, admin, alarm_tag, comment, ladder, check, fault, normal, none, unknown},
   *     items: [{ device, comment, meaning(FAULT|NORMAL|NONE|null), source, reason, check, admin, usage{nc,no} }] } */
  signalList: (plcId, force) => botGet('/bot/adm/plc/signal/list/Q_S', { plcId, force: force ? true : undefined }),
  /** items: [{ device, meaning: FAULT|NORMAL|NONE|null(확정 취소) }] → { saved } */
  signalSave: (plcId, items) => botPost('/bot/adm/plc/signal/save/Q_U', { plcId, items }),
  /* ── 알람 예상 규칙 (/bot/adm/plc/alarmRule) — ② 값 추세 ── */
  /** → { items: [{ device, comment, label, storeMode, rule }], ruleCount } */
  alarmRuleList: (plcId) => botGet('/bot/adm/plc/alarmRule/list/Q_S', { plcId }),
  /** → { alarm, direction, ladder: [{ device, op, const, via, rule, collected }], similar: [{ pv_tag, comment, score }] } */
  alarmRuleSuggest: (plcId, device) => botGet('/bot/adm/plc/alarmRule/suggest/Q_S', { plcId, device }),
  /** → { pvTag, series, onsets24h, onsetCount7d, onsetStats, current, evaluation } */
  alarmRulePreview: (plcId, device, pvTag, rule) => botPost('/bot/adm/plc/alarmRule/preview/Q_S', { plcId, device, pvTag, rule }),
  /** body: { plcId, device, rule_type, pv_tag, sp_tag, limit_value, dev_limit, unit, hold_sec, lead_min, status, note } → { id } */
  alarmRuleSave: (body) => botPost('/bot/adm/plc/alarmRule/save/Q_U', body),

  /* ── 배너 알림 설정 (/bot/adm/plc/banner) — 위젯 상단 배너 종류·테스트 ── */
  bannerSettings: () => botGet('/bot/adm/plc/banner/settings/Q_S'),
  bannerSave: (body) => botPost('/bot/adm/plc/banner/settings/save/Q_U', body),
  bannerPreview: (facCode) => botGet('/bot/adm/plc/banner/preview/Q_S', { facCode }),
  bannerTables: () => botGet('/bot/adm/plc/banner/tables/Q_S'),
  bannerTest: (body) => botPost('/bot/adm/plc/banner/test/Q_U', body),
  bannerTestClear: (facCode) => botPost('/bot/adm/plc/banner/test/clear/Q_U', { facCode }),

  /* ── 알림 (설비알람·경도·온도·CP·속도) — 같은 /bot/adm/plc/banner 아래 ── */
  /** 판정 상태 (items 는 예전 호환용 빈 목록) → { items:[{ item, unit, facilities }], status:{ lastRun, lastError, facilities } } */
  noticeItems: () => botGet('/bot/adm/plc/banner/notice/items/Q_S'),
  /** params: { facCode, openOnly } 또는 이력 { facCode, dateFrom, dateTo, category, status } → { items, summary } */
  noticeList: (params) => botGet('/bot/adm/plc/banner/notice/list/Q_S', params),
  /** { facCode, category, level('fault'|'warning'), item, content, minutes, plcCode?, device? } */
  noticeTest: (body) => botPost('/bot/adm/plc/banner/notice/test/Q_U', body),
  /** { facCode? } — 빼면 전체 설비 판정 */
  noticeRun: (facCode) => botPost('/bot/adm/plc/banner/notice/run/Q_U', facCode ? { facCode } : {}),

  /* ── 알람 관리 (/bot/adm/plc/alarmPlan) — 우선순위·횟수, 발생 달력 ── */
  /** → { items:[{ fac_code, fac_name, plc_count }] } */
  alarmPlanFacilities: () => botGet('/bot/adm/plc/alarmPlan/facilities/Q_S'),
  /** → { items:[{ plcCode, plcName, device, name, priority, notifyCount, useYn, saved }], plcs, errors } */
  alarmPolicy: (facCode) => botGet('/bot/adm/plc/alarmPlan/policy/Q_S', { facCode }),
  alarmPolicySave: (facCode, items) => botPost('/bot/adm/plc/alarmPlan/policy/save/Q_U', { facCode, items }),
  /** month 'YYYY-MM' → { days:[{ date, total, alarms }], maxPerDay } */
  alarmPlanMonth: (facCode, month) => botGet('/bot/adm/plc/alarmPlan/month/Q_S', { facCode, month }),
  /** → { items:[{ plcCode, device, occurCount, durationMin, note }], total, maxPerDay, defaultDuration } */
  alarmPlanDay: (facCode, date) => botGet('/bot/adm/plc/alarmPlan/day/Q_S', { facCode, date }),
  alarmPlanDaySave: (facCode, date, items) => botPost('/bot/adm/plc/alarmPlan/day/save/Q_U', { facCode, date, items }),
  alarmPlanCopy: (facCode, fromDate, toDates) => botPost('/bot/adm/plc/alarmPlan/copy/Q_U', { facCode, fromDate, toDates }),
  alarmPlanRange: (facCode, fromDate, start, end) => botPost('/bot/adm/plc/alarmPlan/range/Q_U', { facCode, fromDate, start, end }),
  /** → { enabled, defaultDuration, simConfigured, status } */
  alarmPlanSwitch: () => botGet('/bot/adm/plc/alarmPlan/switch/Q_S'),
  alarmPlanSwitchSave: (enabled) => botPost('/bot/adm/plc/alarmPlan/switch/save/Q_U', { enabled }),
  /** minutes 0(실제 설비 연동) | 2(시험용) — 기본값과 오늘 이후 모든 계획 행 → { updated } */
  alarmPlanDefaultDuration: (minutes) => botPost('/bot/adm/plc/alarmPlan/defaultDuration/Q_U', { minutes }),
  /** → { items:[{ onAt, offAt, plcCode, device, seq, status, message }] } */
  alarmPlanRuns: (facCode, date) => botGet('/bot/adm/plc/alarmPlan/runs/Q_S', { facCode, date }),
  symptomList: (plcId, device) => botGet(`${BASE}/symptom/list/Q_S`, { plcId, device }),
  /** 고치면 source=ADMIN — 이후 LLM이 덮어쓰지 않는다 */
  symptomSave: (plcId, id, answer) => botPost(`${BASE}/symptom/save/Q_U`, { plcId, id, answer }),
  /** scope: 'one'(id) | 'device'(device) | 'orphans'(없어진 출력) | 'all' → 지운 행 수 */
  symptomDelete: (plcId, scope, { id, device } = {}) => botPost(`${BASE}/symptom/delete/Q_D`, { plcId, scope, id, device }),

  /* ── 디바이스 코멘트 ── */
  /** → [{ device, comment, updated_at, updated_by }] */
  commentList: (plcId, searchVal, limit) => botGet(`${BASE}/comment/list/Q_S`, { plcId, searchVal, limit }),
  /** comment가 비어 있으면 지운다 */
  saveComment: (plcId, device, comment) => botPost(`${BASE}/comment/save/Q_U`, { plcId, device, comment }),
  /** GX Works 디바이스 코멘트 CSV → { total, skipped, commentCount } */
  uploadComments: (plcId, file) => {
    const fd = new FormData();
    fd.append('plcId', plcId);
    fd.append('file', file);
    return botUpload(`${BASE}/comment/upload/P_IU`, fd);
  },

  /* ── I/O 마스터 (bot_adm_plc_io_point) — 백엔드 BotAdmPlcIoController ── */
  /** params: { plcId, ioKind(IN/OUT/AI/AO/M), searchVal } → [{ device, io_kind, signal_name, …, is_sample, sort_order, ladder_comment }] */
  ioList: (params) => botGet(`${BASE}/io/list/Q_S`, params),
  /** 래더에 나오는데 아직 등록 안 된 X/Y → [{ device, comment }] */
  ioCandidates: (plcId) => botGet(`${BASE}/io/candidates/Q_S`, { plcId }),
  /** { plcId, origDevice(고칠 때 원래 주소), device, io_kind, … } */
  ioSave: (body) => botPost(`${BASE}/io/save/Q_U`, body),
  /** → 추가된 수 */
  ioImport: (plcId, devices) => botPost(`${BASE}/io/import/Q_I`, { plcId, devices }),
  /** → 지운 수 */
  ioDelete: (plcId, devices) => botPost(`${BASE}/io/delete/Q_D`, { plcId, devices }),
  /** 이 PLC의 "예시 데이터" 표시를 모두 해제 → 바뀐 수 */
  ioClearSample: (plcId) => botPost(`${BASE}/io/sample/clear/Q_U`, { plcId }),

  /* ── 명령 사전 ── */
  instructionList: (params) => botGet(`${BASE}/instruction/list/Q_S`, params),
  /** → [{ instr_set, instr_count, active_count }] */
  instructionSets: () => botGet(`${BASE}/instruction/sets/Q_S`),
  instructionInsert: (body) => botPost(`${BASE}/instruction/save/Q_I`, body),
  instructionUpdate: (body) => botPost(`${BASE}/instruction/save/Q_U`, body),
  /** { id, use_yn } */
  instructionToggle: (body) => botPost(`${BASE}/instruction/save/Q_D`, body),
};

export default plcApi;
