/*
 * 래더 진단 답변의 "물리 층" — I/O 마스터(bot_adm_plc_io_point) 정보
 *   /api/chat/plc/diagnose 의 io = { items, hints, sample }
 *   · 막고 있는 X/Y(blocked)는 펼쳐서, 줄의 나머지 X/Y는 접어서 보여준다 (방향 문서: 막힌 말단만 펼친다)
 *   · I/O도면 데이터가 하나도 없는 PLC면 아무것도 그리지 않는다 — 래더 설명으로 끝
 */

const LABELS = [
  ['device_name', '기기'], ['device_type', '타입'], ['contact_type', '접점'], ['voltage', '전압'],
  ['normal_state', '정상 시'], ['location', '위치'], ['slot_no', '슬롯/국'], ['module_name', '모듈'],
  ['channel', '채널/핀'], ['terminal_no', '단자'], ['cable_no', '전선'], ['com_group', 'COM'],
  ['power_group', '전원'], ['output_path', '출력 경로'], ['check_note', '점검'],
]

const state = (v) => (v === null || v === undefined ? '값 없음' : (v ? 'ON' : 'OFF'))
const named = (d, c) => (c ? `${d}(${c})` : d)

function headline(i) {
  if (i.need === 'on') return `ON 필요, 지금 ${state(i.value)} (이상)`
  if (i.need === 'off') return `OFF 필요, 지금 ${state(i.value)} (이상)`
  return `현재 ${state(i.value)}`
}

function Item({ item }) {
  const p = item.point
  const used = item.usedBy || []
  return (
    <details open={item.blocked || item.self} style={st.item(item.blocked)}>
      <summary style={st.summary}>
        <b style={st.addr}>{item.device}</b> {item.comment || ''}
        <span style={st.state(item.blocked)}> — {headline(item)}</span>
      </summary>
      {!p && <div style={st.muted}>I/O도면 정보가 아직 등록되지 않았습니다 (코멘트만 있음).</div>}
      {p && (
        <table style={st.table}>
          <tbody>
            {LABELS.filter(([k]) => p[k]).map(([k, label]) => (
              <tr key={k}><th style={st.th}>{label}</th><td style={st.td}>{p[k]}</td></tr>
            ))}
            {used.length > 0 && (
              <tr>
                <th style={st.th}>{item.device.startsWith('Y') ? '만드는 내부 신호' : '쓰는 내부 신호'}</th>
                <td style={st.td}>{used.map((m) => named(m.device, m.comment)).join(', ')}</td>
              </tr>
            )}
          </tbody>
        </table>
      )}
    </details>
  )
}

export default function PlcIoPoints({ io }) {
  const items = io?.items || []
  if (!items.some((i) => i.registered)) return null
  const open = items.filter((i) => i.blocked || i.self)
  const rest = items.filter((i) => !i.blocked && !i.self)
  return (
    <div style={st.wrap}>
      <div style={st.title}>
        I/O — 현장 점검
        {io.sample && <span style={st.sample}> ※ 기기·단자·전원은 예시 데이터입니다(실제 도면 아님)</span>}
      </div>
      {open.map((i) => <Item key={i.device} item={i} />)}
      {(io.hints || []).map((h) => <div key={h} style={st.hint}>주의: {h}</div>)}
      {rest.length > 0 && (
        <details style={st.more}>
          <summary style={st.summary}>이 명령의 다른 입출력 {rest.length}개 (정상)</summary>
          {rest.map((i) => <Item key={i.device} item={i} />)}
        </details>
      )}
    </div>
  )
}

const st = {
  wrap: { marginTop: '10px', borderTop: '1px dashed #cbd5e1', paddingTop: '8px', display: 'flex', flexDirection: 'column', gap: '6px' },
  title: { fontSize: '12px', fontWeight: 700, color: '#475569' },
  sample: { fontWeight: 400, color: '#b45309' },
  item: (blocked) => ({ border: `1px solid ${blocked ? '#fca5a5' : '#e2e8f0'}`, borderRadius: '6px', padding: '4px 8px',
                        background: blocked ? '#fff7f7' : '#fff' }),
  summary: { cursor: 'pointer', fontSize: '13px' },
  addr: { fontFamily: 'Consolas, monospace', color: '#0b4ea2' },
  state: (blocked) => ({ color: blocked ? '#b91c1c' : '#64748b' }),
  muted: { fontSize: '12px', color: '#64748b', padding: '4px 0' },
  table: { borderCollapse: 'collapse', fontSize: '12px', margin: '4px 0', width: '100%' },
  th: { textAlign: 'left', fontWeight: 600, color: '#475569', padding: '1px 8px 1px 0', whiteSpace: 'nowrap', verticalAlign: 'top', width: '1%' },
  td: { padding: '1px 0', color: '#1f2937' },
  hint: { fontSize: '12px', color: '#92400e', background: 'rgba(245,158,11,.10)', borderRadius: '6px', padding: '4px 8px' },
  more: { fontSize: '12px', color: '#475569' },
}
