import { useEffect, useRef, useState } from 'react';
import { shortTitle } from './gridColumns';

/**
 * 보이는 컬럼 고르기 (2026-12-07) — 넓은 표(작업지시 21개, 제품 23개…)에서 덜 보는 컬럼을 숨겨
 * 가로 스크롤 없이 보게 한다. 표마다 브라우저에 기억한다(localStorage). DB 는 바꾸지 않는다.
 */
export default function ColumnPicker({ columns, hidden, onChange, customWidths = 0, onResetWidths }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);

  const shown = columns.filter((c) => !hidden.has(c.name)).length;
  const toggle = (name) => {
    const next = new Set(hidden);
    if (next.has(name)) next.delete(name); else next.add(name);
    if (next.size >= columns.length) return;          // 하나는 남긴다
    onChange(next);
  };
  const stamps = columns.filter((c) => /^(reg|upd)_dt$/.test(c.name)).map((c) => c.name);

  return (
    <div className="bd-colpick" ref={ref}>
      <button type="button" className="ui-btn ui-btn-sm" onClick={() => setOpen((v) => !v)} disabled={!columns.length}
              title="보이는 컬럼 고르기 (이 브라우저에 표마다 기억)">
        컬럼 {shown}/{columns.length}
      </button>
      {open && (
        <div className="bd-colpick-pop">
          <div className="bd-colpick-h">
            <span>보이는 컬럼</span>
            <button type="button" className="ui-btn ui-btn-sm" onClick={() => onChange(new Set())}>모두 보기</button>
            {stamps.length > 0 && (
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => onChange(new Set([...hidden, ...stamps]))}>
                등록·수정일시 숨김
              </button>
            )}
            {onResetWidths && (
              <button type="button" className="ui-btn ui-btn-sm" onClick={onResetWidths} disabled={!customWidths}
                      title="머리글 손잡이로 정한 폭을 지우고 자동 폭으로">
                너비 초기화{customWidths ? ` (${customWidths})` : ''}
              </button>
            )}
          </div>
          <div className="bd-colpick-tip">머리글 오른쪽 끝을 끌면 너비를 바꿀 수 있고, 두 번 누르면 내용에 맞춥니다.</div>
          <div className="bd-colpick-list">
            {columns.map((c) => (
              <label key={c.name} title={`${c.name} · ${c.columnType}${c.comment ? `\n${c.comment}` : ''}`}>
                <input type="checkbox" checked={!hidden.has(c.name)} onChange={() => toggle(c.name)} />
                <span className="bd-colpick-t">{shortTitle(c)}</span>
                <span className="bd-colpick-n">{c.name}</span>
              </label>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
