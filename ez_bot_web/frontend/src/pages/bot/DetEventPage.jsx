import { useEffect, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import detApi, { hoursAgo, localInput } from '../../api/bot/detApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import useStableCallback from '../../hooks/useStableCallback';
import { fieldError } from './detCommon';
import './DetPage.css';

/**
 * 추론모델관리 › 문제 기록 (2026-12-23, 12-24 이름 변경 "사건 관리" → "문제 기록", 본문은 "문제 발생") — 요청서 9번·10번 ⑥
 *   문제 발생 = 실제로 일어난 일(코드·DB 이름은 event 그대로). 감지 알림의 자동 판정(적중/미적중)과 미감지 문제 집계의 기준이 된다.
 *   · PLC 알람: 판정 주기마다 수집기 ALARM 태그 전부에서 자동으로 가져온다(1 발생 → 2 해제를 한 건으로, 같은 알람은 한 번만 — 사용자 결정 12-23)
 *   · 직접 등록: 대상·종류·시작/종료·원인 메모
 *   · 비가동: 지금은 비가동 표가 없어 자동 연동하지 않는다 — 수동으로 "비가동 미확정"을 넣고 원인을 적어 확정할 수 있다
 */
export default function DetEventPage() {
  const toast = useToast();
  const [meta, setMeta] = useState(null);
  const [plcs, setPlcs] = useState([]);
  const [q, setQ] = useState({ from: hoursAgo(24 * 7), to: localInput(new Date()), target: '', type: '' });
  const [rows, setRows] = useState(null);
  const [add, setAdd] = useState(null);
  const [edit, setEdit] = useState(null);

  useEffect(() => {
    detApi.meta().then(setMeta).catch((e) => toast.error(getErrorMessage(e)));
    detApi.plcs().then((d) => setPlcs(d?.items ?? [])).catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);
  const load = useStableCallback(async () => {
    try {
      setRows(await detApi.events({ ...q, target: q.target || undefined, type: q.type || undefined }));
    } catch (e) {
      setRows(null);
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { load(); }, [load]);

  const types = meta?.eventTypes ?? [];
  return (
    <Page>
      <PageHeader
        desc={<>감지 알림이 맞았는지 판정하는 기준인 <b>문제 발생</b>(실제로 일어난 일)을 봅니다. PLC 알람은 <b>판정 주기마다 수집기 알람 태그 전부</b>에서 자동으로 가져오고, 그 밖의 문제는 직접 등록합니다.</>}
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}><IconRefresh size={15} />새로고침</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={() => setAdd({ targetId: plcs[0]?.plcCode || '', type: 'MANUAL', startedAt: localInput(new Date()), endedAt: '', title: '', cause: '' })}
              disabled={!plcs.length}><IconPlus size={15} />직접 등록</button>
          </>
        )}
      />
      <div className="det-card det-card-fix">
        <div className="det-row">
          <label className="det-f"><span>시작</span><input type="datetime-local" value={q.from} onChange={(e) => setQ({ ...q, from: e.target.value })} /></label>
          <label className="det-f"><span>끝</span><input type="datetime-local" value={q.to} onChange={(e) => setQ({ ...q, to: e.target.value })} /></label>
          <label className="det-f"><span>대상 PLC</span><select value={q.target} onChange={(e) => setQ({ ...q, target: e.target.value })}>
            <option value="">전체</option>{plcs.map((p) => <option key={p.plcCode} value={p.plcCode}>{p.plcName}</option>)}</select></label>
          <label className="det-f"><span>종류</span><select value={q.type} onChange={(e) => setQ({ ...q, type: e.target.value })}>
            <option value="">전체</option>{types.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}</select></label>
          <button type="button" className="ui-btn" onClick={load}>조회</button>
          <span className="det-sub">기간은 최대 31일 · 건수 {rows?.items?.length ?? 0}{rows?.truncated ? '(일부만 표시)' : ''}</span>
        </div>
        <div className="det-note">비가동 기록 표가 아직 없어 비가동 고장은 자동으로 가져오지 않습니다. 필요하면 "비가동 미확정"으로 등록하고, 원인을 적어 확정하면 "비가동 확정 고장"으로 바뀝니다(원인 "기타"는 미확정).</div>
        <div className="det-scroll det-fill">
          <table className="det-table">
            <thead><tr><th style={{ width: 130 }}>발생</th><th style={{ width: 130 }}>해제·종료</th><th style={{ width: 150 }}>대상</th><th style={{ width: 120 }}>종류</th>
              <th style={{ width: 70 }}>주소</th><th>이름·내용</th><th style={{ width: 70 }}>출처</th><th style={{ width: 50 }}>확정</th><th>원인</th><th style={{ width: 70 }} /></tr></thead>
            <tbody>
              {rows && !rows.items.length && <tr><td colSpan={10} className="det-empty">기간 안에 문제 발생이 없습니다.</td></tr>}
              {(rows?.items ?? []).map((r) => (
                <tr key={r.eventId}>
                  <td className="c">{r.startedAt}</td><td className="c">{r.endedAt || (r.source === 'COLLECTOR' ? '켜져 있음' : '-')}</td><td>{r.plcName}</td>
                  <td className="c">{r.typeName}</td><td className="det-addr">{r.address || '-'}</td><td className="det-wrap">{r.title || ''}</td>
                  <td className="c">{r.source === 'COLLECTOR' ? '수집기' : '수동'}</td><td className="c">{r.confirmedYn === 'Y' ? '확정' : '미확정'}</td>
                  <td className="det-wrap">{r.cause || ''}</td>
                  <td className="c">{r.source === 'MANUAL' && <button type="button" className="ui-btn ui-btn-sm" onClick={() => setEdit({ eventId: r.eventId, type: r.type, cause: r.cause || '', confirmedYn: r.confirmedYn })}>원인</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {add && <AddModal init={add} plcs={plcs} types={types.filter((t) => t.manual)} onClose={() => setAdd(null)} onDone={() => { setAdd(null); load(); }} />}
      {edit && <CauseModal init={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); load(); }} />}
    </Page>
  );
}

function AddModal({ init, plcs, types, onClose, onDone }) {
  const toast = useToast();
  const [v, setV] = useState(init);
  const [errors, setErrors] = useState({});
  const save = async () => {
    setErrors({});
    try {
      await detApi.eventSave(v);
      toast.success('문제 발생을 등록했습니다.');
      onDone();
    } catch (e) {
      if (e?.data?.fields) setErrors(e.data.fields);
      toast.error(getErrorMessage(e));
    }
  };
  return (
    <Modal open title="문제 직접 등록" onClose={onClose} width={620} footer={<button type="button" className="ui-btn ui-btn-primary" onClick={save}>등록</button>}>
      <div className="det-grid2">
        <label className="det-f"><span>대상 PLC *</span><select value={v.targetId} onChange={(e) => setV({ ...v, targetId: e.target.value })}>
          {plcs.map((p) => <option key={p.plcCode} value={p.plcCode}>{p.plcName} ({p.plcCode})</option>)}</select>{fieldError(errors, 'targetId')}</label>
        <label className="det-f"><span>종류 *</span><select value={v.type} onChange={(e) => setV({ ...v, type: e.target.value })}>
          {types.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}</select>{fieldError(errors, 'type')}</label>
        <label className="det-f"><span>시작 *</span><input type="datetime-local" value={v.startedAt} onChange={(e) => setV({ ...v, startedAt: e.target.value })} />{fieldError(errors, 'startedAt')}</label>
        <label className="det-f"><span>종료</span><input type="datetime-local" value={v.endedAt} onChange={(e) => setV({ ...v, endedAt: e.target.value })} />{fieldError(errors, 'endedAt')}</label>
        <label className="det-f" style={{ gridColumn: '1 / 3' }}><span>내용</span><input value={v.title} maxLength={200} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder="예: 3존 히터 단선" /></label>
        <label className="det-f" style={{ gridColumn: '1 / 3' }}><span>원인 메모</span><textarea rows={3} maxLength={300} value={v.cause} onChange={(e) => setV({ ...v, cause: e.target.value })} />{fieldError(errors, 'cause')}</label>
      </div>
    </Modal>
  );
}

function CauseModal({ init, onClose, onDone }) {
  const toast = useToast();
  const [v, setV] = useState(init);
  const [errors, setErrors] = useState({});
  const downtime = v.type === 'DOWNTIME_UNCONFIRMED' || v.type === 'DOWNTIME_CONFIRMED';
  const save = async () => {
    setErrors({});
    try {
      const r = await detApi.eventUpdate(v);
      toast.success(r?.type === 'DOWNTIME_CONFIRMED' ? '원인을 저장하고 확정했습니다.' : '저장했습니다.');
      onDone();
    } catch (e) {
      if (e?.data?.fields) setErrors(e.data.fields);
      toast.error(getErrorMessage(e));
    }
  };
  return (
    <Modal open title="문제 원인" onClose={onClose} width={520} footer={<button type="button" className="ui-btn ui-btn-primary" onClick={save}>저장</button>}>
      <label className="det-f"><span>원인</span><textarea rows={3} maxLength={300} value={v.cause} onChange={(e) => setV({ ...v, cause: e.target.value })} /></label>
      {fieldError(errors, 'cause')}
      {downtime && (
        <div className="det-radio" style={{ marginTop: 8 }}>
          <label><input type="radio" checked={v.confirmedYn === 'Y'} onChange={() => setV({ ...v, confirmedYn: 'Y' })} />확정(비가동 확정 고장)</label>
          <label><input type="radio" checked={v.confirmedYn !== 'Y'} onChange={() => setV({ ...v, confirmedYn: 'N' })} />미확정</label>
        </div>
      )}
    </Modal>
  );
}
