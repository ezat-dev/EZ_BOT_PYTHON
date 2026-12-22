import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  IconChevronLeft, IconChevronRight, IconCopy, IconDeviceFloppy, IconPlus, IconRefresh, IconSearch, IconTrash,
} from '@tabler/icons-react';
import sysBaseDataApi from '../../api/bot/sysBaseDataApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page } from '../../components/common/PageLayout';
import DataGrid from '../../components/common/DataGrid';
import Modal from '../../components/common/Modal';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import ColumnManagerModal from '../../components/bot/baseData/ColumnManagerModal';
import HardnessEntryModal from '../../components/bot/baseData/HardnessEntryModal';
import ColumnPicker from '../../components/bot/baseData/ColumnPicker';
import {
  MIN_COL_W, NUM_TYPES, buildColumns, fitWidth, isDateTime, isLong, isYn, shortTitle,
} from '../../components/bot/baseData/gridColumns';
import './SysBaseDataPage.css';

/**
 * 시스템관리 › 기준데이터관리 (2026-12-03, 2026-12-07 표 보기·경도 입력 보완)
 *
 *   101 서버의 예시 MES 스키마 3개(배치로 ez_bot_batch / 메시벨트로 ez_bot_mesh / 연속로 ez_bot_cm) 표를
 *   직접 조회·추가·수정·삭제한다. 챗봇(ez_bot_mes)에는 동기화 때 반영된다.
 *
 *   왼쪽 : 스키마 고르기 + 표 목록(220px, 접을 수 있음)
 *   오른쪽: 한 줄 도구 띠(찾기·맞춤·컬럼 관리·경도 입력·추가·선택 삭제) + 표(서버 쪽수 나눔·정렬)
 *          컬럼 폭은 값 길이로 정하고 [컬럼 맞춤]이면 날짜·소수를 줄여 표 폭에 맞춘다(gridColumns.js).
 *   [경도 입력]: 표와 상관없이 LOT 을 골라 경도 검사 표(mesh_prc_hardness 등)에 한 줄 넣는다(HardnessEntryModal).
 *   표 이름(2026-12-22): 메시벨트로 mesh_ · 배치로 batch_ · 공통연속로 comm_ + mst/prc/adm 대분류. 백업 표(_bak_)는 목록에서 숨김.
 *
 *   이름 검사·SQL 은 Python app/core/base_data.py 가 한다(값은 항상 바인드 변수).
 */

const SCHEMA_OPTIONS = [
  { schema: 'ez_bot_batch', label: '배치로' },
  { schema: 'ez_bot_mesh', label: '메시벨트로' },
  { schema: 'ez_bot_cm', label: '연속로' },
];
const PAGE_SIZES = [50, 100, 200, 500];
const LS_SIDE = 'bd.sideOpen';
const LS_FIT = 'bd.fit';
const lsHideKey = (schema, table) => `bd.hide.${schema}.${table}`;
const lsWidthKey = (schema, table) => `bd_colw:${schema}:${table}`;

const enumValues = (c) => {
  if (c.dataType !== 'enum') return null;
  const m = String(c.columnType || '').match(/^enum\((.*)\)$/i);
  return m ? [...m[1].matchAll(/'((?:[^']|'')*)'/g)].map((x) => x[1].replace(/''/g, "'")) : null;
};
const isRequired = (c) => !c.nullable && !c.hasDefault && !c.autoInc && !c.generated;
/** 등록·수정 시각처럼 서버가 채우는 컬럼 — 복사해 추가할 때 비운다 */
const isStamp = (c) => /current_timestamp|now\(\)/i.test(String(c.default ?? '')) || /^(upd|mod|update)_?(dt|date|at|time)$/i.test(c.name);

const pad = (n) => String(n).padStart(2, '0');
const nowInput = (withSec) => {
  const d = new Date();
  const s = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return withSec ? `${s}:${pad(d.getSeconds())}` : s;
};

/** DB 값(문자열) → 입력칸 값 */
function toInput(c, v) {
  if (v == null) return '';
  const s = String(v);
  if (isDateTime(c)) return s.replace(' ', 'T').slice(0, 19);
  if (c.dataType === 'date') return s.slice(0, 10);
  return s;
}

const rowKey = (row, pk) => (pk.length ? JSON.stringify(pk.map((k) => row[k])) : null);
const readLs = (k, d) => {
  try {
    const v = localStorage.getItem(k);
    return v == null ? d : v === '1';
  } catch { return d; }
};
const writeLs = (k, v) => { try { localStorage.setItem(k, v ? '1' : '0'); } catch { /* 무시 */ } };

function FieldInput({ c, value, onChange, disabled }) {
  const common = { value, disabled, onChange: (e) => onChange(e.target.value) };
  if (isYn(c)) {
    return (
      <select {...common}>
        {(c.nullable || value === '') && <option value="">선택</option>}
        <option value="Y">Y</option>
        <option value="N">N</option>
      </select>
    );
  }
  const ev = enumValues(c);
  if (ev) {
    return (
      <select {...common}>
        <option value="">선택</option>
        {ev.map((v) => <option key={v} value={v}>{v}</option>)}
      </select>
    );
  }
  if (isLong(c)) return <textarea rows={2} maxLength={c.maxLen || undefined} {...common} />;
  if (NUM_TYPES.has(c.dataType)) return <input type="number" step="any" {...common} />;
  if (c.dataType === 'date') return <input type="date" {...common} />;
  if (isDateTime(c)) return <input type="datetime-local" step="1" {...common} />;
  return <input type="text" maxLength={c.maxLen || undefined} {...common} />;
}

export default function SysBaseDataPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const [colMgr, setColMgr] = useState(false);   // 컬럼 관리 창 (2026-12-03)
  const [hardOpen, setHardOpen] = useState(false);
  const [sideOpen, setSideOpen] = useState(() => readLs(LS_SIDE, true));
  const [fit, setFit] = useState(() => readLs(LS_FIT, true));
  const gridRef = useRef(null);
  const [params, setParams] = useSearchParams();
  // 스키마 목록은 서버가 준다 — 설비가 정해진 사용자는 자기 설비 스키마만 받는다(2026-12-07). 받기 전엔 비어 있다
  const [schemaOptions, setSchemaOptions] = useState(null);
  useEffect(() => {
    sysBaseDataApi.schemas()
      .then((d) => setSchemaOptions(Array.isArray(d?.schemas) ? d.schemas : SCHEMA_OPTIONS))
      .catch(() => setSchemaOptions([]));
  }, []);
  const opts = schemaOptions ?? [];
  const schema = opts.some((s) => s.schema === params.get('schema')) ? params.get('schema') : (opts[0]?.schema ?? '');
  const selTable = params.get('table') || '';

  const toggleSide = () => setSideOpen((v) => { writeLs(LS_SIDE, !v); return !v; });
  const toggleFit = () => setFit((v) => { writeLs(LS_FIT, !v); return !v; });

  // ===== 왼쪽: 표 목록 =====
  const [tables, setTables] = useState(null);
  const loadTables = useCallback(async () => {
    if (!schema) return;
    try {
      const d = await sysBaseDataApi.tables(schema);
      setTables(d?.tables ?? []);
    } catch (e) {
      setTables([]);
      toast.error(getErrorMessage(e));
    }
  }, [schema, toast]);
  useEffect(() => { setTables(null); loadTables(); }, [loadTables]);

  const pickSchema = (s) => setParams(selTable ? { schema: s, table: selTable } : { schema: s });
  const pickTable = (t) => setParams({ schema, table: t });
  const tableMeta = (tables ?? []).find((t) => t.name === selTable) ?? null;

  // ===== 오른쪽: 컬럼 정보 + 행 =====
  const [info, setInfo] = useState(null);
  const [data, setData] = useState({ rows: [], total: 0 });
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(50);
  const [searchText, setSearchText] = useState('');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState({ field: '', dir: 'ASC' });

  useEffect(() => {
    setInfo(null);
    setData({ rows: [], total: 0 });
    setPage(1);
    setSearchText('');
    setQuery('');
    setSort({ field: '', dir: 'ASC' });
    if (!selTable || !schema) return;
    sysBaseDataApi.columns(schema, selTable).then(setInfo, (e) => toast.error(getErrorMessage(e)));
  }, [schema, selTable, toast]);

  const pk = useMemo(() => info?.pk ?? [], [info]);

  // 숨긴 컬럼 — 표마다 브라우저에 기억 (DB 는 그대로)
  const [hidden, setHidden] = useState(() => new Set());
  useEffect(() => {
    try {
      const v = JSON.parse(localStorage.getItem(lsHideKey(schema, selTable)) || '[]');
      setHidden(new Set(Array.isArray(v) ? v : []));
    } catch { setHidden(new Set()); }
  }, [schema, selTable]);
  const changeHidden = (next) => {
    setHidden(next);
    try { localStorage.setItem(lsHideKey(schema, selTable), JSON.stringify([...next])); } catch { /* 무시 */ }
  };

  // 사용자가 끌어서 정한 컬럼 폭 — 표마다 브라우저에 기억 (2026-12-07). 없으면 자동 폭(컬럼 맞춤 규칙)
  const [colW, setColW] = useState({});
  useEffect(() => {
    try {
      const v = JSON.parse(localStorage.getItem(lsWidthKey(schema, selTable)) || '{}');
      setColW(v && typeof v === 'object' && !Array.isArray(v) ? v : {});
    } catch { setColW({}); }
  }, [schema, selTable]);
  const saveColW = useCallback((next) => {
    setColW(next);
    try {
      if (Object.keys(next).length) localStorage.setItem(lsWidthKey(schema, selTable), JSON.stringify(next));
      else localStorage.removeItem(lsWidthKey(schema, selTable));
    } catch { /* 무시 */ }
  }, [schema, selTable]);
  const colWRef = useRef(colW);
  colWRef.current = colW;

  /** 머리글 오른쪽 손잡이 끌기 — 끄는 동안은 <col> 폭만 바로 바꾸고(행을 다시 그리지 않음), 놓을 때 저장 */
  const startResize = useCallback((name, e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const th = e.currentTarget.closest('th');
    const table = th?.closest('table');
    const col = table?.querySelector('colgroup')?.children[th.cellIndex];
    if (!col) return;
    const startX = e.clientX;
    const startW = th.getBoundingClientRect().width;
    const startMin = Math.max(parseFloat(table.style.minWidth) || 0, table.getBoundingClientRect().width);
    let cur = null;
    document.body.classList.add('bd-resizing');
    const move = (ev) => {
      cur = Math.max(MIN_COL_W, Math.round(startW + ev.clientX - startX));
      col.style.width = `${cur}px`;
      table.style.minWidth = `${Math.round(startMin + cur - startW)}px`;
    };
    const up = () => {
      document.removeEventListener('mousemove', move);
      document.removeEventListener('mouseup', up);
      document.body.classList.remove('bd-resizing');
      if (cur != null && Math.abs(cur - startW) >= 2) saveColW({ ...colWRef.current, [name]: cur });
    };
    document.addEventListener('mousemove', move);
    document.addEventListener('mouseup', up);
  }, [saveColW]);
  const loadRows = useCallback(async () => {
    if (!info || info.table !== selTable || info.schema !== schema) return;
    setLoading(true);
    try {
      const d = await sysBaseDataApi.rows({
        schema, table: selTable, page, size, q: query || undefined, sort: sort.field || undefined, dir: sort.dir,
      });
      const rows = (d?.rows ?? []).map((r, i) => ({ ...r, __key: rowKey(r, pk) ?? `#${(page - 1) * size + i}` }));
      setData({ rows, total: Number(d?.total) || 0 });
    } catch (e) {
      setData({ rows: [], total: 0 });
      toast.error(getErrorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [info, schema, selTable, page, size, query, sort, pk, toast]);
  useEffect(() => { loadRows(); }, [loadRows]);

  const readOnly = Boolean(info?.readOnly);
  const canWrite = info && !readOnly && pk.length > 0;
  const pages = Math.max(1, Math.ceil(data.total / size));

  // 컬럼 폭은 지금 쪽의 값 길이로 — 행이 바뀌어도 같은 표면 폭이 크게 흔들리지 않게 형식별 최소·최대 안에서 정한다
  const autoFit = useCallback((name) => {
    const c = (info?.columns ?? []).find((x) => x.name === name);
    if (c) saveColW({ ...colWRef.current, [name]: fitWidth(c, data.rows, fit) });
  }, [info, data.rows, fit, saveColW]);

  const columns = useMemo(
    () => buildColumns(info?.columns ?? [], data.rows, {
      fit, pk, hidden, widths: colW, onResizeStart: startResize, onAutoFit: autoFit,
    }),
    [info, data.rows, fit, pk, hidden, colW, startResize, autoFit],
  );

  const refresh = () => { loadTables(); loadRows(); };
  const applySearch = () => { setPage(1); setQuery(searchText.trim()); };

  // ===== 추가 · 수정 모달 =====
  const [modal, setModal] = useState(null);     // { mode: 'add'|'edit', orig, form, copied? }
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  const openAdd = () => {
    const form = {};
    (info?.columns ?? []).forEach((c) => {
      if (c.autoInc || c.generated) return;
      if (isYn(c) && !c.nullable) form[c.name] = c.default === 'N' ? 'N' : 'Y';
      else if (isRequired(c) && isDateTime(c)) form[c.name] = nowInput(true);   // 필수 시각은 지금으로 채워 둔다
      else if (isRequired(c) && c.dataType === 'date') form[c.name] = nowInput(false).slice(0, 10);
      else form[c.name] = '';
    });
    setErrors({});
    setModal({ mode: 'add', orig: null, form });
  };
  const openEdit = (row) => {
    if (!info) return;
    const form = {};
    info.columns.forEach((c) => { form[c.name] = toInput(c, row[c.name]); });
    setErrors({});
    setModal({ mode: 'edit', orig: row, form });
  };
  /** 수정 창의 값을 그대로 두고 추가 창으로 — 기본키·자동 번호·등록/수정 시각만 비운다 */
  const copyToAdd = () => {
    if (!modal || !info) return;
    const form = {};
    info.columns.forEach((c) => {
      if (c.autoInc || c.generated) return;
      form[c.name] = c.pk || isStamp(c) ? '' : (modal.form[c.name] ?? '');
    });
    setErrors({});
    setModal({ mode: 'add', orig: null, form, copied: true });
  };

  const fieldCols = (info?.columns ?? []).filter((c) => !(modal?.mode === 'add' && (c.autoInc || c.generated)));
  const fieldLocked = (c) => modal?.mode !== 'add' && (c.pk || c.autoInc || c.generated || c.isBinary || !canWrite);

  const save = async () => {
    if (!modal || !canWrite) return;
    const errs = {};
    const editable = fieldCols.filter((c) => !fieldLocked(c) && !c.isBinary);
    editable.forEach((c) => {
      const v = modal.form[c.name];
      if ((v == null || v === '') && (modal.mode === 'add' ? isRequired(c) : !c.nullable && !c.isChar)) errs[c.name] = '값이 필요합니다.';
    });
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setSaving(true);
    try {
      if (modal.mode === 'add') {
        const values = {};
        editable.forEach((c) => {
          const v = modal.form[c.name];
          if (v !== '' && v != null) values[c.name] = v;
        });
        const r = await sysBaseDataApi.insert({ schema, table: selTable, values });
        toast.success(`추가했습니다. (${r?.affected ?? 0}건${r?.insertId ? `, 번호 ${r.insertId}` : ''})`);
      } else {
        const values = {};
        editable.forEach((c) => {
          const now = modal.form[c.name] ?? '';
          if (now !== toInput(c, modal.orig[c.name])) values[c.name] = now;
        });
        if (!Object.keys(values).length) {
          toast.info('바뀐 값이 없습니다.');
          setSaving(false);
          return;
        }
        const pkv = Object.fromEntries(pk.map((k) => [k, modal.orig[k]]));
        const r = await sysBaseDataApi.update({ schema, table: selTable, pk: pkv, values });
        toast.success(`저장했습니다. (${r?.affected ?? 0}건)`);
      }
      setModal(null);
      refresh();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 선택 삭제 =====
  const removeSelected = async () => {
    const sel = gridRef.current?.getSelectedData() ?? [];
    if (!sel.length) { toast.error('지울 행을 체크하세요.'); return; }
    if (sel.length > 200) { toast.error('한 번에 200건까지 지울 수 있습니다.'); return; }
    const sample = sel.slice(0, 3).map((r) => pk.map((k) => r[k]).join(' / ')).join(', ');
    if (!(await confirm({
      title: '선택 삭제',
      message: `${schema}.${selTable} 에서 ${sel.length}건을 지웁니다 (${sample}${sel.length > 3 ? ' …' : ''}).\n101 서버의 데이터가 바로 지워지며 되돌릴 수 없습니다. 계속할까요?`,
      confirmText: '삭제',
      danger: true,
    }))) return;
    try {
      const keys = sel.map((r) => Object.fromEntries(pk.map((k) => [k, r[k]])));
      const r = await sysBaseDataApi.remove({ schema, table: selTable, keys });
      toast.success(`${r?.affected ?? 0}건 지웠습니다.`);
      gridRef.current?.deselectAll();
      refresh();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const schemaLabel = opts.find((s) => s.schema === schema)?.label;
  const schemaSelect = (cls) => (
    <select className={cls} value={schema} onChange={(e) => pickSchema(e.target.value)} aria-label="스키마">
      {opts.map((s) => <option key={s.schema} value={s.schema}>{s.label} ({s.schema})</option>)}

    </select>
  );

  return (
    <Page>
      <div className="ui-split bd-split">
        {sideOpen ? (
          <div className="ui-side bd-side">
            <div className="ui-side-h">
              표 목록<span className="ui-row-meta">{tables ? tables.length : ''}</span>
              <button type="button" className="ui-btn ui-btn-sm bd-side-tg" onClick={toggleSide} title="표 목록 접기 (표를 넓게)">
                <IconChevronLeft size={13} />
              </button>
            </div>
            <div className="ui-side-top">
              <div className="ui-side-line">
                {schemaSelect('')}
                <button type="button" className="ui-btn ui-btn-sm" onClick={loadTables} title="표 목록 새로고침">
                  <IconRefresh size={13} />
                </button>
              </div>
            </div>
            <div className="ui-side-scroll">
              {tables === null && <div className="ui-side-empty">불러오는 중…</div>}
              {tables && !tables.length && <div className="ui-side-empty">표가 없습니다.</div>}
              {tables && tables.length > 0 && (
                <table className="ui-side-table bd-side-table">
                  <colgroup><col /><col style={{ width: 58 }} /></colgroup>
                  <thead><tr><th>표</th><th className="is-r">행</th></tr></thead>
                  <tbody>
                    {tables.map((t) => (
                      <tr key={t.name} className={t.name === selTable ? 'is-sel' : ''} onClick={() => pickTable(t.name)}
                          title={`${t.name}${t.comment ? ` — ${t.comment}` : ''}${t.readOnly ? '\n보기 전용(뷰)' : ''}`}>
                        <td><span className="is-mono">{t.name}</span></td>
                        {t.readOnly
                          ? <td className="is-r is-view">보기</td>
                          : <td className="is-r">{t.rows == null ? '-' : Number(t.rows).toLocaleString()}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
            <div className="ui-side-foot">{schemaLabel} · {schema} (192.168.1.101) · 챗봇에는 동기화 때 반영</div>
          </div>
        ) : (
          <button type="button" className="bd-side-mini" onClick={toggleSide} title="표 목록 펼치기">
            <IconChevronRight size={14} />
            <span>표 목록</span>
          </button>
        )}

        <div className="ui-main card">
          <div className="ui-main-h bd-toolbar">
            {!sideOpen && schemaSelect('bd-tb-schema')}
            <span className="bd-title" title={selTable ? `${selTable}${tableMeta?.comment ? ` — ${tableMeta.comment}` : ''}` : undefined}>
              {selTable ? (
                <>
                  <span className="bd-title-name">{selTable}</span>
                  {tableMeta?.comment && <span className="bd-title-cmt">{tableMeta.comment}</span>}
                  {readOnly && <span className="bd-ro">보기 전용</span>}
                  {info && !readOnly && !pk.length && <span className="bd-ro">기본키 없음 — 수정·삭제 불가</span>}
                </>
              ) : '표 데이터'}
            </span>
            <div className="ui-main-h-right">
              {selTable && (
                <>
                  <input
                    type="search"
                    className="bd-search"
                    placeholder="글자 컬럼에서 찾기"
                    value={searchText}
                    onChange={(e) => setSearchText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') applySearch(); }}
                  />
                  <button type="button" className="ui-btn ui-btn-sm" onClick={applySearch}><IconSearch size={13} />찾기</button>
                  <button type="button" className="ui-btn ui-btn-sm" onClick={refresh} title="새로고침"><IconRefresh size={13} /></button>
                  <label className="bd-fit" title="켜면 날짜·소수를 줄이고 긴 글 칸을 표 폭에 맞춥니다. 끄면 값 전체를 보이는 원래 폭.">
                    <input type="checkbox" checked={fit} onChange={toggleFit} />컬럼 맞춤
                  </label>
                  <ColumnPicker columns={info?.columns ?? []} hidden={hidden} onChange={changeHidden}
                                customWidths={Object.keys(colW).length} onResetWidths={() => saveColW({})} />
                  {Object.keys(colW).length > 0 && (
                    <button type="button" className="ui-btn ui-btn-sm" onClick={() => saveColW({})}
                            title={`끌어서 정한 컬럼 폭 ${Object.keys(colW).length}개를 지우고 자동 폭으로`}>
                      너비 초기화
                    </button>
                  )}
                  <span className="bd-tb-sep" />
                  {!readOnly && <button type="button" className="ui-btn ui-btn-sm" onClick={() => setColMgr(true)} disabled={!info}>컬럼 관리</button>}
                </>
              )}
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => setHardOpen(true)}
                      title="LOT 을 골라 경도 검사값을 경도 검사 표(*_prc_hardness)에 저장">
                경도 입력
              </button>
              {selTable && !readOnly && (
                <>
                  <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={openAdd} disabled={!info}>
                    <IconPlus size={13} />추가
                  </button>
                  <button type="button" className="ui-btn ui-btn-sm" onClick={removeSelected} disabled={!canWrite}>
                    <IconTrash size={13} />선택 삭제
                  </button>
                </>
              )}
            </div>
          </div>

          {!selTable ? <div className="ui-main-empty">왼쪽에서 표를 고르세요.</div> : (
            <div className="bd-body">
              <div className={`bd-grid${fit ? ' is-fit' : ''}`}>
                <DataGrid
                  ref={gridRef}
                  columns={columns}
                  data={data.rows}
                  index="__key"
                  loading={loading || !info}
                  selectable={Boolean(canWrite)}
                  options={{ pagination: false }}
                  onRowDblClick={openEdit}
                  placeholder={query ? '찾는 값이 없습니다' : '데이터가 없습니다'}
                />
              </div>
              <div className="ui-grid-pager bd-pager">
                <span className="ui-grid-pager-info">
                  총 {data.total.toLocaleString()}건{query ? ` (검색: ${query})` : ''} · 컬럼 {columns.filter((c) => c.visible !== false).length}/{columns.length}개 · 더블클릭하면 {canWrite ? '수정' : '상세'}
                </span>
                <span className="bd-pager-label">정렬</span>
                <select className="bd-sort" value={sort.field} onChange={(e) => { setPage(1); setSort((s) => ({ ...s, field: e.target.value })); }}>
                  <option value="">{pk.length ? '기본키' : '기본'}</option>
                  {(info?.columns ?? []).map((c) => <option key={c.name} value={c.name}>{shortTitle(c)} ({c.name})</option>)}
                </select>
                <select value={sort.dir} onChange={(e) => { setPage(1); setSort((s) => ({ ...s, dir: e.target.value })); }}>
                  <option value="ASC">오름차순</option>
                  <option value="DESC">내림차순</option>
                </select>
                <span className="bd-pager-label">쪽당</span>
                <select value={size} onChange={(e) => { setPage(1); setSize(Number(e.target.value)); }}>
                  {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}건</option>)}
                </select>
                <button type="button" onClick={() => setPage(1)} disabled={page <= 1}>처음</button>
                <button type="button" onClick={() => setPage((p) => p - 1)} disabled={page <= 1}>이전</button>
                <span className="ui-grid-pager-no">{page} / {pages}</span>
                <button type="button" onClick={() => setPage((p) => p + 1)} disabled={page >= pages}>다음</button>
                <button type="button" onClick={() => setPage(pages)} disabled={page >= pages}>끝</button>
              </div>
            </div>
          )}
        </div>
      </div>

      <ColumnManagerModal
        open={colMgr}
        schema={schema}
        table={selTable}
        info={info}
        onClose={() => setColMgr(false)}
        onChanged={() => {
          sysBaseDataApi.columns(schema, selTable).then(setInfo, (e) => toast.error(getErrorMessage(e)));
          loadTables();
        }}
      />

      <HardnessEntryModal
        open={hardOpen}
        schema={schema}
        schemaLabel={schemaLabel}
        onClose={() => setHardOpen(false)}
        onSaved={() => {
          loadTables();
          if (/_(prc|vw)_hardness$/.test(selTable || '')) loadRows();
        }}
      />

      <Modal
        open={Boolean(modal)}
        title={modal?.mode === 'add' ? `${selTable} — ${modal?.copied ? '복사해 추가' : '추가'}` : `${selTable} — ${canWrite ? '수정' : '상세'}`}
        onClose={() => setModal(null)}
        busy={saving}
        width={modal?.mode === 'edit' ? 1080 : 900}
        footer={(
          <>
            {modal?.mode === 'edit' && canWrite && (
              <button type="button" className="ui-btn bd-copy-btn" onClick={copyToAdd} disabled={saving}
                      title="이 행의 값으로 새 행을 만듭니다(기본키·등록 시각은 비움)">
                <IconCopy size={14} />복사해 추가
              </button>
            )}
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>
              {canWrite ? '취소' : '닫기'}
            </button>
            {canWrite && (
              <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
                <IconDeviceFloppy size={14} />{saving ? '저장 중…' : '저장'}
              </button>
            )}
          </>
        )}
      >
        {modal && (
          <div className="bd-form">
            <div className="bd-form-note">
              {modal.mode === 'add'
                ? `${modal.copied ? '고른 행의 값을 옮겨 왔습니다. 기본키를 새 값으로 넣으세요. ' : ''}자동 번호 컬럼은 서버가 채웁니다. 비운 칸은 기본값 또는 NULL 로 들어갑니다. * 는 필수.`
                : `기본키(${pk.join(', ') || '없음'})와 자동 번호는 고칠 수 없습니다. 바뀐 칸만 저장됩니다.`}
            </div>
            {/* 2026-12-07: 칸 배치(4열 폼) → 한 줄에 컬럼 하나씩 보이는 표. 머리글 고정, 표 안에서만 스크롤 */}
            <div className="bd-ftable-wrap">
              <table className="bd-ftable">
                <colgroup>
                  <col style={{ width: 150 }} /><col style={{ width: 150 }} /><col style={{ width: 120 }} />
                  {modal.mode === 'edit' && <col style={{ width: 170 }} />}
                  <col /><col style={{ width: 130 }} />
                </colgroup>
                <thead>
                  <tr>
                    <th>항목</th><th>컬럼</th><th>형식</th>
                    {modal.mode === 'edit' && <th>원래 값</th>}
                    <th>{modal.mode === 'edit' ? '바꿀 값' : '값'}</th><th>비고</th>
                  </tr>
                </thead>
                <tbody>
                  {fieldCols.map((c) => {
                    const locked = fieldLocked(c);
                    const req = !locked && (modal.mode === 'add' ? isRequired(c) : !c.nullable && !c.isChar);
                    const orig = modal.mode === 'edit' ? toInput(c, modal.orig[c.name]) : '';
                    const changed = modal.mode === 'edit' && !locked && (modal.form[c.name] ?? '') !== orig;
                    const notes = [
                      c.pk && '기본키', c.autoInc && '자동 번호', c.generated && '계산 컬럼',
                      modal.mode === 'add' && c.default != null && `기본 ${c.default}`,
                      changed && '바뀜',
                    ].filter(Boolean).join(' · ');
                    return (
                      <tr key={c.name} className={`${changed ? 'is-changed' : ''}${errors[c.name] ? ' is-err' : ''}`}>
                        <td title={c.comment || ''}>{shortTitle(c)}{req && <span className="ui-required"> *</span>}</td>
                        <td className="is-mono" title={c.name}>{c.name}</td>
                        <td className="is-mono bd-ft-type" title={c.columnType}>{c.columnType}</td>
                        {modal.mode === 'edit' && <td className="bd-ft-orig" title={orig}>{orig === '' ? <span className="bd-ft-null">(비어 있음)</span> : (isDateTime(c) ? orig.replace('T', ' ') : orig)}</td>}
                        <td className="bd-ft-val">
                          {c.isBinary ? <input type="text" value={modal.form[c.name] ?? ''} disabled /> : (
                            <FieldInput
                              c={c}
                              value={modal.form[c.name] ?? ''}
                              disabled={locked}
                              onChange={(v) => setModal((m) => ({ ...m, form: { ...m.form, [c.name]: v } }))}
                            />
                          )}
                        </td>
                        <td className="bd-ft-note" title={errors[c.name] || notes}>
                          {errors[c.name] ? <b>{errors[c.name]}</b> : notes}
                          {changed && (
                            <button type="button" className="bd-ft-undo" title="원래 값으로"
                                    onClick={() => setModal((m) => ({ ...m, form: { ...m.form, [c.name]: orig } }))}>되돌리기</button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Modal>
    </Page>
  );
}
