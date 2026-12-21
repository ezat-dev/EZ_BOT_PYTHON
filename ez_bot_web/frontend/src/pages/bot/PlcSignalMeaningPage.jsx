import { useEffect, useMemo, useRef, useState } from 'react';
import { IconCheck, IconRefresh, IconX } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid from '../../components/common/DataGrid';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import PlcSelect from '../../components/bot/plc/PlcSelect';
import useStableCallback from '../../hooks/useStableCallback';
import './PlcSignalMeaningPage.css';

/**
 * PLC관리 > 신호 의미 관리 (2026-11-30).
 *
 * 같은 "ON" 이라도 "모터 트립"은 문제, "모터 운전"은 정상이다. 신호마다 ON일 때 뜻을 정해 두면
 * 챗봇이 "모터"를 물었을 때 후보에 이상 / 동작 중·이상 없음 / 꺼짐을 붙이고 이상을 앞에 보여 준다.
 *
 * 자동 판정(Python signal_meaning.py): 관리자 확정 > 수집기 ALARM 태그 > 코멘트 낱말 > 래더 b접점.
 * "확인 필요"인 자동 판정은 챗봇이 쓰지 않는다 — 여기서 확정해야 쓴다.
 */

const MEANING = {
  FAULT: { label: 'ON이면 이상', cls: 'sm-fault' },
  NORMAL: { label: 'ON이면 정상', cls: 'sm-normal' },
  NONE: { label: '판정 안 함', cls: 'sm-none' },
};
const SOURCE = { ADMIN: '관리자 확정', ALARM_TAG: '수집기 알람 태그', COMMENT: '코멘트 낱말', LADDER: '래더 사용 형태' };

const VIEWS = [
  { v: 'check', label: '확인 필요' },
  { v: 'auto', label: '자동 판정(미확정)' },
  { v: 'admin', label: '관리자 확정' },
  { v: 'unknown', label: '근거 없음' },
  { v: '', label: '전체' },
];

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

export default function PlcSignalMeaningPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const grid = useRef(null);
  const [plcId, setPlcId] = useState(null);
  const [view, setView] = useState('check');
  const [meaning, setMeaning] = useState('');
  const [search, setSearch] = useState('');
  const [data, setData] = useState({ summary: null, items: [] });
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);

  const load = useStableCallback(async (force = false) => {
    if (!plcId) return;
    const s = ++seq.current;
    setLoading(true);
    try {
      const d = await plcApi.signalList(plcId, force);
      if (s === seq.current) setData({ summary: d?.summary ?? null, items: d?.items ?? [] });
    } catch (e) {
      if (s === seq.current) toast.error(getErrorMessage(e));
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });
  useEffect(() => { load(); }, [plcId, load]);

  const rows = useMemo(() => {
    const q = search.trim().toUpperCase();
    return data.items.filter((r) => {
      if (view === 'check' && !(r.check && r.source !== 'ADMIN')) return false;
      if (view === 'auto' && !(r.meaning && r.source !== 'ADMIN')) return false;
      if (view === 'admin' && r.source !== 'ADMIN') return false;
      if (view === 'unknown' && r.meaning) return false;
      if (meaning && (r.meaning || '-') !== meaning) return false;
      if (q && !`${r.device} ${r.comment || ''}`.toUpperCase().includes(q)) return false;
      return true;
    });
  }, [data.items, view, meaning, search]);

  const apply = async (value, { recommended = false } = {}) => {
    const sel = grid.current?.getSelectedData() ?? [];
    if (!sel.length) { toast.info('바꿀 행을 체크해주세요.'); return; }
    const items = recommended
      ? sel.filter((r) => r.meaning && r.source !== 'ADMIN').map((r) => ({ device: r.device, meaning: r.meaning }))
      : sel.map((r) => ({ device: r.device, meaning: value }));
    if (!items.length) { toast.info('고른 행에 확정할 추천 값이 없습니다(근거 없음·이미 확정).'); return; }
    const what = recommended ? '추천대로 확정' : value ? `"${MEANING[value].label}"으로 확정` : '확정 취소(자동 판정으로 되돌림)';
    if (items.length >= 20 && !(await confirm({ title: '신호 의미 확정', message: `${items.length}개 신호를 ${what}합니다.`, confirmText: '확정' }))) return;
    setBusy(true);
    try {
      const r = await plcApi.signalSave(plcId, items);
      toast.success(`${r?.saved ?? items.length}개 신호를 ${what}했습니다.`);
      grid.current?.deselectAll();
      await load(true);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const columns = useMemo(() => [
    { title: '주소', field: 'device', width: 90, frozen: true, cssClass: 'sm-addr' },
    { title: '코멘트', field: 'comment', width: 240, tooltip: true, formatter: (c) => c.getValue() || el('span', 'sm-dim', '(코멘트 없음)') },
    {
      title: 'ON일 때 의미', field: 'meaning', width: 140,
      formatter: (c) => {
        const m = MEANING[c.getValue()];
        if (!m) return el('span', 'sm-dim', '근거 없음');
        return el('span', `sm-badge ${m.cls}`, m.label);
      },
    },
    {
      title: '근거', field: 'source', width: 190,
      formatter: (c) => {
        const r = c.getRow().getData();
        const box = el('span', r.source === 'ADMIN' ? 'sm-src sm-src-admin' : 'sm-src', SOURCE[r.source] || '-');
        if (r.check && r.source !== 'ADMIN') box.appendChild(el('span', 'sm-check', ' · 확인 필요'));
        return box;
      },
    },
    { title: '판단 이유', field: 'reason', minWidth: 280, widthGrow: 2, tooltip: true },
    {
      title: '래더 사용', field: 'usage', width: 110, hozAlign: 'center',
      headerTooltip: '출력(OUT/SET) 조건에 a접점·b접점으로 쓰인 출력 수',
      formatter: (c) => {
        const u = c.getValue() || {};
        if (!u.no && !u.nc) return '';
        return `a ${u.no || 0} · b ${u.nc || 0}`;
      },
    },
  ], []);

  const s = data.summary;
  const n = (v) => Number(v || 0).toLocaleString();

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            신호가 <b>ON일 때</b> 이상인지(트립·과부하·알람), 정상 동작인지(운전·RUN)를 정합니다. 챗봇은 이 값과 지금 PLC 값으로
            후보에 이상 / 동작 중·이상 없음 / OFF를 붙입니다. 자동 판정 중 <b>확인 필요</b>는 챗봇이 쓰지 않으니 확인한 뒤 확정하세요.
          </>
        )}
        actions={(
          <button type="button" className="ui-btn" onClick={() => load(true)} disabled={!plcId}><IconRefresh size={15} />다시 판정</button>
        )}
      />

      <div className="ui-filter-bar sm-bar">
        <label>PLC</label>
        <PlcSelect value={plcId} onChange={setPlcId} style={{ minWidth: 240 }} />
        <select value={view} onChange={(e) => setView(e.target.value)}>
          {VIEWS.map((v) => <option key={v.v} value={v.v}>{v.label}</option>)}
        </select>
        <select value={meaning} onChange={(e) => setMeaning(e.target.value)}>
          <option value="">의미 전체</option>
          {Object.entries(MEANING).map(([k, m]) => <option key={k} value={k}>{m.label}</option>)}
          <option value="-">근거 없음</option>
        </select>
        <input type="text" placeholder="주소·코멘트" value={search} onChange={(e) => setSearch(e.target.value)} style={{ width: 200 }} />
      </div>

      {/* 통계 — 표 한 줄. 확인 필요·관리자 확정 칸은 누르면 그 목록만 본다 (2026-12-02: 카드 → 표, 색 없음) */}
      {s && (
        <table className="sm-stats">
          <thead>
            <tr>
              <th>비트 신호</th><th>ON이면 이상</th><th>ON이면 정상</th><th>판정 안 함</th><th>근거 없음</th>
              <th className="sm-stats-pick">확인 필요</th><th className="sm-stats-pick">관리자 확정</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>{n(s.total)}</td><td>{n(s.fault)}</td><td>{n(s.normal)}</td><td>{n(s.none)}</td><td>{n(s.unknown)}</td>
              <td className={`sm-stats-pick${view === 'check' ? ' on' : ''}`} onClick={() => setView('check')} title="눌러서 확인 필요한 신호만 보기">{n(s.check)}</td>
              <td className={`sm-stats-pick${view === 'admin' ? ' on' : ''}`} onClick={() => setView('admin')} title="눌러서 관리자가 확정한 신호만 보기">{n(s.admin)}</td>
            </tr>
          </tbody>
        </table>
      )}

      <div className="sm-actions">
        <span className="sm-actions-label">체크한 행을</span>
        <button type="button" className="ui-btn ui-btn-primary" onClick={() => apply(null, { recommended: true })} disabled={!plcId || busy}>
          <IconCheck size={15} />추천대로 확정
        </button>
        <button type="button" className="ui-btn sm-btn-fault" onClick={() => apply('FAULT')} disabled={!plcId || busy}>ON이면 이상</button>
        <button type="button" className="ui-btn sm-btn-normal" onClick={() => apply('NORMAL')} disabled={!plcId || busy}>ON이면 정상</button>
        <button type="button" className="ui-btn" onClick={() => apply('NONE')} disabled={!plcId || busy}>판정 안 함</button>
        <button type="button" className="ui-btn" onClick={() => apply(null)} disabled={!plcId || busy}><IconX size={15} />확정 취소</button>
      </div>

      <Panel title="신호 목록" count={rows.length}>
        <DataGrid
          ref={grid}
          columns={columns}
          data={rows}
          loading={loading}
          selectable
          index="device"
          placeholder={plcId ? '조건에 맞는 신호가 없습니다.' : 'PLC를 골라주세요.'}
        />
      </Panel>
      <div className="sm-foot">
        코멘트 업로드·다시 파싱은 확정값을 지우지 않습니다. 버튼·스위치·리셋, 브레이크·인터록·정지처럼 설비마다 뜻이 갈리는 신호는 자동으로 "판정 안 함"이 됩니다.
      </div>
    </Page>
  );
}
