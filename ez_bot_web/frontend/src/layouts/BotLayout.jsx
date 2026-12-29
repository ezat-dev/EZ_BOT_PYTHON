import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
} from '@tabler/icons-react';
import BOT_MENU_GROUPS, { findBotMenu } from '../constants/botMenu';
import { useBotAuth } from '../context/BotAuthContext';
import { botTestLogin } from '../api/bot/botMainApi';
import { refreshFacilities } from '../components/bot/FacilitySelect';
import { ToastProvider } from '../components/common/Toast';
import { ConfirmProvider } from '../components/common/ConfirmDialog';
import ChatbotWidget from '../components/bot/ChatbotWidget';
import PortalAlarmModal from '../components/bot/PortalAlarmModal';
import useLogoIcon from '../hooks/useLogoIcon';
import '../styles/common.css';
import '../styles/bot.css';
import '../styles/theme.css';
import { FONT_DEFAULT, FONT_PTS, THEME_DEFAULT, THEMES, UiPrefsContext } from '../context/UiPrefsContext';

const FONT_KEY = 'bot_font_pt';

const COLLAPSE_KEY = 'bot_sidebar_collapsed';     // '1' = 사이드바를 완전히 닫음
const SIDE_W_KEY = 'bot_sidebar_w';                // 사용자별 너비(px)
const GROUPS_KEY = 'bot_sidebar_closed_groups';    // 사용자별 접은 분류 key 목록
const SIDE_W_DEFAULT = 220;
const SIDE_W_MIN = 160;
const SIDE_W_MAX = 400;
const THEME_KEY = 'bot_theme';
function readFontPt(loginId) {
  try {
    const v = Number(localStorage.getItem(`${FONT_KEY}:${loginId || ''}`) || localStorage.getItem(FONT_KEY));
    return FONT_PTS.includes(v) ? v : FONT_DEFAULT;
  } catch {
    return FONT_DEFAULT;
  }
}

/** 사용자별로 기억 — 이 브라우저의 localStorage (사이드바 접기와 같은 방식) */
function readTheme(loginId) {
  try {
    const v = localStorage.getItem(`${THEME_KEY}:${loginId || ''}`) || localStorage.getItem(THEME_KEY);
    return THEMES.some((t) => t.v === v) ? v : THEME_DEFAULT;
  } catch {
    return THEME_DEFAULT;
  }
}

// ⚠️ 테스트 전용 — ez_bot main.jsp 드롭다운에 박혀 있던 계정 그대로. 등급은 bot_mst_user가 정한다(라벨은 참고용).
const TEST_ACCOUNTS = [
  { id: 'bot', label: '메인관리자' },
  { id: 'ez', label: '관리자' },
  { id: 'hjko', label: '사용자' },
  // 설비별 계정(2026-12-07) — 일반 사용자 + 볼 수 있는 설비 하나(bot_adm_user_facility)
  { id: 'batch', label: '배치로 담당' },
  { id: 'mesh', label: '메시벨트로 담당' },
  { id: 'cont', label: '공통연속로 담당' },
  { id: 'guest', label: '방문자' },
];

function readCollapsed() {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === '1';
  } catch {
    return false;
  }
}

function readJson(key, fallback) {
  try {
    const v = JSON.parse(localStorage.getItem(key) || 'null');
    return v ?? fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* 저장 못 해도 이번 화면에는 적용된다 */ }
}

const clampW = (w) => Math.max(SIDE_W_MIN, Math.min(SIDE_W_MAX, Math.round(w)));

function formatToday(now) {
  const days = ['일', '월', '화', '수', '목', '금', '토'];
  const pad = (n) => String(n).padStart(2, '0');
  return `${now.getFullYear()}.${pad(now.getMonth() + 1)}.${pad(now.getDate())} (${days[now.getDay()]}) `
    + `${pad(now.getHours())}:${pad(now.getMinutes())}`;
}

/**
 * EZ BOT 관리 포털 공통 뼈대 — ez_bot(JSP) main.jsp를 옮긴 것.
 *
 *   ┌──────────┬────────────────────────────────────────┐
 *   │ EZ BOT   │ EZ BOT 관리 > 화면명     날짜  사용자  │
 *   │ 기준관리 ├────────────────────────────────────────┤
 *   │  설비 …  │                                        │
 *   │ 챗봇관리 │            화면 내용(Outlet)           │
 *   │ 시스템…  │                                        │
 *   └──────────┴────────────────────────────────────────┘
 *
 * main.jsp는 iframe에 화면을 갈아 끼웠지만 여기서는 라우트로 바꾼다. SCADA(HMI) 화면과 달리
 * 1920 고정 스테이지가 아니라 일반 웹 관리화면이므로 스타일도 styles/bot.css로 따로 둔다.
 */
export default function BotLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { me, canViewMenu, reload } = useBotAuth();
  const logoIcon = useLogoIcon();
  const [logoBroken, setLogoBroken] = useState(false);
  useEffect(() => { setLogoBroken(false); }, [logoIcon.logo]);

  // 브라우저 탭 — 제목은 EZ BOT, 아이콘은 등록된 챗봇 아이콘(있으면)
  useEffect(() => {
    document.title = 'EZ BOT';
    if (!logoIcon.icon) return;
    let link = document.querySelector("link[rel~='icon']");
    if (!link) {
      link = document.createElement('link');
      link.rel = 'icon';
      document.head.appendChild(link);
    }
    link.href = logoIcon.icon;
  }, [logoIcon.icon]);

  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [switching, setSwitching] = useState(false);
  const [closedGroups, setClosedGroups] = useState(() => new Set(readJson(`${GROUPS_KEY}:${me?.loginId || ''}`, [])));
  const [sideW, setSideW] = useState(() => clampW(readJson(`${SIDE_W_KEY}:${me?.loginId || ''}`, SIDE_W_DEFAULT)));
  const dragRef = useRef(null);
  const [now, setNow] = useState(() => new Date());
  const [theme, setTheme] = useState(() => readTheme(me?.loginId));
  const [fontPt, setFontPt] = useState(() => readFontPt(me?.loginId));
  useEffect(() => { setFontPt(readFontPt(me?.loginId)); }, [me?.loginId]);
  const uiPrefs = useMemo(() => ({ theme, setTheme, fontPt, setFontPt }), [theme, fontPt]);
  useEffect(() => {
    try {
      localStorage.setItem(`${FONT_KEY}:${me?.loginId || ''}`, String(fontPt));
      localStorage.setItem(FONT_KEY, String(fontPt));
    } catch {
      // 저장 못 해도 이번 화면에는 적용된다
    }
  }, [fontPt, me?.loginId]);

  // 로그인 계정이 바뀌면 그 사람의 테마로
  useEffect(() => { setTheme(readTheme(me?.loginId)); }, [me?.loginId]);

  // <html data-theme> — 모달·토스트처럼 루트 밖에 그려지는 것도 같은 색을 받는다
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem(`${THEME_KEY}:${me?.loginId || ''}`, theme);
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      // 저장 못 해도 이번 화면에는 적용된다
    }
  }, [theme, me?.loginId]);

  const current = findBotMenu(location.pathname);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 30000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0');
    } catch {
      // 저장 못 해도 접기 자체는 동작한다
    }
  }, [collapsed]);

  // 로그인 계정이 바뀌면 그 사람의 너비·접은 분류로
  useEffect(() => {
    setSideW(clampW(readJson(`${SIDE_W_KEY}:${me?.loginId || ''}`, SIDE_W_DEFAULT)));
    setClosedGroups(new Set(readJson(`${GROUPS_KEY}:${me?.loginId || ''}`, [])));
  }, [me?.loginId]);

  const toggleGroup = (key) => {
    setClosedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      writeJson(`${GROUPS_KEY}:${me?.loginId || ''}`, [...next]);
      return next;
    });
  };

  // ── 사이드바 너비 — 오른쪽 경계 6px 핸들을 끌어서 조절, 더블클릭이면 기본 220px ──
  const onDragMove = useCallback((e) => {
    const d = dragRef.current;
    if (!d) return;
    setSideW(clampW(d.w + e.clientX - d.x));
  }, []);
  const onDragEnd = useCallback(() => {
    if (!dragRef.current) return;
    dragRef.current = null;
    document.body.classList.remove('bot-resizing');
    window.removeEventListener('pointermove', onDragMove);
    window.removeEventListener('pointerup', onDragEnd);
    setSideW((w) => { writeJson(`${SIDE_W_KEY}:${me?.loginId || ''}`, w); return w; });
  }, [onDragMove, me?.loginId]);
  const onDragStart = (e) => {
    e.preventDefault();
    dragRef.current = { x: e.clientX, w: sideW };
    document.body.classList.add('bot-resizing');
    window.addEventListener('pointermove', onDragMove);
    window.addEventListener('pointerup', onDragEnd);
  };
  const resetWidth = () => {
    setSideW(SIDE_W_DEFAULT);
    writeJson(`${SIDE_W_KEY}:${me?.loginId || ''}`, SIDE_W_DEFAULT);
  };
  useEffect(() => () => {
    window.removeEventListener('pointermove', onDragMove);
    window.removeEventListener('pointerup', onDragEnd);
  }, [onDragMove, onDragEnd]);

  const switchAccount = async (id) => {
    if (!id) return;
    setSwitching(true);
    try {
      await botTestLogin(id);
      refreshFacilities(); // 설비 목록은 사람마다 다르다(사용자별 설비 제한)
      await reload();

      // 바뀐 계정이 지금 화면을 볼 권한이 없을 수 있으니 포털 홈으로 돌아간다
      navigate('/bot', { replace: true });
    } catch {
      window.alert('계정 전환에 실패했습니다. 백엔드가 떠 있는지 확인해 주세요.');
    } finally {
      setSwitching(false);
    }
  };

  // 권한 응답 전에는 메뉴를 그리지 않는다 — 다 보였다가 사라지는 깜빡임을 막는다.
  const groups = me
    ? BOT_MENU_GROUPS
      .map((g) => ({ ...g, items: g.items.filter((it) => !it.hidden && canViewMenu(it)) }))
      .filter((g) => g.items.length > 0)
    : [];

  const displayName = me?.userName || me?.loginId || '';

  return (
    <UiPrefsContext.Provider value={uiPrefs}>
    {/* --bot-zoom: 글씨 크기 배율 — 본문(.bot-content)과 본문 밖 팝업(확인창·토스트·알람 창)에 쓴다 (theme.css) */}
    <div className={`bot-root ui-theme${collapsed ? ' is-collapsed' : ''}`} style={{ '--side-w': `${sideW}px`, '--bot-zoom': fontPt / FONT_DEFAULT }}>
      {/* 토스트·확인창은 .ui-theme 안에 그려져야 공통 스타일을 받는다 — 그래서 루트 div 안쪽에 둔다 */}
      <ToastProvider>
      <ConfirmProvider>
      <nav className="bot-sidebar" aria-hidden={collapsed}>
        <div className="bot-sb-top">
          <Link to="/bot" className="bot-sb-logo" title="EZ BOT 관리 홈">
            {/* 시스템 설정 › 로고/아이콘 관리의 메인 로고 — 등록이 없거나 깨지면 기본 마크 + 글자 */}
            {logoIcon.logo && !logoBroken ? (
              <img className="bot-sb-logo-img" src={logoIcon.logo} alt="EZ BOT" onError={() => setLogoBroken(true)} />
            ) : (
              <>
                <span className="bot-sb-mark" aria-hidden="true" />
                <span className="bot-sb-logo-text">EZ <b>BOT</b></span>
              </>
            )}
          </Link>
          <button type="button" className="bot-sb-close" onClick={() => setCollapsed(true)} title="메뉴 닫기">
            <IconLayoutSidebarLeftCollapse size={17} stroke={1.75} />
            <span>접기</span>
          </button>
        </div>

        <div className="bot-sb-body">
          {groups.map((g) => {
            const open = !closedGroups.has(g.key);
            return (
              <div key={g.key} className="bot-sb-group">
                <button
                  type="button"
                  className={`bot-sb-group-header${open ? '' : ' is-closed'}`}
                  onClick={() => toggleGroup(g.key)}
                  aria-expanded={open}
                >
                  <span className="bot-sb-group-name">{g.label}</span>
                  <span className="bot-sb-group-sign" aria-hidden="true">{open ? '-' : '+'}</span>
                </button>
                {open && (
                  <div className="bot-sb-group-body">
                    {g.items.map((item) => (
                      <NavLink
                        key={item.key}
                        to={item.path}
                        end
                        className={({ isActive }) => `bot-sb-item${isActive ? ' is-active' : ''}`}
                      >
                        <span className="bot-sb-label">{item.label}</span>
                      </NavLink>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div
          className="bot-sb-resizer"
          onPointerDown={onDragStart}
          onDoubleClick={resetWidth}
          title="끌어서 너비 조절 (더블클릭: 기본 너비)"
          role="separator"
          aria-orientation="vertical"
        />
      </nav>

      <div className="bot-main">
        <header className="bot-topbar">
          {collapsed && (
            <button type="button" className="bot-sb-open" onClick={() => setCollapsed(false)} title="메뉴 열기">
              <IconLayoutSidebarLeftExpand size={17} stroke={1.75} />
              <span>메뉴 열기</span>
            </button>
          )}
          <div className="bot-topbar-heading">
            <div className="bot-topbar-breadcrumb">
              {current ? `EZ BOT 관리 > ${current.groupLabel}` : 'EZ BOT 관리'}
            </div>
            <h1 className="bot-topbar-title">{current?.label ?? '메인'}</h1>
          </div>

          <div className="bot-topbar-right">
            <span className="bot-topbar-date">{formatToday(now)}</span>
            {/* 테마색·글씨 크기는 2026-12-15 시스템 설정 › 화면 설정으로 옮겼다 */}
            {/* ⚠️ 테스트 전용 — ez_bot main.jsp와 같은 계정 전환. MES 로그인을 붙이면 지운다. */}
            <select
              className="bot-test-account"
              value=""
              onChange={(e) => switchAccount(e.target.value)}
              disabled={switching}
              title="테스트 계정 전환"
            >
              <option value="">테스트 계정 전환</option>
              {TEST_ACCOUNTS.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.id} ({a.label}){me?.loginId === a.id ? ' (현재)' : ''}
                </option>
              ))}
            </select>
            {displayName && (
              <span className="bot-user-chip">
                <span className="bot-user-avatar">{displayName.charAt(0).toUpperCase()}</span>
                <span className="bot-user-name">{displayName}</span>
                {me?.isMainAdmin && <span className="bot-user-grade">메인관리자</span>}
                {!me?.isMainAdmin && me?.isAdmin && <span className="bot-user-grade">관리자</span>}
              </span>
            )}
          </div>
        </header>

        {/* 글씨 크기 — 화면마다 글자 크기가 px 로 고정돼 있어 본문 영역 전체 배율(zoom)로 키운다. 챗봇 위젯은 이 밖이라 영향 없음 */}
        <main className="bot-content">
          <Outlet />
        </main>
      </div>

      {/* 오른쪽 아래 챗봇 — 원본 main.jsp의 chatbot-loader.js. 계정을 바꾸면 그 사용자로 새로 띄운다. */}
      {me && <ChatbotWidget key={me.loginId} userId={me.loginId || 'guest'} />}
      {/* 관리 화면 정중앙 알람 창 (2026-12-07) — 위젯을 닫아 두어도 새 알람이 뜬다 */}
      {me && me.loginId && me.loginId !== 'guest' && <PortalAlarmModal key={`pam-${me.loginId}`} loginId={me.loginId} />}
      </ConfirmProvider>
      </ToastProvider>
    </div>
    </UiPrefsContext.Provider>
  );
}
