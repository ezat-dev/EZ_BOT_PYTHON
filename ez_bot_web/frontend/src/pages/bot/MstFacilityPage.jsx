import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstFacilityApi from '../../api/bot/mstFacilityApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { refreshFacilities } from '../../components/bot/FacilitySelect';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';
import useBulkUseYnToggle from '../../hooks/bot/useBulkUseYnToggle';
import './MstFacilityPage.css';

/**
 * 설비 관리 — ez_bot mst_facility.jsp를 옮긴 것(bot_mst_facility + bot_mst_facility_comment).
 *
 * 왼쪽: 설비 목록(활성/비활성 토글, 일괄 토글). 행을 누르면 오른쪽에 그 설비의 상세 스펙이 나온다.
 * 오른쪽: 설비 상세 스펙(항목명/값/단위) 추가·수정·삭제(논리삭제).
 * 설비를 저장·토글하면 다른 화면의 설비 드롭다운도 새 목록을 받도록 refreshFacilities()를 부른다.
 *
 * 원본과 다른 점: 스펙 "수정"이 원본 서버에서는 아무것도 바꾸지 않았다(/comment/save/Q_U가 등록 함수를
 * 불렀다) — 서버 쪽을 고쳐 실제로 수정된다.
 */

const EMPTY_FAC = { id: null, fac_code: '', fac_name: '', fac_type: '', fac_no: '', sort_order: '', use_yn: 'Y' };
const EMPTY_SPEC = { id: null, col_comment: '', col_value: '', col_unit: '', sort_order: '' };

const str = (v) => (v == null ? '' : String(v));

function codeChipFormatter(cell) {
  const span = document.createElement('span');
  span.className = 'fac-code-chip';
  span.textContent = cell.getValue() ?? '';
  return span;
}

/** 등록일 — 원본처럼 분까지만(YYYY-MM-DD HH:mm), 시각은 현지 시각으로 바꿔서 */
function createdAtFormatter(cell) {
  const v = cell.getValue();
  if (v == null || v === '') return '—';
  return formatDateTime(v).slice(0, 16);
}

export default function MstFacilityPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const facGridRef = useRef(null);

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ facType: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstFacilityApi.list(filters));
  const [typeList, setTypeList] = useState([]);

  // 선택한 설비 → 오른쪽 상세 스펙
  const [selectedFac, setSelectedFac] = useState(null);
  const selectedIdRef = useRef(null);
  const specList = useBotList(() => (selectedFac ? mstFacilityApi.comment.list({ facCode: selectedFac.fac_code }) : []));

  const [facModal, setFacModal] = useState(null); // null | 'add' | 'edit'
  const [facForm, setFacForm] = useState(EMPTY_FAC);
  const [facErrors, setFacErrors] = useState({});
  const [specModal, setSpecModal] = useState(null); // null | 'add' | 'edit'
  const [specForm, setSpecForm] = useState(EMPTY_SPEC);
  const [specErrors, setSpecErrors] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load();
    mstFacilityApi.typeList()
      .then((data) => setTypeList((data ?? []).map((r) => r.fac_type).filter(Boolean)))
      .catch((e) => toast.error(getErrorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  useEffect(() => {
    if (selectedFac) specList.load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedFac]);

  // ===== 설비 행 선택 =====

  const selectFacility = useStableCallback((row) => {
    selectedIdRef.current = row.id;
    setSelectedFac(row);
    const table = facGridRef.current?.getTable();
    table?.getRows().forEach((r) => {
      r.getElement().classList.toggle('fac-row-selected', r.getData().id === row.id);
    });
  });

  // 표를 다시 그려도(조회) 선택 표시가 남게 한다. 표를 만들 때 한 번만 읽히므로 고정 객체로 둔다.
  const facGridOptions = useMemo(() => ({
    rowFormatter: (row) => {
      row.getElement().classList.toggle('fac-row-selected', row.getData().id === selectedIdRef.current);
    },
  }), []);

  // ===== 설비 모달 =====

  const openFacAdd = () => {
    // 정렬순서 자동 채우기 — 지금 목록의 최댓값 + 1 (처음이면 1부터)
    const maxOrder = rows.reduce((max, r) => {
      const v = parseInt(r.sort_order, 10);
      return Number.isNaN(v) ? max : Math.max(max, v);
    }, 0);
    setFacForm({ ...EMPTY_FAC, sort_order: String(maxOrder + 1) });
    setFacErrors({});
    setFacModal('add');
  };

  const openFacEdit = useStableCallback((row) => {
    setFacForm({
      id: row.id,
      fac_code: str(row.fac_code),
      fac_name: str(row.fac_name),
      fac_type: str(row.fac_type),
      fac_no: str(row.fac_no),
      sort_order: str(row.sort_order),
      use_yn: row.use_yn ?? 'Y',
    });
    setFacErrors({});
    setFacModal('edit');
  });

  const setFacField = (name, value) => {
    setFacForm((f) => ({ ...f, [name]: value }));
    if (facErrors[name]) setFacErrors((e) => ({ ...e, [name]: undefined }));
  };

  const saveFacility = async () => {
    // 2026-12-22: 등록 때 설비코드를 보내지 않아 저장이 막히던 문제 — 등록에서만 입력, 수정에서는 못 바꾼다(다른 표가 이 코드로 연결됨)
    const code = facForm.fac_code.trim().toUpperCase();
    const errs = {};
    if (facModal === 'add') {
      if (!code) errs.fac_code = '설비코드를 입력해주세요.';
      else if (!/^[A-Z0-9][A-Z0-9_-]{0,49}$/.test(code)) errs.fac_code = '영문·숫자·-·_ 로 50자 이내 (예: BATCH-02)';
    }
    if (!facForm.fac_name.trim()) errs.fac_name = '설비명을 입력해주세요.';
    if (Object.keys(errs).length) {
      setFacErrors(errs);
      return;
    }
    const body = {
      ...(facModal === 'add' ? { fac_code: code } : {}),
      fac_name: facForm.fac_name.trim(),
      fac_type: facForm.fac_type.trim(),
      fac_no: facForm.fac_no.trim(),
      sort_order: facForm.sort_order === '' ? null : facForm.sort_order,
    };
    setSaving(true);
    try {
      const msg = facModal === 'add'
        ? await mstFacilityApi.insert(body)
        : await mstFacilityApi.update({ ...body, id: facForm.id, use_yn: facForm.use_yn });
      refreshFacilities();
      toast.success(msg);
      setFacModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 설비 활성/비활성 =====

  const toggleFacility = useStableCallback(async (row, useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    if (!(await confirm(`${row.fac_name ?? ''}\n${label} 하시겠습니까?`))) return;
    try {
      await mstFacilityApi.remove({ id: row.id, use_yn: useYn });
      refreshFacilities();
      toast.success(`${label} 완료`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const bulkToggle = useBulkUseYnToggle(
    facGridRef,
    (row, useYn) => mstFacilityApi.remove({ id: row.id, use_yn: useYn }),
    () => {
      refreshFacilities();
      load();
    },
  );

  // ===== 스펙(코멘트) =====

  const openSpecAdd = () => {
    if (!selectedFac) {
      toast.info('설비를 먼저 선택해주세요.');
      return;
    }
    setSpecForm(EMPTY_SPEC);
    setSpecErrors({});
    setSpecModal('add');
  };

  const openSpecEdit = useStableCallback((row) => {
    setSpecForm({
      id: row.id,
      col_comment: str(row.col_comment),
      col_value: str(row.col_value),
      col_unit: str(row.col_unit),
      sort_order: str(row.sort_order),
    });
    setSpecErrors({});
    setSpecModal('edit');
  });

  const setSpecField = (name, value) => {
    setSpecForm((f) => ({ ...f, [name]: value }));
    if (specErrors[name]) setSpecErrors((e) => ({ ...e, [name]: undefined }));
  };

  const saveSpec = async () => {
    if (!specForm.col_comment.trim()) {
      setSpecErrors({ col_comment: '항목명을 입력해주세요.' });
      return;
    }
    const body = {
      fac_code: selectedFac.fac_code,
      col_comment: specForm.col_comment.trim(),
      col_value: specForm.col_value.trim(),
      col_unit: specForm.col_unit.trim(),
      sort_order: specForm.sort_order === '' ? null : specForm.sort_order,
    };
    setSaving(true);
    try {
      const msg = specModal === 'add'
        ? await mstFacilityApi.comment.insert(body)
        : await mstFacilityApi.comment.update({ ...body, id: specForm.id });
      toast.success(msg);
      setSpecModal(null);
      specList.load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const deleteSpec = useStableCallback(async (row) => {
    if (!(await confirm(`[${row.col_comment ?? ''}]\n스펙 항목을 삭제하시겠습니까?`))) return;
    try {
      const msg = await mstFacilityApi.comment.remove({ id: row.id });
      toast.success(msg);
      specList.load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  // ===== 표 =====

  const facColumns = useMemo(() => {
    const cols = [
      { title: 'No', formatter: 'rownum', width: 44, hozAlign: 'center', headerSort: false },
      // 2026-12-08 표가 패널 오른쪽에서 잘리던 것 — 고정 폭을 줄이고 이름 칸은 남는 폭을 나눠 쓴다
      { title: '설비코드', field: 'fac_code', width: 100 },
      { title: '설비명', field: 'fac_name', widthGrow: 2, minWidth: 110, formatter: gridFormatters.bold },
      { title: '설비유형', field: 'fac_type', width: 90 },
      { title: '설비번호', field: 'fac_no', width: 86 },
      { title: '정렬순서', field: 'sort_order', width: 80, hozAlign: 'center' },
      { title: '등록일', field: 'created_at', width: 120, formatter: createdAtFormatter },
      { title: '상태', field: 'use_yn', width: 64, hozAlign: 'center', formatter: gridFormatters.useYn },
      {
        title: '관리',
        width: 140,
        hozAlign: 'center',
        headerSort: false,
        formatter: gridFormatters.actions((row) => [
          { label: '수정', variant: 'blue', onClick: openFacEdit },
          row.use_yn === 'Y'
            ? { label: '비활성화', variant: 'red', onClick: () => toggleFacility(row, 'N') }
            : { label: '활성화', variant: 'blue', onClick: () => toggleFacility(row, 'Y') },
        ]),
      },
    ];
    // 행 아무 곳이나 누르면 그 설비를 고른다(셀 안 버튼은 클릭이 번지지 않는다)
    return cols.map((c) => ({ ...c, cellClick: (e, cell) => selectFacility(cell.getRow().getData()) }));
  }, [openFacEdit, toggleFacility, selectFacility]);

  const specColumns = useMemo(() => [
    { title: 'No', formatter: 'rownum', width: 44, hozAlign: 'center', headerSort: false },
    { title: '컬럼명', field: 'col_name', widthGrow: 1, minWidth: 90, formatter: codeChipFormatter },
    { title: '항목명', field: 'col_comment', widthGrow: 2, minWidth: 84, formatter: gridFormatters.bold },
    { title: '값', field: 'col_value', widthGrow: 1, minWidth: 62 },
    { title: '단위', field: 'col_unit', width: 56 },
    { title: '정렬순서', field: 'sort_order', width: 80, hozAlign: 'center' },
    {
      title: '관리',
      width: 100,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions(() => [
        { label: '수정', variant: 'blue', onClick: openSpecEdit },
        { label: '삭제', variant: 'red', onClick: deleteSpec },
      ]),
    },
  ], [openSpecEdit, deleteSpec]);

  const filterFields = [
    {
      name: 'facType',
      label: '설비유형',
      type: 'select',
      options: [{ value: '', label: '전체' }, ...typeList.map((t) => ({ value: t, label: t }))],
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '설비명 · 설비번호 · 유형 검색' },
  ];

  const specRows = selectedFac ? specList.rows : [];

  return (
    <Page>
      <PageHeader
        desc="bot_mst_facility · 설비 조회 및 관리"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openFacAdd}>
              <IconPlus size={15} />설비 추가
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

      <div className="fac-split">
        <Panel
          title="설비 목록"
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
            ref={facGridRef}
            columns={facColumns}
            data={rows}
            loading={loading}
            selectable
            options={facGridOptions}
            onRowDblClick={openFacEdit}
          />
        </Panel>

        <Panel
          title="설비 상세 스펙"
          actions={(
            <>
              <span className={`fac-selected${selectedFac ? '' : ' is-empty'}`}>
                {selectedFac
                  ? `${selectedFac.fac_name ?? ''}${selectedFac.fac_no ? ` (${selectedFac.fac_no})` : ''}`
                  : '← 설비를 선택하세요'}
              </span>
              <span className="ui-panel-count">총 {specRows.length.toLocaleString()}건</span>
              {selectedFac && (
                <button type="button" className="ui-btn ui-btn-sm fac-btn-green" onClick={openSpecAdd}>
                  <IconPlus size={13} />스펙 추가
                </button>
              )}
            </>
          )}
        >
          <DataGrid
            columns={specColumns}
            data={specRows}
            loading={specList.loading}
            placeholder="스펙 항목이 없습니다. [+ 스펙 추가] 버튼으로 추가하세요"
            onRowDblClick={openSpecEdit}
          />
        </Panel>
      </div>

      {/* 설비 추가/수정 */}
      <Modal
        open={facModal !== null}
        title={facModal === 'add' ? '설비 추가' : '설비 수정'}
        onClose={() => setFacModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setFacModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={saveFacility} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormField label="설비코드" required={facModal === 'add'} error={facErrors.fac_code}>
          <input
            type="text"
            value={facForm.fac_code}
            placeholder="예: BATCH-02"
            maxLength={50}
            disabled={facModal !== 'add'}
            title={facModal !== 'add' ? 'PLC 연결·MES 매핑 등이 이 코드로 연결되어 있어 바꿀 수 없습니다.' : undefined}
            onChange={(e) => setFacField('fac_code', e.target.value.toUpperCase())}
          />
        </FormField>
        <FormField label="설비명" required error={facErrors.fac_name}>
          <input
            type="text"
            value={facForm.fac_name}
            placeholder="예: 열처리로"
            onChange={(e) => setFacField('fac_name', e.target.value)}
          />
        </FormField>
        <FormGrid>
          <FormField label="설비유형">
            <input
              type="text"
              value={facForm.fac_type}
              placeholder="예: MBF, 진공로"
              onChange={(e) => setFacField('fac_type', e.target.value)}
            />
          </FormField>
          <FormField label="설비번호">
            <input
              type="text"
              value={facForm.fac_no}
              placeholder="예: 1호기, 2호기"
              onChange={(e) => setFacField('fac_no', e.target.value)}
            />
          </FormField>
        </FormGrid>
        <FormField label="정렬순서">
          <input
            type="number"
            value={facForm.sort_order}
            placeholder="숫자 입력"
            onChange={(e) => setFacField('sort_order', e.target.value)}
          />
        </FormField>
        {facModal === 'edit' && (
          <FormField label="사용여부">
            <select value={facForm.use_yn} onChange={(e) => setFacField('use_yn', e.target.value)}>
              <option value="Y">활성</option>
              <option value="N">비활성</option>
            </select>
          </FormField>
        )}
      </Modal>

      {/* 스펙 추가/수정 */}
      <Modal
        open={specModal !== null}
        title={specModal === 'add' ? '스펙 추가' : '스펙 수정'}
        onClose={() => setSpecModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setSpecModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={saveSpec} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormField label="항목명" required error={specErrors.col_comment}>
          <input
            type="text"
            value={specForm.col_comment}
            placeholder="예: 용량, 최대온도, 작업구역"
            onChange={(e) => setSpecField('col_comment', e.target.value)}
          />
        </FormField>
        <FormGrid>
          <FormField label="값">
            <input
              type="text"
              value={specForm.col_value}
              placeholder="예: 700, 1200"
              onChange={(e) => setSpecField('col_value', e.target.value)}
            />
          </FormField>
          <FormField label="단위">
            <input
              type="text"
              value={specForm.col_unit}
              placeholder="예: kg/hr, ℃"
              onChange={(e) => setSpecField('col_unit', e.target.value)}
            />
          </FormField>
        </FormGrid>
        <FormField label="정렬순서">
          <input
            type="number"
            value={specForm.sort_order}
            placeholder="숫자 입력"
            onChange={(e) => setSpecField('sort_order', e.target.value)}
          />
        </FormField>
      </Modal>
    </Page>
  );
}
