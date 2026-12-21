import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { IconArrowsExchange, IconDeviceFloppy, IconPlayerPlay, IconRefresh } from '@tabler/icons-react';
import admSysApi from '../../api/bot/admSysApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { formatDateTime } from '../../components/common/DataGrid';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { useFacilities } from '../../components/bot/FacilitySelect';
import './SysMappingPage.css';
import './SysSyncSchedulePage.css';

/**
 * 동기화 스케줄 (2026-11-29 — 시스템 설정 탭에서 시스템관리 메뉴로 분리·개편)
 *
 *   왼쪽 위: 자동 실행 체크(bot_adm_config.SYNC_SCHEDULER_ENABLED) — 켜면 서버가 1분마다 "주기가 지난" 항목을 실행
 *   왼쪽  : 연동 설정된 챗봇 테이블 — 테이블당 한 줄, 등록된 설비 수만 표시("설비 7개")
 *   오른쪽: 공통 주기·최대 건수 → [모든 설비에 적용] / 설비별 주기(필요한 설비만 다르게) · 실행 / 최근 실행 이력
 *
 * 주기는 서버에 "분" 하나로 저장된다(sync_config.sync_cycle, 0 = 수동).
 */

const CYCLES = [
  [0, '수동'], [1, '1분'], [5, '5분'], [10, '10분'], [30, '30분'], [60, '1시간'], [180, '3시간'], [360, '6시간'], [720, '12시간'], [1440, '하루'],
];
const cycleLabel = (m) => {
  const n = Number(m) || 0;
  const hit = CYCLES.find(([v]) => v === n);
  if (hit) return hit[1];
  if (n % 1440 === 0) return `${n / 1440}일`;
  if (n % 60 === 0) return `${n / 60}시간`;
  return `${n}분`;
};
// "최신순(DESC)" 추가 조회는 시간 순서가 의미 있는 테이블에서만
const TIME_KEYED = new Set(['bot_prc_work', 'bot_prc_temp', 'bot_prc_alarm', 'bot_prc_spc']);
const keyOf = (r) => `${r.tgtTable}|${r.facCode ?? ''}|${r.srcDb ?? ''}`;

function CycleSelect({ value, onChange, disabled, className }) {
  const n = Number(value) || 0;
  return (
    <select className={className} value={n} onChange={(e) => onChange(Number(e.target.value))} disabled={disabled}>
      {CYCLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      {!CYCLES.some(([v]) => v === n) && <option value={n}>{cycleLabel(n)}</option>}
    </select>
  );
}

export default function SysSyncSchedulePage() {
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const facilities = useFacilities();
  const facName = useMemo(() => {
    const m = Object.fromEntries(facilities.map((f) => [String(f.fac_code), f.fac_name]));
    return (code) => (!code ? '공통 (설비 무관)' : (m[String(code)] ?? code));
  }, [facilities]);

  // ===== 자동 실행 스위치 =====
  const [sw, setSw] = useState(null);
  const loadSwitch = useCallback(() => admSysApi.syncSwitch().then(setSw, (e) => toast.error(getErrorMessage(e))), [toast]);
  const toggleSwitch = async () => {
    const next = !sw?.enabled;
    if (!(await confirm(next
      ? '자동 실행을 켭니다. 주기가 정해진 항목이 1분마다 확인되어 실행됩니다. 계속할까요?'
      : '자동 실행을 끕니다. 수동 [실행]만 동작합니다. 계속할까요?'))) return;
    try {
      setSw(await admSysApi.setSyncSwitch(next));
      toast.success(next ? '자동 실행을 켰습니다.' : '자동 실행을 껐습니다.');
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  // ===== 스케줄 목록 =====
  const [rows, setRows] = useState(null);         // sync_config 전체(+ 편집값)
  const [loadedAt, setLoadedAt] = useState(0);     // 목록을 새로 받은 시각 — 공통 칸 기본값을 이때만 다시 계산
  const [botTables, setBotTables] = useState([]);
  const [sources, setSources] = useState([]);
  const loadRows = useCallback(async () => {
    try {
      const list = (await admSysApi.scheduleList()) ?? [];
      setRows(list.map((r) => ({ ...r, editCycle: Number(r.syncCycle) || 0, editMax: Number(r.maxCount) || 1000 })));
      setLoadedAt(Date.now());
    } catch (e) {
      setRows([]);
      toast.error(getErrorMessage(e));
    }
  }, [toast]);

  useEffect(() => {
    loadSwitch();
    loadRows();
    admSysApi.tables('bot').then((d) => setBotTables(d ?? []), () => {});
    admSysApi.sources().then((d) => setSources(d ?? []), () => {});
  }, [loadSwitch, loadRows]);

  const tableComment = useMemo(() => Object.fromEntries(botTables.map((t) => [t.tableName, t.tableComment])), [botTables]);
  const srcLabel = useMemo(() => Object.fromEntries(sources.map((s) => [s.srcDb, s.srcLabel])), [sources]);

  /** 테이블당 한 줄 — { table, items[], facCount, cycles(Set), last } */
  const groups = useMemo(() => {
    const m = new Map();
    (rows ?? []).forEach((r) => {
      const g = m.get(r.tgtTable) ?? { table: r.tgtTable, items: [], cycles: new Set(), last: null };
      g.items.push(r);
      g.cycles.add(Number(r.syncCycle) || 0);
      if (r.lastSyncAt && (!g.last || String(r.lastSyncAt) > String(g.last))) g.last = r.lastSyncAt;
      m.set(r.tgtTable, g);
    });
    return [...m.values()].sort((a, b) => a.table.localeCompare(b.table));
  }, [rows]);

  const selTable = params.get('table') || '';
  const sel = groups.find((g) => g.table === selTable) ?? null;
  useEffect(() => {
    if (!selTable && groups.length) setParams({ table: groups[0].table }, { replace: true });
  }, [selTable, groups, setParams]);

  const patch = (r, p) => setRows((list) => list.map((x) => (keyOf(x) === keyOf(r) ? { ...x, ...p } : x)));
  const isDirty = (r) => r.editCycle !== (Number(r.syncCycle) || 0) || r.editMax !== (Number(r.maxCount) || 1000);

  // ===== 공통 설정 =====
  const [common, setCommon] = useState({ cycle: 0, max: 1000 });
  useEffect(() => {
    if (!sel) return;
    // 공통 칸 기본값 = 설비들에서 가장 많이 쓰는 값
    const cnt = {};
    sel.items.forEach((r) => { const k = Number(r.syncCycle) || 0; cnt[k] = (cnt[k] || 0) + 1; });
    const cycle = Number(Object.entries(cnt).sort((a, b) => b[1] - a[1])[0]?.[0] ?? 0);
    setCommon({ cycle, max: Number(sel.items[0]?.maxCount) || 1000 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selTable, loadedAt]);

  const [busy, setBusy] = useState({});
  const saveRows = async (list, label) => {
    setBusy((b) => ({ ...b, save: true }));
    let ok = 0;
    try {
      for (const r of list) {
        // eslint-disable-next-line no-await-in-loop
        await admSysApi.saveSyncConfig({ tgtTable: r.tgtTable, facCode: r.facCode || '', srcDb: r.srcDb || '', maxCount: r.editMax, syncCycle: r.editCycle });
        ok += 1;
      }
      toast.success(`${label} — ${ok}건 저장했습니다.`);
    } catch (e) {
      toast.error(`${ok}건 저장 후 실패: ${getErrorMessage(e)}`);
    } finally {
      setBusy((b) => ({ ...b, save: false }));
      loadRows();
    }
  };

  const applyCommon = async () => {
    if (!sel) return;
    if (!(await confirm(`${sel.table} 의 설비 ${sel.items.length}개 모두 주기 ${cycleLabel(common.cycle)}, 최대 ${Number(common.max).toLocaleString()}건으로 저장합니다.`))) return;
    saveRows(sel.items.map((r) => ({ ...r, editCycle: common.cycle, editMax: Number(common.max) || 1000 })), '모든 설비에 적용');
  };

  const run = async (r, direction = 'ASC') => {
    const k = `${keyOf(r)}|${direction}`;
    if (!(await confirm(`${r.tgtTable} · ${facName(r.facCode)} 동기화를 실행할까요?${direction === 'DESC' ? ' (최신순 추가 조회)' : ''}`))) return;
    setBusy((b) => ({ ...b, [k]: true }));
    try {
      toast.success(await admSysApi.executeSync({ tgtTable: r.tgtTable, facCode: r.facCode || '', srcDb: r.srcDb || '', direction }));
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy((b) => ({ ...b, [k]: false }));
      loadRows();
      loadLogs();
    }
  };

  const runAll = async () => {
    if (!sel || !(await confirm(`${sel.table} 의 설비 ${sel.items.length}개를 차례로 동기화할까요?`))) return;
    setBusy((b) => ({ ...b, all: true }));
    let ok = 0;
    for (const r of sel.items) {
      try {
        // eslint-disable-next-line no-await-in-loop
        await admSysApi.executeSync({ tgtTable: r.tgtTable, facCode: r.facCode || '', srcDb: r.srcDb || '' });
        ok += 1;
      } catch (e) {
        toast.error(`${facName(r.facCode)}: ${getErrorMessage(e)}`);
      }
    }
    setBusy((b) => ({ ...b, all: false }));
    toast.success(`${ok}/${sel.items.length}개 설비 동기화를 마쳤습니다.`);
    loadRows();
    loadLogs();
  };

  // ===== 최근 실행 이력 (선택한 테이블) =====
  const [logs, setLogs] = useState([]);
  const loadLogs = useCallback(async () => {
    if (!selTable) { setLogs([]); return; }
    try {
      setLogs((await admSysApi.syncLogList({ tgtTable: selTable, srcDb: '', syncStatus: '', limit: 50 })) ?? []);
    } catch {
      setLogs([]);
    }
  }, [selTable]);
  useEffect(() => { loadLogs(); }, [loadLogs]);

  const dirtyRows = sel ? sel.items.filter(isDirty) : [];
  const swHint = sw?.enabled ? `서버가 ${sw.checkIntervalSec}초마다 확인해 주기가 지난 항목을 실행합니다.` : '자동 실행이 꺼져 있으면 오른쪽 [실행] 버튼으로만 동기화됩니다.';
  /** 설비별 최근 결과 — 이력(최신순)에서 그 설비의 첫 줄. 2026-11-29 이전 이력은 설비가 기록되지 않았다 */
  const lastResult = (r) => logs.find((l) => String(l.facCode ?? '') === String(r.facCode ?? '') && (l.srcDb ?? '') === (r.srcDb ?? '') && l.facCode != null);

  return (
    <Page>
      <PageHeader
        desc="MES → 챗봇 동기화를 언제 자동으로 돌릴지 정합니다. 테이블·설비 연동은 MES↔챗봇 연동 화면에서."
        actions={(
          <button type="button" className="ui-btn" onClick={() => navigate('/bot/adm/sys/mapping')}>
            <IconArrowsExchange size={15} />MES↔챗봇 연동
          </button>
        )}
      />

      <div className="ui-split">
        <div className="ui-side smap-side ssch-side">
          <div className="ui-side-h">연동된 챗봇 테이블<span className="ui-row-meta">{groups.length}</span></div>
          <div className="ui-side-top">
            <div className="ui-side-line">
              <label className="ssch-auto" title={swHint}>
                <input type="checkbox" checked={Boolean(sw?.enabled)} disabled={!sw} onChange={toggleSwitch} />
                자동 실행 <span className="ssch-auto-state">{sw ? (sw.enabled ? '켜짐' : '꺼짐') : '…'}</span>
              </label>
              <button type="button" className="ui-btn ui-btn-sm ssch-refresh" onClick={() => { loadSwitch(); loadRows(); loadLogs(); }}>
                <IconRefresh size={13} />새로고침
              </button>
            </div>
            {sw && !sw.allowedByEnv && <div className="ssch-warn">서버 환경변수(BOT_SYNC_SCHEDULER_ENABLED=false)로 비상 정지 중</div>}
          </div>
          <div className="ui-side-scroll">
            {rows === null && <div className="ui-side-empty">불러오는 중…</div>}
            {rows && !groups.length && (
              <div className="ui-side-empty">연동된 테이블이 없습니다.<br />MES↔챗봇 연동 화면에서 매핑을 저장하면 생깁니다.</div>
            )}
            {groups.length > 0 && (
            <table className="ui-side-table">
              <colgroup><col style={{ width: 128 }} /><col /><col style={{ width: 52 }} /><col style={{ width: 58 }} /></colgroup>
              <thead><tr><th>테이블</th><th>설명</th><th className="is-c">범위</th><th className="is-c">주기</th></tr></thead>
              <tbody>
            {groups.map((g) => {
              const facCount = g.items.filter((r) => r.facCode).length;
              const auto = [...g.cycles].filter((c) => c > 0);
              const cyc = g.cycles.size > 1 ? '주기 다름' : auto.length ? cycleLabel(auto[0]) : '수동';
              const tip = [
                `${g.table}${tableComment[g.table] ? ` (${tableComment[g.table]})` : ''}`,
                facCount ? `설비 ${facCount}개` : '공통 (설비 무관)',
                g.cycles.size > 1 ? '설비별 주기 다름' : auto.length ? `자동 · ${cycleLabel(auto[0])}` : '수동',
                `마지막 실행: ${g.last ? formatDateTime(g.last).slice(0, 16) : '없음'}`,
              ].join('\n');
              return (
                <tr key={g.table} title={tip} className={g.table === selTable ? 'is-sel' : ''}
                    onClick={() => setParams({ table: g.table })}>
                  <td className="is-mono">{g.table}</td>
                  <td className="is-sub">{tableComment[g.table] || ''}</td>
                  <td className="is-c">{facCount ? `설비 ${facCount}` : '공통'}</td>
                  <td className="is-c">{cyc}</td>
                </tr>
              );
            })}
              </tbody>
            </table>
            )}
          </div>
          <div className="ui-side-foot">{swHint}</div>
        </div>

        <div className="ui-main card">
          <div className="ui-main-h">
            <span className="ssch-main-title">
              {sel ? `${sel.table}${tableComment[sel.table] ? ` (${tableComment[sel.table]})` : ''} · 설비 ${sel.items.length}개 등록` : '스케줄 설정'}
            </span>
            {sel && (
              <div className="ui-main-h-right">
                <span className="ssch-head-meta">{dirtyRows.length ? `저장하지 않은 변경 ${dirtyRows.length}건 (초록 줄)` : '변경 없음'}</span>
                <button type="button" className="ui-btn ui-btn-sm smap-btn-warning" onClick={runAll} disabled={busy.all}>
                  <IconPlayerPlay size={14} />{busy.all ? '실행 중…' : '모든 설비 실행'}
                </button>
                <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={() => saveRows(dirtyRows, '설비별 설정')} disabled={!dirtyRows.length || busy.save}>
                  <IconDeviceFloppy size={14} />저장
                </button>
              </div>
            )}
          </div>
          {!sel ? <div className="ui-main-empty">왼쪽에서 테이블을 고르세요.</div> : (
            <div className="smap-detail ssch-detail">
              <div className="ssch-common">
                <div className="ssch-common-title">공통 설정</div>
                <label>주기</label>
                <CycleSelect className="ssch-input" value={common.cycle} onChange={(v) => setCommon((c) => ({ ...c, cycle: v }))} />
                <label>최대 건수</label>
                <input className="ssch-input ssch-num" type="number" min={100} max={100000} step={100} value={common.max}
                       onChange={(e) => setCommon((c) => ({ ...c, max: e.target.value }))} />
                <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={applyCommon} disabled={busy.save}>
                  모든 설비에 적용
                </button>
                <span className="ssch-hint">필요한 설비만 아래에서 따로 바꿀 수 있습니다.</span>
              </div>

              <div className="ssch-body">
                <table className="smap-table ssch-table">
                  <colgroup>
                    {/* 2026-12-02: 설비 칸을 줄이고(넘치면 …) 이어받기·실행 칸을 넓혀 가로 스크롤이 생기지 않게 */}
                    <col /><col style={{ width: 78 }} /><col style={{ width: 84 }} /><col style={{ width: 80 }} />
                    <col style={{ width: 100 }} /><col style={{ width: 72 }} /><col style={{ width: 86 }} /><col style={{ width: 124 }} />
                  </colgroup>
                  <thead>
                    <tr><th>설비</th><th>기준 DB</th><th>주기</th><th>최대 건수</th><th>마지막 성공</th><th>최근 결과</th><th>이어받기</th><th>실행</th></tr>
                  </thead>
                  <tbody>
                    {sel.items.map((r) => {
                      const k = keyOf(r);
                      return (
                        <tr key={k} className={isDirty(r) ? 'is-new' : undefined}>
                          <td><strong>{facName(r.facCode)}</strong>{r.facCode && <span className="ssch-code"> {r.facCode}</span>}</td>
                          <td className="ssch-muted">{srcLabel[r.srcDb] ? `${srcLabel[r.srcDb]}` : (r.srcDb || '-')}</td>
                          <td>
                            <CycleSelect className="smap-cell-input" value={r.editCycle} onChange={(v) => patch(r, { editCycle: v })} />
                          </td>
                          <td>
                            <input className="smap-cell-input" type="number" min={100} max={100000} step={100} value={r.editMax}
                                   onChange={(e) => patch(r, { editMax: Number(e.target.value) || 0 })} />
                          </td>
                          <td className="ssch-muted">{r.lastSyncAt ? formatDateTime(r.lastSyncAt).slice(0, 16) : <span className="smap-sync-badge is-never">미동기화</span>}</td>
                          <td>
                            {(() => {
                              const l = lastResult(r);
                              if (!l) return <span className="ssch-muted">-</span>;
                              return (
                                <span className={`smap-sync-badge ${l.syncStatus === 'SUCCESS' ? 'is-done' : 'is-never'}`} title={l.errorMsg || l.lastSyncAt}>
                                  {l.syncStatus === 'SUCCESS' ? `성공 ${Number(l.syncCount || 0).toLocaleString()}건` : '실패'}
                                </span>
                              );
                            })()}
                          </td>
                          <td className="ssch-muted" title="다음 동기화가 이어받을 위치(증분 키)">{r.lastCode ?? '-'}</td>
                          <td>
                            <div className="smap-row-actions">
                              <button type="button" className="ui-btn ui-btn-sm smap-btn-warning" onClick={() => run(r)} disabled={busy[`${k}|ASC`]}>
                                <IconPlayerPlay size={12} />{busy[`${k}|ASC`] ? '실행중' : '실행'}
                              </button>
                              {TIME_KEYED.has(r.tgtTable) && (
                                <button type="button" className="ui-btn ui-btn-sm" title="이어받기 위치는 그대로 두고 최신 데이터를 최대 건수만큼 더 가져옵니다"
                                        onClick={() => run(r, 'DESC')} disabled={busy[`${k}|DESC`]}>
                                  {busy[`${k}|DESC`] ? '실행중' : '최신순'}
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>

                <div className="ssch-log-title">최근 실행 이력</div>
                <table className="smap-table ssch-log">
                  <colgroup><col style={{ width: 150 }} /><col style={{ width: 150 }} /><col style={{ width: 100 }} /><col style={{ width: 90 }} /><col style={{ width: 80 }} /><col style={{ width: 80 }} /><col /></colgroup>
                  <thead><tr><th>실행 시각</th><th>설비</th><th>기준 DB</th><th>건수</th><th>결과</th><th>실행</th><th>오류</th></tr></thead>
                  <tbody>
                    {!logs.length && <tr><td colSpan={7} className="smap-empty">이력이 없습니다.</td></tr>}
                    {logs.map((l, i) => (
                      // eslint-disable-next-line react/no-array-index-key
                      <tr key={i}>
                        <td>{l.lastSyncAt ? formatDateTime(l.lastSyncAt).slice(0, 19) : '-'}</td>
                        <td className="ssch-muted">{l.facCode != null ? facName(l.facCode) : '(기록 없음)'}</td>
                        <td className="ssch-muted">{l.srcDb || '-'}</td>
                        <td>{Number(l.syncCount || 0).toLocaleString()}건</td>
                        <td><span className={`smap-sync-badge ${l.syncStatus === 'SUCCESS' ? 'is-done' : 'is-never'}`}>{l.syncStatus === 'SUCCESS' ? '성공' : (l.syncStatus || '-')}</span></td>
                        <td className="ssch-muted">{l.createdBy === 'scheduler' ? '자동' : (l.createdBy || '-')}</td>
                        <td className="ssch-err" title={l.errorMsg || ''}>{l.errorMsg || ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </Page>
  );
}
