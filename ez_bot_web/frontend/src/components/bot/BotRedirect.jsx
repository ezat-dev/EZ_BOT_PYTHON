import { Navigate, useLocation } from 'react-router-dom';

/**
 * 메뉴에서 없앤 예전 화면 주소 → 합쳐진 화면의 탭으로 보낸다 (2026-12-07 알람 관리 통합).
 * to 의 쿼리는 그대로 두고, keep 에 적은 이름의 원래 쿼리 값(예: 시뮬레이터 equip·addr)은 이어 붙인다.
 */
export default function BotRedirect({ to, keep = [] }) {
  const { search } = useLocation();
  const [path, query = ''] = to.split('?');
  const q = new URLSearchParams(query);
  const cur = new URLSearchParams(search);
  keep.forEach((k) => { if (cur.get(k)) q.set(k, cur.get(k)); });
  const qs = q.toString();
  return <Navigate to={qs ? `${path}?${qs}` : path} replace />;
}
