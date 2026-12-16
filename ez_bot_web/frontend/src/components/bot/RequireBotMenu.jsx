import { Navigate } from 'react-router-dom';
import { useBotAuth } from '../../context/BotAuthContext';

/**
 * 볼 권한이 없는 EZ BOT 화면이면 포털 홈(/bot)으로 되돌린다.
 *
 * 사이드메뉴에서 감추는 것만으로는 주소를 직접 쳐서 들어갈 수 있다 — ez_bot에서도
 * 권한 설정 화면은 컨트롤러가 redirect로 막았다. 권한 응답을 받기 전에는 아무것도
 * 그리지 않는다(받기 전에 튕겨 내면 새로고침할 때마다 홈으로 쫓겨난다).
 */
export default function RequireBotMenu({ item, children }) {
  const { loading, canViewMenu } = useBotAuth();

  if (loading) return null;
  if (!canViewMenu(item)) {
    return <Navigate to="/bot" replace />;
  }
  return children;
}
