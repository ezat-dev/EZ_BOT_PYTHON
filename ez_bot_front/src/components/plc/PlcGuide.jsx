import { useEffect, useMemo, useRef, useState } from 'react'
import { plcValueText } from './plcSignals'
import { isPhysicalStep } from './plcCheckSync'

/*
 * 차근차근 점검 (2026-11-30 사용자 요청) — PLC를 모르는 사람도 "무엇을 먼저 보면 되는지" 따라가게.
 *
 *   맨 위   : 최종 출력(대상) — 작게
 *   가운데  : 지금 단계 하나 — "○○이 켜져 있어야 하는데 꺼져 있습니다. 확인하셨나요?"
 *             [네, 확인했어요] → 다음 단계 / [여기가 이상해요] → 원인 후보로 정리 / [건너뛰기]
 *   끝     : "모든 단계를 확인했습니다. 문제가 계속되나요?" → [다시 진단하기] / [계속됩니다]
 *
 * 단계 목록은 서버(ladder_diagnosis.build_check_steps)가 만든다 — 대상 줄의 막힌 조건 → 그 조건을 켜는 줄 → …
 * 래더에는 지금 단계 주소가 강조되고(onFocus), 그 단계로 가는 릴레이는 자동으로 펼쳐진다.
 * ⚠️ 읽기 전용 — PLC에 아무것도 쓰지 않는다. "확인했어요"는 사람의 확인 기록일 뿐이다.
 */

const KIND_TAG = {
  signal: '조건', relay: '내부 신호', compare: '값 조건', any_of: '여러 경로', unknown: '값 없음',
  reset: '끄는 조건', final: '출력 이후', external: '외부 신호',
}
const GROUP_TAG = { X: '입력', Y: '출력', M: '내부', TC: '타이머·카운터', D: '값', SM: '특수', ETC: '' }

/** 지금 값이 이 단계의 "필요한 상태"를 만족하는지 — true / false / null(모름) */
function stepSatisfied(step, entry) {
  if (!entry || !entry.ok || typeof entry.on !== 'boolean' || !step.need) return null
  return step.need === 'on' ? entry.on : !entry.on
}

// syncChecks/onCheck (2026-12-15) — 대화창 체크리스트와 맞춘다. 실제 신호(X/Y) 단계만: [네, 확인했어요]=정상, [여기가 이상해요]=이상
export default function PlcGuide({ steps, target, values, busy, onFocus, onRediagnose, onClose, onComplete = null, syncChecks = null, onCheck = null, onEditValue = null }) {
  const [idx, setIdx] = useState(0)
  const [answers, setAnswers] = useState({})          // no → 'ok' | 'skip' | 'bad'
  const [phase, setPhase] = useState('steps')         // steps | done | cause | resolved | persist
  const list = useMemo(() => steps || [], [steps])
  const step = list[idx]

  // 단계가 바뀌면 래더 강조·펼침을 옮긴다 — via 사슬(대상 → … → 이 단계의 상위 릴레이)을 펼친다
  useEffect(() => {
    if (!step || phase !== 'steps') { onFocus?.(null); return }
    const viaOf = Object.fromEntries(list.filter((s) => s.device).map((s) => [s.device, s.via]))
    const chain = []
    let v = step.via
    while (v && !chain.includes(v)) { chain.unshift(v); v = viaOf[v] }
    onFocus?.({ devices: step.devices?.length ? step.devices : (step.device ? [step.device] : []), expand: chain, key: `${step.no}` })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idx, phase, list])

  // 다시 진단해서 단계가 새로 오면 처음부터 — 화면 단계(phase)는 다시 진단한 쪽(rediagnose)이 정한다
  useEffect(() => { setIdx(0); setAnswers({}) }, [steps])

  // 대화창에서 누른 정상/이상을 같은 주소 단계에 반영한다 ("다시 확인"·취소는 표시를 지운다)
  const firstSync = useRef(true)
  useEffect(() => { firstSync.current = true }, [steps])
  useEffect(() => {
    if (!syncChecks) return
    const synced = (s) => isPhysicalStep(s) && ['ok', 'bad'].includes(syncChecks[s.device])
    setAnswers((prev) => {
      const next = { ...prev }
      list.forEach((s) => {
        if (!isPhysicalStep(s)) return
        if (synced(s)) next[s.no] = syncChecks[s.device]
        else if (next[s.no] === 'ok' || next[s.no] === 'bad') delete next[s.no]
      })
      return next
    })
    // 처음 맞출 때(단계가 새로 왔을 때)는 대화창에서 아직 확인 안 한 첫 단계부터 보여 준다
    if (firstSync.current) {
      firstSync.current = false
      const i = list.findIndex((s) => !synced(s))
      if (i > 0) setIdx(i)
    }
  }, [syncChecks, list])

  const answer = (a) => {
    setAnswers((m) => ({ ...m, [step.no]: a }))
    if (onCheck && isPhysicalStep(step) && a !== 'skip') onCheck(step.device, a)
    if (a === 'bad') { setPhase('cause'); return }
    if (idx + 1 < list.length) setIdx(idx + 1)
    else setPhase('done')
  }

  const rediagnose = async () => {
    const r = await onRediagnose?.()
    if (!r) return
    const stillBlocked = (r.steps || []).some((s) => !['final', 'external'].includes(s.kind))
    setIdx(0)
    setPhase(stillBlocked ? 'steps' : 'resolved')
  }

  // 확인완료 — 부모가 onComplete 를 주면 그쪽에서 다시 진단·안내 닫기·자동 갱신 멈춤을 처리한다
  const complete = async () => {
    if (onComplete) { onComplete(); return }
    await rediagnose()
  }

  const tgtEntry =values?.[target?.device] ?? values?.[String(target?.device || '').toUpperCase()]
  const checked = list.filter((s) => answers[s.no] === 'ok')
  const bad = list.find((s) => answers[s.no] === 'bad')

  return (
    <div style={g.wrap}>
      <div style={g.head}>
        <span style={g.title}>차근차근 점검</span>
        <span style={g.target} title="최종적으로 동작해야 하는 출력">
          최종 출력 {target?.device}{target?.comment ? `(${target.comment})` : ''} · 지금 {plcValueText(tgtEntry)}
        </span>
        <button type="button" style={g.close} onClick={onClose} title="점검 안내 닫기(래더는 그대로)">닫기</button>
      </div>

      {phase === 'steps' && step && (
        <>
          <div style={g.progress}>
            {list.map((s, i) => (
              <button key={s.no} type="button" onClick={() => setIdx(i)} title={`${s.no}단계: ${s.device || ''}`}
                      style={{ ...g.dot, ...(i === idx ? g.dotNow : answers[s.no] === 'ok' ? g.dotOk : answers[s.no] === 'bad' ? g.dotBad : answers[s.no] === 'skip' ? g.dotSkip : {}) }} />
            ))}
            <span style={g.count}>{idx + 1} / {list.length}단계</span>
          </div>
          <div style={g.card}>
            <div style={g.cardTop}>
              <span style={g.no}>{step.no}</span>
              <span style={g.tag}>{[GROUP_TAG[step.group], KIND_TAG[step.kind]].filter(Boolean).join(' · ')}</span>
              {step.via && <span style={g.via}>↳ {step.via}{step.viaComment ? `(${step.viaComment})` : ''}을(를) ON하는 조건</span>}
              {step.where && <span style={g.where}>{step.where}</span>}
            </div>
            <StepDetail step={step} onEditValue={onEditValue} values={values} />
            {step.device && step.need && (() => {
              const ok = stepSatisfied(step, values?.[step.device])
              return (
                <div style={{ ...g.live, ...(ok === true ? g.liveOk : ok === false ? g.liveBad : {}) }}>
                  지금 값 {plcValueText(values?.[step.device])}
                  {ok === true ? ' — 지금은 조건이 맞습니다!' : ok === false ? ' — 아직 조건이 맞지 않습니다' : ''}
                  <span style={g.liveSub}> (5초마다 다시 읽음)</span>
                </div>
              )
            })()}
            <div style={g.hint}>{step.hint}</div>
            <div style={g.q}>{step.kind === 'final' ? '이 부분을 확인하셨나요?' : '이 항목을 확인하셨나요?'}</div>
            <div style={g.btns}>
              <button type="button" style={g.btnYes} onClick={() => answer('ok')}>네, 확인했어요{idx + 1 < list.length ? ' → 다음' : ''}</button>
              <button type="button" style={g.btnBad} onClick={() => answer('bad')}>여기가 이상해요</button>
              <button type="button" style={g.btnSkip} onClick={() => answer('skip')}>건너뛰기</button>
              {idx > 0 && <button type="button" style={g.btnLink} onClick={() => setIdx(idx - 1)}>← 이전</button>}
            </div>
          </div>
        </>
      )}

      {phase === 'cause' && bad && (
        <div style={g.card}>
          <div style={g.text}>
            <b>{bad.device}{bad.comment ? `(${bad.comment})` : ''}</b> 이(가) 원인일 가능성이 높습니다.
          </div>
          <div style={g.hint}>{bad.hint}</div>
          <div style={g.q}>조치한 뒤 다시 진단해서 출력이 살아나는지 확인하세요.</div>
          <div style={g.btns}>
            <button type="button" style={g.btnYes} onClick={rediagnose} disabled={busy}>{busy ? '진단 중…' : '⟳ 조치했어요 — 다시 진단'}</button>
            <button type="button" style={g.btnSkip} onClick={() => { setPhase('steps'); if (idx + 1 < list.length) setIdx(idx + 1); else setPhase('done') }}>나머지 단계 계속</button>
          </div>
        </div>
      )}

      {phase === 'done' && (
        <div style={g.card}>
          <div style={g.text}>모든 단계를 확인했습니다 (확인 {checked.length} / {list.length}). 문제가 계속되나요?</div>
          <div style={g.btns}>
            {/* 2026-12-15: 모든 단계를 마치면 "확인완료" — 다시 진단 → 점검 안내를 닫고 최종 판정 결과 표시 + 자동 갱신 멈춤 */}
            <button type="button" style={g.btnYes} onClick={complete} disabled={busy}>{busy ? '진단 중…' : '확인완료'}</button>
            <button type="button" style={g.btnBad} onClick={() => setPhase('persist')}>네, 계속됩니다</button>
            <button type="button" style={g.btnLink} onClick={() => { setIdx(0); setPhase('steps') }}>처음부터 다시</button>
          </div>
        </div>
      )}

      {phase === 'persist' && (
        <div style={g.card}>
          <div style={g.text}>래더 조건으로 찾을 수 있는 것은 여기까지입니다.</div>
          <div style={g.hint}>
            PLC 밖(배선·차단기·접촉기·인버터·모터 자체)이나 래더에 없는 조건일 수 있습니다. 확인한 내용을 보전 담당자에게 전달하세요.
          </div>
          <div style={g.summary}>
            {list.map((s) => `${answers[s.no] === 'ok' ? '[확인]' : answers[s.no] === 'bad' ? '[이상]' : '[ - ]'} ${s.no}. ${s.text}`).join('\n')}
          </div>
          <div style={g.btns}>
            <button type="button" style={g.btnYes} onClick={rediagnose} disabled={busy}>{busy ? '진단 중…' : '⟳ 다시 진단'}</button>
          </div>
        </div>
      )}

      {phase === 'resolved' && (
        <div style={{ ...g.card, ...g.cardOk }}>
          <div style={g.text}>다시 진단해 보니 이상 조건이 모두 정상이 되었습니다.</div>
          <div style={g.hint}>최종 출력 {target?.device} 가 동작하는지 현장에서 확인하세요.</div>
        </div>
      )}
    </div>
  )
}

/*
 * 단계 설명 (2026-12-22 사용자 요청: 들여쓰기 등 가독성) — 서버가 준 detail 로 주소·코멘트·필요/지금을 나눠 보인다.
 *   one : 주소 + 코멘트 한 줄, 그 아래 들여써서 "필요 ON · 지금 OFF"
 *   any : "다음 경로 중 하나만 맞으면 됩니다" → 경로 1/2/… 상자 안에 조건을 한 줄씩(사이에 '그리고'), 경로 사이에 '또는'
 *   all : RST 조건 — 조건을 한 줄씩
 * detail 이 없는 단계(외부 신호·출력 이후 등)와 옛 서버 응답은 원래 문장(text)을 그대로 보인다.
 */
function ItemRow({ it: raw, onEditValue, values }) {
  // 비트 조건은 지금 값을 5초마다 읽은 값으로 바꿔 보인다(진단 때 값에 머물지 않게) — 필요값과 같아지면 이상 표시를 끈다
  const e = raw.dev ? (values?.[raw.dev] ?? values?.[String(raw.dev).toUpperCase()]) : null
  const live = e && e.ok && typeof e.on === 'boolean' && ['ON', 'OFF'].includes(raw.need) && raw.now ? (e.on ? 'ON' : 'OFF') : null
  const it = live ? { ...raw, now: live } : raw
  // 서버가 주는 줄은 모두 "막고 있는 조건"이라 지금 값이 있으면 이상 표시 (값 없음은 회색 그대로)
  const bad = live ? live !== it.need : (!!it.now && it.now !== '값 없음')
  return (
    <div style={g.item}>
      {/* 메인관리자: 주소를 더블클릭하면 시뮬레이터 값 바꾸기 (2026-12-22) */}
      <div style={{ ...g.itemHead, ...(onEditValue && it.dev ? { cursor: 'pointer' } : {}) }}
           title={onEditValue && it.dev ? '더블클릭: 값 바꾸기(시뮬레이터, 메인관리자)' : undefined}
           onDoubleClick={onEditValue && it.dev ? () => onEditValue(it.dev, it.comment) : undefined}>
        {it.dev && <span style={g.addr}>{it.dev}</span>}
        <span style={it.dev ? g.cmt : g.cmtPlain}>{it.comment || (it.dev ? '(코멘트 없음)' : '')}</span>
      </div>
      {(it.need || it.now) && (
        <div style={g.itemState}>
          {it.need && <><span style={g.stLabel}>필요</span><span style={g.chip}>{it.need}</span></>}
          {it.now && <><span style={g.stLabel}>지금</span><span style={{ ...g.chip, ...(bad ? g.chipBad : {}) }}>{it.now}</span></>}
        </div>
      )}
    </div>
  )
}

function StepDetail({ step, onEditValue, values }) {
  const d = step.detail
  if (!d || (!d.items?.length && !d.options?.length)) return <div style={g.text}>{step.text}</div>
  if (d.mode === 'any') {
    return (
      <div style={g.detail}>
        <div style={g.lead}>{d.title || '다음 중 하나만 맞으면 됩니다'}</div>
        {d.options.map((opt, i) => (
          <div key={i}>
            {i > 0 && <div style={g.orLine}><span style={g.orText}>또는</span></div>}
            <div style={g.option}>
              <div style={g.optTitle}>경로 {i + 1}{opt.length > 1 ? ` · 조건 ${opt.length}개 모두` : ''}</div>
              {opt.map((it, j) => (
                <div key={j}>
                  {j > 0 && <div style={g.andText}>그리고</div>}
                  <ItemRow it={it} onEditValue={onEditValue} values={values} />
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    )
  }
  return (
    <div style={g.detail}>
      {d.title && <div style={g.lead}>{d.title}</div>}
      <div style={d.title ? g.indent : undefined}>
        {d.items.map((it, j) => <ItemRow key={j} it={it} onEditValue={onEditValue} values={values} />)}
      </div>
    </div>
  )
}

const g = {
  wrap: { background: '#f8fbff', border: '1px solid #c7dbff', borderRadius: '10px', padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: '8px', flex: '1 0 auto', boxSizing: 'border-box' },
  head: { display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' },
  title: { fontWeight: 700, fontSize: '14px', color: '#1e3a8a' },
  target: { fontSize: '12px', color: '#64748b', background: '#fff', border: '1px solid #e2e8f0', borderRadius: '10px', padding: '1px 8px' },
  close: { marginLeft: 'auto', border: 'none', background: 'none', color: '#64748b', cursor: 'pointer', fontSize: '12px' },
  progress: { display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'wrap' },
  dot: { width: '12px', height: '12px', borderRadius: '50%', border: '1px solid #94a3b8', background: '#fff', padding: 0, cursor: 'pointer' },
  dotNow: { background: 'var(--ez-point, #2c6e74)', borderColor: 'var(--ez-point, #2c6e74)', transform: 'scale(1.2)' },
  dotOk: { background: '#22c55e', borderColor: '#22c55e' },
  dotSkip: { background: '#cbd5e1', borderColor: '#cbd5e1' },
  dotBad: { background: '#ef4444', borderColor: '#ef4444' },
  count: { marginLeft: '6px', fontSize: '12px', color: '#475569' },
  card: { background: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '8px' },
  cardOk: { borderColor: '#86efac', background: '#f0fdf4' },
  cardTop: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' },
  no: { width: '22px', height: '22px', borderRadius: '50%', background: 'var(--ez-point, #2c6e74)', color: '#fff', fontSize: '12px', fontWeight: 700, display: 'inline-flex', alignItems: 'center', justifyContent: 'center' },
  tag: { fontSize: '11px', color: '#1d5257', background: '#e7f1f1', border: '1px solid #b9d5d7', borderRadius: '10px', padding: '1px 7px' },
  via: { fontSize: '12px', color: '#7c3aed' },
  where: { fontSize: '11px', color: '#94a3b8' },
  text: { fontSize: '15px', lineHeight: 1.55, color: '#0f172a' },
  live: { fontSize: '13px', color: '#475569', background: '#f8fafc', borderRadius: '6px', padding: '4px 8px' },
  liveOk: { color: '#15803d', background: '#f0fdf4' },
  liveBad: { color: '#b91c1c', background: '#fef2f2' },
  liveSub: { fontSize: '11px', color: '#94a3b8' },
  hint: { fontSize: '13px', lineHeight: 1.55, color: '#334155' },
  q: { fontSize: '14px', fontWeight: 700, color: '#1e293b' },
  btns: { display: 'flex', gap: '8px', flexWrap: 'wrap' },
  btnYes: { padding: '8px 14px', border: 'none', borderRadius: '8px', background: 'var(--ez-point, #2c6e74)', color: '#fff', fontSize: '14px', fontWeight: 600, cursor: 'pointer' },
  btnBad: { padding: '8px 14px', border: '1px solid #fca5a5', borderRadius: '8px', background: '#fff', color: '#b91c1c', fontSize: '14px', cursor: 'pointer' },
  btnSkip: { padding: '8px 14px', border: '1px solid #cbd5e1', borderRadius: '8px', background: '#fff', color: '#475569', fontSize: '14px', cursor: 'pointer' },
  btnLink: { padding: '8px 6px', border: 'none', background: 'none', color: '#64748b', fontSize: '13px', cursor: 'pointer' },
  summary: { whiteSpace: 'pre-wrap', fontSize: '12px', color: '#475569', background: '#f8fafc', borderRadius: '6px', padding: '8px 10px' },
  // 단계 설명 (StepDetail)
  detail: { display: 'flex', flexDirection: 'column', gap: '6px' },
  lead: { fontSize: '14px', fontWeight: 700, color: '#0f172a' },
  indent: { paddingLeft: '14px', borderLeft: '3px solid #e2e8f0', display: 'flex', flexDirection: 'column', gap: '6px' },
  item: { display: 'flex', flexDirection: 'column', gap: '3px' },
  itemHead: { display: 'flex', alignItems: 'baseline', gap: '8px', flexWrap: 'wrap' },
  addr: { fontFamily: 'Consolas, monospace', fontSize: '15px', fontWeight: 700, color: '#0f172a' },
  cmt: { fontSize: '14px', color: '#334155' },
  cmtPlain: { fontSize: '14px', color: '#0f172a' },
  itemState: { display: 'flex', alignItems: 'center', gap: '6px', paddingLeft: '18px', fontSize: '13px' },
  stLabel: { color: '#64748b', fontSize: '12px' },
  chip: { display: 'inline-block', minWidth: '34px', textAlign: 'center', padding: '1px 8px', border: '1px solid #cbd5e1', borderRadius: '10px',
          background: '#fff', color: '#111', fontSize: '12px', fontWeight: 700, marginRight: '6px' },
  chipBad: { background: '#fee2e2', borderColor: '#fca5a5' },
  option: { marginLeft: '14px', padding: '8px 10px', border: '1px solid #e2e8f0', borderRadius: '6px', background: '#fafafa',
            display: 'flex', flexDirection: 'column', gap: '4px' },
  optTitle: { fontSize: '12px', fontWeight: 700, color: '#475569' },
  andText: { paddingLeft: '18px', fontSize: '11px', color: '#94a3b8', margin: '2px 0' },
  orLine: { display: 'flex', alignItems: 'center', margin: '4px 0 4px 14px' },
  orText: { fontSize: '12px', fontWeight: 700, color: '#475569', background: '#fff', border: '1px solid #cbd5e1', borderRadius: '10px', padding: '0 10px' },
}
