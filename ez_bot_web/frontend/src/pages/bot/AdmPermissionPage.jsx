import { useEffect, useRef, useState } from 'react';
import { IconFolders, IconLock, IconPlus } from '@tabler/icons-react';
import admPermissionApi from '../../api/bot/admPermissionApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import PermMatrix, { buildPermValues, collectPermItems } from '../../components/bot/sys_permission/PermMatrix';
import './AdmPermissionPage.css';

/**
 * 권한 설정 — ez_bot adm_permission.jsp를 옮긴 것(메인관리자 전용 화면, 메뉴 key sys_permission).
 *
 * 왼쪽에서 관리 대상 계정(메인관리자 → 관리자/사용자/방문자)을 고르면, 오른쪽에 화면(리소스)별
 * 조회/저장/수정/삭제 체크 매트릭스가 탭으로 나온다. "저장"은 다섯 탭의 모든 항목을 한 번에 upsert한다.
 * 오른쪽 위 "적용할 권한그룹" 칩을 누르면 그 권한그룹(템플릿)을 지금 계정에 바로 적용한다.
 * "권한그룹 관리"(메인관리자만 보임 — /whoami)에서 권한그룹을 만들고/고치고/지운다.
 * 위임 자격·메인관리자 검사는 서버가 다시 한다(거부되면 403 문구를 토스트로 보여 준다).
 */

const GRADE_NAMES = { 0: '방문자', 1: '사용자', 2: '관리자' };

export default function AdmPermissionPage() {
  const toast = useToast();
  const confirm = useConfirm();

  const [resources, setResources] = useState([]);
  const [targets, setTargets] = useState(null); // null = 불러오는 중
  const [targetsError, setTargetsError] = useState(null);
  const [isMainAdmin, setIsMainAdmin] = useState(false);
  const [templates, setTemplates] = useState([]);

  const [currentTarget, setCurrentTarget] = useState(null);
  const [values, setValues] = useState({});
  const [matrixKey, setMatrixKey] = useState(0);
  const [permLoading, setPermLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedTemplateId, setSelectedTemplateId] = useState(null);
  const [applying, setApplying] = useState(false);
  const permSeqRef = useRef(0);

  // 권한그룹 관리 모달
  const [tplOpen, setTplOpen] = useState(false);
  const [tplList, setTplList] = useState(null);
  const [tplEditing, setTplEditing] = useState(null); // 수정 중인 템플릿 { id, templateName, description }
  const [tplName, setTplName] = useState('');
  const [tplDesc, setTplDesc] = useState('');
  const [tplValues, setTplValues] = useState({});
  const [tplMatrixKey, setTplMatrixKey] = useState(0);
  const [tplSaving, setTplSaving] = useState(false);

  // ===== 처음 불러오기: 리소스 → 대상/whoami/권한그룹 =====

  const loadTemplates = async () => {
    try {
      const data = await admPermissionApi.templates();
      const list = Array.isArray(data) ? data : [];
      setTemplates(list);
      return list;
    } catch {
      return null; // 원본도 칩 목록 실패는 조용히 넘겼다
    }
  };

  useEffect(() => {
    let alive = true;
    (async () => {
      let res;
      try {
        res = await admPermissionApi.resources();
      } catch (e) {
        if (alive) {
          setTargets([]);
          toast.error(getErrorMessage(e) || '리소스 목록 조회 실패');
        }
        return;
      }
      if (!alive) return;
      setResources(Array.isArray(res) ? res : []);

      admPermissionApi.targets()
        .then((data) => { if (alive) setTargets(Array.isArray(data) ? data : []); })
        .catch((e) => {
          if (!alive) return;
          setTargets([]);
          setTargetsError('대상 목록 조회 실패 (메인관리자만 접근 가능한 화면이에요)');
          toast.error(getErrorMessage(e));
        });
      admPermissionApi.whoami()
        .then((data) => { if (alive) setIsMainAdmin(Boolean(data?.isMainAdmin)); })
        .catch(() => {});
      loadTemplates();
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ===== 대상 선택 / 권한 불러오기 =====

  const loadUserPermissions = async (userId) => {
    const seq = ++permSeqRef.current;
    setPermLoading(true);
    try {
      const data = await admPermissionApi.userPermissions(userId);
      if (seq !== permSeqRef.current) return;
      setValues(buildPermValues(resources, data));
      setMatrixKey((k) => k + 1);
    } catch (e) {
      if (seq === permSeqRef.current) toast.error(getErrorMessage(e) || '권한 조회 실패');
    } finally {
      if (seq === permSeqRef.current) setPermLoading(false);
    }
  };

  const selectTarget = (t) => {
    if (!resources.length) {
      toast.error('리소스 목록을 아직 못 불러왔어요. 새로고침 후 다시 시도해주세요.');
      return;
    }
    setCurrentTarget(t);
    setSelectedTemplateId(null);
    setValues(buildPermValues(resources, []));
    setMatrixKey((k) => k + 1);
    loadUserPermissions(t.id);
  };

  const savePermissions = async () => {
    if (!currentTarget) return;
    setSaving(true);
    try {
      await admPermissionApi.save(currentTarget.id, collectPermItems(resources, values));
      toast.success('저장되었습니다.');
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  // ===== 권한그룹 칩 → 지금 계정에 적용 =====

  const onChipClick = async (t) => {
    if (!currentTarget) { toast.info('먼저 대상 계정을 선택해주세요.'); return; }
    if (selectedTemplateId === t.id) { setSelectedTemplateId(null); return; } // 다시 누르면 선택만 해제
    setSelectedTemplateId(t.id);
    const ok = await confirm({
      title: '권한그룹 적용',
      message: `'${t.templateName}' 권한그룹을 ${currentTarget.userName} 님에게 적용하시겠습니까?\n권한그룹에 들어 있는 항목의 권한이 바로 덮어써집니다.`,
      confirmText: '적용',
    });
    if (!ok) { setSelectedTemplateId(null); return; }
    setApplying(true);
    try {
      await admPermissionApi.applyTemplate(t.id, currentTarget.id);
      toast.success('권한그룹이 적용됐어요. 필요하면 조금씩 조정 후 다시 저장하세요.');
      loadUserPermissions(currentTarget.id);
    } catch (e) {
      toast.error(getErrorMessage(e) || '적용 중 오류가 발생했습니다.');
    } finally {
      setApplying(false);
    }
  };

  // ===== 권한그룹 관리 모달 (메인관리자 전용) =====

  const reloadTplList = async () => {
    const list = await loadTemplates();
    setTplList(list ?? []);
  };

  const resetTplForm = () => {
    setTplEditing(null);
    setTplName('');
    setTplDesc('');
    setTplValues(buildPermValues(resources, []));
    setTplMatrixKey((k) => k + 1);
  };

  const openTemplateManager = () => {
    setTplList(null);
    resetTplForm();
    setTplOpen(true);
    reloadTplList();
  };

  const editTemplate = async (t) => {
    setTplEditing(t);
    setTplName(t.templateName ?? '');
    setTplDesc(t.description ?? '');
    try {
      const items = await admPermissionApi.templateItems(t.id);
      setTplValues(buildPermValues(resources, items));
      setTplMatrixKey((k) => k + 1);
    } catch (e) {
      toast.error(getErrorMessage(e) || '권한그룹 항목 조회 실패');
    }
  };

  const saveTemplate = async (asNew) => {
    const templateName = tplName.trim();
    if (!templateName) { toast.info('권한그룹 이름을 입력해주세요.'); return; }
    const body = { templateName, description: tplDesc.trim(), items: collectPermItems(resources, tplValues) };
    const isEdit = !asNew && tplEditing;
    setTplSaving(true);
    try {
      if (isEdit) await admPermissionApi.updateTemplate(tplEditing.id, body);
      else await admPermissionApi.createTemplate(body);
      toast.success(asNew ? '새 권한그룹으로 저장되었습니다.' : (isEdit ? '권한그룹이 수정되었습니다.' : '권한그룹이 생성되었습니다.'));
      await reloadTplList();
      resetTplForm();
    } catch (e) {
      toast.error(getErrorMessage(e) || '저장 중 오류가 발생했습니다.');
    } finally {
      setTplSaving(false);
    }
  };

  const deleteTemplate = async (t) => {
    const ok = await confirm({
      title: '권한그룹 삭제',
      message: `'${t.templateName}' 권한그룹을 삭제하시겠습니까?\n(이미 적용된 계정의 권한에는 영향 없어요)`,
      confirmText: '삭제',
      danger: true,
    });
    if (!ok) return;
    try {
      await admPermissionApi.deleteTemplate(t.id);
      toast.success('삭제되었습니다.');
      if (tplEditing?.id === t.id) resetTplForm();
      if (selectedTemplateId === t.id) setSelectedTemplateId(null);
      reloadTplList();
    } catch (e) {
      toast.error(getErrorMessage(e) || '삭제 중 오류가 발생했습니다.');
    }
  };

  // ===== 화면 =====

  const renderTargets = () => {
    if (targets === null) return <div className="ui-side-empty">불러오는 중...</div>;
    if (targetsError) return <div className="ui-side-empty">{targetsError}</div>;
    if (targets.length === 0) return <div className="ui-side-empty">관리 가능한 대상 계정이 없습니다.</div>;
    return targets.map((t) => (
      <div
        key={t.id}
        className={`ui-row${currentTarget?.id === t.id ? ' is-sel' : ''}`}
        title={`${t.userName} (${t.loginId}${t.buso ? ` · ${t.buso}` : ''})`}
        onClick={() => selectTarget(t)}
      >
        <span className="ui-row-name">{t.userName}</span>
        <span className="ui-row-sub">({t.loginId}{t.buso ? ` · ${t.buso}` : ''})</span>
        <span className="ui-row-fill" />
        <span className="ui-row-meta">{GRADE_NAMES[t.gradeCode] || t.gradeName}</span>
      </div>
    ));
  };

  return (
    <Page>
      <PageHeader desc="bot_adm_permission · 계정별 화면 권한(조회/저장/수정/삭제)과 권한그룹 관리" />

      <div className="ui-split">
        <div className="ui-side">
          <div className="ui-side-h">
            <IconLock size={15} />권한 대상 선택
            {Array.isArray(targets) && targets.length > 0 && <span className="ui-row-meta">{targets.length}명</span>}
          </div>
          <div className="ui-side-scroll">{renderTargets()}</div>
          <div className="ui-side-foot">계정을 누르면 오른쪽에 화면별 권한이 나와요.</div>
        </div>

        <div className="ui-main card">
          <div className="ui-main-h">
            <span>{currentTarget ? `${currentTarget.userName} 님의 권한` : '계정을 선택해주세요'}</span>
            {currentTarget && (
              <span className="perm-main-sub">{currentTarget.loginId}{currentTarget.buso ? ` · ${currentTarget.buso}` : ''}</span>
            )}
            {isMainAdmin && (
              <span className="ui-main-h-right">
                <button type="button" className="ui-btn ui-btn-sm perm-btn-manage" onClick={openTemplateManager}>
                  <IconFolders size={14} />권한그룹 관리
                </button>
              </span>
            )}
          </div>

          <div className="perm-group-bar">
            <span className="perm-group-label">적용할 권한그룹</span>
            <div className="perm-chips">
              {templates.length === 0 && <span className="perm-chips-empty">등록된 권한그룹 없음</span>}
              {templates.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className={`perm-chip${selectedTemplateId === t.id ? ' is-selected' : ''}`}
                  title={t.description || undefined}
                  disabled={applying}
                  onClick={() => onChipClick(t)}
                >
                  {t.templateName}
                </button>
              ))}
            </div>
          </div>

          {!currentTarget ? (
            <div className="ui-main-empty">좌측에서 계정을 선택하면 권한 설정이 여기 나타납니다.</div>
          ) : (
            <div className="perm-main-body">
              <PermMatrix
                resources={resources}
                values={values}
                onChange={setValues}
                resetKey={matrixKey}
                tabExtra={(
                  <button
                    type="button"
                    className="ui-btn ui-btn-sm ui-btn-primary"
                    onClick={savePermissions}
                    disabled={saving || permLoading}
                  >
                    {saving ? '저장 중…' : '저장'}
                  </button>
                )}
              />
            </div>
          )}
        </div>
      </div>

      <Modal
        open={tplOpen}
        title="권한그룹 관리"
        width="min(900px, 90vw)"
        onClose={() => setTplOpen(false)}
        busy={tplSaving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setTplOpen(false)} disabled={tplSaving}>닫기</button>
            {tplEditing && (
              <button type="button" className="ui-btn ui-btn-outline-blue" onClick={() => saveTemplate(true)} disabled={tplSaving}>
                다른 이름으로 저장
              </button>
            )}
            <button type="button" className="ui-btn ui-btn-primary" onClick={() => saveTemplate(false)} disabled={tplSaving}>
              {tplSaving ? '저장 중…' : (tplEditing ? '수정 저장' : '권한그룹 저장')}
            </button>
          </>
        )}
      >
        <div className="ui-split perm-tpl-split">
          <div className="ui-side perm-tpl-side">
            <div className="ui-side-h">
              권한그룹
              {tplList?.length > 0 && <span className="ui-row-meta">{tplList.length}개</span>}
            </div>
            <div className="ui-side-top">
              <button type="button" className="ui-btn ui-btn-sm" onClick={resetTplForm} disabled={tplSaving}>
                <IconPlus size={13} />새 권한그룹
              </button>
            </div>
            <div className="ui-side-scroll">
              {tplList === null && <div className="ui-side-empty">불러오는 중...</div>}
              {tplList?.length === 0 && <div className="ui-side-empty">등록된 권한그룹이 없습니다.</div>}
              {tplList?.map((t) => (
                <div
                  key={t.id}
                  className={`ui-row${tplEditing?.id === t.id ? ' is-sel' : ''}`}
                  title={t.description || t.templateName}
                  onClick={() => editTemplate(t)}
                >
                  <span className="ui-row-name">{t.templateName}</span>
                  {t.description && <span className="ui-row-sub">{t.description}</span>}
                </div>
              ))}
            </div>
          </div>

          <div className="ui-main card">
            <div className="ui-main-h">
              <span>{tplEditing ? `"${tplEditing.templateName}" 수정` : '새 권한그룹 만들기'}</span>
              {tplEditing && (
                <span className="ui-main-h-right">
                  <button
                    type="button"
                    className="ui-btn ui-btn-sm ui-btn-outline-red"
                    onClick={() => deleteTemplate(tplEditing)}
                    disabled={tplSaving}
                  >
                    삭제
                  </button>
                </span>
              )}
            </div>
            <div className="perm-tpl-form">
              <div className="perm-tpl-inputs">
                <input
                  type="text"
                  value={tplName}
                  placeholder="권한그룹 이름 (예: 외부관리자)"
                  onChange={(e) => setTplName(e.target.value)}
                />
                <input type="text" value={tplDesc} placeholder="설명 (선택)" onChange={(e) => setTplDesc(e.target.value)} />
              </div>
              <PermMatrix
                resources={resources}
                values={tplValues}
                onChange={setTplValues}
                resetKey={tplMatrixKey}
              />
            </div>
          </div>
        </div>
      </Modal>
    </Page>
  );
}
