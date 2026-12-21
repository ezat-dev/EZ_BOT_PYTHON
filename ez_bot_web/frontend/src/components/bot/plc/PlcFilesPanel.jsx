import { useCallback, useEffect, useRef, useState } from 'react';
import { IconRefresh, IconUpload } from '@tabler/icons-react';
import plcFilesApi, { plcFilesError } from '../../../api/bot/plcFilesApi';
import { useBotAuth } from '../../../context/BotAuthContext';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';
import Modal from '../../common/Modal';

/**
 * PLC/도면 관리 › 래더·도면 파일 (2026-12-14). 목록·올리기·빼기는 수집기 보관소에 바로 한다.
 * '챗봇 반영' 칸은 이지봇이 그 파일을 래더/검색 자료로 넣었는지(bot_adm_plc_file_sync).
 */
const KIND_OPTS = [
  ['PROGRAM', '래더 (GX Works2 .gxw)', '.gxw', true],
  ['IO_PDF', 'I/O·판넬 도면 (PDF)', '.pdf', true],
  ['IO_CAD', 'I/O·판넬 도면 (CAD 원본)', '.dwg,.dxf,.dwf,.zip', true],
  ['IO_TABLE', 'I/O 표 (CSV)', '.csv', false],
];
const ORDER = { PROGRAM: 0, IO_PDF: 1, IO_CAD: 2, IO_TABLE: 3 };

function fmtSize(b) {
  if (b == null) return '';
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(0)} KB`;
  return `${(b / 1024 / 1024).toFixed(1)} MB`;
}

function fmtTime(ms) {
  return ms ? new Date(ms).toLocaleString('ko-KR', { hour12: false }) : '';
}

function syncText(f) {
  if (!f.active) return { text: '이전 판', err: false };
  const s = f.sync;
  if (!s) return { text: '반영 대기 (1분 안에 반영)', err: false };
  if (!s.same) return { text: '새 판 반영 대기', err: false };
  return { text: s.message || (s.status === 'OK' ? '반영됨' : '실패'), err: s.status !== 'OK' };
}

export default function PlcFilesPanel({ plc }) {
  const toast = useToast();
  const confirm = useConfirm();
  const { me } = useBotAuth() || {};
  const userId = me?.loginId;
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [all, setAll] = useState(false);
  const [kind, setKind] = useState('PROGRAM');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState(null);
  const fileRef = useRef(null);

  const load = useCallback(() => {
    setError('');
    plcFilesApi.list(plc.id, all)
      .then(setData)
      .catch((e) => { setData(null); setError(plcFilesError(e)); });
  }, [plc.id, all]);
  useEffect(() => { load(); }, [load]);

  const opt = KIND_OPTS.find(([k]) => k === kind);

  const upload = async () => {
    const files = [...(fileRef.current?.files || [])];
    if (!files.length) { toast.error('파일을 고르세요.'); return; }
    if (kind === 'PROGRAM' && !(await confirm(`${plc.plc_name}의 래더를 '${files.map((f) => f.name).join(', ')}'(으)로 바꿉니다.\n새 프로젝트에 없는 프로그램(분류)은 지워지고, 코멘트는 새 프로젝트 것으로 바뀝니다.`))) return;
    setBusy(true);
    try {
      const r = await plcFilesApi.upload({ plcId: plc.id, kind, files, note, userId });
      const errs = r.sync?.errors || [];
      const parts = [`${r.uploaded.length}개를 올렸습니다`];
      if (r.rows != null) parts.push(`I/O ${r.rows}줄`);
      if (r.sync?.program?.message) parts.push(r.sync.program.message);
      if (errs.length) toast.error(`${parts.join(' · ')} — 챗봇 반영 실패: ${errs.join(' / ')}`);
      else toast.success(parts.join(' · '));
      if (r.problems?.length) toast.error(`I/O 표 확인 ${r.problems.length}건: ${r.problems.slice(0, 3).join(' / ')}`);
      if (fileRef.current) fileRef.current.value = '';
      setNote('');
      load();
    } catch (e) {
      toast.error(plcFilesError(e));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (f) => {
    const what = f.kind === 'PROGRAM' ? '래더 파일은 목록에서만 빠지고, 챗봇의 래더는 그대로 남습니다.' : '챗봇도 이 파일을 더 이상 쓰지 않습니다.';
    if (!(await confirm(`'${f.name}'을(를) 목록에서 삭제할까요?\n파일은 수집기에 이력으로 남습니다. ${what}`))) return;
    setBusy(true);
    try {
      await plcFilesApi.remove(plc.id, f.id, userId);
      toast.success('삭제했습니다.');
      load();
    } catch (e) {
      toast.error(plcFilesError(e));
    } finally {
      setBusy(false);
    }
  };

  const resync = async () => {
    setBusy(true);
    try {
      const r = await plcFilesApi.sync(plc.id);
      if (r.errors?.length) toast.error(r.errors.join(' / '));
      else toast.success('수집기에서 재수신했습니다.');
      load();
    } catch (e) {
      toast.error(plcFilesError(e));
    } finally {
      setBusy(false);
    }
  };

  const files = [...(data?.files || [])].sort((a, b) => (ORDER[a.kind] - ORDER[b.kind]) || (b.active - a.active) || (b.uploadedAt - a.uploadedAt));

  return (
    <div className="pd-files">
      <div className="ui-main-h">
        {plc.plc_name} <span className="ui-row-sub ui-row-mono">{plc.plc_code}</span>
        {data?.equipId != null && <span className="pd-badge">수집기 PLC {data.equipId}</span>}
        <div className="ui-main-h-right">
          <label className="is-nowrap"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> 이전 판 보기</label>
          <button type="button" className="ui-btn ui-btn-sm" onClick={resync} disabled={busy} title="실패한 것까지 수집기에서 다시 받아 챗봇에 반영">
            <IconRefresh size={13} /> 수집기 재수신
          </button>
        </div>
      </div>
      <div className="pd-up">
        <label>종류
          <select value={kind} onChange={(e) => { setKind(e.target.value); if (fileRef.current) fileRef.current.value = ''; }}>
            {KIND_OPTS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </label>
        <label>파일
          <input ref={fileRef} type="file" accept={opt[2]} multiple={opt[3]} />
        </label>
        <label>메모 (선택)
          <input type="text" value={note} maxLength={200} placeholder="예: 2026-12 개정" onChange={(e) => setNote(e.target.value)} />
        </label>
        <button type="button" className="ui-btn ui-btn-primary" onClick={upload} disabled={busy || !!error}>
          <IconUpload size={14} /> {busy ? '처리 중…' : '올리기'}
        </button>
        <span className="pd-fill" />
      </div>
      <div className="pd-hint">
        {kind === 'PROGRAM' && <>GX Works2 프로젝트(.gxw)를 올리면 이 PLC의 래더와 코멘트를 <b>새 프로젝트로 바꿉니다</b>. 수집 태그 등록은 수집기 관리화면의 'PLC 프로그램으로 등록'에서 합니다.</>}
        {kind === 'IO_PDF' && <>CAD에서 <b>PDF로 내보낸 도면</b>이어야 챗봇이 글자를 읽습니다(스캔 PDF는 글자를 못 읽음). 같은 이름으로 다시 올리면 새 판이 됩니다.</>}
        {kind === 'IO_CAD' && <>CAD 원본은 내려받기용으로 보관합니다. 챗봇 답변에는 같은 도면의 PDF를 함께 업로드해주세요.</>}
        {kind === 'IO_TABLE' && <>머리글: <b>주소</b>,이름,단자,선번호,COM,전원,도면쪽,비고 (주소만 필수). 엑셀에서 CSV로 저장해 올리면 됩니다. 올리면 이 PLC의 I/O 표를 통째로 바꿉니다.</>}
      </div>
      {error && <div className="pd-msg is-err">{error}</div>}
      <div className="pd-table-wrap">
        <table className="pd-table">
          <thead>
            <tr><th>종류</th><th>파일</th><th>크기</th><th>업로드 시각</th><th>업로드한 사람</th><th>메모</th><th>챗봇 반영</th><th /></tr>
          </thead>
          <tbody>
            {files.map((f) => {
              const s = syncText(f);
              const isPdf = /\.pdf$/i.test(f.name);
              return (
                <tr key={f.id} className={f.active ? '' : 'is-old'}>
                  <td className="is-nowrap"><span className="pd-badge">{f.label || f.kind}</span></td>
                  <td>
                    {isPdf
                      ? <button type="button" className="pd-link" onClick={() => setView(f)}>{f.name}</button>
                      : <a className="pd-link" href={plcFilesApi.fileUrl(plc.id, f.id)}>{f.name}</a>}
                  </td>
                  <td className="is-num">{fmtSize(f.size)}</td>
                  <td className="is-nowrap">{fmtTime(f.uploadedAt)}</td>
                  <td className="is-nowrap">{f.uploadedBy}</td>
                  <td>{f.note}</td>
                  <td className={`pd-sync${s.err ? ' is-err' : ''}`}>{s.text}</td>
                  <td className="is-nowrap">
                    {isPdf && <a className="ui-btn ui-btn-sm" href={plcFilesApi.fileUrl(plc.id, f.id)}>다운</a>}{' '}
                    {f.active && <button type="button" className="ui-btn ui-btn-sm" onClick={() => remove(f)} disabled={busy}>삭제</button>}
                  </td>
                </tr>
              );
            })}
            {data && !files.length && <tr><td colSpan={8} className="is-c is-sub">업로드한 파일이 없습니다. 위에서 래더(.gxw)와 도면을 업로드하세요.</td></tr>}
          </tbody>
        </table>
      </div>
      <Modal open={!!view} title={view?.name} width={1100} onClose={() => setView(null)}>
        {view && <iframe className="pd-pdf" title={view.name} src={plcFilesApi.fileUrl(plc.id, view.id, true)} />}
      </Modal>
    </div>
  );
}

/** PLC/도면 관리 › I/O 표 — 수집기 보관소의 현재 I/O 표 */
export function PlcIoTable({ plc }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [q, setQ] = useState('');
  useEffect(() => {
    let alive = true;
    setError('');
    plcFilesApi.ioPoints(plc.id)
      .then((d) => alive && setData(d))
      .catch((e) => { if (alive) { setData(null); setError(plcFilesError(e)); } });
    return () => { alive = false; };
  }, [plc.id]);
  const t = q.trim().toLowerCase();
  const rows = (data?.points || []).filter((r) => !t || Object.values(r).some((v) => String(v ?? '').toLowerCase().includes(t)));
  return (
    <div className="pd-files">
      <div className="ui-main-h">
        {plc.plc_name} I/O 표
        {data?.file && <span className="ui-row-sub">{data.file.name} · {fmtTime(data.file.uploadedAt)}</span>}
        <div className="ui-main-h-right">
          <input type="search" placeholder="주소·이름·단자 검색" value={q} onChange={(e) => setQ(e.target.value)} className="pd-search" />
          <span className="ui-row-meta">{rows.length.toLocaleString()}줄</span>
        </div>
      </div>
      {error && <div className="pd-msg is-err">{error}</div>}
      {data && !data.file && <div className="pd-msg">I/O 표가 없습니다. [래더·도면 파일] 탭에서 'I/O 표 (CSV)'로 올리세요.</div>}
      <div className="pd-table-wrap">
        <table className="pd-table">
          <thead><tr><th>주소</th><th>이름</th><th>단자</th><th>선번호</th><th>COM</th><th>전원</th><th>도면쪽</th><th>비고</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={`${r.address}-${i}`}>
                <td className="is-mono">{r.address}</td><td>{r.name}</td><td>{r.terminal}</td><td>{r.wire}</td>
                <td>{r.common}</td><td>{r.power}</td><td>{r.page}</td><td>{r.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
