import { useEffect, useState } from 'react'
import useDragMove from './useDragMove'

/*
 * 시뮬레이터 값 바꾸기 창 (2026-12-22 사용자 요청 — 메인관리자 전용)
 *   래더·점검 카드의 주소를 더블클릭하면 열린다. 조건이 안 맞는 신호를 ON/OFF 로 바꾸거나 워드 값을 넣어 래더 판정을 시험한다.
 *   비트: [ON] [OFF] (그 값으로 고정) + [ON 펄스] [OFF 펄스] (2초 뒤 반대 값으로 고정) — 2026-12-22 사용자 요청으로 비트는 이 버튼만
 *   워드: 숫자 + [이 값으로 고정] / [원래대로](시뮬레이터 자동 신호)
 * ⚠️ 서버(/api/chat/plc/sim/set)가 메인관리자·시뮬레이터 PLC 인지 다시 확인한다 — 실제 PLC 에는 쓰지 않는다.
 * 바꾼 값은 "원래대로"를 누를 때까지 유지된다(수집기 시뮬레이터에 저장). 래더에는 다음 값 읽기(5초 안)에 반영된다.
 * 모달 규칙: 제목줄로 끌어 이동, 오른쪽 아래 닫기, 배경을 눌러도 닫히지 않음.
 */
const BIT_RE = /^(X|Y|M|L|B|F|V|SM|SB|T|C|ST|CS)[0-9A-F]/i

export function isBitDevice(device, entry) {
  const d = String(device || '').toUpperCase()
  if (/^(D|W|R|ZR|SD|SW|TN|CN|Z)\d/i.test(d)) return false
  if (entry && String(entry.type || '').toUpperCase() === 'WORD') return false
  return BIT_RE.test(d) || (entry && typeof entry.on === 'boolean' && entry.current === undefined && entry.value !== undefined && [0, 1].includes(Number(entry.value)))
}

function nowText(entry, bit) {
  if (!entry || !entry.ok) return '값 없음'
  if (bit) return typeof entry.on === 'boolean' ? (entry.on ? 'ON' : 'OFF') : String(entry.value ?? '-')
  const v = entry.current ?? entry.value
  return v === undefined || v === null ? '-' : String(v)
}

export default function PlcSimEdit({ target, entry, onApply, onRediagnose, onClose }) {
  const drag = useDragMove()
  const bit = isBitDevice(target.device, entry)
  const [num, setNum] = useState(() => (bit ? '' : String(entry?.current ?? entry?.value ?? '')))
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)          // { ok, text }
  const [changed, setChanged] = useState(false)

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const apply = async (action) => {
    if (action === 'value' && (num.trim() === '' || !Number.isFinite(Number(num)))) {
      setMsg({ ok: false, text: '숫자를 넣어 주세요.' })
      return
    }
    setBusy(true)
    setMsg(null)
    try {
      await onApply(action, action === 'value' ? Number(num) : undefined)
      const what = { on: 'ON으로 고정', off: 'OFF로 고정', pulse_on: 'ON 펄스(2초 ON → OFF 고정)', pulse_off: 'OFF 펄스(2초 OFF → ON 고정)',
                     value: `${num}(으)로 고정`, release: '원래대로(자동 신호) 되돌림' }[action]
      setMsg({ ok: true, text: `${target.device} — ${what}했습니다. 래더에는 5초 안에 반영됩니다.` })
      setChanged(true)
    } catch (e) {
      setMsg({ ok: false, text: e.message || '값을 바꾸지 못했습니다.' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={m.overlay}>
      <div style={{ ...m.box, ...(drag.style || {}) }} data-drag-box>
        <div style={{ ...m.head, ...drag.handleProps.style }} onMouseDown={drag.handleProps.onMouseDown} onDoubleClick={drag.handleProps.onDoubleClick}>
          값 바꾸기 (시뮬레이터)
        </div>
        <div style={m.body}>
          <div style={m.devRow}>
            <span style={m.dev}>{target.device}</span>
            <span style={m.cmt}>{target.comment || '(코멘트 없음)'}</span>
          </div>
          <div style={m.now}>
            <span style={m.label}>지금 값</span>
            <span style={m.chip}>{nowText(entry, bit)}</span>
            <span style={m.kind}>{bit ? '비트' : '워드(숫자)'}</span>
          </div>

          {bit ? (
            // 2026-12-22 사용자 요청: 가로 한 줄 — 둥근 점선 상자 두 개로 구분, 설명은 점선 위에
            <div style={m.groupRow}>
              <div style={m.group}>
                <span style={m.groupLabel}>바꾸고 유지</span>
                <button type="button" style={m.btnBit} disabled={busy} onClick={() => apply('on')} title="ON 으로 바꾸고 그대로 둡니다">ON</button>
                <button type="button" style={m.btnBit} disabled={busy} onClick={() => apply('off')} title="OFF 로 바꾸고 그대로 둡니다">OFF</button>
              </div>
              <div style={m.group}>
                <span style={m.groupLabel}>펄스 — 2초 뒤 반대 값으로 돌아감</span>
                <button type="button" style={m.btnBit} disabled={busy} onClick={() => apply('pulse_on')} title="2초 동안 ON 했다가 OFF 로 돌아갑니다">ON 펄스</button>
                <button type="button" style={m.btnBit} disabled={busy} onClick={() => apply('pulse_off')} title="2초 동안 OFF 했다가 ON 으로 돌아갑니다">OFF 펄스</button>
              </div>
            </div>
          ) : (
            <div style={m.btns}>
              <input style={m.input} value={num} onChange={(e) => setNum(e.target.value)} inputMode="decimal"
                     onKeyDown={(e) => { if (e.key === 'Enter') apply('value') }} placeholder="바꿀 값" />
              <button type="button" style={m.btn} disabled={busy} onClick={() => apply('value')}>이 값으로 고정</button>
            </div>
          )}
          <div style={m.btns}>
            {!bit && <button type="button" style={m.btnSub} disabled={busy} onClick={() => apply('release')}
                    title="고정을 풀고 시뮬레이터 자동 신호로 돌립니다 (값이 다시 저절로 바뀔 수 있음)">원래대로(고정 풀기)</button>}
            {changed && onRediagnose && (
              <button type="button" style={m.btnSub} disabled={busy}
                      onClick={async () => { setBusy(true); try { await onRediagnose() } finally { setBusy(false) } }}
                      title="바꾼 값으로 판정 결과·점검 단계를 다시 만듭니다">⟳ 다시 진단</button>
            )}
          </div>
          {busy && <div style={m.info}>처리하는 중…</div>}
          {msg && <div style={{ ...m.info, ...(msg.ok ? m.ok : m.bad) }}>{msg.text}</div>}
          <div style={m.note}>
            시뮬레이터 값만 바뀝니다(실제 PLC에는 쓰지 않음). 바꾼 값은 다시 바꿀 때까지 유지됩니다. 메인관리자만 쓸 수 있습니다.
          </div>
        </div>
        <div style={m.foot}>
          <button type="button" style={m.close} onClick={onClose}>닫기</button>
        </div>
      </div>
    </div>
  )
}

const btnBase = { padding: '7px 14px', border: '1px solid #9aa3ad', borderRadius: '6px', background: '#fff', color: '#111',
                  fontSize: '13px', fontWeight: 600, cursor: 'pointer', boxShadow: '0 1px 0 #fff inset, 0 2px 3px rgba(0,0,0,.15)' }
const m = {
  overlay: { position: 'fixed', inset: 0, background: 'rgba(15,23,42,.35)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 50 },
  box: { width: 'min(560px, 94vw)', background: '#fff', borderRadius: '8px', overflow: 'hidden', boxShadow: '0 8px 28px rgba(0,0,0,.25)',
         display: 'flex', flexDirection: 'column' },
  head: { background: '#3f4a52', color: '#fff', fontSize: '13px', fontWeight: 700, padding: '8px 12px', userSelect: 'none' },
  body: { padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '10px' },
  devRow: { display: 'flex', alignItems: 'baseline', gap: '8px', flexWrap: 'wrap' },
  dev: { fontFamily: 'Consolas, monospace', fontSize: '17px', fontWeight: 700, color: '#0f172a' },
  cmt: { fontSize: '14px', color: '#334155' },
  now: { display: 'flex', alignItems: 'center', gap: '8px' },
  label: { fontSize: '12px', color: '#64748b' },
  chip: { padding: '1px 10px', border: '1px solid #cbd5e1', borderRadius: '10px', fontSize: '13px', fontWeight: 700, color: '#111', background: '#fff' },
  kind: { fontSize: '11px', color: '#94a3b8' },
  btns: { display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' },
  btn: btnBase,
  btnSub: { ...btnBase, fontWeight: 400 },
  btnBit: { ...btnBase, minWidth: '86px' },
  groupRow: { display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'stretch', marginTop: '8px' },
  group: { position: 'relative', display: 'flex', gap: '8px', padding: '14px 12px 10px', border: '1.5px dashed #94a3b8', borderRadius: '10px' },
  groupLabel: { position: 'absolute', top: '-9px', left: '10px', padding: '0 6px', background: '#fff', fontSize: '11px', color: '#475569', whiteSpace: 'nowrap' },
  input: { width: '140px', padding: '7px 9px', border: '1px solid #cbd5e1', borderRadius: '6px', fontSize: '14px' },
  info: { fontSize: '13px', color: '#334155', background: '#f8fafc', borderRadius: '6px', padding: '6px 9px' },
  ok: { color: '#14532d', background: '#f0fdf4' },
  bad: { color: '#7f1d1d', background: '#fef2f2' },
  note: { fontSize: '11px', color: '#64748b', lineHeight: 1.5 },
  foot: { display: 'flex', justifyContent: 'flex-end', padding: '8px 12px', borderTop: '1px solid #e2e8f0' },
  close: btnBase,
}
