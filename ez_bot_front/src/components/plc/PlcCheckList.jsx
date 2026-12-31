import { useState } from 'react'
import { plcValueText } from './plcSignals'

/*
 * 확인할 실제 신호 — 진단 답변 안 체크리스트 (2026-12-15 사용자 요청)
 *
 *   막고 있는 조건 중 현장에서 볼 수 있는 실제 신호(X 입력 · Y 출력)만 모아, 거쳐 가는 내부 신호(M) 아래로 묶는다.
 *   항목마다 코멘트에 맞는 점검 안내(서버 ladder_diagnosis.physical_hint)와 [정상] [이상] 버튼.
 *   가지치기: 한 묶음이 모두 [정상]이면 그 묶음은 접어서 "확인 완료"로 정리한다.
 *   [다시 진단]하면 — 풀린 신호는 "풀림"으로 빠지고, [정상]이라 했는데 여전히 막고 있는 신호는 "다시 확인"으로 되돌린다.
 *
 * ⚠️ 확인 표시는 이 대화창 화면에만 있다(저장 안 함 — 사용자 결정 2026-12-15). 창을 닫으면 사라진다.
 * ⚠️ 읽기 전용 — PLC에 아무것도 쓰지 않는다.
 */

const BTN = { background: '#fff', color: '#222', border: '1px solid #c3c8ce', borderBottomColor: '#9fa6ae', borderRadius: '3px',
              boxShadow: '0 1px 2px rgba(0,0,0,.14), inset 0 1px 0 #fff', cursor: 'pointer', whiteSpace: 'nowrap',
              padding: '3px 10px', fontSize: '12px' }
const STATUS = {
  ok: { mark: '✔', text: '정상 확인' },
  bad: { mark: '✖', text: '이상 발견' },
  recheck: { mark: '!', text: '다시 확인 — 정상이라 했지만 여전히 이상입니다' },
}

/** 진단 결과 → 확인할 실제 신호 [{device, comment, need, hint, via, viaComment, kind}] (같은 주소는 한 번) */
export function physicalItems(diag) {
  const seen = new Set()
  return (diag?.steps || []).filter((s) => {
    if (!s.device || !['X', 'Y'].includes(s.group) || !['signal', 'unknown'].includes(s.kind)) return false
    if (seen.has(s.device)) return false
    seen.add(s.device)
    return true
  })
}

/* 문제신호 이력 — 머리(확인할 실제 신호)와 첫 신호 사이 (2026-12-31 사용자 요청)
 *   출력(OUT 코일 = 진단 대상) 기준: 이 출력이 언제부터 지금 상태인지 · 무엇이 막고 있는지 · 전에 같은 일이 몇 번 있었는지.
 *   데이터는 /diagnose 의 history(서버 plc_problem_history.structure). 없으면 칸을 그리지 않는다. */
function ProblemHistory({ h, device }) {
  if (!h) return null
  const t = h.target || {}
  const probs = h.problems || []
  const eps = h.episodes || []
  const what = t.state === 'ON' ? 'ON으로 만들어 두는 신호' : '막고 있는 신호'
  return (
    <div style={c.hist}>
      <div style={c.histHead}>문제신호 이력 <span style={c.histSub}>출력 {device} 기준</span></div>
      {t.state && (
        <div style={c.histLine}>
          {t.label} <b>{t.state}</b> — {t.since ? `${t.since}부터 (${t.duration}째)` : (t.note || '시작 시각 모름')}
        </div>
      )}
      {probs.length > 0 && (
        <div style={c.histLine}>
          이 출력을 {what}: {probs.map((p) => `${p.label} ${p.state}(${p.since})`).join(', ')}
        </div>
      )}
      {h.compared && (
        <div style={c.histLine}>
          같은 신호로 {device} {t.state || ''}였던 때: {eps.length
            ? `${h.window} ${h.count}회 (마지막 ${eps[0].start} ~ ${eps[0].end}, ${eps[0].duration})`
            : `${h.window} 동안 없음`}
        </div>
      )}
    </div>
  )
}

// 표시 순서 — 이상(다시 확인 포함) → 아직 안 본 것 → 정상 (2026-12-31 사용자 요청)
const MARK_ORDER = { bad: 0, recheck: 0, ok: 2 }

export default function PlcCheckList({ diag, checks = {}, resolved = [], onMark, onRediagnose, busy }) {
  const items = physicalItems(diag)
  const [open, setOpen] = useState({})          // 접힌 "확인 완료" 묶음을 펼친 것
  if (!items.length && !resolved.length) return null

  const groups = []
  const byKey = {}
  items.forEach((s) => {
    const k = s.via || ''
    if (!byKey[k]) {
      byKey[k] = { key: k, via: s.via, viaComment: s.viaComment, items: [] }
      groups.push(byKey[k])
    }
    byKey[k].items.push(s)
  })
  groups.forEach((g) => {
    g.items = g.items.map((s, i) => [s, i])
      .sort((a, b) => (MARK_ORDER[checks[a[0].device]] ?? 1) - (MARK_ORDER[checks[b[0].device]] ?? 1) || a[1] - b[1])
      .map(([s]) => s)
  })
  const okCount = items.filter((s) => checks[s.device] === 'ok').length
  const bad = items.filter((s) => checks[s.device] === 'bad')
  const values = diag?.values || {}
  const target = `${diag?.device || ''}`

  return (
    <div style={c.wrap}>
      <div style={c.head}>
        <span style={c.title}>확인할 실제 신호</span>
        <span style={c.count}>확인 {okCount} / {items.length}{bad.length ? ` · 이상 ${bad.length}` : ''}</span>
      </div>

      <ProblemHistory h={diag?.history} device={target} />

      {resolved.length > 0 && (
        <div style={c.resolved}>다시 진단하니 풀린 신호: {resolved.map((r) => r.comment ? `${r.device}(${r.comment})` : r.device).join(', ')}</div>
      )}

      {groups.map((g) => {
        const allOk = g.items.every((s) => checks[s.device] === 'ok')
        const folded = allOk && !open[g.key]
        const head = g.via ? `↳ ${g.via}${g.viaComment ? `(${g.viaComment})` : ''}을(를) ON하는 조건` : `${target}의 직접 조건`
        return (
          <div key={g.key || '_'} style={c.group}>
            <div style={c.groupHead}>
              <span>{allOk ? '✔ ' : ''}{head}</span>
              {allOk && (
                <button type="button" style={c.link} onClick={() => setOpen((o) => ({ ...o, [g.key]: !o[g.key] }))}>
                  {folded ? `확인 완료 ${g.items.length}개 펼치기` : '접기'}
                </button>
              )}
            </div>
            {!folded && g.items.map((s) => {
              const st = checks[s.device]
              const need = s.need === 'on' ? 'ON 필요' : s.need === 'off' ? 'OFF 필요' : ''
              const name = s.comment ? `${s.device}(${s.comment})` : s.device
              return (
                <div key={s.device} style={{ ...c.item, ...(st === 'ok' ? c.itemOk : {}) }}>
                  <div style={c.line}>
                    <span style={c.mark}>{st ? STATUS[st].mark : '○'}</span>
                    <span style={c.name} title={name}>{name}</span>
                    <span style={c.state}>
                      {s.kind === 'unknown' ? '값을 읽지 못함' : `${need}${need ? ' · ' : ''}지금 ${plcValueText(values[s.device])}`}
                    </span>
                  </div>
                  {st && <div style={c.stText}>{STATUS[st].text}</div>}
                  {st !== 'ok' && <div style={c.hint}>{s.hint}</div>}
                  <div style={c.btns}>
                    <button type="button" style={BTN} onClick={() => onMark?.(s.device, st === 'ok' ? null : 'ok')}>
                      {st === 'ok' ? '확인 취소' : '정상'}
                    </button>
                    <button type="button" style={BTN} onClick={() => onMark?.(s.device, st === 'bad' ? null : 'bad')}>
                      {st === 'bad' ? '이상 취소' : '이상'}
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )
      })}

      {bad.length > 0 && (
        <div style={c.note}>
          이상으로 표시한 신호가 원인일 가능성이 큽니다. 조치한 뒤 [다시 진단]으로 출력이 ON되는지 확인하세요.
        </div>
      )}
      {items.length > 0 && okCount === items.length && (
        <div style={c.note}>
          실제 신호를 모두 정상으로 확인했습니다. [다시 진단]해서 그래도 막혀 있으면 PLC 밖(배선·차단기·접촉기)이나
          내부 조건(M·타이머) 쪽일 수 있습니다 — [래더 보기]에서 이어서 확인하세요.
        </div>
      )}
      <div style={c.foot}>
        <button type="button" style={{ ...BTN, fontWeight: 700 }} onClick={onRediagnose} disabled={busy}>
          {busy ? '진단 중…' : '⟳ 다시 진단'}
        </button>
        <span style={c.footNote}>확인 표시는 이 대화창에만 남습니다</span>
      </div>
    </div>
  )
}

const c = {
  wrap: { marginTop: '8px', border: '1px solid #c9d8da', borderRadius: '6px', background: '#fff', padding: '8px 10px',
          display: 'flex', flexDirection: 'column', gap: '6px' },
  head: { display: 'flex', alignItems: 'center', gap: '8px' },
  title: { fontWeight: 700, fontSize: '13px', color: '#222' },
  count: { fontSize: '12px', color: '#222', border: '1px solid #c3c8ce', borderRadius: '10px', padding: '0 8px' },
  resolved: { fontSize: '12px', color: '#334155', background: '#f8fafc', borderRadius: '4px', padding: '4px 8px' },
  group: { display: 'flex', flexDirection: 'column', gap: '4px' },
  groupHead: { display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', color: '#475569', fontWeight: 700 },
  link: { border: 'none', background: 'none', color: 'var(--ez-point, #2c6e74)', cursor: 'pointer', fontSize: '12px', padding: 0 },
  item: { borderLeft: '3px solid #c9d8da', padding: '4px 0 4px 8px', marginLeft: '4px', display: 'flex', flexDirection: 'column', gap: '3px' },
  itemOk: { borderLeftColor: '#9ca3af', opacity: 0.75 },
  line: { display: 'flex', alignItems: 'baseline', gap: '6px', minWidth: 0 },
  mark: { width: '14px', fontWeight: 700, color: '#222', flex: '0 0 auto' },
  name: { fontSize: '13px', fontWeight: 700, color: '#111', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', minWidth: 0 },
  state: { fontSize: '12px', color: '#475569', flex: '0 0 auto' },
  stText: { fontSize: '12px', color: '#222', marginLeft: '20px' },
  hint: { fontSize: '12.5px', color: '#334155', lineHeight: 1.55, marginLeft: '20px' },
  btns: { display: 'flex', gap: '6px', marginLeft: '20px' },
  note: { fontSize: '12.5px', color: '#222', background: '#f8fafc', borderRadius: '4px', padding: '6px 8px', lineHeight: 1.55 },
  foot: { display: 'flex', alignItems: 'center', gap: '8px' },
  footNote: { fontSize: '11px', color: '#64748b' },
  hist: { border: '1px solid #e2e8f0', borderRadius: '4px', background: '#f8fafc', padding: '5px 8px',
          display: 'flex', flexDirection: 'column', gap: '2px' },
  histHead: { fontSize: '12px', fontWeight: 700, color: '#222' },
  histSub: { fontWeight: 400, color: '#64748b', marginLeft: '4px' },
  histLine: { fontSize: '12px', color: '#334155', lineHeight: 1.5 },
}
