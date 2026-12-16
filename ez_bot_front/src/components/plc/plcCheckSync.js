/*
 * 대화창 체크리스트 ↔ 래더 모달 [차근차근 점검] 확인 표시 맞추기 (2026-12-15)
 *
 * 대화창과 래더 모달은 같은 주소(챗봇 화면)에서 열린 서로 다른 iframe이라 상태를 직접 나눌 수 없다.
 * 같은 출처의 창끼리 쓰는 BroadcastChannel로 { key(대화 말풍선 plcKey), checks{주소: 'ok'|'bad'|'recheck'} } 를 주고받는다.
 *   · 한쪽에서 사람이 누르면 → 바뀐 checks 전체를 보낸다 (받은 쪽은 다시 보내지 않는다 — 메아리 없음)
 *   · 모달이 열리면 → hello 를 보내고, 대화창이 그 말풍선의 checks 로 답한다 (모달을 늦게 열어도 맞춰진다)
 * 저장하지 않는다(화면에만 — 사용자 결정 2026-12-15). BroadcastChannel 이 없는 브라우저면 연동만 빠진다.
 */
const CHANNEL = 'ezbot-plc-check'

export function openCheckChannel({ onChecks, onHello } = {}) {
  if (typeof BroadcastChannel === 'undefined') return { sendChecks() {}, hello() {}, close() {} }
  const bc = new BroadcastChannel(CHANNEL)
  bc.onmessage = (e) => {
    const m = e.data || {}
    if (!m.key) return
    if (m.type === 'checks') onChecks?.(m.key, m.checks || {})
    else if (m.type === 'hello') onHello?.(m.key)
  }
  return {
    sendChecks: (key, checks) => key && bc.postMessage({ type: 'checks', key, checks: checks || {} }),
    hello: (key) => key && bc.postMessage({ type: 'hello', key }),
    close: () => bc.close(),
  }
}

/** 차근차근 점검 단계 중 대화창 체크리스트와 맞추는 단계 — 실제 신호(X/Y) */
export const isPhysicalStep = (s) => !!s?.device && ['X', 'Y'].includes(s.group) && ['signal', 'unknown'].includes(s.kind)
