import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh, IconPencil } from '@tabler/icons-react';
import mstCommCodeApi from '../../api/bot/mstCommCodeApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useStableCallback from '../../hooks/useStableCallback';
import './MstCommCodePage.css';

/**
 * 공통코드 관리 — ez_bot mst_comm_code.jsp를 옮긴 것.
 *   좌측: 그룹(bot_mst_comm_code) 목록 / 우측: 선택 그룹의 코드값(bot_mst_comm_code_comment) 표
 *
 * - 그룹 삭제 API(/bot/mst/commCode/delete)는 있지만 원본 화면에 버튼이 없어 여기도 두지 않았다.
 * - 고정 항목(is_fixed='Y')은 삭제 버튼이 비활성이고, 수정 시 코드값 칸이 잠긴다(서버도 같은 검사를 한다).
 */

const EMPTY_CODE = { id: null, codeValue: '', codeName: '', sortOrder: '', useYn: 'Y', isFixed: 'N' };
const EMPTY_GROUP = { id: null, groupCode: '', groupName: '', exampleHint: '', useYn: 'Y' };

// 원본 showError: 403 문구 안의 권한키를 한글로 바꾼다
const PERM_MAP = { can_view: '조회', can_add: '추가', can_edit: '수정', can_del: '삭제' };
function errorText(e) {
  const msg = getErrorMessage(e);
  if (e?.code === '403') {
    return msg.replace(/can_view|can_add|can_edit|can_del/g, (m) => PERM_MAP[m]).replace('|', '\n');
  }
  return msg;
}

export default function MstCommCodePage() {
  const toast = useToast();
  const confirm = useConfirm();

  // ── 그룹(좌측) ──
  const [groups, setGroups] = useState([]);
  const [groupsLoaded, setGroupsLoaded] = useState(false);
  const [current, setCurrent] = useState(null); // 선택된 그룹 객체

  // ── 코드값(우측) ──
  const [codes, setCodes] = useState([]);
  const [codesLoading, setCodesLoading] = useState(false);
  const codesSeq = useRef(0);

  // ── 모달 ──
  const [codeModal, setCodeModal] = useState(null); // null | 'add' | 'modify'
  const [codeForm, setCodeForm] = useState(EMPTY_CODE);
  const [groupModal, setGroupModal] = useState(null); // null | 'add' | 'modify'
  const [groupForm, setGroupForm] = useState(EMPTY_GROUP);
  const [saving, setSaving] = useState(false);

  const loadCodes = useStableCallback(async (groupCode = current?.groupCode) => {
    if (!groupCode) return;
    const seq = ++codesSeq.current;
    setCodesLoading(true);
    try {
      const data = await mstCommCodeApi.codeList({ groupCode });
      if (seq === codesSeq.current) setCodes(Array.isArray(data) ? data : []);
    } catch (e) {
      if (seq === codesSeq.current) toast.error(errorText(e));
    } finally {
      if (seq === codesSeq.current) setCodesLoading(false);
    }
  });

  const selectGroup = useCallback((g) => {
    setCurrent(g);
    setCodes([]);
    loadCodes(g.groupCode);
  }, [loadCodes]);

  /** 그룹 목록을 다시 받고, selectGroupCode가 있으면 그 그룹을, 없으면 첫 그룹을 고른다(원본과 같다). */
  const loadGroups = useStableCallback(async (selectGroupCode) => {
    try {
      const data = (await mstCommCodeApi.groupList()) ?? [];
      setGroups(data);
      setGroupsLoaded(true);
      if (data.length === 0) return;
      const target = selectGroupCode ? data.find((g) => g.groupCode === selectGroupCode) : data[0];
      if (target) selectGroup(target);
    } catch (e) {
      setGroupsLoaded(true);
      toast.error(errorText(e));
    }
  });

  useEffect(() => {
    loadGroups();
  }, [loadGroups]);

  // ===== 코드 추가/수정 =====

  const openCodeModal = useStableCallback((mode, row) => {
    if (!current) { toast.info('그룹을 먼저 선택해주세요.'); return; }
    if (mode === 'add') {
      // 정렬순서 자동 채우기 — 지금 이 그룹의 최댓값 + 1 (처음 등록이면 1부터)
      const maxOrder = codes.reduce((max, r) => {
        const v = parseInt(r.sortOrder, 10);
        return Number.isNaN(v) ? max : Math.max(max, v);
      }, 0);
      setCodeForm({ ...EMPTY_CODE, sortOrder: String(maxOrder + 1) });
    } else {
      if (!row) return;
      setCodeForm({
        id: row.id,
        codeValue: row.codeValue ?? '',
        codeName: row.codeName ?? '',
        sortOrder: row.sortOrder == null ? '' : String(row.sortOrder),
        useYn: row.useYn ?? 'Y',
        isFixed: row.isFixed ?? 'N',
      });
    }
    setCodeModal(mode);
  });

  const setCodeField = (name, value) => setCodeForm((f) => ({ ...f, [name]: value }));

  const saveCode = async () => {
    const dto = {
      groupCode: current.groupCode,
      codeValue: codeForm.codeValue.trim(),
      codeName: codeForm.codeName.trim(),
      sortOrder: codeForm.sortOrder !== '' ? parseInt(codeForm.sortOrder, 10) : null,
      useYn: codeForm.useYn,
    };
    if (!dto.codeValue) { toast.error('코드값은 필수입니다.'); return; }
    // 설명을 안 넣으면 코드값을 그대로 채운다 (서버에서도 동일하게 보정됨)
    if (!dto.codeName) dto.codeName = dto.codeValue;

    setSaving(true);
    try {
      const msg = codeModal === 'add'
        ? await mstCommCodeApi.codeAdd(dto)
        : await mstCommCodeApi.codeModify({ ...dto, id: codeForm.id });
      toast.success(msg);
      setCodeModal(null);
      loadCodes();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const deleteCode = useStableCallback(async (row) => {
    if (!(await confirm('이 코드를 삭제하시겠습니까?'))) return;
    try {
      const msg = await mstCommCodeApi.codeDelete({ id: row.id });
      toast.success(msg);
      loadCodes();
    } catch (e) {
      toast.error(errorText(e));
    }
  });

  // ===== 그룹 추가/수정 =====

  const openGroupModal = (mode) => {
    if (mode === 'add') {
      setGroupForm(EMPTY_GROUP);
    } else {
      if (!current) { toast.info('그룹을 먼저 선택해주세요.'); return; }
      const g = groups.find((x) => x.groupCode === current.groupCode);
      if (!g) return;
      setGroupForm({
        id: g.id,
        groupCode: g.groupCode ?? '',
        groupName: g.groupName ?? '',
        exampleHint: g.exampleHint ?? '',
        useYn: g.useYn ?? 'Y',
      });
    }
    setGroupModal(mode);
  };

  const setGroupField = (name, value) => setGroupForm((f) => ({ ...f, [name]: value }));

  const saveGroup = async () => {
    const mode = groupModal;
    const dto = {
      groupCode: groupForm.groupCode.trim().toUpperCase(),
      groupName: groupForm.groupName.trim(),
      exampleHint: groupForm.exampleHint.trim(),
    };
    if (!dto.groupName || (mode === 'add' && !dto.groupCode)) {
      toast.error('그룹코드와 그룹명은 필수입니다.');
      return;
    }
    setSaving(true);
    try {
      // 수정 SQL이 use_yn = #{dto.useYn}까지 덮어쓰므로, 원본처럼 빼고 보내면 use_yn이 NULL이 되어
      // 그룹이 목록(use_yn='Y'만 조회)에서 사라진다 — 현재 값을 그대로 실어 보낸다.
      const msg = mode === 'add'
        ? await mstCommCodeApi.groupAdd(dto)
        : await mstCommCodeApi.groupModify({ ...dto, id: groupForm.id, useYn: groupForm.useYn || 'Y' });
      toast.success(msg);
      setGroupModal(null);
      loadGroups(mode === 'add' ? dto.groupCode : current?.groupCode);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 표 =====

  const columns = useMemo(() => [
    { title: '코드값', field: 'codeValue', widthGrow: 1, formatter: gridFormatters.bold },
    { title: '설명', field: 'codeName', widthGrow: 2 },
    { title: '정렬순서', field: 'sortOrder', widthGrow: 0.6, hozAlign: 'center' },
    {
      title: '사용여부', field: 'useYn', widthGrow: 0.6, hozAlign: 'center',
      formatter: gridFormatters.useYn, formatterParams: { labels: ['사용', '미사용'] },
    },
    {
      title: '기본제공', field: 'isFixed', widthGrow: 0.6, hozAlign: 'center',
      formatter: (cell) => {
        if (cell.getValue() !== 'Y') return '';
        const s = document.createElement('span');
        s.style.color = 'var(--ui-primary)';
        s.style.fontWeight = '600';
        s.textContent = '고정';
        return s;
      },
    },
    {
      title: '작업', width: 160, hozAlign: 'center', headerSort: false,
      formatter: gridFormatters.actions((row) => [
        { label: '수정', variant: 'blue', onClick: () => openCodeModal('modify', row) },
        // 기본 제공 항목은 삭제할 수 없습니다
        { label: '삭제', variant: 'red', disabled: row.isFixed === 'Y', onClick: () => deleteCode(row) },
      ]),
    },
  ], [openCodeModal, deleteCode]);

  const isFixedEdit = codeModal === 'modify' && codeForm.isFixed === 'Y';

  return (
    <Page>
      <PageHeader desc="bot_mst_comm_code · 공통코드 그룹과 그룹별 코드값 관리" />

      {/* 2026-12-02: 보전이력과 같은 좌/우 — 왼쪽 그룹 표, 오른쪽 코드 표 (둘 다 입체감 있는 칸 안) */}
      <div className="ui-split">
        <div className="ui-side cc-side">
          <div className="ui-side-h">
            그룹코드 <span className="ui-row-meta">{groups.length}</span>
            <button type="button" className="ui-btn ui-btn-sm" onClick={() => openGroupModal('add')}>+ 새 그룹</button>
          </div>
          <div className="ui-side-scroll">
            {!groupsLoaded && <div className="ui-side-empty">로딩 중...</div>}
            {groupsLoaded && groups.length === 0 && (
              <div className="ui-side-empty">그룹이 없습니다. &quot;+ 새 그룹&quot;으로 추가하세요.</div>
            )}
            {groups.length > 0 && (
              <table className="ui-side-table">
                <colgroup><col /><col style={{ width: 130 }} /></colgroup>
                <thead><tr><th>그룹명</th><th>그룹코드</th></tr></thead>
                <tbody>
                  {groups.map((g) => (
                    <tr key={g.groupCode} title={`${g.groupName} (${g.groupCode})`}
                        className={current?.groupCode === g.groupCode ? 'is-sel' : ''}
                        onClick={() => selectGroup(g)}>
                      <td>{g.groupName}</td>
                      <td className="is-mono is-sub">{g.groupCode}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div className="ui-side-foot">그룹을 고르면 오른쪽에 그 그룹의 코드값이 나옵니다.</div>
        </div>

        <div className="ui-main card">
          <div className="ui-main-h">
            <span>{current ? current.groupName : '그룹을 선택하세요'}</span>
            {current && <span className="cc-sub">{current.groupCode}</span>}
            <span className="ui-main-h-right">
              <span className="cc-count">총 {codes.length.toLocaleString()}건</span>
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => loadCodes()}>
                <IconRefresh size={14} />새로고침
              </button>
              <button type="button" className="ui-btn ui-btn-sm" onClick={() => openGroupModal('modify')}>
                <IconPencil size={14} />그룹 수정
              </button>
              <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={() => openCodeModal('add')}>
                <IconPlus size={14} />코드 추가
              </button>
            </span>
          </div>
          {current?.exampleHint && <div className="cc-hint-banner">{current.exampleHint}</div>}
          <div className="cc-grid">
              <DataGrid
                columns={columns}
                data={codes}
                loading={codesLoading}
                placeholder={'등록된 코드가 없습니다. "+ 코드 추가"로 등록해주세요.'}
                onRowDblClick={(row) => openCodeModal('modify', row)}
              />
          </div>
        </div>
      </div>

      {/* 코드 추가/수정 모달 */}
      <Modal
        open={codeModal !== null}
        title={codeModal === 'add'
          ? `코드 추가 — ${current?.groupName ?? ''}`
          : `코드 수정 — ${codeForm.codeValue}`}
        width={460}
        onClose={() => setCodeModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setCodeModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={saveCode} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormField
          label="코드값"
          required
          hint={isFixedEdit
            ? <span className="cc-fixed-hint">기본 제공 항목은 코드값(내부 식별자)을 바꿀 수 없습니다. 이름(설명)만 수정해주세요.</span>
            : null}
        >
          <input
            type="text"
            value={codeForm.codeValue}
            placeholder="예: kg, EA, 통"
            disabled={isFixedEdit}
            onChange={(e) => setCodeField('codeValue', e.target.value)}
          />
        </FormField>
        <FormField label="설명 (비워두면 코드값으로 자동 채워짐)">
          <input
            type="text"
            value={codeForm.codeName}
            placeholder="예: 킬로그램 (선택)"
            onChange={(e) => setCodeField('codeName', e.target.value)}
          />
        </FormField>
        <FormGrid>
          <FormField label="정렬순서">
            <input
              type="number"
              value={codeForm.sortOrder}
              placeholder="1"
              onChange={(e) => setCodeField('sortOrder', e.target.value)}
            />
          </FormField>
          <FormField label="사용여부">
            <select value={codeForm.useYn} onChange={(e) => setCodeField('useYn', e.target.value)}>
              <option value="Y">사용</option>
              <option value="N">미사용</option>
            </select>
          </FormField>
        </FormGrid>
      </Modal>

      {/* 그룹 추가/수정 모달 */}
      <Modal
        open={groupModal !== null}
        title={groupModal === 'add' ? '새 그룹 추가' : `그룹 수정 — ${groupForm.groupName}`}
        width={460}
        onClose={() => setGroupModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setGroupModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={saveGroup} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormField label="그룹코드 (영문 대문자, 숫자, 언더바)" required>
          <input
            type="text"
            value={groupForm.groupCode}
            placeholder="예: WORK_STATUS"
            disabled={groupModal === 'modify'} // 그룹코드는 식별자라 수정 시 고정
            onChange={(e) => setGroupField('groupCode', e.target.value)}
          />
        </FormField>
        <FormField label="그룹명" required>
          <input
            type="text"
            value={groupForm.groupName}
            placeholder="예: 작업상태"
            onChange={(e) => setGroupField('groupName', e.target.value)}
          />
        </FormField>
        <FormField
          label="예시 안내문 (선택, 실제 데이터 아님)"
          hint="코드 추가 화면에 안내문으로 표시됩니다. 코드를 강제로 넣지 않아도 그룹은 바로 생성됩니다."
        >
          <input
            type="text"
            value={groupForm.exampleHint}
            placeholder="예: 대기, 진행중, 완료, 보류"
            onChange={(e) => setGroupField('exampleHint', e.target.value)}
          />
        </FormField>
      </Modal>
    </Page>
  );
}
