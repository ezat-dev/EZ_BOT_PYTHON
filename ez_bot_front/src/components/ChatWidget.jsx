import { useState, useEffect, useRef, Fragment } from "react"
import axios from "axios"
import Highcharts from "highcharts"
import HighchartsReactRaw from "highcharts-react-official"
// ✅ 번들러(Vite)에 따라 default export가 컴포넌트가 아니라
//    모듈 객체 자체로 잡히는 CJS/ESM interop 이슈 방어
const HighchartsReact = HighchartsReactRaw.default || HighchartsReactRaw
import { TabulatorFull as Tabulator } from "tabulator-tables"
import "tabulator-tables/dist/css/tabulator.min.css"
import ReactMarkdown from "react-markdown"
import rehypeRaw from "rehype-raw"
import html2canvas from "html2canvas"
import { jsPDF } from "jspdf"

const API_URL = "http://192.168.1.103:8000"

// ✅ "리포트로 보기" 기능 스위치 — 알람 100건+ 같은 대량 데이터 페이지 처리 등
//    아직 다듬어야 할 부분이 남아있어서 완성 전까지 버튼을 숨겨둠.
//    완성되면 true로 바꾸면 바로 다시 노출됨 (버튼 관련 코드는 그대로 둠).
const REPORT_FEATURE_ENABLED = false

// =============================================
// CSS 주입
// =============================================
const tabulatorCSS = `
  .tabulator { border: 1px solid #e0e0e0 !important; border-radius: 8px !important;
               font-family: 'Malgun Gothic', sans-serif !important; font-size: 13px !important; }
  .tabulator .tabulator-header { background: #f0f2f7 !important;
               border-bottom: 2px solid #dde0e8 !important; border-radius: 8px 8px 0 0 !important; }
  .tabulator .tabulator-header .tabulator-col { background: #f0f2f7 !important;
               border-right: 1px solid #e0e0e0 !important; color: #444 !important;
               font-weight: 600 !important; font-size: 13px !important; }
  .tabulator .tabulator-row { background: #ffffff !important;
               border-bottom: 1px solid #eeeeee !important; color: #222 !important; }
  .tabulator .tabulator-row:nth-child(even) { background: #fafbfc !important; }
  .tabulator .tabulator-row:hover { background: #eef3ff !important; }
  .tabulator .tabulator-cell { border-right: none !important;
               padding: 9px 12px !important; color: #222 !important; font-size: 12pt !important; }
  .tabulator .tabulator-footer { background: #f0f2f7 !important;
               border-top: 1px solid #dde0e8 !important; border-radius: 0 0 8px 8px !important;
               padding: 6px 10px !important; }
  .tabulator .tabulator-footer .tabulator-page { background: #fff !important;
               border: 1px solid #dde0e8 !important; border-radius: 4px !important;
               color: #444 !important; font-size: 11pt !important;
               padding: 3px 8px !important; cursor: pointer !important; }
  .tabulator .tabulator-footer .tabulator-page:hover,
  .tabulator .tabulator-footer .tabulator-page.active {
               background: #4A90E2 !important; color: #fff !important;
               border-color: #4A90E2 !important; }
  .tabulator .tabulator-footer .tabulator-page[disabled] { opacity: 0.4 !important; }
`

const markdownCSS = `
  .bot-markdown { line-height: 1.7; font-size: 12pt; }
  .bot-markdown p { margin: 4px 0; line-height: 1.7; }
  .bot-markdown strong { color: #2d3748; font-weight: 700; }
  .bot-markdown ul {
    list-style-type: disc;
    padding-left: 20px;
    margin: 4px 0;
  }
  .bot-markdown ul > li {
    padding: 2px 0;
    line-height: 1.6;
  }
  .bot-markdown ul > li::marker {
    color: #4A90E2;
  }
  .bot-markdown ul ul {
    list-style-type: circle;
    padding-left: 18px;
    margin: 2px 0;
  }
  .bot-markdown ul ul > li::marker {
    color: #a0aec0;
  }
  .bot-markdown ol {
    padding-left: 20px;
    margin: 4px 0;
  }
  .bot-markdown ol > li {
    padding: 2px 0;
    line-height: 1.6;
  }
  .bot-markdown ol > li::marker {
    color: #2d3748;
    font-weight: 600;
  }
  .bot-markdown ol ul {
    margin: 4px 0 6px 4px;
  }
  .bot-markdown h1, .bot-markdown h2, .bot-markdown h3 {
    font-size: 13pt;
    font-weight: 700;
    margin: 8px 0 4px;
    color: #2d3748;
  }
  .bot-markdown code {
    background: #f0f2f7;
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 11pt;
  }
  .bot-markdown blockquote {
    border-left: 3px solid #4A90E2;
    padding-left: 10px;
    color: #718096;
    margin: 4px 0;
  }
`

function InjectCSS() {
  useEffect(() => {
    const style = document.createElement("style")
    style.innerHTML = tabulatorCSS + markdownCSS
    document.head.appendChild(style)
    return () => document.head.removeChild(style)
  }, [])
  return null
}

// =============================================
// 로딩 점 애니메이션
// =============================================
function LoadingDots() {
  const [dots, setDots] = useState(1)
  useEffect(() => {
    const timer = setInterval(() => {
      setDots(prev => prev >= 10 ? 1 : prev + 1)
    }, 300)
    return () => clearInterval(timer)
  }, [])
  return (
    <span style={{ color:"#a0aec0", fontStyle:"italic" }}>
      답변 생성 중{".".repeat(dots)}
    </span>
  )
}

// =============================================
// 타이핑 애니메이션 (마크다운 렌더링)
// =============================================
function TypingText({ text, speed = 20, onDone }) {
  const [displayed, setDisplayed] = useState("")
  useEffect(() => {
    setDisplayed("")
    let i = 0
    const timer = setInterval(() => {
      setDisplayed(text.slice(0, i + 1))
      i++
      if (i >= text.length) {
        clearInterval(timer)
        onDone && onDone()
      }
    }, speed)
    return () => clearInterval(timer)
  }, [text])
  return <div className="bot-markdown"><ReactMarkdown rehypePlugins={[rehypeRaw]}>{displayed}</ReactMarkdown></div>
}

// =============================================
// 알람 테이블
// =============================================
const ALARM_STATUS_COLORS = { "발생중": "#e53e3e", "해제": "#38a169" }

function AlarmTable({ data, title = "알람 이력", expanded = false }) {
  const tableRef = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !data?.length) return
    new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "60vh" : "200px",
      pagination:"local", paginationSize: expanded ? 15 : 5,
      locale:true,
      langs: { "default": { "pagination": { "first":"처음","prev":"이전","next":"다음","last":"마지막" } } },
      columns: [
        { title:"발생시각", field:"alarm_dt", width:100,
          // ✅ 날짜/시간을 두 줄로 표시 (위: 날짜, 아래: 시간) - 폭이 좁아도 안 잘림
          formatter:(cell) => {
            const raw = String(cell.getValue()||"").replace("T", " ")
            const [date, time] = raw.split(" ")
            return `<div style="line-height:1.35">
                      <div>${date||""}</div>
                      <div style="color:#718096;font-size:10pt">${time ? time.substring(0,5) : ""}</div>
                    </div>`
          } },
        { title:"알람내용", field:"alarm_nm", widthGrow:2 }
      ],
      rowFormatter:(row) => {
        const el = row.getElement()
        el.style.fontSize = "12pt"
        const color = ALARM_STATUS_COLORS[row.getData().status] || "#a0aec0"
        el.style.borderLeft = `4px solid ${color}`
      }
    })
  }, [data, expanded])
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", flexWrap:"wrap", gap:"6px", marginBottom:"6px" }}>
        <span style={{ fontSize:"12pt", fontWeight:600, color:"#e53e3e" }}>🚨 {title}</span>
        {data?.length > 0 && (
          <div style={{ display:"flex", gap:"10px", alignItems:"center" }}>
            {/* ✅ 발생/해제 범례 — 상태 컬럼 대신 여기서 한 번에 표시, 리스트는 행 왼쪽 색상 바로 구분 */}
            <div style={{ display:"flex", gap:"10px", fontSize:"10pt", color:"#4a5568" }}>
              {Object.entries(ALARM_STATUS_COLORS).map(([label, color]) => (
                <span key={label} style={{ display:"flex", alignItems:"center", gap:"4px" }}>
                  <span style={{ width:"8px", height:"8px", borderRadius:"50%", background:color, display:"inline-block" }} />
                  {label}
                </span>
              ))}
            </div>
            {!expanded && (
              <button style={styles.expandBtn}
                onClick={() => window.top.postMessage({ type:"OPEN_MODAL", title, data, tableType:"alarm" }, "*")}>
                ⛶ 확대
              </button>
            )}
          </div>
        )}
      </div>
      {data?.length > 0
        ? <div ref={tableRef} />
        : <div style={{ padding:"14px", textAlign:"center", color:"#a0aec0", fontSize:"11pt",
                        background:"#f7fafc", borderRadius:"8px" }}>
            발생된 알람이 없습니다.
          </div>}
    </div>
  )
}

// =============================================
// 작업조건 테이블
// =============================================
function WorkTable({ data, title = "작업 처리조건", expanded = false }) {
  const tableRef = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !data?.length) return
    new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "60vh" : "200px",
      columns: [
        { title:"조건명", field:"name",  widthGrow:1 },
        { title:"값",    field:"value", width:100, hozAlign:"center" },
        { title:"단위",  field:"unit",  width:70,  hozAlign:"center" }
      ],
      rowFormatter:(row) => { row.getElement().style.fontSize="12pt" }
    })
  }, [data, expanded])
  return (
    <div style={{ marginTop:"8px" }}>
      <span style={{ fontSize:"12pt", fontWeight:600, color:"#4A90E2" }}>⚙️ {title}</span>
      <div ref={tableRef} style={{ marginTop:"6px" }} />
    </div>
  )
}

// =============================================
// 온도 차트 (Highcharts)
// =============================================
function TempChart({ data, title = "온도 추이", expanded = false }) {
  if (!data?.series?.length) return null

  // ✅ X축: "년-월-일" 줄바꿈 "시:분" 두 줄로 표시
  const categories = data.categories.map(dt => {
    const s = String(dt)
    if (s.length < 16) return s
    return s.substring(0,10) + '\n' + s.substring(11,16)
  })

  // ✅ 시리즈에 붙어있는 unit 기준으로 Y축을 단위별로 분리
  //    첫 번째 등장 단위 → 왼쪽, 그 다음부터 등장하는 단위들은 순서대로 오른쪽에 쌓임
  const units = []
  data.series.forEach(s => { if (s.unit && !units.includes(s.unit)) units.push(s.unit) })
  if (units.length === 0) units.push('℃')

  const yAxes = units.map((u, idx) => ({
    title: { text: u, style:{ fontSize: expanded ? "12px" : "10px" } },
    labels: { style:{ fontSize: expanded ? "11px" : "9px" } },
    opposite: idx > 0,                       // 0번(첫 단위)만 왼쪽, 나머지는 오른쪽
    offset: idx > 1 ? (idx - 1) * 50 : 0,    // 오른쪽에 단위가 2개 이상이면 겹치지 않게 간격
    gridLineWidth: idx === 0 ? 1 : 0          // 그리드선은 첫 축 기준으로만 (여러 축이라 겹치는 것 방지)
  }))

  const seriesWithAxis = data.series.map(s => ({
    name: s.name,
    data: s.data,
    yAxis: units.indexOf(s.unit || '℃'),
    tooltip: { valueSuffix: ' ' + (s.unit || '') }
  }))

  const options = {
    chart: { type:"line", height: expanded ? 480 : 220, backgroundColor:"transparent" },
    title: { text:null },
    xAxis: {
      categories,
      tickInterval: Math.ceil(categories.length/(expanded ? 10 : 4)),
      labels: { style:{ fontSize: expanded ? "12px" : "9px" } }
    },
    yAxis: yAxes,
    legend: { enabled:true, itemStyle:{ fontSize: expanded ? "13px" : "11px" } },
    tooltip: { shared:true },
    series: seriesWithAxis,
    credits: { enabled:false },
    plotOptions: { line: { marker:{ enabled:false } } }
  }
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", marginBottom:"6px" }}>
        <span style={{ fontSize:"12pt", fontWeight:600, color:"#dd6b20" }}>🌡️ {title}</span>
        {!expanded && (
          <button style={styles.expandBtn}
            onClick={() => {
              console.log('[EZ BOT][TempChart] 확대 버튼 클릭됨')
              const payload = { type:"OPEN_MODAL", title, data, tableType:"temp_chart" }
              console.log('[EZ BOT][TempChart] 전송할 데이터:', payload)

              try {
                // ✅ 1순위: postMessage를 완전히 우회하는 직접 함수 호출 (진단용, 같은 출처 전용)
                if (window.top && typeof window.top.__ezBotHandleModal === 'function') {
                  console.log('[EZ BOT][TempChart] __ezBotHandleModal 직접 호출 시도')
                  window.top.__ezBotHandleModal(payload)
                  console.log('[EZ BOT][TempChart] __ezBotHandleModal 직접 호출 완료')
                } else {
                  console.log('[EZ BOT][TempChart] __ezBotHandleModal 없음 → postMessage로 폴백')
                  window.top.postMessage(payload, "*")
                }
              } catch (err) {
                console.error('[EZ BOT][TempChart] 직접 호출 실패, postMessage로 폴백:', err)
                window.top.postMessage(payload, "*")
              }
            }}>
            ⛶ 확대
          </button>
        )}
      </div>
      <HighchartsReact highcharts={Highcharts} options={options} />
    </div>
  )
}

// =============================================
// ✅ 진행중인 로트 정보 카드
// =============================================
function LotInfoCard({ data, title = "진행중인 로트" }) {
  if (!data) return null
  return (
    <div style={{ marginTop:"8px", padding:"10px 14px", background:"#EBF4FF", borderRadius:"8px" }}>
      <div style={{ fontSize:"12pt", fontWeight:600, color:"#2b6cb0" }}>📦 {title}</div>
      <div style={{ fontSize:"11pt", marginTop:"4px", color:"#2d3748" }}>
        LOT: {data.lot_no || "-"}
        {data.work_strt && <> · 시작: {String(data.work_strt).substring(0,16)}</>}
        {data.in_progress != null && (
          <span style={{
            marginLeft:"8px", fontSize:"10pt", padding:"1px 8px", borderRadius:"10px",
            background: data.in_progress ? "#38a169" : "#a0aec0", color:"#fff"
          }}>
            {data.in_progress ? "진행중" : "완료"}
          </span>
        )}
      </div>
    </div>
  )
}

// =============================================
// ✅ 반복 알람 → 매뉴얼 원인/조치 안내
// =============================================
function ManualNote({ data, title = "매뉴얼 안내" }) {
  if (!data) return null
  return (
    <div style={{ marginTop:"8px", padding:"10px 14px", background:"#FFFBEA", borderRadius:"8px", border:"1px solid #f6e05e" }}>
      <div style={{ fontSize:"12pt", fontWeight:600, color:"#975a16" }}>📘 {title}</div>
      <div className="bot-markdown" style={{ fontSize:"11pt", marginTop:"4px", color:"#2d3748" }}>
        <ReactMarkdown rehypePlugins={[rehypeRaw]}>{data}</ReactMarkdown>
      </div>
    </div>
  )
}

// =============================================
// ✅ 반복 알람 요약 — 알람내용/발생건수를 리스트로 보여주고,
//    확대(expanded) 모드에서만 행을 클릭하면 그 아래로 매뉴얼 안내가 펼쳐짐(접기 가능)
//    (평소 채팅창에서는 가독성을 위해 리스트만 간단히 보여줌)
// =============================================
function RepeatedAlarmList({ data, title = "반복 알람 안내", expanded = false }) {
  const [openIdx, setOpenIdx] = useState(null)
  if (!data?.length) return null

  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", marginBottom:"6px" }}>
        <span style={{ fontSize:"12pt", fontWeight:600, color:"#D69E2E" }}>🔁 {title}</span>
        {!expanded && (
          <button style={styles.expandBtn}
            onClick={() => window.top.postMessage({ type:"OPEN_MODAL", title, data, tableType:"repeated_alarm" }, "*")}>
            ⛶ 확대
          </button>
        )}
      </div>
      <table style={{ width:"100%", borderCollapse:"collapse", fontSize:"11pt" }}>
        <thead>
          <tr>
            <th style={{ border:"1px solid #e2e8f0", background:"#f7fafc", padding:"6px 8px", textAlign:"left" }}>알람 내용</th>
            <th style={{ border:"1px solid #e2e8f0", background:"#f7fafc", padding:"6px 8px", width:"80px", textAlign:"center" }}>발생 건수</th>
          </tr>
        </thead>
        <tbody>
          {data.map((item, i) => (
            <Fragment key={i}>
              <tr
                style={{ cursor: (expanded && item.manual) ? "pointer" : "default" }}
                onClick={() => { if (expanded && item.manual) setOpenIdx(openIdx===i ? null : i) }}>
                <td style={{ border:"1px solid #e2e8f0", padding:"6px 8px" }}>
                  {item.alarm_nm}
                  {expanded && item.manual && (
                    <span style={{ marginLeft:"8px", color:"#4A90E2", fontSize:"9pt" }}>
                      {openIdx===i ? "▲ 접기" : "▼ 매뉴얼 보기"}
                    </span>
                  )}
                  {expanded && !item.manual && (
                    <span style={{ marginLeft:"8px", color:"#a0aec0", fontSize:"9pt" }}>매뉴얼 없음</span>
                  )}
                </td>
                <td style={{ border:"1px solid #e2e8f0", padding:"6px 8px", textAlign:"center" }}>{item.count}건</td>
              </tr>
              {expanded && openIdx===i && item.manual && (
                <tr>
                  <td colSpan={2} style={{ padding:"12px 14px", background:"#FAFBFC", border:"1px solid #e2e8f0" }}>
                    <div className="bot-markdown" style={{ fontSize:"11pt", color:"#2d3748" }}>
                      <ReactMarkdown rehypePlugins={[rehypeRaw]}>{item.manual}</ReactMarkdown>
                    </div>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// =============================================
// FAQ 다중 답변 표
// =============================================
function FAQTable({ rows, expanded = false }) {
  const tableRef = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !rows?.length) return
    new Tabulator(tableRef.current, {
      data:rows, layout:"fitColumns", height: expanded ? "60vh" : "200px",
      pagination:"local", paginationSize: expanded ? 15 : 5,
      locale:true,
      langs: { "default": { "pagination": { "first":"처음","prev":"이전","next":"다음","last":"마지막" } } },
      columns: [
        { title:"답변", field:"answer", widthGrow:2,
          formatter:(cell) => { const v=cell.getValue(); return v?.length>60 ? v.substring(0,60)+"..." : v } },
        { title:"일치율", field:"score", width:70, hozAlign:"center",
          formatter:(cell) => `<span style="color:#4A90E2;font-weight:bold">${(cell.getValue()*100).toFixed(0)}%</span>` }
      ],
      rowFormatter:(row) => { row.getElement().style.fontSize="12pt" }
    })
  }, [rows, expanded])
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", marginBottom:"6px" }}>
        <span style={{ fontSize:"11pt", color:"#666" }}>총 {rows.length}건</span>
        {!expanded && (
          <button style={styles.expandBtn}
            onClick={() => window.top.postMessage({ type:"OPEN_FAQ_TABLE_MODAL", rows }, "*")}>
            ⛶ 확대
          </button>
        )}
      </div>
      <div ref={tableRef} />
    </div>
  )
}

// =============================================
// ✅ 라벨 테이블이 없는 마스터 정보 공통 카드
//    (설비/패턴/제품/거래처 등 — 컬럼명 그대로 값이 있는 것만 표시)
// =============================================
function MasterInfoCard({ data, title = "기준정보" }) {
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"8px", padding:"10px 14px", background:"#F7FAFC", borderRadius:"8px", border:"1px solid #E2E8F0" }}>
      <div style={{ fontSize:"12pt", fontWeight:600, color:"#4A5568" }}>🗂️ {title}</div>
      <div style={{ display:"grid", gridTemplateColumns:"repeat(auto-fill, minmax(150px, 1fr))", gap:"4px 12px", marginTop:"6px" }}>
        {data.map((item, i) => (
          <div key={i} style={{ fontSize:"10.5pt", color:"#2d3748" }}>
            <span style={{ color:"#a0aec0" }}>{item.name}</span>: {String(item.value)}
          </div>
        ))}
      </div>
    </div>
  )
}

// =============================================
// 출고 이력 테이블
// =============================================
function OutTable({ data, title = "출고 이력", expanded = false }) {
  const tableRef = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !data?.length) return
    new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "60vh" : "200px",
      pagination:"local", paginationSize: expanded ? 15 : 5,
      locale:true,
      langs: { "default": { "pagination": { "first":"처음","prev":"이전","next":"다음","last":"마지막" } } },
      columns: [
        { title:"출고일자", field:"out_date", width:120 },
        { title:"출고수량", field:"out_amnt", width:100, hozAlign:"center" },
        { title:"입고코드", field:"in_code",  widthGrow:1 },
        { title:"작업코드", field:"work_code", widthGrow:1 }
      ],
      rowFormatter:(row) => { row.getElement().style.fontSize="12pt" }
    })
  }, [data, expanded])
  return (
    <div style={{ marginTop:"8px" }}>
      <span style={{ fontSize:"12pt", fontWeight:600, color:"#4A90E2" }}>📤 {title}</span>
      <div ref={tableRef} style={{ marginTop:"6px" }} />
    </div>
  )
}

// =============================================
// ✅ 최근 로트 목록 (행 클릭 → 상세정보 조회)
// =============================================
const LOT_STATUS_COLORS = { "진행중": "#4A90E2", "완료": "#38a169" }

// =============================================
// ✅ 대시보드 — 최근 N일 상위 알람 리스트 (클릭 시 상세조회)
// =============================================
function TopAlarmsList({ data, title = "많이 발생한 알람", onSelectAlarm }) {
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"8px" }}>
      <span style={{ fontSize:"12pt", fontWeight:600, color:"#e53e3e" }}>🚨 {title}</span>
      <table style={{ width:"100%", borderCollapse:"collapse", fontSize:"11pt", marginTop:"6px" }}>
        <thead>
          <tr>
            <th style={{ border:"1px solid #e2e8f0", background:"#f7fafc", padding:"6px 8px", textAlign:"left" }}>알람 내용</th>
            <th style={{ border:"1px solid #e2e8f0", background:"#f7fafc", padding:"6px 8px", width:"80px", textAlign:"center" }}>발생 건수</th>
          </tr>
        </thead>
        <tbody>
          {data.map((item, i) => (
            <tr key={i} style={{ cursor:"pointer" }} onClick={() => onSelectAlarm?.(item.alarm_nm)}>
              <td style={{ border:"1px solid #e2e8f0", padding:"6px 8px", color:"#4A90E2" }}>{item.alarm_nm}</td>
              <td style={{ border:"1px solid #e2e8f0", padding:"6px 8px", textAlign:"center" }}>{item.count}건</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// =============================================
// ✅ 부품매뉴얼 모드 검색 결과 — 클릭하면 요약 없이 원본 파일을 그대로 모달로 열어줌
// =============================================
function ManualFileList({ data, title = "관련 부품매뉴얼", pagesByFile, onSelectFile }) {
  if (!data?.length) return null
  // ✅ file_id별 페이지 맵 — 파일마다 자기한테 해당하는 페이지를 따로 보여주기 위함
  const pageMap = {}
  ;(pagesByFile || []).forEach(f => { pageMap[f.file_id] = f.pages?.[0] })

  return (
    <div style={{ marginTop:"8px" }}>
      <span style={{ fontSize:"12pt", fontWeight:600, color:"#C53030" }}>🔧 {title}</span>
      <div style={{ display:"flex", flexDirection:"column", gap:"6px", marginTop:"6px" }}>
        {data.map(file => {
          const myPage = pageMap[file.id]
          return (
            <div key={file.id} onClick={() => onSelectFile?.(file, myPage)}
              style={{ padding:"10px 12px", border:"1px solid #e2e8f0", borderRadius:"8px",
                       cursor:"pointer", display:"flex", justifyContent:"space-between", alignItems:"center" }}>
              <div>
                <div style={{ fontWeight:600, color:"#4A90E2" }}>📄 {file.filename}</div>
                <div style={{ fontSize:"11px", color:"#999" }}>
                  {file.category ? `분류: ${file.category}` : ""}{file.product_name ? ` · ${file.product_name}` : ""}
                </div>
              </div>
              <span style={{ fontSize:"11px", color:"#aaa" }}>
                열람 ›
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// =============================================
// ✅ 부품매뉴얼 요약 답변의 "참고하면 좋은 페이지" — 숫자 하나하나가 버튼,
//    누르면 그 파일의 그 페이지로 바로 모달 열람됨
// =============================================
function ManualPageRefs({ data, onSelectFile }) {
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"8px" }}>
      <span style={{ fontSize:"11pt", fontWeight:600, color:"#4a5568" }}>📖 참고하면 좋은 페이지</span>
      <div style={{ display:"flex", flexDirection:"column", gap:"6px", marginTop:"6px" }}>
        {data.map(f => (
          <div key={f.file_id} style={{ fontSize:"11pt" }}>
            <span style={{ color:"#666" }}>{f.filename}: </span>
            {f.pages.map(page => (
              <button key={page}
                onClick={() => onSelectFile?.({ id:f.file_id, filename:f.filename }, page)}
                style={{ display:"inline-block", margin:"2px 3px", padding:"2px 10px",
                         borderRadius:"12px", border:"1px solid #BEE3F8", background:"#EBF8FF",
                         color:"#2B6CB0", fontSize:"11pt", fontWeight:600, cursor:"pointer" }}>
                {page}쪽
              </button>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

// =============================================
// ✅ 부품매뉴얼 모드 — 분류 선택 칩 (타이핑 없이 정확히 검색)
// =============================================
function ManualCategoryList({ data, title = "분류 선택", onSelectCategory }) {
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", gap:"6px", flexWrap:"wrap" }}>
        {data.map(cat => (
          <button key={cat} onClick={() => onSelectCategory?.(cat)}
            style={{ padding:"6px 14px", borderRadius:"16px", border:"1px solid #FEB2B2",
                     background:"#FFF5F5", color:"#C53030", fontSize:"12px", cursor:"pointer" }}>
            {cat}
          </button>
        ))}
      </div>
    </div>
  )
}

function LotSelectTable({ data, title = "최근 작업 이력", onSelectLot }) {
  const tableRef = useRef(null)
  const wrapRef  = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !data?.length) return
    const table = new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height:"260px",
      pagination:"local", paginationSize:10,
      locale:true,
      langs: { "default": { "pagination": { "first":"처음","prev":"이전","next":"다음","last":"마지막" } } },
      columns: [
        { title:"LOT", field:"lot_no", widthGrow:3 },
        { title:"제품", field:"prod_code", widthGrow:2 },
        { title:"시작", field:"work_strt", widthGrow:2,
          // ✅ 날짜/시간을 두 줄로 표시 (위: 날짜, 아래: 시간) - 폭이 좁아도 안 잘림
          formatter:(cell) => {
            const raw = String(cell.getValue()||"").replace("T", " ")
            const [date, time] = raw.split(" ")
            return `<div style="line-height:1.35">
                      <div>${date||""}</div>
                      <div style="color:#718096;font-size:10pt">${time ? time.substring(0,5) : ""}</div>
                    </div>`
          } },
        { title:"🚨알람", field:"alarm_count", width:70, hozAlign:"center",
          formatter:(cell) => {
            const n = cell.getValue() || 0
            return n > 0
              ? `<span style="color:#e53e3e;font-weight:600">${n}건</span>`
              : `<span style="color:#cbd5e0">-</span>`
          } }
      ],
      rowFormatter:(row) => {
        const el = row.getElement()
        el.style.fontSize = "12pt"
        el.style.cursor = "pointer"
        const color = LOT_STATUS_COLORS[row.getData().status] || "#a0aec0"
        el.style.borderLeft = `4px solid ${color}`
      }
    })
    table.on("rowClick", (e, row) => {
      const lot = row.getData()
      onSelectLot?.(lot.lot_no)
    })
  }, [data])
  return (
    <div style={{ marginTop:"8px" }} ref={wrapRef}>
      {/* 이 테이블 안에서만 셀 텍스트를 줄바꿈(말줄임표 방지) */}
      <style>{`
        .ez-lot-select-table .tabulator-cell {
          white-space: normal !important;
          word-break: break-all;
          line-height: 1.3;
        }
      `}</style>
      <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", flexWrap:"wrap", gap:"6px" }}>
        <span style={{ fontSize:"12pt", fontWeight:600, color:"#4A90E2" }}>📋 {title}</span>
        {/* ✅ 상태 범례 — 컬럼 대신 여기서 한 번에 표시, 리스트는 행 왼쪽 색상 바로 구분 */}
        <div style={{ display:"flex", gap:"10px", fontSize:"10pt", color:"#4a5568" }}>
          {Object.entries(LOT_STATUS_COLORS).map(([label, color]) => (
            <span key={label} style={{ display:"flex", alignItems:"center", gap:"4px" }}>
              <span style={{ width:"8px", height:"8px", borderRadius:"50%", background:color, display:"inline-block" }} />
              {label}
            </span>
          ))}
        </div>
      </div>
      <div className="ez-lot-select-table" ref={tableRef} style={{ marginTop:"6px" }} />
    </div>
  )
}

// =============================================
// 컴포넌트 렌더러
// =============================================
function ComponentRenderer({ components, onSelectLot, onSelectAlarm, onSelectFile, onSelectCategory }) {
  if (!components?.length) return null
  return (
    <div style={{ display:"flex", flexDirection:"column", gap:"10px", marginTop:"8px" }}>
      {components.map((comp, i) => {
        if (comp.type==="alarm_table")      return <AlarmTable     key={i} data={comp.data} title={comp.title} />
        if (comp.type==="temp_chart")       return <TempChart      key={i} data={comp.data} title={comp.title} />
        if (comp.type==="work_table")       return <WorkTable      key={i} data={comp.data} title={comp.title} />
        if (comp.type==="lot_info")         return <LotInfoCard    key={i} data={comp.data} title={comp.title} />
        if (comp.type==="manual_note")      return <ManualNote     key={i} data={comp.data} title={comp.title} />
        if (comp.type==="repeated_alarm_summary") return <RepeatedAlarmList key={i} data={comp.data} title={comp.title} />
        if (comp.type==="lot_select_table") return <LotSelectTable key={i} data={comp.data} title={comp.title} onSelectLot={onSelectLot} />
        if (comp.type==="top_alarms_list")  return <TopAlarmsList  key={i} data={comp.data} title={comp.title} onSelectAlarm={onSelectAlarm} />
        if (comp.type==="manual_file_list") return <ManualFileList key={i} data={comp.data} title={comp.title} pagesByFile={comp.pagesByFile} onSelectFile={onSelectFile} />
        if (comp.type==="manual_page_refs") return <ManualPageRefs key={i} data={comp.data} onSelectFile={onSelectFile} />
        if (comp.type==="manual_category_list") return <ManualCategoryList key={i} data={comp.data} title={comp.title} onSelectCategory={onSelectCategory} />
        if (comp.type==="master_info")      return <MasterInfoCard key={i} data={comp.data} title={comp.title} />
        if (comp.type==="out_table")        return <OutTable       key={i} data={comp.data} title={comp.title} />
        return null
      })}
    </div>
  )
}

// =============================================
// 연관 질문 버튼
// =============================================
function SuggestionButtons({ suggestions, onSelect }) {
  if (!suggestions?.length) return null
  return (
    <div style={{ marginTop:"10px", display:"flex", flexDirection:"column", gap:"5px" }}>
      <span style={{ fontSize:"11pt", color:"#a0aec0" }}>🔍 혹시 이것도 궁금하신가요?</span>
      <div style={{ display:"flex", flexWrap:"wrap", gap:"6px" }}>
        {suggestions.map((s, i) => (
          <button key={i} style={styles.suggestionBtn} onClick={() => onSelect(s)}>
            {s}
          </button>
        ))}
      </div>
    </div>
  )
}

// =============================================
// 설비 선택 팝업
// =============================================
function FacilitySelectPopup({ facilities, currentFacCode, onSelect, forceSelect=false }) {
  const [selectedCode, setSelectedCode] = useState(currentFacCode||null)
  const [remember, setRemember] = useState(false)
  const handleConfirm = () => {
    if (!selectedCode) { alert("설비를 선택해주세요."); return }
    onSelect(selectedCode, remember)
  }
  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxWidth:"400px" }}>
        <div style={modalStyles.header}><span>⚙️ 설비 선택</span></div>
        <div style={{ padding:"20px" }}>
          {forceSelect && <p style={{ color:"#f44336", fontSize:"13px", marginBottom:"12px" }}>설비를 선택해야 챗봇을 이용할 수 있습니다.</p>}
          <div style={{ display:"flex", flexDirection:"column", gap:"8px" }}>
            {facilities.map(f => (
              <div key={f.fac_code} onClick={() => setSelectedCode(f.fac_code)}
                style={{ padding:"10px 14px",
                  border:`2px solid ${selectedCode===f.fac_code ? "#4A90E2":"#ddd"}`,
                  borderRadius:"8px", cursor:"pointer",
                  background: selectedCode===f.fac_code ? "#EBF4FF":"#fff",
                  display:"flex", justifyContent:"space-between", alignItems:"center" }}>
                <span style={{ fontWeight: selectedCode===f.fac_code ? "bold":"normal" }}>{f.fac_name}</span>
                <span style={{ fontSize:"12px", color:"#999" }}>{f.fac_type} {f.fac_no}</span>
              </div>
            ))}
          </div>
          <div style={{ marginTop:"16px", display:"flex", alignItems:"center", gap:"8px" }}>
            <input type="checkbox" id="remember" checked={remember} onChange={e => setRemember(e.target.checked)} />
            <label htmlFor="remember" style={{ fontSize:"13px", cursor:"pointer" }}>이 설비 기억하기</label>
          </div>
        </div>
        <div style={{ ...modalStyles.footer, justifyContent:"space-between" }}>
          {!forceSelect && (
            <button style={{ ...modalStyles.closeBtn, background:"#999" }}
              onClick={() => onSelect(null, false, true)}>취소</button>
          )}
          <button style={{ ...modalStyles.closeBtn, background:"#4A90E2" }}
            onClick={handleConfirm}>확인</button>
        </div>
      </div>
    </div>
  )
}

const modalStyles = {
  overlay: { position:"fixed", top:0, left:0, width:"100vw", height:"100vh",
             background:"rgba(0,0,0,0.5)", display:"flex", alignItems:"center",
             justifyContent:"center", zIndex:99999 },
  container: { background:"#fff", borderRadius:"12px", width:"90vw", maxWidth:"900px",
               height:"80vh", display:"flex", flexDirection:"column", overflow:"hidden" },
  header: { padding:"16px 20px", borderBottom:"1px solid #ddd", background:"#4A90E2",
            color:"white", fontWeight:"bold", fontSize:"16px" },
  footer: { padding:"12px 20px", borderTop:"1px solid #ddd", display:"flex", justifyContent:"flex-end" },
  closeBtn: { padding:"8px 20px", background:"#f44336", color:"white",
              border:"none", borderRadius:"6px", cursor:"pointer", fontSize:"14px" }
}

// =============================================
// ✅ 설비 리스트 선택 — 잘리는 네이티브 <select> 대신 스크롤 가능한 목록으로
//    (기존 설비선택 팝업과 동일한 방식, 새 대화방/설정 화면에서 재사용)
// =============================================
function FacilityListPicker({ facilities, selectedCode, onChange }) {
  return (
    <div style={{ display:"flex", flexDirection:"column", gap:"8px", maxHeight:"260px", overflowY:"auto" }}>
      {facilities.map(f => (
        <div key={f.fac_code} onClick={() => onChange(f.fac_code)}
          style={{ padding:"10px 14px",
            border:`2px solid ${selectedCode===f.fac_code ? "#4A90E2":"#ddd"}`,
            borderRadius:"8px", cursor:"pointer",
            background: selectedCode===f.fac_code ? "#EBF4FF":"#fff",
            display:"flex", justifyContent:"space-between", alignItems:"center" }}>
          <span style={{ fontWeight: selectedCode===f.fac_code ? "bold":"normal" }}>{f.fac_name}</span>
          <span style={{ fontSize:"12px", color:"#999" }}>{f.fac_type} {f.fac_no}</span>
        </div>
      ))}
    </div>
  )
}

// =============================================
// ✅ 새 대화방 만들기 — 같은 설비라도 이름만 다르면 여러 개 생성 가능
// =============================================
function NewRoomModal({ facilities, roomCount, currentFacCode, onCreate, onCancel }) {
  // ✅ 기본값을 "현재 진행중인 채팅방의 설비"로 미리 선택해둠 (매번 새로 고를 필요 없게)
  const [facCode, setFacCode] = useState(currentFacCode || null)
  // ✅ 기본 이름을 "채팅방 - N"으로 미리 채워둠(수정 가능) — 굳이 안 고치고 그대로 만들기 눌러도 됨
  const [roomName, setRoomName] = useState(`채팅방 - ${(roomCount||0) + 1}`)

  const handleCreate = () => {
    if (!facCode) { alert("설비를 선택해주세요."); return }
    // 이름을 지워서 비워냈으면 undefined로 넘겨서 서버가 알아서 "채팅방 - N"으로 채번하게 둠
    onCreate(facCode, roomName.trim() || undefined)
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxWidth:"420px" }}>
        <div style={modalStyles.header}><span>➕ 새 대화방 만들기</span></div>
        <div style={{ padding:"20px" }}>
          <div style={{ marginBottom:"14px" }}>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>대화방 이름</label>
            <input
              type="text" value={roomName} onChange={e => setRoomName(e.target.value)}
              placeholder="예: 침탄로 1호 - 오전 점검"
              style={{ width:"100%", padding:"8px 10px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"14px" }}
            />
          </div>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>설비 선택</label>
          <FacilityListPicker facilities={facilities} selectedCode={facCode} onChange={setFacCode} />
        </div>
        <div style={{ ...modalStyles.footer, justifyContent:"space-between" }}>
          <button style={{ ...modalStyles.closeBtn, background:"#999" }} onClick={onCancel}>취소</button>
          <button style={{ ...modalStyles.closeBtn, background:"#4A90E2" }} onClick={handleCreate}>만들기</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 대화이력 보기 — 대화방 목록, 클릭하면 전환, 체크박스로 다중 삭제
// =============================================
function RoomListModal({ rooms, currentRoomId, onSwitchRoom, onDeleteRooms, onClose }) {
  const [checked, setChecked] = useState([])

  const toggleCheck = (roomId) => {
    setChecked(prev => prev.includes(roomId) ? prev.filter(id => id!==roomId) : [...prev, roomId])
  }

  const handleDelete = () => {
    if (!checked.length) return
    if (!confirm(`선택한 대화방 ${checked.length}개를 삭제하시겠습니까?`)) return
    onDeleteRooms(checked)
    setChecked([])
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxHeight:"80vh", maxWidth:"460px" }}>
        <div style={modalStyles.header}><span>📜 대화이력 보기</span></div>
        <div style={{ padding:"16px 20px", overflowY:"auto" }}>
          {!rooms.length && <div style={{ color:"#999", fontSize:"13px", textAlign:"center", padding:"20px 0" }}>아직 만든 대화방이 없습니다.</div>}
          <div style={{ display:"flex", flexDirection:"column", gap:"6px" }}>
            {rooms.map(r => (
              <div key={r.room_id}
                style={{ display:"flex", alignItems:"center", gap:"8px",
                         padding:"10px 12px", borderRadius:"8px",
                         border:`2px solid ${currentRoomId===r.room_id ? "#4A90E2":"#eee"}`,
                         background: currentRoomId===r.room_id ? "#EBF4FF":"#fff" }}>
                <input type="checkbox" checked={checked.includes(r.room_id)}
                       onChange={() => toggleCheck(r.room_id)} />
                <div style={{ flex:1, cursor:"pointer" }} onClick={() => onSwitchRoom(r)}>
                  <div style={{ fontWeight:600, fontSize:"13.5px" }}>{r.room_name}</div>
                  <div style={{ fontSize:"11px", color:"#999" }}>
                    {r.fac_name || r.fac_code} · {String(r.updated_at||"").substring(0,16)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
        <div style={{ ...modalStyles.footer, justifyContent:"space-between" }}>
          <button style={{ ...modalStyles.closeBtn, background:"#e53e3e" }}
                  disabled={!checked.length} onClick={handleDelete}>
            선택 삭제 ({checked.length})
          </button>
          <button style={{ ...modalStyles.closeBtn, background:"#999" }} onClick={onClose}>닫기</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 설정 — 설비 선택 / 우측하단 아이콘 변경 / 테마색 변경 / 글씨크기 변경
// =============================================
const ICON_PRESETS = [
  { key:"default", emoji:"💬", label:"기본" },
  { key:"robot",    emoji:"🤖", label:"로봇" },
  { key:"factory",  emoji:"🏭", label:"공장" },
  { key:"bell",     emoji:"🔔", label:"알림" },
  { key:"gear",     emoji:"⚙️", label:"설정" },
]
const THEME_PRESETS = ["#4A90E2", "#38A169", "#E53E3E", "#D69E2E", "#805AD5", "#2D3748"]
const FONT_SIZES = [
  { key:"small",  label:"작게" },
  { key:"medium", label:"보통" },
  { key:"large",  label:"크게" },
]
// ✅ 메시지 영역에 실제로 적용할 폰트 크기 (px) — FONT_SIZES 키와 짝을 맞춤
const FONT_SCALE = { small: "10pt", medium: "12pt", large: "14pt" }

function SettingsModal({ facilities, currentFacCode, settings, onSaveFacility, onSaveSettings, onClose }) {
  // ✅ 선택은 전부 로컬 상태에만 반영 — "적용" 눌러야 실제로 서버에 저장됨
  const [facCode, setFacCode]       = useState(currentFacCode)
  const [iconKey, setIconKey]       = useState(settings.icon_key)
  const [themeColor, setThemeColor] = useState(settings.theme_color)
  const [fontSize, setFontSize]     = useState(settings.font_size)

  const handleApply = () => {
    if (facCode !== currentFacCode) onSaveFacility(facCode)
    onSaveSettings({ icon_key:iconKey, theme_color:themeColor, font_size:fontSize })
    onClose()
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxHeight:"85vh", maxWidth:"440px" }}>
        <div style={modalStyles.header}><span>⚙️ 설정</span></div>
        <div style={{ padding:"16px 20px", overflowY:"auto", display:"flex", flexDirection:"column", gap:"20px" }}>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>설비 선택</label>
            <FacilityListPicker facilities={facilities} selectedCode={facCode} onChange={setFacCode} />
          </div>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>우측 하단 아이콘</label>
            <div style={{ display:"flex", gap:"8px", flexWrap:"wrap" }}>
              {ICON_PRESETS.map(p => (
                <button key={p.key} onClick={() => setIconKey(p.key)}
                  style={{ width:"52px", height:"52px", fontSize:"22px", borderRadius:"10px",
                           border:`2px solid ${iconKey===p.key ? "#4A90E2":"#ddd"}`,
                           background: iconKey===p.key ? "#EBF4FF":"#fff", cursor:"pointer" }}
                  title={p.label}>
                  {p.emoji}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>테마 색상</label>
            <div style={{ display:"flex", gap:"8px", flexWrap:"wrap" }}>
              {THEME_PRESETS.map(color => (
                <button key={color} onClick={() => setThemeColor(color)}
                  style={{ width:"36px", height:"36px", borderRadius:"50%", background:color, cursor:"pointer",
                           border: themeColor===color ? "3px solid #2D3748" : "3px solid transparent" }} />
              ))}
            </div>
          </div>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>글씨 크기</label>
            <div style={{ display:"flex", gap:"8px" }}>
              {FONT_SIZES.map(f => (
                <button key={f.key} onClick={() => setFontSize(f.key)}
                  style={{ padding:"8px 16px", borderRadius:"8px", cursor:"pointer",
                           border:`2px solid ${fontSize===f.key ? "#4A90E2":"#ddd"}`,
                           background: fontSize===f.key ? "#EBF4FF":"#fff",
                           fontWeight: fontSize===f.key ? "bold":"normal" }}>
                  {f.label}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div style={{ ...modalStyles.footer, justifyContent:"space-between" }}>
          <button style={{ ...modalStyles.closeBtn, background:"#999" }} onClick={onClose}>닫기</button>
          <button style={{ ...modalStyles.closeBtn, background:"#4A90E2" }} onClick={handleApply}>적용</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 리포트/인쇄 전용 표 — Tabulator(페이지네이션·고정높이+스크롤) 대신
//    순수 HTML <table>로 전체 행을 다 그린다.
//    (Tabulator는 확대모드도 15건 페이지네이션 + 60vh 스크롤이라,
//     PDF 캡처/인쇄 시 화면에 안 보이는 나머지 행이 통째로 잘려나감)
// =============================================
function PrintTable({ title, icon = "📋", color = "#4A90E2", columns, data }) {
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ fontSize:"12pt", fontWeight:600, color, marginBottom:"6px" }}>
        {icon} {title} <span style={{ fontSize:"9pt", color:"#999", fontWeight:400 }}>({data.length}건)</span>
      </div>
      <table style={{ width:"100%", borderCollapse:"collapse", fontSize:"10pt" }}>
        <thead>
          <tr>
            {columns.map(c => (
              <th key={c.field} style={{ border:"1px solid #e2e8f0", background:"#f7fafc",
                                          padding:"6px 8px", textAlign: c.align || "left" }}>
                {c.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((row, i) => (
            <tr key={i} style={{ breakInside:"avoid" }}>
              {columns.map(c => (
                <td key={c.field} style={{ border:"1px solid #e2e8f0", padding:"6px 8px",
                                            textAlign: c.align || "left" }}>
                  {c.formatter ? c.formatter(row[c.field], row) : String(row[c.field] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// =============================================
// ✅ 리포트 통합 뷰 — 로트의 모든 컴포넌트(로트정보/설비/패턴/제품/거래처/
//    처리조건/온도/알람/출고)를 한 문서로 이어붙여서 보여주고,
//    저장(PDF)/출력 버튼을 제공한다.
// =============================================
function ReportView({ title, components }) {
  const paperRef = useRef(null)
  const [saving, setSaving] = useState(false)

  const handlePrint = () => window.print()

  const handleSavePdf = async () => {
    if (!paperRef.current || saving) return
    setSaving(true)
    try {
      const [{ default: html2canvas }, { jsPDF }] = await Promise.all([
        import("html2canvas"),
        import("jspdf")
      ])
      const canvas = await html2canvas(paperRef.current, { scale: 2, backgroundColor: "#ffffff" })
      const imgData = canvas.toDataURL("image/png")
      const pdf = new jsPDF({ orientation: "p", unit: "pt", format: "a4" })
      const pageWidth  = pdf.internal.pageSize.getWidth()
      const pageHeight = pdf.internal.pageSize.getHeight()
      const imgWidth   = pageWidth
      const imgHeight  = (canvas.height * imgWidth) / canvas.width

      let heightLeft = imgHeight
      let position   = 0
      pdf.addImage(imgData, "PNG", 0, position, imgWidth, imgHeight)
      heightLeft -= pageHeight
      while (heightLeft > 0) {
        position = heightLeft - imgHeight
        pdf.addPage()
        pdf.addImage(imgData, "PNG", 0, position, imgWidth, imgHeight)
        heightLeft -= pageHeight
      }
      const fname = (title || "리포트").replace(/[\\/:*?"<>|]/g, "_")
      pdf.save(`${fname}_${new Date().toISOString().slice(0,10)}.pdf`)
    } catch (err) {
      console.error("[EZ BOT][ReportView] PDF 저장 실패:", err)
      alert("PDF 저장 중 오류가 발생했습니다.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      <style>{`
        @media print {
          .ez-report-toolbar { display: none !important; }
          body { background: #fff !important; }
        }
      `}</style>
      <div className="ez-report-toolbar" style={reportStyles.toolbar}>
        <button style={reportStyles.actionBtn} onClick={handleSavePdf} disabled={saving}>
          {saving ? "저장 중..." : "💾 저장 (PDF)"}
        </button>
        <button style={reportStyles.actionBtn} onClick={handlePrint}>🖨️ 출력</button>
      </div>

      <div ref={paperRef} style={reportStyles.paper}>
        <div style={reportStyles.reportHeader}>
          <h2 style={{ margin:0, fontSize:"18px" }}>{title || "설비 처리 리포트"}</h2>
          <div style={{ fontSize:"11px", color:"#888", marginTop:"4px" }}>
            생성일시: {new Date().toLocaleString("ko-KR")}
          </div>
        </div>

        {(components || []).map((comp, i) => (
          <div key={i} style={reportStyles.section}>
            {comp.type === "lot_info"    && <LotInfoCard    data={comp.data} title={comp.title} />}
            {comp.type === "master_info" && <MasterInfoCard data={comp.data} title={comp.title} />}
            {comp.type === "work_table"  && <WorkTable      data={comp.data} title={comp.title} expanded />}
            {comp.type === "temp_chart"  && <TempChart      data={comp.data} title={comp.title} expanded />}
            {comp.type === "alarm_table" && <AlarmTable     data={comp.data} title={comp.title} expanded />}
            {comp.type === "out_table"   && <OutTable       data={comp.data} title={comp.title} expanded />}
          </div>
        ))}
      </div>
    </div>
  )
}

const reportStyles = {
  toolbar: { display:"flex", justifyContent:"flex-end", gap:"8px", padding:"10px 16px",
             borderBottom:"1px solid #eee", background:"#FAFBFC" },
  actionBtn: { padding:"6px 14px", borderRadius:"6px", border:"1px solid #cbd5e0",
               background:"#fff", cursor:"pointer", fontSize:"11pt", fontWeight:600, color:"#2d3748" },
  paper:   { padding:"24px 28px", background:"#fff", maxWidth:"800px", margin:"0 auto" },
  reportHeader: { borderBottom:"2px solid #2d3748", paddingBottom:"10px", marginBottom:"16px" },
  section: { marginBottom:"18px", paddingBottom:"14px", borderBottom:"1px dashed #e2e8f0" }
}

// =============================================
// ✅ 확대(모달) 전용 뷰어
// - 로더 스크립트(chatbot-loader.js)가 만드는 두 번째(큰) iframe 안에서 로드됨
// - URL에 ?mode=modal 이 붙어서 로드되면 ChatWidget 대신 이게 렌더링됨
// - 기존 AlarmTable/TempChart/FAQTable 컴포넌트를 그대로 재사용 (코드 중복 없음)
// =============================================
function ModalViewer() {
  const [payload, setPayload] = useState(null)

  useEffect(() => {
    const handler = (e) => {
      if (e.data?.type === "RENDER_MODAL_CONTENT") {
        setPayload(e.data)
      }
    }
    window.addEventListener("message", handler)

    // 부모(로더)에게 "리스너 준비 완료"를 알림 → 그 이후에 실제 데이터를 보내도록 해서
    // "iframe이 아직 안 떴는데 데이터부터 날아오는" 레이스 컨디션을 방지함
    window.top.postMessage({ type: "EZ_BOT_MODAL_READY" }, "*")

    return () => window.removeEventListener("message", handler)
  }, [])

  const close = () => window.top.postMessage({ type: "EZ_BOT_CLOSE_MODAL" }, "*")

  return (
    <div style={modalViewerStyles.wrap}>
      <InjectCSS />
      <div style={modalViewerStyles.header}>
        <span>{payload?.title || "상세보기"}</span>
        <button style={modalViewerStyles.closeBtn} onClick={close}>✕</button>
      </div>
      <div style={modalViewerStyles.body}>
        {!payload && <div style={modalViewerStyles.loading}>불러오는 중...</div>}
        {payload?.tableType === "alarm"      && <AlarmTable data={payload.data} title={payload.title} expanded />}
        {payload?.tableType === "temp_chart" && <TempChart  data={payload.data} title={payload.title} expanded />}
        {payload?.tableType === "work"       && <WorkTable  data={payload.data} title={payload.title} expanded />}
        {payload?.tableType === "faq_table"  && <FAQTable   rows={payload.rows} expanded />}
        {payload?.tableType === "repeated_alarm" && <RepeatedAlarmList data={payload.data} title={payload.title} expanded />}
        {payload?.tableType === "report"     && <ReportView title={payload.title} components={payload.components} />}
        {payload?.tableType === "pdf_viewer" && payload.data && (
          <div style={{ margin:"-20px", height:"calc(100% + 40px)" }}>
            <iframe
              src={payload.data.viewUrl + (payload.data.jumpPage ? `#page=${payload.data.jumpPage}` : "")}
              title={payload.data.filename}
              style={{ width:"100%", height:"100%", border:"none", display:"block" }}
            />
          </div>
        )}
      </div>
    </div>
  )
}

const modalViewerStyles = {
  wrap:   { width:"100%", height:"100vh", display:"flex", flexDirection:"column",
            backgroundColor:"#fff", fontFamily:"sans-serif" },
  header: { padding:"16px 20px", borderBottom:"1px solid #ddd", background:"#4A90E2",
            color:"#fff", fontWeight:"bold", fontSize:"16px",
            display:"flex", justifyContent:"space-between", alignItems:"center" },
  closeBtn: { background:"none", border:"none", color:"#fff", fontSize:"20px", cursor:"pointer" },
  body:   { flex:1, padding:"20px", overflowY:"auto" },
  loading:{ color:"#999", fontSize:"13pt", textAlign:"center", marginTop:"40px" }
}

// =============================================
// ChatWidget 메인 (모드 분기용 얇은 래퍼)
// =============================================
function ChatWidget() {
  // ✅ 확대 모드(?mode=modal)면 채팅 UI 대신 ModalViewer를 렌더링
  const isModalMode = new URLSearchParams(window.location.search).get("mode") === "modal"
  if (isModalMode) return <ModalViewer />
  return <ChatWidgetInner />
}

function ChatWidgetInner() {
  const [messages, setMessages] = useState([
    { role:"bot", text:"안녕하세요! 무엇을 도와드릴까요?", time:new Date() }
  ])
  const [input, setInput]     = useState("")
  const [loading, setLoading] = useState(false)

  const [userId] = useState(() =>
    new URLSearchParams(window.location.search).get("userId") || "guest"
  )
  // ✅ sessionId = 대화방 하나. 방을 바꾸면 이 값도 같이 바뀜(더 이상 고정값 아님)
  const [sessionId, setSessionId] = useState(() => `widget_${userId}`)

  const [facilities, setFacilities]         = useState([])
  const [currentFac, setCurrentFac]         = useState(null)
  const [showFacPopup, setShowFacPopup]     = useState(false)
  const [facForceSelect, setFacForceSelect] = useState(false)

  // ✅ 대화방 관리
  const [rooms, setRooms]                     = useState([])
  const [currentRoomId, setCurrentRoomId]     = useState(null)
  const [showNewRoomPopup, setShowNewRoomPopup] = useState(false)
  const [showRoomListPopup, setShowRoomListPopup] = useState(false)

  // ✅ 사용자 설정 (테마색/글씨크기/아이콘) — 서버에 사용자별로 저장됨
  const [userSettings, setUserSettings] = useState({
    theme_color: "#4A90E2", font_size: "medium", icon_key: "default"
  })
  const [showSettingsPopup, setShowSettingsPopup] = useState(false)

  // ✅ 부품매뉴얼 모드 — 칩 누르면 켜지고, 다시 누르면 꺼짐(토글). 켜져있는 동안은 질문이 이쪽으로 감
  const [partsManualMode, setPartsManualMode] = useState(false)
  // ✅ 카테고리 한 번 선택하면 계속 그 분류로 고정 — 이후 질문에서 분류명 안 넣어도 됨
  const [activeManualCategory, setActiveManualCategory] = useState(null)
  // (viewingFile 로컬 state는 이제 안 씀 — openManualFile이 OPEN_MODAL postMessage로 로더에 위임함)

  // ✅ "대화 가이드" 플로팅 버튼 — 맨 아래 가이드(칩) 메시지가 스크롤로 안 보이면 상단에 떠오름
  const [showGuideBanner, setShowGuideBanner] = useState(false)
  const [showGuidePopup, setShowGuidePopup]   = useState(false)
  const latestGuideRef = useRef(null)

  const messagesEndRef = useRef(null)
  const messageAreaRef = useRef(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior:"smooth" })
  }, [messages])

  // ✅ 가장 최근 "대화 가이드"(칩) 메시지가 스크롤로 화면 밖으로 나가면 상단 플로팅 버튼을 띄움
  useEffect(() => {
    const target = latestGuideRef.current
    const root = messageAreaRef.current
    if (!target || !root) { setShowGuideBanner(false); return }

    const observer = new IntersectionObserver(
      ([entry]) => setShowGuideBanner(!entry.isIntersecting),
      { root, threshold: 0 }
    )
    observer.observe(target)
    return () => observer.disconnect()
  }, [messages])

  useEffect(() => {
    const init = async () => {
      try {
        const facRes = await axios.get(`${API_URL}/api/facility/list`)
        setFacilities(facRes.data)
        const sessionRes = await axios.get(`${API_URL}/api/facility/current/${sessionId}`)
        if (sessionRes.data.fac_code) {
          await ensureInitialRoom(sessionRes.data.fac_code, facRes.data)
        } else {
          setFacForceSelect(true)
          setShowFacPopup(true)
        }
      } catch (e) { console.error("초기화 실패", e) }
    }
    init()
  }, [])

  useEffect(() => {
    const handler = (e) => {
      if (e.data?.type === "CANDIDATE_NONE") selectCandidateNone()
    }
    window.addEventListener("message", handler)
    return () => window.removeEventListener("message", handler)
  }, [])

  // ✅ 사용자 설정(테마색/글씨크기/아이콘) 로드 — 서버에 저장된 값, 사용자별로 동일하게 유지됨
  useEffect(() => {
    axios.get(`${API_URL}/api/settings`, { params:{ user_id:userId } })
      .then(res => setUserSettings(res.data))
      .catch(e => console.error("설정 로드 실패", e))
    // ✅ 대화방 목록은 설비가 정해진 뒤(ensureInitialRoom)에 그 설비 기준으로 다시 불러오므로
    //    여기서 미리 불러올 필요 없음 (중복 호출 제거)
  }, [])

  // ✅ facCode를 주면 그 설비의 대화방만, 안 주면 전체(주로 초기 로드 직후 잠깐 쓰이는 용도)
  const loadRooms = async (facCode) => {
    try {
      const params = { user_id:userId }
      if (facCode) params.fac_code = facCode
      const res = await axios.get(`${API_URL}/api/rooms`, { params })
      setRooms(res.data.rooms || [])
      return res.data.rooms || []
    } catch (e) { console.error("대화방 목록 로드 실패", e); return [] }
  }

  // ✅ 챗봇을 처음 열었을 때 호출 — 이미 대화방이 있으면 가장 최근 걸 그대로 이어서 열고,
  //    하나도 없으면(진짜 맨 처음) "채팅방 - 1"을 자동으로 만들어서 시작한다.
  //    (요청사항: 프롬프트창이 처음 뜨는 것도 대화방으로 취급되게)
  //    ⚠️ 대화방 목록은 항상 "이 설비(facCode)"로 스코프해서 불러옴 — 다른 설비 방이 안 섞이게
  const ensureInitialRoom = async (facCode, facilitiesList) => {
    try {
      const roomList = await loadRooms(facCode)
      if (roomList.length > 0) {
        await switchRoom(roomList[0])  // 최근 활동순 정렬이라 [0]이 가장 최근 방
      } else {
        const res = await axios.post(`${API_URL}/api/rooms`, {
          user_id:userId, fac_code:facCode  // room_name 생략 → 서버가 "채팅방 - 1"로 자동 채번
        })
        setCurrentRoomId(res.data.room_id)
        setSessionId(res.data.session_id)
        const fac = (facilitiesList||[]).find(f => f.fac_code===facCode)
        setCurrentFac({ fac_code:facCode, fac_name:fac?.fac_name })
        setMessages([{ role:"bot", text:"안녕하세요! 무엇을 도와드릴까요?", time:new Date() }])
        loadRooms(facCode)
      }
      pushQuickChips()
    } catch (e) { console.error("초기 대화방 준비 실패", e) }
  }

  // ✅ 새 대화방 생성 — 같은 설비라도 이름만 다르면 얼마든지 새로 만들 수 있음.
  //    이전 대화방들의 이력은 서버에 그대로 남아있고(session_id가 다르니까), 이 방만 새로 시작됨.
  const createRoom = async (facCode, roomName) => {
    try {
      const res = await axios.post(`${API_URL}/api/rooms`, {
        user_id:userId, fac_code:facCode, room_name:roomName
      })
      setShowNewRoomPopup(false)
      setCurrentRoomId(res.data.room_id)
      setSessionId(res.data.session_id)
      const fac = facilities.find(f => f.fac_code===facCode)
      setCurrentFac({ fac_code:facCode, fac_name:fac?.fac_name })
      setMessages([{ role:"bot", text:`'${res.data.room_name}' 대화방입니다. 무엇이든 물어보세요!`, time:new Date() }])
      pushQuickChips()
      loadRooms(facCode)   // ✅ 방금 이 설비로 만들었으니, 이 설비 기준으로 목록 갱신
    } catch (e) { console.error("대화방 생성 실패", e) }
  }

  // ✅ 대화방 전환 — 그 방의 세션/설비로 바꾸고, 저장된 이력을 서버에서 불러옴
  const switchRoom = async (room) => {
    try {
      const res = await axios.get(`${API_URL}/api/rooms/${room.room_id}/history`)
      setCurrentRoomId(room.room_id)
      setSessionId(room.session_id)
      setCurrentFac({ fac_code:room.fac_code, fac_name:room.fac_name })

      // ✅ 이력이 있어도 인사말은 항상 맨 위에 붙임 (방 열 때마다 "안녕하세요"가 안 보이던 문제 수정)
      const msgs = [{ role:"bot", text:"안녕하세요! 무엇을 도와드릴까요?", time:new Date(room.created_at || Date.now()) }]
      ;(res.data.messages || []).forEach(m => {
        msgs.push({ role:"user", text:m.question, time:new Date(m.created_at) })
        msgs.push({ role:"bot",  text:m.answer,   time:new Date(m.created_at), source:m.source })
      })
      if (msgs.length === 1) {
        msgs.push({ role:"bot", text:`'${room.room_name}' 대화방입니다. 무엇이든 물어보세요!`, time:new Date() })
      }
      setMessages(msgs)
      pushQuickChips()
      setShowRoomListPopup(false)
    } catch (e) { console.error("대화방 전환 실패", e) }
  }

  // ✅ 대화이력(📜) 버튼 클릭 시 호출 — 항상 "지금 설비" 기준으로 최신 목록을 다시 불러와서 열어줌
  const openRoomList = () => {
    loadRooms(currentFac?.fac_code)
    setShowRoomListPopup(true)
  }

  const deleteRooms = async (roomIds) => {
    if (!roomIds.length) return
    try {
      await axios.post(`${API_URL}/api/rooms/delete`, { room_ids:roomIds })
      loadRooms(currentFac?.fac_code)
    } catch (e) { console.error("대화방 삭제 실패", e) }
  }

  // ✅ 설정 저장 — 서버 DB에 사용자별로 저장 (다른 PC에서 접속해도 동일하게 적용됨)
  const saveSettings = async (partial) => {
    const merged = { ...userSettings, ...partial }
    setUserSettings(merged)
    try {
      await axios.post(`${API_URL}/api/settings`, { user_id:userId, ...partial })
      // ✅ 아이콘은 위젯 바깥(로더 스크립트)의 우측하단 버튼도 같이 바꿔야 해서 부모창에 알려줌
      if (partial.icon_key) {
        window.top.postMessage({ type:"EZ_BOT_ICON_CHANGED", icon_key:partial.icon_key }, "*")
      }
    } catch (e) { console.error("설정 저장 실패", e) }
  }

  // ✅ 방을 열 때마다(최초/새 방/전환 전부) 보여줄 안내 칩 목록.
  //    지금은 "오늘 데이터" 하나뿐이지만, 나중에 "자주 묻는 질문", "처음 질문하기 좋은 것" 등을
  //    이 배열에 추가만 하면 되도록 구조를 분리해둠 (key만 다르면 QUICK_CHIP 렌더링 쪽에서 처리).
  const QUICK_CHIPS = [
    { key:"today_dashboard", label:"📋 최근 생산된 제품의 정보가 궁금하신가요?" },
    { key:"parts_manual_mode", label:"🔧 설비, 판넬 부품에 대해 궁금하신가요?" },
    // TODO: { key:"frequent_questions", label:"🔥 자주 묻는 질문이 궁금하신가요?" },
    // TODO: { key:"first_time_guide",   label:"👋 처음이시라면 이런 질문은 어때요?" },
  ]

  // ✅ 방을 열 때마다 안내 칩들을 붙여줌 — 실제 조회는 클릭했을 때만 일어남(로드 시점엔 아무것도 조회 안 함)
  const pushQuickChips = () => {
    setMessages(prev => {
      // ✅ init()이 두 번 이상 불리는 등으로 같은 로드에서 중복으로 쌓이지 않게 방지
      if (prev.some(m => m.quickChips)) return prev
      return [...prev, { role:"bot", text:"", time:new Date(), quickChips:QUICK_CHIPS }]
    })
  }

  // ✅ "최근 생산된 제품의 정보가 궁금하신가요?" 클릭 시 호출 — 오늘 데이터만 조회(캐시 기반, 빠름)
  //    오늘 데이터가 하나도 없으면 "오늘 생산된 데이터가 없습니다." 안내만 표시
  const showTodayDashboard = async (facCode) => {
    if (!facCode || loading) return
    setLoading(true)
    try {
      const res = await axios.get(`${API_URL}/api/chat/dashboard`, { params:{ fac_code:facCode } })

      if (!res.data.ready) {
        setMessages(prev => [...prev, {
          role:"bot", text:"아직 데이터를 준비 중입니다. 잠시 후 다시 시도해주세요.", time:new Date()
        }])
        return
      }

      const hasLots   = res.data.recent_lots?.length > 0
      const hasAlarms = res.data.top_alarms?.length > 0

      if (!hasLots && !hasAlarms) {
        setMessages(prev => [...prev, {
          role:"bot", text:"오늘 생산된 데이터가 없습니다.", time:new Date()
        }])
        return
      }

      const components = []
      if (hasLots) {
        components.push({ type:"lot_select_table", title:"오늘 생산된 로트 (선택하면 상세정보를 보여드려요)", data:res.data.recent_lots })
      }
      if (hasAlarms) {
        components.push({ type:"top_alarms_list", title:"오늘 많이 발생한 알람 (선택하면 상세정보를 보여드려요)", data:res.data.top_alarms })
      }

      setMessages(prev => [...prev, {
        role:"bot", text:"", time:new Date(), components, suggestions:[], feedback:null
      }])
    } catch (e) {
      console.error("대시보드 조회 실패", e)
      setMessages(prev => [...prev, {
        role:"bot", text:"조회 중 오류가 발생했습니다.", time:new Date()
      }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ "설비, 판넬 부품에 대해 궁금하신가요?" 클릭 시 호출 — 모드를 켜고 끄는 토글
  //    켜지면: 이후 보내는 메시지가 일반 질문이 아니라 부품매뉴얼 "파일 찾기"로 감 (LLM 요약 없음, 원본만 보여줌)
  const togglePartsManualMode = () => {
    const next = !partsManualMode
    setPartsManualMode(next)
    setActiveManualCategory(null)  // ✅ 모드를 새로 켜거나 끌 때는 고정된 분류를 초기화

    if (next) {
      // ✅ 모드 켜질 때 실제로 등록된 분류 목록을 불러와서 칩으로 보여줌 (타이핑보다 훨씬 정확함)
      axios.get(`${API_URL}/api/files/categories`, { params:{ doc_type:"부품매뉴얼" } })
        .then(res => {
          const cats = res.data.categories || []
          setMessages(m => [...m, {
            role:"bot",
            text: "🔧 부품매뉴얼 모드로 전환했어요. 아래 분류에서 골라주시거나, 부품/설비 이름을 직접 입력해주세요.",
            time:new Date(),
            components: cats.length ? [{ type:"manual_category_list", title:"분류 선택", data:cats }] : []
          }])
        })
        .catch(() => {
          setMessages(m => [...m, {
            role:"bot", text:"🔧 부품매뉴얼 모드로 전환했어요. 찾으시는 부품/설비 이름을 입력해주세요.", time:new Date()
          }])
        })
    } else {
      setMessages(m => [...m, { role:"bot", text:"평소 질문 모드로 돌아왔어요.", time:new Date() }])
    }
  }

  // ✅ 분류 칩 클릭 시 — 타이핑 없이 정확히 일치하는 분류로 바로 검색 (제일 확실한 방법)
  const searchByCategory = async (category) => {
    if (loading) return
    setLoading(true)
    setActiveManualCategory(category)  // ✅ 이후 질문부터는 계속 이 분류로 고정
    setMessages(prev => [...prev, { role:"user", text:`[분류] ${category}`, time:new Date() }])
    try {
      const res = await axios.get(`${API_URL}/api/files/search`, {
        params: { doc_type:"부품매뉴얼", category, fac_code:currentFac?.fac_code }
      })
      const files = res.data.files || []
      if (!files.length) {
        setMessages(prev => [...prev, { role:"bot", text:`'${category}' 분류에 등록된 파일이 없어요.`, time:new Date() }])
        return
      }
      setMessages(prev => [...prev, {
        role:"bot",
        text:`📌 '${category}' 분류로 고정했어요. 이제부터 분류명 없이 질문하셔도 이 분류 안에서 찾아드려요. (다른 분류를 다시 고르시면 바뀌어요)`,
        time:new Date(),
        components: [{ type:"manual_file_list", title:`'${category}' 부품매뉴얼 (${files.length}건)`, data:files }]
      }])
    } catch (e) {
      console.error("분류 검색 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"검색 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ 부품매뉴얼 모드에서 자유 텍스트로 메시지를 보내면 이쪽으로 — LLM 요약 없이, 조건에 맞는 파일 자체를 찾아서 보여줌
  const searchPartsManual = async (query) => {
    if (!query || loading) return
    setLoading(true)
    setMessages(prev => [...prev, { role:"user", text:query, time:new Date() }])
    try {
      // ✅ 분류가 고정돼있으면 그 분류로 파일을 찾고(정확함), 질문 자체는 내용 검색(manual-answer)에만 씀
      //    고정된 분류가 없으면 기존처럼 질문 텍스트로 파일명/분류/제품명을 느슨하게 매칭
      const searchParams = activeManualCategory
        ? { doc_type:"부품매뉴얼", category:activeManualCategory, fac_code:currentFac?.fac_code }
        : { doc_type:"부품매뉴얼", q:query, fac_code:currentFac?.fac_code }

      const res = await axios.get(`${API_URL}/api/files/search`, { params: searchParams })
      const files = res.data.files || []

      if (!files.length) {
        setMessages(prev => [...prev, {
          role:"bot", text:`'${query}' 관련 부품매뉴얼을 찾지 못했어요. 위의 분류에서 선택해보시거나, 다른 이름으로 다시 시도해보시겠어요?`, time:new Date()
        }])
        return
      }

      // ✅ 찾은 파일들 안에서만 내용을 조합해 답변 + 참고 페이지도 같이 만들어봄
      //    (이 파일들 밖의 다른 매뉴얼 내용은 절대 안 섞이게 file_ids로 스코프를 좁혀서 요청)
      let answerBlock = null
      let pagesByFile = []
      try {
        const ansRes = await axios.post(`${API_URL}/api/files/manual-answer`, {
          query, file_ids: files.map(f => f.id)
        })
        if (ansRes.data.answer) {
          pagesByFile = ansRes.data.pages_by_file || []
          answerBlock = ansRes.data.answer  // ✅ 페이지는 텍스트로 안 붙이고, 아래 클릭형 컴포넌트로 따로 보여줌
        } else {
          // ✅ 파일은 찾았지만 요약을 못 만든 경우 — 조용히 넘어가지 않고 명확히 안내
          //    (OCR 실패/미인식 등으로 내용 추출이 부실했을 때 자주 발생)
          answerBlock = "원본 파일에서 관련 답변 내용을 찾기 어려웠어요. 아래 파일을 직접 열람해서 확인해보시겠어요?"
        }
      } catch (e) {
        console.error("부품매뉴얼 요약 실패(파일 목록은 정상 표시)", e)
        answerBlock = "원본 파일에서 관련 답변 내용을 찾기 어려웠어요. 아래 파일을 직접 열람해서 확인해보시겠어요?"
      }

      const components = [{
        type:"manual_file_list",
        title:`'${query}' 관련 부품매뉴얼 (${files.length}건)`,
        data:files,
        pagesByFile  // ✅ 파일별로 자기한테 맞는 페이지를 따로 찾아서 보여주게 전체 맵을 넘김
      }]
      if (pagesByFile.length) {
        components.push({ type:"manual_page_refs", data:pagesByFile })
      }

      setMessages(prev => [...prev, {
        role:"bot",
        text: answerBlock || "",
        time:new Date(),
        components
      }])
    } catch (e) {
      console.error("부품매뉴얼 검색 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"검색 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ 부품매뉴얼 파일 클릭 시 — 요약 없이 원본 파일을 모달로 그대로 열어줌
  // ✅ 부품매뉴얼 파일 클릭 시 — 알람표의 "⛶ 확대"와 동일한 경로(OPEN_MODAL)로 로더에 위임.
  //    로더가 별도의 큰 모달 iframe(ModalViewer)을 띄워주므로, 여기선 채팅창 안 작은 모달을 안 씀
  const openManualFile = (file, jumpPage) => {
    window.top.postMessage({
      type: "OPEN_MODAL",
      title: file.filename,
      tableType: "pdf_viewer",
      data: {
        fileId:   file.id,
        filename: file.filename,
        jumpPage: jumpPage || null,
        viewUrl:  `${API_URL}/api/files/${file.id}/view`
      }
    }, "*")
  }

  const handleFacSelect = async (facCode, remember, cancel=false) => {
    if (cancel) { setShowFacPopup(false); return }
    try {
      await axios.post(`${API_URL}/api/facility/select`, {
        session_id:sessionId, fac_code:facCode, remember
      })
      setShowFacPopup(false)
      setFacForceSelect(false)
      await ensureInitialRoom(facCode, facilities)
    } catch (e) { console.error("설비 선택 실패", e) }
  }

  // ✅ 설정 패널 안에서 설비만 바꿀 때 — 팝업 안 닫고 지금 대화방(세션)의 설비만 조용히 갱신
  const saveFacilityInSettings = async (facCode) => {
    try {
      await axios.post(`${API_URL}/api/facility/select`, {
        session_id:sessionId, fac_code:facCode, remember:true
      })
      const fac = facilities.find(f => f.fac_code===facCode)
      setCurrentFac({ fac_code:facCode, fac_name:fac?.fac_name })
    } catch (e) { console.error("설비 변경 실패", e) }
  }

  const formatTime = (date) =>
    date.toLocaleTimeString("ko-KR", { hour:"2-digit", minute:"2-digit", second:"2-digit" })

  const sendMessage = async (text=null) => {
    const question = text || input
    if (!question.trim()) return
    if (!currentFac) { setFacForceSelect(true); setShowFacPopup(true); return }

    // ✅ 부품매뉴얼 모드면 일반 질문(LLM)이 아니라 파일 찾기로 감
    if (partsManualMode) {
      setInput("")
      await searchPartsManual(question.trim())
      return
    }

    const sendTime = new Date()
    setMessages(prev => [...prev, { role:"user", text:question, time:sendTime }])
    setInput("")
    setLoading(true)

    try {
      const response = await axios.post(`${API_URL}/api/chat`, {
        question, session_id:sessionId
      })
      const receiveTime = new Date()
      const elapsed = ((receiveTime - sendTime) / 1000).toFixed(1)

      if (response.data.error === "FACILITY_NOT_SELECTED") {
        setFacForceSelect(true); setShowFacPopup(true); setLoading(false); return
      }

      if (response.data.type === "faq_table") {
        setMessages(prev => [...prev, {
          role:"bot", type:"faq_table",
          text:response.data.intro,
          rows:response.data.rows,
          question, time:new Date()
        }])
        setLoading(false); return
      }

      setMessages(prev => [...prev, {
        role:"bot",
        text:          response.data.answer,
        source:        response.data.source,
        time:          receiveTime,
        elapsed,
        chat_log_id:   response.data.chat_log_id,
        show_feedback: response.data.show_feedback,
        components:    response.data.components || [],
        suggestions:   response.data.suggestions || [],
        feedback:      null
      }])
    } catch (error) {
      setMessages(prev => [...prev, {
        role:"bot", text:"오류가 발생했습니다. 다시 시도해주세요.", time:new Date()
      }])
    } finally {
      setLoading(false)
    }
  }

  const selectLot = async (lotNo) => {
    if (!lotNo || loading) return
    setLoading(true)
    try {
      const response = await axios.post(`${API_URL}/api/chat/lot/select`, {
        lot_no: lotNo, session_id: sessionId
      })

      if (response.data.error) {
        setMessages(prev => [...prev, {
          role:"bot", text:response.data.message || "조회에 실패했습니다.", time:new Date()
        }])
        return
      }

      setMessages(prev => [...prev, {
        role:"bot",
        text:          response.data.answer,
        source:        response.data.source,
        time:          new Date(),
        chat_log_id:   response.data.chat_log_id,
        show_feedback: response.data.show_feedback,
        components:    response.data.components || [],
        suggestions:   response.data.suggestions || [],
        feedback:      null
      }])
    } catch (error) {
      setMessages(prev => [...prev, {
        role:"bot", text:"오류가 발생했습니다. 다시 시도해주세요.", time:new Date()
      }])
    } finally {
      setLoading(false)
    }
  }

  const selectAlarm = async (alarmNm) => {
    if (!alarmNm || loading) return
    setLoading(true)
    try {
      const response = await axios.post(`${API_URL}/api/chat/alarm/select`, {
        alarm_nm: alarmNm, session_id: sessionId
      })

      if (response.data.error) {
        setMessages(prev => [...prev, {
          role:"bot", text:response.data.message || "조회에 실패했습니다.", time:new Date()
        }])
        return
      }

      setMessages(prev => [...prev, {
        role:"bot",
        text:          response.data.answer,
        source:        response.data.source,
        time:          new Date(),
        chat_log_id:   response.data.chat_log_id,
        show_feedback: response.data.show_feedback,
        components:    response.data.components || [],
        suggestions:   response.data.suggestions || [],
        feedback:      null
      }])
    } catch (error) {
      setMessages(prev => [...prev, {
        role:"bot", text:"오류가 발생했습니다. 다시 시도해주세요.", time:new Date()
      }])
    } finally {
      setLoading(false)
    }
  }

  const selectCandidateNone = () => {
    setMessages(prev => [...prev, {
      role:"bot",
      text:"학습되지 않은 데이터입니다. 담당자에게 문의하거나 FAQ 등록을 요청해주세요.",
      source:"FALLBACK", time:new Date()
    }])
  }

  const sendFeedback = async (msgIdx, star, isSatisfied) => {
    const msg = messages[msgIdx]
    if (!msg.chat_log_id) return
    try {
      await axios.post(`${API_URL}/api/feedback`, {
        chat_log_id:msg.chat_log_id, star, is_satisfied:isSatisfied
      })
      setMessages(prev => prev.map((m, i) =>
        i===msgIdx ? { ...m, feedback:{ star, isSatisfied } } : m
      ))
    } catch (error) { console.error("피드백 전송 실패", error) }
  }

  const handleKeyDown = (e) => { if (e.key==="Enter") sendMessage() }

  // ✅ "대화 가이드" 플로팅 버튼용 — 가장 최근 가이드(칩) 메시지의 인덱스 (그 메시지가 스크롤로 안 보이면 배너를 띄움)
  const lastGuideIdx = messages.reduce((last, m, i) => (m.quickChips?.length ? i : last), -1)

  return (
    <div style={styles.container}>
      <InjectCSS />

      {showFacPopup && (
        <FacilitySelectPopup
          facilities={facilities}
          currentFacCode={currentFac?.fac_code}
          onSelect={handleFacSelect}
          forceSelect={facForceSelect}
        />
      )}

      {showNewRoomPopup && (
        <NewRoomModal
          facilities={facilities}
          roomCount={rooms.length}
          currentFacCode={currentFac?.fac_code}
          onCreate={createRoom}
          onCancel={() => setShowNewRoomPopup(false)}
        />
      )}

      {showRoomListPopup && (
        <RoomListModal
          rooms={rooms}
          currentRoomId={currentRoomId}
          onSwitchRoom={switchRoom}
          onDeleteRooms={deleteRooms}
          onClose={() => setShowRoomListPopup(false)}
        />
      )}

      {showSettingsPopup && (
        <SettingsModal
          facilities={facilities}
          currentFacCode={currentFac?.fac_code}
          settings={userSettings}
          onSaveFacility={saveFacilityInSettings}
          onSaveSettings={saveSettings}
          onClose={() => setShowSettingsPopup(false)}
        />
      )}

      {/* 헤더 */}
      <div style={{ ...styles.header, background:userSettings.theme_color }}>
        <span>💬 EZ BOT</span>
        <div style={styles.headerRight}>
          {currentFac && <span style={styles.facName}>{currentFac.fac_name}</span>}
          <button style={styles.settingBtn} title="새 대화방 만들기" onClick={() => setShowNewRoomPopup(true)}>➕</button>
          <button style={styles.settingBtn} title="대화이력 보기" onClick={openRoomList}>📜</button>
          <button style={styles.settingBtn} title="설정" onClick={() => setShowSettingsPopup(true)}>⚙️</button>
        </div>
      </div>

      {/* 메시지 영역 */}
      <div ref={messageAreaRef} style={{ ...styles.messageArea, fontSize: FONT_SCALE[userSettings.font_size] || FONT_SCALE.medium, position:"relative" }}>

        {/* ✅ "대화 가이드" 플로팅 버튼 — 가이드(칩) 메시지가 스크롤로 안 보일 때만 상단에 뜸 */}
        {showGuideBanner && (
          <div style={{ position:"sticky", top:0, zIndex:10, display:"flex", justifyContent:"center",
                        marginBottom:"4px", pointerEvents:"none" }}>
            <div style={{ pointerEvents:"auto", position:"relative" }}>
              <button onClick={() => setShowGuidePopup(p => !p)}
                style={{ background:"#fff", border:"1px solid #CBD5E0", borderRadius:"20px",
                         padding:"6px 16px", fontSize:"12px", fontWeight:600, color:"#4A5568",
                         boxShadow:"0 2px 6px rgba(0,0,0,0.12)", cursor:"pointer" }}>
                💬 대화 가이드 선택
              </button>
              {showGuidePopup && (
                <div style={{ position:"absolute", top:"110%", left:"50%", transform:"translateX(-50%)",
                               background:"#fff", border:"1px solid #e2e8f0", borderRadius:"10px",
                               boxShadow:"0 4px 12px rgba(0,0,0,0.15)", padding:"10px", minWidth:"260px",
                               display:"flex", flexDirection:"column", gap:"6px" }}>
                  {QUICK_CHIPS.map(chip => (
                    <button key={chip.key} style={{ ...styles.suggestionBtn, textAlign:"left" }}
                      onClick={() => {
                        setShowGuidePopup(false)
                        if (chip.key === "today_dashboard") showTodayDashboard(currentFac?.fac_code)
                        if (chip.key === "parts_manual_mode") togglePartsManualMode()
                      }}>
                      {chip.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {messages.map((msg, idx) => (
          <div key={idx} style={{ alignSelf:msg.role==="user"?"flex-end":"flex-start", maxWidth:"92%" }}>

            {/* 말풍선 — 텍스트 답변이 없으면(컴포넌트만 있는 응답) 빈 말풍선을 안 그림 */}
            {!(msg.role==="bot" && !msg.text?.trim()) && (
              <div style={msg.role==="user" ? { ...styles.userMsg, background:userSettings.theme_color } : styles.botMsg}>
                {msg.role==="bot" && idx===messages.length-1 && !loading
                  ? <TypingText text={msg.text} speed={15} />
                  : msg.role==="bot"
                    ? <div className="bot-markdown"><ReactMarkdown rehypePlugins={[rehypeRaw]}>{msg.text}</ReactMarkdown></div>
                    : <span>{msg.text}</span>
                }
              </div>
            )}

            {/* FAQ 다중 답변 */}
            {msg.type==="faq_table" && <FAQTable rows={msg.rows} />}

            {/* ✅ 안내 칩 목록 ("대화 가이드"라는 이름으로 사용자에게 노출됨) */}
            {msg.quickChips?.length > 0 && (
              <div ref={idx === lastGuideIdx ? latestGuideRef : null}
                   style={{ marginTop:"4px", display:"flex", flexDirection:"column", gap:"6px" }}>
                {msg.quickChips.map(chip => (
                  <button key={chip.key} style={styles.suggestionBtn}
                    onClick={() => {
                      if (chip.key === "today_dashboard") showTodayDashboard(currentFac?.fac_code)
                      if (chip.key === "parts_manual_mode") togglePartsManualMode()
                      // TODO: 다른 chip.key 추가되면 여기 분기만 늘리면 됨
                      // 예시: if (chip.key === "frequent_questions") showFrequentQuestions()
                    }}>
                    {chip.label}
                  </button>
                ))}
              </div>
            )}

            {/* DB 컴포넌트 */}
            {msg.components?.length > 0 && (
              <>
                <ComponentRenderer components={msg.components} onSelectLot={selectLot} onSelectAlarm={selectAlarm} onSelectFile={openManualFile} onSelectCategory={searchByCategory} />
                {REPORT_FEATURE_ENABLED && !msg.components.every(c => c.type === "lot_select_table") && (
                  <div style={{ marginTop:"8px", textAlign:"right" }}>
                    <button
                      style={styles.reportBtn}
                      onClick={() => {
                        const payload = {
                          type: "OPEN_MODAL",
                          title: msg.lot_no ? `${msg.lot_no} 상세 리포트` : "조회 리포트",
                          tableType: "report",
                          components: msg.components
                        }
                        try {
                          if (window.top && typeof window.top.__ezBotHandleModal === 'function') {
                            window.top.__ezBotHandleModal(payload)
                          } else {
                            window.top.postMessage(payload, "*")
                          }
                        } catch (err) {
                          window.top.postMessage(payload, "*")
                        }
                      }}>
                      📄 리포트로 보기
                    </button>
                  </div>
                )}
              </>
            )}

            {/* 연관 질문 */}
            {msg.suggestions?.length > 0 && (
              <SuggestionButtons
                suggestions={msg.suggestions}
                onSelect={(s) => sendMessage(s)}
              />
            )}

            {/* 시간/출처 */}
            <div style={msg.role==="user" ? styles.userTime : styles.botTime}>
              {formatTime(msg.time)}
              {msg.source && ` · ${msg.source}`}
              {msg.elapsed && ` · ${msg.elapsed}초`}
            </div>

            {/* 피드백 */}
            {msg.role==="bot" && msg.chat_log_id && msg.show_feedback && !msg.feedback && (
              <div style={styles.feedbackArea}>
                <div style={styles.starArea}>
                  {[1,2,3,4,5].map(star => (
                    <span key={star} style={styles.star}
                      onClick={() => sendFeedback(idx, star, true)}>⭐</span>
                  ))}
                </div>
                <button style={styles.unsatisfiedBtn} onClick={() => sendFeedback(idx, 1, false)}>
                  원하는 답변 없음
                </button>
              </div>
            )}
            {msg.feedback && (
              <div style={styles.feedbackDone}>
                {msg.feedback.isSatisfied ? `별점 ${msg.feedback.star}점 접수 ✅` : "피드백 접수 완료 ✅"}
              </div>
            )}
          </div>
        ))}

        {/* 로딩 점 애니메이션 */}
        {loading && (
          <div style={{ alignSelf:"flex-start", maxWidth:"70%" }}>
            <div style={styles.botMsg}><LoadingDots /></div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* ✅ 부품매뉴얼 모드 표시 배너 */}
      {partsManualMode && (
        <div style={{ padding:"6px 16px", background:"#FFF5F5", color:"#C53030",
                      fontSize:"12px", fontWeight:600, borderTop:"1px solid #FED7D7",
                      display:"flex", justifyContent:"space-between", alignItems:"center" }}>
          <span>
            🔧 부품매뉴얼 모드 — 부품/설비 이름으로 검색합니다
            {activeManualCategory && (
              <span style={{ marginLeft:"8px", color:"#2B6CB0" }}>
                📌 '{activeManualCategory}' 고정중
                <button onClick={() => setActiveManualCategory(null)}
                  style={{ marginLeft:"4px", background:"none", border:"none",
                           color:"#2B6CB0", textDecoration:"underline", cursor:"pointer", fontSize:"11px" }}>
                  해제
                </button>
              </span>
            )}
          </span>
          <button onClick={togglePartsManualMode}
            style={{ background:"#fff", border:"1px solid #FEB2B2", color:"#C53030",
                     borderRadius:"6px", padding:"3px 10px", fontSize:"11px", cursor:"pointer" }}>
            ← 되돌아가기
          </button>
        </div>
      )}

      {/* 입력 영역 */}
      <div style={styles.inputArea}>
        <input
          style={styles.input}
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={partsManualMode ? "찾으시는 부품/설비 이름을 입력하세요..." : "질문을 입력하세요..."}
          disabled={loading}
        />
        <button style={{ ...styles.button, background:userSettings.theme_color, opacity:loading?0.6:1 }}
          onClick={() => sendMessage()} disabled={loading}>
          전송
        </button>
      </div>
    </div>
  )
}

// =============================================
// 스타일
// =============================================
const styles = {
  container: {
    width:"100%", height:"100%", minHeight:"500px",
    border:"none", borderRadius:"12px",
    display:"flex", flexDirection:"column", fontFamily:"sans-serif",
    overflow:"hidden", boxShadow:"0 4px 12px rgba(0,0,0,0.15)",
    position:"relative", backgroundColor:"#ffffff"
  },
  header: {
    background:"#4A90E2", color:"white", padding:"16px",
    fontWeight:"bold", fontSize:"16px",
    display:"flex", justifyContent:"space-between", alignItems:"center"
  },
  headerRight: { display:"flex", alignItems:"center", gap:"8px" },
  facName: {
    fontSize:"13px", fontWeight:"normal",
    background:"rgba(255,255,255,0.2)", padding:"3px 10px", borderRadius:"12px"
  },
  settingBtn: { background:"none", border:"none", color:"white", fontSize:"18px", cursor:"pointer", padding:"0" },
  messageArea: {
    flex:1, padding:"16px", overflowY:"auto",
    display:"flex", flexDirection:"column", gap:"8px",
    backgroundColor:"#ffffff", fontSize:"12pt"
  },
  userMsg: {
    alignSelf:"flex-end", background:"#4A90E2", color:"white",
    padding:"10px 14px", borderRadius:"12px 12px 0 12px",
    wordBreak:"break-word", fontSize:"12pt", lineHeight:"1.7"
  },
  botMsg: {
    alignSelf:"flex-start", background:"#f1f1f1", color:"#333",
    padding:"10px 14px", borderRadius:"12px 12px 12px 0",
    wordBreak:"break-word", fontSize:"12pt", lineHeight:"1.7"
  },
  expandBtn: {
    padding:"2px 8px", background:"#4A90E2", color:"white",
    border:"none", borderRadius:"4px", cursor:"pointer", fontSize:"10pt"
  },
  reportBtn: {
    padding:"5px 12px", background:"#fff", color:"#4A90E2",
    border:"1px solid #4A90E2", borderRadius:"6px", cursor:"pointer", fontSize:"10.5pt", fontWeight:600
  },
  userTime: { fontSize:"9pt", color:"#999", textAlign:"right", marginTop:"2px" },
  botTime:  { fontSize:"9pt", color:"#999", textAlign:"left",  marginTop:"2px" },
  feedbackArea: { marginTop:"6px", display:"flex", flexDirection:"column", gap:"4px" },
  starArea:     { display:"flex", gap:"2px", cursor:"pointer" },
  star:         { fontSize:"16px", cursor:"pointer" },
  unsatisfiedBtn: {
    fontSize:"11px", padding:"3px 8px", background:"none",
    border:"1px solid #ddd", borderRadius:"10px", cursor:"pointer",
    color:"#999", width:"fit-content"
  },
  feedbackDone: { fontSize:"11px", color:"#4A90E2", marginTop:"4px" },
  inputArea: { display:"flex", padding:"12px", borderTop:"1px solid #ddd", gap:"8px" },
  input: {
    flex:1, padding:"10px 14px", borderRadius:"20px",
    border:"1px solid #ddd", outline:"none", fontSize:"12pt"
  },
  button: {
    padding:"10px 18px", background:"#4A90E2", color:"white",
    border:"none", borderRadius:"20px", cursor:"pointer", fontSize:"12pt"
  },
  suggestionBtn: {
    padding:"6px 12px", background:"#f7fafc", border:"1px solid #e2e8f0",
    borderRadius:"16px", cursor:"pointer", fontSize:"12px", color:"#4A90E2"
  }
}

export default ChatWidget