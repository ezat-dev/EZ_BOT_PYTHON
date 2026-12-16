import { useMemo } from 'react';
import { IconPlus } from '@tabler/icons-react';
import DataGrid, { gridFormatters } from '../../common/DataGrid';
import FilterBar from '../../common/FilterBar';
import { Panel } from '../../common/PageLayout';
import useStableCallback from '../../../hooks/useStableCallback';
import { toDateOnly } from './HistoryModal';

const TYPE_CLASS = { 수리이력: 'mh-type-repair', 불량이력: 'mh-type-defect', 부적합이력: 'mh-type-nonconf' };

function dash() {
  const s = document.createElement('span');
  s.className = 'mh-dash';
  s.textContent = '-';
  return s;
}

const textOrDash = (cell) => {
  const v = cell.getValue();
  return v ? String(v) : dash();
};

const dateOrDash = (cell) => {
  const v = toDateOnly(cell.getValue());
  return v || dash();
};

const typeBadge = (cell) => {
  const v = cell.getValue() || '';
  const s = document.createElement('span');
  s.className = `ui-badge ${TYPE_CLASS[v] ?? 'ui-badge-off'}`;
  s.textContent = v;
  return s;
};

/**
 * 📋 이력등록 뷰 — 이력유형/기간/검색 필터 + 보전이력 목록(트리에서 고른 설비 기준).
 */
export default function HistoryView({
  rows, loading, filters, onFilterChange, onSearch, typeOptions, facName, onAdd, onEdit, onToggle,
}) {
  const edit = useStableCallback(onEdit);
  const toggle = useStableCallback(onToggle);

  const columns = useMemo(() => [
    { title: 'No', formatter: 'rownum', width: 70, hozAlign: 'center', headerSort: false },
    { title: '설비', field: 'fac_name', width: 120, formatter: textOrDash },
    { title: '이력유형', field: 'history_type', width: 100, hozAlign: 'center', formatter: typeBadge },
    { title: '제목', field: 'mh_val_002', widthGrow: 2, minWidth: 160, formatter: gridFormatters.bold },
    { title: '발생일시', field: 'mh_val_001', width: 140, formatter: dateOrDash },
    { title: '처리자', field: 'mh_val_004', width: 100, formatter: textOrDash },
    { title: '처리일시', field: 'mh_val_005', width: 140, formatter: dateOrDash },
    { title: '상태', field: 'use_yn', width: 80, hozAlign: 'center', formatter: gridFormatters.useYn },
    {
      title: '관리',
      width: 180,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions((row) => [
        { label: '수정', variant: 'blue', onClick: edit },
        row.use_yn === 'Y'
          ? { label: '비활성화', variant: 'red', onClick: () => toggle(row, 'N') }
          : { label: '활성화', variant: 'blue', onClick: () => toggle(row, 'Y') },
      ]),
    },
  ], [edit, toggle]);

  const fields = [
    { name: 'historyType', label: '이력유형', type: 'select', options: [{ value: '', label: '전체' }, ...typeOptions] },
    { name: 'dateFrom', label: '시작일', type: 'date' },
    { name: 'dateTo', label: '종료일', type: 'date' },
    { name: 'searchVal', label: '검색', placeholder: '제목 · 내용 검색' },
  ];

  return (
    <>
      <FilterBar
        fields={fields}
        values={filters}
        onChange={onFilterChange}
        onSearch={onSearch}
        right={(
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button type="button" className="ui-btn ui-btn-primary" onClick={onAdd}>
              <IconPlus size={15} />이력 등록
            </button>
            <span className="ui-count-badge">전체 {rows.length.toLocaleString()}건</span>
          </div>
        )}
      />
      <Panel title={facName ? `${facName} 보전이력 목록` : '보전이력 목록'} count={rows.length}>
        <DataGrid columns={columns} data={rows} loading={loading} onRowDblClick={edit} />
      </Panel>
    </>
  );
}
