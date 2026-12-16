import { useEffect, useRef, useState } from 'react';
import { IconEye, IconRefresh, IconX } from '@tabler/icons-react';
import admSysApi from '../../../api/bot/admSysApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { formatDateTime } from '../../common/DataGrid';

/** 날짜 값(서버가 UTC ISO로 준다)은 현지 시각으로, 나머지는 문자열로 */
function cellText(v) {
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(v)) return formatDateTime(v);
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

/**
 * MES 테이블 데이터 미리보기 — 원본 #previewModal.
 * 배경을 막지 않고 화면 위쪽에 떠 있어서 매핑 작업을 하면서 참고할 수 있고, 머리줄을 끌어 옮길 수 있다.
 *
 * @param open, onClose
 * @param sources       [{ srcDb, srcLabel }]
 * @param tablesBySrc   { srcDb: [{ tableName, tableComment }] }
 * @param ensureTables  (srcDb) => Promise — 그 소스의 테이블 목록을 받아 둔다
 * @param initial       열 때 미리 고를 { srcDb, tableName } (없으면 빈 값). 열 때마다 새 객체로 넘긴다.
 */
export default function PreviewPanel({ open, onClose, sources, tablesBySrc, ensureTables, initial }) {
  const [srcDb, setSrcDb] = useState('');
  const [tableName, setTableName] = useState('');
  const [limit, setLimit] = useState('20');
  const [state, setState] = useState({ status: 'idle', message: '소스와 테이블을 선택 후 조회하세요.', rows: [] });
  const seqRef = useRef(0);

  // 드래그 위치(null이면 가운데 위쪽 기본 위치)
  const [pos, setPos] = useState(null);
  const boxRef = useRef(null);

  const refresh = async (s = srcDb, t = tableName, l = limit) => {
    if (!s || !t) {
      setState({ status: 'idle', message: '소스와 테이블을 선택해주세요.', rows: [] });
      return;
    }
    const seq = ++seqRef.current;
    setState({ status: 'loading', message: '로딩 중...', rows: [] });
    try {
      const rows = (await admSysApi.preview(s, t, l)) ?? [];
      if (seq !== seqRef.current) return;
      setState(rows.length
        ? { status: 'ok', message: '', rows }
        : { status: 'idle', message: '데이터가 없습니다.', rows: [] });
    } catch (e) {
      if (seq === seqRef.current) setState({ status: 'error', message: getErrorMessage(e), rows: [] });
    }
  };

  // 열릴 때 넘겨받은 소스/테이블을 미리 골라 조회한다(원본 openPreviewModal)
  useEffect(() => {
    if (!open || !initial) return;
    const { srcDb: s, tableName: t } = initial;
    if (!s) return;
    setSrcDb(s);
    setTableName('');
    ensureTables(s).then(() => {
      setTableName(t || '');
      refresh(s, t || '');
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initial]);

  const changeSrc = (s) => {
    setSrcDb(s);
    setTableName('');
    setState({ status: 'idle', message: '테이블을 선택해주세요.', rows: [] });
    if (s) ensureTables(s);
  };

  const onDragStart = (e) => {
    if (e.target.closest('button, select')) return;
    const rect = boxRef.current.getBoundingClientRect();
    const startX = e.clientX;
    const startY = e.clientY;
    const move = (ev) => setPos({
      left: Math.max(0, rect.left + (ev.clientX - startX)),
      top: Math.max(0, rect.top + (ev.clientY - startY)),
    });
    const up = () => {
      document.removeEventListener('mousemove', move);
      document.removeEventListener('mouseup', up);
      document.body.style.userSelect = '';
    };
    document.body.style.userSelect = 'none';
    document.addEventListener('mousemove', move);
    document.addEventListener('mouseup', up);
  };

  if (!open) return null;

  const tables = srcDb ? (tablesBySrc[srcDb] || []) : [];
  const cols = state.rows.length ? Object.keys(state.rows[0]) : [];

  return (
    <div
      ref={boxRef}
      className="smap-preview"
      style={pos ? { left: pos.left, top: pos.top, transform: 'none' } : undefined}
    >
      <div className="smap-preview-header" onMouseDown={onDragStart}>
        <div className="smap-preview-title">
          <IconEye size={16} />데이터 미리보기
          {srcDb && tableName && <span className="smap-preview-info">{srcDb}.{tableName}</span>}
        </div>
        <div className="smap-preview-ctrl">
          <label>건수</label>
          <select value={limit} onChange={(e) => { setLimit(e.target.value); refresh(srcDb, tableName, e.target.value); }}>
            <option value="10">10</option>
            <option value="20">20</option>
            <option value="50">50</option>
          </select>
          <button type="button" className="smap-preview-close" onClick={onClose} title="닫기"><IconX size={16} /></button>
        </div>
      </div>

      <div className="smap-preview-body">
        {cols.length > 0 ? (
          <table className="smap-preview-table">
            <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>
              {state.rows.map((row, i) => (
                // eslint-disable-next-line react/no-array-index-key
                <tr key={i}>
                  {cols.map((c) => {
                    const v = row[c];
                    if (v === null || v === undefined || v === '') return <td key={c} className="is-null">NULL</td>;
                    const s = cellText(v);
                    return <td key={c} title={s}>{s.length > 80 ? `${s.substring(0, 80)}…` : s}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className={`smap-preview-msg${state.status === 'error' ? ' is-error' : ''}`}>
            {state.status === 'error' ? `${state.message}` : state.message}
          </div>
        )}
      </div>

      <div className="smap-preview-footer">
        <div className="smap-preview-ctrl">
          <label>소스</label>
          <select value={srcDb} onChange={(e) => changeSrc(e.target.value)} style={{ width: 130 }}>
            <option value="">-- 소스 선택 --</option>
            {sources.map((s) => <option key={s.srcDb} value={s.srcDb}>{s.srcLabel}</option>)}
          </select>
          <label>테이블</label>
          <select
            value={tableName}
            onChange={(e) => { setTableName(e.target.value); refresh(srcDb, e.target.value); }}
            style={{ width: 220 }}
          >
            <option value="">-- 테이블 선택 --</option>
            {tables.map((t) => (
              <option key={t.tableName} value={t.tableName}>
                {t.tableName}{t.tableComment ? ` (${t.tableComment})` : ''}
              </option>
            ))}
          </select>
          <button type="button" className="ui-btn ui-btn-sm smap-btn-preview" onClick={() => refresh()}>
            <IconRefresh size={13} />새로고침
          </button>
        </div>
        <div>{state.rows.length > 0 && `최근 ${state.rows.length}건`}</div>
      </div>
    </div>
  );
}
