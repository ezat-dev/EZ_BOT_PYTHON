import { useEffect, useRef, useState } from 'react';
import { IconEye, IconX } from '@tabler/icons-react';
import sysSchemaApi from '../../../api/bot/sysSchemaApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { formatDateTime } from '../../common/DataGrid';
import './SchemaPreviewPanel.css';

/**
 * 데이터 미리보기 패널 — ez_bot sys_schema.jsp / sys_schema_column_comment.jsp의 #previewPanel.
 * 배경 없이 화면 위쪽에 떠 있고, 보라색 머리를 잡고 끌어 옮길 수 있다.
 * /bot/sys/schema/preview로 최신순(id DESC) N건(10/20/50)을 받아 표로 그린다.
 *
 * @param open        보이기 여부
 * @param tableName   조회할 테이블. 바뀌면(열려 있을 때) 다시 조회한다.
 * @param info        머리에 작게 붙는 글자(기본: tableName)
 * @param hint        아래 왼쪽 안내 문구
 * @param onHeaderClick (columnName) => void — 주면 열 제목이 눌리고 "✏️ 수정" 힌트가 붙는다
 * @param reloadKey   값이 바뀌면 다시 조회(설비 전환 등)
 */
export default function SchemaPreviewPanel({ open, tableName, info, hint, onHeaderClick, onClose, reloadKey }) {
  const [limit, setLimit] = useState('20');
  const [state, setState] = useState({ loading: false, error: null, rows: [] });
  const panelRef = useRef(null);
  const seqRef = useRef(0);

  useEffect(() => {
    if (!open || !tableName) return;
    const seq = ++seqRef.current;
    setState({ loading: true, error: null, rows: [] });
    sysSchemaApi.preview(tableName, limit)
      .then((data) => {
        if (seq === seqRef.current) setState({ loading: false, error: null, rows: Array.isArray(data) ? data : [] });
      })
      .catch((e) => {
        if (seq === seqRef.current) setState({ loading: false, error: getErrorMessage(e), rows: [] });
      });
  }, [open, tableName, limit, reloadKey]);

  // ── 머리를 잡고 끌어 옮기기(원본 initPreviewDrag) ──
  const onMouseDown = (e) => {
    if (e.target.closest('button, select, label')) return;
    const panel = panelRef.current;
    if (!panel) return;
    const rect = panel.getBoundingClientRect();
    const startX = e.clientX;
    const startY = e.clientY;
    panel.style.transform = 'none';
    panel.style.left = `${rect.left}px`;
    panel.style.top = `${rect.top}px`;
    document.body.style.userSelect = 'none';

    const move = (ev) => {
      panel.style.left = `${Math.max(0, rect.left + (ev.clientX - startX))}px`;
      panel.style.top = `${Math.max(0, rect.top + (ev.clientY - startY))}px`;
    };
    const up = () => {
      document.body.style.userSelect = '';
      document.removeEventListener('mousemove', move);
      document.removeEventListener('mouseup', up);
    };
    document.addEventListener('mousemove', move);
    document.addEventListener('mouseup', up);
  };

  if (!open) return null;

  const { loading, error, rows } = state;
  const cols = rows.length > 0 ? Object.keys(rows[0]) : [];

  let body;
  if (loading) body = <div className="schema-preview-msg">로딩 중...</div>;
  else if (error) body = <div className="schema-preview-msg is-error">{error}</div>;
  else if (rows.length === 0) body = <div className="schema-preview-msg">데이터가 없습니다.</div>;
  else {
    body = (
      <table className="schema-preview-table">
        <thead>
          <tr>
            {cols.map((c) => (
              onHeaderClick ? (
                <th key={c} className="is-clickable" title="클릭하면 이 컬럼을 수정할 수 있어요" onClick={() => onHeaderClick(c)}>
                  {c}
                  <span className="schema-preview-edit-hint">수정</span>
                </th>
              ) : <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            // eslint-disable-next-line react/no-array-index-key
            <tr key={i}>
              {cols.map((c) => {
                const v = row[c];
                if (v === null || v === undefined || v === '') return <td key={c} className="is-null">NULL</td>;
                const s = displayValue(v);
                return <td key={c} title={s}>{s.length > 80 ? `${s.substring(0, 80)}…` : s}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  return (
    <div className="schema-preview" ref={panelRef}>
      <div className="schema-preview-box">
        <div className="schema-preview-header" onMouseDown={onMouseDown}>
          <div className="schema-preview-title">
            <IconEye size={16} />
            데이터 미리보기
            <span className="schema-preview-info">{info ?? tableName}</span>
          </div>
          <div className="schema-preview-tools">
            <label htmlFor="schemaPreviewLimit">건수</label>
            <select id="schemaPreviewLimit" value={limit} onChange={(e) => setLimit(e.target.value)}>
              <option value="10">10</option>
              <option value="20">20</option>
              <option value="50">50</option>
            </select>
            <button type="button" onClick={onClose} title="닫기" aria-label="닫기"><IconX size={18} /></button>
          </div>
        </div>
        <div className="schema-preview-body">{body}</div>
        <div className="schema-preview-footer">
          <div className="schema-preview-hint">{hint}</div>
          <div>{!loading && !error && rows.length > 0 ? `최근 ${rows.length}건` : ''}</div>
        </div>
      </div>
    </div>
  );
}

// 서버가 DATETIME을 UTC ISO 문자열('…T…+00:00')로 주므로 현지 시각으로 바꿔 보여 준다
const ISO_WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})$/;

function displayValue(v) {
  if (typeof v === 'string' && ISO_WITH_ZONE.test(v)) return formatDateTime(v);
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}
