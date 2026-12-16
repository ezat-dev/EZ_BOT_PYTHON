import { useEffect, useRef, useState } from 'react';
import { IconPlus } from '@tabler/icons-react';
import admSysApi from '../../../api/bot/admSysApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal, { FormField } from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

// ⚠️ 마스터PLC 구조라서 plc_id 하나가 여러 설비(folder)를 가리킬 수 있는 소스는
//    PLC 목록 대신 "폴더(설비)" 기준 목록을 보여 주고 folder_name을 저장한다.
//    2026-11-28: 출처 키('ez_scada')로 정하지 않고, 그 출처에 알람 폴더(tb_alarm_folder)가 있으면 폴더 기준으로 본다.
//    목록은 고른 출처의 연결(서버·스키마)에서 읽는다.

const HINT_PLC = '저장되는 값: plc_id | 표시: plc_id / label';
const HINT_FOLDER = '저장되는 값: folder_name(설비) | 표시: 설비명 (경유 PLC)';

/**
 * 시스템 설정 > 설비 매핑 — MES 쪽 설비 식별자(plc_id / folder_name) ↔ 챗봇 설비코드(bot_adm_mapping_fac).
 * 동기화가 이 매핑으로 소스 데이터를 설비별로 걸러낸다.
 *
 * @param sources    소스 목록
 * @param facilities 챗봇 설비 목록 [{ fac_code, fac_name }]
 */
export default function FacMapTab({ sources, facilities }) {
  const toast = useToast();
  const confirm = useConfirm();

  const [srcFilter, setSrcFilter] = useState('');
  const [list, setList] = useState(null); // null = 로딩 중

  // 출처별 PLC / 폴더 목록 — 한 번 받으면 계속 쓴다 { srcDb: { folders, plcs } }
  const optionCache = useRef({});
  const [folderBased, setFolderBased] = useState(false);
  const [srcFacOptions, setSrcFacOptions] = useState([]); // [{ value, text }]

  const [modal, setModal] = useState(null); // null | { mode: 'add'|'edit', id }
  const [form, setForm] = useState({ srcDb: '', srcFacId: '', facCode: '', description: '' });
  const [saving, setSaving] = useState(false);

  const load = async (srcDb = srcFilter) => {
    try {
      setList((await admSysApi.facMapList(srcDb)) ?? []);
    } catch (e) {
      setList([]);
      toast.error(getErrorMessage(e));
    }
  };

  useEffect(() => {
    load('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** 소스에 맞는 "소스 설비 ID" 선택지를 채운다 */
  const fillSrcFacOptions = async (srcDb) => {
    if (!srcDb) { setSrcFacOptions([]); setFolderBased(false); return; }
    try {
      if (!optionCache.current[srcDb]) {
        const [folders, plcs] = await Promise.all([admSysApi.alarmFolders(srcDb), admSysApi.plcList(srcDb)]);
        optionCache.current[srcDb] = { folders: folders ?? [], plcs: plcs ?? [] };
      }
      const { folders, plcs } = optionCache.current[srcDb];
      if (folders.length) {
        setFolderBased(true);
        setSrcFacOptions(folders.map((g) => {
          const plcInfo = g.plcLabel ? `${g.plcId} / ${g.plcLabel}` : (g.plcId || '-');
          return { value: g.folderName, text: `${g.folderName}  (경유 PLC: ${plcInfo})` };
        }));
      } else {
        setFolderBased(false);
        setSrcFacOptions(plcs.map((p) => ({ value: p.plcId, text: `${p.plcId} / ${p.label || ''}` })));
      }
    } catch (e) {
      setFolderBased(false);
      setSrcFacOptions([]);
      toast.error(getErrorMessage(e));
    }
  };

  const openAdd = () => {
    const srcDb = form.srcDb && sources.some((s) => s.srcDb === form.srcDb) ? form.srcDb : (sources[0]?.srcDb ?? '');
    setForm({ srcDb, srcFacId: '', facCode: '', description: '' });
    fillSrcFacOptions(srcDb);
    setModal({ mode: 'add', id: null });
  };

  const openEdit = (m) => {
    setForm({ srcDb: m.srcDb, srcFacId: m.srcFacId ?? '', facCode: m.facCode ?? '', description: m.description ?? '' });
    fillSrcFacOptions(m.srcDb);
    setModal({ mode: 'edit', id: m.id });
  };

  const changeSrc = (srcDb) => {
    setForm((f) => ({ ...f, srcDb, srcFacId: '' }));
    fillSrcFacOptions(srcDb);
  };

  const save = async () => {
    if (!form.facCode) { toast.error('챗봇 설비코드를 선택해주세요.'); return; }
    const isEdit = modal.mode === 'edit';
    const param = isEdit
      ? { id: modal.id, facCode: form.facCode, description: form.description }
      : { srcDb: form.srcDb, srcFacId: (form.srcFacId || '').trim(), facCode: form.facCode, description: form.description };
    if (!isEdit && (!param.srcDb || !param.srcFacId)) { toast.error('소스와 설비 ID는 필수입니다.'); return; }

    setSaving(true);
    try {
      toast.success(isEdit ? await admSysApi.updateFacMap(param) : await admSysApi.insertFacMap(param));
      setModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (id) => {
    if (!(await confirm({ title: '설비 매핑 삭제', message: '삭제하시겠습니까?', confirmText: '삭제', danger: true }))) return;
    try {
      toast.success(await admSysApi.deleteFacMap(id));
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const isEdit = modal?.mode === 'edit';
  // 수정 화면에서 지금 값이 선택지에 없으면(목록 로딩 전 등) 값 그대로 하나 넣어 둔다
  const facOptions = form.srcFacId && !srcFacOptions.some((o) => o.value === form.srcFacId)
    ? [...srcFacOptions, { value: form.srcFacId, text: form.srcFacId }]
    : srcFacOptions;

  return (
    <>
      <div className="sset-card">
        <div className="sset-card-title">
          설비 매핑 관리
          <div className="sset-inline-actions">
            <select
              className="sset-select-sm"
              value={srcFilter}
              onChange={(e) => { setSrcFilter(e.target.value); load(e.target.value); }}
            >
              <option value="">전체 소스</option>
              {sources.map((s) => <option key={s.srcDb} value={s.srcDb}>{s.srcLabel}</option>)}
            </select>
            <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={openAdd}>
              <IconPlus size={13} />매핑 추가
            </button>
          </div>
        </div>
        <table className="sset-tbl">
          <thead>
            <tr>
              <th>소스</th>
              <th>소스 설비 ID</th>
              <th>챗봇 설비코드</th>
              <th>설비명</th>
              <th>메모</th>
              <th style={{ width: 130, textAlign: 'center' }}>관리</th>
            </tr>
          </thead>
          <tbody>
            {list === null && <tr><td colSpan={6}><div className="sset-empty">로딩 중...</div></td></tr>}
            {list?.length === 0 && <tr><td colSpan={6}><div className="sset-empty">등록된 매핑이 없습니다.</div></td></tr>}
            {list?.map((m) => (
              <tr key={m.id}>
                <td><span className="sset-badge is-direct">{m.srcLabel || m.srcDb}</span></td>
                <td><code>{m.srcFacId}</code></td>
                <td><code>{m.facCode}</code></td>
                <td>{m.facName || '-'}</td>
                <td className="sset-muted">{m.description || ''}</td>
                <td>
                  <div className="sset-inline-actions is-center">
                    <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue" onClick={() => openEdit(m)}>수정</button>
                    <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red" onClick={() => remove(m.id)}>삭제</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="sset-info-box">
        <strong>소스 설비 ID</strong> — 기존 MES의 설비 식별자 (plc_id 등).<br />
        <strong>예시</strong> — dongwoo_01 → 2420M001 (침탄로 1호)
      </div>

      <Modal
        open={modal !== null}
        title={isEdit ? '설비 매핑 수정' : '설비 매핑 추가'}
        width={560}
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
        <FormField label="소스" required>
          <select value={form.srcDb} disabled={isEdit} onChange={(e) => changeSrc(e.target.value)}>
            {!form.srcDb && <option value="">-- 선택 --</option>}
            {sources.map((s) => <option key={s.srcDb} value={s.srcDb}>{s.srcLabel}</option>)}
            {form.srcDb && !sources.some((s) => s.srcDb === form.srcDb) && <option value={form.srcDb}>{form.srcDb}</option>}
          </select>
        </FormField>
        <FormField
          label="소스 설비 ID"
          required
          hint={folderBased ? HINT_FOLDER : HINT_PLC}
        >
          <select
            value={form.srcFacId}
            disabled={isEdit}
            onChange={(e) => setForm((f) => ({ ...f, srcFacId: e.target.value }))}
          >
            <option value="">{form.srcDb ? '-- 선택 --' : '-- 소스 선택 후 --'}</option>
            {facOptions.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
          </select>
        </FormField>
        <FormField label="챗봇 설비코드" required>
          <select value={form.facCode} onChange={(e) => setForm((f) => ({ ...f, facCode: e.target.value }))}>
            <option value="">-- 선택 --</option>
            {facilities.map((f) => <option key={f.fac_code} value={f.fac_code}>{f.fac_code} - {f.fac_name}</option>)}
          </select>
        </FormField>
        <FormField label="메모">
          <input
            type="text"
            value={form.description}
            placeholder="예: 침탄로 1호 (dongwoo PLC)"
            onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
          />
        </FormField>
      </Modal>
    </>
  );
}
