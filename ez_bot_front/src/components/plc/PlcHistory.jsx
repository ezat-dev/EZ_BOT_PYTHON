import { useState } from 'react'

/*
 * PLC 입출력 모달 오른쪽 칸 — 과거 이력 · 언제부터 (2026-12-22)
 *   차근차근 점검(PlcGuide)과 같은 모양(연한 파란 바탕 + 흰 카드)으로, 점검하면서 옆에서 보게 한다.
 *   데이터: /api/chat/plc/diagnose 의 history (서버 plc_problem_history.structure — 시각·기간은 문자열로 온다)
 */

/*
 * 시간 막대 (2026-12-22 사용자 선택 C) — 조회 기간(최근 30일)을 가로 막대 하나로, 대상이 지금과 같은 상태였던 구간을 칠한다.
 *   회색 = 같은 상태, 빨강 = 지금과 같은 신호로 막혔던 구간(과거 같은 문제), 진한 색 = 지금 이어지는 구간.
 *   구간에 마우스를 올리면 아래에 시작~끝·기간이 나온다. 위치(%)·문구는 서버(timeline_view)가 만든다.
 */
function Timeline({ tl }) {
  const [hover, setHover] = useState(null)
  if (!tl || !(tl.spans || []).length) return null
  const cur = tl.spans.find((s) => s.current)
  return (
    <div style={h.card}>
      <div style={h.secHead}>
        <span style={h.secTitle}>최근 기간 한눈에 보기</span>
        <span style={h.legend}><i style={{ ...h.lg, background: SPAN_BG.same }} />{tl.state} 상태</span>
        <span style={h.legend}><i style={{ ...h.lg, background: SPAN_BG.match }} />같은 신호로 막힘</span>
        <span style={h.legend}><i style={{ ...h.lg, background: SPAN_BG.current }} />지금</span>
      </div>
      <div style={h.tlBar} onMouseLeave={() => setHover(null)}>
        {tl.spans.map((s, i) => (
          <span key={i} title={s.tip} onMouseEnter={() => setHover(s.tip)}
                style={{ ...h.tlSpan, left: `${s.left}%`, width: `max(${s.width}%, 3px)`,
                         background: s.current ? SPAN_BG.current : s.match ? SPAN_BG.match : SPAN_BG.same }} />
        ))}
        {(tl.ticks || []).map((t) => <span key={t.left} style={{ ...h.tick, left: `${t.left}%` }} />)}
      </div>
      <div style={h.tlAxis}>
        <span style={h.tlEnd}>{tl.from}</span>
        {(tl.ticks || []).map((t) => <span key={t.left} style={{ ...h.tickLabel, left: `${t.left}%` }}>{t.label}</span>)}
        <span style={{ ...h.tlEnd, marginLeft: 'auto' }}>{tl.to}</span>
      </div>
      <div style={h.tlTip}>{hover || (cur ? `지금 구간: ${cur.tip}` : '막대에 마우스를 올리면 그 구간의 시각이 나옵니다')}</div>
    </div>
  )
}

const SPAN_BG = { same: '#94a3b8', match: '#ef4444', current: '#1e293b' }

function State({ v }) {
  if (!v) return null
  return <span style={{ ...h.state, ...(v === 'ON' ? h.on : h.off) }}>{v}</span>
}

export default function PlcHistory({ data }) {
  if (!data) {
    return (
      <div style={h.wrap}>
        <div style={h.head}><span style={h.title}>과거 이력 · 언제부터</span></div>
        <div style={h.empty}>수집기 이력이 없어 보여 줄 내용이 없습니다. (수집기에 등록되지 않은 신호이거나 이력이 아직 쌓이지 않았습니다)</div>
      </div>
    )
  }
  const t = data.target || {}
  const eps = data.episodes || []
  return (
    <div style={h.wrap}>
      <div style={h.head}>
        <span style={h.title}>과거 이력 · 언제부터</span>
        <span style={h.chip}>{data.window}</span>
      </div>

      {/* ① 언제부터 */}
      <div style={h.card}>
        <div style={h.secTitle}>지금 상태가 시작된 때</div>
        <div style={h.nowRow}>
          <span style={h.nowLabel}>{t.label}</span>
          <State v={t.state} />
        </div>
        {t.since
          ? <div style={h.since}><b>{t.since}</b>부터 <span style={h.dur}>{t.duration}째</span></div>
          : t.note && <div style={h.muted}>{t.note}</div>}
        {(data.problems || []).length > 0 && (
          <>
            <div style={{ ...h.secTitle, marginTop: '4px' }}>막고 있는 신호가 지금 값으로 바뀐 때</div>
            {data.problems.map((p) => (
              <div key={p.label} style={h.sigRow}>
                <span style={h.sigLabel}>{p.label}</span>
                <State v={p.state} />
                <span style={h.sigWhen}>{p.since}</span>
              </div>
            ))}
          </>
        )}
      </div>

      <Timeline tl={data.timeline} />

      {/* ② 과거 같은 문제 */}
      <div style={h.card}>
        <div style={h.secHead}>
          <span style={h.secTitle}>과거 같은 문제</span>
          {data.compared && (
            <span style={h.count}>
              {data.window} <b>{data.count}회</b>{data.count > eps.length ? ` · 최근 ${eps.length}건` : ''}
            </span>
          )}
        </div>
        {eps.map((e, i) => (
          <div key={`${e.start}-${i}`} style={h.ep}>
            <div style={h.epTop}>
              <span style={h.epNo}>{i + 1}</span>
              <span style={h.epWhen}>{e.start} ~ {e.end}</span>
              <span style={h.epDur}>{e.duration}</span>
            </div>
            <div style={h.epSub}>그때 문제 신호</div>
            {e.signals.map((s) => (
              <div key={s.label} style={h.sigRow}>
                <span style={h.sigLabel}>{s.label}</span>
                <State v={s.state} />
                {s.before && <span style={h.sigWhen}>시작 {s.before}</span>}
              </div>
            ))}
            {e.more > 0 && <div style={h.muted}>외 {e.more}개</div>}
          </div>
        ))}
        {data.note && <div style={h.muted}>{data.note}</div>}
      </div>

      <div style={h.foot}>※ 수집기 이력 기준입니다. 수집하지 않는 신호는 빠집니다(워드 비교 조건은 양쪽 값을 수집할 때만 들어갑니다).</div>
    </div>
  )
}

const h = {
  wrap: { background: '#f8fbff', border: '1px solid #c7dbff', borderRadius: '10px', padding: '10px 12px',
          display: 'flex', flexDirection: 'column', gap: '8px', height: '100%', flex: 1, minHeight: 0, boxSizing: 'border-box', overflow: 'auto' },
  head: { display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' },
  title: { fontWeight: 700, fontSize: '14px', color: '#1e3a8a' },
  chip: { fontSize: '12px', color: '#64748b', background: '#fff', border: '1px solid #e2e8f0', borderRadius: '10px', padding: '1px 8px' },
  card: { background: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', padding: '10px 14px', display: 'flex', flexDirection: 'column', gap: '6px' },
  secHead: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' },
  secTitle: { fontSize: '12px', fontWeight: 700, color: '#475569' },
  count: { fontSize: '13px', color: '#334155' },
  nowRow: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' },
  nowLabel: { fontSize: '15px', fontWeight: 600, color: '#0f172a' },
  since: { fontSize: '15px', color: '#0f172a' },
  dur: { marginLeft: '4px', fontSize: '13px', color: '#b45309', background: '#fffbeb', border: '1px solid #fde68a', borderRadius: '10px', padding: '1px 8px' },
  state: { fontSize: '11px', fontWeight: 700, borderRadius: '10px', padding: '1px 7px', border: '1px solid' },
  on: { color: '#15803d', background: '#f0fdf4', borderColor: '#86efac' },
  off: { color: '#475569', background: '#f1f5f9', borderColor: '#cbd5e1' },
  sigRow: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', fontSize: '13px', lineHeight: 1.5 },
  sigLabel: { color: '#1f2937' },
  sigWhen: { fontSize: '12px', color: '#64748b' },
  ep: { borderTop: '1px solid #eef2f7', paddingTop: '6px', display: 'flex', flexDirection: 'column', gap: '4px' },
  epTop: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' },
  epNo: { width: '20px', height: '20px', borderRadius: '50%', background: 'var(--ez-point, #2c6e74)', color: '#fff', fontSize: '11px',
          fontWeight: 700, display: 'inline-flex', alignItems: 'center', justifyContent: 'center' },
  epWhen: { fontSize: '14px', fontWeight: 600, color: '#0f172a' },
  epDur: { fontSize: '12px', color: '#1d5257', background: '#e7f1f1', border: '1px solid #b9d5d7', borderRadius: '10px', padding: '1px 7px' },
  epSub: { fontSize: '11px', color: '#94a3b8' },
  muted: { fontSize: '13px', color: '#64748b' },
  empty: { fontSize: '13px', color: '#64748b', background: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', padding: '10px 14px' },
  foot: { fontSize: '11px', color: '#94a3b8' },
  // 시간 막대
  legend: { display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: '#475569' },
  lg: { display: 'inline-block', width: '10px', height: '10px', borderRadius: '2px' },
  tlBar: { position: 'relative', height: '22px', background: '#f1f5f9', border: '1px solid #e2e8f0', borderRadius: '4px', overflow: 'hidden' },
  tlSpan: { position: 'absolute', top: 0, bottom: 0, cursor: 'help' },
  tick: { position: 'absolute', top: 0, bottom: 0, width: '1px', background: 'rgba(15,23,42,.15)', pointerEvents: 'none' },
  tlAxis: { position: 'relative', display: 'flex', height: '16px', fontSize: '11px', color: '#64748b' },
  tlEnd: { position: 'relative', zIndex: 1, background: '#fff', padding: '0 2px' },
  tickLabel: { position: 'absolute', transform: 'translateX(-50%)', whiteSpace: 'nowrap' },
  tlTip: { fontSize: '12px', color: '#0f172a', minHeight: '18px' },
}
