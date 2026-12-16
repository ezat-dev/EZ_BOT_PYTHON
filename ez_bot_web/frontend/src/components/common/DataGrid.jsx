import { forwardRef, memo, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState } from 'react';

/**
 * 관리화면 공용 표 — 일반 <table> (2026-12-02 UI 지침 3번: Tabulator 제거, 폐쇄망 배포).
 *
 * 화면들이 쓰던 Tabulator 컬럼 정의를 그대로 받는다(화면 코드를 고치지 않게). 지원하는 것:
 *   컬럼  title, field, width, minWidth, hozAlign, headerSort(기본 켬), formatter(fn | 'rownum'), formatterParams,
 *         tooltip(true | fn), headerTooltip, cssClass, frozen(왼쪽 고정), cellClick(e, cell),
 *         editor:'list' + editorParams + editable + cellEdited (목록에서 고르기), headerFilter:'input' + headerFilterPlaceholder
 *   옵션  pagination:'local' + paginationSize, rowFormatter(row), rowClick(e, row),
 *         dataTree + dataTreeStartExpanded + dataTreeElementColumn (행의 _children 을 들여쓰기 행으로)
 *   ref   getSelectedData(), deselectAll(), getTable() → { getRows(), getData('active'), getSelectedData(), deselectRow() }
 * formatter 가 문자열을 돌려주면 Tabulator 와 같이 HTML 로 넣고, 요소(HTMLElement)를 돌려주면 그대로 붙인다.
 * 행·셀에는 예전 클래스(tabulator-row / tabulator-cell)를 남겨 두어 화면별 CSS(선택 행 표시 등)가 그대로 맞는다.
 *
 * 모양(common.css .ui-grid): 테두리 1px, 머리글 회색 바탕 + 굵게, 셀 여백 6px 8px, 표 12px.
 */

const AUTO_PAGE_ROWS = 300;
const AUTO_PAGE_SIZE = 100;

const cmp = (a, b) => {
  if (a == null && b == null) return 0;
  if (a == null || a === '') return 1;
  if (b == null || b === '') return -1;
  const na = Number(a);
  const nb = Number(b);
  if (!Number.isNaN(na) && !Number.isNaN(nb) && String(a).trim() !== '' && String(b).trim() !== '') return na - nb;
  return String(a).localeCompare(String(b), 'ko', { numeric: true });
};

function makeRowShim(data, getEl) {
  return { getData: () => data, getElement: () => getEl() };
}

function makeCellShim(data, col, getTd, getRowEl) {
  const row = makeRowShim(data, getRowEl);
  return {
    getValue: () => (col.field ? data[col.field] : undefined),
    getData: () => data,
    getRow: () => row,
    getElement: () => getTd(),
    getField: () => col.field,
    getColumn: () => ({ getField: () => col.field, getDefinition: () => col }),
  };
}

function putContent(td, out) {
  td.textContent = '';
  if (out == null || out === false) return;
  if (out instanceof Node) td.appendChild(out);
  else td.innerHTML = String(out);   // Tabulator 와 같다 — 문자열 formatter 결과는 HTML
}

/** 셀 하나 — formatter 가 있으면 DOM 으로 직접 그린다 */
const Cell = memo(function Cell({ col, data, rowNum, getRowEl, depth, treeCol, hasKids, open, onToggle, style, onEdited }) {
  const tdRef = useRef(null);
  const contentRef = useRef(null);
  const shim = () => makeCellShim(data, col, () => tdRef.current, getRowEl);
  const editable = col.editor === 'list' && (typeof col.editable === 'function' ? col.editable(shim()) : col.editable !== false);

  useLayoutEffect(() => {
    const target = contentRef.current;
    if (!target || typeof col.formatter !== 'function' || editable) return;
    putContent(target, col.formatter(shim(), col.formatterParams));
    if (col.tooltip === true) tdRef.current.title = target.textContent || '';
    else if (typeof col.tooltip === 'function') tdRef.current.title = col.tooltip(null, shim()) ?? '';
  });

  const value = col.field ? data[col.field] : undefined;
  let body;
  if (col.formatter === 'rownum') body = rowNum;
  else if (editable) {
    const params = typeof col.editorParams === 'function' ? col.editorParams(shim()) : col.editorParams || {};
    const values = Array.isArray(params.values) ? params.values : Object.values(params.values || {});
    body = (
      <select
        className="ui-grid-editor"
        value={value ?? ''}
        onClick={(e) => e.stopPropagation()}
        onChange={(e) => { data[col.field] = e.target.value; onEdited(col, data); }}
      >
        <option value="">선택</option>
        {values.map((v) => <option key={v} value={v}>{v}</option>)}
      </select>
    );
  } else if (typeof col.formatter === 'function') body = null;
  else body = value == null ? '' : String(value);

  const title = col.tooltip === true && typeof col.formatter !== 'function' ? String(value ?? '') : undefined;
  return (
    <td
      ref={tdRef}
      className={`tabulator-cell${col.cssClass ? ` ${col.cssClass}` : ''}${col.frozen ? ' is-frozen' : ''}`}
      style={{ textAlign: col.hozAlign || undefined, ...style }}
      title={title}
      onClick={col.cellClick ? (e) => col.cellClick(e, shim()) : undefined}
    >
      {treeCol && (
        <span className="ui-grid-tree" style={{ paddingLeft: depth * 18 }}>
          {hasKids
            ? <button type="button" className="ui-grid-tree-btn" onClick={(e) => { e.stopPropagation(); onToggle(); }}>{open ? '-' : '+'}</button>
            : <span className="ui-grid-tree-sp" />}
        </span>
      )}
      {typeof col.formatter === 'function' && !editable ? <span ref={contentRef} className="ui-grid-cv" /> : body}
    </td>
  );
});

const Row = memo(function Row({ r, cols, rowNum, selected, selectable, onToggleSel, rowFormatter, rowClick, onDbl,
  regRow, frozenLeft, treeField, toggleOpen, onEdited, even }) {
  const trRef = useRef(null);
  const getEl = () => trRef.current;
  useLayoutEffect(() => {
    regRow(r.key, trRef.current, r.data);
    if (rowFormatter && trRef.current) rowFormatter(makeRowShim(r.data, getEl));
    return () => regRow(r.key, null);
  });
  return (
    <tr
      ref={trRef}
      className={`tabulator-row${even ? ' tabulator-row-even' : ''}${selected ? ' tabulator-selected' : ''}`}
      onClick={rowClick ? (e) => rowClick(e, makeRowShim(r.data, getEl)) : undefined}
      onDoubleClick={onDbl ? () => onDbl(r.data) : undefined}
    >
      {selectable && (
        <td className="tabulator-cell ui-grid-check is-frozen" style={{ left: 0 }} onClick={(e) => e.stopPropagation()}
            onDoubleClick={(e) => e.stopPropagation()}>
          <input type="checkbox" checked={selected} onChange={() => onToggleSel(r.key)} />
        </td>
      )}
      {cols.map((c, i) => (
        <Cell
          key={c.field ? `${c.field}-${i}` : i}
          col={c}
          data={r.data}
          rowNum={rowNum}
          getRowEl={getEl}
          depth={r.depth}
          treeCol={treeField && c.field === treeField}
          hasKids={r.hasKids}
          open={r.open}
          onToggle={() => toggleOpen(r.key)}
          onEdited={onEdited}
          style={c.frozen && frozenLeft[i] != null ? { left: frozenLeft[i] } : undefined}
        />
      ))}
    </tr>
  );
});

const DataGrid = forwardRef(function DataGrid(
  { columns, data, loading = false, selectable = false, index = 'id', placeholder = '데이터가 없습니다',
    options, onRowDblClick, height = '100%' },
  ref,
) {
  const opts = options || {};
  const cols = useMemo(() => (columns || []).filter((c) => c && c.visible !== false), [columns]);
  const [sort, setSort] = useState(null);            // { field, dir: 'asc' | 'desc' }
  const [filters, setFilters] = useState({});
  const [selected, setSelected] = useState(() => new Set());
  const [closed, setClosed] = useState(() => new Set());   // 트리에서 접은 행 key
  const [page, setPage] = useState(1);
  const rowEls = useRef(new Map());
  const [, bump] = useState(0);

  const treeField = opts.dataTree ? (opts.dataTreeElementColumn || cols[0]?.field) : null;
  const keyOf = (d, i, prefix = '') => {
    const v = d?.[index];
    return v != null && v !== '' ? `${prefix}${v}` : `${prefix}#${i}`;
  };

  // 정렬 · 머리글 검색 · 트리 펼침을 거친 화면 행
  const view = useMemo(() => {
    const list = Array.isArray(data) ? data : [];
    const active = Object.entries(filters).filter(([, v]) => String(v || '').trim());
    const match = (d) => active.every(([f, v]) => String(d?.[f] ?? '').toLowerCase().includes(String(v).trim().toLowerCase()));
    const sortList = (arr) => {
      if (!sort) return arr;
      const s = [...arr].sort((a, b) => cmp(a?.[sort.field], b?.[sort.field]));
      return sort.dir === 'desc' ? s.reverse() : s;
    };
    const out = [];
    const walk = (arr, depth, prefix) => {
      sortList(arr).forEach((d, i) => {
        const key = keyOf(d, i, prefix);
        const kids = opts.dataTree && Array.isArray(d?._children) ? d._children : null;
        // closed = 사용자가 처음 상태에서 바꾼 행 (처음 펼침이면 접은 행, 처음 접힘이면 편 행)
        const open = opts.dataTreeStartExpanded ? !closed.has(key) : closed.has(key);
        if (match(d) || (kids && active.length)) out.push({ key, data: d, depth, hasKids: Boolean(kids?.length), open });
        if (kids && (open || active.length)) walk(kids, depth + 1, `${key}/`);
      });
    };
    walk(list, 0, '');
    return active.length && opts.dataTree ? out.filter((r) => match(r.data)) : out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, sort, filters, closed, opts.dataTree, opts.dataTreeStartExpanded, index]);

  // 행이 많으면(예: 거래처 3,890건) 저절로 100건씩 나눈다 — 일반 표는 보이는 행을 전부 그리므로
  const autoPaged = !opts.pagination && opts.pagination !== false && !opts.dataTree && view.length > AUTO_PAGE_ROWS;
  const paged = opts.pagination === 'local' || opts.pagination === true || autoPaged;
  const size = Number(opts.paginationSize) || (autoPaged ? AUTO_PAGE_SIZE : 20);
  const pages = paged ? Math.max(1, Math.ceil(view.length / size)) : 1;
  const cur = Math.min(page, pages);
  const shown = paged ? view.slice((cur - 1) * size, cur * size) : view;

  // 데이터가 바뀌면 없는 행의 선택을 지운다
  useLayoutEffect(() => {
    setSelected((prev) => {
      if (!prev.size) return prev;
      const keys = new Set(view.map((r) => r.key));
      const next = new Set([...prev].filter((k) => keys.has(k)));
      return next.size === prev.size ? prev : next;
    });
  }, [view]);

  const regRow = useRef((key, el, d) => {
    if (el) rowEls.current.set(key, { el, data: d });
    else rowEls.current.delete(key);
  }).current;

  const selectedData = () => view.filter((r) => selected.has(r.key)).map((r) => r.data);
  const tableShim = {
    getRows: () => [...rowEls.current.values()].map(({ el, data: d }) => makeRowShim(d, () => el)),
    getData: () => view.map((r) => r.data),
    getSelectedData: selectedData,
    deselectRow: () => setSelected(new Set()),
    redraw: () => bump((n) => n + 1),
  };
  useImperativeHandle(ref, () => ({
    getSelectedData: selectedData,
    deselectAll: () => setSelected(new Set()),
    getTable: () => tableShim,
  }));

  const toggleSel = (key) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });
  const allOn = view.length > 0 && view.every((r) => selected.has(r.key));
  const toggleAll = () => setSelected(allOn ? new Set() : new Set(view.map((r) => r.key)));
  const toggleOpen = (key) => setClosed((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });
  const onEdited = (col, d) => {
    col.cellEdited?.(makeCellShim(d, col, () => null, () => null));
    bump((n) => n + 1);
  };
  const clickSort = (c) => {
    if (c.headerSort === false || !c.field) return;
    setSort((s) => (s?.field !== c.field ? { field: c.field, dir: 'asc' } : s.dir === 'asc' ? { field: c.field, dir: 'desc' } : null));
  };

  // 왼쪽 고정 열 위치 — 폭이 정해진 열만 정확하다
  const frozenLeft = useMemo(() => {
    let left = selectable ? 36 : 0;
    return cols.map((c) => {
      if (!c.frozen) return null;
      const here = left;
      left += Number(c.width) || Number(c.minWidth) || 100;
      return here;
    });
  }, [cols, selectable]);
  const minWidth = (selectable ? 36 : 0) + cols.reduce((s, c) => s + (Number(c.width) || Number(c.minWidth) || 90), 0);
  const hasFilter = cols.some((c) => c.headerFilter);

  // 폭 — width 는 그대로(px), 나머지 칸은 남은 폭을 widthGrow(기본 1) 비율로 나눈다 (Tabulator fitColumns 와 같은 뜻)
  const fixedPx = (selectable ? 36 : 0) + cols.reduce((sum, c) => sum + (c.width ? Number(c.width) : 0), 0);
  const growSum = cols.reduce((sum, c) => sum + (c.width ? 0 : Number(c.widthGrow) || 1), 0) || 1;
  const colWidth = (c) => (c.width ? Number(c.width)
    : `calc((100% - ${fixedPx}px) * ${(Number(c.widthGrow) || 1) / growSum})`);

  return (
    <div className="ui-grid">
      <div className="ui-grid-scroll" style={height && height !== '100%' ? { height, flex: 'none' } : undefined}>
        <table className="ui-grid-table" style={{ minWidth }}>
          <colgroup>
            {selectable && <col style={{ width: 36 }} />}
            {cols.map((c, i) => <col key={i} style={{ width: colWidth(c) }} />)}
          </colgroup>
          <thead>
            <tr>
              {selectable && (
                <th className="ui-grid-check is-frozen" style={{ left: 0 }}>
                  <input type="checkbox" checked={allOn} onChange={toggleAll} title="전체 선택" />
                </th>
              )}
              {cols.map((c, i) => {
                const sortable = c.headerSort !== false && c.field;
                const dir = sort && c.field && sort.field === c.field ? sort.dir : null;
                const ht = c.headerTooltip === true ? c.title : c.headerTooltip;
                return (
                  <th
                    key={i}
                    className={`${sortable ? 'is-sortable' : ''}${c.frozen ? ' is-frozen' : ''}`}
                    style={c.frozen && frozenLeft[i] != null ? { left: frozenLeft[i] } : undefined}
                    title={ht || undefined}
                    onClick={() => clickSort(c)}
                  >
                    {c.title}
                    {sortable && <span className={`ui-grid-sort${dir ? ' is-on' : ''}`}>{dir === 'desc' ? '▼' : '▲'}</span>}
                  </th>
                );
              })}
            </tr>
            {hasFilter && (
              <tr className="ui-grid-filter-row">
                {selectable && <th className="is-frozen" style={{ left: 0 }} />}
                {cols.map((c, i) => (
                  <th key={i} className={c.frozen ? 'is-frozen' : ''} style={c.frozen && frozenLeft[i] != null ? { left: frozenLeft[i] } : undefined}>
                    {c.headerFilter && (
                      <input
                        type="text"
                        value={filters[c.field] || ''}
                        placeholder={c.headerFilterPlaceholder || ''}
                        onChange={(e) => { setFilters((f) => ({ ...f, [c.field]: e.target.value })); setPage(1); }}
                      />
                    )}
                  </th>
                ))}
              </tr>
            )}
          </thead>
          <tbody>
            {shown.length === 0 && (
              <tr><td className="ui-grid-empty" colSpan={cols.length + (selectable ? 1 : 0)}>{loading ? '' : placeholder}</td></tr>
            )}
            {shown.map((r, i) => (
              <Row
                key={r.key}
                r={r}
                cols={cols}
                rowNum={(paged ? (cur - 1) * size : 0) + i + 1}
                even={i % 2 === 1}
                selected={selected.has(r.key)}
                selectable={selectable}
                onToggleSel={toggleSel}
                rowFormatter={opts.rowFormatter}
                rowClick={opts.rowClick}
                onDbl={onRowDblClick}
                regRow={regRow}
                frozenLeft={frozenLeft}
                treeField={treeField}
                toggleOpen={toggleOpen}
                onEdited={onEdited}
              />
            ))}
          </tbody>
        </table>
      </div>
      {paged && view.length > 0 && (
        <div className="ui-grid-pager">
          <span className="ui-grid-pager-info">{view.length.toLocaleString()}건</span>
          <button type="button" onClick={() => setPage(1)} disabled={cur <= 1}>처음</button>
          <button type="button" onClick={() => setPage(cur - 1)} disabled={cur <= 1}>이전</button>
          <span className="ui-grid-pager-no">{cur} / {pages}</span>
          <button type="button" onClick={() => setPage(cur + 1)} disabled={cur >= pages}>다음</button>
          <button type="button" onClick={() => setPage(pages)} disabled={cur >= pages}>끝</button>
        </div>
      )}
      {loading && <div className="ui-grid-loading"><span className="ui-spinner" />불러오는 중…</div>}
    </div>
  );
});

export default DataGrid;

/* ===========================================================================
   자주 쓰는 셀 모양. 컬럼 정의에서 formatter: gridFormatters.useYn 처럼 쓴다.
   =========================================================================== */

export function formatDateTime(v) {
  if (v == null || v === '') return '-';
  const s = String(v);
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(s);
  if (typeof v === 'number' || hasZone) {
    const d = new Date(v);
    if (Number.isNaN(d.getTime())) return s;
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} `
      + `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  return s.replace('T', ' ').slice(0, 19);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

export const gridFormatters = {
  /** 'Y' → 초록 "활성", 그 외 → 회색 "비활성" (라벨은 바꿀 수 있다) */
  useYn: (cell, params) => {
    const on = cell.getValue() === 'Y';
    const labels = params?.labels ?? ['활성', '비활성'];
    return el('span', `ui-badge ${on ? 'ui-badge-on' : 'ui-badge-off'}`, on ? labels[0] : labels[1]);
  },

  /**
   * 날짜·시각 → 'YYYY-MM-DD HH:mm:ss'(브라우저 현지 시각). 값이 없으면 '-'.
   * 서버가 UTC(…+00:00)로 내려 주는 값은 현지 시각으로 바꾸고, 시간대가 없는 값은 그대로 둔다.
   */
  dateTime: (cell) => el('span', null, formatDateTime(cell.getValue())),

  /** 굵게(코드 값 등) */
  bold: (cell) => el('strong', null, cell.getValue() ?? ''),

  /**
   * 셀 안 버튼들:
   *   formatter: gridFormatters.actions((row) => [
   *     { label: '수정', variant: 'blue', onClick: () => openEdit(row) },
   *   ])
   * 버튼을 눌러도 행 클릭(선택·더블클릭)으로 번지지 않는다.
   */
  actions: (build) => (cell) => {
    const row = cell.getRow().getData();
    const wrap = el('div', 'ui-grid-actions');
    build(row).filter(Boolean).forEach((a) => {
      const btn = el('button', `ui-btn ui-btn-sm ui-btn-outline-${a.variant ?? 'blue'}`, a.label);
      btn.type = 'button';
      btn.disabled = Boolean(a.disabled);
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        a.onClick?.(row);
      });
      btn.addEventListener('dblclick', (e) => e.stopPropagation());
      wrap.appendChild(btn);
    });
    return wrap;
  },
};
