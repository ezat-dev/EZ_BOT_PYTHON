import DetModelPage from './DetModelPage';

// 추론모델관리 › 격리 모델 (2026-12-23 감지 모델 운영) — 화면은 DetModelPage 하나를 방식만 바꿔 쓴다
export default function DetIsolationPage() {
  return <DetModelPage method="ISOLATION" />;
}
