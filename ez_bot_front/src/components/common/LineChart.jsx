import { useLayoutEffect, useMemo, useRef, useState } from "react"

/**
 * 꺾은선 차트 — 인라인 SVG, 라이브러리 없음 (2026-12-02 UI 지침 3번: Highcharts·ApexCharts 제거, 폐쇄망 배포).
 *
 * props
 *   categories  X축 라벨 배열 ("2026-12-02\n10:30" 처럼 \n 이 있으면 두 줄)
 *   series      [{ name, data: [숫자|null…], unit }] — 단위별로 Y축을 나눈다.
 *               왼쪽 = ℃, 오른쪽 1번 = %(CP), 오른쪽 2번부터 = 그 밖의 단위(Hz 등 수집 대상 단위 그대로)
 *   선은 그림 영역(clipPath) 안에서만 그린다 — 고정 축 범위를 넘는 값이나 점 수가 어긋난 데이터도 밖으로 안 나간다.
 *   height      픽셀 높이 (기본 220)
 *   big         확대창용 큰 글자
 * 축·눈금·값 라벨·범례만 그린다. 애니메이션·그라데이션 없음. 범례를 누르면 그 선을 숨긴다.
 * 마우스를 올리면 그 시점의 값들을 보여 준다.
 */

// 2026-12-03 사용자 요청: 온도 추이 축 고정 — 왼쪽 온도 0~1200 ℃, 오른쪽 CP 0~2 %
//   (그 밖의 단위, 예: 벨트속도 Hz 는 값에 맞춰 자동)
const FIXED_AXIS = {
  "℃": { ticks: [0, 200, 400, 600, 800, 1000, 1200] },
  "%C": { ticks: [0, 0.2, 0.4, 0.6, 0.8, 1, 1.2, 1.4, 1.6, 1.8, 2] },   // 0.2 단위 (사용자 요청)
  "%": { ticks: [0, 0.2, 0.4, 0.6, 0.8, 1, 1.2, 1.4, 1.6, 1.8, 2] },
}
const AXIS_ORDER = ["℃", "%C", "%"]   // 온도는 늘 왼쪽 첫 축, CP 는 그다음(오른쪽 1번), 나머지는 오른쪽 2번부터

const PALETTE = ["#2c6e74", "#c0392b", "#d98b1f", "#5b4b8a", "#4a7f3a", "#7a3d27", "#1f6fb2", "#777777"]

function niceTicks(min, max, count = 5) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1]
  if (min === max) { min -= 1; max += 1 }
  const span = max - min
  const step0 = span / (count - 1)
  const mag = 10 ** Math.floor(Math.log10(step0))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) || step0
  const lo = Math.floor(min / step) * step
  const hi = Math.ceil(max / step) * step
  const out = []
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v * 1e6) / 1e6)
  return out
}

const fmt = (v) => (v == null ? "-" : Math.abs(v) >= 100 ? String(Math.round(v * 10) / 10) : String(Math.round(v * 100) / 100))

export default function LineChart({ categories = [], series = [], height = 220, big = false }) {
  const wrapRef = useRef(null)
  const clipId = useRef(`lc${Math.random().toString(36).slice(2, 9)}`).current
  const boxRef = useRef(null)
  const [boxW, setBoxW] = useState(0)
  const [hidden, setHidden] = useState(() => new Set())
  const [hover, setHover] = useState(null)
  const fs = big ? 12 : 10

  const units = useMemo(() => {
    const u = []
    series.forEach((s) => { const k = s.unit || "℃"; if (!u.includes(k)) u.push(k) })
    const rank = (k) => { const i = AXIS_ORDER.indexOf(k); return i < 0 ? AXIS_ORDER.length : i }
    u.sort((a, b) => rank(a) - rank(b))
    return u.length ? u : ["℃"]
  }, [series])

  // 실제 폭으로 그린다 — 늘려 그리면 글자가 찌그러진다
  useLayoutEffect(() => {
    const el = boxRef.current
    if (!el) return undefined
    const set = () => setBoxW(Math.round(el.clientWidth))
    set()
    const ro = new ResizeObserver(set)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const W = Math.max(240, boxW || 480)
  const AX = big ? 52 : 44            // Y축 하나의 폭
  const rightAxes = Math.max(0, units.length - 1)
  const L = AX, R = 10 + rightAxes * AX, T = fs + 12, B = big ? 40 : 34   // 위 여백 = 축 단위 글자 자리
  const H = height
  const n = categories.length
  const x = (i) => L + (n <= 1 ? 0 : (i / (n - 1)) * (W - L - R))

  const axes = useMemo(() => units.map((u) => {
    const vals = []
    series.forEach((s, si) => {
      if ((s.unit || "℃") !== u || hidden.has(si)) return
      s.data.slice(0, n).forEach((v) => { if (v != null && Number.isFinite(Number(v))) vals.push(Number(v)) })
    })
    const ticks = FIXED_AXIS[u] ? FIXED_AXIS[u].ticks
      : vals.length ? niceTicks(Math.min(...vals), Math.max(...vals)) : [0, 1]
    const lo = ticks[0], hi = ticks[ticks.length - 1]
    return { unit: u, ticks, y: (v) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B) }
  }), [units, series, hidden, H, T, B, n])

  const step = Math.max(1, Math.ceil(n / (big ? 10 : 4)))

  const onMove = (e) => {
    const r = wrapRef.current?.getBoundingClientRect()
    if (!r || n === 0) return
    const px = ((e.clientX - r.left) / r.width) * W
    const i = Math.round(((px - L) / (W - L - R)) * (n - 1))
    setHover(i >= 0 && i < n ? i : null)
  }

  if (!series.length || !n) return null
  const ax0 = axes[0]
  return (
    <div ref={boxRef} style={{ position: "relative", fontFamily: "inherit" }}>
      <svg ref={wrapRef} viewBox={`0 0 ${W} ${H}`} width="100%" height={H}
           style={{ display: "block", background: "#fff" }} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        {/* 가로 눈금선 — 첫 축 기준 */}
        {ax0.ticks.map((v) => <line key={`g${v}`} x1={L} x2={W - R} y1={ax0.y(v)} y2={ax0.y(v)} stroke="#eceef1" />)}
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke="#c9cdd2" />
        {/* Y축들 */}
        {axes.map((a, ai) => {
          const xPos = ai === 0 ? L : W - R + (ai - 1) * AX
          const anchor = ai === 0 ? "end" : "start"
          const dx = ai === 0 ? -5 : 5
          return (
            <g key={a.unit}>
              <line x1={xPos} x2={xPos} y1={T} y2={H - B} stroke="#c9cdd2" />
              {a.ticks.map((v) => (
                <text key={v} x={xPos + dx} y={a.y(v) + 3} textAnchor={anchor} fontSize={fs} fill="#666"
                      style={{ vectorEffect: "non-scaling-stroke" }}>{fmt(v)}</text>
              ))}
              <text x={xPos} y={fs + 2} textAnchor="middle" fontSize={fs} fill="#333" fontWeight="bold">{a.unit}</text>
            </g>
          )
        })}
        {/* X축 라벨 */}
        {categories.map((c, i) => (i % step === 0 || (i === n - 1 && (n - 1) % step > step * 0.6)) && (
          <text key={`x${i}`} x={x(i)} y={H - B + fs + 4} textAnchor="middle" fontSize={fs} fill="#666">
            {String(c).split("\n").map((part, k) => <tspan key={k} x={x(i)} dy={k ? fs + 2 : 0}>{part}</tspan>)}
          </text>
        ))}
        <defs>
          <clipPath id={clipId}><rect x={L} y={T} width={Math.max(0, W - L - R)} height={Math.max(0, H - T - B)} /></clipPath>
        </defs>
        {/* 선 — 그림 영역 밖은 잘라 낸다 */}
        <g clipPath={`url(#${clipId})`}>
        {series.map((s, si) => {
          if (hidden.has(si)) return null
          const a = axes[units.indexOf(s.unit || "℃")]
          let d = ""
          let pen = false
          s.data.slice(0, n).forEach((v, i) => {
            if (v == null || !Number.isFinite(Number(v))) { pen = false; return }
            d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${a.y(Number(v)).toFixed(1)}`
            pen = true
          })
          return <path key={si} d={d} fill="none" stroke={PALETTE[si % PALETTE.length]} strokeWidth={big ? 2 : 1.6}
                       vectorEffect="non-scaling-stroke" />
        })}
        </g>
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="#999" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />}
      </svg>

      {hover != null && (
        <div style={{ position: "absolute", top: 4, left: `${Math.min(70, (x(hover) / W) * 100)}%`, pointerEvents: "none",
                      background: "#fff", border: "1px solid #d6d9de", padding: "4px 8px", fontSize: big ? 12 : 11,
                      boxShadow: "0 1px 3px rgba(0,0,0,.12)", whiteSpace: "nowrap", zIndex: 2 }}>
          <div style={{ fontWeight: "bold", marginBottom: 2 }}>{String(categories[hover]).replace("\n", " ")}</div>
          {series.map((s, si) => !hidden.has(si) && (
            <div key={si}><span style={{ color: PALETTE[si % PALETTE.length] }}>■</span> {s.name}: {fmt(s.data[hover] == null ? null : Number(s.data[hover]))} {s.unit || ""}</div>
          ))}
        </div>
      )}

      {/* 범례 — 누르면 그 선을 숨기거나 다시 보인다 */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 12px", justifyContent: "center", marginTop: 4, fontSize: big ? 13 : 11 }}>
        {series.map((s, si) => (
          <button key={si} type="button"
                  onClick={() => setHidden((h) => { const nx = new Set(h); if (nx.has(si)) nx.delete(si); else nx.add(si); return nx })}
                  style={{ border: "none", background: "none", cursor: "pointer", padding: 0, font: "inherit",
                           color: hidden.has(si) ? "#bbb" : "#333", display: "inline-flex", alignItems: "center", gap: 4 }}>
            <span style={{ width: 14, height: 0, borderTop: `2px solid ${hidden.has(si) ? "#ccc" : PALETTE[si % PALETTE.length]}` }} />
            {s.name}{s.unit ? ` (${s.unit})` : ""}
          </button>
        ))}
      </div>
    </div>
  )
}
