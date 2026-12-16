import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstProductApi from '../../api/bot/mstProductApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid, FormSection } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';

/**
 * 제품 관리 — ez_bot mst_product.jsp를 옮긴 것(bot_mst_product).
 *
 * 삭제는 없고 활성/비활성 토글만 있다(/save/Q_D가 use_yn만 바꾼다).
 * 원본의 "일괄 활성화/비활성화" 버튼은 함수(bulkToggle)가 정의되지 않은 미완성 기능이라,
 * 알람 마스터와 같이 체크한 행마다 같은 토글 API를 불러 채웠다.
 */

const EMPTY_FORM = {
  id: null,
  corp_code: '', // 거래처(드롭다운)
  prd_val_001: '', // 제품명
  prd_val_002: '', // 품번
  prd_val_003: '', // 모델명
  prd_val_004: '', // 규격
  prd_val_005: '', // 재질
  prd_val_007: '', // 제품구분
  prd_val_011: '', // 고객품번
  prd_val_019: '', // 기술번호
  prd_val_020: '', // 패턴
  prd_val_021: '', // 기술순서
  prd_val_017: '', // 단위
  prd_val_018: '', // 단가
  prd_val_014: '', // 등록일(YYYY-MM-DD)
  prd_val_015: '', // 비고
  use_yn: 'Y',
};

const TEXT_KEYS = Object.keys(EMPTY_FORM)
  .filter((k) => !['id', 'use_yn', 'corp_code', 'prd_val_014'].includes(k));

/** 날짜 값 → 'YYYY-MM-DD'. 시간대가 붙은 값(UTC)은 현지 날짜로 바꾼다. */
function toDateStr(v) {
  if (v == null || v === '') return '';
  return formatDateTime(v).slice(0, 10);
}

export default function MstProductPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ corpCode: '', prodGubn: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstProductApi.list(filters));
  const [corpOptions, setCorpOptions] = useState([]); // [{ corp_code, corp_name }]
  const [gubnOptions, setGubnOptions] = useState([]);

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    mstProductApi.corpList()
      .then((list) => setCorpOptions(list ?? []))
      .catch((e) => toast.error(getErrorMessage(e)));
    mstProductApi.gubnList()
      .then((list) => setGubnOptions((list ?? []).map((r) => r.prd_val_007).filter(Boolean)))
      .catch((e) => toast.error(getErrorMessage(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ===== 등록/수정 모달 =====

  const openAdd = () => {
    setForm(EMPTY_FORM);
    setErrors({});
    setModal('add');
  };

  const openEdit = useStableCallback((row) => {
    const next = { ...EMPTY_FORM, id: row.id, use_yn: row.use_yn ?? 'Y', corp_code: row.corp_code ?? '' };
    TEXT_KEYS.forEach((k) => { next[k] = row[k] ?? ''; });
    next.prd_val_014 = toDateStr(row.prd_val_014);
    setForm(next);
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    if (!form.prd_val_001.trim()) {
      setErrors({ prd_val_001: '제품명을 입력해주세요.' });
      return;
    }
    // 원본과 같은 모양: 문자열은 trim, 거래처·등록일은 비어 있으면 null
    const body = { id: form.id || null, corp_code: form.corp_code || null, use_yn: form.use_yn };
    TEXT_KEYS.forEach((k) => { body[k] = String(form[k] ?? '').trim(); });
    body.prd_val_014 = form.prd_val_014 || null;

    setSaving(true);
    try {
      const msg = modal === 'add' ? await mstProductApi.insert(body) : await mstProductApi.update(body);
      toast.success(msg);
      setModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 활성/비활성 =====

  const toggleActive = useStableCallback(async (row, useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    if (!(await confirm(`[${row.prd_val_001 ?? ''}]\n${label} 하시겠습니까?`))) return;
    try {
      await mstProductApi.remove({ id: row.id, use_yn: useYn });
      toast.success(`${label} 완료`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const bulkToggle = async (useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    const selected = gridRef.current?.getSelectedData() ?? [];
    if (selected.length === 0) {
      toast.info('목록에서 체크박스로 행을 먼저 선택해주세요.');
      return;
    }
    const targets = selected.filter((r) => r.use_yn !== useYn);
    if (targets.length === 0) {
      toast.info(`선택한 ${selected.length}건이 이미 모두 ${label} 상태입니다.`);
      return;
    }
    if (!(await confirm(`선택한 ${targets.length}건을 ${label} 하시겠습니까?`))) return;

    const results = await Promise.allSettled(
      targets.map((r) => mstProductApi.remove({ id: r.id, use_yn: useYn })),
    );
    const failed = results.filter((r) => r.status === 'rejected');
    if (failed.length === 0) {
      toast.success(`${targets.length}건 ${label} 완료`);
    } else {
      toast.error(`${targets.length - failed.length}건 성공, ${failed.length}건 실패\n${getErrorMessage(failed[0].reason)}`);
    }
    gridRef.current?.deselectAll();
    load();
  };

  // ===== 표 =====

  const columns = useMemo(() => [
    { title: 'No', formatter: 'rownum', width: 70, hozAlign: 'center', headerSort: false },
    { title: '제품명', field: 'prd_val_001', width: 260, formatter: gridFormatters.bold },
    { title: '거래처', field: 'corp_name', width: 140 },
    { title: '품번', field: 'prd_val_002', width: 160 },
    { title: '모델명', field: 'prd_val_003', width: 120 },
    { title: '규격', field: 'prd_val_004', width: 140 },
    { title: '재질', field: 'prd_val_005', width: 140 },
    { title: '구분', field: 'prd_val_007', width: 90 },
    { title: '기술번호', field: 'prd_val_019', width: 120 },
    { title: '패턴', field: 'prd_val_020', width: 90 },
    { title: '상태', field: 'use_yn', width: 90, hozAlign: 'center', formatter: gridFormatters.useYn },
    {
      title: '관리',
      width: 170,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions((row) => [
        { label: '수정', variant: 'blue', onClick: openEdit },
        row.use_yn === 'Y'
          ? { label: '비활성화', variant: 'red', onClick: () => toggleActive(row, 'N') }
          : { label: '활성화', variant: 'blue', onClick: () => toggleActive(row, 'Y') },
      ]),
    },
  ], [openEdit, toggleActive]);

  const filterFields = [
    {
      name: 'corpCode',
      label: '거래처',
      type: 'select',
      options: [{ value: '', label: '전체' }, ...corpOptions.map((c) => ({ value: c.corp_code, label: c.corp_name }))],
    },
    {
      name: 'prodGubn',
      label: '제품구분',
      type: 'select',
      options: [{ value: '', label: '전체' }, ...gubnOptions.map((g) => ({ value: g, label: g }))],
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '제품명 · 품번 · 모델명 검색', width: 240 },
  ];

  const input = (name, placeholder, type = 'text') => (
    <input
      type={type}
      value={form[name]}
      placeholder={placeholder}
      onChange={(e) => setField(name, e.target.value)}
    />
  );

  return (
    <Page>
      <PageHeader
        desc="bot_mst_product · 제품 조회 및 관리"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}>
              <IconPlus size={15} />제품 추가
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

      <Panel
        title="제품 목록"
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
          onRowDblClick={openEdit}
        />
      </Panel>

      <Modal
        open={modal !== null}
        title={modal === 'add' ? '제품 추가' : '제품 수정'}
        onClose={() => setModal(null)}
        busy={saving}
        width={600}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormSection>기본정보</FormSection>
        <FormGrid>
          <FormField label="제품명" required error={errors.prd_val_001}>{input('prd_val_001', '제품명')}</FormField>
          <FormField label="거래처">
            <select value={form.corp_code} onChange={(e) => setField('corp_code', e.target.value)}>
              <option value="">선택</option>
              {/* 비활성 거래처에 묶인 제품을 열어도 값이 사라지지 않게 목록에 없는 코드는 그대로 하나 보여 준다 */}
              {form.corp_code && !corpOptions.some((c) => c.corp_code === form.corp_code) && (
                <option value={form.corp_code}>{form.corp_code}</option>
              )}
              {corpOptions.map((c) => <option key={c.corp_code} value={c.corp_code}>{c.corp_name}</option>)}
            </select>
          </FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="품번">{input('prd_val_002', '품번')}</FormField>
          <FormField label="모델명">{input('prd_val_003', '모델명')}</FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="규격">{input('prd_val_004', '규격')}</FormField>
          <FormField label="재질">{input('prd_val_005', '재질')}</FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="제품구분">{input('prd_val_007', '제품구분')}</FormField>
          <FormField label="고객품번">{input('prd_val_011', '고객품번')}</FormField>
        </FormGrid>

        <FormSection>기술정보</FormSection>
        <FormGrid cols={3}>
          <FormField label="기술번호">{input('prd_val_019', '기술번호')}</FormField>
          <FormField label="패턴">{input('prd_val_020', '패턴')}</FormField>
          <FormField label="기술순서">{input('prd_val_021', '순서')}</FormField>
        </FormGrid>

        <FormSection>단가/단위</FormSection>
        <FormGrid cols={3}>
          <FormField label="단위">{input('prd_val_017', '단위')}</FormField>
          <FormField label="단가">{input('prd_val_018', '단가')}</FormField>
          <FormField label="등록일">{input('prd_val_014', '', 'date')}</FormField>
        </FormGrid>

        <FormField label="비고">{input('prd_val_015', '비고')}</FormField>
        {modal === 'edit' && (
          <FormField label="사용여부">
            <select value={form.use_yn} onChange={(e) => setField('use_yn', e.target.value)}>
              <option value="Y">활성</option>
              <option value="N">비활성</option>
            </select>
          </FormField>
        )}
      </Modal>
    </Page>
  );
}
