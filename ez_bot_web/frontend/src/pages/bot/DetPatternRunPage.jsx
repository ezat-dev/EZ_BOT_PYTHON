import { useEffect, useMemo, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import detApi, { fmtNum, hoursAgo, localInput } from '../../api/bot/detApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import useStableCallback from '../../hooks/useStableCallback';
import { HelpTip } from './detCommon';
import './DetPage.css';

/**
 * 추론모델관리 › 패턴 운전 결과 (2026-12-28 파트 3 R3)
 *   Rule 패턴 규칙(LOT 단위)이 운전(작업 LOT) 하나가 끝날 때마다 남긴 한 줄 결과를 표로 본다. 그래프·애니메이션 없음.
 *   · 운전별: 기간·설비·패턴·판정으로 거르고, 머리글을 눌러 정렬, 행을 누르면 항목별 표
 *   · 패턴별 모아 보기: 같은 패턴 번호끼리 운전 수·판정·걸린 시간·항목별 최대 편차를 비교
 *   패턴 DB 에 스텝(승온·유지·강온) 정보가 없어 스텝별 표 대신 항목별 표를 보인다.
 */
const LEVEL_TXT = { NORMAL: '정상', OBSERVE: '주의', CAUTION: '경고', WARNING: '심각', NOEVAL: '평가 불가', UNKNOWN: '알 수 없는 패턴' };
const LEVEL_ORDER = { NORMAL: 0, NOEVAL: -1, UNKNOWN: -2, OBSERVE: 1, CAUTION: 2, WARNING: 3 };
const COLS = [
  { key: 'startedAt', name: '시작', w: 130 },
  { key: 'endedAt', name: '종료', w: 130 },
  { key: 'minutes', name: '걸린 시간', w: 80 },
  { key: 'plcName', name: '설비(PLC)', w: 140 },
  { key: 'modelName', name: '모델', w: 0 },
  { key: 'lotNo', name: 'LOT', w: 120 },
  { key: 'ptrnCode', name: '패턴', w: 130 },
  { key: 'level', name: '종합 판정', w: 100 },
  { key: 'worstItem', name: '최대 편차 항목', w: 120 },
  { key: 'worstDev', name: '최대 편차', w: 90 },
];
const mins = (m) => (m == null ? '-' : m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`);
const dev = (v, unit) => (v == null ? '-' : `${v > 0 ? '+' : ''}${fmtNum(v)}${unit ? ` ${unit}` : ''}`);

export default function DetPatternRunPage() {
  const toast = useToast();
  const [plcs, setPlcs] = useState([]);
  const [q, setQ] = useState({ from: hoursAgo(24 * 7), to: localInput(new Date()), plc: '', ptrn: '', level: '' });
  const [data, setData] = useState(null);
  const [view, setView] = useState('runs');
  const [sort, setSort] = useState({ key: 'startedAt', dir: -1 });
  const [sel, setSel] = useState(null);

  useEffect(() => {
    detApi.plcs().then((d) => setPlcs(d?.items ?? [])).catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);

  const load = useStableCallback(async (over) => {
    const p = { ...q, ...(over || {}) };
    try {
      const d = await detApi.patternRuns({ from: p.from, to: p.to, plc: p.plc || undefined, ptrn: p.ptrn || undefined, level: p.level || undefined });
      setData(d);
      setSel(null);
    } catch (e) {
      setData(null);
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => {
    const list = [...(data?.items ?? [])];
    const val = (r) => {
      const v = r[sort.key];
      if (sort.key === 'level') return LEVEL_ORDER[v] ?? -3;
      if (sort.key === 'worstDev') return v == null ? -Infinity : Math.abs(v);
      return v ?? '';
    };
    list.sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * sort.dir);
    return list;
  }, [data, sort]);
  const cur = rows.find((r) => r.runId === sel);
  const head = (c) => (
    <th key={c.key} style={c.w ? { width: c.w } : undefined} className="det-sort" aria-sort={sort.key === c.key ? (sort.dir > 0 ? 'ascending' : 'descending') : 'none'}
      onClick={() => setSort((s) => ({ key: c.key, dir: s.key === c.key ? -s.dir : -1 }))}>
      {c.name}{sort.key === c.key ? (sort.dir > 0 ? ' ▲' : ' ▼') : ''}
    </th>
  );
  const unitOf = (r) => (r.items || []).find((x) => x.label === r.worstItem)?.unit;
  const byPattern = (code) => { setQ((v) => ({ ...v, ptrn: code })); setView('runs'); load({ ptrn: code }); };

  return (
    <Page>
      <PageHeader
        desc={<>Rule <b>패턴 규칙(LOT 단위)</b>이 작업 LOT 하나가 끝날 때마다 남긴 운전 결과입니다. 패턴 값(패턴 DB)과 현재값의 차이를 항목별로 봅니다.</>}
        actions={<button type="button" className="ui-btn" onClick={() => load()}><IconRefresh size={15} />새로고침</button>}
      />
      <div className="det-card det-card-fix">
        <div className="det-row">
          <label className="det-f"><span>시작</span><input type="datetime-local" value={q.from} onChange={(e) => setQ({ ...q, from: e.target.value })} /></label>
          <label className="det-f"><span>끝</span><input type="datetime-local" value={q.to} onChange={(e) => setQ({ ...q, to: e.target.value })} /></label>
          <label className="det-f"><span>설비(PLC)</span><select value={q.plc} onChange={(e) => setQ({ ...q, plc: e.target.value })}>
            <option value="">전체</option>{plcs.map((p) => <option key={p.plcCode} value={p.plcCode}>{p.plcName}</option>)}</select></label>
          <label className="det-f"><span>패턴</span><input value={q.ptrn} maxLength={50} placeholder="패턴 코드" onChange={(e) => setQ({ ...q, ptrn: e.target.value })}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) load(); }} /></label>
          <label className="det-f"><span>판정</span><select value={q.level} onChange={(e) => setQ({ ...q, level: e.target.value })}>
            <option value="">전체</option>{Object.entries(LEVEL_TXT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <button type="button" className="ui-btn" onClick={() => load()}>조회</button>
          <span className="det-sub">기간은 최대 31일 · 운전 {data?.total ?? 0}건</span>
        </div>
        <div className="det-radio" role="radiogroup" aria-label="보기">
          <label><input type="radio" checked={view === 'runs'} onChange={() => setView('runs')} />운전별</label>
          <label><input type="radio" checked={view === 'pattern'} onChange={() => setView('pattern')} />패턴별 모아 보기</label>
          <HelpTip label="보기" text={'운전별: 머리글을 누르면 정렬, 행을 누르면 아래에 항목별 표가 나옵니다.\n패턴별 모아 보기: 같은 패턴의 운전을 모아 판정 수·평균 걸린 시간·항목별 최대 편차를 비교합니다. 패턴 코드를 누르면 그 패턴의 운전만 봅니다.\n종합 판정은 운전 중 10분 판정의 가장 높은 단계입니다. 최대 편차·허용폭 밖 시간은 1분 값으로 셉니다(작업 시작 후 대기 시간은 뺌).'} />
        </div>
        {view === 'runs' ? (
          <>
            <div className="det-scroll det-fill">
              <table className="det-table det-click-rows">
                <thead><tr>{COLS.map(head)}</tr></thead>
                <tbody>
                  {data && !rows.length && <tr><td colSpan={COLS.length} className="det-empty">기간 안에 끝난 운전 결과가 없습니다.</td></tr>}
                  {rows.map((r) => (
                    <tr key={r.runId} className={`det-click${sel === r.runId ? ' is-cur' : ''}`} onClick={() => setSel(r.runId)}>
                      <td className="c">{r.startedAt}</td><td className="c">{r.endedAt}</td><td className="c">{mins(r.minutes)}</td>
                      <td>{r.plcName}</td><td className="det-ell" title={r.modelName}>{r.modelName}</td><td className="c">{r.lotNo}</td>
                      <td className="c">{r.ptrnCode || '-'}</td><td className="c"><b>{r.levelName}</b></td>
                      <td>{r.worstItem || '-'}</td><td className="num">{dev(r.worstDev, unitOf(r))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {cur && (
              <div className="det-sub-block">
                <div className="det-sec">항목별 — LOT {cur.lotNo} · 패턴 {cur.ptrnCode || '-'} · {cur.levelName}{cur.alertId ? ` · 알림 #${cur.alertId}` : ''}</div>
                {cur.note && <div className="det-note">{cur.note}</div>}
                <table className="det-table">
                  <thead><tr><th>항목</th><th style={{ width: 110 }}>패턴 값</th><th style={{ width: 90 }}>허용폭</th><th style={{ width: 110 }}>최대 편차</th>
                    <th style={{ width: 120 }}>허용폭 밖 시간</th><th style={{ width: 90 }}>값 개수</th></tr></thead>
                  <tbody>
                    {!(cur.items || []).length && <tr><td colSpan={6} className="det-empty">항목 결과가 없습니다.</td></tr>}
                    {(cur.items || []).map((x) => (
                      <tr key={x.label}>
                        <td>{x.label}</td><td className="num">{x.target == null ? 'PLC 설정값' : `${fmtNum(x.target)}${x.unit ? ` ${x.unit}` : ''}`}</td>
                        <td className="num">± {fmtNum(x.tol ?? 0)}</td><td className="num">{dev(x.maxDev, x.unit)}</td>
                        <td className="num">{mins(x.outMin)}</td><td className="num">{x.n ?? 0}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        ) : (
          <div className="det-scroll det-fill">
            <table className="det-table">
              <thead><tr><th style={{ width: 140 }}>패턴</th><th style={{ width: 70 }}>운전 수</th><th style={{ width: 60 }}>정상</th><th style={{ width: 60 }}>주의</th>
                <th style={{ width: 60 }}>경고</th><th style={{ width: 60 }}>심각</th><th style={{ width: 80 }}>평가 불가</th><th style={{ width: 110 }}>평균 걸린 시간</th>
                <th>항목별 최대 편차 (평균 / 가장 큰 값 · 허용폭 밖 합계)</th></tr></thead>
              <tbody>
                {data && !(data.byPattern || []).length && <tr><td colSpan={9} className="det-empty">기간 안에 끝난 운전 결과가 없습니다.</td></tr>}
                {(data?.byPattern ?? []).map((g) => (
                  <tr key={g.ptrnCode}>
                    <td className="c"><button type="button" className="ui-btn ui-btn-sm" onClick={() => byPattern(g.ptrnCode)}>{g.ptrnCode}</button></td>
                    <td className="num">{g.runs}</td>
                    {['NORMAL', 'OBSERVE', 'CAUTION', 'WARNING'].map((k) => <td key={k} className="num">{g.levels[k] || 0}</td>)}
                    <td className="num">{(g.levels.NOEVAL || 0) + (g.levels.UNKNOWN || 0)}</td>
                    <td className="c">{mins(g.avgMinutes)}</td>
                    <td className="det-wrap">{(g.items || []).map((x) => `${x.label} ${fmtNum(x.avgMaxDev)} / ${fmtNum(x.maxDev)}${x.unit ? ` ${x.unit}` : ''} · ${mins(x.outMin)}`).join('  |  ') || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Page>
  );
}
