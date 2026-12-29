import { useEffect, useState } from 'react';
import { IconPlayerPlay, IconRefresh } from '@tabler/icons-react';
import detApi, { fmtHours, fmtNum, hoursAgo, localInput } from '../../api/bot/detApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import useStableCallback from '../../hooks/useStableCallback';
import { LevelText, fieldError } from './detCommon';
import { T } from './detText';
import { modelShort, modelShorts, modelTip } from '../../constants/modelNames';
import './DetPage.css';

/**
 * 추론모델관리 › 알림 목록 (2026-12-23, 12-24 이름 변경 "감지 결과·알림" → "알림 목록") — 요청서 10번 ④·⑤
 *   모델 현황 · 알림 이력(자동 판정·의견, 내용 = 알림 문장) · 판정 결과(기간 필수, 최대 7일) · 미감지 문제 · 모델별 집계 · 실행 기록
 *   [지금 실행] 직전 판정 주기 기준 시각으로 한 번 / [재계산] 기간(최대 24시간)을 다시 계산(알림은 자동 실행에서만 만든다)
 *   [판정 주기] 12-24 — 설정 DET_STEP_MIN(5·10·15·30분, 기본 10). 판정 루프와 모델 화면의 "= N분"이 같이 쓴다
 * ⚠️ 표 중심, 그래프·애니메이션 없음.
 */
const TABS = [
  ['status', T.modelStatus], ['alerts', '알림 이력'], ['results', '판정 결과'], ['missed', T.missed], ['stats', '모델별 집계'], ['runs', '실행 기록'],
];
const DET_METHODS = ['RULE', 'TREND', 'ISOLATION'];   // 12-28 모델 이름은 constants/modelNames 한 곳에서(목록 종류 열 = 약칭)

export default function DetMonitorPage() {
  const toast = useToast();
  const [tab, setTab] = useState('status');
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [recalc, setRecalc] = useState(null);
  const [stepOpen, setStepOpen] = useState(false);
  const step = status?.stepMin ?? 10;

  const loadStatus = useStableCallback(async () => {
    try {
      setStatus(await detApi.status());
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { loadStatus(); }, [loadStatus]);

  const runNow = async () => {
    setBusy(true);
    try {
      const r = await detApi.runNow();
      toast.success(`${r.baseTime} 판정 — 모델 ${r.models}개, 성공 ${r.ok}, 실패 ${r.fail}`);
      loadStatus();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page>
      <PageHeader
        desc={<>감지 모델({modelShorts(DET_METHODS)})이 <b>{step}분마다</b>(판정 주기) 낸 판정과 알림을 봅니다. 알림이 열린 뒤 <b>{status?.judgeHours ?? 24}시간</b> 안에 같은 PLC에서 문제(PLC 알람 등)가 발생하면 <b>적중</b>, 없으면 <b>미적중</b>으로 자동 판정합니다.</>}
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={loadStatus}><IconRefresh size={15} />새로고침</button>
            <button type="button" className="ui-btn" onClick={() => setStepOpen(true)} disabled={!status}>판정 주기</button>
            <button type="button" className="ui-btn" onClick={() => setRecalc({ modelId: '', from: hoursAgo(1), to: localInput(new Date()) })}>재계산</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={runNow} disabled={busy}><IconPlayerPlay size={15} />지금 실행</button>
          </>
        )}
      />
      <div className="det-kv">
        <span><b>판정</b>{status ? (status.enabled ? `켜짐(${step}분마다)` : '꺼짐(DET_ENABLED=N)') : '-'}</span>
        <span><b>마지막 자동 실행</b>{status?.lastBase ? `${status.lastBase} 기준 (${status.lastRunAt})` : '서버 시작 후 아직 없음'}</span>
        <span><b>판정 주기</b>{status ? `${step}분 (기준 시각 + ${status.delaySec ?? 60}초에 실행)` : '-'}</span>
        <span><b>모델</b>{status?.items?.length ?? 0}개</span>
      </div>
      <div className="det-tabs">
        {TABS.map(([k, n]) => <button key={k} type="button" className={tab === k ? 'is-on' : ''} onClick={() => setTab(k)}>{n}</button>)}
      </div>
      <div className="det-card det-card-fix">
        {tab === 'status' && <StatusTab status={status} />}
        {tab === 'alerts' && <AlertsTab models={status?.items ?? []} />}
        {tab === 'results' && <ResultsTab models={status?.items ?? []} />}
        {tab === 'missed' && <MissedTab hours={status?.judgeHours ?? 24} />}
        {tab === 'stats' && <StatsTab />}
        {tab === 'runs' && <RunsTab runs={status?.runs ?? []} />}
      </div>
      {recalc && <RecalcModal init={recalc} models={status?.items ?? []} step={step} onClose={() => setRecalc(null)} onDone={loadStatus} />}
      {stepOpen && <StepModal current={step} choices={status?.stepChoices ?? [5, 10, 15, 30]} onClose={() => setStepOpen(false)} onDone={loadStatus} />}
    </Page>
  );
}

function StatusTab({ status }) {
  const items = status?.items ?? [];
  return (
    <div className="det-scroll det-fill">
    <table className="det-table">
      <thead><tr><th>모델</th><th style={{ width: 76 }}>방식</th><th style={{ width: 130 }}>대상</th><th style={{ width: 90 }}>상태</th><th style={{ width: 120 }}>기준 시각</th>
        <th style={{ width: 90 }}>값</th><th style={{ width: 80 }}>단계</th><th>근거</th><th style={{ width: 70 }}>열린 알림</th><th style={{ width: 200 }}>최근 오류</th></tr></thead>
      <tbody>
        {!items.length && <tr><td colSpan={10} className="det-empty">감지 모델이 없습니다. {modelShorts(DET_METHODS)} 모델 화면에서 등록하세요.</td></tr>}
        {items.map((m) => (
          <tr key={m.modelId}>
            <td><b>{m.modelName}</b>{m.useYn !== 'Y' && <span className="det-sub"> (미사용)</span>}</td>
            <td className="c" title={modelTip(m.method)}>{modelShort(m.method)}</td><td>{m.plcName}</td><td className="c">{m.statusName}</td>
            <td className="c">{m.lastBase || '-'}</td><td className="num">{fmtNum(m.lastValue)}</td>
            <td className="c"><LevelText level={m.lastLevel} />{m.nodata && <div className="det-sub">데이터 부족 중</div>}</td>
            <td className="det-wrap">{m.lastDetail || ''}</td>
            <td className="c">{m.alertLevel ? <LevelText level={m.alertLevel} /> : '-'}</td>
            <td className="det-wrap">{m.lastError ? `${m.lastErrorAt} ${m.lastError}` : '-'}</td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}

function Period({ value, onChange, onSearch, maxDays, children }) {
  return (
    <div className="det-row">
      <label className="det-f"><span>시작</span><input type="datetime-local" value={value.from} onChange={(e) => onChange({ ...value, from: e.target.value })} /></label>
      <label className="det-f"><span>끝</span><input type="datetime-local" value={value.to} onChange={(e) => onChange({ ...value, to: e.target.value })} /></label>
      {children}
      <button type="button" className="ui-btn" onClick={onSearch}>조회</button>
      <span className="det-sub">기간은 꼭 정해야 하며 최대 {maxDays}일입니다.</span>
    </div>
  );
}

function useQuery(fetcher, init) {
  const toast = useToast();
  const [q, setQ] = useState(init);
  const [rows, setRows] = useState(null);
  const run = useStableCallback(async () => {
    try {
      setRows(await fetcher(q));
    } catch (e) {
      setRows(null);
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { run(); }, [run]);
  return { q, setQ, rows, run };
}

function AlertsTab({ models }) {
  const { q, setQ, rows, run } = useQuery((x) => detApi.alerts({ ...x, modelId: x.modelId || undefined, state: x.state || undefined, judge: x.judge || undefined }),
    { from: hoursAgo(24 * 7), to: localInput(new Date()), modelId: '', state: '', judge: '' });
  const [op, setOp] = useState(null);
  return (
    <>
      <Period value={q} onChange={setQ} onSearch={run} maxDays={31}>
        <label className="det-f"><span>모델</span><select value={q.modelId} onChange={(e) => setQ({ ...q, modelId: e.target.value })}>
          <option value="">전체</option>{models.map((m) => <option key={m.modelId} value={m.modelId}>{m.modelName}</option>)}</select></label>
        <label className="det-f"><span>상태</span><select value={q.state} onChange={(e) => setQ({ ...q, state: e.target.value })}>
          <option value="">전체</option><option value="open">열림</option><option value="closed">닫힘</option></select></label>
        <label className="det-f"><span>자동 판정</span><select value={q.judge} onChange={(e) => setQ({ ...q, judge: e.target.value })}>
          <option value="">전체</option><option value="HIT">적중</option><option value="MISS">미적중</option><option value="PENDING">판정 전</option></select></label>
      </Period>
      <div className="det-scroll det-fill">
      <table className="det-table">
        <thead><tr><th style={{ width: 120 }}>발생</th><th style={{ width: 120 }}>해제</th><th>모델</th><th style={{ width: 80 }}>근거 모델</th><th style={{ width: 120 }}>대상</th><th style={{ width: 70 }}>지금</th><th style={{ width: 70 }}>최고</th>
          <th>내용</th><th style={{ width: 70 }}>자동 판정</th><th style={{ width: 180 }}>적중 문제</th><th style={{ width: 150 }}>의견</th><th style={{ width: 60 }} /></tr></thead>
        <tbody>
          {rows && !rows.items.length && <tr><td colSpan={12} className="det-empty">기간 안에 열린 알림이 없습니다.</td></tr>}
          {(rows?.items ?? []).map((a) => (
            <tr key={a.alertId}>
              <td className="c">{a.openedAt}</td><td className="c">{a.closedAt || '열림'}</td><td>{a.modelName}</td><td className="c" title={modelTip(a.method)}>{modelShort(a.method)}</td><td className="det-wrap">{a.targetName || a.targetId}</td>
              <td className="c"><LevelText level={a.level} /></td><td className="c"><LevelText level={a.peak} /></td><td className="det-wrap">{alertText(a)}</td>
              <td className="c">{a.judgeName}</td><td className="det-wrap">{a.hitEvent || '-'}</td>
              <td className="det-wrap">{a.opinionName ? `${a.opinionName}${a.memo ? ` — ${a.memo}` : ''}` : '-'}</td>
              <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => setOp(a)}>의견</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      <div className="det-note">의견(맞음·아님·모름)은 선택 사항이며 자동 판정을 바꾸지 않고 따로 저장됩니다.</div>
      {op && <OpinionModal alert={op} onClose={() => setOp(null)} onDone={() => { setOp(null); run(); }} />}
    </>
  );
}

function OpinionModal({ alert, onClose, onDone }) {
  const toast = useToast();
  const [v, setV] = useState({ opinion: alert.opinion || '', memo: alert.memo || '' });
  const [errors, setErrors] = useState({});
  const save = async () => {
    try {
      await detApi.opinion({ alertId: alert.alertId, opinion: v.opinion || null, memo: v.memo });
      toast.success('의견을 저장했습니다.');
      onDone();
    } catch (e) {
      if (e?.data?.fields) setErrors(e.data.fields);
      toast.error(getErrorMessage(e));
    }
  };
  return (
    <Modal open title="알림 의견" onClose={onClose} width={520} footer={<button type="button" className="ui-btn ui-btn-primary" onClick={save}>저장</button>}>
      <div className="det-kv"><span><b>모델</b>{alert.modelName}</span><span><b>발생</b>{alert.openedAt}</span><span><b>자동 판정</b>{alert.judgeName}</span></div>
      <div className="det-radio">
        {[['OK', '맞음'], ['NG', '아님'], ['UNKNOWN', '모름'], ['', '의견 없음']].map(([c, n]) => (
          <label key={c}><input type="radio" checked={v.opinion === c} onChange={() => setV({ ...v, opinion: c })} />{n}</label>
        ))}
      </div>
      {fieldError(errors, 'opinion')}
      <label className="det-f"><span>사유</span><textarea rows={3} maxLength={300} value={v.memo} onChange={(e) => setV({ ...v, memo: e.target.value })} /></label>
      {fieldError(errors, 'memo')}
    </Modal>
  );
}

function ResultsTab({ models }) {
  const { q, setQ, rows, run } = useQuery((x) => detApi.results({ ...x, modelId: x.modelId || undefined, level: x.level || undefined }),
    { from: hoursAgo(6), to: localInput(new Date()), modelId: '', level: '' });
  return (
    <>
      <Period value={q} onChange={setQ} onSearch={run} maxDays={7}>
        <label className="det-f"><span>모델</span><select value={q.modelId} onChange={(e) => setQ({ ...q, modelId: e.target.value })}>
          <option value="">전체</option>{models.map((m) => <option key={m.modelId} value={m.modelId}>{m.modelName}</option>)}</select></label>
        <label className="det-f"><span>단계</span><select value={q.level} onChange={(e) => setQ({ ...q, level: e.target.value })}>
          <option value="">전체</option>{['NORMAL', 'OBSERVE', 'CAUTION', 'WARNING', 'NODATA', 'SKIP'].map((l) => <option key={l} value={l}>{l === 'NORMAL' ? '정상' : l === 'OBSERVE' ? '주의' : l === 'CAUTION' ? '경고' : l === 'WARNING' ? '심각' : l === 'NODATA' ? '데이터 부족' : '대상 외'}</option>)}</select></label>
      </Period>
      <div className="det-scroll det-fill">
        <table className="det-table">
          <thead><tr><th style={{ width: 120 }}>기준 시각</th><th>모델</th><th style={{ width: 76 }}>방식</th><th style={{ width: 120 }}>대상</th><th style={{ width: 90 }}>값</th><th style={{ width: 80 }}>단계</th><th>근거</th><th style={{ width: 120 }}>계산 시각</th></tr></thead>
          <tbody>
            {rows && !rows.items.length && <tr><td colSpan={8} className="det-empty">기간 안에 판정 결과가 없습니다.</td></tr>}
            {(rows?.items ?? []).map((r) => (
              <tr key={`${r.modelId}-${r.targetId}-${r.baseTime}`}><td className="c">{r.baseTime}</td><td>{r.modelName}</td><td className="c" title={modelTip(r.method)}>{modelShort(r.method)}</td><td className="det-wrap">{r.targetName || r.targetId}</td>
                <td className="num">{fmtNum(r.value)}</td><td className="c"><LevelText level={r.level} /></td><td className="det-wrap">{r.detail}</td><td className="c">{r.calcTime}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows?.truncated && <div className="det-sub">결과가 많아 일부만 보입니다. 기간이나 모델로 좁히세요.</div>}
    </>
  );
}

function MissedTab({ hours }) {
  const { q, setQ, rows, run } = useQuery((x) => detApi.missed(x), { from: hoursAgo(24 * 7), to: localInput(new Date()) });
  return (
    <>
      <Period value={q} onChange={setQ} onSearch={run} maxDays={31} />
      <div className="det-note">문제가 발생했는데 같은 PLC에 직전 {hours}시간 안에 열린 알림이 없던 경우입니다. 그 PLC에 감지 모델을 만든 뒤에 발생한 문제만 셉니다.</div>
      <div className="det-scroll det-fill">
        <table className="det-table">
          <thead><tr><th style={{ width: 130 }}>발생 시각</th><th style={{ width: 150 }}>대상</th><th style={{ width: 110 }}>종류</th><th style={{ width: 80 }}>주소</th><th>이름</th></tr></thead>
          <tbody>
            {rows && !rows.items.length && <tr><td colSpan={5} className="det-empty">미감지 문제가 없습니다.</td></tr>}
            {(rows?.items ?? []).map((r) => (
              <tr key={r.eventId}><td className="c">{r.startedAt}</td><td>{r.plcName}</td><td className="c">{r.typeName}</td><td className="det-addr">{r.address || '-'}</td><td>{r.title || ''}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function StatsTab() {
  const { q, setQ, rows, run } = useQuery((x) => detApi.stats(x), { from: hoursAgo(24 * 30), to: localInput(new Date()) });
  return (
    <>
      <Period value={q} onChange={setQ} onSearch={run} maxDays={31} />
      <div className="det-scroll det-fill">
      <table className="det-table">
        <thead><tr><th>모델</th><th style={{ width: 76 }}>방식</th><th style={{ width: 130 }}>대상</th><th style={{ width: 70 }}>알림</th><th style={{ width: 70 }}>적중</th><th style={{ width: 70 }}>미적중</th>
          <th style={{ width: 70 }}>판정 전</th><th style={{ width: 90 }}>의견 맞음</th><th style={{ width: 110 }}>의견 아님(오경보)</th></tr></thead>
        <tbody>
          {rows && !rows.items.length && <tr><td colSpan={9} className="det-empty">감지 모델이 없습니다.</td></tr>}
          {(rows?.items ?? []).map((r) => (
            <tr key={r.modelId}><td>{r.modelName}</td><td className="c" title={modelTip(r.method)}>{modelShort(r.method)}</td><td>{r.plcCode}</td><td className="num">{r.total}</td><td className="num">{r.hit}</td>
              <td className="num">{r.miss}</td><td className="num">{r.pending}</td><td className="num">{r.ok}</td><td className="num">{r.ng}</td></tr>
          ))}
        </tbody>
      </table>
      </div>
    </>
  );
}

function RunsTab({ runs }) {
  return (
    <div className="det-scroll det-fill">
    <table className="det-table">
      <thead><tr><th style={{ width: 120 }}>기준 시각</th><th style={{ width: 70 }}>구분</th><th style={{ width: 150 }}>끝난 시각</th><th style={{ width: 60 }}>모델</th><th style={{ width: 60 }}>성공</th><th style={{ width: 60 }}>실패</th><th>메시지</th></tr></thead>
      <tbody>
        {!runs.length && <tr><td colSpan={7} className="det-empty">실행 기록이 없습니다.</td></tr>}
        {runs.map((r) => (
          <tr key={r.runId}><td className="c">{r.baseTime}</td><td className="c">{r.kind === 'AUTO' ? '자동' : '재계산'}</td><td className="c">{r.endedAt}</td>
            <td className="num">{r.modelCnt}</td><td className="num">{r.okCnt}</td><td className="num">{r.failCnt}</td><td className="det-wrap">{r.message || ''}</td></tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}

/** 12-24 판정 주기 — 5·10·15·30분 중 하나. 저장하면 판정 루프가 바로 새 주기로 기준 시각을 다시 잡는다 */
function StepModal({ current, choices, onClose, onDone }) {
  const toast = useToast();
  const [v, setV] = useState(current);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await detApi.stepSave(v);
      toast.success(`판정 주기를 ${r.before}분 → ${r.stepMin}분으로 바꿨습니다.`);
      onDone();
      onClose();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title="판정 주기" onClose={onClose} width={620} busy={busy}
      footer={<button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={busy || v === current}>저장</button>}>
      <div className="det-note">모든 감지 모델({modelShorts(DET_METHODS)})이 이 주기마다 판정합니다. 저장하면 다음 기준 시각부터 바로 적용됩니다.</div>
      <table className="det-table">
        <thead><tr><th style={{ width: 90 }}>선택</th><th style={{ width: 90 }}>주기</th><th>알림 시작 3회 · 알림 해제 3회일 때</th></tr></thead>
        <tbody>
          {choices.map((c) => (
            <tr key={c} onClick={() => setV(c)} style={{ cursor: 'pointer' }}>
              <td className="c"><input type="radio" name="det-step" checked={v === c} onChange={() => setV(c)} aria-label={`${c}분`} /></td>
              <td className="c"><b>{c}분</b>{c === current ? ' (지금)' : ''}</td>
              <td>알림 열림까지 {c * 3}분 · 닫힘까지 {c * 3}분{c === 10 ? ' (기본)' : ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="det-sub" style={{ marginTop: 6 }}>알림 시작·해제는 판정 횟수라서 주기를 바꾸면 알림이 열리고 닫히는 데 걸리는 시간이 같이 바뀝니다. Limit Approach 모델의 변화 구간과 지표 구간은 그대로입니다.</div>
      <div className="det-sub">주기가 짧을수록 수집기 조회가 늘어납니다. 이미 쌓인 판정 결과는 바뀌지 않습니다.</div>
    </Modal>
  );
}

/** 12-24 명명 규칙 — 알림 "내용": [단계] + 알림 중 마지막으로 주의 이상이었던 판정의 근거(추세는 알림 문장). 근거가 없으면 마지막 값 */
function alertText(a) {
  const lv = a.levelName && a.level !== 'NORMAL' ? a.levelName : (a.peakName || a.levelName || '');
  if (a.message) return `[${lv}] ${a.message}`;
  if (a.directionName && a.lastValue !== null && a.lastValue !== undefined) {
    return Number(a.lastValue) === 0 ? `[${lv}] ${a.directionName} 이미 벗어남` : `[${lv}] ${a.directionName}까지 약 ${fmtHours(a.lastValue)}`;
  }
  return `[${lv}] 값 ${fmtNum(a.lastValue)}`;
}

function RecalcModal({ init, models, step, onClose, onDone }) {
  const toast = useToast();
  const [v, setV] = useState(init);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    setErrors({});
    try {
      const r = await detApi.recalc({ ...v, modelId: v.modelId || null });
      toast.success(`재계산 ${r.from} ~ ${r.to} (${r.bases}개 시각) — 성공 ${r.ok}, 실패 ${r.fail}`);
      onDone();
      onClose();
    } catch (e) {
      if (e?.data?.fields) setErrors(e.data.fields);
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title="수동 재계산" onClose={onClose} width={560} busy={busy}
      footer={<button type="button" className="ui-btn ui-btn-primary" onClick={run} disabled={busy}>재계산</button>}>
      <div className="det-note">기간 안 {step}분 기준 시각마다 판정 결과와 지표 값을 다시 계산해 덮어씁니다(최대 24시간). 알림은 만들지 않습니다.</div>
      <div className="det-grid2">
        <label className="det-f" style={{ gridColumn: '1 / 3' }}><span>모델</span><select value={v.modelId} onChange={(e) => setV({ ...v, modelId: e.target.value })}>
          <option value="">사용 중인 모델 전체</option>{models.map((m) => <option key={m.modelId} value={m.modelId}>{m.modelName}</option>)}</select></label>
        <label className="det-f"><span>시작</span><input type="datetime-local" value={v.from} onChange={(e) => setV({ ...v, from: e.target.value })} />{fieldError(errors, 'from')}</label>
        <label className="det-f"><span>끝</span><input type="datetime-local" value={v.to} onChange={(e) => setV({ ...v, to: e.target.value })} />{fieldError(errors, 'to')}</label>
      </div>
    </Modal>
  );
}
