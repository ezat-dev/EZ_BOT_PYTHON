import { useEffect, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import { downtimeApi, hoursAgo, localInput } from '../../api/bot/detApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import useStableCallback from '../../hooks/useStableCallback';
import { HelpTip, fieldError } from './detCommon';
import './DetPage.css';

/**
 * 추론모델관리 › 비가동 이력 (2026-12-29 파트 5 4단계)
 *   Rule "비가동 감지"가 자동으로 남긴 비가동을 표로 보고, 사람이 원인·조치·결과를 입력해 확인한다.
 *   · 미입력(끝났는데 아직 자동 감지) 건이 맨 위, 다음 진행 중, 다음 입력된 건
 *   · 행을 누르면 입력 창: [확인] = 확인됨(원인 분류·조치 결과 필수), [계획 정지], [비가동 아님]. 확인 뒤에도 [수정 저장] 가능
 *   · 바꿀 때마다 수정 이력(누가·언제·무엇을)이 한 줄씩 쌓인다
 *   표·입력칸 중심, 그래프·애니메이션 없음. 권한 sidebar.det_downtime(모델 관리와 따로).
 */
const mins = (m) => (m == null ? '-' : m >= 1440 ? `${Math.floor(m / 1440)}일 ${Math.floor((m % 1440) / 60)}시간`
  : m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`);
const sigText = (s) => `${s.label || s.address}(${s.address}) ${s.when === 'OFF' ? 'OFF' : 'ON'}일 때`;
const inputState = (r) => (r.entered ? '입력됨' : r.ongoing ? '진행 중' : '미입력');

export default function DetDowntimePage() {
  const toast = useToast();
  const [meta, setMeta] = useState(null);
  const [q, setQ] = useState({ from: hoursAgo(24 * 7), to: localInput(new Date()), plc: '', status: '', unentered: false });
  const [data, setData] = useState(null);
  const [openId, setOpenId] = useState(null);

  useEffect(() => {
    downtimeApi.meta().then(setMeta).catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);

  const load = useStableCallback(async () => {
    try {
      setData(await downtimeApi.list({ from: q.from, to: q.to, plc: q.plc || undefined, status: q.status || undefined, unentered: q.unentered ? 'Y' : undefined }));
    } catch (e) {
      setData(null);
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { load(); }, [load]);

  const rows = data?.items ?? [];
  return (
    <Page>
      <PageHeader
        desc={<>Rule <b>비가동 감지</b>가 자동으로 기록한 비가동입니다. 행을 눌러 원인과 조치 내용을 넣고 [확인]을 누르세요. 끝났는데 아직 입력하지 않은 건이 맨 위에 있습니다.</>}
        actions={<button type="button" className="ui-btn" onClick={() => load()}><IconRefresh size={15} />새로고침</button>}
      />
      <div className="det-card det-card-fix">
        <div className="det-row">
          <label className="det-f"><span>시작</span><input type="datetime-local" value={q.from} onChange={(e) => setQ({ ...q, from: e.target.value })} /></label>
          <label className="det-f"><span>끝</span><input type="datetime-local" value={q.to} onChange={(e) => setQ({ ...q, to: e.target.value })} /></label>
          <label className="det-f"><span>설비(PLC)</span><select value={q.plc} onChange={(e) => setQ({ ...q, plc: e.target.value })}>
            <option value="">전체</option>{(meta?.plcs ?? []).map((p) => <option key={p.plcCode} value={p.plcCode}>{p.plcName}</option>)}</select></label>
          <label className="det-f"><span>상태</span><select value={q.status} onChange={(e) => setQ({ ...q, status: e.target.value })}>
            <option value="">전체</option>{(meta?.statuses ?? []).map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}</select></label>
          <label className="det-check"><input type="checkbox" checked={q.unentered} onChange={(e) => setQ({ ...q, unentered: e.target.checked })} />미입력만 보기</label>
          <button type="button" className="ui-btn" onClick={() => load()}>조회</button>
          <span className="det-sub">기간은 시작 시각 기준 최대 {meta?.maxDays ?? 31}일(진행 중인 건은 늘 보임) · {data?.total ?? 0}건 · 미입력 {data?.unentered ?? 0}건</span>
          <HelpTip label="비가동 이력" text={'자동 감지: 모델이 만든 기록, 사람 확인 전\n확인됨: 원인·조치를 넣고 확인함 (이 건만 이후 모델 학습의 정답으로 쓸 수 있음)\n계획 정지: 점검·휴무 등 계획된 정지\n비가동 아님: 신호가 잘못 잡힌 건\n\n계획 정지 후보: 모델에 넣은 계획 정지 시간대에 시작한 건입니다. 최종 상태는 사람이 정합니다.'} />
        </div>
        <div className="det-scroll det-fill">
          <table className="det-table det-click-rows" style={{ tableLayout: 'fixed' }}>
            <thead><tr><th style={{ width: 150 }}>설비(PLC)</th><th style={{ width: 140 }}>시작</th><th style={{ width: 140 }}>종료</th><th style={{ width: 100 }}>지속 시간</th>
              <th>근거 신호</th><th style={{ width: 150 }}>상태</th><th style={{ width: 80 }}>입력</th><th style={{ width: 130 }}>원인 분류</th></tr></thead>
            <tbody>
              {data && !rows.length && <tr><td colSpan={8} className="det-empty">기간 안에 비가동 기록이 없습니다.</td></tr>}
              {rows.map((r) => (
                <tr key={r.dtId} className="det-click" onClick={() => setOpenId(r.dtId)}>
                  <td className="det-ell" title={r.plcName}>{r.plcName}</td>
                  <td className="c">{r.startedAt}</td><td className="c">{r.endedAt || '진행 중'}</td><td className="num">{mins(r.minutes)}</td>
                  <td className="det-ell" title={(r.signals || []).map(sigText).join(' · ')}>{(r.signals || []).map(sigText).join(' · ') || '-'}</td>
                  <td className="c">{r.statusName}{r.planCand && r.status === 'AUTO' ? ' · 계획 정지 후보' : ''}</td>
                  <td className="c"><b>{inputState(r)}</b></td>
                  <td className="det-ell" title={r.causeName || ''}>{r.causeName || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {openId && <DowntimeModal id={openId} meta={meta} onClose={() => setOpenId(null)} onSaved={() => load()} />}
    </Page>
  );
}

/** 비가동 한 건 — 근거 신호 보기 + 원인·조치·결과 입력 + 수정 이력 */
function DowntimeModal({ id, meta, onClose, onSaved }) {
  const toast = useToast();
  const [d, setD] = useState(null);
  const [f, setF] = useState({ causeCode: '', actionText: '', resultCode: '' });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);

  const load = useStableCallback(async () => {
    try {
      const r = await downtimeApi.detail(id);
      setD(r);
      setF({ causeCode: r.item.causeCode || '', actionText: r.item.actionText || '', resultCode: r.item.resultCode || '' });
    } catch (e) {
      toast.error(getErrorMessage(e));
      onClose();
    }
  });
  useEffect(() => { load(); }, [load]);

  const save = async (action) => {
    setBusy(true);
    setErrors({});
    try {
      const r = await downtimeApi.save({ dtId: id, action, ...f });
      toast.success(r?.changed === false ? '바뀐 내용이 없습니다.' : '저장했습니다.');
      onSaved();
      await load();
    } catch (e) {
      setErrors(e?.data?.fields || {});
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const it = d?.item;
  const causes = [...(meta?.causes ?? [])];
  if (it?.causeCode && !causes.some((c) => c.code === it.causeCode)) causes.push({ code: it.causeCode, name: it.causeName || it.causeCode });
  const auto = it?.status === 'AUTO';
  return (
    <Modal open title={it ? `비가동 — ${it.plcName} · ${it.startedAt}` : '비가동'} onClose={onClose} width={980} busy={busy}
      footer={it && <>
        {auto || it.status !== 'CONFIRMED'
          ? <button type="button" className="ui-btn ui-btn-primary" onClick={() => save('CONFIRM')} disabled={busy}>확인</button>
          : <button type="button" className="ui-btn ui-btn-primary" onClick={() => save('EDIT')} disabled={busy}>수정 저장</button>}
        {it.status !== 'PLANNED' && <button type="button" className="ui-btn" onClick={() => save('PLANNED')} disabled={busy}>계획 정지</button>}
        {it.status !== 'NOT_DT' && <button type="button" className="ui-btn" onClick={() => save('NOT_DT')} disabled={busy}>비가동 아님</button>}
        {!auto && it.status !== 'CONFIRMED' && <button type="button" className="ui-btn" onClick={() => save('EDIT')} disabled={busy}>내용만 저장</button>}
      </>}>
      {!it ? <div className="det-empty">불러오는 중…</div> : (
        <div className="det-form">
          <div className="det-kv">
            <span><b>설비</b>{it.plcName} ({it.plcCode})</span>
            <span><b>시작</b>{it.startedAt}</span>
            <span><b>종료</b>{it.endedAt || '진행 중'}</span>
            <span><b>지속 시간</b>{mins(it.minutes)}</span>
            <span><b>상태</b>{it.statusName}{it.planCand ? ' · 계획 정지 후보' : ''}</span>
            <span><b>모델</b>{it.modelName || '-'}</span>
            {it.inputBy && <span><b>입력자</b>{it.inputBy} · {it.confirmedAt || '-'}</span>}
          </div>
          <div className="det-sec">근거 신호 (시작 시각 값)</div>
          <table className="det-table">
            <thead><tr><th style={{ width: 100 }}>주소</th><th>이름</th><th style={{ width: 150 }}>비가동 조건</th><th style={{ width: 120 }}>시작 시각 값</th></tr></thead>
            <tbody>
              {!(it.signals || []).length && <tr><td colSpan={4} className="det-empty">근거 신호가 없습니다.</td></tr>}
              {(it.signals || []).map((s) => (
                <tr key={s.address}><td className="c">{s.address}</td><td>{s.label || '-'}</td><td className="c">{s.when === 'OFF' ? 'OFF일 때 비가동' : 'ON일 때 비가동'}</td>
                  <td className="c">{s.value == null ? '모름' : s.value ? 'ON' : 'OFF'}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="det-sec">원인과 조치</div>
          <div className="det-grid2" style={{ gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)' }}>
            <label className="det-f"><span>원인 분류 (확인할 때 필수)</span>
              <select value={f.causeCode} onChange={(e) => setF({ ...f, causeCode: e.target.value })}>
                <option value="">선택</option>{causes.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
              {fieldError(errors, 'causeCode')}</label>
            <div className="det-f"><span>조치 결과 (확인할 때 필수)</span>
              <div className="det-radio">
                {(meta?.results ?? [{ code: 'SOLVED', name: '해결' }, { code: 'UNSOLVED', name: '미해결' }]).map((x) => (
                  <label key={x.code}><input type="radio" name="dt-result" checked={f.resultCode === x.code} onChange={() => setF({ ...f, resultCode: x.code })} />{x.name}</label>
                ))}
              </div>
              {fieldError(errors, 'resultCode')}</div>
          </div>
          <label className="det-f"><span>조치 내용</span>
            <textarea rows={4} maxLength={2000} value={f.actionText} placeholder="예: 진공펌프 벨트 교체 후 재가동" onChange={(e) => setF({ ...f, actionText: e.target.value })} />
            {fieldError(errors, 'actionText')}</label>
          {fieldError(errors, 'action')}
          <div className="det-sub">원인 분류 목록은 공통코드 관리의 "비가동 원인 분류(DT_CAUSE)"에서 고칩니다. 종료 시각은 모델이 정하며 여기서 바꾸지 않습니다.</div>
          <div className="det-sec">수정 이력</div>
          <table className="det-table">
            <thead><tr><th style={{ width: 140 }}>일시</th><th style={{ width: 110 }}>입력자</th><th style={{ width: 100 }}>동작</th><th>바뀐 내용</th></tr></thead>
            <tbody>
              {!(d.history || []).length && <tr><td colSpan={4} className="det-empty">아직 입력한 이력이 없습니다.</td></tr>}
              {(d.history || []).map((h) => (
                <tr key={h.histId}><td className="c">{h.changedAt}</td><td className="c">{h.changedBy || '-'}</td><td className="c">{h.actionName}</td>
                  <td className="det-wrap">{(h.changes || []).map((c) => `${c.field}: ${c.before ?? '없음'} → ${c.after ?? '없음'}`).join(' · ') || '-'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}
