import { useEffect, useState } from 'react';
import { getErrorMessage } from '../../../api/bot/botApi';
import { HISTORY_DOC_TYPE, maintenanceFileApi, maintenanceHistoryApi } from '../../../api/bot/admMaintenanceHistoryApi';
import { formatDateTime } from '../../common/DataGrid';
import Modal, { FormField, FormGrid } from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';
import FileDropPicker, { mergeFiles } from './FileDropPicker';

const DROP_TEXT = '파일을 여기로 끌어다 놓거나, 클릭해서 선택하세요';

export function fmtDate(d) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** 서버 값(문자열 또는 UTC 타임스탬프) → 'YYYY-MM-DD' (없으면 '') */
export function toDateOnly(v) {
  if (v == null || v === '') return '';
  return formatDateTime(v).slice(0, 10);
}

const EMPTY = {
  id: null, fac_code: '', history_type: '', mh_val_001: '', mh_val_002: '', mh_val_003: '',
  mh_val_004: '', mh_val_005: '', mh_val_006: '', use_yn: 'Y',
};

/**
 * 이력 등록/수정 모달.
 *
 * 첨부파일(Python /files, doc_type=보전이력):
 *  - 수정 모드: 이미 이력 id가 있으니 파일을 고르는 즉시 올리고 목록을 다시 읽는다. ✕는 서버 파일 삭제.
 *  - 등록 모드: 아직 id가 없어 저장 전엔 들고만 있다가, 저장 응답의 새 id로 차례로 올린다.
 *
 * @param open        { mode: 'add' } | { mode: 'edit', row } | null
 * @param facOptions  설비(MES) + MES 외 설비 [{ fac_code, fac_name }]
 * @param typeOptions 이력유형 [{ value, label }]
 * @param defaultFacCode 등록 시 기본 설비(트리에서 고른 설비)
 */
export default function HistoryModal({ open, facOptions, typeOptions, defaultFacCode, onClose, onSaved }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [pendingFiles, setPendingFiles] = useState([]);
  const [attached, setAttached] = useState([]);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);

  const isInsert = open?.mode === 'add';
  const historyId = open?.mode === 'edit' ? open.row.id : null;

  const loadAttached = async (id) => {
    try {
      setAttached(await maintenanceFileApi.list(HISTORY_DOC_TYPE, id));
    } catch {
      setAttached([]);
    }
  };

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setPendingFiles([]);
    setAttached([]);
    if (open.mode === 'add') {
      const today = fmtDate(new Date());
      setForm({ ...EMPTY, fac_code: defaultFacCode || '', mh_val_001: today, mh_val_005: today });
    } else {
      const r = open.row;
      setForm({
        id: r.id,
        fac_code: r.fac_code ?? '',
        history_type: r.history_type ?? '',
        mh_val_001: toDateOnly(r.mh_val_001),
        mh_val_002: r.mh_val_002 ?? '',
        mh_val_003: r.mh_val_003 ?? '',
        mh_val_004: r.mh_val_004 ?? '',
        mh_val_005: toDateOnly(r.mh_val_005),
        mh_val_006: r.mh_val_006 ?? '',
        use_yn: r.use_yn ?? 'Y',
      });
      loadAttached(r.id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const setField = (name, value) => {
    setForm((f) => ({ ...f, [name]: value }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
  };

  /** 여러 파일을 차례로 올린다 — 실패해도 나머지는 계속 */
  const uploadSequentially = async (files, id) => {
    for (const file of files) {
      try {
        // eslint-disable-next-line no-await-in-loop
        await maintenanceFileApi.upload(file, HISTORY_DOC_TYPE, id);
      } catch {
        toast.error(`'${file.name}' 업로드 실패`);
      }
    }
  };

  const handleFiles = async (files) => {
    if (!files.length) return;
    if (historyId) {
      setUploading(true);
      await uploadSequentially(files, historyId);
      setUploading(false);
      loadAttached(historyId);
    } else {
      setPendingFiles((prev) => mergeFiles(prev, files));
    }
  };

  const deleteAttached = async (f) => {
    if (!(await confirm({
      title: '파일 삭제',
      message: '이 파일을 삭제하시겠습니까? (챗봇 검색에서도 즉시 제외됩니다)',
      confirmText: '삭제',
      danger: true,
    }))) return;
    try {
      await maintenanceFileApi.remove(f.id);
      loadAttached(historyId);
    } catch {
      toast.error('파일 삭제 실패');
    }
  };

  const validate = () => {
    const next = {};
    if (!form.fac_code) next.fac_code = '설비를 선택해주세요.';
    if (!form.history_type) next.history_type = '이력유형을 선택해주세요.';
    if (!form.mh_val_002.trim()) next.mh_val_002 = '제목을 입력해주세요.';
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const save = async () => {
    if (!validate()) return;
    const body = {
      id: form.id || null,
      fac_code: form.fac_code,
      history_type: form.history_type,
      mh_val_001: form.mh_val_001 || null,
      mh_val_002: form.mh_val_002.trim(),
      mh_val_003: form.mh_val_003.trim(),
      mh_val_004: form.mh_val_004.trim(),
      mh_val_005: form.mh_val_005 || null,
      mh_val_006: form.mh_val_006.trim(),
      use_yn: form.use_yn,
    };
    setSaving(true);
    try {
      if (isInsert) {
        const newId = await maintenanceHistoryApi.insert(body);
        if (pendingFiles.length) {
          await uploadSequentially(pendingFiles, newId);
          setPendingFiles([]);
          toast.success('저장 및 파일 업로드 완료');
        } else {
          toast.success('저장되었습니다.');
        }
      } else {
        await maintenanceHistoryApi.update(body);
        toast.success('수정되었습니다.');
      }
      onSaved();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const busy = saving || uploading;

  let dropText = DROP_TEXT;
  let items;
  if (historyId) {
    if (attached.length) dropText = `첨부파일 ${attached.length}개`;
    items = attached.map((f) => ({ key: `a-${f.id}`, name: f.filename, onRemove: () => deleteAttached(f) }));
  } else {
    if (pendingFiles.length) dropText = `${pendingFiles.length}개 파일 선택됨 (저장 시 업로드됨)`;
    items = pendingFiles.map((f, i) => ({
      key: `p-${f.name}-${f.size}`,
      name: f.name,
      onRemove: () => setPendingFiles((prev) => prev.filter((_, j) => j !== i)),
    }));
  }
  if (uploading) dropText = '업로드 중...';

  return (
    <Modal
      open={open !== null}
      title={isInsert ? '이력 등록' : '이력 수정'}
      width={600}
      onClose={onClose}
      busy={busy}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>취소</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={busy}>
            {saving ? '저장 중…' : '저장'}
          </button>
        </>
      )}
    >
      <FormGrid>
        <FormField label="설비" required error={errors.fac_code}>
          <select value={form.fac_code} onChange={(e) => setField('fac_code', e.target.value)}>
            <option value="">선택</option>
            {facOptions.map((f) => <option key={f.fac_code} value={f.fac_code}>{f.fac_name}</option>)}
            {form.fac_code && facOptions.length > 0 && !facOptions.some((f) => f.fac_code === form.fac_code) && (
              <option value={form.fac_code}>{form.fac_code} (미사용 설비)</option>
            )}
          </select>
        </FormField>
        <FormField label="이력유형" required error={errors.history_type}>
          <select value={form.history_type} onChange={(e) => setField('history_type', e.target.value)}>
            <option value="">선택</option>
            {typeOptions.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            {form.history_type && typeOptions.length > 0 && !typeOptions.some((t) => t.value === form.history_type) && (
              <option value={form.history_type}>{form.history_type}</option>
            )}
          </select>
        </FormField>
      </FormGrid>
      <FormGrid>
        <FormField label="발생일시">
          <input type="date" value={form.mh_val_001} onChange={(e) => setField('mh_val_001', e.target.value)} />
        </FormField>
        <FormField label="처리자">
          <input type="text" value={form.mh_val_004} placeholder="처리자명" onChange={(e) => setField('mh_val_004', e.target.value)} />
        </FormField>
      </FormGrid>
      <FormField label="제목" required error={errors.mh_val_002}>
        <input
          type="text"
          value={form.mh_val_002}
          placeholder="예: 유조 히터 단선 교체"
          onChange={(e) => setField('mh_val_002', e.target.value)}
        />
      </FormField>
      <FormField label="상세내용">
        <textarea
          value={form.mh_val_003}
          placeholder="발생 경위, 증상 등"
          style={{ minHeight: 70, resize: 'vertical' }}
          onChange={(e) => setField('mh_val_003', e.target.value)}
        />
      </FormField>
      <FormGrid>
        <FormField label="처리일시">
          <input type="date" value={form.mh_val_005} onChange={(e) => setField('mh_val_005', e.target.value)} />
        </FormField>
      </FormGrid>
      <FormField label="조치내용">
        <textarea
          value={form.mh_val_006}
          placeholder="조치 결과, 교체 부품 등"
          style={{ minHeight: 70, resize: 'vertical' }}
          onChange={(e) => setField('mh_val_006', e.target.value)}
        />
      </FormField>
      {!isInsert && (
        <FormField label="사용여부">
          <select value={form.use_yn} onChange={(e) => setField('use_yn', e.target.value)}>
            <option value="Y">활성</option>
            <option value="N">비활성</option>
          </select>
        </FormField>
      )}
      <FormField
        label={(
          <>
            첨부파일 <span className="mh-hint-inline">(업로드한 파일은 챗봇 질문에서도 검색·답변에 활용됩니다)</span>
          </>
        )}
      >
        <FileDropPicker onFiles={handleFiles} dropText={dropText} items={items} disabled={busy} />
      </FormField>
    </Modal>
  );
}
