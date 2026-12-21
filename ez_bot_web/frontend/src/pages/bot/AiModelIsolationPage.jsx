import AiModelPage from './AiModelPage';

// 추론모델관리 › 격리 모델 (2026-12-21) — 화면은 AiModelPage 하나를 알고리즘만 바꿔 쓴다
export default function AiModelIsolationPage() {
  return <AiModelPage algo="ISOLATION" />;
}
