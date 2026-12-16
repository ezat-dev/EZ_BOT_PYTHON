import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { BotAuthProvider } from './context/BotAuthContext';
import BotLayout from './layouts/BotLayout';
import BotHomePage from './pages/bot/BotHomePage';
import RequireBotMenu from './components/bot/RequireBotMenu';
import botRoutes, { BOT_REDIRECTS } from './router/botRoutes';
import BotRedirect from './components/bot/BotRedirect';

/* 2026-12-02: SCADA(HMI) 화면은 쓰지 않아서 지웠다(백업: _backup/scada_removed_20261202.zip).
   이제 앱은 EZ BOT 관리 포털 하나다. 누구인지는 서버 세션의 loginEmp로 정하고
   (상단 "테스트 계정 전환"이 넣어 준다), 메뉴 권한은 BotAuthProvider가 bot_mst_user 기준으로 받아 온다. */
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/bot"
          element={
            <BotAuthProvider>
              <BotLayout />
            </BotAuthProvider>
          }
        >
          <Route index element={<BotHomePage />} />
          {botRoutes.map(({ path, item, element: Element }) => (
            <Route
              key={item.key}
              path={path}
              element={(
                <RequireBotMenu item={item}>
                  <Element />
                </RequireBotMenu>
              )}
            />
          ))}
          {BOT_REDIRECTS.map((r) => (
            <Route key={r.path} path={r.path} element={<BotRedirect to={r.to} keep={r.keep} />} />
          ))}
          <Route path="*" element={<Navigate to="/bot" replace />} />
        </Route>

        {/* 예전 SCADA 주소(/, /login, /scada/*)로 들어와도 관리 포털로 보낸다 */}
        <Route path="*" element={<Navigate to="/bot" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
