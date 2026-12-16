import { useEffect, useMemo, useRef, useState } from 'react';
import Modal, { FormField, FormGrid } from '../../common/Modal';
import DataGrid, { gridFormatters } from '../../common/DataGrid';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';
import mstCommCodeApi from '../../../api/bot/mstCommCodeApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import useStableCallback from '../../../hooks/useStableCallback';

/**
 * 분류 관리 모달 — 그룹코드를 받아 공통코드(codes/*) API로 코드값을 추가·수정·삭제한다.
 *   - PROD_MANUAL_CAT : 부품매뉴얼 하위 분류(트리 2단계)
 *   - DOC_TYPE        : 트리 1단계(문서유형) — 여기서 추가하면 새 폴더가 트리에 생긴다
 * 행을 누르면 아래 폼에 올라와 수정 모드가 된다. 분류는 설명 없이 codeValue를 그대로 이름으로 쓴다.
 *
 * @param target  { groupCode, title } — null이면 닫힘
 * @param onSaved (groupCode) => void  저장·삭제 뒤 부모가 트리/드롭다운을 다시 받게 한다
 */
const EMPTY = { id: '', codeValue: '', sortOrder: '' };

export default function CategoryManageModal({ target, onClose, onSaved }) {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);
  const groupCode = target?.groupCode;

  const [list, setList] = useState([]);
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [saving, setSaving] = useState(false);

  const markSelected = (id) => {
    const table = gridRef.current?.getTable();
    if (!table) return;
    table.getRows().forEach((r) => {
      r.getElement().classList.toggle('mn-cat-row-selected', id != null && r.getData().id === id);
    });
  };

  const resetForm = () => {
    setForm(EMPTY);
    markSelected(null);
  };

  const loadList = useStableCallback(async () => {
    if (!groupCode) return;
    setLoading(true);
    try {
      const data = await mstCommCodeApi.codeList({ groupCode });
      setList(Array.isArray(data) ? data : []);
    } catch (e) {
      toast.error(`분류 목록 조회 실패: ${getErrorMessage(e)}`);
    } finally {
      setLoading(false);
    }
  });

  useEffect(() => {
    if (!groupCode) return;
    setList([]);
    setForm(EMPTY);
    loadList();
  }, [groupCode, loadList]);

  const editRow = useStableCallback((row) => {
    setForm({ id: row.id, codeValue: row.codeValue ?? '', sortOrder: row.sortOrder == null ? '' : String(row.sortOrder) });
    markSelected(row.id);
  });

  const deleteById = useStableCallback(async (row) => {
    // 파일이 있는 분류는 서버가 삭제를 막는다(2026-10-24). 이름을 바꾸면 파일·챗봇 칩의 분류도 같이 바뀐다.
    if (!(await confirm('이 분류를 삭제하시겠습니까? 이 분류에 올라온 파일이 있으면 삭제되지 않습니다.'))) return;
    try {
      await mstCommCodeApi.codeDelete({ id: row.id });
      toast.success('삭제되었습니다.');
      resetForm();
      loadList();
      onSaved?.(groupCode);
    } catch (e) {
      toast.error(getErrorMessage(e) || '삭제 중 오류가 발생했습니다.');
    }
  });

  const save = async () => {
    const value = form.codeValue.trim();
    const dto = {
      groupCode,
      codeValue: value,
      codeName: value, // 분류는 별도 설명 없이 codeValue를 그대로 이름으로 사용
      sortOrder: form.sortOrder !== '' ? parseInt(form.sortOrder, 10) : null,
      useYn: 'Y',
    };
    if (!dto.codeValue) { toast.error('분류명을 입력해주세요.'); return; }

    setSaving(true);
    try {
      if (form.id) await mstCommCodeApi.codeModify({ ...dto, id: form.id });
      else await mstCommCodeApi.codeAdd(dto);
      toast.success('저장되었습니다.');
      resetForm();
      loadList();
      onSaved?.(groupCode);
    } catch (e) {
      toast.error(getErrorMessage(e) || '저장 중 오류가 발생했습니다.');
    } finally {
      setSaving(false);
    }
  };

  // 행 아무 곳이나 누르면 수정 모드(원본 rowClick). 삭제 버튼은 actions가 클릭 전파를 막는다.
  const columns = useMemo(() => {
    const click = (e, cell) => editRow(cell.getRow().getData());
    return [
      { title: '분류명', field: 'codeValue', widthGrow: 2, cellClick: click },
      { title: '정렬', field: 'sortOrder', width: 60, hozAlign: 'center', cellClick: click },
      {
        title: '사용', field: 'useYn', width: 60, hozAlign: 'center', cellClick: click,
        formatter: (cell) => (cell.getValue() === 'Y' ? '사용' : '중지'),
      },
      {
        title: '관리', field: 'id', width: 80, hozAlign: 'center', headerSort: false,
        formatter: gridFormatters.actions((row) => [
          { label: '삭제', variant: 'red', onClick: () => deleteById(row) },
        ]),
      },
    ];
  }, [editRow, deleteById]);

  const editing = Boolean(form.id);
  const editingName = editing ? (list.find((r) => r.id === form.id)?.codeValue ?? form.codeValue) : '';

  return (
    <Modal open={Boolean(target)} title={`${target?.title ?? ''}`} width={520} onClose={onClose} busy={saving}>
      <div className="mn-cat-grid">
        <DataGrid
          ref={gridRef}
          columns={columns}
          data={list}
          loading={loading}
          placeholder="등록된 분류가 없습니다."
          options={{ rowFormatter: (row) => row.getElement().classList.add('mn-cat-row') }}
        />
      </div>

      <div className="mn-cat-form">
        <div className="mn-cat-form-title">{editing ? `"${editingName}" 수정중` : '+ 새 분류 추가'}</div>
        <FormGrid>
          <FormField label="분류명" required>
            <input
              type="text"
              value={form.codeValue}
              placeholder="예: 센서"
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
        <div className="mn-cat-form-actions">
          {editing && (
            <button type="button" className="ui-btn" onClick={resetForm} disabled={saving}>+ 새로 만들기</button>
          )}
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
            {saving ? '저장 중…' : '저장'}
          </button>
        </div>
      </div>
    </Modal>
  );
}
