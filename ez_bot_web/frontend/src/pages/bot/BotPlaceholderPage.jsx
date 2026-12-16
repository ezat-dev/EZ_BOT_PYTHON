import { useLocation } from 'react-router-dom';
import { IconHourglassEmpty } from '@tabler/icons-react';
import { findBotMenu } from '../../constants/botMenu';

/** 아직 리액트로 옮기지 않은 EZ BOT 화면 자리. 화면을 하나씩 옮기면서 botRoutes.js에서 바꿔 끼운다. */
export default function BotPlaceholderPage() {
  const { pathname } = useLocation();
  const menu = findBotMenu(pathname);

  return (
    <div className="bot-empty">
      <IconHourglassEmpty size={36} stroke={1.5} />
      <div className="bot-empty-title">{menu?.label ?? '화면'} — 이전 작업 중</div>
      <div className="bot-empty-desc">ez_bot(JSP) 화면을 리액트로 옮기는 중입니다.</div>
    </div>
  );
}
