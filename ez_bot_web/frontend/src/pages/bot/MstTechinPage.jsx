import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstTechinApi from '../../api/bot/mstTechinApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';

/**
 * 기술정보(설비기준) 관리 — ez_bot mst_techin.jsp를 옮긴 것(bot_mst_techin).
 *
 * 기술번호(tech_no)는 등록할 때만 입력하고 수정할 때는 잠근다(서버 수정 쿼리도 tech_no를 바꾸지 않는다).
 * 삭제는 없고 활성/비활성 토글만 있다(/save/Q_D가 use_yn만 바꾼다).
 * 원본의 "일괄 활성화/비활성화" 버튼은 함수(bulkToggle)가 정의되지 않은 미완성 기능이라,
 * 알람 마스터와 같이 체크한 행마다 같은 토글 API를 불러 채웠다.
 */

const EMPTY_FORM = {
  id: null,
  tech_no: '', // 기술번호
  techin_val_001: '', // 기술루트
  techin_val_002: '', // 열처리종류
  techin_val_003: '', // 기술내용
  use_yn: 'Y',
};

export default function MstTechinPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ techHt: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstTechinApi.list(filters));
  const [htOptions, setHtOptions] = useState([]);

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    mstTechinApi.htList()
      .then((list) => setHtOptions((list ?? []).map((r) => r.techin_val_002).filter(Boolean)))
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
    setForm({
      id: row.id,
      tech_no: row.tech_no ?? '',
      techin_val_001: row.techin_val_001 ?? '',
      techin_val_002: row.techin_val_002 ?? '',
      techin_val_003: row.techin_val_003 ?? '',
      use_yn: row.use_yn ?? 'Y',
    });
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    if (!form.tech_no.trim()) {
      setErrors({ tech_no: '기술번호를 입력해주세요.' });
      return;
    }
    const body = {
      id: form.id || null,
      tech_no: form.tech_no.trim(),
      techin_val_001: form.techin_val_001.trim(),
      techin_val_002: form.techin_val_002.trim(),
      techin_val_003: form.techin_val_003.trim(),
      use_yn: form.use_yn,
    };
    setSaving(true);
    try {
      const msg = modal === 'add' ? await mstTechinApi.insert(body) : await mstTechinApi.update(body);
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
    if (!(await confirm(`[${row.tech_no ?? ''}]\n${label} 하시겠습니까?`))) return;
    try {
      await mstTechinApi.remove({ id: row.id, use_yn: useYn });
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
      targets.map((r) => mstTechinApi.remove({ id: r.id, use_yn: useYn })),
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
    { title: '기술번호', field: 'tech_no', width: 120, formatter: gridFormatters.bold },
    { title: '기술루트', field: 'techin_val_001', width: 110 },
    { title: '열처리종류', field: 'techin_val_002', width: 150 },
    { title: '기술내용', field: 'techin_val_003', widthGrow: 2, minWidth: 200 },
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
      name: 'techHt',
      label: '열처리종류',
      type: 'select',
      options: [{ value: '', label: '전체' }, ...htOptions.map((h) => ({ value: h, label: h }))],
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '기술번호 · 열처리종류 · 기술내용 검색', width: 260 },
  ];

  return (
    <Page>
      <PageHeader
        desc="bot_mst_techin · 기술정보 조회 및 관리"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}>
              <IconPlus size={15} />기술정보 추가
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
        title="기술정보 목록"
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
        title={modal === 'add' ? '기술정보 추가' : '기술정보 수정'}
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
          <FormField label="기술번호" required error={errors.tech_no} hint={modal === 'edit' ? '기술번호는 수정할 수 없습니다.' : undefined}>
            <input
              type="text"
              value={form.tech_no}
              placeholder="기술번호"
              disabled={modal === 'edit'}
              onChange={(e) => setField('tech_no', e.target.value)}
            />
          </FormField>
          <FormField label="기술루트">
            <input
              type="text"
              value={form.techin_val_001}
              placeholder="기술루트"
              onChange={(e) => setField('techin_val_001', e.target.value)}
            />
          </FormField>
        </FormGrid>
        <FormField label="열처리종류">
          <input
            type="text"
            value={form.techin_val_002}
            placeholder="예: 가스침탄, 질화"
            onChange={(e) => setField('techin_val_002', e.target.value)}
          />
        </FormField>
        <FormField label="기술내용">
          <input
            type="text"
            value={form.techin_val_003}
            placeholder="기술내용"
            onChange={(e) => setField('techin_val_003', e.target.value)}
          />
        </FormField>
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
