import { useEffect, useMemo, useRef, useState } from 'react';
import { IconDownload, IconPlus, IconUpload } from '@tabler/icons-react';
import admInspectionReportApi from '../../api/bot/admInspectionReportApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import FilterBar from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import FacilitySelect, { useFacilities } from '../../components/bot/FacilitySelect';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';
import './AdmInspectionReportPage.css';

/**
 * 점검보고서 — ez_bot adm_inspection_report.jsp를 옮긴 것(bot_adm_inspection_report).
 *
 * - 목록은 서버가 camelCase(inspectionDate, facCode …)로 주고, 저장은 snake_case(inspection_date …)로 보낸다(원본 그대로).
 * - 여기서 등록/엑셀 업로드한 건은 서버가 source='CHATBOT'으로 고정한다. 삭제는 논리삭제.
 * - 엑셀 다운로드는 지금 조회 조건 그대로, 업로드는 파일을 고르는 즉시 올린다(원본과 같다).
 *   업로드 양식: 1행 헤더, 2행부터 점검일자·설비코드·설비명·점검자·점검내용·이상유무(이상/정상 또는 Y/N)·조치사항.
 * - 표는 원본과 같이 20건씩 페이지를 나눈다.
 */

const EMPTY_FORM = {
  id: null,
  inspection_date: '',
  fac_code: '',
  fac_name: '',
  inspector: '',
  content: '',
  abnormal_yn: 'N',
  action_taken: '',
};

/** 'YYYY-MM-DD'로. 서버가 날짜를 UTC 시각 문자열로 주는 경우도 현지 날짜로 바꿔 받는다. */
function toDate(v) {
  if (v == null || v === '') return '';
  return formatDateTime(v).slice(0, 10);
}

function todayLocal() {
  return toDate(Date.now());
}

function badge(className, text) {
  const span = document.createElement('span');
  span.className = `ui-badge ${className}`;
  span.textContent = text;
  return span;
}

export default function AdmInspectionReportPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const facilities = useFacilities();
  const fileRef = useRef(null);

  const [filters, setFilters] = useState({ startDate: '', endDate: '', facCode: '', searchVal: '' });
  const { rows, loading, load } = useBotList(() => admInspectionReportApi.list(filters));

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState(null); // null | 'upload' | 'download'

  useEffect(() => {
    load();
  }, [load]);

  // ===== 등록/수정 모달 =====

  const openAdd = () => {
    setForm({ ...EMPTY_FORM, inspection_date: todayLocal() });
    setErrors({});
    setModal('add');
  };

  const openEdit = useStableCallback((row) => {
    setForm({
      id: row.id,
      inspection_date: toDate(row.inspectionDate),
      fac_code: row.facCode ?? '',
      fac_name: row.facName ?? '',
      inspector: row.inspector ?? '',
      content: row.content ?? '',
      abnormal_yn: row.abnormalYn === 'Y' ? 'Y' : 'N',
      action_taken: row.actionTaken ?? '',
    });
    setErrors({});
    setModal('edit');
  });

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  const save = async () => {
    if (!form.inspection_date) {
      setErrors({ inspection_date: '점검일자를 입력해주세요.' });
      return;
    }
    // 원본은 설비 셀렉트에 보이는 설비명을 fac_name으로 같이 보냈다. 목록에 없는(미사용) 설비면 기존 이름을 둔다.
    const fac = facilities.find((f) => f.fac_code === form.fac_code);
    const body = {
      id: form.id,
      inspection_date: form.inspection_date,
      fac_code: form.fac_code || null,
      fac_name: form.fac_code ? (fac?.fac_name ?? form.fac_name ?? null) : null,
      inspector: form.inspector.trim(),
      content: form.content.trim(),
      abnormal_yn: form.abnormal_yn,
      action_taken: form.action_taken.trim(),
    };
    setSaving(true);
    try {
      const msg = await admInspectionReportApi.save(body);
      toast.success(msg || '저장되었습니다.');
      setModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 삭제 =====

  const remove = useStableCallback(async (row) => {
    if (!(await confirm('이 점검보고서를 삭제하시겠습니까?'))) return;
    try {
      const msg = await admInspectionReportApi.remove(row.id);
      toast.success(msg || '삭제되었습니다.');
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  // ===== 엑셀 =====

  const downloadExcel = async () => {
    setBusy('download');
    try {
      await admInspectionReportApi.downloadExcel(filters);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  const uploadExcel = async (e) => {
    const input = e.target;
    const file = input.files?.[0];
    if (!file) return;
    setBusy('upload');
    try {
      const msg = await admInspectionReportApi.uploadExcel(file);
      toast.success(msg || '업로드 완료');
      load();
    } catch (err) {
      toast.error(getErrorMessage(err));
    } finally {
      input.value = ''; // 같은 파일을 다시 골라도 onChange가 불리게
      setBusy(null);
    }
  };

  // ===== 표 =====

  const columns = useMemo(() => [
    { title: '점검일자', field: 'inspectionDate', width: 110, formatter: (cell) => toDate(cell.getValue()) },
    { title: '설비', field: 'facName', width: 130 },
    { title: '점검자', field: 'inspector', width: 100 },
    { title: '점검내용', field: 'content', widthGrow: 3 },
    {
      title: '이상유무',
      field: 'abnormalYn',
      width: 90,
      hozAlign: 'center',
      formatter: (cell) => (cell.getValue() === 'Y'
        ? badge('insp-badge-abnormal', '이상')
        : badge('insp-badge-ok', '정상')),
    },
    { title: '조치사항', field: 'actionTaken', widthGrow: 2 },
    {
      title: '출처',
      field: 'source',
      width: 80,
      hozAlign: 'center',
      formatter: (cell) => (cell.getValue() === 'MES'
        ? badge('insp-badge-mes', 'MES')
        : badge('insp-badge-chatbot', '챗봇')),
    },
    {
      title: '관리',
      width: 130,
      hozAlign: 'center',
      headerSort: false,
      formatter: gridFormatters.actions(() => [
        { label: '수정', variant: 'blue', onClick: openEdit },
        { label: '삭제', variant: 'red', onClick: remove },
      ]),
    },
  ], [openEdit, remove]);

  const filterFields = [
    {
      name: 'startDate',
      label: '점검일자',
      render: () => (
        <>
          <input
            type="date"
            value={filters.startDate}
            onChange={(e) => setFilters((f) => ({ ...f, startDate: e.target.value }))}
          />
          <span className="insp-date-sep">~</span>
          <input
            type="date"
            value={filters.endDate}
            onChange={(e) => setFilters((f) => ({ ...f, endDate: e.target.value }))}
          />
        </>
      ),
    },
    {
      name: 'facCode',
      label: '설비',
      render: (value, setValue) => <FacilitySelect value={value} onChange={setValue} emptyLabel="전체 설비" />,
    },
    {
      name: 'searchVal',
      label: '검색',
      render: (value, setValue) => (
        <input
          type="text"
          className="insp-search"
          value={value}
          placeholder="점검내용 · 점검자 검색"
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) load(); }}
        />
      ),
    },
  ];

  return (
    <Page>
      <PageHeader
        desc="bot_adm_inspection_report · 설비 점검보고서 조회 및 관리"
        actions={(
          <>
            <input
              ref={fileRef}
              type="file"
              accept=".xlsx,.xls"
              style={{ display: 'none' }}
              onChange={uploadExcel}
            />
            <button
              type="button"
              className="ui-btn insp-btn-import"
              onClick={() => fileRef.current?.click()}
              disabled={busy !== null}
            >
              <IconUpload size={15} />{busy === 'upload' ? '올리는 중…' : '엑셀 업로드'}
            </button>
            <button type="button" className="ui-btn insp-btn-export" onClick={downloadExcel} disabled={busy !== null}>
              <IconDownload size={15} />{busy === 'download' ? '내려받는 중…' : '엑셀 다운로드'}
            </button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}>
              <IconPlus size={15} />점검보고서 추가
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

      <Panel title="점검보고서 목록" count={rows.length}>
        <DataGrid
          columns={columns}
          data={rows}
          loading={loading}
          options={{ pagination: 'local', paginationSize: 20 }}
        />
      </Panel>

      <Modal
        open={modal !== null}
        title={modal === 'add' ? '점검보고서 추가' : '점검보고서 수정'}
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
        <div className="insp-modal">
          <FormGrid>
            <FormField label="점검일자" required error={errors.inspection_date}>
              <input
                type="date"
                value={form.inspection_date}
                onChange={(e) => setField('inspection_date', e.target.value)}
              />
            </FormField>
            <FormField label="설비">
              <FacilitySelect value={form.fac_code} onChange={(v) => setField('fac_code', v)} emptyLabel="선택" />
            </FormField>
          </FormGrid>
          <FormGrid>
            <FormField label="점검자">
              <input type="text" value={form.inspector} onChange={(e) => setField('inspector', e.target.value)} />
            </FormField>
            <FormField label="이상유무">
              <select value={form.abnormal_yn} onChange={(e) => setField('abnormal_yn', e.target.value)}>
                <option value="N">정상</option>
                <option value="Y">이상</option>
              </select>
            </FormField>
          </FormGrid>
          <FormField label="점검내용">
            <textarea value={form.content} onChange={(e) => setField('content', e.target.value)} />
          </FormField>
          <FormField label="조치사항">
            <textarea value={form.action_taken} onChange={(e) => setField('action_taken', e.target.value)} />
          </FormField>
        </div>
      </Modal>
    </Page>
  );
}
