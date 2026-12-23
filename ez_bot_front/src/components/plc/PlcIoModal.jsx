import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import {
  LadderLoaderContext, LadderRung, LadderSettingsContext, LadderValueContext, isConstant, LadderFocusContext,
} from './LadderDiagram'
import PlcHistory from './PlcHistory'
import PlcGuide from './PlcGuide'
import PlcSimEdit from './PlcSimEdit'
import { openCheckChannel } from './plcCheckSync'
import { OUTPUT_TYPES, OUTPUT_TYPE_MAP } from './plcLabels'
import PlcIoPoints from './PlcIoPoints'
import PlcText from './PlcText'
import './plcLadder.css'

/*
 * 챗봇 "PLC 입출력" 래더 모달 — md/plc-flow-contract.md §5·§6
 *   1) 열리면 /api/chat/plc/diagnose → 판정 근거 + DB에 있는 설명 + 래더 + PLC 값 (LLM 없이 바로)
 *   2) DB에 없던 설명이 있으면(pendingExplain) /api/chat/plc/explain 으로 LLM 설명을 받아 뒤이어 붙인다
 *   3) 자동 갱신(2026-10-23 사용자 요청) — 래더에 보이는 주소를 5초마다 다시 읽는다.
 *      앞의 읽기가 끝난 뒤 다음 읽기를 예약해서 겹치지 않고, 서버가 준 retryAfterSec 이 더 길면 그만큼 기다린다.
 *      브라우저 탭이 안 보일 때는 읽지 않는다. [자동 갱신 멈춤]으로 끌 수 있다.
 *      (요청이 많으면 PLC에 부하가 생긴다. Python도 PLC당 5초에 한 번만 C#을 부른다 — 여러 사람이 열어도 PLC 호출은 5초에 1번)
 *   4) 2026-11-26 사용자 요청: 판정 결과와 막고 있는 조건은 대화창 말풍선에 먼저 나오고(plcSignals.plcSummaryText),
 *      그 말풍선의 [⛶ 래더 보기]로 이 모달을 연다. 대화창이 이미 진단한 결과(initial)를 넘겨 주면 다시 진단하지 않는다
 *      (PLC 읽기·채팅 기록 중복 방지). 값은 열린 뒤 자동 갱신으로 새로 읽는다.
 *   ⚠️ 읽기 전용 — 값 쓰기 기능은 없다. 판정(✓/✗)은 코드가 한다.
 * 호스트(관리 포털/MES)가 띄운 확대 모달 iframe(?mode=modal) 안에서 ModalViewer 가 렌더링한다 (tableType "plc_io").
 */

const API_URL = ''   // ChatWidget 과 같음 — Vite 프록시가 /api 를 Python 으로 넘긴다
const LOCK_MS = 5000
const IO_MARK = '\n\n[I/O — 현장 점검]'   // 서버 답변(plc_io_master.render_io)의 I/O 칸 시작
const time = (s) => (s ? String(s).slice(11, 19) : '-')

/** K10 → 10, H1F → 31, E1.5 → 1.5 */
function constantValue(s) {
  const t = String(s).toUpperCase()
  if (/^K-?\d+$/.test(t)) return Number(t.slice(1))
  if (/^H[0-9A-F]+$/.test(t)) return parseInt(t.slice(1), 16)
  if (/^E-?[\d.]+$/.test(t)) return Number(t.slice(1))
  return undefined
}

/** 게이트웨이 정규화 값 → 래더 컨텍스트 (관리 화면 usePlcValues 와 같은 규칙) */
function toValueContext(vals) {
  const okEntry = (d) => {
    const e = vals[String(d).toUpperCase()] ?? vals[d]
    return e && e.ok ? e : undefined
  }
  // 카운터·타이머는 비교에 current(현재값), 접점에 on
  const numOf = (e) => {
    if (e.current !== undefined && e.current !== null) return Number(e.current)
    if (e.value !== undefined && e.value !== null) return Number(e.value)
    if (typeof e.on === 'boolean') return e.on ? 1 : 0
    return undefined
  }
  const operand = (op, judge) => {
    if (op == null) return undefined
    const c = constantValue(op)
    if (c !== undefined) return c
    const e = okEntry(op)
    if (!e || (judge && e.judgeable === false)) return undefined   // WORD 는 의미 확인 전이라 판정하지 않음
    return numOf(e)
  }
  return {
    enabled: true,
    testMode: false,
    bit: (device) => {
      const e = okEntry(device)
      return e && typeof e.on === 'boolean' ? e.on : undefined
    },
    num: (op) => operand(op, true),
    raw: (op) => operand(op, false),
    toggle: () => {},
    editNumber: () => {},
  }
}

async function post(path, body, timeout = 30000) {
  const res = await axios.post(`${API_URL}${path}`, body, { timeout })
  if (res.data?.error) throw new Error(res.data.message || '요청을 처리하지 못했습니다.')
  return res.data
}

async function get(path, params) {
  const res = await axios.get(`${API_URL}${path}`, { params, timeout: 15000 })
  if (res.data?.error) throw new Error(res.data.message || '요청을 처리하지 못했습니다.')
  return res.data
}

export default function PlcIoModal({ sessionId, userId, plcCode, device, initial, guide = false, checkKey, checks }) {
  const [diag, setDiag] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [explaining, setExplaining] = useState(false)
  const [values, setValues] = useState({})
  const [read, setRead] = useState(null)          // { readAt, ok, message, warnings, fromCache }
  const [mode, setMode] = useState('easy')
  const [lockUntil, setLockUntil] = useState(0)
  const [now, setNow] = useState(() => Date.now())
  const registry = useRef(new Map())               // 래더에 보이는 디바이스 → 등록 수
  // 차근차근 점검 (2026-11-30) — 대화창의 [▶ 차근차근 점검]으로 열면 켜진 채로 시작, 위 버튼으로 켜고 끈다
  const [guideOn, setGuideOn] = useState(!!guide)
  // ✅ 2026-12-15: 대화창 체크리스트와 확인 표시 맞추기 — checkKey(대화 말풍선)가 있을 때만
  const [syncChecks, setSyncChecks] = useState(checks || {})
  const checkChRef = useRef(null)
  useEffect(() => {
    if (!checkKey) return undefined
    const ch = openCheckChannel({ onChecks: (key, c) => { if (key === checkKey) setSyncChecks(c) } })
    checkChRef.current = ch
    ch.hello(checkKey)                     // 늦게 열려도 대화창의 지금 확인 표시를 받아 온다
    return () => { ch.close(); checkChRef.current = null }
  }, [checkKey])
  const onCheck = useCallback((dev, status) => {
    setSyncChecks((prev) => {
      const next = { ...prev }
      if (status) next[dev] = status; else delete next[dev]
      checkChRef.current?.sendChecks(checkKey, next)
      return next
    })
  }, [checkKey])
  const [focus, setFocus] = useState({ devices: new Set(), expand: [], key: '' })
  const [rediag, setRediag] = useState(false)
  const bodyRef = useRef(null)
  const onFocus = useCallback((f) => {
    setFocus(f ? { devices: new Set((f.devices || []).map((d) => String(d).toUpperCase())), expand: f.expand || [], key: f.key }
      : { devices: new Set(), expand: [], key: '' })
  }, [])

  const base = useMemo(() => ({ session_id: sessionId, user_id: userId || 'guest', plc_code: plcCode }),
    [sessionId, userId, plcCode])

  const lock = (retryAfterSec) => {
    const n = Date.now()
    setNow(n)
    setLockUntil(n + Math.max(LOCK_MS, Number(retryAfterSec || 0) * 1000))
  }

  // ===== 처음 열 때: 진단 → (필요하면) LLM 설명 =====
  useEffect(() => {
    let alive = true
    ;(async () => {
      setLoading(true)
      try {
        // 대화창이 넘겨 준 진단 결과가 같은 주소면 그대로 쓴다
        const reuse = initial && String(initial.device || '').toUpperCase() === String(device || '').toUpperCase()
        const d = reuse ? initial : await post('/api/chat/plc/diagnose', { ...base, device }, 60000)
        if (!alive) return
        setDiag(d)
        setValues(d.values || {})
        setRead({ readAt: d.readAt, ok: d.readOk, message: d.message, warnings: d.warnings || [], fromCache: false })
        lock(d.retryAfterSec)
        if (d.pendingExplain) {
          setExplaining(true)
          try {
            const e = await post('/api/chat/plc/explain', { ...base, device }, 120000)
            if (alive) setDiag((prev) => ({ ...prev, answer: e.answer, explanations: e.explanations, io: e.io || prev.io,
                                            parts: e.parts || prev.parts, signals: e.signals || prev.signals }))
          } catch (err) {
            console.error('[EZ BOT][PLC] 설명 생성 실패:', err)
          } finally {
            if (alive) setExplaining(false)
          }
        }
      } catch (e) {
        if (alive) setError(e.message || '진단하지 못했습니다.')
      } finally {
        if (alive) setLoading(false)
      }
    })()
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base, device])

  // 강조한 주소로 스크롤 — 펼침은 비동기로 열리므로 잠깐 기다렸다가 몇 번 시도한다
  useEffect(() => {
    if (!focus.key) return undefined
    let tries = 0
    const t = setInterval(() => {
      const el = bodyRef.current?.querySelector('.is-focus')
      if (el || ++tries > 10) {
        clearInterval(t)
        el?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' })
      }
    }, 250)
    return () => clearInterval(t)
  }, [focus.key])

  // 점검 가이드의 [다시 진단] — 진단을 새로 받아 단계·값을 바꾼다
  const rediagnose = async () => {
    setRediag(true)
    try {
      const d = await post('/api/chat/plc/diagnose', { ...base, device }, 60000)
      setDiag((prev) => ({ ...prev, ...d }))
      setValues(d.values || {})
      setRead({ readAt: d.readAt, ok: d.readOk, message: d.message, warnings: d.warnings || [], fromCache: false })
      lock(d.retryAfterSec)
      return d
    } catch (e) {
      setRead((prev) => ({ ...(prev || {}), ok: false, message: e.message }))
      return null
    } finally {
      setRediag(false)
    }
  }

  // 남은 잠금 시간 표시용 화면 시계 — 잠겨 있는 동안만 돈다(PLC를 부르지 않는다)
  useEffect(() => {
    if (!lockUntil) return undefined
    const t = setInterval(() => {
      const n = Date.now()
      setNow(n)
      if (n >= lockUntil) clearInterval(t)
    }, 250)
    return () => clearInterval(t)
  }, [lockUntil])
  const remainSec = Math.max(0, Math.ceil((lockUntil - now) / 1000))

  const register = useCallback((devices) => {
    devices.forEach((d) => registry.current.set(d, (registry.current.get(d) ?? 0) + 1))
    return () => devices.forEach((d) => {
      const n = (registry.current.get(d) ?? 1) - 1
      if (n <= 0) registry.current.delete(d)
      else registry.current.set(d, n)
    })
  }, [])

  // ===== 자동 갱신 — 래더에 보이는 주소만, 5초마다 =====
  const [refreshing, setRefreshing] = useState(false)
  const [autoOn, setAutoOn] = useState(true)
  const [finalMode, setFinalMode] = useState(false)   // 차근차근 점검 [확인완료] 뒤 — 최종 판정 결과 표시
  const refresh = async () => {
    const list = [...registry.current.keys()].filter((d) => !isConstant(d))
    // 보이는 주소가 없거나 탭이 안 보이면 읽지 않고 다음 차례만 미룬다
    if (list.length === 0 || document.hidden) { lock(0); return }
    setRefreshing(true)
    try {
      const r = await post('/api/chat/plc/refresh', { ...base, devices: list })
      setValues((prev) => ({ ...prev, ...(r.values || {}) }))
      setRead({ readAt: r.ok ? r.readAt : r.lastReadAt, ok: !!r.ok, message: r.message,
                warnings: r.warnings || [], fromCache: !!r.fromCache })
      lock(r.retryAfterSec)
    } catch (e) {
      setRead((prev) => ({ ...(prev || {}), ok: false, message: e.message }))
      lock(0)
    } finally {
      setRefreshing(false)
    }
  }
  const refreshRef = useRef(refresh)
  refreshRef.current = refresh

  // 다음 읽기 예약 — 앞의 읽기가 끝나 lockUntil 이 새로 정해질 때마다 다시 잡는다(겹치지 않게)
  useEffect(() => {
    if (!autoOn || !diag || loading || refreshing) return undefined
    const wait = Math.max(1000, lockUntil - Date.now())
    const t = setTimeout(() => refreshRef.current(), wait)
    return () => clearTimeout(t)
  }, [autoOn, diag, loading, refreshing, lockUntil])

  // ===== 하위 디바이스(▸) 펼치기 — 값은 다음 자동 갱신 때 들어온다 =====
  const cacheRef = useRef(new Map())
  const loader = useCallback((dev) => {
    const cache = cacheRef.current
    if (!cache.has(dev)) {
      const p = get('/api/chat/plc/device', { ...base, device: dev })
      p.catch(() => cache.delete(dev))
      cache.set(dev, p)
    }
    return cache.get(dev)
  }, [base])

  // ===== 메인관리자 — 주소 더블클릭으로 시뮬레이터 값 바꾸기 (2026-12-22) =====
  //   서버가 메인관리자 + 시뮬레이터 PLC 일 때만 canEdit=true. 아니면 더블클릭해도 아무 일 없음.
  const [canEdit, setCanEdit] = useState(false)
  const [simEdit, setSimEdit] = useState(null)       // { device, comment }
  useEffect(() => {
    let alive = true
    get('/api/chat/plc/sim/can', base).then((r) => { if (alive) setCanEdit(!!r?.canEdit) }).catch(() => {})
    return () => { alive = false }
  }, [base])
  const openSimEdit = useCallback((device, comment) => {
    if (!device || isConstant(device)) return
    setSimEdit({ device: String(device).toUpperCase(), comment })
  }, [])
  const applySim = async (action, value) => {
    await post('/api/chat/plc/sim/set', { ...base, device: simEdit.device, action, value: value ?? null })
    // 게이트웨이가 PLC당 5초 캐시라 조금 뒤에 한 번 더 읽는다(자동 갱신이 꺼져 있어도 반영되게)
    setTimeout(() => refreshRef.current?.(), 5500)
  }

  const valueContext = useMemo(() => ({ ...toValueContext(values), edit: canEdit ? openSimEdit : null }),
    [values, canEdit, openSimEdit])
  const view = diag?.ladder
  const outputs = useMemo(() => {
    if (!view) return []
    return OUTPUT_TYPES.flatMap((t) => (view.outputs?.[t.value] ?? []).map((o) => ({ ...o, type: t.value })))
      .concat(Object.entries(view.outputs ?? {})
        .filter(([t]) => !OUTPUT_TYPE_MAP[t])
        .flatMap(([t, list]) => list.map((o) => ({ ...o, type: t }))))
  }, [view])

  if (loading && !diag) {
    return <div className="ez-plc" style={st.wrap}><div style={st.center}>PLC 값을 읽고 조건을 판정하는 중…</div></div>
  }
  if (error) {
    return <div className="ez-plc" style={st.wrap}><div className="pl-live-note is-error">{error}</div></div>
  }

  const ioShown = (diag?.io?.items || []).some((i) => i.registered)
  // 판정 결과 칸 — 결론 + 판정 근거(래더 조건) 텍스트. 관련 신호 목록은 대화창에 먼저 나오므로 여기서는 뺀다.
  const parts = diag?.parts
  const answerText = parts
    ? [parts.notice, parts.conclusion, parts.history, parts.ladder, parts.ioDoc, parts.partManual].filter(Boolean).join('\n\n')
    : (ioShown ? String(diag.answer || '').split(IO_MARK)[0] : diag.answer)
  return (
    <div className="ez-plc" style={st.wrap}>
      {/* ✅ 위(제목·버튼·안내·판정 결과)는 항상 보이고, 아래 SET/RST/코일 조건 영역만 스크롤된다 */}
      <div style={st.top}>
      <div className="pl-device-header" style={st.header}>
        <div className="pl-title">
          <h1 style={st.h1}>{diag.device}</h1>
          <span className={`pl-title-comment${view?.comment ? '' : ' is-empty'}`}>{view?.comment || '(코멘트 없음)'}</span>
        </div>
        <span className="pl-badge pl-badge-cat">PLC {plcCode}</span>
        {/* ✅ 읽은 시각·경고는 PLC 이름 옆에 작게 — 긴 설명은 마우스를 올리면 보인다 (자리를 덜 차지하게) */}
        <span style={read?.ok ? st.chipOk : st.chipBad}
              title={read?.ok
                ? `PLC 값을 ${time(read.readAt)}에 읽었습니다${read.fromCache ? ' (5초 안에 다시 요청해 직전 값)' : ''}.\n5초마다 자동으로 다시 읽습니다(펼친 하위 조건도 다음 갱신 때 값이 들어옵니다). 값이 없는 조건은 회색입니다.`
                : `${read?.message || 'PLC 값을 읽지 못했습니다.'}\n값이 없는 조건은 판정하지 않습니다.${read?.readAt ? `\n직전에 읽은 시각 ${time(read.readAt)}` : ''}`}>
          {read?.ok ? `● ${time(read.readAt)} 읽음${read.fromCache ? ' (직전 값)' : ''}` : `● ${read?.message || '읽기 실패'}`}
        </span>
        {canEdit && (
          <span style={st.chipWarn} title="메인관리자 전용: 래더·점검 카드의 주소를 더블클릭하면 시뮬레이터 값을 바꿀 수 있습니다 (실제 PLC 아님)">
            주소 더블클릭 = 값 바꾸기
          </span>
        )}
        {(read?.warnings || []).length > 0 && (
          <span style={st.chipWarn} title={(read.warnings || []).join('\n')}>주소 해석 경고 {(read.warnings || []).length}건</span>
        )}
        <div className="pl-toolbar">
          <div className="pl-seg" role="tablist" aria-label="보기 방식">
            <button type="button" className={mode === 'easy' ? 'is-active' : ''} onClick={() => setMode('easy')}>쉬운 표시</button>
            <button type="button" className={mode === 'symbol' ? 'is-active' : ''} onClick={() => setMode('symbol')}>래더 기호</button>
            <button type="button" className={mode === 'tree' ? 'is-active' : ''} onClick={() => setMode('tree')}>트리</button>
          </div>
          {(diag?.steps || []).length > 0 && (
            <button type="button" className={`pl-tool-btn${guideOn ? ' is-on' : ''}`} onClick={() => { setGuideOn((v) => !v); setFinalMode(false) }}
                    title="이상 조건을 순서대로 하나씩 확인합니다">
              {guideOn ? '점검 안내 끄기' : '차근차근 점검'}
            </button>
          )}
          <button type="button" className={`pl-tool-btn${autoOn ? ' is-on' : ''}`} onClick={() => { setAutoOn((v) => !v); setFinalMode(false) }}
                  title="래더에 보이는 주소의 PLC 값을 5초마다 다시 읽습니다. 누르면 멈추거나 다시 시작합니다">
            {autoOn
              ? (refreshing ? '⟳ 읽는 중…' : `자동 갱신 (${remainSec || 0}초 뒤)`)
              : '자동 갱신 재개'}
          </button>
        </div>
      </div>


      {guideOn && (diag?.steps || []).length > 0 ? (
        // ✅ 2026-12-22: 점검하면서 과거 이력·언제부터를 같이 보게 — 좌: 차근차근 점검 / 우: 이력 요약 (최종 판정은 한 칸 그대로)
        <div style={st.guideRow}>
        <div style={st.guideCol}>
        <PlcGuide steps={diag.steps} target={{ device: diag.device, comment: view?.comment }} values={values}
                  busy={rediag} onFocus={onFocus} onRediagnose={rediagnose}
                  syncChecks={checkKey ? syncChecks : null} onCheck={checkKey ? onCheck : null}
                  onEditValue={canEdit ? openSimEdit : null}
                  onClose={() => { setGuideOn(false); onFocus(null) }}
                  onComplete={() => {
                    // 확인완료: 자동 갱신을 먼저 멈추고 점검 안내를 닫은 뒤(진단이 느리거나 실패해도 화면은 바로 바뀐다)
                    //          마지막으로 한 번 더 진단해 최종 판정 결과를 채운다 — 진단 중에는 판정 칸에 "다시 진단하는 중…"
                    setAutoOn(false)
                    setGuideOn(false)
                    onFocus(null)
                    setFinalMode(true)
                    rediagnose()
                  }} />
        </div>
        <div style={st.histCol}>
          <PlcHistory data={diag?.history} />
        </div>
        </div>
      ) : (
      <div style={st.answerBox}>
        <div style={st.answerTitle}>
          {finalMode ? '최종 판정 결과' : '판정 결과'}
          {rediag ? ' · 다시 진단하는 중…' : explaining ? ' · 설명을 만드는 중…' : ''}
          {finalMode && !rediag && ' · 자동 갱신 멈춤'}
        </div>
        <div style={st.answer}>
          {/* I/O 부분은 텍스트 대신 펼침/접힘 카드로 (채팅 기록에는 텍스트 전체가 남는다) */}
          <PlcText text={answerText} />
          {ioShown && <PlcIoPoints io={diag.io} />}
        </div>
      </div>
      )}
      </div>

      <div className="pl-detail-body" style={st.body} ref={bodyRef}>
        {outputs.length === 0 && <div className="pl-muted">이 디바이스를 출력(코일/SET/RST …)으로 쓰는 명령이 없습니다. 입력(X) 등 외부 신호일 수 있습니다.</div>}
        <LadderSettingsContext.Provider value={{ display: mode, editComment: null }}>
          <LadderLoaderContext.Provider value={loader}>
            <LadderValueContext.Provider value={valueContext}>
              <LadderFocusContext.Provider value={focus}>
                {outputs.map((o) => (
                  <LadderRung key={o.outputId} output={o} type={o.type} device={diag.device} deviceComment={view?.comment}
                              path={[diag.device]} register={register} />
                ))}
              </LadderFocusContext.Provider>
            </LadderValueContext.Provider>
          </LadderLoaderContext.Provider>
        </LadderSettingsContext.Provider>
      </div>

      {simEdit && (
        <PlcSimEdit target={simEdit} entry={values[simEdit.device]} onApply={applySim}
                    onRediagnose={rediagnose} onClose={() => setSimEdit(null)} />
      )}

      {/* 우측 하단 닫기 — 모달 전체를 닫는다(채팅 위젯을 띄운 부모 창에 알림) */}
      <div style={st.footer}>
        <button type="button" style={st.closeBtn}
                onClick={() => window.top.postMessage({ type: 'EZ_BOT_CLOSE_MODAL' }, '*')}>닫기</button>
      </div>
    </div>
  )
}

// ✅ 높이 — ModalViewer 몸통(bodyFixed)이 높이를 그대로 넘겨 주고, wrap 은 그 높이를 꽉 채운다.
//    위(top)는 늘어나지 않고, 조건 영역(body)이 남은 높이를 받아 혼자 스크롤된다.
//    판정 결과가 길면 그 칸 안에서만 스크롤되게 높이를 제한한다(모달 높이의 35%) — 조건 영역이 가려지지 않게.
const st = {
  wrap: { flex: 1, minHeight: 0, height: '100%', padding: '12px 16px', boxSizing: 'border-box',
          display: 'flex', flexDirection: 'column', gap: '8px', overflow: 'hidden' },
  top: { flexShrink: 0, display: 'flex', flexDirection: 'column', gap: '8px' },
  center: { padding: '40px', textAlign: 'center', color: '#64748b' },
  header: { flexWrap: 'wrap', gap: '8px', alignItems: 'center' },
  chipOk: { fontSize: '12px', padding: '2px 8px', borderRadius: '10px', background: 'rgba(34,197,94,.14)', color: '#15803d', cursor: 'help', whiteSpace: 'nowrap' },
  chipBad: { fontSize: '12px', padding: '2px 8px', borderRadius: '10px', background: 'rgba(239,68,68,.12)', color: '#b91c1c', cursor: 'help', whiteSpace: 'nowrap' },
  chipWarn: { fontSize: '12px', padding: '2px 8px', borderRadius: '10px', background: 'rgba(245,158,11,.14)', color: '#b45309', cursor: 'help', whiteSpace: 'nowrap' },
  h1: { fontSize: '18px', margin: 0 },
  answerBox: { background: '#fff', border: '1px solid #e2e8f0', borderRadius: '8px', padding: '10px 12px' },
  answerTitle: { fontSize: '12px', fontWeight: 700, color: '#475569', marginBottom: '6px' },
  footer: { flexShrink: 0, display: 'flex', justifyContent: 'flex-end', paddingTop: '6px', borderTop: '1px solid #e2e8f0' },
  closeBtn: { padding: '7px 18px', border: '1px solid #cbd5e1', borderRadius: '6px', background: '#fff', color: '#111',
              fontSize: '13px', fontWeight: 600, cursor: 'pointer', boxShadow: '0 1px 0 #fff inset, 0 2px 3px rgba(0,0,0,.15)' },
  // 차근차근 점검 + 이력 — 반반, 각 칸은 넘치면 칸 안에서만 스크롤
  guideRow: { display: 'flex', gap: '8px', alignItems: 'stretch', maxHeight: '42vh', minHeight: 0 },
  // ✅ 2026-12-22: 두 칸 높이 맞춤 — 칸은 줄 높이(stretch)를 받고, 안의 상자가 그 높이를 꽉 채운다
  guideCol: { flex: '1 1 0', minWidth: 0, overflow: 'auto', display: 'flex', flexDirection: 'column' },
  histCol: { flex: '1 1 0', minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' },
  histBody: { fontSize: '13px', lineHeight: 1.6, color: '#1f2937', overflow: 'auto', minHeight: 0, flex: 1 },
  answer: { fontSize: '13px', lineHeight: 1.6, color: '#1f2937', maxHeight: '35vh', overflow: 'auto' },
  body: { flex: 1, minHeight: 0, overflow: 'auto', borderTop: '1px solid #e2e8f0', paddingTop: '8px' },
}
