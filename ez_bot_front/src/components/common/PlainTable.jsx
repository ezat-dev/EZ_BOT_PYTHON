import { useLayoutEffect, useMemo, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import "./PlainTable.css"

/**
 * Tabulator 대신 쓰는 일반 <table> (2026-12-02 UI 지침 3번 — 폐쇄망 배포, 라이브러리 제거).
 *
 * 위젯 코드가 `new Tabulator(el, 설정)` 로 만들던 자리를 그대로 두고 import 만 바꾸면 되게
 * 같은 모양의 클래스를 낸다: new Tabulator(el, cfg) · .on(event, fn) · .destroy() · .setData/replaceData(d) · .getData()
 *
 * 지원하는 설정: data, columns, height, placeholder, pagination:"local" + paginationSize, rowFormatter(row),
 *   headerSort(전체 끄기), groupBy + groupHeader(value, count) / 이벤트: rowClick · rowDblClick · rowMouseEnter · tableBuilt
 * 컬럼: title, field, width, minWidth, widthGrow, hozAlign, headerSort, formatter(fn | "rownum"), formatterParams,
 *   tooltip, cellClick(e, cell), editor("number" | "input" — 칸 안 입력칸, 값은 행 데이터에 바로 들어간다)
 * formatter 가 문자열을 돌려주면 Tabulator 와 같이 HTML 로 넣고, 요소면 그대로 붙인다.
 * 그 밖의 설정(layout, locale, langs …)은 무시한다.
 */

const cmp = (a, b) => {
  if (a == null && b == null) return 0
  if (a == null || a === "") return 1
  if (b == null || b === "") return -1
  const na = Number(a), nb = Number(b)
  if (!Number.isNaN(na) && !Number.isNaN(nb) && String(a).trim() !== "" && String(b).trim() !== "") return na - nb
  return String(a).localeCompare(String(b), "ko", { numeric: true })
}

const rowShim = (data, getEl) => ({ getData: () => data, getElement: () => getEl() })
const cellShim = (data, col, getTd, getRowEl) => {
  const row = rowShim(data, getRowEl)
  return {
    getValue: () => (col.field ? data[col.field] : undefined),
    getData: () => data,
    getRow: () => row,
    getElement: () => getTd(),
    getField: () => col.field,
  }
}

function put(target, out) {
  target.textContent = ""
  if (out == null || out === false) return
  if (out instanceof Node) target.appendChild(out)
  else target.innerHTML = String(out)
}

function Cell({ col, data, rowNum, getRowEl }) {
  const tdRef = useRef(null)
  const cRef = useRef(null)
  const shim = () => cellShim(data, col, () => tdRef.current, getRowEl)
  const fn = typeof col.formatter === "function"
  useLayoutEffect(() => {
    if (!fn || !cRef.current) return
    put(cRef.current, col.formatter(shim(), col.formatterParams))
    if (col.tooltip === true) tdRef.current.title = cRef.current.textContent || ""
  })
  const v = col.field ? data[col.field] : undefined
  let body
  if (col.formatter === "rownum") body = rowNum
  else if (col.editor === "number" || col.editor === "input") {
    body = (
      <input
        className="ez-pt-input"
        type={col.editor === "number" ? "number" : "text"}
        defaultValue={v ?? ""}
        onClick={(e) => e.stopPropagation()}
        onChange={(e) => { data[col.field] = col.editor === "number" && e.target.value !== "" ? Number(e.target.value) : e.target.value }}
      />
    )
  } else if (fn) body = <span ref={cRef} />
  else body = v == null ? "" : String(v)
  return (
    <td
      ref={tdRef}
      style={{ textAlign: col.hozAlign || undefined }}
      title={col.tooltip === true && !fn ? String(v ?? "") : undefined}
      onClick={col.cellClick ? (e) => col.cellClick(e, shim()) : undefined}
    >
      {body}
    </td>
  )
}

function Row({ data, cols, rowNum, cfg, emit }) {
  const trRef = useRef(null)
  const getEl = () => trRef.current
  useLayoutEffect(() => {
    if (cfg.rowFormatter && trRef.current) {
      trRef.current.removeAttribute("style")
      cfg.rowFormatter(rowShim(data, getEl))
    }
  })
  return (
    <tr
      ref={trRef}
      onClick={(e) => emit("rowClick", e, rowShim(data, getEl))}
      onDoubleClick={(e) => emit("rowDblClick", e, rowShim(data, getEl))}
      onMouseEnter={(e) => emit("rowMouseEnter", e, rowShim(data, getEl))}
    >
      {cols.map((c, i) => <Cell key={i} col={c} data={data} rowNum={rowNum} getRowEl={getEl} />)}
    </tr>
  )
}

function Grid({ cfg, data, emit }) {
  const cols = useMemo(() => (cfg.columns || []).filter((c) => c && c.visible !== false), [cfg.columns])
  const [sort, setSort] = useState(null)
  const [page, setPage] = useState(1)
  const sortable = (c) => cfg.headerSort !== false && c.headerSort !== false && c.field

  const rows = useMemo(() => {
    const list = Array.isArray(data) ? data : []
    if (!sort) return list
    const s = [...list].sort((a, b) => cmp(a?.[sort.field], b?.[sort.field]))
    return sort.dir === "desc" ? s.reverse() : s
  }, [data, sort])

  // 행이 많으면(예: 대화 로그 945건) 저절로 100건씩 — 일반 표는 보이는 행을 전부 그리므로
  const autoPaged = !cfg.pagination && cfg.pagination !== false && !cfg.groupBy && rows.length > 300
  const paged = cfg.pagination === "local" || cfg.pagination === true || autoPaged
  const size = Number(cfg.paginationSize) || (autoPaged ? 100 : 10)
  const pages = paged ? Math.max(1, Math.ceil(rows.length / size)) : 1
  const cur = Math.min(page, pages)
  const shown = paged ? rows.slice((cur - 1) * size, cur * size) : rows

  // 묶음(groupBy) — 같은 값끼리 머리 행 아래에 모은다(첫 등장 순서)
  const body = []
  if (cfg.groupBy) {
    const groups = new Map()
    shown.forEach((d) => {
      const k = typeof cfg.groupBy === "function" ? cfg.groupBy(d) : d?.[cfg.groupBy]
      if (!groups.has(k)) groups.set(k, [])
      groups.get(k).push(d)
    })
    let n = 0
    groups.forEach((list, k) => {
      body.push(
        <tr key={`g-${k}`} className="ez-pt-group">
          <td colSpan={cols.length} ref={(td) => { if (td) put(td, cfg.groupHeader ? cfg.groupHeader(k, list.length) : `${k ?? ""} (${list.length})`) }} />
        </tr>,
      )
      list.forEach((d) => { n += 1; body.push(<Row key={`r-${k}-${n}`} data={d} cols={cols} rowNum={n} cfg={cfg} emit={emit} />) })
    })
  } else {
    shown.forEach((d, i) => body.push(
      <Row key={d?.id ?? `r${(cur - 1) * size + i}`} data={d} cols={cols} rowNum={(paged ? (cur - 1) * size : 0) + i + 1} cfg={cfg} emit={emit} />,
    ))
  }

  const fixedPx = cols.reduce((s, c) => s + (c.width ? Number(c.width) : 0), 0)
  const grow = cols.reduce((s, c) => s + (c.width ? 0 : Number(c.widthGrow) || 1), 0) || 1
  const colW = (c) => (c.width ? Number(c.width) : `calc((100% - ${fixedPx}px) * ${(Number(c.widthGrow) || 1) / grow})`)
  const minWidth = cols.reduce((s, c) => s + (Number(c.width) || Number(c.minWidth) || 60), 0)

  return (
    <div className="ez-pt">
      <div className="ez-pt-scroll" style={{ maxHeight: cfg.height || undefined }}>
        <table style={{ minWidth }}>
          <colgroup>{cols.map((c, i) => <col key={i} style={{ width: colW(c) }} />)}</colgroup>
          <thead>
            <tr>
              {cols.map((c, i) => {
                const dir = sort && c.field && sort.field === c.field ? sort.dir : null
                return (
                  <th key={i} className={sortable(c) ? "is-sortable" : ""}
                      onClick={() => sortable(c) && setSort((s) => (s?.field !== c.field ? { field: c.field, dir: "asc" }
                        : s.dir === "asc" ? { field: c.field, dir: "desc" } : null))}>
                    {/<[a-z]/i.test(String(c.title ?? "")) ? <span dangerouslySetInnerHTML={{ __html: c.title }} /> : c.title}
                    {sortable(c) && <span className={`ez-pt-sort${dir ? " is-on" : ""}`}>{dir === "desc" ? "▼" : "▲"}</span>}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {body.length ? body : <tr><td className="ez-pt-empty" colSpan={cols.length}>{cfg.placeholder || "데이터가 없습니다"}</td></tr>}
          </tbody>
        </table>
      </div>
      {paged && rows.length > size && (
        <div className="ez-pt-pager">
          <span className="ez-pt-info">{rows.length}건</span>
          <button type="button" onClick={() => setPage(1)} disabled={cur <= 1}>처음</button>
          <button type="button" onClick={() => setPage(cur - 1)} disabled={cur <= 1}>이전</button>
          <span className="ez-pt-no">{cur} / {pages}</span>
          <button type="button" onClick={() => setPage(cur + 1)} disabled={cur >= pages}>다음</button>
          <button type="button" onClick={() => setPage(pages)} disabled={cur >= pages}>마지막</button>
        </div>
      )}
    </div>
  )
}

export default class PlainTable {
  constructor(el, cfg = {}) {
    this.cfg = cfg
    this.data = cfg.data || []
    this.handlers = {}
    this.root = createRoot(el)
    this.alive = true
    this._render()
    setTimeout(() => this._emit("tableBuilt"), 0)
  }

  _emit(ev, ...args) {
    (this.handlers[ev] || []).forEach((fn) => fn(...args))
  }

  _render() {
    if (!this.alive) return
    this.root.render(<Grid cfg={this.cfg} data={this.data} emit={(ev, ...a) => this._emit(ev, ...a)} />)
  }

  on(ev, fn) {
    (this.handlers[ev] = this.handlers[ev] || []).push(fn)
  }

  setData(d) {
    this.data = Array.isArray(d) ? d : []
    this._render()
    return Promise.resolve()
  }

  replaceData(d) {
    return this.setData(d)
  }

  getData() {
    return this.data
  }

  destroy() {
    this.alive = false
    const root = this.root
    setTimeout(() => root.unmount(), 0)   // 렌더 도중 언마운트 경고를 피한다
  }
}
