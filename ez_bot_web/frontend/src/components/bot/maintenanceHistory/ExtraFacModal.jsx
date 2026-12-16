import { useEffect, useState } from 'react';
import mstCommCodeApi from '../../../api/bot/mstCommCodeApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal, { FormField, FormGrid } from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

export const EXTRA_FAC_GROUP = 'MAINT_EXTRA_FAC';

const EMPTY_FORM = { id: null, codeValue: '', sortOrder: '' };

/**
 * 🗂 MES 외 설비등록 — 공통코드 MAINT_EXTRA_FAC 그룹 하나만 다룬다.
 * 공통코드 관리 화면의 codes/list·add·modify·delete API를 그대로 쓴다(설비명을 codeValue·codeName 둘 다에 넣는다).
 * 행을 누르면 아래 폼이 그 행 수정 모드가 된다. 저장/삭제하면 onChanged로 트리·설비 드롭다운을 다시 읽게 한다.
 */
export default function ExtraFacModal({ open, onClose, onChanged }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [list, setList] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  const loadList = async () => {
    try {
      const data = await mstCommCodeApi.codeList({ groupCode: EXTRA_FAC_GROUP });
      setList(Array.isArray(data) ? data : []);
    } catch (e) {
      toast.error(`설비 목록 조회 실패: ${getErrorMessage(e)}`);
    }
  };

  useEffect(() => {
    if (open) {
      setForm(EMPTY_FORM);
      loadList();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const save = async () => {
    const name = form.codeValue.trim();
    if (!name) { toast.info('설비명을 입력해주세요.'); return; }
    const dto = {
      groupCode: EXTRA_FAC_GROUP,
      codeValue: name,
      codeName: name,
      sortOrder: form.sortOrder !== '' && form.sortOrder != null ? parseInt(form.sortOrder, 10) : null,
      useYn: 'Y',
    };
    setSaving(true);
    try {
      if (form.id) await mstCommCodeApi.codeModify({ ...dto, id: form.id });
      else await mstCommCodeApi.codeAdd(dto);
      toast.success('저장되었습니다.');
      setForm(EMPTY_FORM);
      loadList();
      onChanged();
    } catch (e) {
      toast.error(getErrorMessage(e) || '저장 중 오류가 발생했습니다.');
    } finally {
      setSaving(false);
    }
  };

  const remove = async (row) => {
    if (!(await confirm({
      title: '설비 삭제',
      message: '이 설비를 삭제하시겠습니까? 이 설비로 등록된 기존 인덱스/이력은 그대로 남지만, 설비명 매칭이 끊어집니다.',
      confirmText: '삭제',
      danger: true,
    }))) return;
    try {
      await mstCommCodeApi.codeDelete(row.id);
      toast.success('삭제되었습니다.');
      setForm(EMPTY_FORM);
      loadList();
      onChanged();
    } catch (e) {
      toast.error(getErrorMessage(e) || '삭제 중 오류가 발생했습니다.');
    }
  };

  return (
    <Modal open={open} title="MES 외 설비등록" width={520} onClose={onClose} busy={saving}>
      <div className="mh-cat-table-wrap">
        <table className="mh-cat-table">
          <thead>
            <tr>
              <th>설비명</th>
              <th style={{ width: 60 }}>정렬</th>
              <th style={{ width: 60 }}>사용</th>
              <th style={{ width: 70 }}>관리</th>
            </tr>
          </thead>
          <tbody>
            {list.length === 0 ? (
              <tr><td colSpan={4} className="mh-cat-empty">등록된 설비가 없습니다.</td></tr>
            ) : list.map((row) => (
              <tr
                key={row.id}
                className={form.id === row.id ? 'is-selected' : undefined}
                onClick={() => setForm({ id: row.id, codeValue: row.codeValue ?? '', sortOrder: row.sortOrder ?? '' })}
              >
                <td>{row.codeValue}</td>
                <td>{row.sortOrder}</td>
                <td>{row.useYn === 'Y' ? '사용' : '중지'}</td>
                <td>
                  <button
                    type="button"
                    className="ui-btn ui-btn-sm ui-btn-outline-red"
                    onClick={(e) => { e.stopPropagation(); remove(row); }}
                  >
                    삭제
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mh-cat-form">
        <div className="mh-cat-form-title">
          {form.id ? `"${list.find((r) => r.id === form.id)?.codeValue ?? form.codeValue}" 수정중` : '+ 새 설비 추가'}
        </div>
        <FormGrid>
          <FormField label="설비명" required>
            <input
              type="text"
              value={form.codeValue}
              placeholder="예: 보전설비"
              onChange={(e) => setForm((f) => ({ ...f, codeValue: e.target.value }))}
            />
          </FormField>
          <FormField label="정렬순서">
            <input
              type="number"
              value={form.sortOrder}
              placeholder="1"
              onChange={(e) => setForm((f) => ({ ...f, sortOrder: e.target.value }))}
            />
          </FormField>
        </FormGrid>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 12 }}>
          {form.id && (
            <button type="button" className="ui-btn" onClick={() => setForm(EMPTY_FORM)} disabled={saving}>+ 새로 만들기</button>
          )}
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
            {saving ? '저장 중…' : '저장'}
          </button>
        </div>
      </div>
    </Modal>
  );
}
