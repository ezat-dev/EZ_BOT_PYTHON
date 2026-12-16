import { useCallback, useEffect, useMemo, useState } from 'react';
import admSysApi from '../../api/bot/admSysApi';
import { getErrorMessage } from '../../api/bot/botApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useFacilities } from '../../components/bot/FacilitySelect';
import { useBotAuth } from '../../context/BotAuthContext';
import DbSourceTab from '../../components/bot/sysSettings/DbSourceTab';
import FacMapTab from '../../components/bot/sysSettings/FacMapTab';
import FacSourceTab from '../../components/bot/sysSettings/FacSourceTab';
import LogoIconTab from '../../components/bot/sysSettings/LogoIconTab';
import ScreenPrefsTab from '../../components/bot/sysSettings/ScreenPrefsTab';
import './SysSettingsPage.css';

/* 왼쪽 목록 항목. perm은 bot_adm_resource 키 — 원본 BotMainController.initBotAdmSysSetting이
   hasPermission(…, "read")로 계산해 JSP에 넘기던 것과 같은 판정(me.isMainAdmin || me.perms[키])을 한다. */
const TABS = [
  { key: 'db', label: 'DB 접속 설정', perm: 'sys_settings.db' },
  { key: 'facmap', label: '설비 매핑', perm: 'sys_settings.mapping' },
  { key: 'facsource', label: '설비 실시간 출처', perm: 'sys_settings.mapping' },
  // 동기화 스케줄은 2026-11-29 시스템관리 › 동기화 스케줄 메뉴로 옮겼다
  // 2026-12-03: 알림 설정은 PLC관리 › 알람 관리의 [알림 설정] 탭으로 옮김
  { key: 'logoicon', label: '로고/아이콘 관리', perm: 'sys_settings.logo_icon' },
  // 2026-12-15: 관리 화면 테마색·글씨 크기 — 내 화면에만 적용되는 설정이라 이 화면에 들어올 수 있으면 누구나
  { key: 'screen', label: '화면 설정', perm: null },
];

/**
 * 시스템 설정 — ez_bot sys_settings.jsp를 옮긴 것.
 * 왼쪽에서 항목을 고르면 오른쪽에 그 설정 화면이 열린다(권한 있는 항목만 보인다).
 * MES 소스 목록은 DB 접속/설비 매핑/동기화 이력 필터가 같이 쓰므로 여기서 들고 있다.
 */
export default function SysSettingsPage() {
  const toast = useToast();
  const { me } = useBotAuth();
  const facilities = useFacilities();

  const tabs = useMemo(
    () => TABS.filter((t) => me && (t.perm === null || me.isMainAdmin || me.perms?.[t.perm])),
    [me],
  );
  const [active, setActive] = useState(null);

  // 처음엔 실제로 보이는 첫 항목을 연다(권한에 따라 'db'가 없을 수도 있다)
  useEffect(() => {
    if (!tabs.some((t) => t.key === active)) setActive(tabs[0]?.key ?? null);
  }, [tabs, active]);

  const [sources, setSources] = useState([]);
  const [sourcesLoaded, setSourcesLoaded] = useState(false);

  const reloadSources = useCallback(async () => {
    try {
      setSources((await admSysApi.sourceConnList()) ?? []);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSourcesLoaded(true);
    }
  }, [toast]);

  useEffect(() => {
    reloadSources();
  }, [reloadSources]);

  return (
    <Page>
      <PageHeader desc="MES 소스 DB 접속 · 설비 매핑 · 로고/아이콘 · 화면(테마색·글씨 크기) 설정" />

      {tabs.length === 0 ? (
        <div className="sset-wrap">
          <div className="sset-empty" style={{ padding: 60 }}>
            이 화면에 접근할 수 있는 권한이 없습니다. 메인관리자에게 문의해주세요.
          </div>
        </div>
      ) : (
        <div className="ui-split">
          <div className="ui-side">
            <div className="ui-side-h">설정 항목</div>
            <div className="ui-side-scroll">
              {tabs.map((t) => (
                <div
                  key={t.key}
                  role="button"
                  tabIndex={0}
                  className={`ui-row${active === t.key ? ' is-sel' : ''}`}
                  onClick={() => setActive(t.key)}
                  onKeyDown={(e) => { if (e.key === 'Enter') setActive(t.key); }}
                >
                  <span className="ui-row-name">{t.label}</span>
                </div>
              ))}
            </div>
            <div className="ui-side-foot">항목을 선택하면 오른쪽에 설정 화면이 표시됩니다.</div>
          </div>

          <div className={`sset-content${active === 'notify' ? ' is-flex' : ''}`}>
            {active === 'db' && <DbSourceTab sources={sources} loaded={sourcesLoaded} reloadSources={reloadSources} />}
            {active === 'facmap' && <FacMapTab sources={sources} facilities={facilities} />}
            {active === 'facsource' && <FacSourceTab sources={sources} />}
            {active === 'logoicon' && <LogoIconTab />}
            {active === 'screen' && <ScreenPrefsTab />}
          </div>
        </div>
      )}
    </Page>
  );
}
