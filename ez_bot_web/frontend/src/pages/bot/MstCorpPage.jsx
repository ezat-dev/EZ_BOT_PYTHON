import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstCorpApi from '../../api/bot/mstCorpApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';

/**
 * 거래처 관리 — ez_bot mst_corp.jsp를 옮긴 것(bot_mst_corp).
 *
 * 삭제는 없고 활성/비활성 토글만 있다(/save/Q_D가 use_yn만 바꾼다).
 * 원본의 "일괄 활성화/비활성화" 버튼은 함수(bulkToggle)가 정의되지 않은 미완성 기능이라,
 * 알람 마스터와 같이 체크한 행마다 같은 토글 API를 불러 채웠다.
 */

const EMPTY_FORM = {
  id: null,
  corp_val_001: '', // 거래처명
  corp_val_002: '', // 약칭
  corp_val_004: '', // 사업자번호
  corp_val_005: '', // 대표자명
  corp_val_006: '', // 업태
  corp_val_007: '', // 업종
  corp_val_009: '', // 전화번호
  corp_val_011: '', // 휴대폰
  corp_val_013: '', // 주소
  corp_val_017: '', // 거래처구분
  corp_val_018: '', // 거래시작일(YYYY-MM-DD)
  corp_val_023: '', // 비고
  use_yn: 'Y',
};

const TEXT_KEYS = Object.keys(EMPTY_FORM).filter((k) => k !== 'id' && k !== 'use_yn' && k !== 'corp_val_018');

/** 날짜 값 → 'YYYY-MM-DD'. 시간대가 붙은 값(UTC)은 현지 날짜로 바꾼다. */
function toDateStr(v) {
  if (v == null || v === '') return '';
  return formatDateTime(v).slice(0, 10);
}

export default function MstCorpPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ corpGubn: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstCorpApi.list(filters));
  const [gubnOptions, setGubnOptions] = useState([]);

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    mstCorpApi.gubnList()
      .then((list) => setGubnOptions((list ?? []).map((r) => r.corp_val_017).filter(Boolean)))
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
    const next = { ...EMPTY_FORM, id: row.id, use_yn: row.use_yn ?? 'Y' };
    TEXT_KEYS.forEach((k) => { next[k] = row[k] ?? ''; });
    next.corp_val_018 = toDateStr(row.corp_val_018);
    setForm(next);
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    if (!form.corp_val_001.trim()) {
      setErrors({ corp_val_001: '거래처명을 입력해주세요.' });
      return;
    }
    // 원본과 같은 모양: 문자열은 trim, 거래시작일은 비어 있으면 null
    const body = { id: form.id || null, use_yn: form.use_yn };
    TEXT_KEYS.forEach((k) => { body[k] = String(form[k] ?? '').trim(); });
    body.corp_val_018 = form.corp_val_018 || null;

    setSaving(true);
    try {
      const msg = modal === 'add' ? await mstCorpApi.insert(body) : await mstCorpApi.update(body);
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
    if (!(await confirm(`[${row.corp_val_001 ?? ''}]\n${label} 하시겠습니까?`))) return;
    try {
      await mstCorpApi.remove({ id: row.id, use_yn: useYn });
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
      targets.map((r) => mstCorpApi.remove({ id: r.id, use_yn: useYn })),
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
    { title: '거래처명', field: 'corp_val_001', width: 180, formatter: gridFormatters.bold },
    { title: '약칭', field: 'corp_val_002', width: 180 },
    { title: '사업자번호', field: 'corp_val_004', width: 130 },
    { title: '대표자', field: 'corp_val_005', width: 100 },
    { title: '전화번호', field: 'corp_val_009', width: 130 },
    { title: '구분', field: 'corp_val_017', width: 90 },
    { title: '담당자', field: 'corp_val_015', width: 120 },
    {
      title: '거래시작일',
      field: 'corp_val_018',
      width: 140,
      hozAlign: 'center',
      formatter: (cell) => toDateStr(cell.getValue()) || '—',
    },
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
      name: 'corpGubn',
      label: '거래처구분',
      type: 'select',
      options: [{ value: '', label: '전체' }, ...gubnOptions.map((g) => ({ value: g, label: g }))],
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '거래처명 · 사업자번호 · 대표자 검색', width: 260 },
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
        desc="bot_mst_corp · 거래처 조회 및 관리"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}>
              <IconPlus size={15} />거래처 추가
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
        title="거래처 목록"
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
        title={modal === 'add' ? '거래처 추가' : '거래처 수정'}
        onClose={() => setModal(null)}
        busy={saving}
        width={560}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormGrid>
          <FormField label="거래처명" required error={errors.corp_val_001}>{input('corp_val_001', '거래처명')}</FormField>
          <FormField label="거래처명(약칭)">{input('corp_val_002', '약칭')}</FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="사업자번호">{input('corp_val_004', '000-00-00000')}</FormField>
          <FormField label="대표자명">{input('corp_val_005', '대표자명')}</FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="업태">{input('corp_val_006', '업태')}</FormField>
          <FormField label="업종">{input('corp_val_007', '업종')}</FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="전화번호">{input('corp_val_009', '031-000-0000')}</FormField>
          <FormField label="휴대폰">{input('corp_val_011', '010-0000-0000')}</FormField>
        </FormGrid>
        <FormField label="주소">{input('corp_val_013', '주소')}</FormField>
        <FormGrid>
          <FormField label="거래처구분">{input('corp_val_017', '구분')}</FormField>
          <FormField label="거래시작일">{input('corp_val_018', '', 'date')}</FormField>
        </FormGrid>
        <FormField label="비고">{input('corp_val_023', '비고')}</FormField>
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
