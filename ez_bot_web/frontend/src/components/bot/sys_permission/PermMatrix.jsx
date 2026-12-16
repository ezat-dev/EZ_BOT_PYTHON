import { useEffect, useState } from 'react';

/**
 * 탭 + 체크박스 권한 매트릭스 — ez_bot adm_permission.jsp의 createTabbedMatrix를 옮긴 것.
 * 대상자 권한 화면과 권한그룹 만들기 화면이 같이 쓴다.
 *
 * - 탭: bot_adm_resource.category 별(기준관리/챗봇관리/시스템관리/시스템관리(상세)/챗봇 위젯관리)
 * - "시스템관리(상세)" 탭은 "시스템관리" 탭의 "시스템 설정"(sidebar.sys_settings) 조회 권한이 켜져야만 열린다.
 * - 행 맨 앞 "전체허가"는 그 행의 조회/저장/수정/삭제를 한꺼번에 켜고 끈다.
 * - 열 제목의 체크박스는 지금 탭의 그 열 전체를 켜고 끈다.
 *
 * 값은 화면이 들고 있다(제어 컴포넌트): values = { [resourceKey]: { canRead, canCreate, canUpdate, canDelete } } (boolean)
 *
 * @param resetKey 바뀌면 첫 탭(기준관리)으로 돌아간다 — 다른 사람/권한그룹을 불러왔을 때
 */

export const CATEGORY_TABS = [
  { key: 'standard_mgmt', label: '기준관리' },
  { key: 'chatbot_mgmt', label: '챗봇관리' },
  { key: 'system_mgmt', label: '시스템관리' },
  { key: 'system_detail', label: '시스템관리(상세)' },
  { key: 'chat_widget', label: '챗봇 위젯관리' },
];
export const CRUD_FIELDS = ['canRead', 'canCreate', 'canUpdate', 'canDelete'];
const CRUD_TITLES = { canRead: '조회', canCreate: '저장', canUpdate: '수정', canDelete: '삭제' };
const SYS_SETTINGS_KEY = 'sidebar.sys_settings';
const EMPTY_PERM = { canRead: false, canCreate: false, canUpdate: false, canDelete: false };

const isOn = (v) => v === 'Y' || v === true;

/** 서버 권한 목록([{resourceKey, canRead:'Y'…}]) → 모든 리소스의 boolean 값 */
export function buildPermValues(resources, permList) {
  const permMap = {};
  (permList ?? []).forEach((p) => { permMap[p.resourceKey] = p; });
  const values = {};
  resources.forEach((r) => {
    const p = permMap[r.resourceKey] ?? {};
    values[r.resourceKey] = {
      canRead: isOn(p.canRead),
      canCreate: isOn(p.canCreate),
      canUpdate: isOn(p.canUpdate),
      canDelete: isOn(p.canDelete),
    };
  });
  return values;
}

/** 저장용 목록 — 원본 collectAll처럼 다섯 탭에 속한 리소스 전부 */
export function collectPermItems(resources, values) {
  const cats = CATEGORY_TABS.map((t) => t.key);
  const out = [];
  cats.forEach((cat) => {
    resources.filter((r) => r.category === cat).forEach((r) => {
      const v = values[r.resourceKey] ?? EMPTY_PERM;
      out.push({ resourceKey: r.resourceKey, ...EMPTY_PERM, ...v });
    });
  });
  return out;
}

export default function PermMatrix({ resources, values, onChange, resetKey, tabExtra, height = '100%' }) {
  const [activeTab, setActiveTab] = useState('standard_mgmt');
  const detailUnlocked = Boolean(values[SYS_SETTINGS_KEY]?.canRead);

  useEffect(() => { setActiveTab('standard_mgmt'); }, [resetKey]);

  // 잠기는 순간 상세 탭을 보고 있었다면 첫 탭으로
  useEffect(() => {
    if (!detailUnlocked && activeTab === 'system_detail') setActiveTab('standard_mgmt');
  }, [detailUnlocked, activeTab]);

  const rows = resources.filter((r) => r.category === activeTab);
  const get = (key) => values[key] ?? EMPTY_PERM;

  const update = (patches) => {
    const next = { ...values };
    Object.entries(patches).forEach(([key, patch]) => { next[key] = { ...get(key), ...patch }; });
    onChange(next);
  };

  const toggleCell = (key, field) => update({ [key]: { [field]: !get(key)[field] } });

  const toggleRowAll = (key) => {
    const all = CRUD_FIELDS.every((f) => get(key)[f]);
    update({ [key]: Object.fromEntries(CRUD_FIELDS.map((f) => [f, !all])) });
  };

  const columnAll = (field) => rows.length > 0 && rows.every((r) => get(r.resourceKey)[field]);
  const toggleColumn = (field) => {
    if (rows.length === 0) return;
    const newVal = !columnAll(field);
    update(Object.fromEntries(rows.map((r) => [r.resourceKey, { [field]: newVal }])));
  };

  return (
    <div className="perm-matrix" style={{ height }}>
      <div className="perm-tabbar">
        <div className="perm-tabs">
          {CATEGORY_TABS.map((t) => {
            const locked = t.key === 'system_detail' && !detailUnlocked;
            return (
              <button
                key={t.key}
                type="button"
                className={`perm-tab${activeTab === t.key ? ' is-active' : ''}${locked ? ' is-locked' : ''}`}
                title={locked ? '먼저 "시스템관리" 탭에서 "시스템 설정"의 조회 권한을 켜주세요.' : undefined}
                onClick={() => { if (!locked) setActiveTab(t.key); }}
              >
                {t.label}
              </button>
            );
          })}
        </div>
        {tabExtra}
      </div>

      <div className="perm-table-wrap">
        <table className="perm-table">
          <thead>
            <tr>
              <th className="perm-col-label">항목</th>
              <th className="perm-col-cb">전체허가</th>
              {CRUD_FIELDS.map((f) => (
                <th key={f} className="perm-col-cb is-clickable" onClick={() => toggleColumn(f)}>
                  <span className="perm-head-cb">
                    <input type="checkbox" readOnly tabIndex={-1} checked={columnAll(f)} />
                    {CRUD_TITLES[f]}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={6} className="perm-empty">항목이 없습니다.</td></tr>
            )}
            {rows.map((r) => {
              const v = get(r.resourceKey);
              const all = CRUD_FIELDS.every((f) => v[f]);
              return (
                <tr key={r.resourceKey}>
                  <td className="perm-col-label">{r.label}</td>
                  <td className="perm-col-cb is-clickable" onClick={() => toggleRowAll(r.resourceKey)}>
                    <input type="checkbox" readOnly tabIndex={-1} checked={all} />
                  </td>
                  {CRUD_FIELDS.map((f) => (
                    <td key={f} className="perm-col-cb is-clickable" onClick={() => toggleCell(r.resourceKey, f)}>
                      <input type="checkbox" readOnly tabIndex={-1} checked={v[f]} />
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
