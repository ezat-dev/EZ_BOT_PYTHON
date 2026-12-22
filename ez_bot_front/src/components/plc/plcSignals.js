/*
 * PLC 입출력 확인 — 대화창에 먼저 보이는 "판정 결과 + 막고 있는 조건" 문구 (2026-11-26 사용자 요청)
 *   /api/chat/plc/diagnose 결과(parts·signals·values·io)로 만든다. 래더(그림·판정 근거)는 [⛶ 래더 보기] 모달에서.
 *   주소 표기는 "주소(코멘트)" — 서버 ladder_diagnosis.render_signals 와 같은 규칙.
 */

/** 게이트웨이 정규화 값 {ok, on, value, current} → "ON" / "OFF" / "350" / "값 없음" */
export function plcValueText(e) {
  if (!e || !e.ok) return '값 없음'
  const parts = []
  if (typeof e.on === 'boolean') parts.push(e.on ? 'ON' : 'OFF')
  const num = e.current ?? e.value
  if (num !== undefined && num !== null) parts.push(parts.length ? `현재값 ${num}` : String(num))
  return parts.join(', ') || '값 없음'
}


/** 대화창 말풍선 문구 — 결론 → [주의] → [설명] → [부품매뉴얼] → [다음 단계]
 *  2026-12-15: 칸 제목 + 들여쓰기로 나눈다 (PlcText 가 줄·들여쓰기 그대로 그린다) */
export function plcSummaryText(d) {
  const lines = []
  if (d?.parts?.notice) lines.push(d.parts.notice, '')
  lines.push(d?.parts?.conclusion || String(d?.answer || '').split('\n')[0])
  // 2026-12-22: 언제부터 이 상태인지 · 과거 같은 신호로 같은 상태였던 때 (수집기 이력이 있을 때만 서버가 준다)
  if (d?.parts?.history) lines.push('', d.parts.history)

  // 2026-12-16: [이상 조건] 칸은 뺐다 — 결론에 이상 조건이 ON/OFF로 이미 나온다 (사용자 요청)
  const hints = d?.io?.hints || []
  if (hints.length) {
    lines.push('', '[주의]')
    hints.forEach((h) => lines.push(`  ${h}`))
  }
  const ex = (d?.explanations || []).filter((x) => x.text)
  if (ex.length) {
    lines.push('', '[설명]')
    ex.forEach((x) => lines.push(`  ${x.text}`))
  }
  // 2026-12-15: 막힌 X/Y 부품(차단기·온도조절계) 매뉴얼에 조치 내용이 있을 때만 서버가 준다
  if (d?.parts?.partManual) lines.push('', d.parts.partManual)
  lines.push('', '[다음 단계]')
  const steps = (d?.steps || []).filter((s) => !['final', 'external'].includes(s.kind))
  if (steps.length) {
    lines.push(`  확인할 곳 ${steps.length}군데 — [차근차근 점검]을 누르면 순서대로 하나씩 안내합니다.`)
  } else if ((d?.steps || []).some((s) => s.kind === 'final')) {
    lines.push('  래더 조건은 맞습니다 — [차근차근 점검]에서 출력 이후 확인할 곳을 안내합니다.')
  }
  lines.push('  조건 전체와 래더는 [래더 보기]에서 확인하세요.')
  return lines.join('\n')
}
