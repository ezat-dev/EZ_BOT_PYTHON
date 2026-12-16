import { useEffect, useMemo, useRef, useState } from 'react';
import { IconEye, IconPlus, IconRefresh, IconSearch, IconStack2 } from '@tabler/icons-react';
import sysSchemaApi from '../../api/bot/sysSchemaApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import SchemaPreviewPanel from '../../components/bot/sys_schema/SchemaPreviewPanel';
import useStableCallback from '../../hooks/useStableCallback';
import './SysSchemaPage.css';

/**
 * 챗봇 테이블관리 (옛 이름: 테이블 스키마 관리 → 챗봇 테이블 구조) — ez_bot sys_schema.jsp를 옮긴 것.
 *
 * 2026-11-29 개편
 *  - 왼쪽 목록을 용도별(기준정보 / 이력·실적 / 챗봇 운영)로 묶고 한글 설명을 먼저 보인다. 검색 추가.
 *  - [값 칸 추가]: temp_val_001 처럼 번호가 붙은 값 칸이 있는 테이블은 다음 번호부터 N개를 같은 타입으로 한 번에 만든다.
 *  - 컬럼 추가 창에 "종류" 선택(짧은 글 / 정수 / 소수 / 날짜·시각 …)을 두고, 타입·길이는 필요할 때만 직접 고친다.
 *
 * 왼쪽에서 테이블을 고르면 INFORMATION_SCHEMA의 컬럼 정의를 보여 주고, 컬럼 추가/수정/삭제는
 * 실제 ALTER TABLE(ADD/MODIFY/DROP COLUMN)을 실행한다. PK 컬럼은 수정/삭제 버튼이 없다.
 * "데이터 미리보기"는 고른 테이블의 최신 N건을 떠 있는 패널로 보여 주고, 열 제목을 누르면 그 컬럼 수정창이 열린다.
 * DDL 실패 사유(중복 컬럼, 데이터 잘림 등)는 서버가 MySQL 오류 번호별 안내로 돌려준다.
 */

const DATA_TYPES = ['VARCHAR', 'CHAR', 'TEXT', 'BIGINT', 'INT', 'SMALLINT', 'DECIMAL', 'DOUBLE', 'FLOAT', 'DATE', 'DATETIME', 'BOOLEAN'];
// 길이 입력칸을 숨기는 타입(원본 onTypeChange)
const NO_LEN_TYPES = ['TEXT', 'MEDIUMTEXT', 'BIGINT', 'INT', 'SMALLINT', 'DATE', 'DATETIME', 'TIMESTAMP', 'BOOLEAN', 'FLOAT', 'DOUBLE'];

const EMPTY_FORM = { kind: 'short', name: '', type: 'VARCHAR', len: '50', nullable: 'true', defaultValue: '', comment: '' };

// 용도별 묶음 — 이름 앞부분으로 나눈다
const GROUPS = [
  { key: 'mst', label: '기준정보', test: (n) => n.startsWith('bot_mst_') },
  { key: 'prc', label: '이력·실적', test: (n) => n.startsWith('bot_prc_') },
  { key: 'adm', label: '챗봇 운영', test: () => true },
];
const groupOf = (n) => GROUPS.find((g) => g.test(n)).key;

// 컬럼 추가의 "종류" — 고르면 타입·길이를 채운다(직접 바꿀 수 있다)
const KINDS = [
  { key: 'short', label: '짧은 글 (50자)', type: 'VARCHAR', len: '50' },
  { key: 'text', label: '긴 글', type: 'TEXT', len: '' },
  { key: 'int', label: '정수', type: 'INT', len: '' },
  { key: 'double', label: '소수 (측정값)', type: 'DOUBLE', len: '' },
  { key: 'money', label: '소수 (자릿수 고정)', type: 'DECIMAL', len: '18,4' },
  { key: 'datetime', label: '날짜·시각', type: 'DATETIME', len: '' },
  { key: 'date', label: '날짜', type: 'DATE', len: '' },
  { key: 'yn', label: '예/아니오 (Y·N)', type: 'CHAR', len: '1' },
];

// 번호 붙은 값 칸 — temp_val_001 → { prefix: 'temp_val_', num: 1, width: 3 }
const VAL_RE = /^(.*_val_)(\d+)$/i;
function valSeries(columns) {
  const by = {};
  columns.forEach((c) => {
    const m = VAL_RE.exec(c.COLUMN_NAME);
    if (!m) return;
    const s = (by[m[1]] ||= { prefix: m[1], width: m[2].length, max: 0, count: 0, sample: c });
    s.count += 1;
    if (Number(m[2]) >= s.max) { s.max = Number(m[2]); s.sample = c; }
  });
  return Object.values(by).sort((a, b) => b.count - a.count);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/** 오류 문구 — 원본은 alert('⚠️ [코드]\n\n문구')였다 */
function errorText(e) {
  return e?.code ? `[${e.code}]\n${getErrorMessage(e)}` : getErrorMessage(e);
}

export default function SysSchemaPage() {
  const toast = useToast();
  const confirm = useConfirm();

  const [tables, setTables] = useState(null); // null = 불러오는 중
  const [current, setCurrent] = useState(null); // { name, comment }
  const [columns, setColumns] = useState([]);
  const [loading, setLoading] = useState(false);
  const seqRef = useRef(0);

  const [modal, setModal] = useState(null); // null | { mode: 'add' } | { mode: 'modify', column }
  const [form, setForm] = useState(EMPTY_FORM);
  const [nameError, setNameError] = useState(null);
  const [saving, setSaving] = useState(false);

  const [previewOpen, setPreviewOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [collapsed, setCollapsed] = useState({}); // { 묶음 key: true } = 접힘
  const [valModal, setValModal] = useState(null);   // null | { series, count, comment }

  // ===== 테이블 목록 / 컬럼 목록 =====

  const loadColumns = useStableCallback(async (tableName = current?.name) => {
    if (!tableName) return;
    const seq = ++seqRef.current;
    setLoading(true);
    try {
      const data = await sysSchemaApi.columns(tableName);
      if (seq === seqRef.current) setColumns(Array.isArray(data) ? data : []);
    } catch (e) {
      if (seq === seqRef.current) toast.error(errorText(e));
    } finally {
      if (seq === seqRef.current) setLoading(false);
    }
  });

  const selectTable = (t) => {
    setCurrent({ name: t.TABLE_NAME, comment: t.TABLE_COMMENT || '' });
    setColumns([]);
    loadColumns(t.TABLE_NAME);
    // 미리보기가 열려 있으면 tableName이 바뀌면서 패널이 알아서 다시 조회한다
  };

  useEffect(() => {
    let alive = true;
    sysSchemaApi.tables()
      .then((data) => {
        if (!alive) return;
        const list = Array.isArray(data) ? data : [];
        setTables(list);
        if (list.length > 0) selectTable(list[0]); // 첫 번째 테이블 자동 선택
      })
      .catch((e) => {
        if (!alive) return;
        setTables([]);
        toast.error(errorText(e));
      });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ===== 추가/수정 모달 =====

  const openAdd = () => {
    if (!current) { toast.info('테이블을 먼저 선택해주세요.'); return; }
    setForm(EMPTY_FORM);
    setNameError(null);
    setModal({ mode: 'add' });
  };

  const openModify = useStableCallback((columnName) => {
    const row = columns.find((r) => r.COLUMN_NAME === columnName);
    if (!row) return;
    const type = String(row.DATA_TYPE ?? '').toUpperCase();
    setForm({
      name: columnName,
      type,
      len: NO_LEN_TYPES.includes(type) ? '' : (row.length ?? ''),
      nullable: row.IS_NULLABLE === 'YES' ? 'true' : 'false',
      defaultValue: row.COLUMN_DEFAULT ?? '',
      comment: row.COLUMN_COMMENT ?? '',
    });
    setNameError(null);
    setModal({ mode: 'modify', column: columnName });
  });

  const setField = (name, value) => setForm((f) => ({ ...f, [name]: value }));

  const onKindChange = (kind) => {
    const k = KINDS.find((x) => x.key === kind);
    setForm((f) => (k ? { ...f, kind, type: k.type, len: k.len } : { ...f, kind }));
  };

  const onTypeChange = (type) => {
    setForm((f) => ({ ...f, type, len: NO_LEN_TYPES.includes(type) ? '' : f.len }));
  };

  const save = async () => {
    const len = String(form.len).trim();
    const parsedLen = len ? parseInt(len, 10) : null;   // DECIMAL 은 "18,4" 의 앞자리 — 소수 자릿수는 서버 기본
    const dto = {
      columnName: form.name.trim(),
      dataType: form.type,
      length: parsedLen == null || Number.isNaN(parsedLen) ? null : parsedLen,
      nullable: form.nullable === 'true',
      defaultValue: form.defaultValue.trim() || null,
      comment: form.comment.trim(),
    };
    if (modal.mode === 'add' && !dto.columnName) {
      setNameError('컬럼명을 입력해주세요.');
      return;
    }
    setSaving(true);
    try {
      const msg = modal.mode === 'add'
        ? await sysSchemaApi.addColumn(current.name, dto)
        : await sysSchemaApi.modifyColumn(current.name, modal.column, dto);
      toast.success(msg);
      setModal(null);
      loadColumns();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 값 칸 한 번에 추가 =====

  const series = useMemo(() => valSeries(columns), [columns]);

  const openValAdd = () => {
    if (!series.length) return;
    setValModal({ series: series[0], count: 5, comment: '' });
  };

  const valNames = (s, count) => Array.from({ length: Math.max(0, Math.min(Number(count) || 0, 50)) },
    (_, i) => `${s.prefix}${String(s.max + i + 1).padStart(s.width, '0')}`);

  const addValColumns = async () => {
    const s = valModal.series;
    const names = valNames(s, valModal.count);
    if (!names.length) { toast.info('1~50개 사이로 입력해주세요.'); return; }
    const sample = s.sample;
    const type = String(sample.DATA_TYPE ?? 'VARCHAR').toUpperCase();
    setSaving(true);
    let ok = 0;
    try {
      for (const name of names) {
        // eslint-disable-next-line no-await-in-loop
        await sysSchemaApi.addColumn(current.name, {
          columnName: name,
          dataType: type,
          length: NO_LEN_TYPES.includes(type) ? null : (parseInt(sample.length, 10) || null),
          nullable: true,
          defaultValue: null,
          comment: valModal.comment.trim() || sample.COLUMN_COMMENT || '',
        });
        ok += 1;
      }
      toast.success(`${names[0]} ~ ${names[names.length - 1]} (${ok}개)를 추가했습니다.`);
      setValModal(null);
    } catch (e) {
      toast.error(`${ok}개 추가 후 실패\n${errorText(e)}`);
    } finally {
      setSaving(false);
      loadColumns();
    }
  };

  // ===== 삭제(DROP COLUMN) =====

  const dropColumn = useStableCallback(async (columnName) => {
    const ok = await confirm({
      title: '컬럼 삭제',
      message: `'${columnName}' 컬럼을 삭제하시겠습니까?\n실제 DB에 반영됩니다.`,
      confirmText: '삭제',
      danger: true,
    });
    if (!ok) return;
    try {
      const msg = await sysSchemaApi.dropColumn(current.name, columnName);
      toast.success(msg);
      loadColumns();
    } catch (e) {
      toast.error(errorText(e));
    }
  });

  // 미리보기 열 제목 클릭 → 목록에 있는 컬럼이면 수정창
  const onPreviewHeaderClick = (columnName) => {
    const row = columns.find((r) => r.COLUMN_NAME === columnName);
    if (!row) {
      toast.info(`'${columnName}' 컬럼 정보를 찾을 수 없어요. 목록을 새로고침해보세요.`);
      return;
    }
    if (row.COLUMN_KEY === 'PRI') {
      toast.info(`'${columnName}'은(는) PK 컬럼이라 수정할 수 없어요.`);
      return;
    }
    openModify(columnName);
  };

  // ===== 표 =====

  const gridColumns = useMemo(() => [
    { title: '#', field: 'ORDINAL_POSITION', width: 55, hozAlign: 'center' },
    {
      title: '컬럼명',
      field: 'COLUMN_NAME',
      width: 180,
      formatter: (cell) => {
        const wrap = el('span');
        if (cell.getData().COLUMN_KEY === 'PRI') wrap.appendChild(el('span', 'schema-pk', 'PK'));
        wrap.appendChild(document.createTextNode(cell.getValue() ?? ''));
        return wrap;
      },
    },
    { title: '타입', field: 'DATA_TYPE', width: 120, formatter: (cell) => el('span', 'schema-type', cell.getValue() ?? '') },
    { title: '길이', field: 'length', width: 80, hozAlign: 'center', formatter: (cell) => cell.getValue() || '—' },
    {
      title: 'NULL',
      field: 'IS_NULLABLE',
      width: 70,
      hozAlign: 'center',
      formatter: (cell) => (cell.getValue() === 'YES'
        ? el('span', 'schema-null-yes', '허용')
        : el('span', 'schema-null-no', '필수')),
    },
    {
      title: '기본값',
      field: 'COLUMN_DEFAULT',
      width: 110,
      formatter: (cell) => el('span', null, cell.getValue() != null ? String(cell.getValue()) : '—'),
    },
    {
      title: '코멘트',
      field: 'COLUMN_COMMENT',
      minWidth: 160,
      formatter: (cell) => el('span', null, cell.getValue() || '—'),
    },
    {
      title: '작업',
      width: 120,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions((row) => (row.COLUMN_KEY === 'PRI' ? [] : [ // PK는 수정/삭제 불가
        { label: '수정', variant: 'blue', onClick: () => openModify(row.COLUMN_NAME) },
        { label: '삭제', variant: 'red', onClick: () => dropColumn(row.COLUMN_NAME) },
      ])),
    },
  ], [openModify, dropColumn]);

  // PK 행은 옅은 파란 바탕(원본 rowFormatter)
  const gridOptions = useMemo(() => ({
    rowFormatter: (row) => {
      if (row.getData().COLUMN_KEY === 'PRI') row.getElement().classList.add('schema-row-pk');
      else row.getElement().classList.remove('schema-row-pk');
    },
  }), []);

  // ===== 왼쪽 테이블 목록 =====

  const toggleGroup = (key) => setCollapsed((c) => ({ ...c, [key]: !c[key] }));

  const renderTableList = () => {
    if (tables === null) return <div className="ui-side-empty">로딩 중...</div>;
    if (tables.length === 0) return <div className="ui-side-empty">테이블이 없습니다.</div>;
    const q = search.trim().toLowerCase();
    const shown = tables.filter((t) => !q || t.TABLE_NAME.toLowerCase().includes(q)
      || String(t.TABLE_COMMENT ?? '').toLowerCase().includes(q));
    const items = [];
    GROUPS.forEach((g) => {
      const list = shown.filter((t) => groupOf(t.TABLE_NAME) === g.key);
      if (!list.length) return;
      const open = q || !collapsed[g.key]; // 검색 중에는 모두 펼친다
      items.push(
        <div key={`g-${g.key}`} className="ui-row-group is-click" role="button" tabIndex={0}
             onClick={() => toggleGroup(g.key)}
             onKeyDown={(e) => { if (e.key === 'Enter') toggleGroup(g.key); }}>
          <span className="ui-row-caret">{open ? '-' : '+'}</span>
          {g.label}
          <span className="ui-row-meta">{list.length}</span>
        </div>,
      );
      if (!open) return;
      list.forEach((t) => items.push(
        <div
          key={t.TABLE_NAME}
          role="button"
          tabIndex={0}
          className={`ui-row${current?.name === t.TABLE_NAME ? ' is-sel' : ''}`}
          onClick={() => selectTable(t)}
          onKeyDown={(e) => { if (e.key === 'Enter') selectTable(t); }}
          title={t.TABLE_COMMENT ? `${t.TABLE_COMMENT}
${t.TABLE_NAME}` : t.TABLE_NAME}
        >
          <span className="ui-row-name">{t.TABLE_COMMENT || t.TABLE_NAME}</span>
          <span className="ui-row-fill" />
          {t.TABLE_COMMENT && <span className="ui-row-sub ui-row-mono">{t.TABLE_NAME}</span>}
        </div>,
      ));
    });
    if (!items.length) items.push(<div key="none" className="ui-side-empty">찾는 테이블이 없습니다.</div>);
    return items;
  };

  const lenHidden = NO_LEN_TYPES.includes(form.type);
  // 목록에 없는 타입(TINYINT, TIMESTAMP 등)으로 된 컬럼을 수정할 때 선택값이 사라지지 않게 남겨 둔다
  const typeOptions = DATA_TYPES.includes(form.type) || !form.type ? DATA_TYPES : [...DATA_TYPES, form.type];

  return (
    <Page>
      <PageHeader desc="챗봇이 쓰는 테이블의 항목(컬럼)을 보고 추가·수정합니다. 저장하면 실제 DB 구조가 바로 바뀝니다." />

      <div className="ui-split">
        <div className="ui-side">
          <div className="ui-side-h">
            테이블 목록
            {tables?.length > 0 && <span className="ui-row-meta">{tables.length}</span>}
          </div>
          <div className="ui-side-top">
            <div className="ui-side-line">
              <IconSearch size={14} className="schema-search-icon" />
              <input type="search" value={search} placeholder="이름·설명 검색" onChange={(e) => setSearch(e.target.value)} />
            </div>
          </div>
          <div className="ui-side-scroll">{renderTableList()}</div>
          <div className="ui-side-foot">묶음 이름을 누르면 접고 펼칩니다.</div>
        </div>

        <div className="ui-main card">
          <div className="ui-main-h">
            <span className="schema-main-title" title={current ? `${current.name}${current.comment ? `
${current.comment}` : ''}` : undefined}>
              <span className="ui-row-mono">{current ? current.name : '테이블을 선택하세요'}</span>
              {current?.comment && <span className="schema-main-sub">{current.comment}</span>}
            </span>
            <div className="ui-main-h-right">
              {series.length > 0 && (
                <button type="button" className="ui-btn ui-btn-sm" onClick={openValAdd}
                        title={`${series[0].prefix}${String(series[0].max + 1).padStart(series[0].width, '0')} 부터 이어서 만듭니다`}>
                  <IconStack2 size={14} />값 칸 추가
                </button>
              )}
              <button
                type="button"
                className="ui-btn ui-btn-sm schema-btn-preview"
                onClick={() => (current ? setPreviewOpen(true) : toast.info('테이블을 먼저 선택해주세요.'))}
              >
                <IconEye size={14} />데이터 미리보기
              </button>
              <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={openAdd}>
                <IconPlus size={14} />컬럼 추가
              </button>
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => loadColumns()} disabled={!current}>
                <IconRefresh size={14} />새로고침
              </button>
              {current && <span className="schema-count">총 {columns.length.toLocaleString()}건</span>}
            </div>
          </div>
          <div className="schema-grid-body">
            <DataGrid
              columns={gridColumns}
              data={columns}
              loading={loading}
              index="COLUMN_NAME"
              placeholder="컬럼이 없습니다"
              options={gridOptions}
            />
          </div>
        </div>
      </div>

      <Modal
        open={modal !== null}
        title={modal?.mode === 'modify' ? `컬럼 수정 — ${modal.column}` : '컬럼 추가'}
        width={460}
        onClose={() => setModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <div className="schema-form">
          <FormField label="컬럼명" required error={nameError}>
            <input
              type="text"
              value={form.name}
              placeholder="예: lot_no"
              disabled={modal?.mode === 'modify'}
              onChange={(e) => { setField('name', e.target.value); setNameError(null); }}
            />
          </FormField>
          {modal?.mode === 'add' && (
            <FormField label="종류" hint="고르면 아래 타입·길이가 채워집니다. 필요하면 직접 바꾸세요.">
              <select value={form.kind} onChange={(e) => onKindChange(e.target.value)}>
                {KINDS.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
                <option value="custom">직접 지정</option>
              </select>
            </FormField>
          )}
          <FormGrid>
            <FormField label="데이터 타입" required>
              <select value={form.type} onChange={(e) => { onTypeChange(e.target.value); setField('kind', 'custom'); }}>
                {typeOptions.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </FormField>
            {lenHidden ? <div /> : (
              <FormField label="길이">
                <input type="text" value={form.len} placeholder="예: 50" onChange={(e) => setField('len', e.target.value)} />
              </FormField>
            )}
          </FormGrid>
          <FormGrid>
            <FormField label="NULL 허용">
              <select value={form.nullable} onChange={(e) => setField('nullable', e.target.value)}>
                <option value="true">NULL 허용</option>
                <option value="false">NOT NULL</option>
              </select>
            </FormField>
            <FormField label="기본값">
              <input
                type="text"
                value={form.defaultValue}
                placeholder="예: 0, Y"
                onChange={(e) => setField('defaultValue', e.target.value)}
              />
            </FormField>
          </FormGrid>
          <FormField label="설명" hint="화면·챗봇에서 이 항목을 부르는 이름입니다.">
            <textarea value={form.comment} placeholder="예: 로트 번호" onChange={(e) => setField('comment', e.target.value)} />
          </FormField>
        </div>
      </Modal>

      <Modal
        open={valModal !== null}
        title="값 칸 추가"
        width={460}
        onClose={() => setValModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setValModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={addValColumns} disabled={saving}>
              {saving ? '추가 중…' : '추가'}
            </button>
          </>
        )}
      >
        {valModal && (
          <div className="schema-form">
            {series.length > 1 && (
              <FormField label="값 칸 종류">
                <select value={valModal.series.prefix}
                        onChange={(e) => setValModal((v) => ({ ...v, series: series.find((s) => s.prefix === e.target.value) }))}>
                  {series.map((s) => <option key={s.prefix} value={s.prefix}>{s.prefix}NNN (지금 {s.count}개)</option>)}
                </select>
              </FormField>
            )}
            <FormField label="추가할 개수" hint="1~50개">
              <input type="number" min={1} max={50} value={valModal.count}
                     onChange={(e) => setValModal((v) => ({ ...v, count: e.target.value }))} />
            </FormField>
            <FormField label="설명 (선택)" hint="비우면 마지막 값 칸의 설명을 그대로 씁니다. 설비별 이름은 [챗봇 테이블관리상세]에서 정합니다.">
              <input value={valModal.comment} placeholder={valModal.series.sample.COLUMN_COMMENT || ''}
                     onChange={(e) => setValModal((v) => ({ ...v, comment: e.target.value }))} />
            </FormField>
            {(() => {
              const names = valNames(valModal.series, valModal.count);
              const s = valModal.series.sample;
              return (
                <div className="schema-val-preview">
                  지금 {valModal.series.count}개 ({valModal.series.prefix}…{String(valModal.series.max).padStart(valModal.series.width, '0')})
                  {names.length > 0 && <> → <b>{names[0]}{names.length > 1 ? ` ~ ${names[names.length - 1]}` : ''}</b> {names.length}개를 </>}
                  기존 값 칸과 같은 타입(<b>{String(s.DATA_TYPE).toUpperCase()}{s.length ? `(${s.length})` : ''}</b>, NULL 허용)으로 만듭니다.
                </div>
              );
            })()}
          </div>
        )}
      </Modal>

      <SchemaPreviewPanel
        open={previewOpen}
        tableName={current?.name}
        hint="컬럼명을 클릭하면 그 컬럼을 바로 수정할 수 있어요"
        onHeaderClick={onPreviewHeaderClick}
        onClose={() => setPreviewOpen(false)}
      />
    </Page>
  );
}
