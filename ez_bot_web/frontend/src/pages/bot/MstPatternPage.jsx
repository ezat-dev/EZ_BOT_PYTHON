import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstPatternApi from '../../api/bot/mstPatternApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';
import useBulkUseYnToggle from '../../hooks/bot/useBulkUseYnToggle';
import PatternEditModal from '../../components/bot/mstPattern/PatternEditModal';
import PatternRangePanel from '../../components/bot/mstPattern/PatternRangePanel';
import './MstPatternPage.css';

/**
 * 패턴 관리 — ez_bot mst_pattern.jsp를 옮긴 것(bot_mst_pattern + bot_mst_pattern_comment).
 *
 * 왼쪽: 패턴 목록(제품정보 JOIN) — 활성/비활성 토글, 일괄 토글.
 * 오른쪽: 탭 두 개
 *   [기준 범위] 고른 패턴의 항목별 현재값 칸·절대 하한·상한 (bot_mst_pattern_range + 패턴 값 — 온도·CP·속도 알람이 쓴다, 읽기 전용)
 *              범위는 기준데이터관리(MES)에서 입력 → 동기화. (2026-12-07 예전 기준값·편차 편집 화면(PatternTolPanel)은 쓰지 않음)
 *   [패턴 코멘트] 고른 패턴의 "설비"에 걸린 패턴 코멘트(ptrn_val_xxx 컬럼 정의) 추가·수정·삭제(논리삭제).
 *
 * 원본과 다른 점(원본 JSP가 미완성이던 부분)
 *  - 패턴 추가/수정: 원본은 모달 HTML만 있고 openPatternAddModal/openPatternEditModal/savePattern 함수가
 *    없어 동작하지 않았다. 사용 예정이라 새로 만들었다(components/bot/mstPattern/PatternEditModal) —
 *    입력칸은 고른 설비의 패턴 코멘트(칸 정의)를 따른다. 행 더블클릭으로도 수정 창이 열린다.
 *  - 새로고침: 원본은 없는 함수(loadProductList)를 불렀다 → 패턴 목록 다시 읽기.
 *  - 체크박스 열·일괄 토글: 원본은 체크박스 열 정의가 columns 밖에 있어 스크립트가 깨져 있었다 →
 *    공통 표의 체크박스로 고르고 행마다 토글 API를 부른다.
 *  - 코멘트 수정 때 컬럼명은 서버가 바꾸지 않으므로(UPDATE에 col_name이 없다) 입력칸을 잠가 둔다.
 */

const EMPTY_COMMENT = { id: null, col_name: '', col_comment: '', col_unit: '', sort_order: '' };

const str = (v) => (v == null ? '' : String(v));

function codeChipFormatter(cell) {
  const span = document.createElement('span');
  span.className = 'ptrn-code-chip';
  span.textContent = cell.getValue() ?? '';
  return span;
}

function commentNameFormatter(cell) {
  const v = cell.getValue();
  if (v) {
    const strong = document.createElement('strong');
    strong.textContent = v;
    return strong;
  }
  const span = document.createElement('span');
  span.className = 'ptrn-undefined';
  span.textContent = '미정의';
  return span;
}

function prodNameFormatter(cell) {
  const strong = document.createElement('strong');
  strong.textContent = cell.getValue() || '—';
  return strong;
}

export default function MstPatternPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ facCode: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstPatternApi.list(filters));
  const [facList, setFacList] = useState([]);

  // 선택한 패턴 → 오른쪽 코멘트(그 패턴의 설비 기준)
  const [selected, setSelected] = useState(null);
  const selectedIdRef = useRef(null);
  const commentList = useBotList(() => (
    selected?.fac_code != null ? mstPatternApi.comment.list({ facCode: selected.fac_code }) : []
  ));

  const [rightTab, setRightTab] = useState('range'); // 'range' 기준 범위 | 'comment' 패턴 코멘트
  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_COMMENT);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  // 패턴 등록/수정 창 — null | { mode: 'add' } | { mode: 'edit', id }
  const [patternModal, setPatternModal] = useState(null);
  const openPatternEdit = useStableCallback((row) => setPatternModal({ mode: 'edit', id: row.id }));

  useEffect(() => {
    load();
    mstPatternApi.facList()
      .then((data) => setFacList(data ?? []))
      .catch((e) => toast.error(getErrorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  useEffect(() => {
    if (selected) commentList.load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  // ===== 패턴 행 선택 =====

  const selectPattern = useStableCallback((row) => {
    selectedIdRef.current = row.id;
    setSelected(row);
    gridRef.current?.getTable()?.getRows().forEach((r) => {
      r.getElement().classList.toggle('ptrn-row-selected', r.getData().id === row.id);
    });
  });

  // 표를 다시 그려도(조회) 선택 표시가 남게 한다. 표를 만들 때 한 번만 읽히므로 고정 객체로 둔다.
  const gridOptions = useMemo(() => ({
    rowFormatter: (row) => {
      row.getElement().classList.toggle('ptrn-row-selected', row.getData().id === selectedIdRef.current);
    },
  }), []);

  // ===== 패턴 활성/비활성 =====

  const togglePattern = useStableCallback(async (row, useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    if (!(await confirm(`[${row.ptrn_code ?? ''}] ${row.prod_name ?? ''}\n${label} 하시겠습니까?`))) return;
    try {
      await mstPatternApi.remove({ id: row.id, use_yn: useYn });
      toast.success(`${label} 완료`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const bulkToggle = useBulkUseYnToggle(
    gridRef,
    (row, useYn) => mstPatternApi.remove({ id: row.id, use_yn: useYn }),
    load,
  );

  // ===== 코멘트 =====

  const openAdd = () => {
    if (!selected) {
      toast.info('패턴을 먼저 선택해주세요.');
      return;
    }
    // 코멘트는 설비 기준이라 설비가 없는 패턴에는 걸 수 없다(원본은 fac_code 없이 저장 요청을 보냈다)
    if (selected.fac_code == null) {
      toast.error('설비가 지정되지 않은 패턴입니다.');
      return;
    }
    setForm(EMPTY_COMMENT);
    setErrors({});
    setModal('add');
  };

  const openEdit = useStableCallback((row) => {
    setForm({
      id: row.id,
      col_name: str(row.col_name),
      col_comment: str(row.col_comment),
      col_unit: str(row.col_unit),
      sort_order: str(row.sort_order),
    });
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    if (!form.col_name.trim()) {
      setErrors({ col_name: '컬럼명을 입력해주세요.' });
      return;
    }
    const body = {
      fac_code: selected.fac_code,
      col_name: form.col_name.trim(),
      col_comment: form.col_comment.trim(),
      col_unit: form.col_unit.trim(),
      sort_order: form.sort_order === '' ? null : form.sort_order,
    };
    setSaving(true);
    try {
      const msg = modal === 'add'
        ? await mstPatternApi.comment.insert(body)
        : await mstPatternApi.comment.update({ ...body, id: form.id });
      toast.success(msg);
      setModal(null);
      commentList.load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const deleteComment = useStableCallback(async (row) => {
    if (!(await confirm(`[${row.col_name ?? ''}] ${row.col_comment ?? ''}\n코멘트를 삭제하시겠습니까?`))) return;
    try {
      const msg = await mstPatternApi.comment.remove({ id: row.id });
      toast.success(msg);
      commentList.load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  // ===== 표 =====

  const columns = useMemo(() => {
    const cols = [
      { title: 'No', formatter: 'rownum', width: 80, hozAlign: 'center', headerSort: false },
      { title: '패턴코드', field: 'ptrn_code', width: 100, hozAlign: 'center' },
      { title: '설비명', field: 'fac_name', width: 130 },
      { title: '제품명', field: 'prod_name', width: 240, formatter: prodNameFormatter },
      { title: '품번', field: 'prod_no', width: 120 },
      { title: '모델명', field: 'prod_model', width: 100 },
      { title: '재질', field: 'prod_jai', width: 100 },
      { title: '규격', field: 'prod_gyu', width: 100 },
      { title: '상태', field: 'use_yn', width: 80, hozAlign: 'center', formatter: gridFormatters.useYn },
      {
        title: '관리',
        width: 170,
        hozAlign: 'center',
        headerSort: false,
        formatter: gridFormatters.actions((row) => [
          { label: '수정', variant: 'blue', onClick: () => openPatternEdit(row) },
          row.use_yn === 'Y'
            ? { label: '비활성화', variant: 'red', onClick: () => togglePattern(row, 'N') }
            : { label: '활성화', variant: 'blue', onClick: () => togglePattern(row, 'Y') },
        ]),
      },
    ];
    // 행 아무 곳이나 누르면 그 패턴을 고른다(셀 안 버튼은 클릭이 번지지 않는다)
    return cols.map((c) => ({ ...c, cellClick: (e, cell) => selectPattern(cell.getRow().getData()) }));
  }, [togglePattern, selectPattern, openPatternEdit]);

  const commentColumns = useMemo(() => [
    { title: 'No', formatter: 'rownum', width: 80, hozAlign: 'center', headerSort: false },
    { title: '컬럼명', field: 'col_name', width: 130, formatter: codeChipFormatter },
    { title: '항목명', field: 'col_comment', width: 200, formatter: commentNameFormatter },
    { title: '단위', field: 'col_unit', width: 120, hozAlign: 'center' },
    { title: '정렬순서', field: 'sort_order', width: 120, hozAlign: 'center' },
    {
      title: '관리',
      width: 180,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions(() => [
        { label: '수정', variant: 'blue', onClick: openEdit },
        { label: '삭제', variant: 'red', onClick: deleteComment },
      ]),
    },
  ], [openEdit, deleteComment]);

  const filterFields = [
    {
      name: 'facCode',
      label: '설비',
      type: 'select',
      options: [
        { value: '', label: '전체' },
        ...facList.map((f) => ({
          value: String(f.fac_code),
          label: `${f.fac_name ?? ''}${f.fac_no ? ` (${f.fac_no})` : ''}`,
        })),
      ],
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '제품명 · 품번 · 설비명 검색' },
  ];

  const commentRows = selected ? commentList.rows : [];

  return (
    <Page>
      <PageHeader
        desc="bot_mst_pattern · 작업표준패턴 조회 및 관리 · 패턴을 고르면 온도·CP·속도 알람에 쓰는 기준 범위(하한·상한)를 봅니다"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={() => setPatternModal({ mode: 'add' })}>
              <IconPlus size={15} />패턴 추가
            </button>
          </>
        )}
      />

      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={load}
        right={<span className="ui-count-badge">전체 {rows.length.toLocaleString()}건</span>}
      />

      <div className="ptrn-split">
        <Panel
          title="패턴 목록"
          count={rows.length}
          actions={(
            <>
              <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red" onClick={() => bulkToggle('N')}>
                일괄 비활성화
              </button>
              <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue" onClick={() => bulkToggle('Y')}>
                일괄 활성화
              </button>
            </>
          )}
        >
          <DataGrid
            ref={gridRef}
            columns={columns}
            data={rows}
            loading={loading}
            selectable
            options={gridOptions}
            onRowDblClick={openPatternEdit}
          />
        </Panel>

        <Panel
          actions={(
            <>
              <span className="ptrn-tabs" role="tablist">
                {[['range', '기준 범위'], ['comment', '패턴 코멘트']].map(([k, label]) => (
                  <button key={k} type="button" role="tab" aria-selected={rightTab === k}
                    className={`ptrn-tab${rightTab === k ? ' is-on' : ''}`} onClick={() => setRightTab(k)}>{label}</button>
                ))}
              </span>
              <span className={`ptrn-selected${selected ? '' : ' is-empty'}`}>
                {selected
                  ? `[${selected.ptrn_code ?? ''}] ${selected.fac_name || '—'} / ${selected.prod_name || '—'}`
                  : '← 패턴을 선택하세요'}
              </span>
              {rightTab === 'comment' && <span className="ui-panel-count">총 {commentRows.length.toLocaleString()}건</span>}
              {rightTab === 'comment' && selected && (
                <button type="button" className="ui-btn ui-btn-sm ptrn-btn-green" onClick={openAdd}>
                  <IconPlus size={13} />코멘트 추가
                </button>
              )}
            </>
          )}
        >
          {rightTab === 'range' && <PatternRangePanel pattern={selected} />}
          {rightTab === 'comment' && (
          <DataGrid
            columns={commentColumns}
            data={commentRows}
            loading={commentList.loading}
            placeholder="코멘트가 없습니다. [+ 코멘트 추가] 버튼으로 추가하세요"
            onRowDblClick={openEdit}
          />
          )}
        </Panel>
      </div>

      <PatternEditModal
        open={patternModal !== null}
        mode={patternModal?.mode}
        patternId={patternModal?.id}
        facList={facList}
        onClose={() => setPatternModal(null)}
        onSaved={load}
      />

      <Modal
        open={modal !== null}
        title={modal === 'add' ? '코멘트 추가' : '코멘트 수정'}
        width={420}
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
        <FormField
          label="컬럼명 (예: ptrn_val_001)"
          required
          error={errors.col_name}
          hint={modal === 'edit' ? '컬럼명은 수정할 수 없습니다.' : undefined}
        >
          <input
            type="text"
            value={form.col_name}
            placeholder="ptrn_val_001"
            disabled={modal === 'edit'}
            onChange={(e) => setField('col_name', e.target.value)}
          />
        </FormField>
        <FormField label="항목명">
          <input
            type="text"
            value={form.col_comment}
            placeholder="예: 퀜칭1존, 승온구간"
            onChange={(e) => setField('col_comment', e.target.value)}
          />
        </FormField>
        <FormGrid>
          <FormField label="단위">
            <input
              type="text"
              value={form.col_unit}
              placeholder="예: ℃, 분"
              onChange={(e) => setField('col_unit', e.target.value)}
            />
          </FormField>
          <FormField label="정렬순서">
            <input
              type="number"
              value={form.sort_order}
              placeholder="숫자"
              onChange={(e) => setField('sort_order', e.target.value)}
            />
          </FormField>
        </FormGrid>
      </Modal>
    </Page>
  );
}
