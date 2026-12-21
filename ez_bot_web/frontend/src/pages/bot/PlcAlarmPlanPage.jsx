import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import './PlcAlarmPlanPage.css';
import './PlcBannerPage.css';
import './PlcTempPointPage.css';
import './PlcSimPanelPage.css';
import '../../components/bot/alarmUnified/AlarmUnified.css';
import NotifyTab from '../../components/bot/sysSettings/NotifyTab';
import { useFacilities } from '../../components/bot/FacilitySelect';
import { useBotAuth } from '../../context/BotAuthContext';
import { HistoryTab, OpenNoticeList } from './PlcBannerPage';
import { TempPointContent } from './PlcTempPointPage';
import { SimPanelFrame } from './PlcSimPanelPage';
import EquipAlarmTest from '../../components/bot/alarmUnified/EquipAlarmTest';
import PatternAlarmTest from '../../components/bot/alarmUnified/PatternAlarmTest';
import HardnessAlarmTest from '../../components/bot/alarmUnified/HardnessAlarmTest';
import PatternPointPairing from '../../components/bot/alarmUnified/PatternPointPairing';

/**
 * PLC관리 › 알람 관리 (/bot/adm/plc/alarmPlan) — 2026-12-07 알람 이력·온도 주소 관리·시뮬레이터 값 변경을 합친 한 화면
 *   탭        알람이력(이력 | 발생 중) · 알람테스트(설비알람 | 패턴알람 | 경도알람) · 알람설정(우선순위·횟수)
 *             · 기타설정(알림 설정 | 발생 달력 | 설비 파라미터(구 온도 주소 관리) | 범위↔온도 주소 | 시뮬레이터 값 변경 | 판정 상태)
 *   주소      ?tab=hist|test|policy|etc &sub=… &kind=equip|pattern|hardness (예전 주소 /plc/banner·/plc/tempPoint·/plc/sim 은 여기로)
 *   권한      sidebar.plc_alarm_plan 이면 모든 탭 (알람 이력·온도 주소·시뮬레이터 API 는 각자 권한 또는 이 권한)
 *   모든 설비에 걸리는 설정(달력대로 알람 발생시키기·기본 지속 시간)은 메인관리자만 바꾼다.
 *
 *   우선순위·횟수  설비 알람(수집기 ALARM 태그)마다 긴급/일반, 일반이면 그날 N번째 발생부터 알림 (bot_adm_alarm_policy)
 *   발생 달력      날짜별로 어떤 알람을 몇 번 켤지 (bot_adm_alarm_plan, 하루 합계 50건 이하, 2026-12-16)
 *                  "달력대로 알람 발생시키기"를 켜면 Python 서버가 1분마다 시뮬레이터 알람 비트를 계획대로 켜고 끈다.
 * 로직은 Python app/core/alarm_plan.py, 자바는 로그인·권한(sidebar.plc_alarm_plan)만 본다.
 */
const MAX_PER_DAY = 50;   // 서버 alarm_plan.MAX_PER_DAY 와 같게 (2026-12-16 사용자 요청)
const TABS = [['hist', '알람이력'], ['test', '알람테스트'], ['policy', '알람설정'], ['etc', '기타설정']];
const SUBS = {
  hist: [['list', '이력'], ['open', '발생 중']],
  etc: [['notify', '알림 설정'], ['calendar', '발생 달력'], ['tempPoint', '설비 파라미터'], ['pairing', '범위↔온도 주소'],
    ['sim', '시뮬레이터 값 변경'], ['status', '판정 상태']],
};
const KINDS = [['equip', '설비알람'], ['pattern', '패턴알람'], ['hardness', '경도알람']];
const PANEL_TITLE = { equip: '설비알람 테스트', pattern: '패턴알람 테스트 (온도·CP·속도)', hardness: '경도알람 테스트' };
/** 왼쪽 설비 목록이 없는 화면 (자기 조회 조건·설비 목록이 있음) */
const NO_SIDE = new Set(['hist:list', 'etc:notify', 'etc:tempPoint', 'etc:sim']);
const WEEK = ['일', '월', '화', '수', '목', '금', '토'];
const DURATIONS = [
  ['2', '2분'], ['5', '5분'], ['10', '10분'], ['30', '30분'], ['ACK', '조치완료할 때까지'], ['0', '0분 (끄지 않음)'],
];
const STATUS_TEXT = { PLANNED: '예정', ON: 'ON', OFF: 'OFF', SKIPPED: '건너뜀', ERROR: '오류' };
const PRIORITY_TEXT = { CRITICAL: '긴급', NORMAL: '일반' };

const pad = (n) => String(n).padStart(2, '0');
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const ym = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
const todayStr = () => ymd(new Date());
/** '2026-12-03T14:05:00' → '14:05' */
const hm = (s) => (s ? String(s).replace('T', ' ').slice(11, 16) : '');
const durKey = (v) => (v === null || v === undefined ? 'ACK' : String(v));
const durVal = (k) => (k === 'ACK' ? null : Number(k));
const alarmKey = (plcCode, device) => `${plcCode}|${device}`;

function monthCells(month) {
  const [y, m] = month.split('-').map(Number);
  const first = new Date(y, m - 1, 1);
  const days = new Date(y, m, 0).getDate();
  const cells = [];
  for (let i = 0; i < first.getDay(); i += 1) cells.push(null);
  for (let d = 1; d <= days; d += 1) cells.push(`${month}-${pad(d)}`);
  while (cells.length % 7) cells.push(null);
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

function shiftMonth(month, delta) {
  const [y, m] = month.split('-').map(Number);
  return ym(new Date(y, m - 1 + delta, 1));
}

export default function PlcAlarmPlanPage() {
  const toast = useToast();
  const { me } = useBotAuth();
  const [params, setParams] = useSearchParams();
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'hist';
  const subs = SUBS[tab];
  const sub = subs ? (subs.some(([k]) => k === params.get('sub')) ? params.get('sub') : subs[0][0]) : '';
  const kind = KINDS.some(([k]) => k === params.get('kind')) ? params.get('kind') : 'equip';
  const go = (patch) => {
    const n = new URLSearchParams();
    const t = patch.tab ?? tab;
    n.set('tab', t);
    const s = patch.sub ?? (t === tab ? sub : '');
    if (SUBS[t] && s) n.set('sub', s);
    if (t === 'test') n.set('kind', patch.kind ?? kind);
    if (t === 'etc' && s === 'sim') ['equip', 'addr'].forEach((k) => { if (params.get(k)) n.set(k, params.get(k)); });
    setParams(n, { replace: true });
  };

  const [facs, setFacs] = useState([]);
  const [facCode, setFacCode] = useState('');
  const allFacilities = useFacilities();
  const [alarms, setAlarms] = useState(null); // { items, plcs, errors }
  const [loadingAlarms, setLoadingAlarms] = useState(false);
  const [openKey, setOpenKey] = useState(0);

  useEffect(() => {
    plcApi.alarmPlanFacilities()
      .then((d) => {
        const items = d?.items || [];
        setFacs(items);
        if (items.length) setFacCode((cur) => cur || items[0].fac_code);
      })
      .catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);

  const needAlarms = tab === 'policy' || (tab === 'etc' && sub === 'calendar');
  const loadAlarms = useCallback(async (code) => {
    if (!code) return;
    setLoadingAlarms(true);
    try {
      setAlarms(await plcApi.alarmPolicy(code));
    } catch (e) {
      setAlarms({ items: [], plcs: [], errors: [getErrorMessage(e)] });
    } finally {
      setLoadingAlarms(false);
    }
  }, []);
  useEffect(() => { setAlarms(null); }, [facCode]);
  useEffect(() => { if (needAlarms && alarms === null) loadAlarms(facCode); }, [needAlarms, alarms, facCode, loadAlarms]);

  const fac = facs.find((f) => f.fac_code === facCode);
  const facLabel = fac ? `${fac.fac_code} - ${fac.fac_name}` : '';
  const side = !NO_SIDE.has(`${tab}:${sub}`);
  const reloadOpen = () => setOpenKey((k) => k + 1);

  const renderMain = () => {
    if (!facCode) return <div className="ui-main card"><div className="ui-main-empty">왼쪽에서 설비를 고르세요.</div></div>;
    if (tab === 'test') {
      return (
        <div className="au-col">
          <div className="ui-main card au-panel">
            <div className="ui-main-h">{PANEL_TITLE[kind]}<span className="ui-main-h-right au-sub">{facLabel}</span></div>
            {kind === 'equip' && <EquipAlarmTest key={facCode} facCode={facCode} onChanged={reloadOpen} />}
            {kind === 'pattern' && <PatternAlarmTest key={facCode} facCode={facCode} onChanged={reloadOpen} />}
            {kind === 'hardness' && <HardnessAlarmTest key={facCode} facCode={facCode} onChanged={reloadOpen} />}
          </div>
          <div className={`au-open${kind !== 'equip' ? ' is-short' : ''}`}>
            <OpenNoticeList facCode={facCode} reloadKey={openKey} autoRefreshMs={15000} title="발생 중인 알림 (이 설비 · 15초마다)" />
          </div>
        </div>
      );
    }
    if (tab === 'hist') return <OpenNoticeList facCode={facCode} reloadKey={openKey} autoRefreshMs={30000} />;
    if (tab === 'policy') {
      return (
        <div className="ui-main card">
          <div className="ui-main-h">우선순위·횟수 <span className="ui-main-h-right au-sub">{facLabel}</span></div>
          <PolicyTab facCode={facCode} alarms={alarms} loading={loadingAlarms} reload={() => loadAlarms(facCode)} />
        </div>
      );
    }
    if (sub === 'calendar') {
      return (
        <div className="ui-main card">
          <div className="ui-main-h">발생 달력 <span className="ui-main-h-right au-sub">{facLabel}</span></div>
          <CalendarTab facCode={facCode} alarms={alarms} canGlobal={Boolean(me?.isMainAdmin)} />
        </div>
      );
    }
    if (sub === 'pairing') {
      return (
        <div className="ui-main card">
          <div className="ui-main-h">기준 범위 ↔ 수집기 온도 주소 <span className="ui-main-h-right au-sub">{facLabel}</span></div>
          <PatternPointPairing key={facCode} facCode={facCode} />
        </div>
      );
    }
    if (sub === 'status') {
      return (
        <div className="au-col">
          <OpenNoticeList facCode={facCode} reloadKey={openKey} autoRefreshMs={15000} title="판정 상태 · 발생 중인 알림" />
          <div className="au-msg">
            판정은 챗봇 서버가 1분마다 모든 설비에 대해 합니다(설비알람 · 경도 · 온도 · CP · 속도). [지금 판정]은 이 설비를 바로 한 번 판정합니다.
            온도·CP·속도는 범위↔온도 주소 짝이 있으면 수집기 실시간 값으로, 없으면 동기화된 온도 값으로 봅니다.
          </div>
        </div>
      );
    }
    return null;
  };

  const renderFull = () => {
    if (tab === 'hist') return <HistoryTab />;
    if (sub === 'notify') return <div className="ui-main card"><div className="au-etc-notify"><NotifyTab facilities={allFacilities} initialFacCode={facCode} /></div></div>;
    if (sub === 'tempPoint') return <TempPointContent initialFacCode={facCode} />;
    if (sub === 'sim') return <SimPanelFrame equip={params.get('equip') || ''} addr={params.get('addr') || ''} />;
    return null;
  };

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            알람 <b>이력</b>을 보고, <b>설비알람 · 패턴알람(온도·CP·속도) · 경도알람</b>을 테스트하고, 설비 알람의 <b>우선순위·횟수</b>와 그 밖의 알람 설정을 한곳에서 합니다.
            테스트와 [설정값 변경]은 시뮬레이터 PLC 에만 씁니다(실제 PLC 에는 쓰지 않음).
          </>
        )}
      />
      <div className="au-root">
        <div className="au-tabs" role="tablist">
          {TABS.map(([k, label]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k}
              className={`au-tab${tab === k ? ' is-on' : ''}`} onClick={() => go({ tab: k, sub: '' })}>{label}</button>
          ))}
        </div>
        {subs && (
          <div className="au-subtabs" role="tablist">
            {subs.map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={sub === k}
                className={`ui-btn ui-btn-sm${sub === k ? ' is-on' : ''}`} onClick={() => go({ sub: k })}>{label}</button>
            ))}
          </div>
        )}
        <div className="au-body">
          {side ? (
            <div className="ui-split">
              <div className="ui-side au-side">
                {tab === 'test' && (
                  <>
                    <div className="ui-side-h">1. 테스트 종류</div>
                    <div className="ui-side-top">
                      <div className="au-seg" role="tablist">
                        {KINDS.map(([k, label]) => (
                          <button key={k} type="button" role="tab" aria-selected={kind === k}
                            className={`ui-btn ui-btn-sm${kind === k ? ' is-on' : ''}`} onClick={() => go({ kind: k })}>{label}</button>
                        ))}
                      </div>
                    </div>
                  </>
                )}
                <div className="ui-side-h">{tab === 'test' ? '2. 설비' : '설비'} <span className="ui-row-meta">{facs.length}</span></div>
                <div className="ui-side-scroll">
                  <table className="ui-side-table">
                    <thead>
                      <tr><th style={{ width: 92 }}>설비코드</th><th>설비명</th></tr>
                    </thead>
                    <tbody>
                      {facs.map((f) => (
                        <tr key={f.fac_code} className={f.fac_code === facCode ? 'is-sel' : ''} onClick={() => setFacCode(f.fac_code)}>
                          <td className="is-mono">{f.fac_code}</td>
                          <td>{f.fac_name}</td>
                        </tr>
                      ))}
                      {!facs.length && <tr><td colSpan={2} className="is-c is-sub">수집기 PLC가 연결된 설비가 없습니다.</td></tr>}
                    </tbody>
                  </table>
                </div>
                <div className="ui-side-foot">수집기(BIGDATA)로 값을 읽는 PLC가 연결된 사용 설비만 나옵니다.</div>
              </div>
              {renderMain()}
            </div>
          ) : renderFull()}
        </div>
      </div>
    </Page>
  );
}

/* ───────────────────────── 우선순위·횟수 ───────────────────────── */
export function PolicyTab({ facCode, alarms, loading, reload }) {
  const toast = useToast();
  const [rows, setRows] = useState([]);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [q, setQ] = useState('');

  useEffect(() => {
    setRows((alarms?.items || []).map((a) => ({ ...a })));
    setDirty(false);
  }, [alarms]);

  const edit = (i, patch) => {
    setRows((cur) => cur.map((r, j) => {
      if (j !== i) return r;
      const n = { ...r, ...patch };
      if (n.priority === 'CRITICAL') n.notifyCount = 1;
      return n;
    }));
    setDirty(true);
  };

  const save = async () => {
    for (const r of rows) {
      const n = Number(r.notifyCount);
      if (r.priority === 'NORMAL' && (!Number.isInteger(n) || n < 1 || n > 999)) {
        toast.info(`${r.plcCode} ${r.device}: 알림 횟수는 1~999 사이 정수여야 합니다.`);
        return;
      }
    }
    setSaving(true);
    try {
      const d = await plcApi.alarmPolicySave(facCode, rows.map((r) => ({
        plcCode: r.plcCode, device: r.device, name: r.name, priority: r.priority,
        notifyCount: r.priority === 'CRITICAL' ? 1 : Number(r.notifyCount), useYn: r.useYn,
      })));
      toast.success(`저장했습니다. (${d?.saved ?? 0}건)`);
      setDirty(false);
      reload();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const needle = q.trim().toLowerCase();
  const shown = rows.map((r, i) => [r, i])
    .filter(([r]) => !needle || `${r.plcCode} ${r.device} ${r.name}`.toLowerCase().includes(needle));
  const multiPlc = new Set(rows.map((r) => r.plcCode)).size > 1;

  return (
    <div className="ap-body">
      <div className="ap-bar">
        <span className="ap-note">일반: 그날 0시부터 N번째 발생부터 알림 / 긴급: 한 번이라도 발생하면 알림</span>
        <span className="ap-fill" />
        <input type="search" className="ap-input" placeholder="주소·이름 검색" value={q} onChange={(e) => setQ(e.target.value)} />
        {dirty && <span className="ap-dirty">저장 안 됨</span>}
        <button type="button" className="ui-btn" onClick={reload} disabled={loading}>다시 읽기</button>
        <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving || !rows.length}>저장</button>
      </div>
      {(alarms?.errors || []).map((m) => <div key={m} className="ap-msg">{m}</div>)}
      <div className="ap-scroll">
        <table className="ap-table">
          <thead>
            <tr>
              {multiPlc && <th style={{ width: 120 }}>PLC</th>}
              <th style={{ width: 70 }}>주소</th>
              <th>알람 이름</th>
              <th style={{ width: 90 }}>우선순위</th>
              <th style={{ width: 90 }}>알림 횟수</th>
              <th style={{ width: 50 }}>사용</th>
            </tr>
          </thead>
          <tbody>
            {shown.map(([r, i]) => (
              <tr key={alarmKey(r.plcCode, r.device)}>
                {multiPlc && <td>{r.plcName || r.plcCode}</td>}
                <td className="ap-mono">{r.device}</td>
                <td className="ap-ellipsis" title={r.name}>{r.name}</td>
                <td>
                  <select value={r.priority} onChange={(e) => edit(i, { priority: e.target.value })}>
                    <option value="NORMAL">일반</option>
                    <option value="CRITICAL">긴급</option>
                  </select>
                </td>
                <td>
                  <input type="number" min={1} max={999} className="ap-num" value={r.notifyCount}
                    disabled={r.priority === 'CRITICAL'} onChange={(e) => edit(i, { notifyCount: e.target.value })} />
                </td>
                <td className="ap-c">
                  <input type="checkbox" checked={r.useYn !== 'N'} onChange={(e) => edit(i, { useYn: e.target.checked ? 'Y' : 'N' })} />
                </td>
              </tr>
            ))}
            {!shown.length && (
              <tr><td colSpan={multiPlc ? 6 : 5} className="ap-empty">
                {loading || !alarms ? '불러오는 중…' : '이 설비에 수집기 알람(ALARM) 태그가 없습니다.'}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/* ───────────────────────── 발생 달력 ───────────────────────── */
export function CalendarTab({ facCode, alarms, canGlobal = true }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [month, setMonth] = useState(() => ym(new Date()));
  const [days, setDays] = useState({}); // date → total
  const [sel, setSel] = useState(todayStr);
  const [rows, setRows] = useState([]);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [sw, setSw] = useState(null); // { enabled, defaultDuration, simConfigured, status }
  const [copyFrom, setCopyFrom] = useState(null);
  const [targets, setTargets] = useState([]);
  const [range, setRange] = useState({ start: '', end: '' });
  const [runs, setRuns] = useState([]);
  const dirtyRef = useRef(false);
  dirtyRef.current = dirty;

  const alarmMap = useMemo(() => {
    const m = new Map();
    (alarms?.items || []).forEach((a) => m.set(alarmKey(a.plcCode, a.device), a));
    return m;
  }, [alarms]);
  const plcGroups = useMemo(() => {
    const g = new Map();
    (alarms?.items || []).forEach((a) => {
      if (!g.has(a.plcCode)) g.set(a.plcCode, { name: a.plcName || a.plcCode, items: [] });
      g.get(a.plcCode).items.push(a);
    });
    return [...g.entries()];
  }, [alarms]);

  const loadSwitch = useCallback(() => {
    plcApi.alarmPlanSwitch().then(setSw).catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);
  const loadMonth = useCallback(async () => {
    try {
      const d = await plcApi.alarmPlanMonth(facCode, month);
      setDays(Object.fromEntries((d?.days || []).map((x) => [x.date, x.total])));
    } catch (e) {
      setDays({});
      toast.error(getErrorMessage(e));
    }
  }, [facCode, month, toast]);
  const loadDay = useCallback(async (date) => {
    try {
      const d = await plcApi.alarmPlanDay(facCode, date);
      setRows((d?.items || []).map((r) => ({ ...r, dur: durKey(r.durationMin) })));
      setSw((cur) => (cur ? { ...cur, defaultDuration: d?.defaultDuration ?? cur.defaultDuration } : cur));
    } catch (e) {
      setRows([]);
      toast.error(getErrorMessage(e));
    }
    setDirty(false);
  }, [facCode, toast]);
  const loadRuns = useCallback(async (date) => {
    try {
      const d = await plcApi.alarmPlanRuns(facCode, date);
      setRuns(d?.items || []);
    } catch (e) {
      setRuns([]);
    }
  }, [facCode]);

  useEffect(() => { loadSwitch(); }, [loadSwitch]);
  useEffect(() => { loadMonth(); }, [loadMonth]);
  useEffect(() => { loadDay(sel); loadRuns(sel); }, [sel, loadDay, loadRuns]);
  useEffect(() => { setCopyFrom(null); setTargets([]); }, [facCode]);
  useEffect(() => {
    if (sel !== todayStr()) return undefined;
    const t = setInterval(() => { loadRuns(sel); }, 30000);
    return () => clearInterval(t);
  }, [sel, loadRuns]);

  const pickDay = async (date) => {
    if (copyFrom) {
      if (date === copyFrom) return;
      setTargets((cur) => (cur.includes(date) ? cur.filter((x) => x !== date) : [...cur, date]));
      return;
    }
    if (date === sel) return;
    if (dirtyRef.current) {
      const ok = await confirm({ title: '저장 안 됨', message: `${sel} 계획을 저장하지 않았습니다.\n저장하지 않고 다른 날짜로 갈까요?`, confirmText: '이동' });
      if (!ok) return;
    }
    setSel(date);
  };

  const total = rows.reduce((s, r) => s + (Number(r.occurCount) || 0), 0);
  const defaultDur = sw?.defaultDuration ?? 2;

  const editRow = (i, patch) => { setRows((cur) => cur.map((r, j) => (j === i ? { ...r, ...patch } : r))); setDirty(true); };
  const addRow = () => {
    setRows((cur) => [...cur, { plcCode: '', device: '', occurCount: 1, dur: durKey(defaultDur), note: '' }]);
    setDirty(true);
  };
  const removeRow = (i) => { setRows((cur) => cur.filter((_, j) => j !== i)); setDirty(true); };

  const saveDay = async () => {
    if (total > MAX_PER_DAY) { toast.info(`하루 합계는 ${MAX_PER_DAY}건 이하여야 합니다.`); return; }
    if (rows.some((r) => !r.plcCode || !r.device)) { toast.info('알람을 고르지 않은 행이 있습니다.'); return; }
    setSaving(true);
    try {
      await plcApi.alarmPlanDaySave(facCode, sel, rows.map((r) => ({
        plcCode: r.plcCode, device: r.device, occurCount: Number(r.occurCount), durationMin: durVal(r.dur), note: r.note || '',
      })));
      toast.success(`${sel} 계획을 저장했습니다.`);
      setDirty(false);
      loadMonth();
      loadRuns(sel);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const startCopy = () => {
    if (dirty) { toast.info('먼저 이 날 계획을 저장하세요.'); return; }
    if (!rows.length) { toast.info('복사할 계획이 없습니다.'); return; }
    setCopyFrom(sel);
    setTargets([]);
    toast.info('붙여넣을 날짜를 달력에서 누른 뒤 [붙여넣기]를 누르세요.');
  };
  const paste = async () => {
    if (!targets.length) { toast.info('붙여넣을 날짜를 달력에서 고르세요.'); return; }
    const ok = await confirm({
      title: '붙여넣기',
      message: `${copyFrom} 계획을 ${targets.length}일에 붙여넣습니다.\n그 날짜에 있던 계획은 바뀝니다.`,
      confirmText: '붙여넣기',
    });
    if (!ok) return;
    try {
      const d = await plcApi.alarmPlanCopy(facCode, copyFrom, [...targets].sort());
      toast.success(`${(d?.dates || []).length}일에 붙여넣었습니다.`);
      setCopyFrom(null);
      setTargets([]);
      loadMonth();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };
  const applyRange = async () => {
    if (dirty) { toast.info('먼저 이 날 계획을 저장하세요.'); return; }
    if (!rows.length) { toast.info('적용할 계획이 없습니다.'); return; }
    if (!range.start || !range.end) { toast.info('시작·끝 날짜를 넣으세요.'); return; }
    if (range.end < range.start) { toast.info('끝 날짜가 시작 날짜보다 앞입니다.'); return; }
    const ok = await confirm({
      title: '기간 적용',
      message: `${sel} 계획을 ${range.start} ~ ${range.end} 의 모든 날짜에 적용합니다.\n그 기간에 있던 계획은 바뀝니다.`,
      confirmText: '적용',
    });
    if (!ok) return;
    try {
      const d = await plcApi.alarmPlanRange(facCode, sel, range.start, range.end);
      toast.success(`${(d?.dates || []).length}일에 적용했습니다.`);
      loadMonth();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const setSwitch = async (on) => {
    const ok = await confirm({
      title: on ? '달력대로 알람 발생시키기 사용' : '달력대로 알람 발생시키기 중지',
      message: on
        ? '모든 설비의 시뮬레이터 알람 신호를 달력 계획대로 켜고 끕니다.\n계획이 없는 날은 알람 신호가 모두 꺼진 상태로 유지됩니다.'
        : '중지하면 시뮬레이터가 원래 자동 신호(알람이 저절로 켜졌다 꺼짐)로 돌아갑니다.',
      confirmText: on ? '사용' : '중지',
    });
    if (!ok) return;
    try {
      await plcApi.alarmPlanSwitchSave(on);
      toast.success(on ? '사용으로 바꿨습니다. 1분 안에 반영됩니다.' : '중지했습니다. 시뮬레이터 자동 신호로 돌아갑니다.');
      loadSwitch();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };
  const setDefaultDuration = async (minutes) => {
    const ok = await confirm({
      title: minutes === 0 ? '실제 설비 연동' : '테스트용으로 되돌리기',
      message: minutes === 0
        ? '모든 설비의 오늘 이후 계획 지속 시간을 0분(켠 뒤 끄지 않음)으로 바꾸고, 새 행 기본값도 0분으로 합니다.\n실제 설비의 알람은 스스로 해제되므로 프로그램이 끄지 않습니다.'
        : '모든 설비의 오늘 이후 계획 지속 시간을 2분으로 바꾸고, 새 행 기본값도 2분으로 합니다.',
      confirmText: '적용',
    });
    if (!ok) return;
    try {
      const d = await plcApi.alarmPlanDefaultDuration(minutes);
      toast.success(`적용했습니다. (계획 ${d?.updated ?? 0}행)`);
      loadSwitch();
      loadDay(sel);
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const alarmLabel = (plcCode, device) => {
    const a = alarmMap.get(alarmKey(plcCode, device));
    return a ? `${device} ${a.name}` : `${device}`;
  };
  const today = todayStr();

  return (
    <div className="ap-body">
      <div className="ap-switch">
        <span className="ap-switch-label">달력대로 알람 발생시키기</span>
        <span className="ap-switch-state">{sw ? (sw.enabled ? '사용 중' : '중지') : '…'}</span>
        <button type="button" className={`ui-btn${sw?.enabled ? ' is-sel' : ''}`} onClick={() => setSwitch(true)} disabled={!canGlobal || !sw || sw.enabled}>사용</button>
        <button type="button" className={`ui-btn${sw && !sw.enabled ? ' is-sel' : ''}`} onClick={() => setSwitch(false)} disabled={!canGlobal || !sw || !sw.enabled}>중지</button>
        <span className="ap-note">
          사용하면 1분마다 시뮬레이터 알람 신호를 계획대로 켜고 끕니다(계획 없는 날은 모두 꺼 둠). 중지하면 시뮬레이터 원래 자동 신호로 돌아갑니다.
          {sw && !sw.simConfigured && ' 시뮬레이터 키가 설정되지 않아 지금은 동작하지 않습니다.'}
          {!canGlobal && ' 모든 설비에 걸리는 설정이라 메인관리자만 바꿀 수 있습니다.'}
        </span>
        <span className="ap-fill" />
        <span className="ap-note">새 행 기본 지속: <b>{defaultDur}분</b></span>
        <button type="button" className="ui-btn" onClick={() => setDefaultDuration(0)} disabled={!canGlobal}>실제 설비 연동: 지속 시간 0분 일괄 적용</button>
        <button type="button" className="ui-btn" onClick={() => setDefaultDuration(2)} disabled={!canGlobal}>테스트용으로 되돌리기 (2분)</button>
      </div>

      <div className="ap-cal-split">
        {/* 달력 */}
        <div className="ap-cal-col">
          <div className="ap-bar">
            <button type="button" className="ui-btn" onClick={() => setMonth((m) => shiftMonth(m, -1))}>이전 달</button>
            <span className="ap-month">{month.replace('-', '년 ')}월</span>
            <button type="button" className="ui-btn" onClick={() => setMonth((m) => shiftMonth(m, 1))}>다음 달</button>
            <button type="button" className="ui-btn" onClick={() => { setMonth(ym(new Date())); pickDay(today); }}>오늘</button>
          </div>
          <table className="ap-cal">
            <thead><tr>{WEEK.map((w) => <th key={w}>{w}</th>)}</tr></thead>
            <tbody>
              {monthCells(month).map((week) => (
                <tr key={week.find(Boolean)}>
                  {week.map((d, i) => {
                    if (!d) return <td key={`e${i}`} className="is-blank" />;
                    const cls = [
                      d === sel && !copyFrom ? 'is-sel' : '',
                      d === copyFrom ? 'is-sel' : '',
                      targets.includes(d) ? 'is-target' : '',
                      d === today ? 'is-today' : '',
                    ].filter(Boolean).join(' ');
                    return (
                      <td key={d} className={cls} onClick={() => pickDay(d)}>
                        <div className="ap-cal-day">{Number(d.slice(8))}{d === today && <span className="ap-cal-today">오늘</span>}</div>
                        <div className="ap-cal-cnt">{days[d] ? `${days[d]}건` : ''}</div>
                        {targets.includes(d) && <div className="ap-cal-mark">붙여넣기</div>}
                        {d === copyFrom && <div className="ap-cal-mark">복사한 날</div>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="ap-tools">
            <div className="ap-tool-line">
              {!copyFrom ? (
                <button type="button" className="ui-btn" onClick={startCopy}>이 날 복사</button>
              ) : (
                <>
                  <span className="ap-note">{copyFrom} 복사 · 고른 날짜 {targets.length}일</span>
                  <button type="button" className="ui-btn ui-btn-primary" onClick={paste} disabled={!targets.length}>붙여넣기</button>
                  <button type="button" className="ui-btn" onClick={() => { setCopyFrom(null); setTargets([]); }}>취소</button>
                </>
              )}
            </div>
            <div className="ap-tool-line">
              <span className="ap-note">기간 적용</span>
              <input type="date" className="ap-input" value={range.start} onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
              <span>~</span>
              <input type="date" className="ap-input" value={range.end} onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} />
              <button type="button" className="ui-btn" onClick={applyRange} disabled={!!copyFrom}>기간 적용</button>
            </div>
            <div className="ap-note">기간 적용: 고른 날({sel})의 계획을 기간 안 모든 날짜에 똑같이 넣습니다.</div>
          </div>
        </div>

        {/* 하루 계획 + 실행 기록 */}
        <div className="ap-day-col">
          <div className="ap-bar">
            <b>{sel}</b>
            <span className="ap-note">합계 <b>{total}</b> / {MAX_PER_DAY}</span>
            {total > MAX_PER_DAY && <span className="ap-dirty">하루 {MAX_PER_DAY}건을 넘었습니다</span>}
            {dirty && <span className="ap-dirty">저장 안 됨</span>}
            <span className="ap-fill" />
            <button type="button" className="ui-btn" onClick={addRow} disabled={!alarms?.items?.length}>행 추가</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={saveDay} disabled={saving || total > MAX_PER_DAY || !!copyFrom}>저장</button>
          </div>
          <div className="ap-scroll ap-day-plan">
            <table className="ap-table">
              <thead>
                <tr>
                  <th>알람</th>
                  <th style={{ width: 64 }}>횟수</th>
                  <th style={{ width: 130 }}>지속 시간</th>
                  <th style={{ width: 150 }}>메모</th>
                  <th style={{ width: 52 }} />
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const known = alarmMap.has(alarmKey(r.plcCode, r.device));
                  return (
                    // eslint-disable-next-line react/no-array-index-key
                    <tr key={i}>
                      <td>
                        <select className="ap-alarm-select" value={r.plcCode ? alarmKey(r.plcCode, r.device) : ''}
                          onChange={(e) => { const [p, d] = e.target.value.split('|'); editRow(i, { plcCode: p || '', device: d || '' }); }}>
                          <option value="">알람 선택</option>
                          {plcGroups.map(([plc, g]) => (
                            <optgroup key={plc} label={g.name}>
                              {g.items.map((a) => (
                                <option key={a.device} value={alarmKey(plc, a.device)}>
                                  {`${a.device} ${a.name} (${PRIORITY_TEXT[a.priority] || '일반'})`}
                                </option>
                              ))}
                            </optgroup>
                          ))}
                          {r.plcCode && !known && <option value={alarmKey(r.plcCode, r.device)}>{`${r.plcCode} ${r.device} (지금 수집기에 없음)`}</option>}
                        </select>
                      </td>
                      <td>
                        <input type="number" min={1} max={MAX_PER_DAY} className="ap-num" value={r.occurCount}
                          onChange={(e) => editRow(i, { occurCount: e.target.value })} />
                      </td>
                      <td>
                        <select value={r.dur} onChange={(e) => editRow(i, { dur: e.target.value })}>
                          {DURATIONS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                          {!DURATIONS.some(([k]) => k === r.dur) && <option value={r.dur}>{r.dur}분</option>}
                        </select>
                      </td>
                      <td><input type="text" className="ap-input ap-w100" maxLength={200} value={r.note || ''} onChange={(e) => editRow(i, { note: e.target.value })} /></td>
                      <td className="ap-c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => removeRow(i)}>삭제</button></td>
                    </tr>
                  );
                })}
                {!rows.length && <tr><td colSpan={5} className="ap-empty">이 날은 계획이 없습니다. 계획이 없는 날은 알람 신호를 모두 꺼 둡니다.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="ap-sec">
            실행 기록 <span className="ap-sec-sub">{sel === today ? '30초마다 새로 읽음' : ''}</span>
            <span className="ap-fill" />
            <button type="button" className="ui-btn ui-btn-sm" onClick={() => loadRuns(sel)}>새로 읽기</button>
          </div>
          <div className="ap-scroll ap-day-runs">
            <table className="ap-table">
              <thead>
                <tr>
                  <th style={{ width: 56 }}>시각</th>
                  <th>알람</th>
                  <th style={{ width: 60 }}>상태</th>
                  <th style={{ width: 56 }}>끈 시각</th>
                  <th>메모</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td className="ap-mono">{hm(r.onAt)}</td>
                    <td className="ap-ellipsis" title={alarmLabel(r.plcCode, r.device)}>{alarmLabel(r.plcCode, r.device)} <span className="ap-sub">#{r.seq}</span></td>
                    <td className={r.status === 'ON' ? 'ap-strong' : ''}>{STATUS_TEXT[r.status] || r.status}</td>
                    <td className="ap-mono">{hm(r.offAt)}</td>
                    <td className="ap-ellipsis" title={r.message || ''}>{r.message || ''}</td>
                  </tr>
                ))}
                {!runs.length && (
                  <tr><td colSpan={5} className="ap-empty">
                    {sw?.enabled ? '아직 실행 기록이 없습니다.' : '달력대로 알람 발생시키기가 중지되어 있어 실행 기록이 없습니다.'}
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
