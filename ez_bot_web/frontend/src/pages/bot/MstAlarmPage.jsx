import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import mstAlarmApi from '../../api/bot/mstAlarmApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid, FormSection } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import FacilitySelect from '../../components/bot/FacilitySelect';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';

/**
 * 알람 마스터 관리 — ez_bot mst_alarm.jsp를 옮긴 것(bot_mst_alarm, 설비별 알람코드 ↔ 알람명).
 *
 * 삭제는 없고 활성/비활성 토글만 있다(/save/Q_D가 use_yn만 바꾼다).
 * 원본의 "일괄 활성화/비활성화" 버튼은 함수가 비어 있던 미완성 기능이라, 여기서는
 * 체크한 행마다 같은 토글 API를 불러 채웠다(서버에 일괄 API를 따로 만들지 않았다).
 */

const EMPTY_FORM = { id: null, fac_code: '', alarm_cd: '', alarm_nm: '', use_yn: 'Y' };

export default function MstAlarmPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);

  // 상태 기본값 '활성' — 원본 필터와 같다
  const [filters, setFilters] = useState({ facCode: '', useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstAlarmApi.list(filters));

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load();
  }, [load]);

  // ===== 등록/수정 모달 =====

  const openAdd = () => {
    setForm(EMPTY_FORM);
    setErrors({});
    setModal('add');
  };

  const openEdit = useStableCallback((row) => {
    setForm({
      id: row.id,
      fac_code: row.fac_code ?? '',
      alarm_cd: row.alarm_cd ?? '',
      alarm_nm: row.alarm_nm ?? '',
      use_yn: row.use_yn ?? 'Y',
    });
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const validate = () => {
    const next = {};
    if (!form.fac_code) next.fac_code = '설비를 선택해주세요.';
    if (!form.alarm_cd.trim()) next.alarm_cd = '알람코드를 입력해주세요.';
    if (!form.alarm_nm.trim()) next.alarm_nm = '알람명을 입력해주세요.';
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const save = async () => {
    if (!validate()) return;
    const body = {
      fac_code: form.fac_code,
      alarm_cd: form.alarm_cd.trim(),
      alarm_nm: form.alarm_nm.trim(),
    };
    setSaving(true);
    try {
      const msg = modal === 'add'
        ? await mstAlarmApi.insert(body)
        : await mstAlarmApi.update({ ...body, id: form.id, use_yn: form.use_yn });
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
    if (!(await confirm(`[${row.alarm_cd}] ${row.alarm_nm}\n${label} 하시겠습니까?`))) return;
    try {
      await mstAlarmApi.remove({ id: row.id, use_yn: useYn });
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
      targets.map((r) => mstAlarmApi.remove({ id: r.id, use_yn: useYn })),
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
    { title: '설비', field: 'fac_code', width: 130 },
    { title: '알람코드', field: 'alarm_cd', width: 150, formatter: gridFormatters.bold },
    { title: '알람명', field: 'alarm_nm', widthGrow: 2, minWidth: 200 },
    { title: '상태', field: 'use_yn', width: 90, hozAlign: 'center', formatter: gridFormatters.useYn },
    { title: '최근수정', field: 'updated_at', width: 170, hozAlign: 'center', formatter: gridFormatters.dateTime },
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
      name: 'facCode',
      label: '설비',
      render: (value, setValue) => <FacilitySelect value={value} onChange={setValue} emptyLabel="전체" />,
    },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '알람코드 · 알람명 검색' },
  ];

  return (
    <Page>
      <PageHeader
        desc="bot_mst_alarm · 설비별 알람코드-알람명 매핑 조회 및 관리"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}>
              <IconRefresh size={15} />새로고침
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}>
              <IconPlus size={15} />알람 추가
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
        title="알람 목록"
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
        title={modal === 'add' ? '알람 추가' : '알람 수정'}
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
        <FormSection>기본정보</FormSection>
        <FormField label="설비" required error={errors.fac_code}>
          <FacilitySelect value={form.fac_code} onChange={(v) => setField('fac_code', v)} emptyLabel="선택" />
        </FormField>
        <FormGrid>
          <FormField label="알람코드" required error={errors.alarm_cd}>
            <input
              type="text"
              value={form.alarm_cd}
              placeholder="예: AL9759"
              onChange={(e) => setField('alarm_cd', e.target.value)}
            />
          </FormField>
          <FormField label="알람명" required error={errors.alarm_nm}>
            <input
              type="text"
              value={form.alarm_nm}
              placeholder="예: 침탄1실 온도 저하"
              onChange={(e) => setField('alarm_nm', e.target.value)}
            />
          </FormField>
        </FormGrid>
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
