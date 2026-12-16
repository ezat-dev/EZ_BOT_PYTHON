import { botGet, botPost } from './botApi';
import { botDelete, botPut } from './botHttpExtra';

// 권한 설정(adm_permission) — /bot/adm/permission
const BASE = '/bot/adm/permission';

const admPermissionApi = {
  /** 전체 리소스 [{ resourceKey, category, label, sortOrder }] */
  resources: () => botGet(`${BASE}/resources`),
  /** 내가 관리할 수 있는 대상 [{ id, userName, buso, gradeCode, gradeName, loginId }] */
  targets: () => botGet(`${BASE}/targets`),
  /** 대상에게 부여된 권한 [{ resourceKey, canRead, canCreate, canUpdate, canDelete }] (Y/N) */
  userPermissions: (userId) => botGet(`${BASE}/user/${userId}`),
  /** 저장(upsert) — permissions: [{ resourceKey, canRead, canCreate, canUpdate, canDelete }] (boolean) */
  save: (userId, permissions) => botPost(`${BASE}/save`, { userId, permissions }),
  /** { isMainAdmin } */
  whoami: () => botGet(`${BASE}/whoami`),

  // ── 권한그룹(템플릿) ──
  /** [{ id, templateName, description, createdBy, createdAt }] */
  templates: () => botGet(`${BASE}/templates`),
  templateItems: (id) => botGet(`${BASE}/templates/${id}/items`),
  /** { templateName, description, items } → 새 id */
  createTemplate: (body) => botPost(`${BASE}/templates`, body),
  updateTemplate: (id, body) => botPut(`${BASE}/templates/${id}`, body),
  deleteTemplate: (id) => botDelete(`${BASE}/templates/${id}`),
  applyTemplate: (id, targetUserId) => botPost(`${BASE}/templates/${id}/apply`, { targetUserId }),
};

export default admPermissionApi;
