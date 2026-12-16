import { useEffect, useState } from 'react';
import { IconKey, IconPlus } from '@tabler/icons-react';
import { pyErrorMessage, quickChipApi } from '../../api/bot/sysPyApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { useBotAuth } from '../../context/BotAuthContext';
import './SysQuickChipPage.css';

/**
 * 고친 값을 칸에서 나갈 때(또는 Enter) 한 번 저장하는 입력칸 — 원본 Tabulator 셀 편집(cellEdited)을 옮긴 것.
 * 값이 그대로면 저장하지 않는다.
 */
function CommitInput({ value, onCommit, type = 'text', disabled, title, className }) {
  const [draft, setDraft] = useState(null);
  const shown = draft ?? (value ?? '');
  const commit = () => {
    if (draft === null) return;
    const v = type === 'number' ? (draft === '' ? '' : Number(draft)) : draft;
    setDraft(null);
    if (String(v) !== String(value ?? '')) onCommit(v);
  };
  return (
    <input
      type={type}
      className={className}
      value={shown}
      disabled={disabled}
      title={title}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && !e.nativeEvent.isComposing) e.currentTarget.blur();
        if (e.key === 'Escape') { setDraft(null); e.currentTarget.blur(); }
      }}
    />
  );
}

/**
 * 질문영역 선택(칩) 관리 — ez_bot sys_quick_chip.jsp를 옮긴 것. 전부 파이썬 API다.
 *
 * 챗봇 첫 화면의 안내 칩. 고정 3개(생산현황/부품매뉴얼/LOT·제품조회)는 메인관리자(ez_bot)만 문구를 고칠 수 있고,
 * 커스텀 칩(매뉴얼관리 문서분류 기반)은 권한을 받은 계정도 추가/삭제할 수 있다.
 * 권한 판정은 파이썬이 한다(/quick-chips/permission의 can_manage / is_main_admin) — 사용자 ID는 로그인 ID.
 */
export default function SysQuickChipPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const { me } = useBotAuth();
  const userId = me?.loginId || 'guest';

  const [perm, setPerm] = useState({ checked: false, canManage: false, isMainAdmin: false });
  const [chips, setChips] = useState([]);
  const [chipsLoading, setChipsLoading] = useState(false);
  const [form, setForm] = useState({ label: '', docType: '' });

  const loadChips = async (canManage = perm.canManage) => {
    setChipsLoading(true);
    try {
      const res = await quickChipApi.list(userId, canManage);
      setChips(res?.chips || []);
    } catch (e) {
      toast.error(pyErrorMessage(e, '칩 목록 조회 실패'));
    } finally {
      setChipsLoading(false);
    }
  };

  useEffect(() => {
    if (!me) return;
    let alive = true;
    loadChips(false); // 권한 확인 전에는 공개 목록(원본과 같다)
    quickChipApi.permission(userId).then((res) => {
      if (!alive) return;
      const p = { checked: true, canManage: !!res?.can_manage, isMainAdmin: !!res?.is_main_admin };
      setPerm(p);
      loadChips(p.canManage); // 권한을 확인한 뒤 다시 그려 버튼/편집 여부를 반영
    }, (e) => {
      if (alive) {
        setPerm({ checked: true, canManage: false, isMainAdmin: false });
        toast.error(pyErrorMessage(e, '권한 확인 실패'));
      }
    });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me, userId]);

  const saveChipField = async (row, field, value) => {
    if (!perm.canManage) return;
    if (row.is_fixed === 'Y' && !perm.isMainAdmin) {
      toast.error('고정칩은 메인관리자(ez_bot)만 수정할 수 있습니다.');
      loadChips();
      return;
    }
    try {
      if (row.auto) {
        // 분류코드 자동 칩 — 처음 고칠 때 그 doc_type 으로 칩 테이블에 저장한다(이후엔 일반 칩처럼 수정)
        const next = { label: row.label, sort_order: row.sort_order, use_yn: row.use_yn, [field]: value };
        const res = await quickChipApi.create(userId, next.label, row.doc_type, { sort_order: next.sort_order, use_yn: next.use_yn });
        if (res?.error) toast.error(res.message);
        loadChips();
        return;
      }
      const res = await quickChipApi.update(userId, row.id, { [field]: value });
      if (res?.error) { toast.error(res.message); loadChips(); return; }
      setChips((list) => list.map((c) => (c.id === row.id ? { ...c, [field]: value } : c)));
    } catch (e) {
      toast.error(pyErrorMessage(e, '수정 중 오류가 발생했습니다.'));
      loadChips();
    }
  };

  const createChip = async () => {
    const label = form.label.trim();
    if (!label) { toast.error('문구를 입력해주세요.'); return; }
    try {
      const res = await quickChipApi.create(userId, label, form.docType);
      if (res?.error) { toast.error(res.message); return; }
      setForm((f) => ({ ...f, label: '' }));
      loadChips();
    } catch (e) {
      toast.error(pyErrorMessage(e, '추가 중 오류가 발생했습니다.'));
    }
  };

  const deleteChip = async (row) => {
    if (row.is_fixed === 'Y' || row.auto || !perm.canManage) return;
    const ok = row.doc_active
      ? await confirm({
        title: '기본값으로 되돌리기',
        message: `'${row.label}' 칩에서 고친 문구·순서·사용여부를 지웁니다. 분류코드(${row.doc_type})가 사용중이라 기본 문구의 자동 칩으로 다시 보입니다.`,
        confirmText: '되돌리기',
      })
      : await confirm({ title: '칩 삭제', message: `'${row.label}' 칩을 삭제하시겠습니까?`, confirmText: '삭제', danger: true });
    if (!ok) return;
    try {
      const res = await quickChipApi.remove(userId, row.id);
      if (res?.error) { toast.error(res.message); return; }
      loadChips();
    } catch (e) {
      toast.error(pyErrorMessage(e, '삭제 중 오류가 발생했습니다.'));
    }
  };

  const { canManage, isMainAdmin } = perm;

  return (
    <Page>
      <PageHeader
        desc="챗봇 초기 화면에 보이는 안내 칩을 관리합니다. 고정 3개(생산현황/부품매뉴얼/LOT·제품조회)는 메인관리자(ez_bot)만 문구를 수정할 수 있고, 공통관리에 등록된 매뉴얼 분류코드는 '자동' 칩으로 함께 보이며, 문구·순서·사용여부를 여기서 바꿀 수 있습니다(권한을 부여받은 계정도 가능)."
      />

      <div className="ui-split">
        <div className="ui-main card">
          <div className="ui-main-h">
            칩 목록
            <span className="ui-main-h-right qchip-count">{chipsLoading ? '불러오는 중…' : `${chips.length}개`}</span>
          </div>
          <div className="qchip-table-box">
            <table className="qchip-table">
              <thead>
                <tr>
                  <th style={{ width: 80 }}>구분</th>
                  <th>문구</th>
                  <th style={{ width: '30%' }}>매뉴얼분류(doc_type)</th>
                  <th style={{ width: 80 }}>순서</th>
                  <th style={{ width: 60 }}>사용</th>
                  <th style={{ width: 110 }} />
                </tr>
              </thead>
              <tbody>
                {chips.length === 0 && (
                  <tr><td colSpan={6} className="qchip-empty">{chipsLoading ? '불러오는 중…' : '등록된 칩이 없습니다.'}</td></tr>
                )}
                {chips.map((c) => {
                  const fixed = c.is_fixed === 'Y';
                  const lockedFixed = fixed && !isMainAdmin;
                  return (
                    <tr key={c.id ?? c.chip_key} className={c.use_yn === 'N' ? 'qchip-off' : undefined}>
                      <td className="is-center">
                        <span
                          className={`qchip-badge ${fixed ? 'is-fixed' : c.auto ? 'is-auto' : 'is-custom'}`}
                          title={c.auto ? '공통관리 분류코드(DOC_TYPE)로 자동 생성된 칩 — 고치면 이 화면 설정으로 저장됩니다' : undefined}
                        >
                          {fixed ? '고정' : c.auto ? '자동' : '커스텀'}
                        </span>
                      </td>
                      <td>
                        {canManage ? (
                          <CommitInput
                            className="qchip-cell-input"
                            value={c.label}
                            disabled={lockedFixed}
                            title={lockedFixed ? '고정칩은 메인관리자(ez_bot)만 수정할 수 있습니다.' : undefined}
                            onCommit={(v) => saveChipField(c, 'label', v)}
                          />
                        ) : c.label}
                      </td>
                      <td>{c.doc_type || <span className="qchip-dim">-</span>}</td>
                      <td className="is-center">
                        {canManage ? (
                          <CommitInput
                            type="number"
                            className="qchip-cell-input"
                            value={c.sort_order}
                            disabled={lockedFixed}
                            title={lockedFixed ? '고정칩은 메인관리자(ez_bot)만 수정할 수 있습니다.' : undefined}
                            onCommit={(v) => saveChipField(c, 'sort_order', v)}
                          />
                        ) : c.sort_order}
                      </td>
                      <td className="is-center">
                        {fixed ? <span className="qchip-dim">항상</span> : (
                          <input
                            type="checkbox"
                            checked={c.use_yn !== 'N'}
                            disabled={!canManage}
                            title="끄면 챗봇 첫 화면에 보이지 않습니다"
                            onChange={(e) => saveChipField(c, 'use_yn', e.target.checked ? 'Y' : 'N')}
                          />
                        )}
                      </td>
                      <td className="is-center">
                        {!fixed && !c.auto && canManage && (
                          c.doc_active ? (
                            <button type="button" className="ui-btn ui-btn-sm" onClick={() => deleteChip(c)}>
                              기본값으로
                            </button>
                          ) : (
                            <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red" onClick={() => deleteChip(c)}>
                              삭제
                            </button>
                          )
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        <div className="qchip-side">
          {perm.checked && !canManage && (
            <div className="card qchip-card">
              <div className="card-h">칩 관리</div>
              <div className="qchip-card-body qchip-note">
                칩 관리 권한이 없어 조회만 가능합니다. 권한이 필요하면 메인관리자(ez_bot)에게 요청해주세요.
              </div>
            </div>
          )}

          {perm.checked && canManage && (
            <div className="card qchip-card">
              <div className="card-h">커스텀 칩 추가</div>
              <div className="qchip-card-body">
                <div className="qchip-form-grid">
                  <div className="qchip-form-row">
                    <label>문구 (화면에 보일 텍스트)</label>
                    <input
                      type="text"
                      value={form.label}
                      placeholder="예: 품질보고서가 궁금하신가요?"
                      onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
                    />
                  </div>
                  <div className="qchip-form-row">
                    <label>매뉴얼 분류 (DOC_TYPE) — 매뉴얼관리에 등록된 분류명과 정확히 일치해야 합니다</label>
                    <input
                      type="text"
                      value={form.docType}
                      placeholder="예: 품질보고서"
                      onChange={(e) => setForm((f) => ({ ...f, docType: e.target.value }))}
                    />
                  </div>
                </div>
                <button type="button" className="ui-btn ui-btn-primary" onClick={createChip}>
                  <IconPlus size={15} />추가
                </button>
              </div>
            </div>
          )}

          {isMainAdmin && (
            <div className="card qchip-card">
              <div className="card-h qchip-card-h"><IconKey size={15} /> 칩 관리 권한 부여</div>
              <div className="qchip-card-body qchip-note">
                칩 관리 권한은 <b>시스템관리 › 권한 설정</b>에서 계정을 고른 뒤
                <b> 챗봇 위젯 › 질문영역 칩 관리</b>의 수정 권한을 켜서 부여합니다.
                메인관리자는 따로 부여하지 않아도 항상 관리할 수 있습니다.
              </div>
            </div>
          )}
        </div>
      </div>
    </Page>
  );
}
