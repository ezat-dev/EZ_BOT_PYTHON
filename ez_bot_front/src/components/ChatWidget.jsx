import { useState, useEffect, useRef, useMemo, Fragment } from "react"
import axios from "axios"
// 차트는 Highcharts 대신 인라인 SVG (2026-12-02 UI 지침 3번)
import LineChart from "./common/LineChart"
// ✅ 번들러(Vite)에 따라 default export가 컴포넌트가 아니라
//    모듈 객체 자체로 잡히는 CJS/ESM interop 이슈 방어
// 표는 Tabulator 대신 일반 <table> (2026-12-02 UI 지침 3번) — 같은 사용법의 클래스라 아래 코드는 그대로
import Tabulator from "./common/PlainTable"
import html2canvas from "html2canvas"
import { jsPDF } from "jspdf"
import PlcIoModal from "./plc/PlcIoModal"
import { plcSummaryText } from "./plc/plcSignals"
import PlcCheckList, { physicalItems } from "./plc/PlcCheckList"
import { openCheckChannel } from "./plc/plcCheckSync"
import PlcText from "./plc/PlcText"
import BotText from "./BotText"

// ✅ 화면 모양 선택 — iframe 주소에 ?ui=modern 이 붙어 오면 새 디자인(그라데이션 헤더, 흰 봇 말풍선 등),
//    없거나 그 외 값이면 예전 디자인(classic) 그대로. 기본값이 classic이라 기존 JSP 호스트는 아무것도
//    안 바꿔도 모양이 그대로이고, 새 디자인을 쓰는 호스트(React)만 ui=modern을 넘기면 된다.
//    (⚠️ 화면 모양만 바꿈 — 기능/동작은 두 모드가 완전히 같다)
const IS_MODERN = new URLSearchParams(window.location.search).get("ui") === "modern"
// 2026-12-02: 위젯 색은 관리 화면과 같은 딥 틸로 고정한다(사용자별 테마색 선택은 없앴다 — theme_color 값은 무시)
const POINT = "var(--ez-point, #2c6e74)"   // 2026-12-15: 다시 사용자별 테마색(위젯 설정) — 실제 색은 위젯 맨 바깥의 CSS 변수
// 위젯 버튼 공통 — 흰 바탕 + 검정 글씨 + 입체감(아래가 짙은 테두리 + 그림자). 색 있는 버튼을 쓰지 않는다 (2026-12-02 사용자 요청)
const RAISED_BTN = { background:"#fff", color:"#222", border:"1px solid #c3c8ce", borderBottomColor:"#9fa6ae", borderRadius:"3px",
                     boxShadow:"0 1px 2px rgba(0,0,0,.14), inset 0 1px 0 #fff", cursor:"pointer", whiteSpace:"nowrap" }

// 2026-12-15: 위젯(프롬프트창) 테마색 — 관리 화면 테마와 따로, 사용자 설정(theme_color)에 저장. 고를 수 있는 색은 관리 화면과 같은 6가지
const WIDGET_THEMES = [
  { key:"teal",   label:"딥 틸",   point:"#2c6e74", grp:"#e2eeef", grpT:"#1d5257", sel:"#e7f1f1", hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
  { key:"purple", label:"보라",    point:"#5b4b8a", grp:"#ebe8f3", grpT:"#3f3366", sel:"#efecf6", hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
  { key:"wine",   label:"자주",    point:"#8a3a63", grp:"#f3e6ed", grpT:"#6a2549", sel:"#f6ebf1", hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
  { key:"olive",  label:"올리브",  point:"#5f6b3a", grp:"#eaeddf", grpT:"#454e28", sel:"#eef0e4", hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
  { key:"terra",  label:"테라코타", point:"#a4553a", grp:"#f2e7e2", grpT:"#7a3d27", sel:"#f6ece7", hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
  { key:"legacy", label:"파랑(변경 전)", point:"#3b82f6", grp:"#eef4fe", grpT:"#1d4ed8", sel:"#e8f0fe", hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
]
// 2026-12-16: hd/hdT/hdL = 표 머리글 전용 색 — 선택 행(sel)과 구분되게 모든 테마 공통 차콜 + 흰 글씨 (관리 화면 theme.css --hd 와 같은 값)
const themeOf = (hex) => WIDGET_THEMES.find(t => t.point.toLowerCase() === String(hex || "").toLowerCase()) || WIDGET_THEMES[0]
// 2026-12-16: 표 머리글 색 후보 — 설정 창에서 골라 바로 적용해 보는 용도(이 브라우저에만 저장). "theme" 은 테마별 기본값(hd)
//   point:true 면 테마 진한색 바탕 + 흰 글씨
const HEADER_COLORS = [
  { key:"theme",    label:"테마 기본" },
  { key:"point",    label:"테마 진한색", point:true },
  { key:"charcoal", label:"차콜",        hd:"#3f4a52", hdT:"#ffffff", hdL:"#3f4a52" },
  { key:"sand",     label:"샌드",        hd:"#ece4d6", hdT:"#5a4630", hdL:"#3f4a52" },
  { key:"gold",     label:"소프트 골드", hd:"#f3e3bf", hdT:"#6b4e12", hdL:"#e0cc9c" },
  { key:"rose",     label:"더스티 로즈", hd:"#f2dcd5", hdT:"#7a3d2e", hdL:"#e2c3b9" },
  { key:"slate",    label:"슬레이트",    hd:"#e3e7ee", hdT:"#2e3a50", hdL:"#c4cbd6" },
]
const WIDGET_HEADER_KEY = "ezbot_widget_header"
const readWidgetHeader = () => { try { return localStorage.getItem(WIDGET_HEADER_KEY) || "theme" } catch { return "theme" } }
const writeWidgetHeader = (key) => { try { localStorage.setItem(WIDGET_HEADER_KEY, key || "theme") } catch { /* 이번 화면에는 적용됨 */ } }
const themeVars = (hex, hdKey = readWidgetHeader()) => {
  const t = themeOf(hex)
  const h = HEADER_COLORS.find(c => c.key === hdKey)
  const hd = !h || h.key === "theme" ? { hd:t.hd, hdT:t.hdT, hdL:t.hdL }
           : h.point ? { hd:t.point, hdT:"#ffffff", hdL:t.point } : h
  return { "--ez-point":t.point, "--ez-grp":t.grp, "--ez-grp-t":t.grpT, "--ez-sel":t.sel,
           "--ez-hd":hd.hd, "--ez-hd-t":hd.hdT, "--ez-hd-line":hd.hdL }
}
// 확대창(별도 iframe)도 같은 색을 쓰도록 이 브라우저에 마지막 테마를 적어 둔다
const WIDGET_THEME_KEY = "ezbot_widget_theme"
const readWidgetTheme = () => { try { return localStorage.getItem(WIDGET_THEME_KEY) || "" } catch { return "" } }
const writeWidgetTheme = (hex) => { try { localStorage.setItem(WIDGET_THEME_KEY, hex || "") } catch { /* 저장 못 해도 이번 화면에는 적용된다 */ } }

// 위젯이 EZ BOT 화면(호스트) 안에 떠 있는지 — 단독으로 열면 확대창을 위젯 안 가운데 창으로 띄운다
const isHosted = () => { try { return window.top !== window } catch { return true } }
// 표 [확대] 공통 (2026-12-15) — 호스트가 있으면 화면 가운데 확대창, 없으면 위젯 안 가운데 창(ez-local-expand)
const expandTable = (payload) => {
  const msg = { type:"OPEN_MODAL", ...payload }
  if (!isHosted()) { window.dispatchEvent(new CustomEvent("ez-local-expand", { detail:msg })); return }
  try {
    if (window.top && typeof window.top.__ezBotHandleModal === "function") window.top.__ezBotHandleModal(msg)
    else window.top.postMessage(msg, "*")
  } catch {
    window.top.postMessage(msg, "*")
  }
}
// 대화창 표 공통 머리줄 — PLC 입출력 표와 같은 모양 (왼쪽: 제목·건수·안내 / 오른쪽: 범례·[확대])
function TableBar({ title, count, hint, extra, onExpand }) {
  return (
    <div style={{ display:"flex", alignItems:"center", justifyContent:"space-between", marginTop:"4px", marginBottom:"2px", gap:"6px", flexWrap:"wrap" }}>
      <span style={{ fontSize:"12px", color:"#475569", minWidth:0 }}>
        {title && <b style={{ color:"#222" }}>{title}</b>}
        {count != null && <>{title ? " · " : ""}{count}건</>}
        {hint && <> · {hint}</>}
      </span>
      <span style={{ display:"flex", alignItems:"center", gap:"8px" }}>
        {extra}
        {onExpand && (
          <button style={{ ...RAISED_BTN, padding:"3px 10px", fontSize:"12px", fontWeight:"bold" }} onClick={onExpand} title="표를 크게 보기">확대</button>
        )}
      </span>
    </div>
  )
}
// 범례(행 배경색) — 알람·LOT 표 머리줄 오른쪽
const Legend = ({ colors }) => (
  <span style={{ display:"flex", gap:"8px", fontSize:"11px", color:"#475569" }}>
    {Object.entries(colors).map(([label, color]) => (
      <span key={label} style={{ display:"flex", alignItems:"center", gap:"3px" }}>
        <span style={{ width:"10px", height:"10px", borderRadius:"2px", border:"1px solid #d6d9de", background:color, display:"inline-block" }} />
        {label}
      </span>
    ))}
  </span>
)
// 직접 그리는 작은 표의 겉틀 — PLC 입출력 표와 같다
const CHAT_TBL_WRAP = { marginTop:"2px", maxHeight:"340px", overflowY:"auto", overflowX:"hidden",
                        border:"1px solid #c9d8da", borderRadius:"4px", background:"#fff" }

// ✅ vite.config.js의 server.proxy 설정으로, "/api"로 시작하는 요청은 vite 개발서버가
//    내부에서 파이썬 API(192.168.1.103:8082)로 대신 전달해줌 — 그래서 여기서는
//    포트를 신경 쓸 필요 없이 그냥 상대경로(같은 origin)로만 요청하면 됨.
//    ⚠️ 외부포트(예: 1038)와 내부포트(8082)가 다른 환경에서, 브라우저가 직접
//       :8082로 접속을 시도하면 그 포트가 안 열려있어서 실패하는 문제가 있었음
//       (실제로 확인됨) — 이 방식으로 그 문제 자체를 우회함.
const API_URL = ""
// ✅ 설정창의 "관리페이지 이동" 링크가 열 자바 관리 포털 주소
const ADMIN_PORTAL_URL = "http://192.168.1.101:4040/ez_bot/"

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
               background: var(--ez-point, #2c6e74) !important; color: #fff !important;
               border-color: var(--ez-point, #2c6e74) !important; }
  .tabulator .tabulator-footer .tabulator-page[disabled] { opacity: 0.4 !important; }
`

const markdownCSS = `
  .ez-excel-view table {
    border-collapse: collapse; font-size: 12px; width: auto;
  }
  .ez-excel-view td, .ez-excel-view th {
    border: 1px solid #e2e8f0; padding: 5px 9px; white-space: nowrap;
  }
  .ez-excel-view tr:nth-child(even) { background: #fafbfc; }
  .ez-excel-view tr:hover { background: #eef3ff; }
  .ez-word-view { line-height: 1.7; font-size: 12pt; padding: 4px 0; }
  .ez-word-view p { margin: 8px 0; }
  .ez-word-view table { border-collapse: collapse; margin: 10px 0; }
  .ez-word-view td, .ez-word-view th { border: 1px solid #e2e8f0; padding: 6px 10px; }
  .ez-word-view img { max-width: 100%; height: auto; }
  .ez-word-view h1, .ez-word-view h2, .ez-word-view h3 { margin: 14px 0 8px; color: #2d3748; }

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
    color: var(--ez-point, #2c6e74);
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
    border-left: 3px solid var(--ez-point, #2c6e74);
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

  // ✅ 답변이 길면(반복알람 요약 등) 한 글자씩 그리는 효과 자체가 오래 걸려서
  //    "말풍선이 느리다"는 체감이 생겼음(실제로 확인됨) — 일정 길이(200자)를 넘으면
  //    타이핑 애니메이션 자체를 건너뛰고 바로 전체를 보여줌. 짧은 답변은 기존처럼
  //    타이핑 효과 유지(자연스러운 느낌).
  const SKIP_ANIMATION_THRESHOLD = 200

  useEffect(() => {
    if (text.length > SKIP_ANIMATION_THRESHOLD) {
      setDisplayed(text)
      onDone && onDone()
      return
    }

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
  return <BotText text={displayed} />
}

// =============================================
// 알람 테이블
// =============================================
// 범례 = 행 배경색 (발생중만 연한 빨강) — UI 지침 7번
const ALARM_STATUS_COLORS = { "발생중": "#fdecea", "해제": "#ffffff" }

function AlarmTable({ data, title = "알람 이력", expanded = false }) {
  const tableRef = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !data?.length) return
    const table = new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "60vh" : "220px",
      pagination:"local", paginationSize: expanded ? 15 : 5,
      columns: [
        { title:"발생시각", field:"alarm_dt", width: expanded ? 130 : 92,
          // ✅ 날짜/시간을 두 줄로 표시 (위: 날짜, 아래: 시간) - 폭이 좁아도 안 잘림
          formatter:(cell) => {
            const raw = String(cell.getValue()||"").replace("T", " ")
            const [date, time] = raw.split(" ")
            return `<div style="line-height:1.35">
                      <div>${date||""}</div>
                      <div style="color:#718096;font-size:11px">${time ? time.substring(0,5) : ""}</div>
                    </div>`
          } },
        { title:"알람내용", field:"alarm_nm", widthGrow:2, tooltip:true }
      ],
      rowFormatter:(row) => {
        // 발생중인 알람만 연한 빨강 배경 (UI 지침 7번)
        if (row.getData().status === "발생중") row.getElement().style.background = "var(--alarm-bg, #fdecea)"
      }
    })
    // ✅ 메시지가 쌓일수록 예전 테이블 인스턴스가 남아 느려지던 문제 — 반드시 destroy
    return () => table.destroy()
  }, [data, expanded])
  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title={title} count={data?.length || 0}
        extra={data?.length > 0 && <Legend colors={ALARM_STATUS_COLORS} />}
        onExpand={!expanded && data?.length > 0 ? () => expandTable({ title, data, tableType:"alarm" }) : null} />
      {data?.length > 0
        ? <div className={`ez-chat-tbl${expanded ? " is-big" : ""}`} ref={tableRef} />
        : <div style={{ padding:"14px", textAlign:"center", color:"#a0aec0", fontSize:"13px",
                        background:"#f7fafc", borderRadius:"4px", border:"1px solid #e2e8f0" }}>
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
    const table = new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "60vh" : "220px",
      columns: [
        { title:"조건명", field:"name",  widthGrow:1, tooltip:true },
        { title:"값",    field:"value", width:90, hozAlign:"center", tooltip:true },
        { title:"단위",  field:"unit",  width:60,  hozAlign:"center" }
      ],
    })
    return () => table.destroy()
  }, [data, expanded])
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title={title} count={data.length}
        onExpand={!expanded ? () => expandTable({ title, data, tableType:"work" }) : null} />
      <div className={`ez-chat-tbl${expanded ? " is-big" : ""}`} ref={tableRef} />
    </div>
  )
}

// =============================================
// 온도 차트 (인라인 SVG — LineChart)
// =============================================
function TempChart({ data, title = "온도 추이", expanded = false }) {
  if (!data?.series?.length) return null

  // X축: "년-월-일" 줄바꿈 "시:분" 두 줄로 표시. Y축은 시리즈의 unit 별로 나눈다(LineChart 가 처리)
  const categories = data.categories.map(dt => {
    const s = String(dt)
    if (s.length < 16) return s
    return s.substring(0,10) + '\n' + s.substring(11,16)
  })
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", marginBottom:"6px" }}>
        <span style={{ fontSize:"12pt", fontWeight:600, color:"#dd6b20" }}>{title}</span>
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
            확대
          </button>
        )}
      </div>
      <LineChart categories={categories} series={data.series} height={expanded ? 480 : 220} big={expanded} />
    </div>
  )
}

// =============================================
// ✅ 진행중인 로트 정보 카드
// =============================================
function LotInfoCard({ data, title = "진행중인 로트" }) {
  if (!data) return null
  return (
    <div style={{ marginTop:"8px", padding:"10px 14px", background:"var(--ez-sel, #e7f1f1)", borderRadius:"8px" }}>
      <div style={{ fontSize:"12pt", fontWeight:600, color:"var(--ez-grp-t, #1d5257)" }}>{title}</div>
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
      <div style={{ fontSize:"12pt", fontWeight:600, color:"#975a16" }}>{title}</div>
      <div className="bot-markdown" style={{ fontSize:"11pt", marginTop:"4px", color:"#2d3748" }}>
        <BotText text={data} />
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
  const T = expanded ? noticeTableBig : plcTableSmall
  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title={title} count={data.length} hint={expanded ? "행을 누르면 매뉴얼을 펼칩니다" : null}
        onExpand={!expanded ? () => expandTable({ title, data, tableType:"repeated_alarm" }) : null} />
      <div style={expanded ? { border:"1px solid #c9d8da", borderRadius:"4px", background:"#fff" } : CHAT_TBL_WRAP}>
        <table style={T.table}>
          <colgroup><col /><col style={{ width: expanded ? "100px" : "70px" }} /></colgroup>
          <thead>
            <tr><th style={T.th}>알람 내용</th><th style={{ ...T.th, textAlign:"center" }}>발생 건수</th></tr>
          </thead>
          <tbody>
            {data.map((item, i) => (
              <Fragment key={i}>
                <tr style={{ cursor: (expanded && item.manual) ? "pointer" : "default" }}
                    onClick={() => { if (expanded && item.manual) setOpenIdx(openIdx===i ? null : i) }}>
                  <td style={{ ...T.td, ...(expanded ? {} : T.ell) }} title={item.alarm_nm}>
                    {item.alarm_nm}
                    {expanded && item.manual && (
                      <span style={{ marginLeft:"8px", color:"var(--ez-point, #2c6e74)", fontSize:"12px" }}>{openIdx===i ? "▲ 접기" : "▼ 매뉴얼 보기"}</span>
                    )}
                    {expanded && !item.manual && <span style={{ marginLeft:"8px", color:"#a0aec0", fontSize:"12px" }}>매뉴얼 없음</span>}
                  </td>
                  <td style={{ ...T.td, textAlign:"center" }}>{item.count}건</td>
                </tr>
                {expanded && openIdx===i && item.manual && (
                  <tr>
                    <td colSpan={2} style={{ ...T.td, padding:"12px 14px", background:"#FAFBFC" }}>
                      <div className="bot-markdown" style={{ fontSize:"13px", color:"#2d3748" }}>
                        <BotText text={item.manual} />
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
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
    const table = new Tabulator(tableRef.current, {
      data:rows, layout:"fitColumns", height: expanded ? "60vh" : "220px",
      pagination:"local", paginationSize: expanded ? 15 : 5,
      columns: [
        { title:"답변", field:"answer", widthGrow:2, tooltip:true },
        { title:"일치율", field:"score", width:64, hozAlign:"center",
          formatter:(cell) => `<b>${(cell.getValue()*100).toFixed(0)}%</b>` }
      ],
    })
    return () => table.destroy()
  }, [rows, expanded])
  if (!rows?.length) return null
  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title="비슷한 답변" count={rows.length}
        onExpand={!expanded ? () => expandTable({ title:"비슷한 답변", rows, tableType:"faq_table" }) : null} />
      <div className={`ez-chat-tbl${expanded ? " is-big" : ""}`} ref={tableRef} />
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
      <div style={{ fontSize:"12pt", fontWeight:600, color:"#4A5568" }}>{title}</div>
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
    const table = new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "60vh" : "220px",
      pagination:"local", paginationSize: expanded ? 15 : 5,
      columns: [
        { title:"출고일자", field:"out_date", width: expanded ? 120 : 88, tooltip:true },
        { title:"출고수량", field:"out_amnt", width: expanded ? 100 : 70, hozAlign:"center" },
        { title:"입고코드", field:"in_code",  widthGrow:1, tooltip:true },
        { title:"작업코드", field:"work_code", widthGrow:1, tooltip:true }
      ],
    })
    return () => table.destroy()
  }, [data, expanded])
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title={title} count={data.length}
        onExpand={!expanded ? () => expandTable({ title, data, tableType:"out" }) : null} />
      <div className={`ez-chat-tbl${expanded ? " is-big" : ""}`} ref={tableRef} />
    </div>
  )
}

// =============================================
// ✅ 최근 로트 목록 (행 클릭 → 상세정보 조회)
// =============================================
// 범례 = 행 배경색 (진행중만 연한 테마색) — UI 지침 7번
const LOT_STATUS_COLORS = { "진행중": "var(--ez-sel, #e7f1f1)", "완료": "#ffffff" }

// =============================================
// ✅ 대시보드 — 최근 N일 상위 알람 리스트 (클릭 시 상세조회)
// =============================================
function TopAlarmsList({ data, title = "많이 발생한 알람", onSelectAlarm, expanded = false, relist }) {
  if (!data?.length) return null
  const T = expanded ? noticeTableBig : plcTableSmall
  // 확대창(별도 iframe)에서 고르면 대화창으로 중계한다
  const pick = (nm) => expanded ? postModalAction("selectAlarm", { alarm_nm:nm, relist }) : onSelectAlarm?.(nm, { relist })
  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title={title} count={data.length} hint="행을 누르면 상세 조회합니다"
        onExpand={!expanded ? () => expandTable({ title, data, tableType:"top_alarms", relist }) : null} />
      <div style={expanded ? { border:"1px solid #c9d8da", borderRadius:"4px", background:"#fff" } : CHAT_TBL_WRAP}>
        <table style={T.table}>
          <colgroup><col /><col style={{ width: expanded ? "100px" : "70px" }} /></colgroup>
          <thead>
            <tr><th style={T.th}>알람 내용</th><th style={{ ...T.th, textAlign:"center" }}>발생 건수</th></tr>
          </thead>
          <tbody>
            {data.map((item, i) => (
              <tr key={i} style={{ cursor:"pointer" }} onClick={() => pick(item.alarm_nm)}>
                <td style={{ ...T.td, ...(expanded ? {} : T.ell) }} title={item.alarm_nm}>{item.alarm_nm}</td>
                <td style={{ ...T.td, textAlign:"center" }}>{item.count}건</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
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
      <span style={{ fontSize:"12pt", fontWeight:600, color:"#C53030" }}>{title}</span>
      <div style={{ display:"flex", flexDirection:"column", gap:"6px", marginTop:"6px" }}>
        {data.map(file => {
          const myPage = pageMap[file.id]
          return (
            <div key={file.id} onClick={() => onSelectFile?.(file, myPage)}
              style={{ padding:"10px 12px", border:"1px solid #e2e8f0", borderRadius:"8px",
                       cursor:"pointer", display:"flex", justifyContent:"space-between", alignItems:"center" }}>
              <div>
                <div style={{ fontWeight:600, color:"var(--ez-point, #2c6e74)" }}>{file.filename}</div>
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
      <span style={{ fontSize:"11pt", fontWeight:600, color:"#4a5568" }}>참고하면 좋은 페이지</span>
      <div style={{ display:"flex", flexDirection:"column", gap:"6px", marginTop:"6px" }}>
        {data.map(f => (
          <div key={f.file_id} style={{ fontSize:"11pt" }}>
            <span style={{ color:"#666" }}>{f.filename}: </span>
            {f.pages.map(page => (
              <button key={page}
                onClick={() => onSelectFile?.({ id:f.file_id, filename:f.filename }, page)}
                style={{ display:"inline-block", margin:"2px 3px", padding:"2px 10px",
                         borderRadius:"12px", border:"1px solid #b9d5d7", background:"var(--ez-sel, #e7f1f1)",
                         color:"var(--ez-grp-t, #1d5257)", fontSize:"11pt", fontWeight:600, cursor:"pointer" }}>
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
// ✅ data — 문자열 목록(예전 형식) 또는 [{name, count}] (2026-10-24: 관리 화면 분류코드 기준, 파일 수 포함)
//    파일이 없는 분류는 흐리게 "(파일 없음)"으로 보여주고 누를 수 없다 — 관리에서 추가한 분류가 질문영역에 바로 보이게
function ManualCategoryList({ data, title = "분류 선택", onSelectCategory, relist }) {
  if (!data?.length) return null
  const items = data.map(d => (typeof d === "string" ? { name:d, count:null } : d))
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ display:"flex", gap:"6px", flexWrap:"wrap" }}>
        {items.map(({ name, count }) => {
          const empty = count === 0
          return (
            <button key={name} onClick={empty ? undefined : () => onSelectCategory?.(name, { relist })} disabled={empty}
              title={empty ? "이 분류에는 아직 올라온 파일이 없습니다" : undefined}
              style={{ padding:"6px 14px", borderRadius:"16px", fontSize:"12px",
                       border:`1px solid ${empty ? "#E2E8F0" : "#FEB2B2"}`,
                       background: empty ? "#F7FAFC" : "#FFF5F5", color: empty ? "#A0AEC0" : "#C53030",
                       cursor: empty ? "default" : "pointer" }}>
              {name}{count == null ? "" : empty ? " (파일 없음)" : ` (${count})`}
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ✅ "업로드된 매뉴얼은 어떤게 있어?" 질문 답변용 — 부품매뉴얼(분류 배지 포함)/사용자매뉴얼
//    나눠서 보여줌. 부품매뉴얼 클릭 시 그 분류로 "고정"(searchByCategory 재사용 —
//    질문영역선택 칩으로 선택한 것과 동일하게 동작), 사용자매뉴얼 클릭 시 파일 바로 열람.
function ManualGroupedList({ data, title = "업로드된 매뉴얼", onSelectCategory, onSelectFile, expanded = false }) {
  const tableRef = useRef(null)

  const flatData = useMemo(() => {
    if (!data) return []
    const parts = (data.parts || []).map(item => ({
      구분: "부품매뉴얼", 분류: item.category, 매뉴얼명: item.filename,
      _kind: "parts", _raw: item
    }))
    const users = (data.user || []).map(item => ({
      구분: "사용자매뉴얼", 분류: "", 매뉴얼명: item.filename,
      _kind: "user", _raw: item
    }))
    // ✅ 그 밖의 문서종류(품질보고서 등, 관리 화면 문서종류 코드 기준) — 누르면 파일을 연다(사용자매뉴얼과 같음)
    const others = (data.others || []).map(item => ({
      구분: item.doc_type, 분류: "", 매뉴얼명: item.filename,
      _kind: "user", _raw: item
    }))
    return [...parts, ...users, ...others]
  }, [data])

  useEffect(() => {
    if (!tableRef.current || !flatData.length) return
    const table = new Tabulator(tableRef.current, {
      data: flatData, layout: "fitColumns", height: expanded ? "60vh" : "260px",
      groupBy: "구분",
      groupStartOpen: false,
      groupHeader: (value, count) => `${value} <span style="color:#64748b;font-weight:400;">(${count}건)</span>`,
      columns: [
        { title: "분류", field: "분류", width: expanded ? 140 : 96, tooltip: true },
        { title: "매뉴얼명", field: "매뉴얼명", widthGrow: 2, tooltip: true }
      ]
    })
    // ✅ 확대(expanded) 모드에서도 클릭 가능 — 별도 iframe이라 콜백을 직접 못 부르니
    //    로더(chatbot-loader.js)에게 부탁해서 원래 대화창으로 액션을 중계함
    table.on("rowClick", (e, row) => {
      const d = row.getData()
      if (!d || !d._kind) return  // 그룹헤더 등 실제 데이터가 아닌 행은 무시
      if (expanded) {
        window.top.postMessage({
          type: "EZ_BOT_MODAL_ACTION",
          action: d._kind === "parts" ? "selectCategory" : "selectFile",
          payload: d._kind === "parts" ? { category: d._raw.category } : d._raw
        }, "*")
      } else {
        if (d._kind === "parts") onSelectCategory?.(d._raw.category)
        else onSelectFile?.(d._raw)
      }
    })
    table.on("rowMouseEnter", (e, row) => { row.getElement().style.cursor = "pointer" })
    return () => table.destroy()
  }, [flatData, expanded])

  if (!flatData.length) return null

  return (
    <div style={{ marginTop:"6px" }}>
      <TableBar title={title} count={flatData.length} hint="행을 누르면 엽니다"
        onExpand={!expanded ? () => expandTable({ title, data, tableType:"manual_list" }) : null} />
      <div className={`ez-chat-tbl${expanded ? " is-big" : ""}`} ref={tableRef} />
    </div>
  )
}

// relist: 다시 띄울 목록 번호 — 고른 LOT 정보를 다 보여준 뒤 이 표를 다시 띄운다 (2026-12-16)
function LotSelectTable({ data, title = "최근 작업 이력", onSelectLot, expanded = false, relist }) {
  const tableRef = useRef(null)
  const wrapRef  = useRef(null)
  useEffect(() => {
    if (!tableRef.current || !data?.length) return
    const table = new Tabulator(tableRef.current, {
      data, layout:"fitColumns", height: expanded ? "calc(100vh - 140px)" : "260px",
      pagination:"local", paginationSize: expanded ? 20 : 10,
      headerSort:false,  // 정렬 아이콘이 헤더 공간을 차지해서 말줄임표 생기던 문제 해결
      columns: [
        { title:"LOT", field:"lot_no", widthGrow:3, tooltip:true },
        { title:"제품명", field:"prod_code", widthGrow:2, tooltip:true },
        { title:"시작<br>시간", field:"work_strt", widthGrow:2,
          // ✅ 날짜/시간을 두 줄로 표시 (위: 날짜, 아래: 시간) - 폭이 좁아도 안 잘림
          formatter:(cell) => {
            const raw = String(cell.getValue()||"").replace("T", " ")
            const [date, time] = raw.split(" ")
            return `<div style="line-height:1.35">
                      <div>${date||""}</div>
                      <div style="color:#718096;font-size:11px">${time ? time.substring(0,5) : ""}</div>
                    </div>`
          } },
        { title:"종료<br>시간", field:"work_end", widthGrow:2,
          formatter:(cell) => {
            const val = cell.getValue()
            if (!val) return `<span style="color:#cbd5e0">진행중</span>`
            const raw = String(val).replace("T", " ")
            const [date, time] = raw.split(" ")
            return `<div style="line-height:1.35">
                      <div>${date||""}</div>
                      <div style="color:#718096;font-size:11px">${time ? time.substring(0,5) : ""}</div>
                    </div>`
          } },
        { title:"알람<br>발생수", field:"alarm_count", width:70, hozAlign:"center",
          formatter:(cell) => {
            const n = cell.getValue() || 0
            return n > 0
              ? `<span style="color:#e53e3e;font-weight:600">${n}건</span>`
              : `<span style="color:#cbd5e0">-</span>`
          } }
      ],
      rowFormatter:(row) => {
        const el = row.getElement()
        el.style.cursor = "pointer"
        // 왼쪽 색 막대 대신 — 진행중 로트만 연한 테마색 배경 (UI 지침 7번)
        if (row.getData().status === "진행중") el.style.background = "var(--sel, #e7f1f1)"
      }
    })
    table.on("rowClick", (e, row) => {
      const lot = row.getData()
      if (expanded) {
        // ✅ 확대창은 별도 iframe이라 onSelectLot을 직접 못 부름 —
        //    로더(chatbot-loader.js)에게 부탁해서 원래 대화창으로 중계함
        window.top.postMessage({ type:"EZ_BOT_MODAL_ACTION", action:"selectLot", payload:{ lot_no: lot.lot_no, relist } }, "*")
      } else {
        onSelectLot?.(lot.lot_no, { relist })
      }
    })
    return () => table.destroy()
  }, [data, expanded])
  return (
    <div style={{ marginTop:"6px" }} ref={wrapRef}>
      <TableBar title={title} count={data?.length || 0} hint="행을 누르면 상세 조회합니다"
        extra={<Legend colors={LOT_STATUS_COLORS} />}
        onExpand={!expanded ? () => expandTable({ title, data, tableType:"lot_select", relist }) : null} />
      <div className={`ez-chat-tbl${expanded ? " is-big" : ""}`} ref={tableRef} />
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
        if (comp.type==="lot_select_table") return <LotSelectTable key={i} data={comp.data} title={comp.title} onSelectLot={onSelectLot} relist={comp.relist} />
        if (comp.type==="top_alarms_list")  return <TopAlarmsList  key={i} data={comp.data} title={comp.title} onSelectAlarm={onSelectAlarm} relist={comp.relist} />
        if (comp.type==="manual_file_list") return <ManualFileList key={i} data={comp.data} title={comp.title} pagesByFile={comp.pagesByFile} onSelectFile={onSelectFile} />
        if (comp.type==="manual_page_refs") return <ManualPageRefs key={i} data={comp.data} onSelectFile={onSelectFile} />
        if (comp.type==="manual_category_list") return <ManualCategoryList key={i} data={comp.data} title={comp.title} onSelectCategory={onSelectCategory} relist={comp.relist} />
        if (comp.type==="manual_list") return <ManualGroupedList key={i} data={comp.data} title={comp.title} onSelectCategory={onSelectCategory} onSelectFile={onSelectFile} />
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
      <span style={{ fontSize:"11pt", color:"#a0aec0" }}>혹시 이것도 궁금하신가요?</span>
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
        <div style={modalStyles.header}><span>설비 선택</span></div>
        <div style={{ padding:"20px" }}>
          {forceSelect && <p style={{ color:"#f44336", fontSize:"13px", marginBottom:"12px" }}>설비를 선택해야 챗봇을 이용할 수 있습니다.</p>}
          <FacilityListPicker facilities={facilities} selectedCode={selectedCode} onChange={setSelectedCode} />
          <div style={{ marginTop:"16px", display:"flex", alignItems:"center", gap:"8px" }}>
            <input type="checkbox" id="remember" checked={remember} onChange={e => setRemember(e.target.checked)} />
            <label htmlFor="remember" style={{ fontSize:"13px", cursor:"pointer" }}>이 설비 기억하기</label>
          </div>
        </div>
        <div style={modalStyles.footer}>
          <button style={{ ...modalStyles.closeBtn, fontWeight:"bold" }}
            onClick={handleConfirm}>확인</button>
          {!forceSelect && (
            <button style={{ ...modalStyles.closeBtn }}
              onClick={() => onSelect(null, false, true)}>닫기</button>
          )}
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
  header: { padding:"16px 20px", borderBottom:"1px solid #ddd", background:"var(--ez-point, #2c6e74)",
            color:"white", fontWeight:"bold", fontSize:"16px" },
  // 2026-12-02: 버튼은 색 없이 흰 바탕 + 검정 글씨 + 입체감. 한 줄에 들어가게 작게, 넘치면 두 줄까지
  footer: { padding:"10px 16px", borderTop:"1px solid #ddd", display:"flex", justifyContent:"flex-end", alignItems:"center",
            gap:"6px", flexWrap:"wrap" },
  closeBtn: { ...RAISED_BTN, padding:"6px 12px", fontSize:"13px" }
}

// =============================================
// ✅ 설비 리스트 선택 — 잘리는 네이티브 <select> 대신 스크롤 가능한 목록으로
//    (기존 설비선택 팝업과 동일한 방식, 새 대화방/설정 화면에서 재사용)
// =============================================
function FacilityListPicker({ facilities, selectedCode, onChange }) {
  return (
    <div style={{
      display:"grid", gridTemplateColumns:"repeat(3, 1fr)", gap:"8px",
      maxHeight:"260px", overflowY:"auto", padding:"2px"
    }}>
      {facilities.map(f => (
        <div key={f.fac_code} onClick={() => onChange(f.fac_code)}
          style={{ padding:"12px 8px",
            border:`2px solid ${selectedCode===f.fac_code ? "var(--ez-point, #2c6e74)":"#ddd"}`,
            borderRadius:"8px", cursor:"pointer", textAlign:"center",
            background: selectedCode===f.fac_code ? "var(--ez-sel, #e7f1f1)":"#fff",
            fontSize:"13px", fontWeight: selectedCode===f.fac_code ? "bold":"normal",
            display:"flex", alignItems:"center", justifyContent:"center",
            minHeight:"44px", lineHeight:"1.3", wordBreak:"keep-all" }}>
          {f.fac_name}
        </div>
      ))}
    </div>
  )
}

// =============================================
// ✅ 새 대화방 만들기 — 같은 설비라도 이름만 다르면 여러 개 생성 가능
// =============================================
// =============================================
// ✅ LOT/제품정보 조회 — 기간(7일전~내일, 07시 기준) + 제품명/LOT 부분일치 검색.
//    필터 바뀔 때마다 자동으로(살짝 디바운스) 재조회하고, 결과를 바로 아래
//    테이블로 보여줌. 행 더블클릭하면 그 LOT로 조회됨(실수로 한 번 클릭했다가
//    바로 선택되는 걸 막기 위해 일부러 더블클릭으로 함).
// =============================================
function LotSearchModal({ sessionId, onSelectLot, onCancel, expanded = false }) {
  // ⚠️ toISOString()은 UTC로 변환해서, 한국(UTC+9) 새벽 시간대엔 날짜가 하루
  //    밀리는 버그가 있었음(실제로 확인됨) — 로컬 날짜 그대로 포맷하도록 수정
  const fmt = (d) => {
    const y = d.getFullYear()
    const m = String(d.getMonth() + 1).padStart(2, "0")
    const day = String(d.getDate()).padStart(2, "0")
    return `${y}-${m}-${day}`
  }

  // ✅ 기본값은 "오늘" 하루 — 7일전~내일 같은 강제 제한은 없앰(자유롭게 날짜 선택 가능)
  const today = fmt(new Date())

  const [dateFrom, setDateFrom] = useState(today)
  const [dateTo, setDateTo] = useState(today)
  const [productLike, setProductLike] = useState("")
  const [lotLike, setLotLike] = useState("")
  const [results, setResults] = useState([])
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState(null)

  const tableRef = useRef(null)
  const debounceRef = useRef(null)

  const runSearch = async () => {
    setSearching(true)
    setSearchError(null)
    try {
      const res = await axios.post(`${API_URL}/api/chat/lot/search`, {
        session_id: sessionId, date_from: dateFrom, date_to: dateTo,
        product_like: productLike.trim() || undefined,
        lot_like: lotLike.trim() || undefined
      })
      if (res.data.error) { setSearchError(res.data.message); setResults([]); return }
      setResults(res.data.lots || [])
    } catch (e) {
      console.error("LOT 검색 실패", e)
      setSearchError("조회 중 오류가 발생했습니다.")
      setResults([])
    } finally {
      setSearching(false)
    }
  }

  // ✅ 필터가 바뀌면 자동으로(400ms 디바운스) 재조회 — 타이핑마다 매번 요청 안 나가게
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(runSearch, 400)
    return () => clearTimeout(debounceRef.current)
  }, [dateFrom, dateTo, productLike, lotLike])

  // ✅ 결과 테이블 — 더블클릭해야 그 LOT로 선택됨
  useEffect(() => {
    if (!tableRef.current) return
    const table = new Tabulator(tableRef.current, {
      data: results, layout:"fitColumns", height: expanded ? "55vh" : "260px",
      placeholder: searching ? "조회 중..." : (searchError || "조건에 맞는 LOT가 없습니다."),
      pagination:"local", paginationSize:10,
      locale:true,
      langs:{ "default":{ "pagination":{ "first":"처음","prev":"이전","next":"다음","last":"마지막" } } },
      columns:[
        { title:"LOT", field:"lot_no", widthGrow:2 },
        { title:"제품명", field:"prod_code", widthGrow:2 },
        { title:"시작시간", field:"work_strt", widthGrow:1.5,
          formatter:(cell) => String(cell.getValue()||"").replace("T"," ").substring(0,16) },
        { title:"종료시간", field:"work_end", widthGrow:1.5,
          formatter:(cell) => cell.getValue() ? String(cell.getValue()).replace("T"," ").substring(0,16) : "진행중" },
      ],
      rowFormatter:(row) => { row.getElement().style.cursor = "pointer" }
    })
    table.on("rowDblClick", (e, row) => {
      onSelectLot(row.getData().lot_no, results)
    })
    return () => table.destroy()
  }, [results, searching, searchError, expanded])

  const formBody = (
    <>
      <div style={{ marginBottom:"14px", display:"flex", gap:"8px", alignItems:"flex-end", flexWrap:"wrap" }}>
        <div style={{ flex:"0 0 auto" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>시작일</label>
          <input type="date" value={dateFrom}
            onChange={e => setDateFrom(e.target.value)}
            style={{ width:"140px", padding:"6px 8px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <div style={{ flex:"0 0 auto" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>종료일</label>
          <input type="date" value={dateTo}
            onChange={e => setDateTo(e.target.value)}
            style={{ width:"140px", padding:"6px 8px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <div style={{ flex:"1 1 140px" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>제품명 (선택, 부분검색)</label>
          <input type="text" value={productLike} onChange={e => setProductLike(e.target.value)}
            placeholder="예: YCOA"
            style={{ width:"100%", padding:"6px 10px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <div style={{ flex:"1 1 140px" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>LOT (선택, 부분검색)</label>
          <input type="text" value={lotLike} onChange={e => setLotLike(e.target.value)}
            placeholder="예: 2026090"
            style={{ width:"100%", padding:"6px 10px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <button onClick={runSearch}
          style={{ ...RAISED_BTN, padding:"6px 16px", fontSize:"13px", fontWeight:"bold" }}>
          조회
        </button>
      </div>
      <div style={{ fontSize:"11px", color:"#999", marginBottom:"8px" }}>
        * 행을 더블클릭하면 선택됩니다
      </div>
      <div ref={tableRef} />
    </>
  )

  // ✅ 확대(모달) 안에서는 ModalViewer가 이미 헤더/틀을 제공하므로, 내용만 그대로 렌더
  if (expanded) {
    return <div style={{ padding:"4px 4px 20px" }}>{formBody}</div>
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxWidth:"560px" }}>
        <div style={modalStyles.header}><span>LOT/제품정보 조회</span></div>
        <div style={{ padding:"20px" }}>
          {formBody}
        </div>
        <div style={modalStyles.footer}>
          <button style={{ ...modalStyles.closeBtn }} onClick={onCancel}>닫기</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 제품/거래처 조회 — 기간(자유) + 거래처명/제품명 부분일치로 "제품"을 찾음.
//    결과 행을 더블클릭하면, 이 검색폼에서 이미 정한 시작일~종료일을 그대로
//    재사용해서 그 제품의 로트이력(생산이력)을 보여줌 — 기간을 또 물어볼 필요 없게.
// =============================================
function ProductSearchModal({ sessionId, onSelectProduct, onCancel, expanded = false }) {
  const fmt = (d) => {
    const y = d.getFullYear()
    const m = String(d.getMonth() + 1).padStart(2, "0")
    const day = String(d.getDate()).padStart(2, "0")
    return `${y}-${m}-${day}`
  }
  const today = fmt(new Date())

  const [dateFrom, setDateFrom] = useState(today)
  const [dateTo, setDateTo] = useState(today)
  const [corpLike, setCorpLike] = useState("")
  const [prodLike, setProdLike] = useState("")
  const [results, setResults] = useState([])
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState(null)

  const tableRef = useRef(null)
  const debounceRef = useRef(null)

  const runSearch = async () => {
    setSearching(true)
    setSearchError(null)
    try {
      const res = await axios.post(`${API_URL}/api/chat/product/search`, {
        session_id: sessionId, date_from: dateFrom, date_to: dateTo,
        corp_like: corpLike.trim() || undefined,
        prod_like: prodLike.trim() || undefined
      })
      if (res.data.error) { setSearchError(res.data.message); setResults([]); return }
      setResults(res.data.products || [])
    } catch (e) {
      console.error("제품 검색 실패", e)
      setSearchError("조회 중 오류가 발생했습니다.")
      setResults([])
    } finally {
      setSearching(false)
    }
  }

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(runSearch, 400)
    return () => clearTimeout(debounceRef.current)
  }, [dateFrom, dateTo, corpLike, prodLike])

  useEffect(() => {
    if (!tableRef.current) return
    const table = new Tabulator(tableRef.current, {
      data: results, layout:"fitColumns", height: expanded ? "55vh" : "260px",
      placeholder: searching ? "조회 중..." : (searchError || "조건에 맞는 제품이 없습니다."),
      pagination:"local", paginationSize:10,
      locale:true,
      langs:{ "default":{ "pagination":{ "first":"처음","prev":"이전","next":"다음","last":"마지막" } } },
      columns:[
        { title:"거래처명", field:"corp_name", widthGrow:1.5,
          formatter:(cell) => cell.getValue() || '<span style="color:#ccc;">-</span>' },
        { title:"제품명", field:"prod_name", widthGrow:1.5,
          formatter:(cell) => cell.getValue() || '<span style="color:#ccc;">-</span>' },
        { title:"제품코드", field:"prod_code", widthGrow:2 },
      ],
      rowFormatter:(row) => { row.getElement().style.cursor = "pointer" }
    })
    table.on("rowDblClick", (e, row) => {
      const d = row.getData()
      if (expanded) {
        window.top.postMessage({
          type:"EZ_BOT_MODAL_ACTION", action:"selectProduct",
          payload:{ prod_code:d.prod_code, prod_name:d.prod_name, date_from:dateFrom, date_to:dateTo }
        }, "*")
      } else {
        onSelectProduct?.({ prod_code:d.prod_code, prod_name:d.prod_name, date_from:dateFrom, date_to:dateTo })
      }
    })
    return () => table.destroy()
  }, [results, searching, searchError, expanded, dateFrom, dateTo])

  const formBody = (
    <>
      <div style={{ marginBottom:"14px", display:"flex", gap:"8px", alignItems:"flex-end", flexWrap:"wrap" }}>
        <div style={{ flex:"0 0 auto" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>시작일</label>
          <input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)}
            style={{ width:"140px", padding:"6px 8px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <div style={{ flex:"0 0 auto" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>종료일</label>
          <input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)}
            style={{ width:"140px", padding:"6px 8px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <div style={{ flex:"1 1 140px" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>거래처명 (선택, 부분검색)</label>
          <input type="text" value={corpLike} onChange={e => setCorpLike(e.target.value)}
            placeholder="예: 현대"
            style={{ width:"100%", padding:"6px 10px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <div style={{ flex:"1 1 140px" }}>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>제품명 (선택, 부분검색)</label>
          <input type="text" value={prodLike} onChange={e => setProdLike(e.target.value)}
            placeholder="예: YCOA"
            style={{ width:"100%", padding:"6px 10px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"13px" }} />
        </div>
        <button onClick={runSearch}
          style={{ ...RAISED_BTN, padding:"6px 16px", fontSize:"13px", fontWeight:"bold" }}>
          조회
        </button>
      </div>
      <div style={{ fontSize:"11px", color:"#999", marginBottom:"8px" }}>
        * 행을 더블클릭하면 그 제품의 생산이력(로트)을 위에서 지정한 기간으로 보여드려요
      </div>
      <div ref={tableRef} />
    </>
  )

  if (expanded) {
    return <div style={{ padding:"4px 4px 20px" }}>{formBody}</div>
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxWidth:"620px" }}>
        <div style={modalStyles.header}><span>제품/거래처 조회</span></div>
        <div style={{ padding:"20px" }}>
          {formBody}
        </div>
        <div style={modalStyles.footer}>
          <button style={{ ...modalStyles.closeBtn }} onClick={onCancel}>닫기</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 설비상태조회 확대 모달 — 폴더별 탭 + 태그목록(주소/코멘트/조회된값/적용할값).
//    적용(쓰기)은 권한 있는 계정에게만 입력칸+버튼이 보임(can_write).
// =============================================
function EquipmentStatusModal({ sessionId, userId, onCancel }) {
  const [folders, setFolders] = useState([])
  const [canWrite, setCanWrite] = useState(false)
  const [activeTab, setActiveTab] = useState(0)
  const [loading, setLoading] = useState(true)
  const tableRef = useRef(null)

  const load = async () => {
    setLoading(true)
    try {
      const res = await axios.get(`${API_URL}/api/chat/equipment-status/folders`, {
        params: { session_id: sessionId, user_id: userId }
      })
      if (res.data.error) { setFolders([]); setLoading(false); return }
      setFolders(res.data.folders || [])
      setCanWrite(!!res.data.can_write)
    } catch (e) {
      console.error("설비상태 폴더 조회 실패", e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [sessionId])

  const applyValue = async (tagName, value) => {
    try {
      const res = await axios.post(`${API_URL}/api/chat/equipment-status/write`, {
        session_id: sessionId, user_id: userId, tag_name: tagName, value: parseFloat(value)
      })
      if (!res.data.success) {
        alert(res.data.message || "값 적용에 실패했습니다.")
      } else {
        await load()  // 적용 후 현재값 새로고침
      }
    } catch (e) {
      console.error("값 적용 실패", e)
      alert("값 적용 중 오류가 발생했습니다.")
    }
  }

  const current = folders[activeTab] || folders[0]

  // ✅ 기존 색감(var(--ez-point, #2c6e74) 강조, #f7fafc 헤더, #e2e8f0 테두리) 그대로 유지해서 Tabulator로 전환
  useEffect(() => {
    if (!tableRef.current || !current?.tags?.length) return

    const columns = [
      { title:"주소", field:"address", width:120, hozAlign:"left" },
      { title:"코멘트", field:"comment", widthGrow:1,
        formatter:(cell) => cell.getValue() || '<span style="color:#ccc">-</span>' },
      { title:"조회된값", field:"value", width:100, hozAlign:"center",
        formatter:(cell) => `<b>${cell.getValue() ?? "-"}</b>` },
    ]
    if (canWrite) {
      columns.push({
        title:"적용할값", field:"pending_value", width:110, hozAlign:"center",
        editor:"number", headerSort:false
      })
      columns.push({
        title:"", field:"_apply", width:80, hozAlign:"center", headerSort:false,
        formatter:() => `<button style="padding:4px 12px;background:var(--ez-point, #2c6e74);font-weight:bold;color:#fff;border:none;
                                        border-radius:4px;font-size:11px;cursor:pointer;">적용</button>`,
        cellClick:(e, cell) => {
          const row = cell.getRow().getData()
          if (row.pending_value === undefined || row.pending_value === "" || row.pending_value === null) return
          applyValue(row.name, row.pending_value)
        }
      })
    }

    const table = new Tabulator(tableRef.current, {
      data: current.tags,
      layout: "fitColumns",
      height: "360px",
      columns,
      rowFormatter:(row) => {
        row.getElement().style.fontSize = "12.5px"
      }
    })
    return () => table.destroy()
  }, [current, canWrite])

  if (loading) {
    return <div style={{ padding:"30px", textAlign:"center", color:"#999" }}>불러오는 중...</div>
  }
  if (!folders.length) {
    return <div style={{ padding:"30px", textAlign:"center", color:"#999" }}>조회 가능한 폴더/태그가 없습니다.</div>
  }

  const body = (
    <>
      <div style={{ display:"flex", gap:"6px", flexWrap:"wrap", marginBottom:"14px", borderBottom:"1px solid #eee", paddingBottom:"10px" }}>
        {folders.map((f, i) => (
          <button key={f.folder_id} onClick={() => setActiveTab(i)}
            style={{ padding:"7px 16px", borderRadius:"16px", cursor:"pointer", fontSize:"13px",
                     border: activeTab===i ? "2px solid var(--ez-point, #2c6e74)" : "1px solid #ddd",
                     background: activeTab===i ? "var(--ez-sel, #e7f1f1)" : "#fff",
                     fontWeight: activeTab===i ? 600 : 400 }}>
            {f.folder_name}
          </button>
        ))}
      </div>

      <div ref={tableRef} />

      {!canWrite && (
        <div style={{ marginTop:"10px", fontSize:"11.5px", color:"#999" }}>
          * 값 적용(쓰기)은 권한이 있는 계정만 가능합니다. 지금은 조회만 가능해요.
        </div>
      )}
    </>
  )

  // ✅ 확대(모달) 안에서는 ModalViewer가 헤더/틀을 이미 제공하므로 내용만 렌더
  if (!onCancel) {
    return <div style={{ padding:"4px 4px 20px" }}>{body}</div>
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxWidth:"720px" }}>
        <div style={modalStyles.header}><span>설비상태조회</span></div>
        <div style={{ padding:"20px", overflowY:"auto" }}>{body}</div>
        <div style={modalStyles.footer}>
          <button style={{ ...modalStyles.closeBtn }} onClick={onCancel}>닫기</button>
        </div>
      </div>
    </div>
  )
}

function NewRoomModal({ facilities, roomCount, currentFacCode, onCreate, onCancel }) {
  // ✅ 기본값을 "현재 진행중인 채팅방의 설비"로 미리 선택해둠 (매번 새로 고를 필요 없게)
  const [facCode, setFacCode] = useState(currentFacCode || null)
  // ✅ 기본 이름을 "선택한 설비명 - N"으로 채워둠(수정 가능) — 굳이 안 고치고 그대로 만들기 눌러도 됨
  const [roomName, setRoomName] = useState("")
  const [nameManuallyEdited, setNameManuallyEdited] = useState(false)

  // ✅ 설비를 바꾸면(사용자가 이름을 직접 고친 적 없는 한) 기본 이름도 그 설비명으로 따라감
  useEffect(() => {
    if (nameManuallyEdited) return
    const fac = facilities.find(f => f.fac_code === facCode)
    setRoomName(`${fac?.fac_name || "새로운 대화"} - ${(roomCount||0) + 1}`)
  }, [facCode])

  const handleCreate = () => {
    if (!facCode) { alert("설비를 선택해주세요."); return }
    // 이름을 지워서 비워냈으면 undefined로 넘겨서 서버가 알아서 "채팅방 - N"으로 채번하게 둠
    onCreate(facCode, roomName.trim() || undefined)
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxWidth:"420px" }}>
        <div style={modalStyles.header}><span>새 대화창 만들기</span></div>
        <div style={{ padding:"20px" }}>
          <div style={{ marginBottom:"14px" }}>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>대화창 이름</label>
            <input
              type="text" value={roomName}
              onChange={e => { setRoomName(e.target.value); setNameManuallyEdited(true) }}
              placeholder="예: 침탄로 1호 - 오전 점검"
              style={{ width:"100%", padding:"8px 10px", border:"1px solid #ddd", borderRadius:"6px", fontSize:"14px" }}
            />
          </div>
          <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"6px" }}>설비 선택</label>
          <FacilityListPicker facilities={facilities} selectedCode={facCode} onChange={setFacCode} />
        </div>
        <div style={modalStyles.footer}>
          <button style={{ ...modalStyles.closeBtn, fontWeight:"bold" }} onClick={handleCreate}>확인</button>
          <button style={{ ...modalStyles.closeBtn }} onClick={onCancel}>닫기</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 대화이력 보기 — 대화방 목록, 클릭하면 전환, 체크박스로 다중 삭제
// =============================================
function RoomListModal({ rooms, currentRoomId, targetFac, onSwitchRoom, onCreateNew, onDeleteRooms, onRenameRoom, onClose }) {
  const [checked, setChecked] = useState([])

  const toggleCheck = (roomId) => {
    setChecked(prev => prev.includes(roomId) ? prev.filter(id => id!==roomId) : [...prev, roomId])
  }

  const handleDelete = () => {
    if (!checked.length) return
    if (!confirm(`선택한 대화창 ${checked.length}개를 삭제하시겠습니까?`)) return
    onDeleteRooms(checked)
    setChecked([])
  }

  const handleRename = (room) => {
    const newName = prompt("새 대화창 이름을 입력해주세요.", room.room_name)
    if (newName === null) return  // 취소
    const trimmed = newName.trim()
    if (!trimmed || trimmed === room.room_name) return
    onRenameRoom(room.room_id, trimmed)
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxHeight:"80vh", maxWidth:"460px" }}>
        <div style={modalStyles.header}><span>대화이력 보기</span></div>
        <div style={{ padding:"16px 20px", overflowY:"auto" }}>
          {targetFac?.fac_name && (
            <div style={{ fontSize:"12.5px", color:"var(--ez-point, #2c6e74)", background:"var(--ez-sel, #e7f1f1)",
                          borderRadius:"8px", padding:"8px 12px", marginBottom:"12px" }}>
              '{targetFac.fac_name}' 설비의 대화창이에요. 이어서 쓸 방을 고르거나, 새로 만들어주세요.
            </div>
          )}
          {!rooms.length && <div style={{ color:"#999", fontSize:"13px", textAlign:"center", padding:"20px 0" }}>아직 만든 대화창이 없습니다.</div>}
          <div style={{ display:"flex", flexDirection:"column", gap:"6px" }}>
            {rooms.map(r => (
              <div key={r.room_id}
                style={{ display:"flex", alignItems:"center", gap:"8px",
                         padding:"10px 12px", borderRadius:"8px",
                         border:`2px solid ${currentRoomId===r.room_id ? "var(--ez-point, #2c6e74)":"#eee"}`,
                         background: currentRoomId===r.room_id ? "var(--ez-sel, #e7f1f1)":"#fff" }}>
                <input type="checkbox" checked={checked.includes(r.room_id)}
                       onChange={() => toggleCheck(r.room_id)} />
                <div style={{ flex:1, cursor:"pointer" }} onClick={() => onSwitchRoom(r)}>
                  <div style={{ fontWeight:600, fontSize:"13.5px" }}>{r.room_name}</div>
                  <div style={{ fontSize:"11px", color:"#999" }}>
                    {r.fac_name || r.fac_code} · {String(r.updated_at||"").substring(0,16)}
                  </div>
                </div>
                <button onClick={() => handleRename(r)} title="이름 변경"
                  style={{ background:"none", border:"none", cursor:"pointer", fontSize:"14px", color:"#a0aec0" }}>
                  
                </button>
              </div>
            ))}
          </div>
        </div>
        <div style={modalStyles.footer}>
          {/* ✅ 여기서 기존 방을 선택해 이동하지 않는 이상, 이 버튼을 눌러야만 새 대화가 만들어짐 */}
          <button style={{ ...modalStyles.closeBtn, fontWeight:"bold", maxWidth:"100%", overflow:"hidden", textOverflow:"ellipsis" }}
                  title={targetFac?.fac_name ? `'${targetFac.fac_name}'로 새 대화` : "새 대화"}
                  onClick={() => onCreateNew?.(targetFac?.fac_code)}>
            {targetFac?.fac_name ? `'${targetFac.fac_name}'로 새 대화` : "새 대화"}
          </button>
          <button style={{ ...modalStyles.closeBtn, fontWeight:"bold" }}
                  disabled={!checked.length} onClick={handleDelete}>
            선택 삭제 ({checked.length})
          </button>
          <button style={{ ...modalStyles.closeBtn }} onClick={onClose}>닫기</button>
        </div>
      </div>
    </div>
  )
}

// =============================================
// ✅ 설정 — 설비 선택 / 테마색 변경 / 글씨크기 변경
//    (우측하단 아이콘은 관리자가 "브랜딩 관리"에서 전체 공통으로 설정하도록 이관됨)
// =============================================
// ✅ "작게/보통/크게" 라벨은 기준이 애매하다는 피드백이 있어서, 실제 수치(pt/px)를
//    슬라이더로 그대로 보여주고 그대로 저장함
const FONT_SIZE_RANGE = { min: 10, max: 18, default: 12 }   // pt
const ICON_SIZE_RANGE = { min: 36, max: 72, default: 52 }   // px(지름) — 원이라 가로=세로

function DemoScriptModal({ onClose }) {
  const [text, setText] = useState("")
  const [editMode, setEditMode] = useState(false)
  const [draft, setDraft] = useState("")
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    axios.get(`${API_URL}/api/demo-script`)
      .then(res => setText(res.data?.text || ""))
      .catch(() => setText(""))
      .finally(() => setLoading(false))
  }, [])

  const startEdit = () => { setDraft(text); setEditMode(true) }

  const save = () => {
    axios.post(`${API_URL}/api/demo-script`, { text: draft })
      .then(() => { setText(draft); setEditMode(false) })
      .catch(() => alert("저장에 실패했습니다."))
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxHeight:"85vh", maxWidth:"520px" }}>
        <div style={{ ...modalStyles.header, display:"flex", justifyContent:"space-between", alignItems:"center" }}>
          <span>시연 테스트 시나리오</span>
          <button onClick={onClose}
            style={{ background:"rgba(255,255,255,0.2)", border:"none", color:"#fff",
                     borderRadius:"50%", width:"26px", height:"26px", cursor:"pointer" }}>×</button>
        </div>
        <div style={{ padding:"16px 20px", overflowY:"auto" }}>
          {loading ? (
            <div style={{ color:"#999", fontSize:"13px" }}>불러오는 중...</div>
          ) : editMode ? (
            <textarea
              value={draft}
              onChange={e => setDraft(e.target.value)}
              placeholder={"예시:\n1. 최근 생산현황이 궁금하신가요?\n  - 2번째 행 선택\n  - 온도트렌드, 알람, 반복알람(확대해서 매뉴얼까지 확인)\n  - \"질문영역 전환\" 클릭\n\n2. 부품매뉴얼이 궁금하신가요?\n  - 기록계\n  - 설정방법 알려줘"}
              style={{ width:"100%", minHeight:"360px", padding:"10px", fontSize:"13px",
                       border:"1px solid #e0e0e0", borderRadius:"8px", fontFamily:"inherit",
                       resize:"vertical", boxSizing:"border-box", lineHeight:1.6 }}
            />
          ) : text ? (
            <div style={{ whiteSpace:"pre-wrap", fontSize:"13px", lineHeight:1.7, color:"#333" }}>{text}</div>
          ) : (
            <div style={{ color:"#999", fontSize:"13px" }}>
              아직 작성된 시나리오가 없습니다. "수정"을 눌러 작성해주세요.
            </div>
          )}
        </div>
        <div style={{ padding:"12px 20px", borderTop:"1px solid #eee",
                       display:"flex", justifyContent:"flex-end", gap:"8px" }}>
          {editMode ? (
            <>
              <button onClick={() => setEditMode(false)}
                style={{ padding:"7px 16px", borderRadius:"6px", border:"1px solid #ddd",
                         background:"#fff", cursor:"pointer", fontSize:"13px" }}>취소</button>
              <button onClick={save}
                style={{ ...RAISED_BTN, padding:"6px 16px", fontSize:"13px", fontWeight:"bold" }}>저장</button>
            </>
          ) : (
            <button onClick={startEdit}
              style={{ padding:"7px 16px", borderRadius:"6px", border:"1px solid #ddd",
                       background:"#fff", cursor:"pointer", fontSize:"13px" }}>수정</button>
          )}
          {/* 우측 하단 닫기는 항상 (2026-12-16) — 위 '취소'는 편집만 끝낸다 */}
          <button onClick={onClose} style={{ ...RAISED_BTN, padding:"6px 16px", fontSize:"13px" }}>닫기</button>
        </div>
      </div>
    </div>
  )
}


// =============================================
// ✅ 알림(설비알람·기준정보알람·경도값알람) 목록 / 이력 모달 (2026-12-02)
//    표 하나에 같은 열. 위젯 폭(420~520px)에 맞게 작은 글씨, 내용은 두 줄까지.
// =============================================
// 2026-12-07: 구분 5가지(설비알람·경도·온도·CP·속도) 고정 순서. 예전 STANDARD(기준정보)는 데이터에 있을 때만 보인다.
//   모르는 코드는 알림의 categoryLabel로 보여 주고 맨 뒤에 붙인다.
const NOTICE_CAT_BASE = [
  { code:"EQUIP",    label:"설비알람" },
  { code:"HARDNESS", label:"경도" },
  { code:"TEMP",     label:"온도" },
  { code:"CP",       label:"CP" },
  { code:"SPEED",    label:"속도" },
]
const NOTICE_CAT_LABEL = { EQUIP:"설비알람", HARDNESS:"경도", TEMP:"온도", CP:"CP", SPEED:"속도", STANDARD:"기준정보" }
const NOTICE_CAT_ORDER = ["EQUIP", "HARDNESS", "TEMP", "CP", "SPEED", "STANDARD"]
const noticeCatRank = (c) => { const i = NOTICE_CAT_ORDER.indexOf(c); return i < 0 ? NOTICE_CAT_ORDER.length : i }
const noticeCatLabel = (n) => NOTICE_CAT_LABEL[n.category] || n.categoryLabel || n.category || ""
// 필터 단추/선택 목록 — [전체] + 기본 5개 + (있으면) STANDARD·모르는 코드
const noticeCatsFor = (list) => {
  const cats = [{ code:"", label:"전체" }, ...NOTICE_CAT_BASE]
  const extra = []
  for (const n of list || []) {
    if (!n?.category || NOTICE_CAT_BASE.some(c => c.code === n.category) || extra.some(c => c.code === n.category)) continue
    extra.push({ code:n.category, label:noticeCatLabel(n) })
  }
  extra.sort((a, b) => noticeCatRank(a.code) - noticeCatRank(b.code))
  return [...cats, ...extra]
}
// 구분 순서로 묶되 같은 구분 안에서는 서버 순서 유지
const sortNoticesByCat = (list) => (list || []).map((n, i) => [n, i])
  .sort((a, b) => (noticeCatRank(a[0].category) - noticeCatRank(b[0].category)) || (a[1] - b[1])).map(x => x[0])
const noticeSummaryText = (list) => {
  const counts = {}
  for (const n of list || []) { const l = noticeCatLabel(n); counts[l] = (counts[l] || 0) + 1 }
  const labels = [...new Set(sortNoticesByCat(list).map(noticeCatLabel))]
  return labels.map(l => `${l} ${counts[l]}`).join(" · ")
}
const NOTICE_STATUS_LABEL = { OPEN:"발생", RESOLVED:"완료", ACKED:"조치완료" }

const noticeTime = (iso) => {
  if (!iso) return ""
  const d = new Date(iso)
  if (isNaN(d)) return String(iso)
  const p = (n) => String(n).padStart(2, "0")
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}
const noticeElapsed = (fromIso, toIso) => {
  if (!fromIso) return ""
  const from = new Date(fromIso), to = toIso ? new Date(toIso) : new Date()
  if (isNaN(from) || isNaN(to)) return ""
  const min = Math.max(0, Math.floor((to - from) / 60000))
  if (min < 60) return `${min}분`
  const h = Math.floor(min / 60), m = min % 60
  if (h < 24) return m ? `${h}시간 ${m}분` : `${h}시간`
  const d = Math.floor(h / 24), hh = h % 24
  return hh ? `${d}일 ${hh}시간` : `${d}일`
}
// 구분은 "알람" 앞에서만 줄바꿈, 발생 시각은 날짜/시간 두 줄 — 좁은 위젯에서 표가 넘치지 않게
const noticeCatCell = (n) => {
  const t = noticeCatLabel(n)
  return t.endsWith("알람") && t.length > 2 ? <>{t.slice(0, -2)}<wbr />알람</> : t
}
const noticeTimeCell = (iso) => {
  const t = noticeTime(iso), i = t.indexOf(" ")
  return i > 0 ? <>{t.slice(0, i)}<br />{t.slice(i + 1)}</> : t
}
const noticeRowBg = (n) => n.level === "fault" ? "var(--alarm-bg,#fdecea)" : "#fdf6e7"
// 2026-12-03: 표 머리는 고정(sticky) — 스크롤은 표를 감싼 div 하나에서만 일어나게 한다(그 사이에 overflow:hidden 금지).
//   table-layout:fixed + colgroup 폭으로 420px 위젯에서도 가로 스크롤 없이 모든 열이 보이게.
const noticeTable = {
  wrap: { flex:"1 1 auto", minHeight:"120px", overflowY:"auto", overflowX:"hidden", padding:0 },
  table: { width:"100%", borderCollapse:"separate", borderSpacing:0, fontSize:"11px", color:"#222", tableLayout:"fixed" },
  th: { position:"sticky", top:0, background:"var(--ez-hd, #3f4a52)", color:"var(--ez-hd-t, #ffffff)", borderBottom:"1px solid #3f4a52", padding:"4px 3px",
        textAlign:"left", fontWeight:700, wordBreak:"keep-all", verticalAlign:"bottom", zIndex:2 },
  td: { borderBottom:"1px solid #e2e5e8", padding:"3px 3px", verticalAlign:"top", overflow:"hidden" },
  clamp: { display:"-webkit-box", WebkitLineClamp:2, WebkitBoxOrient:"vertical", overflow:"hidden", wordBreak:"break-all" },
  ell: { overflow:"hidden", textOverflow:"ellipsis", whiteSpace:"nowrap" },
  // 낱말 단위로 줄바꿈(긴 영문 낱말만 중간에서) + 2줄까지
  clampWord: { display:"-webkit-box", WebkitLineClamp:2, WebkitBoxOrient:"vertical", overflow:"hidden",
               wordBreak:"keep-all", overflowWrap:"anywhere" },
  btn: { ...RAISED_BTN, padding:"2px 3px", fontSize:"10.5px", display:"block", width:"100%", marginBottom:"3px",
         overflow:"hidden", textOverflow:"ellipsis" },
}
// 확대창(호스트가 띄우는 두 번째 iframe)용 — 글자를 키우고 줄 수 제한을 푼다 (2026-12-03)
const noticeTableBig = {
  ...noticeTable,
  wrap: { flex:"1 1 auto", minHeight:0, overflowY:"auto", overflowX:"auto", padding:0 },
  table: { ...noticeTable.table, fontSize:"13px" },
  th: { ...noticeTable.th, padding:"7px 8px" },
  td: { ...noticeTable.td, padding:"6px 8px" },
  clamp: { wordBreak:"keep-all", overflowWrap:"anywhere" },
  clampWord: { wordBreak:"keep-all", overflowWrap:"anywhere" },
  btn: { ...noticeTable.btn, padding:"3px 8px", fontSize:"12px", marginBottom:"4px" },
}
// 호스트에 확대창 열기 요청 — 같은 출처면 직접 호출, 아니면 postMessage (TempChart와 같은 경로)
const openHostModal = (payload) => {
  try {
    if (window.top && typeof window.top.__ezBotHandleModal === 'function') window.top.__ezBotHandleModal(payload)
    else window.top.postMessage(payload, "*")
  } catch {
    window.top.postMessage(payload, "*")   // 다른 출처의 호스트(포털)면 직접 호출이 막힌다 — 정상 경로
  }
}
// 확대창 → 원래 대화창으로 보내는 동작 (호스트가 EZ_BOT_APPLY_MODAL_ACTION으로 중계하고 확대창은 닫는다)
const postModalAction = (action, payload) => window.top.postMessage({ type:"EZ_BOT_MODAL_ACTION", action, payload }, "*")

// 알림 목록/이력 공통 열 폭 — 내용 열이 남는 폭을 가져간다
const NoticeCols = ({ action, big }) => (
  <colgroup>
    <col style={{ width: big ? "96px" : "48px" }} />{/* 구분 */}
    <col style={{ width: big ? "20%" : "19%" }} />{/* 항목 */}
    <col />{/* 내용 */}
    <col style={{ width: big ? "64px" : "44px" }} />{/* 발생 시각 */}
    <col style={{ width: big ? "84px" : "42px" }} />{/* 경과 */}
    <col style={{ width: action ? (big ? "64px" : "42px") : (big ? "220px" : "72px") }} />{/* 상태 */}
    {action && <col style={{ width: big ? "128px" : "78px" }} />}{/* 조치 */}
  </colgroup>
)

// ✅ PLC 입출력 — 발생 중 이상 / 주소 검색 후보를 표로 (2026-12-03). 머리 고정, 몸통만 스크롤(최대 320px)
//    행(또는 [점검])을 누르면 예전 후보 버튼과 같은 onPick(item) — 대화창에서 바로 진단
// 2026-12-15: 대화창 안 표 글자를 키우고(11→13px) 긴 이름(코멘트)은 한 줄 "…" + 마우스를 올리면 전체.
//   [확대]는 표 오른쪽 위 — 호스트(EZ BOT 화면)가 있으면 화면 가운데 확대창, 위젯만 열었으면 위젯 안 가운데 창
const plcTableSmall = {
  ...noticeTable,
  table: { ...noticeTable.table, fontSize:"13px" },
  th: { ...noticeTable.th, padding:"6px 5px" },
  td: { ...noticeTable.td, padding:"5px 5px", verticalAlign:"middle" },
}
function PlcCandidateTable({ items, onPick, disabled, expanded, onExpand }) {
  const T = expanded ? noticeTableBig : plcTableSmall
  const fs = expanded ? "12px" : "12px"
  // /plc/active 결과 — 2026-12-08부터 켜진 출력·비트(kindText 있음). 예전 이상 신호 목록(언제부터·막는 출력)도 그대로 그린다
  const onList = items.some(it => it.kindText !== undefined)
  const active = !onList && items.some(it => it.sinceText !== undefined || it.blocks !== undefined)
  const multiPlc = new Set(items.map(it => it.plcCode || "")).size > 1
  const showPlc = (active || onList) && multiPlc
  const nameOf = (it) => it.comment || String(it.label || "").split(" · ")[0] || it.device
  const rowBg = (it) => it.status?.level === "fault" ? "var(--alarm-bg,#fdecea)" : it.status?.level === "watch" ? "#fdf6e7" : "#fff"
  const stateOf = (it) => !it.status || it.status.level === "unknown" ? "-" : (it.status.mark || it.status.text)
  const blockText = (it) => {
    const b = it.blocks || []
    if (!b.length) return "-"
    if (expanded) return b.length > 3 ? `${b.slice(0, 3).map(x => x.label).join(", ")} 외 ${b.length - 3}곳` : b.map(x => x.label).join(", ")
    return b.length === 1 ? b[0].label : `${b.length}곳`
  }
  const blockTitle = (it) => (it.blocks || []).map(b => b.label).join("\n")
  // 2026-12-31: 켜진 출력·비트 목록은 [이상신호] → [정상신호] 칸으로 나눈다 (서버 section)
  const sectioned = onList && items.some(it => it.section !== undefined)
  const faultItems = sectioned ? items.filter(it => it.section === "fault") : []
  const rows = sectioned
    ? [{ sep:"fault", empty:!faultItems.length }, ...faultItems, { sep:"normal", empty:faultItems.length === items.length },
       ...items.filter(it => it.section !== "fault")]
    : items
  const nCols = 4 + (showPlc ? 1 : 0) + (active ? 2 : 0) + (onList ? 1 : 0) + (!active && !onList ? 1 : 0)
  const W = expanded
    ? { st:"56px", plc:"130px", dev:"84px", since:"150px", block:"30%", judge:"220px", btn:"64px", kind:"56px" }
    : { st:"42px", plc:"64px",  dev:"62px", since:"70px",  block:"64px", judge:"84px",  btn:"48px", kind:"42px" }
  const table = (
    <div style={expanded
          ? { flex:"1 1 auto", minHeight:0, overflow:"auto", border:"1px solid #c9d8da", borderRadius:"4px", background:"#fff" }
          : { marginTop:"2px", maxHeight:"340px", overflowY:"auto", overflowX:"hidden",
              border:"1px solid #c9d8da", borderRadius:"4px", background:"#fff" }}>
      <table style={T.table}>
        <colgroup>
          <col style={{ width:W.st }} />
          {showPlc && <col style={{ width:W.plc }} />}
          <col style={{ width:W.dev }} />
          <col />
          {active && <col style={{ width:W.since }} />}
          {active && <col style={{ width:W.block }} />}
          {onList && <col style={{ width:W.kind }} />}
          {!active && !onList && <col style={{ width:W.judge }} />}
          <col style={{ width:W.btn }} />
        </colgroup>
        <thead>
          <tr>
            <th style={T.th}>상태</th>
            {showPlc && <th style={T.th}>PLC</th>}
            <th style={T.th}>주소</th>
            <th style={T.th}>이름</th>
            {active && <th style={T.th} title="언제부터">언제부터</th>}
            {active && <th style={T.th} title="막는 출력">막는 출력</th>}
            {onList && <th style={T.th}>구분</th>}
            {!active && !onList && <th style={T.th}>판정</th>}
            <th style={T.th}></th>
          </tr>
        </thead>
        <tbody>
          {rows.map(it => it.sep ? (
            // 2026-12-31: 이상신호 / 정상신호 칸 구분 — 표 전체 너비로 병합한 한 줄
            <tr key={`sep-${it.sep}`}>
              <td colSpan={nCols} style={{ ...T.td, background:"#eef1f4", fontWeight:700, color:"#222", textAlign:"left" }}>
                {it.sep === "fault" ? "이상신호" : "정상신호"}{it.empty ? " — 없음" : ""}
              </td>
            </tr>
          ) : (
            <tr key={`${it.plcCode || ""}:${it.device}`} onClick={() => !disabled && onPick(it)}
                style={{ background:rowBg(it), cursor: disabled ? "default" : "pointer" }}
                title={(it.status ? `지금 상태: ${it.status.text}\n` : "") + (it.hasLadder ? "PLC 값을 읽어 판정 결과와 이상 조건을 보여 줍니다" : "래더에서 출력으로 쓰이지 않는 주소입니다")}>
              <td style={{ ...T.td, ...T.ell, fontWeight:700 }} title={it.status?.text || ""}>{stateOf(it)}</td>
              {showPlc && <td style={{ ...T.td, ...T.ell }} title={it.plcName || it.plcCode}>{it.plcName || it.plcCode}</td>}
              <td style={{ ...T.td, ...T.ell, fontFamily:"Consolas, 'Courier New', monospace" }} title={it.device}>{it.device}</td>
              <td style={{ ...T.td, ...(expanded ? {} : T.ell) }} title={nameOf(it)}>
                {expanded ? <div style={T.clampWord}>{nameOf(it)}</div> : nameOf(it)}</td>
              {active && <td style={T.td}><div style={T.clampWord} title={it.sinceText || ""}>{it.sinceText || "-"}</div></td>}
              {active && <td style={T.td}><div style={T.clampWord} title={blockTitle(it)}>{blockText(it)}</div></td>}
              {onList && <td style={{ ...T.td, ...T.ell }}>{it.kindText}</td>}
              {!active && !onList && <td style={{ ...T.td, ...(expanded ? {} : T.ell) }} title={it.status?.text || ""}>
                {expanded ? <div style={T.clampWord}>{it.status?.text || "-"}{it.hasLadder ? "" : " · 조건 없음"}</div>
                  : <>{it.status?.text || "-"}{it.hasLadder ? "" : " · 조건 없음"}</>}</td>}
              <td style={{ ...T.td, padding:"2px" }}>
                <button disabled={disabled} onClick={e => { e.stopPropagation(); onPick(it) }}
                  style={{ ...RAISED_BTN, padding: expanded ? "3px 6px" : "1px 3px", fontSize:fs, width:"100%" }}>점검</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
  if (expanded) return (
    <div style={{ flex:1, minHeight:0, display:"flex", flexDirection:"column", padding:"10px 12px", gap:"6px" }}>
      <div style={{ fontSize:"13px", color:"#222" }}>
        {active ? `지금 이상 상태인 입출력 신호 ${items.length}건` : `검색된 주소 ${items.length}건`} — 행을 누르면 대화창에서 점검합니다.
      </div>
      {table}
    </div>
  )
  return (
    <>
      <div style={{ display:"flex", alignItems:"center", justifyContent:"space-between", marginTop:"4px", gap:"6px" }}>
        <span style={{ fontSize:"12px", color:"#475569" }}>{items.length}건 · 행이나 [점검]을 누르면 진단합니다</span>
        {onExpand && (
          <button style={{ ...RAISED_BTN, padding:"3px 10px", fontSize:"12px", fontWeight:"bold" }}
            onClick={() => onExpand({ items, multiPlc, active })} title="표를 크게 보기">확대</button>
        )}
      </div>
      {table}
    </>
  )
}

// expanded — 확대창(ModalViewer) 안에서 겉틀 없이 몸통만 그린다. onStandard가 있으면 기준정보는 그쪽(대화창)에 맡긴다.
// onExpand(cat) — 작은 모달의 [확대]
function NoticeListModal({ facName, sessionId, userId, onOpenPlc, onStandardText, onStandard, onChanged, onHistory, onClose,
                           onExpand, expanded, initialCat }) {
  const [items, setItems]   = useState(null)   // null = 불러오는 중
  const [error, setError]   = useState("")
  const [cat, setCat]       = useState(initialCat || "")
  const [ackId, setAckId]   = useState(null)   // 메모 입력 줄을 연 알림 id
  const [ackNote, setAckNote] = useState("")
  const [busy, setBusy]     = useState(false)

  const load = () => {
    axios.get(`${API_URL}/api/chat/notices`, { params:{ session_id:sessionId, user_id:userId }, timeout:30000 })
      .then(({ data }) => {
        if (data?.error) { setError(data.message || "알림을 불러오지 못했습니다."); setItems([]) }
        else { setError(""); setItems(data.items || []) }
      })
      .catch(() => { setError("알림을 불러오지 못했습니다."); setItems([]) })
  }
  useEffect(load, [sessionId, userId])

  const list = sortNoticesByCat(items || [])
  const shown = cat ? list.filter(n => n.category === cat) : list
  const cats = noticeCatsFor(list)
  const countOf = (c) => c ? list.filter(n => n.category === c).length : list.length

  const showStandard = async (n) => {
    if (busy) return
    if (onStandard) { onStandard(n); return }
    setBusy(true)
    try {
      const { data } = await axios.get(`${API_URL}/api/chat/notices/${n.id}/standard`,
        { params:{ session_id:sessionId, user_id:userId }, timeout:30000 })
      if (data?.error) { alert(data.message || "기준정보를 불러오지 못했습니다."); return }
      onStandardText(data.text || "")
      onClose()
    } catch (e) {
      console.error("기준정보 조회 실패", e)
      alert("기준정보를 불러오지 못했습니다.")
    } finally { setBusy(false) }
  }

  const submitAck = async (n) => {
    if (busy) return
    setBusy(true)
    try {
      const { data } = await axios.post(`${API_URL}/api/chat/notices/${n.id}/ack`,
        { session_id:sessionId, user_id:userId, note:ackNote.trim() }, { timeout:30000 })
      if (data?.error || !data?.ok) { alert(data?.message || "조치완료를 저장하지 못했습니다."); return }
      setItems(prev => (prev || []).filter(x => x.id !== n.id))
      setAckId(null); setAckNote("")
      onChanged && onChanged()
      if (expanded) load()
    } catch (e) {
      console.error("조치완료 실패", e)
      alert("조치완료를 저장하지 못했습니다.")
    } finally { setBusy(false) }
  }

  const T = expanded ? noticeTableBig : noticeTable
  const inner = (
      <>
        <div style={{ padding: expanded ? "10px 12px 8px" : "8px 10px 6px", display:"flex", gap:"4px", flexWrap:"wrap", alignItems:"center", borderBottom:"1px solid #e2e5e8" }}>
          {expanded && <span style={{ fontWeight:700, fontSize:"13px", color:"#222", marginRight:"6px" }}>알림 목록</span>}
          {cats.map(c => (
            <button key={c.code || "all"} onClick={() => setCat(c.code)}
              style={{ ...RAISED_BTN, padding: expanded ? "4px 10px" : "3px 8px", fontSize: expanded ? "12px" : "11px",
                       fontWeight: cat === c.code ? 700 : 400,
                       ...(cat === c.code ? { boxShadow:"inset 0 1px 2px rgba(0,0,0,.2)", background:"#eef0f2" } : {}) }}>
              {c.label} {countOf(c.code)}
            </button>
          ))}
        </div>
        <div style={T.wrap}>
          {items === null ? (
            <div style={{ padding:"20px", fontSize:"12px", color:"#555" }}>불러오는 중…</div>
          ) : error ? (
            <div style={{ padding:"20px", fontSize:"12px", color:"#222" }}>{error}</div>
          ) : shown.length === 0 ? (
            <div style={{ padding:"20px", fontSize:"12px", color:"#555" }}>표시할 알림이 없습니다.</div>
          ) : (
            <table style={T.table}>
              <NoticeCols action big={expanded} />
              <thead>
                <tr>
                  <th style={T.th}>구분</th><th style={T.th}>항목</th><th style={T.th}>내용</th>
                  <th style={T.th} title="발생 시각">발생 시각</th><th style={T.th}>경과</th><th style={T.th}>상태</th><th style={T.th}>조치</th>
                </tr>
              </thead>
              <tbody>
                {shown.map(n => {
                  const plcOk = n.category === "EQUIP" && n.plcCode && n.device
                  const plcItem = { label:n.item, plcCode:n.plcCode, device:n.device }
                  return (
                    <Fragment key={n.id}>
                      <tr style={{ background:noticeRowBg(n) }}>
                        <td style={{ ...T.td, wordBreak:"keep-all" }}>{noticeCatCell(n)}</td>
                        <td style={T.td}><div style={T.clampWord} title={(n.test ? "[테스트] " : "") + (n.item || "")}>{n.test ? "[테스트] " : ""}{n.item}</div></td>
                        <td style={T.td}><div style={{ ...T.clampWord, whiteSpace:"pre-line" }} title={n.content}>{n.content}</div></td>
                        <td style={{ ...T.td, whiteSpace:"nowrap" }}>{noticeTimeCell(n.occurredAt)}</td>
                        <td style={{ ...T.td, wordBreak:"keep-all" }}>{noticeElapsed(n.occurredAt)}</td>
                        <td style={{ ...T.td, wordBreak:"keep-all" }}>{n.levelLabel || n.statusLabel}</td>
                        <td style={{ ...T.td, padding:"3px 2px" }}>
                          {plcOk && <button style={T.btn} onClick={() => onOpenPlc(plcItem, true)}>차근차근 점검</button>}
                          {plcOk && <button style={T.btn} onClick={() => onOpenPlc(plcItem, false)}>래더 보기</button>}
                          {n.category !== "EQUIP" &&
                            <button style={T.btn} disabled={busy} onClick={() => showStandard(n)}>기준정보 확인</button>}
                          <button style={{ ...T.btn, marginBottom:0 }} disabled={busy}
                            onClick={() => { setAckId(ackId === n.id ? null : n.id); setAckNote("") }}>조치완료</button>
                        </td>
                      </tr>
                      {ackId === n.id && (
                        <tr style={{ background:"#fff" }}>
                          <td colSpan={7} style={{ ...T.td, padding:"5px 4px" }}>
                            <div style={{ display:"flex", gap:"4px", alignItems:"center" }}>
                              <span style={{ whiteSpace:"nowrap" }}>조치 메모</span>
                              <input autoFocus value={ackNote} onChange={e => setAckNote(e.target.value)} maxLength={500}
                                onKeyDown={e => { if (e.key === "Enter") submitAck(n); if (e.key === "Escape") setAckId(null) }}
                                placeholder="(선택) 조치 내용"
                                style={{ flex:1, minWidth:0, fontSize:"11px", padding:"3px 5px", border:"1px solid #c3c8ce", borderRadius:"2px" }} />
                              <button style={{ ...RAISED_BTN, padding:"2px 8px", fontSize:"11px", fontWeight:700 }} disabled={busy}
                                onClick={() => submitAck(n)}>저장</button>
                              <button style={{ ...RAISED_BTN, padding:"2px 8px", fontSize:"11px" }}
                                onClick={() => setAckId(null)}>취소</button>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
        <div style={{ ...modalStyles.footer, padding:"8px 12px" }}>
          {onExpand && <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px", fontWeight:700 }} onClick={() => onExpand(cat)}>확대</button>}
          <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px" }} onClick={load}>새로고침</button>
          <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px" }} onClick={onHistory}>이력</button>
          <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px" }} onClick={onClose}>닫기</button>
        </div>
      </>
  )
  if (expanded) return <div style={{ flex:1, minHeight:0, display:"flex", flexDirection:"column" }}>{inner}</div>
  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, width:"98vw", maxWidth:"760px", height:"auto", maxHeight:"92vh", borderRadius:"8px" }}>
        <div style={{ ...modalStyles.header, padding:"10px 14px", fontSize:"14px" }}>알림 목록 — {facName || ""}</div>
        {inner}
      </div>
    </div>
  )
}

function NoticeHistoryModal({ facName, sessionId, userId, onClose, onExpand, onList, expanded, initialFilter }) {
  const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
  const today = new Date()
  const f0 = initialFilter || {}
  const [dateFrom, setDateFrom] = useState(f0.dateFrom || ymd(new Date(today.getTime() - 7 * 86400000)))
  const [dateTo, setDateTo]     = useState(f0.dateTo || ymd(today))
  const [cat, setCat]           = useState(f0.cat || "")
  const [status, setStatus]     = useState(f0.status || "")
  const [items, setItems]       = useState(null)
  const [error, setError]       = useState("")
  const [loadingH, setLoadingH] = useState(false)

  const search = () => {
    setLoadingH(true)
    const params = { session_id:sessionId, user_id:userId, date_from:dateFrom, date_to:dateTo }
    if (cat) params.category = cat
    if (status) params.status = status
    axios.get(`${API_URL}/api/chat/notices/history`, { params, timeout:30000 })
      .then(({ data }) => {
        if (data?.error) { setError(data.message || "이력을 불러오지 못했습니다."); setItems([]) }
        else { setError(""); setItems(data.items || []) }
      })
      .catch(() => { setError("이력을 불러오지 못했습니다."); setItems([]) })
      .finally(() => setLoadingH(false))
  }
  useEffect(search, [sessionId, userId])   // 처음 열 때 기본 기간으로 한 번 조회

  const statusText = (n) => {
    const base = n.statusLabel || NOTICE_STATUS_LABEL[n.status] || n.status
    if (n.status === "ACKED")
      return [base, n.ackedBy, noticeTime(n.ackedAt), n.ackNote].filter(Boolean).join(" · ")
    if (n.status === "RESOLVED") return [base, noticeTime(n.resolvedAt)].filter(Boolean).join(" · ")
    return base
  }

  const T = expanded ? noticeTableBig : noticeTable
  const ctl = { fontSize: expanded ? "12px" : "11px", padding: expanded ? "3px 6px" : "2px 4px", border:"1px solid #c3c8ce", borderRadius:"2px", background:"#fff", color:"#222" }
  const inner = (
      <>
        <div style={{ padding: expanded ? "10px 12px" : "8px 10px", display:"flex", gap:"4px", flexWrap:"wrap", alignItems:"center", borderBottom:"1px solid #e2e5e8", fontSize: expanded ? "12px" : "11px" }}>
          {expanded && <span style={{ fontWeight:700, fontSize:"13px", color:"#222", marginRight:"6px" }}>알림 이력</span>}
          <input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} style={ctl} />
          <span>~</span>
          <input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} style={ctl} />
          <select value={cat} onChange={e => setCat(e.target.value)} style={ctl}>
            {noticeCatsFor([...(items || []), ...(cat && !NOTICE_CAT_BASE.some(c => c.code === cat) ? [{ category:cat }] : [])])
              .map(c => <option key={c.code || "all"} value={c.code}>{c.label}</option>)}
          </select>
          <select value={status} onChange={e => setStatus(e.target.value)} style={ctl}>
            <option value="">전체 상태</option>
            <option value="OPEN">발생</option>
            <option value="RESOLVED">완료</option>
            <option value="ACKED">조치완료</option>
          </select>
          <button style={{ ...RAISED_BTN, padding:"3px 10px", fontSize:"11px", fontWeight:700 }} disabled={loadingH} onClick={search}>조회</button>
        </div>
        <div style={T.wrap}>
          {items === null || loadingH ? (
            <div style={{ padding:"20px", fontSize:"12px", color:"#555" }}>불러오는 중…</div>
          ) : error ? (
            <div style={{ padding:"20px", fontSize:"12px", color:"#222" }}>{error}</div>
          ) : items.length === 0 ? (
            <div style={{ padding:"20px", fontSize:"12px", color:"#555" }}>조회된 알림이 없습니다.</div>
          ) : (
            <table style={T.table}>
              <NoticeCols big={expanded} />
              <thead>
                <tr>
                  <th style={T.th}>구분</th><th style={T.th}>항목</th><th style={T.th}>내용</th>
                  <th style={T.th} title="발생 시각">발생 시각</th><th style={T.th}>경과</th><th style={T.th}>상태</th>
                </tr>
              </thead>
              <tbody>
                {items.map(n => (
                  <tr key={n.id} style={{ background: n.status === "OPEN" ? noticeRowBg(n) : "#fff" }}>
                    <td style={{ ...T.td, wordBreak:"keep-all" }}>{noticeCatCell(n)}</td>
                    <td style={T.td}><div style={T.clampWord} title={(n.test ? "[테스트] " : "") + (n.item || "")}>{n.test ? "[테스트] " : ""}{n.item}</div></td>
                    <td style={T.td}><div style={{ ...T.clampWord, whiteSpace:"pre-line" }} title={n.content}>{n.content}</div></td>
                    <td style={{ ...T.td, whiteSpace:"nowrap" }}>{noticeTimeCell(n.occurredAt)}</td>
                    <td style={{ ...T.td, wordBreak:"keep-all" }}>{noticeElapsed(n.occurredAt, n.resolvedAt || n.ackedAt)}</td>
                    <td style={T.td}><div style={T.clampWord} title={statusText(n)}>{n.status === "OPEN" && n.levelLabel ? n.levelLabel : statusText(n)}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div style={{ ...modalStyles.footer, padding:"8px 12px" }}>
          <span style={{ flex:1, fontSize:"11px", color:"#555" }}>{items ? `${items.length}건` : ""}</span>
          {onExpand && <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px", fontWeight:700 }}
            onClick={() => onExpand({ dateFrom, dateTo, cat, status })}>확대</button>}
          {onList && <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px" }} onClick={onList}>목록</button>}
          <button style={{ ...modalStyles.closeBtn, padding:"4px 10px", fontSize:"12px" }} onClick={onClose}>닫기</button>
        </div>
      </>
  )
  if (expanded) return <div style={{ flex:1, minHeight:0, display:"flex", flexDirection:"column" }}>{inner}</div>
  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, width:"98vw", maxWidth:"760px", height:"auto", maxHeight:"92vh", borderRadius:"8px" }}>
        <div style={{ ...modalStyles.header, padding:"10px 14px", fontSize:"14px" }}>알림 이력 — {facName || ""}</div>
        {inner}
      </div>
    </div>
  )
}

// 확대창의 알림 목록/이력 — 둘 사이를 창 안에서 오간다. 차근차근 점검·래더 보기·기준정보는 대화창에 맡긴다(창은 닫힘).
//   조치완료는 창 안에서 바로 저장하고 목록을 다시 읽는다(대화창 배너는 60초 주기 조회로 따라온다).
function NoticeViewer({ initial, data }) {
  const [mode, setMode] = useState(initial)
  const close = () => window.top.postMessage({ type:"EZ_BOT_CLOSE_MODAL" }, "*")
  const common = { facName:data.facName, sessionId:data.sessionId, userId:data.userId, expanded:true }
  return mode === "history"
    ? <NoticeHistoryModal {...common} initialFilter={initial === "history" ? data.filter : null} onClose={close} onList={() => setMode("list")} />
    : <NoticeListModal {...common} initialCat={initial === "list" ? (data.filter || "") : ""} onClose={close} onHistory={() => setMode("history")}
        onOpenPlc={(item, guide) => postModalAction("notice_plc", { item, guide })}
        onStandard={(n) => postModalAction("notice_standard", { id:n.id })} />
}

// =============================================
// ✅ 새 알람 — 위젯 가운데 알림창 (2026-12-07)
//    60초 배너 조회에서 처음 보는 알림 id가 나오면 띄운다. 구분 순서(설비알람·경도·온도·CP·속도)로 묶고,
//    묶음 머리는 스크롤해도 위에 붙어 있다. 설비알람 행을 누르면 [차근차근 점검]/[래더 보기].
// =============================================
const NOTICE_SEEN_MAX = 500
const noticeSeenKey = (userId, facCode) => `ezbot_seen_notices:${userId}:${facCode}`
const readSeenNotices = (key) => {
  try { const v = JSON.parse(localStorage.getItem(key)); return Array.isArray(v) ? v.map(String) : null } catch { return null }
}
const markNoticesSeen = (key, ids) => {
  try {
    const prev = readSeenNotices(key) || []
    const add = ids.map(String).filter(id => !prev.includes(id))
    localStorage.setItem(key, JSON.stringify([...prev, ...add].slice(-NOTICE_SEEN_MAX)))
  } catch { /* 저장소가 막힌 환경 — 이번 화면에서만 기억 */ }
}
// 2026-12-08: 같은 알림 줄이 예상(warning) → 발생(fault)으로 바뀌면 다시 띄운다 — 본 표시는 "id"(예상까지 봄) / "id:F"(발생까지 봄)
//   예전에 저장된 숫자 id 는 "예상까지 봄"으로 읽힌다. 발생을 본 뒤 예상으로 내려가는 것은 다시 띄우지 않는다.
const noticeToken = (n) => (n.level === "fault" ? `${n.id}:F` : String(n.id))
const isNoticeSeen = (seen, n) => seen.includes(`${n.id}:F`) || (n.level !== "fault" && seen.includes(String(n.id)))
const hhmm = (iso) => {
  const d = new Date(iso)
  if (!iso || isNaN(d)) return ""
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`
}

function NoticeAlertModal({ facName, items, onList, onConfirm, onOpenPlc }) {
  const [openId, setOpenId] = useState(null)   // [차근차근 점검]을 펼친 설비알람 행
  const groups = []
  for (const n of sortNoticesByCat(items)) {
    const label = noticeCatLabel(n)
    const g = groups[groups.length - 1]
    if (g && g.label === label) g.items.push(n)
    else groups.push({ label, items:[n] })
  }
  const btn = { ...RAISED_BTN, padding:"5px 14px", fontSize:"12.5px" }
  const smallBtn = { ...RAISED_BTN, padding:"2px 8px", fontSize:"11px" }
  return (
    <div style={{ ...modalStyles.overlay, background:"rgba(0,0,0,0.45)" }} role="alertdialog" aria-modal="true" aria-label="알람 발생">
      <div style={{ ...modalStyles.container, width:"92vw", maxWidth:"520px", height:"auto", maxHeight:"84vh", borderRadius:"8px",
                    boxShadow:"0 8px 28px rgba(0,0,0,.35)" }}>
        <div style={{ ...modalStyles.header, padding:"10px 14px", fontSize:"14px" }}>알람 발생 — {facName || ""}</div>
        <div style={{ padding:"6px 12px", fontSize:"12px", color:"#222", borderBottom:"1px solid #e2e5e8" }}>
          새 알림 {items.length}건{items.some(n => n.category === "EQUIP" && n.plcCode && n.device) ? " — 설비알람 행을 누르면 점검할 수 있습니다." : ""}
        </div>
        <div style={{ flex:"1 1 auto", minHeight:"80px", maxHeight:"340px", overflowY:"auto", overflowX:"hidden" }}>
          {groups.map(g => (
            <div key={g.label}>
              <div style={{ position:"sticky", top:0, zIndex:2, background:"var(--ez-hd, #3f4a52)", color:"var(--ez-hd-t, #ffffff)", fontWeight:700,
                            fontSize:"12px", padding:"4px 10px", borderBottom:"1px solid #3f4a52" }}>
                {g.label} {g.items.length}건
              </div>
              {g.items.map(n => {
                const plcOk = n.category === "EQUIP" && n.plcCode && n.device
                const plcItem = { label:n.item, plcCode:n.plcCode, device:n.device }
                return (
                  <div key={n.id} style={{ background:noticeRowBg(n), borderBottom:"1px solid #e2e5e8" }}>
                    <div onClick={() => plcOk && setOpenId(openId === n.id ? null : n.id)}
                         title={plcOk ? "눌러서 점검" : undefined}
                         style={{ display:"flex", gap:"8px", padding:"5px 10px", fontSize:"12px", color:"#222",
                                  cursor: plcOk ? "pointer" : "default", alignItems:"flex-start" }}>
                      <span style={{ flex:"0 0 30px", fontWeight:700 }}>{n.levelLabel || (n.level === "fault" ? "발생" : "예상")}</span>
                      <span style={{ flex:1, minWidth:0, wordBreak:"keep-all", overflowWrap:"anywhere" }}>
                        <span style={{ fontWeight:700 }}>{n.test ? "[테스트] " : ""}{n.item}</span>
                        {n.content ? <span style={{ display:"block", color:"#333", whiteSpace:"pre-line" }}>{n.content}</span> : null}
                      </span>
                      <span style={{ flex:"0 0 38px", textAlign:"right", whiteSpace:"nowrap" }}>{hhmm(n.occurredAt)}</span>
                    </div>
                    {plcOk && openId === n.id && (
                      <div style={{ display:"flex", gap:"6px", justifyContent:"flex-end", padding:"0 10px 6px" }}>
                        <button style={{ ...smallBtn, fontWeight:700 }} onClick={() => onOpenPlc(plcItem, true)}>차근차근 점검</button>
                        <button style={smallBtn} onClick={() => onOpenPlc(plcItem, false)}>래더 보기</button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          ))}
        </div>
        <div style={{ ...modalStyles.footer, padding:"8px 12px" }}>
          <button style={btn} onClick={onList}>목록</button>
          <button style={{ ...btn, fontWeight:700 }} autoFocus onClick={onConfirm}>확인</button>
          {/* 우측 하단 닫기는 항상 (2026-12-16) — 확인과 같이 알림창만 닫는다 */}
          <button style={btn} onClick={onConfirm}>닫기</button>
        </div>
      </div>
    </div>
  )
}

function SettingsModal({ facilities, currentFacCode, settings, isAdmin, onSaveFacility, onSaveSettings, headerKey, onHeaderChange, onClose }) {
  // ✅ 선택은 전부 로컬 상태에만 반영 — "적용" 눌러야 실제로 서버에 저장됨
  const [facCode, setFacCode]       = useState(currentFacCode)
  const [fontSize, setFontSize]     = useState(settings.font_size || FONT_SIZE_RANGE.default)
  const [iconSize, setIconSize]     = useState(settings.icon_size_px || ICON_SIZE_RANGE.default)
  const [themeHex, setThemeHex]     = useState(themeOf(settings.theme_color).point)   // 2026-12-15: 프롬프트창 테마색(관리 화면과 따로)

  const handleApply = () => {
    if (facCode !== currentFacCode) onSaveFacility(facCode)
    onSaveSettings({ theme_color:themeHex, font_size:fontSize, icon_size_px:iconSize })
    onClose()
  }

  return (
    <div style={modalStyles.overlay}>
      <div style={{ ...modalStyles.container, height:"auto", maxHeight:"85vh", maxWidth:"440px" }}>
        <div style={{ ...modalStyles.header, display:"flex", justifyContent:"space-between", alignItems:"center" }}>
          <span>설정</span>
          {/* ✅ 관리자 이상일 때만 노출 — EZ BOT 관리페이지(자바)로 새 탭 이동 */}
          {isAdmin && (
            <a href={ADMIN_PORTAL_URL} target="_blank" rel="noopener noreferrer"
              style={{ display:"flex", alignItems:"center", gap:"4px",
                       background:"rgba(255,255,255,0.2)", padding:"4px 10px", borderRadius:"14px",
                       color:"#fff", fontSize:"12px", fontWeight:600, textDecoration:"none" }}>
              관리페이지
            </a>
          )}
        </div>
        <div style={{ padding:"16px 20px", overflowY:"auto", display:"flex", flexDirection:"column", gap:"20px" }}>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>설비 선택</label>
            <FacilityListPicker facilities={facilities} selectedCode={facCode} onChange={setFacCode} />
          </div>

          {/* ✅ 우측 하단 아이콘은 이제 관리자가 "브랜딩 관리"에서 전체 공통으로 설정 — 개인 선택 기능은 폐지됨 */}

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>
              테마색 <span style={{ fontWeight:400, color:"#999" }}>(프롬프트창만 — 관리 화면 색은 관리 화면에서)</span>
            </label>
            <div style={{ display:"flex", flexWrap:"wrap", gap:"6px" }}>
              {WIDGET_THEMES.map(t => {
                const on = t.point === themeHex
                return (
                  <button key={t.key} type="button" onClick={() => setThemeHex(t.point)} title={t.label}
                    style={{ ...RAISED_BTN, display:"flex", alignItems:"center", gap:"5px", padding:"4px 9px", fontSize:"12px",
                             fontWeight: on ? 700 : 400, outline: on ? "2px solid #222" : "none", outlineOffset:"1px" }}>
                    <span style={{ width:"12px", height:"12px", borderRadius:"2px", background:t.point, display:"inline-block" }} />
                    {t.label}
                  </button>
                )
              })}
            </div>
          </div>

          {/* 2026-12-16: 표 머리글 색 — 누르면 바로 적용(뒤 대화창 표에도), 이 브라우저에 저장. 아래 미리보기는 머리글 + 선택된 행 */}
          <div style={themeVars(themeHex, headerKey)}>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>
              표 머리글 색 <span style={{ fontWeight:400, color:"#999" }}>(누르면 바로 적용)</span>
            </label>
            <div style={{ display:"flex", flexWrap:"wrap", gap:"6px" }}>
              {HEADER_COLORS.map(c => {
                const on = c.key === headerKey
                const sw = themeVars(themeHex, c.key)
                return (
                  <button key={c.key} type="button" onClick={() => onHeaderChange?.(c.key)} title={c.label}
                    style={{ ...RAISED_BTN, display:"flex", alignItems:"center", gap:"5px", padding:"4px 9px", fontSize:"12px",
                             fontWeight: on ? 700 : 400, outline: on ? "2px solid #222" : "none", outlineOffset:"1px" }}>
                    <span style={{ width:"12px", height:"12px", borderRadius:"2px", background:sw["--ez-hd"],
                                   border:`1px solid ${sw["--ez-hd-line"]}`, display:"inline-block" }} />
                    {c.label}
                  </button>
                )
              })}
            </div>
            <table style={{ width:"100%", marginTop:"8px", borderCollapse:"collapse", fontSize:"12px", border:"1px solid #c9d8da", background:"#fff" }}>
              <thead>
                <tr>{["LOT", "제품", "알람"].map(h => (
                  <th key={h} style={{ textAlign:"left", padding:"5px 6px", background:"var(--ez-hd)", color:"var(--ez-hd-t)",
                                       borderBottom:"1px solid var(--ez-hd-line)", fontWeight:700 }}>{h}</th>
                ))}</tr>
              </thead>
              <tbody>
                <tr><td style={{ padding:"5px 6px", borderBottom:"1px solid #e2e5e8" }}>B2612160001</td><td style={{ padding:"5px 6px", borderBottom:"1px solid #e2e5e8" }}>제품A</td><td style={{ padding:"5px 6px", borderBottom:"1px solid #e2e5e8" }}>0</td></tr>
                <tr style={{ background:"var(--ez-sel)", fontWeight:700 }}><td style={{ padding:"5px 6px" }}>B2612160002</td><td style={{ padding:"5px 6px" }}>제품B (선택됨)</td><td style={{ padding:"5px 6px" }}>2</td></tr>
              </tbody>
            </table>
          </div>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>
              글씨 크기 <span style={{ fontWeight:400, color:"#999" }}>({fontSize}pt · 프롬프트창 전체)</span>
            </label>
            <input type="range" min={FONT_SIZE_RANGE.min} max={FONT_SIZE_RANGE.max} step="1"
              value={fontSize}
              onChange={e => setFontSize(Number(e.target.value))}
              style={{ width:"100%" }} />
          </div>

          <div>
            <label style={{ display:"block", fontSize:"13px", fontWeight:600, marginBottom:"8px" }}>
              챗봇 아이콘 크기 <span style={{ fontWeight:400, color:"#999" }}>({iconSize}px)</span>
            </label>
            <input type="range" min={ICON_SIZE_RANGE.min} max={ICON_SIZE_RANGE.max} step="2"
              value={iconSize}
              onChange={e => setIconSize(Number(e.target.value))}
              style={{ width:"100%" }} />
          </div>
        </div>
        <div style={modalStyles.footer}>
          <button style={{ ...modalStyles.closeBtn, fontWeight:"bold" }} onClick={handleApply}>확인</button>
          <button style={{ ...modalStyles.closeBtn }} onClick={onClose}>닫기</button>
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
function PrintTable({ title, icon = "", color = "var(--ez-point, #2c6e74)", columns, data }) {
  if (!data?.length) return null
  return (
    <div style={{ marginTop:"8px" }}>
      <div style={{ fontSize:"12pt", fontWeight:600, color, marginBottom:"6px" }}>
        {icon ? `${icon} ` : ""}{title} <span style={{ fontSize:"9pt", color:"#999", fontWeight:400 }}>({data.length}건)</span>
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
          {saving ? "저장 중..." : "저장 (PDF)"}
        </button>
        <button style={reportStyles.actionBtn} onClick={handlePrint}>출력</button>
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
// =============================================
// ✅ 엑셀 뷰어 — iframe으로는 브라우저에 엑셀 내장 뷰어가 없어서 안 열림.
//    SheetJS로 파일을 직접 읽어서 표로 그림 (전부 클라이언트 처리라 폐쇄망에서도 동작함,
//    Google Docs Viewer 같은 외부서비스 방식은 인터넷이 필요해서 여기선 못 씀)
//    ⚠️ 프로젝트에 xlsx 패키지가 없으면 동작 안 함 — npm install xlsx 필요
// =============================================
function ExcelViewer({ viewUrl }) {
  const [sheets, setSheets] = useState(null)
  const [activeSheet, setActiveSheet] = useState(0)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const XLSX = await import("xlsx")
        const res = await fetch(viewUrl)
        if (!res.ok) throw new Error(`파일을 불러오지 못했습니다 (${res.status})`)
        const buf = await res.arrayBuffer()
        const wb = XLSX.read(buf, { type:"array" })
        if (cancelled) return
        const parsed = wb.SheetNames.map(name => ({
          name,
          html: XLSX.utils.sheet_to_html(wb.Sheets[name])
        }))
        setSheets(parsed)
      } catch (e) {
        console.error("[EZ BOT][ExcelViewer] 파싱 실패:", e)
        if (!cancelled) setError("엑셀 파일을 불러오지 못했습니다. (xlsx 패키지 설치 여부를 확인해주세요)")
      }
    })()
    return () => { cancelled = true }
  }, [viewUrl])

  if (error) return <div style={{ padding:"20px", color:"#e53e3e", fontSize:"12pt" }}>{error}</div>
  if (!sheets) return <div style={{ padding:"20px", color:"#999", fontSize:"12pt" }}>불러오는 중...</div>

  return (
    <div>
      {sheets.length > 1 && (
        <div style={{ display:"flex", gap:"6px", marginBottom:"12px", flexWrap:"wrap" }}>
          {sheets.map((s, i) => (
            <button key={i} onClick={() => setActiveSheet(i)}
              style={{ padding:"5px 14px", borderRadius:"6px", cursor:"pointer", fontSize:"12px",
                       border: activeSheet===i ? "2px solid var(--ez-point, #2c6e74)" : "1px solid #ddd",
                       background: activeSheet===i ? "var(--ez-sel, #e7f1f1)" : "#fff",
                       fontWeight: activeSheet===i ? 600 : 400 }}>
              {s.name}
            </button>
          ))}
        </div>
      )}
      <div className="ez-excel-view" dangerouslySetInnerHTML={{ __html: sheets[activeSheet]?.html || "" }} />
    </div>
  )
}

// =============================================
// ✅ 워드(.docx) 뷰어 — 엑셀뷰어와 동일한 방식(클라이언트에서 직접 파싱, 서버/pip 설치 불필요).
//    mammoth.js로 docx를 HTML로 변환해서 보여줌 (이미지/표 등 서식은 일부만 반영될 수 있음)
//    ⚠️ 프로젝트에 mammoth 패키지가 없으면 동작 안 함 — npm install mammoth 필요
// =============================================
function WordViewer({ viewUrl }) {
  const [html, setHtml] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const mammoth = await import("mammoth")
        const res = await fetch(viewUrl)
        if (!res.ok) throw new Error(`파일을 불러오지 못했습니다 (${res.status})`)
        const buf = await res.arrayBuffer()
        const result = await mammoth.convertToHtml({ arrayBuffer: buf })
        if (cancelled) return
        setHtml(result.value)
      } catch (e) {
        console.error("[EZ BOT][WordViewer] 파싱 실패:", e)
        if (!cancelled) setError("워드 파일을 불러오지 못했습니다. (mammoth 패키지 설치 여부를 확인해주세요)")
      }
    })()
    return () => { cancelled = true }
  }, [viewUrl])

  if (error) return <div style={{ padding:"20px", color:"#e53e3e", fontSize:"12pt" }}>{error}</div>
  if (!html) return <div style={{ padding:"20px", color:"#999", fontSize:"12pt" }}>불러오는 중...</div>

  return <div className="ez-word-view" dangerouslySetInnerHTML={{ __html: html }} />
}

// 확대창 몸통 — 호스트 확대창(ModalViewer)과 위젯 단독일 때의 가운데 창이 같이 쓴다 (2026-12-15)
function ModalBody({ payload }) {
  return (
    <>
      {payload.tableType === "alarm"      && <AlarmTable data={payload.data} title={payload.title} expanded />}
      {payload.tableType === "temp_chart" && <TempChart  data={payload.data} title={payload.title} expanded />}
      {payload.tableType === "work"       && <WorkTable  data={payload.data} title={payload.title} expanded />}
      {payload.tableType === "out"        && <OutTable   data={payload.data} title={payload.title} expanded />}
      {payload.tableType === "top_alarms" && <TopAlarmsList data={payload.data} title={payload.title} expanded relist={payload.relist} />}
      {payload.tableType === "faq_table"  && <FAQTable   rows={payload.rows} expanded />}
      {payload.tableType === "repeated_alarm" && <RepeatedAlarmList data={payload.data} title={payload.title} expanded />}
      {payload.tableType === "lot_select" && <LotSelectTable data={payload.data} title={payload.title} expanded relist={payload.relist} />}
      {payload.tableType === "lot_search" && (
        <LotSearchModal
          sessionId={payload.data?.sessionId}
          expanded
          onSelectLot={(lotNo, rows) => {
            // 검색 결과도 같이 넘겨, LOT 정보를 다 보여준 뒤 대화창에 이 결과를 다시 띄운다 (2026-12-16)
            window.top.postMessage({ type:"EZ_BOT_MODAL_ACTION", action:"selectLot", payload:{ lot_no:lotNo, relistRows:rows } }, "*")
          }}
          onCancel={() => window.top.postMessage({ type:"EZ_BOT_CLOSE_MODAL" }, "*")}
        />
      )}
      {payload.tableType === "product_search" && (
        <ProductSearchModal
          sessionId={payload.data?.sessionId}
          expanded
          onCancel={() => window.top.postMessage({ type:"EZ_BOT_CLOSE_MODAL" }, "*")}
        />
      )}
      {payload.tableType === "equipment_status" && (
        <EquipmentStatusModal
          sessionId={payload.data?.sessionId}
          userId={payload.data?.userId}
        />
      )}
      {/* ✅ "PLC 입출력" 래더 모달 — 판정 근거·설명·래더·PLC 값 (읽기 전용) */}
      {payload.tableType === "plc_io" && payload.data && (
        <PlcIoModal
          sessionId={payload.data.sessionId}
          userId={payload.data.userId}
          plcCode={payload.data.plcCode}
          device={payload.data.device}
          initial={payload.data.initial}
          guide={payload.data.guide}
          checkKey={payload.data.checkKey}
          checks={payload.data.checks}
        />
      )}
      {/* PLC 입출력 — 발생 중 이상 / 주소 검색 표 확대. 행을 고르면 대화창이 diagnosePlc (2026-12-03) */}
      {payload.tableType === "plc_active" && payload.data && (
        <PlcCandidateTable items={payload.data.items || []} expanded
          onPick={(item) => postModalAction("plc_diagnose", { item })} />
      )}
      {/* 알림 목록/이력 확대 — 창 안에서 직접 조회 */}
      {(payload.tableType === "notice_list" || payload.tableType === "notice_history") && payload.data && (
        <NoticeViewer key={payload.tableType} initial={payload.tableType === "notice_history" ? "history" : "list"} data={payload.data} />
      )}
      {payload.tableType === "manual_list" && <ManualGroupedList data={payload.data} title={payload.title} expanded />}
      {payload.tableType === "report"     && <ReportView title={payload.title} components={payload.components} />}
      {payload.tableType === "excel_viewer" && payload.data && <ExcelViewer viewUrl={payload.data.viewUrl} />}
      {payload.tableType === "word_viewer" && payload.data && <WordViewer viewUrl={payload.data.viewUrl} />}
      {payload.tableType === "pdf_viewer" && payload.data && (
        <div style={{ margin:"-20px", height:"calc(100% + 40px)" }}>
          <iframe
            src={payload.data.viewUrl + (payload.data.jumpPage ? `#page=${payload.data.jumpPage}` : "")}
            title={payload.data.filename}
            style={{ width:"100%", height:"100%", border:"none", display:"block" }}
          />
        </div>
      )}
    </>
  )
}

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
    <div style={{ ...modalViewerStyles.wrap, ...themeVars(readWidgetTheme()) }}>
      <InjectCSS />
      <div style={modalViewerStyles.header}>
        <span>{payload?.title || "상세보기"}</span>
        <button style={modalViewerStyles.closeBtn} onClick={close}>×</button>
      </div>
      {/* ✅ PLC 입출력 모달은 위(결과)를 고정하고 조건 영역만 스크롤하므로, 몸통 전체 스크롤을 끄고 높이를 그대로 넘긴다 */}
      <div style={["plc_io", "plc_active", "notice_list", "notice_history"].includes(payload?.tableType) ? modalViewerStyles.bodyFixed : modalViewerStyles.body}>
        {!payload && <div style={modalViewerStyles.loading}>불러오는 중...</div>}
        {payload && <ModalBody payload={payload} />}
      </div>
      {!OWN_CLOSE_TYPES.includes(payload?.tableType) && <ModalCloseBar onClose={close} />}
    </div>
  )
}

// 확대창 우측 하단 닫기 (2026-12-16) — 몸통에 이미 닫기 줄이 있는 종류(PLC 입출력·알림 목록/이력)는 빼서 두 번 안 나오게
const OWN_CLOSE_TYPES = ["plc_io", "notice_list", "notice_history"]
function ModalCloseBar({ onClose }) {
  return (
    <div style={{ flexShrink:0, display:"flex", justifyContent:"flex-end", padding:"8px 16px", borderTop:"1px solid #ddd", background:"#fff" }}>
      <button style={{ ...RAISED_BTN, padding:"6px 16px", fontSize:"13px" }} onClick={onClose}>닫기</button>
    </div>
  )
}

const modalViewerStyles = {
  wrap:   { width:"100%", height:"100vh", display:"flex", flexDirection:"column",
            backgroundColor:"#fff", fontFamily:"sans-serif" },
  header: { padding:"16px 20px", borderBottom:"1px solid #ddd", background:"var(--ez-point, #2c6e74)",
            color:"#fff", fontWeight:"bold", fontSize:"16px",
            display:"flex", justifyContent:"space-between", alignItems:"center" },
  closeBtn: { background:"none", border:"none", color:"#fff", fontSize:"20px", cursor:"pointer" },
  body:   { flex:1, padding:"20px", overflowY:"auto" },
  bodyFixed: { flex:1, minHeight:0, padding:0, overflow:"hidden", display:"flex", flexDirection:"column" },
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
  // ✅ 입력 자동완성 (2026-12-08) — 입력한 글자로 시작하는 항목·알람·LOT·FAQ·매뉴얼·예전 질문
  const [sugItems, setSugItems] = useState([])
  const [sugIdx, setSugIdx]     = useState(-1)
  const [sugOpen, setSugOpen]   = useState(false)
  const sugSkip = useRef(false)          // 후보를 골라 넣은 직후·전송 직후엔 다시 찾지 않는다
  const [loading, setLoading] = useState(false)

  const [userId] = useState(() =>
    new URLSearchParams(window.location.search).get("userId") || "guest"
  )
  // ✅ 설정창에 "관리페이지 이동" 링크를 보여줄지 판단 — EZ_BOT_USER(userId) 기준 관리자 여부
  const [isAdmin, setIsAdmin] = useState(false)
  // ✅ 새대화방/대화이력/설정 버튼을 각각 보여줄지 — 방문자/사용자/관리자별로 다를 수 있음
  const [chatPerms, setChatPerms] = useState({ new_room:false, room_history:false, settings:false })
  // ✅ 질문영역 선택(칩) 목록 — 이제 하드코딩이 아니라 서버(bot_adm_quick_chip)에서 불러옴.
  //    고정 3개는 관리자가 문구만 바꿀 수 있고, 커스텀은 권한 있는 계정이 추가/삭제 가능.
  const [quickChips, setQuickChips] = useState([])
  // ✅ sessionId = 대화방 하나. 방을 바꾸면 이 값도 같이 바뀜(더 이상 고정값 아님)
  const [sessionId, setSessionId] = useState(() => `widget_${userId}`)

  const [facilities, setFacilities]         = useState([])
  const [currentFac, setCurrentFac]         = useState(null)
  // 알람 예상(반복 패턴) — 1분마다 묻는다. 서버는 PLC별 5분 캐시 (2026-12-02)
  // 알림 배너 (2026-12-02) — GET /api/chat/notices. 예전 alarm-forecast 배너를 대신한다
  const [notices, setNotices]               = useState(null)   // { facCode, items, summary }
  const [noticeHidden, setNoticeHidden]     = useState("")     // 닫은 때의 목록 키 — 목록이 바뀌면 다시 보인다
  const [noticeTick, setNoticeTick]         = useState(0)      // 조치완료 뒤 배너 즉시 새로 읽기
  const [showNoticeList, setShowNoticeList] = useState(false)
  const [showNoticeHistory, setShowNoticeHistory] = useState(false)
  // 가운데 새 알람 알림창 (2026-12-07) — { facCode, items } 대기열. 다른 모달이 열려 있으면 닫힌 뒤에 뜬다
  const [noticeAlert, setNoticeAlert]       = useState(null)
  const [showFacPopup, setShowFacPopup]     = useState(false)
  const [facForceSelect, setFacForceSelect] = useState(false)

  // ✅ 대화방 관리
  const [rooms, setRooms]                     = useState([])
  const [currentRoomId, setCurrentRoomId]     = useState(null)
  // ✅ 이 방(대화)에서 지금까지 쓴 토큰 수 — 임계치 넘으면 "왜 느려지는지" 짐작할 수 있게 게이지로 보여줌
  const [tokenUsage, setTokenUsage]           = useState(0)
  const [tokenUsageThreshold, setTokenUsageThreshold] = useState(8000)
  const [showNewRoomPopup, setShowNewRoomPopup] = useState(false)
  const [showRoomListPopup, setShowRoomListPopup] = useState(false)
  // ✅ 대화이력 모달의 "+ 새 대화" 버튼이 어느 설비로 만들지 — 📜버튼이면 현재 설비,
  //    설정에서 설비를 바꾼 경우엔 그 새 설비를 가리킴
  const [roomListTargetFac, setRoomListTargetFac] = useState(null)

  // ✅ 사용자 설정 (테마색/글씨크기/아이콘) — 서버에 사용자별로 저장됨
  const [headerKey, setHeaderKey] = useState(readWidgetHeader)   // 2026-12-16: 표 머리글 색(설정 창에서 바로 적용, 이 브라우저에 저장)
  const [userSettings, setUserSettings] = useState({
    theme_color: "var(--ez-point, #2c6e74)", font_size: FONT_SIZE_RANGE.default, icon_key: "default",
    icon_size_px: ICON_SIZE_RANGE.default
  })
  const [showSettingsPopup, setShowSettingsPopup] = useState(false)
  const [showDemoScriptPopup, setShowDemoScriptPopup] = useState(false)

  // ✅ 부품매뉴얼 모드 — 칩 누르면 켜지고, 다시 누르면 꺼짐(토글). 켜져있는 동안은 질문이 이쪽으로 감
  const [partsManualMode, setPartsManualMode] = useState(false)
  // ✅ "설비상태조회" 모드 — 켜져있는 동안은 입력을 ez_scada 실시간 알람/온도 조회로 보냄
  const [equipmentStatusMode, setEquipmentStatusMode] = useState(false)
  // ✅ 커스텀 칩(품질보고서/작업보고서 등)도 같은 "매뉴얼 모드"를 doc_type만 다르게 써야 해서 추가
  const [activeManualDocType, setActiveManualDocType] = useState("부품매뉴얼")
  // ✅ 지금 문서종류에 2단계 분류(칩)가 있는지 — 없으면(사용자매뉴얼·품질보고서 등) 그 종류 자체가 "선택한 분류"라
  //    이름이 안 맞아도 그 종류 안에서 내용 검색을 한다 (2026-10-24)
  const [manualHasCategories, setManualHasCategories] = useState(true)
  // ✅ LOT/제품정보 조회 플로우 — "예"를 고르면 다음 입력이 LOT번호로 바로 조회됨,
  //    "아니오"를 고르면 확대 모달(LotSearchModal)이 뜸
  const [awaitingExactLot, setAwaitingExactLot] = useState(false)
  const [awaitingExactProduct, setAwaitingExactProduct] = useState(false)
  // ✅ "설비상태조회 - 주소/코멘트를 압니다" 선택 후 다음 입력을 태그조회/쓰기로 보냄
  const [awaitingTagQuery, setAwaitingTagQuery] = useState(false)
  // ✅ "PLC 입출력" 흐름 — 고른 PLC {plcCode, plcName}. 질문영역을 바꾸기 전까지 입력은 주소/코멘트 검색으로 간다
  const [plcIo, setPlcIo] = useState(null)
  // 위젯 단독일 때(호스트 없음) 표 확대창 — 호스트 확대창과 같은 내용(OPEN_MODAL 메시지)을 위젯 안 가운데에 (2026-12-15 모든 표로 넓힘)
  const [localExpand, setLocalExpand] = useState(null)
  useEffect(() => {
    const on = (e) => setLocalExpand(e.detail || null)
    window.addEventListener("ez-local-expand", on)
    return () => window.removeEventListener("ez-local-expand", on)
  }, [])

  // ✅ "질문영역 전환" — LOT/제품조회·설비상태조회는 중간 선택단계나 결과를 본 뒤에는
  //    추적하는 상태가 따로 없어서, "입력 대기중"인 그 순간에만 전환 버튼이 보이던 문제가
  //    있었음(실제로 확인됨). 그래서 칩을 클릭한 순간부터 명시적으로 전환하기 전까지
  //    쭉 유지되는 상태를 하나 두고, 그걸 기준으로 표시함(부품매뉴얼도 이걸로 통합).
  //    값: null | "parts_manual" | "lot_product" | "equipment_status" | "plc_io"
  const [activeQuestionArea, setActiveQuestionArea] = useState(null)

  const inSpecialFlow = activeQuestionArea !== null

  const switchQuestionArea = () => {
    setActiveQuestionArea(null)
    setPartsManualMode(false)
    setEquipmentStatusMode(false)
    setActiveManualCategory(null)
    setAwaitingExactLot(false)
    setAwaitingExactProduct(false)
    setAwaitingTagQuery(false)
    setPlcIo(null)
    setMessages(m => [...m, { role:"bot", text:buildIntroText(), time:new Date(), showQuickChips:true }])
  }

  // ✅ 카테고리 한 번 선택하면 계속 그 분류로 고정 — 이후 질문에서 분류명 안 넣어도 됨
  const [activeManualCategory, setActiveManualCategory] = useState(null)
  // (viewingFile 로컬 state는 이제 안 씀 — openManualFile이 OPEN_MODAL postMessage로 로더에 위임함)

  // ✅ "대화 가이드" 플로팅 버튼 — 맨 아래 가이드(칩) 메시지가 스크롤로 안 보이면 상단에 떠오름
  const [showGuideBanner, setShowGuideBanner] = useState(false)
  const [showGuidePopup, setShowGuidePopup]   = useState(false)
  // ✅ 대화가 길어질수록 예전 메시지의 표/차트(Tabulator·Highcharts)가 전부 화면에
  //    계속 살아있어서 브라우저가 점점 느려지던 문제 — 최근 것만 바로 그리고,
  //    오래된 건 클릭해야 그리도록(지연 렌더링) 해서 동시에 떠있는 개수를 제한함
  const [expandedOldIdx, setExpandedOldIdx] = useState(() => new Set())
  const RECENT_COMPONENT_LIMIT = 8
  const latestGuideRef = useRef(null)

  const messagesEndRef = useRef(null)
  const messageAreaRef = useRef(null)

  useEffect(() => {
    const container = messageAreaRef.current
    if (!container) return

    const doScroll = () => {
      messagesEndRef.current?.scrollIntoView({ behavior:"smooth", block:"end" })
    }

    // ✅ 온도차트(Highcharts)나 긴 텍스트(마크다운 리스트)처럼, 메시지 하나 안에서도
    //    여러 부분이 서로 다른 타이밍에 렌더링돼서 높이가 계속 바뀔 수 있음.
    //    고정된 시간만 기다리는 대신, 메시지 영역의 실제 크기 변화를 감지해서
    //    바뀔 때마다 계속 맨 아래로 맞춰줌 (얼마나 늦게 나오든 안전하게 대응됨).
    doScroll()
    const observer = new ResizeObserver(() => doScroll())
    observer.observe(container)

    // 너무 오래 붙어있으면 사용자가 위로 스크롤해서 지난 내용 보는 것도 방해할 수 있어서,
    // 새 메시지 등장 후 2초 정도만 감지하고 정리함 (그 안에는 대부분의 렌더링이 끝남)
    const stopTimer = setTimeout(() => observer.disconnect(), 2000)

    return () => { observer.disconnect(); clearTimeout(stopTimer) }
  }, [messages, loading])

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
        const facRes = await axios.get(`${API_URL}/api/facility/list`, { params:{ user_id:userId } })  // 사용자별 설비 제한
        setFacilities(facRes.data)

        // ✅ 이 브라우저 탭에서 마지막으로 쓰던 설비를 기억해뒀다가 우선 사용 —
        //    예전엔 설정에서 설비를 바꿔도 "마지막 설비" 서버쪽 값은 안 바뀌어서,
        //    새로고침하면 항상 맨 처음 설비로 돌아가던 문제가 있었음(실제로 확인됨)
        const rememberedFacCode = sessionStorage.getItem("ezbot_last_fac_code")
        if (rememberedFacCode && facRes.data.some(f => f.fac_code === rememberedFacCode)) {
          await ensureInitialRoom(rememberedFacCode, facRes.data)
          return
        }

        const sessionRes = await axios.get(`${API_URL}/api/facility/current/${sessionId}`, { params:{ user_id:userId } })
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
      .then(res => { setUserSettings(res.data); writeWidgetTheme(themeOf(res.data?.theme_color).point) })
      .catch(e => console.error("설정 로드 실패", e))
    // ✅ 대화방 목록은 설비가 정해진 뒤(ensureInitialRoom)에 그 설비 기준으로 다시 불러오므로
    //    여기서 미리 불러올 필요 없음 (중복 호출 제거)
  }, [])

  // ✅ 설정창에 "관리페이지 이동" 링크를 보여줄지 판단 — MES 로그인ID(userId) 기준
  useEffect(() => {
    axios.get(`${API_URL}/api/user/is-admin`, { params:{ user_id:userId } })
      .then(res => setIsAdmin(!!res.data.is_admin))
      .catch(e => console.error("관리자 여부 확인 실패", e))
  }, [])

  // ✅ 새대화방/대화이력/설정 버튼 각각 보여줄지 — MES 로그인ID(userId) 기준
  useEffect(() => {
    axios.get(`${API_URL}/api/user/chat-permissions`, { params:{ user_id:userId } })
      .then(res => setChatPerms(res.data))
      .catch(e => console.error("챗봇 기능 권한 확인 실패", e))
  }, [])

  // ✅ 질문영역 선택(칩) 목록 로드 — 고정 3개 + 관리자가 등록한 커스텀 칩
  useEffect(() => {
    axios.get(`${API_URL}/api/quick-chips`)
      .then(res => setQuickChips(res.data.chips || []))
      .catch(e => console.error("질문영역 칩 목록 로드 실패", e))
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

  // ✅ 챗봇을 처음 열었을 때(새로고침/첫접속/계정전환) 호출 — 이전에 이어서 보던 방이 있어도
  //    그건 목록에만 남겨두고, 지정된 설비로 "항상 새 대화방"을 만들어서 시작한다.
  //    ⚠️ 예전엔 최근 방을 그대로 이어서 열었는데, "새로고침하면 새 대화로 시작해야 한다"는
  //       요청에 따라 매번 새로 만드는 방식으로 바꿈 (기존 대화 이력 자체는 안 지워짐)
  const ensureInitialRoom = async (facCode, facilitiesList) => {
    try {
      await loadRooms(facCode)  // 사이드 목록에 그 설비의 기존 방들은 그대로 보이게 로드만 해둠
      const fac = (facilitiesList||[]).find(f => f.fac_code===facCode)
      const res = await axios.post(`${API_URL}/api/rooms`, {
        user_id:userId, fac_code:facCode  // room_name 생략 → 서버가 자동 채번
      })
      setCurrentRoomId(res.data.room_id)
      setSessionId(res.data.session_id)
      setCurrentFac({ fac_code:facCode, fac_name:fac?.fac_name })
      sessionStorage.setItem("ezbot_last_fac_code", facCode)
      setMessages([{ role:"bot", text:"안녕하세요! 무엇을 도와드릴까요?", time:new Date() }])
      setTokenUsage(0)  // 새로 만든 방이니 0부터 시작
      loadRooms(facCode)  // 방금 만든 방까지 포함해서 목록 갱신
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
      sessionStorage.setItem("ezbot_last_fac_code", facCode)
      // ✅ 새 대화로 넘어가는 거니, 이전 방에서 켜져있던 모드(부품매뉴얼/설비상태)는 초기화
      setPartsManualMode(false)
      setEquipmentStatusMode(false)
      setActiveManualCategory(null)
      setActiveQuestionArea(null)
      setPlcIo(null)
      setMessages([{ role:"bot", text:`'${res.data.room_name}' 대화창입니다. 무엇이든 물어보세요!`, time:new Date() }])
      setTokenUsage(0)  // 새로 만든 방이니 0부터 시작
      pushQuickChips()
      loadRooms(facCode)   // 방금 이 설비로 만들었으니, 이 설비 기준으로 목록 갱신
    } catch (e) { console.error("대화방 생성 실패", e) }
  }

  // ✅ 헤더의 "질문종료" 버튼 — 새 대화창 만들기와 동일하지만, 설비를 다시 고를 필요 없이
  //    지금 대화중인 설비 그대로 유지한 채 새 대화를 시작함
  const endCurrentConversation = () => {
    if (!currentFac?.fac_code) return
    createRoom(currentFac.fac_code, undefined)  // room_name 생략 → 서버가 자동 채번
  }

  // ✅ 대화방 전환 — 그 방의 세션/설비로 바꾸고, 저장된 이력을 서버에서 불러옴
  const switchRoom = async (room) => {
    try {
      const res = await axios.get(`${API_URL}/api/rooms/${room.room_id}/history`)
      setCurrentRoomId(room.room_id)
      setSessionId(room.session_id)
      setCurrentFac({ fac_code:room.fac_code, fac_name:room.fac_name })
      sessionStorage.setItem("ezbot_last_fac_code", room.fac_code)

      // ✅ 이력이 있어도 인사말은 항상 맨 위에 붙임 (방 열 때마다 "안녕하세요"가 안 보이던 문제 수정)
      const msgs = [{ role:"bot", text:"안녕하세요! 무엇을 도와드릴까요?", time:new Date(room.created_at || Date.now()) }]
      ;(res.data.messages || []).forEach(m => {
        msgs.push({ role:"user", text:m.question, time:new Date(m.created_at) })

        // ✅ ref_manual(JSON 문자열)을 다시 파싱해서 "📖 참고하면 좋은 페이지" 컴포넌트로 복원
        //    — 이게 없으면 새로고침/방 전환 후 페이지 참조가 사라짐 (버그였던 부분)
        var components = []
        if (m.ref_manual) {
          try {
            var refList = JSON.parse(m.ref_manual)
            var pageRefs = (refList || []).filter(function (f) { return f.pages && f.pages.length })
            if (pageRefs.length) components.push({ type:"manual_page_refs", data:pageRefs })
          } catch (e) { console.error("ref_manual 파싱 실패", e) }
        }

        msgs.push({ role:"bot", text:m.answer, time:new Date(m.created_at), source:m.source, components })
      })
      if (msgs.length === 1) {
        msgs.push({ role:"bot", text:`'${room.room_name}' 대화창입니다. 무엇이든 물어보세요!`, time:new Date() })
      }
      setMessages(msgs)
      setTokenUsage(res.data.token_usage || 0)
      setTokenUsageThreshold(res.data.token_usage_threshold || 8000)
      pushQuickChips()
      setShowRoomListPopup(false)
    } catch (e) { console.error("대화방 전환 실패", e) }
  }

  // ✅ 대화이력(📜) 버튼 클릭 시 호출 — 항상 "지금 설비" 기준으로 최신 목록을 다시 불러와서 열어줌
  const openRoomList = () => {
    loadRooms(currentFac?.fac_code)
    setRoomListTargetFac(currentFac)
    setShowRoomListPopup(true)
  }

  const deleteRooms = async (roomIds) => {
    if (!roomIds.length) return
    try {
      await axios.post(`${API_URL}/api/rooms/delete`, { room_ids:roomIds })
      loadRooms(currentFac?.fac_code)
    } catch (e) { console.error("대화방 삭제 실패", e) }
  }

  const renameRoom = async (roomId, newName) => {
    try {
      await axios.post(`${API_URL}/api/rooms/rename`, { room_id:roomId, room_name:newName })
      loadRooms(currentFac?.fac_code)
    } catch (e) { console.error("대화방 이름 변경 실패", e) }
  }

  // ✅ 설정 저장 — 서버 DB에 사용자별로 저장 (다른 PC에서 접속해도 동일하게 적용됨)
  const saveSettings = async (partial) => {
    const merged = { ...userSettings, ...partial }
    setUserSettings(merged)
    writeWidgetTheme(themeOf(merged.theme_color).point)
    try {
      await axios.post(`${API_URL}/api/settings`, { user_id:userId, ...partial })
    } catch (e) { console.error("설정 저장 실패", e) }

    // ✅ 아이콘 크기/투명도는 이 챗봇 창(iframe) 밖의 로더(chatbot-loader.js)가 그리는
    //    버튼에 적용되는 값이라, 여기서 상태만 바꿔선 반영이 안 됨 — postMessage로
    //    부모 페이지에 "설정 바뀌었다"고 알려줘야 새로고침 없이 바로 적용됨
    if ("icon_size_px" in partial) {
      window.top.postMessage({
        type: "EZ_BOT_ICON_SETTINGS_CHANGED",
        icon_size_px: merged.icon_size_px
      }, "*")
    }
  }

  // ✅ 방을 열 때마다(최초/새 방/전환 전부) 보여줄 안내 칩 목록.
  //    지금은 "오늘 데이터" 하나뿐이지만, 나중에 "자주 묻는 질문", "처음 질문하기 좋은 것" 등을
  //    이 배열에 추가만 하면 되도록 구조를 분리해둠 (key만 다르면 QUICK_CHIP 렌더링 쪽에서 처리).
  // ✅ 방을 처음 열 때 / 부품매뉴얼 모드 종료 후 다시 보여줄 안내문구 — 칩 라벨을 그대로 인용해서
  //    나중에 칩 문구가 바뀌어도 이 안내문이 자동으로 같이 맞게 유지되도록 함
  const buildIntroText = () => {
    const chip1 = quickChips.find(c => c.chip_key === "today_dashboard")?.label || ""
    const chip2 = quickChips.find(c => c.chip_key === "parts_manual_mode")?.label || ""
    const chip3 = quickChips.find(c => c.chip_key === "lot_product_lookup")?.label || ""
    return [
      "아래에서 궁금하신 항목을 선택해주세요.",
      "",
      "[질문 영역]",
      // 항목 이름은 첫 줄, 화살표부터는 한 단계 들여서 다음 줄 (2026-12-16)
      "  · 생산LOT의 온도·알람·처리조건",
      `      → "${chip1}"`,
      "  · 부품매뉴얼",
      `      → "${chip2}"`,
      "  · 지난 LOT/제품 정보 찾기",
      `      → "${chip3}"`,
      "",
      "그 외 FAQ, 매뉴얼(사용자·품질) 질문은 입력창에 바로 입력해주세요!",
    ].join("\n")
  }

  // ✅ 방을 열 때마다 안내 칩들을 붙여줌 — 실제 조회는 클릭했을 때만 일어남(로드 시점엔 아무것도 조회 안 함)
  const pushQuickChips = () => {
    setMessages(prev => {
      // ✅ init()이 두 번 이상 불리는 등으로 같은 로드에서 중복으로 쌓이지 않게 방지
      if (prev.some(m => m.showQuickChips)) return prev
      return [...prev, { role:"bot", text:buildIntroText(), time:new Date(), showQuickChips:true }]
    })
  }

  // ✅ "최근 생산된 제품의 정보가 궁금하신가요?" 클릭 시 호출 — 오늘 데이터만 조회(캐시 기반, 빠름)
  //    오늘 데이터가 하나도 없으면 "오늘 생산된 데이터가 없습니다." 안내만 표시
  // 질문 영역의 고르는 목록(LOT 표·알람·분류) — 하나를 골라 정보를 다 보여준 뒤 같은 목록을 다시 띄운다 (2026-12-16)
  //   목록을 번호로 기억해 두고(relist), 확대창에서 골라도 번호만 오가게 한다.
  const relistRef = useRef({ seq:0, items:{} })
  const withRelist = (comp) => {
    const key = `r${++relistRef.current.seq}`
    relistRef.current.items[key] = comp
    return { ...comp, relist:key }
  }
  const pushRelist = (key, text) => {
    const comp = key && relistRef.current.items[key]
    if (!comp) return
    setMessages(prev => [...prev, {
      role:"bot", text, time:new Date(), components:[{ ...comp, relist:key }], suggestions:[], feedback:null
    }])
  }
  const showTodayDashboard = async (facCode) => {
    if (!facCode || loading) return
    setLoading(true)
    try {
      const res = await axios.get(`${API_URL}/api/chat/dashboard`, { params:{ fac_code:facCode, session_id:sessionId } })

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
        components.push(withRelist({ type:"lot_select_table", title:"오늘 생산로트 (선택하면 상세정보를 보여드려요)", data:res.data.recent_lots }))
      }
      if (hasAlarms) {
        components.push(withRelist({ type:"top_alarms_list", title:"오늘 많이 발생한 알람 (선택하면 상세정보를 보여드려요)", data:res.data.top_alarms }))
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

  // ✅ "📦 LOT/제품정보 조회가 궁금하신가요?" 클릭 시 호출 — LOT/제품 중 고르게 함
  const startLotProductLookup = () => {
    setActiveQuestionArea("lot_product")
    setMessages(prev => [...prev, {
      role:"bot", text:"LOT와 제품 중 어떤 걸 조회하시겠어요?", time:new Date(), lotProductChoice:true
    }])
  }

  // ✅ LOT/제품 선택 후 — LOT면 "정확한 LOT를 아는지" 물어봄, 제품은 아직 준비중(LOT 먼저 구현)
  const chooseLotOrProduct = (kind) => {
    if (kind === "product") {
      setMessages(prev => [...prev, {
        role:"bot", text:"정확한 제품명을 알고 계신가요?", time:new Date(), productExactChoice:true
      }])
      return
    }
    setMessages(prev => [...prev, {
      role:"bot", text:"정확한 LOT를 알고 계신가요?", time:new Date(), lotExactChoice:true
    }])
  }

  // ✅ "정확한 LOT를 아는지" 선택 — 예: 다음 입력을 LOT번호로 바로 조회, 아니오: 확대 모달
  const chooseLotExact = (exact) => {
    if (exact) {
      setAwaitingExactLot(true)
      setMessages(prev => [...prev, {
        role:"bot", text:"LOT 번호를 입력해주세요.", time:new Date()
      }])
    } else {
      // ✅ 필터+테이블이 작은 챗봇 창엔 잘려서 안 보여서, 처음부터 확대 모달로 열어줌
      window.top.postMessage({
        type:"OPEN_MODAL", title:"LOT/제품정보 조회",
        data:{ sessionId }, tableType:"lot_search"
      }, "*")
    }
  }

  // ✅ "정확한 제품명을 아는지" 선택 — 예: 다음 입력을 제품명으로 바로 조회(전체 기간),
  //    아니오: LOT와 동일한 확대 모달(제품명 필드로 검색하면 됨)
  const chooseProductExact = (exact) => {
    if (exact) {
      setAwaitingExactProduct(true)
      setMessages(prev => [...prev, {
        role:"bot", text:"제품명을 입력해주세요.", time:new Date()
      }])
    } else {
      window.top.postMessage({
        type:"OPEN_MODAL", title:"제품/거래처 조회",
        data:{ sessionId }, tableType:"product_search"
      }, "*")
    }
  }

  // ✅ 제품 검색 모달에서 더블클릭했을 때 호출 — 검색폼에서 이미 정했던 기간을
  //    그대로 재사용해서, 기간을 또 물어볼 필요 없이 바로 그 제품의 로트이력을 보여줌
  // ✅ "기간 넓혀보기" 버튼 클릭 시 — 오늘부터 N일 전까지로 다시 조회 (null=전체/365일)
  const changeProductPeriod = (prod_code, prod_name, daysBack) => {
    const fmtLocal = (d) => {
      const y = d.getFullYear()
      const m = String(d.getMonth() + 1).padStart(2, "0")
      const day = String(d.getDate()).padStart(2, "0")
      return `${y}-${m}-${day}`
    }
    const today = new Date()
    const from = new Date(today)
    from.setDate(from.getDate() - daysBack)
    showProductLots({
      prod_code, prod_name,
      date_from: fmtLocal(from), date_to: fmtLocal(today)
    })
  }

  const showProductLots = async ({ prod_code, prod_name, date_from, date_to }) => {
    if (loading) return
    setLoading(true)
    try {
      const res = await axios.post(`${API_URL}/api/chat/product/lots`, {
        session_id: sessionId, prod_code, date_from, date_to
      })
      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }
      const lots = res.data.lots || []
      // ✅ 검색폼에서 정한 기간(보통 오늘 하루)만 나오는 게 아쉬울 수 있어서,
      //    "기간 넓혀보기" 버튼을 같이 보여줌 — 클릭 한 번으로 같은 제품을 더 넓은
      //    기간으로 다시 조회할 수 있음 (날짜를 또 입력할 필요 없이)
      const periodButtons = { prod_code, prod_name }

      if (!lots.length) {
        setMessages(prev => [...prev, {
          role:"bot", text:`'${prod_name || prod_code}' 제품의 ${date_from}~${date_to} 기간 로트이력이 없습니다.`,
          time:new Date(), productPeriodButtons: periodButtons
        }])
        return
      }
      setMessages(prev => [...prev, {
        role:"bot", text:"", time:new Date(),
        components:[withRelist({
          type:"lot_select_table",
          title:`'${prod_name || prod_code}' 생산이력 (${date_from}~${date_to}, ${lots.length}건)`,
          data:lots
        })],
        suggestions:[], feedback:null, productPeriodButtons: periodButtons
      }])
    } catch (e) {
      console.error("제품별 로트이력 조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"조회 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ 제품명으로 LOT 이력 조회 — 조회 가능한 전체 기간(7일전~내일, 07시 기준)에서 찾음
  const searchLotsByProduct = async (productName) => {
    if (loading) return
    setLoading(true)
    try {
      // ⚠️ toISOString() 대신 로컬 날짜 그대로(타임존 버그 방지)
      const fmtLocal = (d) => {
        const y = d.getFullYear()
        const m = String(d.getMonth() + 1).padStart(2, "0")
        const day = String(d.getDate()).padStart(2, "0")
        return `${y}-${m}-${day}`
      }
      // ✅ 강제 제한 없이, 넓은 기본범위로 검색(DB 자체가 오래된 데이터는 정리되므로 충분함)
      const now = new Date()
      const minD = new Date(now); minD.setDate(minD.getDate() - 365)
      const maxD = new Date(now); maxD.setDate(maxD.getDate() + 1)

      // ✅ "정확한 제품명을 압니다"라고 답한 경우라 LIKE가 아니라 정확일치(product/lots)로 조회
      const res = await axios.post(`${API_URL}/api/chat/product/lots`, {
        session_id: sessionId, prod_code: productName,
        date_from: fmtLocal(minD), date_to: fmtLocal(maxD)
      })

      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }

      const lots = res.data.lots || []
      if (!lots.length) {
        setMessages(prev => [...prev, {
          role:"bot", text:`'${productName}' 와(과) 정확히 일치하는 제품이 없습니다. 제품명을 다시 확인해주세요~`,
          time:new Date()
        }])
        return
      }

      setMessages(prev => [...prev, {
        role:"bot", text:"", time:new Date(),
        components:[withRelist({ type:"lot_select_table", title:`'${productName}' 제품 LOT 이력 (${lots.length}건, 선택하면 상세정보를 보여드려요)`, data:lots })],
        suggestions:[], feedback:null
      }])
    } catch (e) {
      console.error("제품 LOT 이력 조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"조회 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ 기간지정 모달에서 "조회" 눌렀을 때 — 기간 + 제품명/LOT 부분일치로 검색
  // ✅ "설비, 판넬 부품에 대해 궁금하신가요?" 클릭 시 호출 — 모드를 켜고 끄는 토글
  //    켜지면: 이후 보내는 메시지가 일반 질문이 아니라 부품매뉴얼 "파일 찾기"로 감 (LLM 요약 없음, 원본만 보여줌)
  // ✅ 커스텀 칩(품질보고서/작업보고서 등)도 재사용하는 일반화된 매뉴얼모드 진입/종료 함수.
  //    부품매뉴얼도 이 함수의 한 사례일 뿐 — docType="부품매뉴얼"로 호출됨.
  const enterManualMode = (docType, label) => {
    const next = !(partsManualMode && activeManualDocType === docType)
    setPartsManualMode(next)
    setActiveManualDocType(docType)
    setActiveManualCategory(null)  // 모드를 새로 켜거나 끌 때는 고정된 분류를 초기화
    setActiveQuestionArea(next ? "parts_manual" : null)

    if (next) {
      // ✅ 모드 켜질 때 실제로 등록된 분류 목록을 불러와서 칩으로 보여줌 (타이핑보다 훨씬 정확함)
      // ✅ 분류는 관리 화면 분류코드 기준(파일 수 포함, 이 설비에서 볼 수 있는 파일 기준) — 2026-10-24
      axios.get(`${API_URL}/api/files/categories`, { params:{ doc_type:docType, fac_code:currentFac?.fac_code } })
        .then(res => {
          const cats = res.data.items || res.data.categories || []
          setManualHasCategories(cats.length > 0)
          setMessages(m => [...m, {
            role:"bot",
            text: cats.length
              ? `${label} 모드로 전환했어요. 아래 분류에서 골라주시거나, 찾으시는 이름이나 궁금한 내용을 직접 입력해주세요.`
              : `${label} 모드로 전환했어요. 찾으시는 이름이나 궁금한 내용을 입력해주세요. ${label} 안에서만 찾아 답합니다.`,
            time:new Date(),
            components: cats.length ? [{ type:"manual_category_list", title:"분류 선택", data:cats }] : []
          }])
        })
        .catch(() => {
          setManualHasCategories(true)   // 분류를 모르면 넓은 내용 검색은 하지 않는 쪽(안전한 쪽)으로
          setMessages(m => [...m, {
            role:"bot", text:`${label} 모드로 전환했어요. 찾으시는 이름을 직접 입력해주세요.`, time:new Date()
          }])
        })
    } else {
      // ✅ "질문 종료" 누르면 조용히 평소모드로 돌아가는 대신, 맨 처음 봤던 안내문구+선택 칩을 다시 보여줌
      setMessages(m => [...m, { role:"bot", text:buildIntroText(), time:new Date(), showQuickChips:true }])
    }
  }

  // 2026-12-16: 상태바 [분류 변경] — 모드는 그대로 두고 분류 목록만 다시 보여줌
  const showManualCategories = () => {
    axios.get(`${API_URL}/api/files/categories`, { params:{ doc_type:activeManualDocType, fac_code:currentFac?.fac_code } })
      .then(res => {
        const cats = res.data.items || res.data.categories || []
        setMessages(m => [...m, {
          role:"bot",
          text: cats.length ? "다른 분류를 골라주세요." : `${activeManualDocType}에 등록된 분류가 없어요. 이름을 직접 입력해주세요.`,
          time:new Date(),
          components: cats.length ? [{ type:"manual_category_list", title:"분류 선택", data:cats }] : []
        }])
      })
      .catch(() => setMessages(m => [...m, { role:"bot", text:"분류 목록을 불러오지 못했어요.", time:new Date() }]))
  }

  // ✅ "설비, 판넬 부품에 대해 궁금하신가요?" 클릭 시 호출 — 부품매뉴얼은 enterManualMode의 특수사례
  const togglePartsManualMode = () => {
    enterManualMode("부품매뉴얼", "부품매뉴얼")
  }

  // ✅ 상태바의 "← 질문 종료" 버튼 전용 — 지금 어느 doc_type 모드든 상관없이 항상 확실히 꺼짐
  //    (enterManualMode를 재사용하면, 지금 켜진 게 부품매뉴얼이 아닐 때 오히려 부품매뉴얼로
  //     "전환"돼버리는 버그가 있어서 별도 함수로 분리함)
  const exitManualMode = () => {
    setPartsManualMode(false)
    setActiveManualCategory(null)
    setActiveQuestionArea(null)
    setMessages(m => [...m, { role:"bot", text:buildIntroText(), time:new Date(), showQuickChips:true }])
  }

  // ✅ "설비상태조회" 칩 — 켜지면 이후 입력이 ez_scada 실시간 알람/온도 조회로 감
  // ✅ "🖥️ 설비상태조회" 칩 — LOT/제품과 동일한 패턴으로 "주소/코멘트를 아는지" 먼저 물어봄
  const startEquipmentStatusLookup = () => {
    setActiveQuestionArea("equipment_status")
    setMessages(prev => [...prev, {
      role:"bot", text:"PLC값을 조회할 주소, 코멘트에 대해 알고 계신가요?", time:new Date(),
      equipmentAddrChoice:true
    }])
  }

  // ✅ 예: 다음 입력을 태그 조회/쓰기로 바로 보냄 (LOT/제품의 "정확히 압니다"와 동일 패턴)
  //    아니오: 확대 모달(폴더별 탭 + 태그목록)을 열어줌
  const chooseEquipmentAddrKnown = (known) => {
    if (known) {
      setAwaitingTagQuery(true)
      setMessages(prev => [...prev, {
        role:"bot",
        text:"조회하거나 쓸 주소/명칭을 입력해주세요. 예: 'M300값 보여줘', '1존 SV 850으로 써줘'",
        time:new Date()
      }])
    } else {
      window.top.postMessage({
        type:"OPEN_MODAL", title:"설비상태조회",
        data:{ sessionId, userId }, tableType:"equipment_status"
      }, "*")
    }
  }

  // ✅ "M300값 보여줘" / "1존 SV 850으로 써줘" 같은 주소/명칭 기반 조회·쓰기
  const askTagQuery = async (question) => {
    if (!question || loading) return
    setLoading(true)
    setMessages(prev => [...prev, { role:"user", text:question, time:new Date() }])
    try {
      const res = await axios.post(`${API_URL}/api/chat/equipment-status/tag-query`, {
        session_id: sessionId, question, user_id: userId
      })
      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }
      setMessages(prev => [...prev, {
        role:"bot", text:res.data.answer, source:res.data.source, time:new Date(),
        chat_log_id:res.data.chat_log_id, show_feedback:res.data.show_feedback, feedback:null
      }])
    } catch (e) {
      console.error("태그 조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"조회 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
      refreshTokenUsage()
    }
  }

  const toggleEquipmentStatusMode = () => {
    const next = !equipmentStatusMode
    setEquipmentStatusMode(next)
    if (next) {
      setMessages(m => [...m, {
        role:"bot",
        text:"설비상태조회 모드로 전환했어요. 예: '지금 알람 몇 개 켜져있어?', '1존 온도 몇도야?'",
        time:new Date()
      }])
    } else {
      setMessages(m => [...m, { role:"bot", text:buildIntroText(), time:new Date(), showQuickChips:true }])
    }
  }

  const askEquipmentStatus = async (question) => {
    if (!question || loading) return
    setLoading(true)
    setMessages(prev => [...prev, { role:"user", text:question, time:new Date() }])
    try {
      const res = await axios.post(`${API_URL}/api/chat/equipment-status`, {
        session_id: sessionId, question
      })
      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }
      setMessages(prev => [...prev, {
        role:"bot", text:res.data.answer, source:res.data.source, time:new Date(),
        chat_log_id:res.data.chat_log_id, show_feedback:res.data.show_feedback, feedback:null
      }])
    } catch (e) {
      console.error("설비상태조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"조회 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
      refreshTokenUsage()
    }
  }

  // =============================================
  // ✅ "PLC 입출력" — 주소/코멘트 입력 → 후보 선택 → 래더 모달 (md/plc-flow-contract.md §5)
  //    대화창에는 후보와 안내만 두고, PLC 값·판정 근거·설명은 모달(PlcIoModal)에 보여준다.
  //    ⚠️ 읽기 전용. user_id 는 지금 위젯 URL의 값이고, 나중에 MES 로그인 계정으로 바뀔 예정.
  // =============================================
  const PLC_PROMPT = "확인할 PLC 주소나 코멘트를 입력해주세요. 예: 'M132', '승온'"

  // 고르기 전에 입력한 질문 — PLC를 고르면 바로 그 질문으로 찾는다 (2026-12-08)
  const pendingPlcQueryRef = useRef(null)

  const choosePlc = (plc) => {
    setPlcIo(plc)
    const pending = pendingPlcQueryRef.current
    pendingPlcQueryRef.current = null
    if (pending) {
      setMessages(prev => [...prev, { role:"bot", text:`${plc.plcName} (${plc.plcCode})를 선택했습니다. '${pending}'(으)로 찾습니다.`, time:new Date() }])
      searchPlcDevices(pending, plc, false)
      return
    }
    setMessages(prev => [...prev, { role:"bot", text:`${plc.plcName} (${plc.plcCode})를 선택했습니다. ${PLC_PROMPT}`, time:new Date() }])
    showActiveFaults(plc)   // 2026-12-15: 고른 PLC의 켜진 출력·비트 목록을 이어서 보여 준다
  }

  // PLC를 안 고른 채 입력하면 — 고르기 버튼을 다시 보여 준다 (목록이 위로 밀려 안 보이던 문제, 2026-12-08)
  const askPlcChoice = async (question) => {
    setMessages(prev => [...prev, { role:"user", text:question, time:new Date() }])
    try {
      const res = await axios.get(`${API_URL}/api/chat/plc/plcs`, { params:{ session_id:sessionId, user_id:userId } })
      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }
      const plcs = res.data.plcs || []
      if (plcs.length === 0) {
        setMessages(prev => [...prev, { role:"bot", text:"이 설비에 연결된 PLC가 없습니다. 관리포털 PLC관리에서 설비에 PLC를 연결해주세요.", time:new Date() }])
        return
      }
      if (plcs.length === 1) {
        setPlcIo(plcs[0])
        await searchPlcDevices(question, plcs[0], false)
        return
      }
      pendingPlcQueryRef.current = question
      setMessages(prev => [...prev, { role:"bot", text:"먼저 확인할 PLC를 골라주세요. 고르면 입력하신 내용으로 바로 찾습니다.", time:new Date(), plcChoices:plcs }])
    } catch (e) {
      console.error("PLC 목록 조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"PLC 목록을 불러오지 못했습니다.", time:new Date() }])
    }
  }

  const startPlcIo = async () => {
    setActiveQuestionArea("plc_io")
    setPlcIo(null)
    pendingPlcQueryRef.current = null
    try {
      const res = await axios.get(`${API_URL}/api/chat/plc/plcs`, { params:{ session_id:sessionId, user_id:userId } })
      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }
      const plcs = res.data.plcs || []
      if (plcs.length === 1) {
        setPlcIo(plcs[0])
        setMessages(prev => [...prev, { role:"bot", text:`PLC 입출력 확인 — ${PLC_PROMPT}`, time:new Date() }])
        showActiveFaults(plcs[0])
      } else if (plcs.length > 1) {
        // 2026-12-15: 목록(켜진 출력·비트)은 먼저 보여 주지 않고, 설비(PLC)를 고른 뒤 그 PLC 것만 보여 준다
        setMessages(prev => [...prev, { role:"bot", text:"이 설비에 연결된 PLC가 여러 대입니다. 확인할 설비(PLC)를 먼저 골라주세요.", time:new Date(), plcChoices:plcs }])
      } else {
        setMessages(prev => [...prev, { role:"bot", text:"이 설비에 연결된 PLC가 없습니다. 관리포털 PLC관리에서 설비에 PLC를 연결해주세요.", time:new Date() }])
      }
    } catch (e) {
      console.error("PLC 목록 조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"PLC 목록을 불러오지 못했습니다.", time:new Date() }])
    }
  }

  // ✅ 지금 켜져 있는 "ON이면 이상" 신호 — 칩을 누르면 먼저 보여 준다 (2026-12-02)
  //    고르면 간단 요약(언제부터 · 켜지면 멈추는 출력) → [▶ 차근차근 점검]. 주소·낱말 입력은 그대로 된다.
  // 알림 배너 — 설비알람·기준정보알람·경도값알람 (2026-12-02). 60초마다, 설비·세션이 바뀌면 다시
  useEffect(() => {
    if (!currentFac?.fac_code || !sessionId) { setNotices(null); return }
    let stop = false
    const fac = currentFac.fac_code
    // 2026-12-08: 패턴알람 [테스트] 시연 중(서버 fastPoll)이면 10초마다
    let id = null
    const poll = () => axios.get(`${API_URL}/api/chat/notices`, { params:{ session_id:sessionId, user_id:userId }, timeout:60000 })
      .then(({ data }) => { if (!stop) setNotices(data?.error ? null : { ...data, facCode:fac }); return Boolean(data?.fastPoll) })
      .catch(() => { if (!stop) setNotices(null); return false })
      .then(fast => { if (!stop) id = setTimeout(poll, fast ? 10000 : 60000) })
    poll()
    return () => { stop = true; clearTimeout(id) }
  }, [currentFac?.fac_code, sessionId, userId, noticeTick])

  const noticeKey = (notices?.items || []).map(n => `${n.id}:${n.level}`).join(",")

  // 새 알람 판정 (2026-12-07) — 같은 조회 결과(notices)를 쓴다. 본 id는 사용자+설비별 localStorage(최근 500개).
  //   처음 보는 설비면 지금 것은 본 것으로 두되, 10분 안에 생긴 '발생'(fault)은 띄운다.
  useEffect(() => {
    const fac = notices?.facCode
    if (!fac || !Array.isArray(notices.items)) return
    const key = noticeSeenKey(userId, fac)
    const items = notices.items.filter(n => n && n.id != null)
    const seen = readSeenNotices(key)
    let fresh
    if (seen === null) {
      const now = Date.now()
      fresh = items.filter(n => n.level === "fault" && now - new Date(n.occurredAt).getTime() <= 10 * 60000)
      markNoticesSeen(key, items.filter(n => !fresh.includes(n)).map(noticeToken))   // 빈 목록이어도 키를 만든다
    } else {
      fresh = items.filter(n => !isNoticeSeen(seen, n))
    }
    setNoticeAlert(prev => {
      const liveIds = new Set(items.map(n => String(n.id)))
      // 대기 중이던 것 중 목록에서 사라진(완료·조치완료) 것은 빼고 본 것으로
      const kept = prev && prev.facCode === fac ? prev.items.filter(n => liveIds.has(String(n.id))) : []
      if (prev && prev.facCode === fac) {
        const gone = prev.items.filter(n => !liveIds.has(String(n.id))).map(noticeToken)
        if (gone.length) markNoticesSeen(key, gone)
      }
      const merged = [...kept.map(k => items.find(n => String(n.id) === String(k.id)) || k),
                      ...fresh.filter(n => !kept.some(k => String(k.id) === String(n.id)))]
      if (!merged.length) return null
      return { facCode:fac, items:merged }
    })
  }, [notices, userId])

  const closeNoticeAlert = () => {
    if (noticeAlert) markNoticesSeen(noticeSeenKey(userId, noticeAlert.facCode), noticeAlert.items.map(noticeToken))
    setNoticeAlert(null)
  }
  const noticeAlertBlocked = showNoticeList || showNoticeHistory || showFacPopup || showNewRoomPopup ||
                             showRoomListPopup || showSettingsPopup || showDemoScriptPopup

  const showActiveFaults = async (plc = null) => {
    const key = `active-${Date.now()}`
    const who = plc?.plcCode ? `${plc.plcName} (${plc.plcCode})의 ` : ""
    setMessages(prev => [...prev, { role:"bot", time:new Date(), activeKey:key, text:`${who}지금 ON되어 있는 출력(Y)·비트(M 등)를 확인하고 있습니다…\n  · 입력 X는 빼고 봅니다` }])
    let msg
    try {
      const { data:d } = await axios.get(`${API_URL}/api/chat/plc/active`, { params:{ session_id:sessionId, user_id:userId, plc_code:plc?.plcCode || "" }, timeout:30000 })
      if (d.error) msg = { text:d.message }
      else {
        // 2026-12-08 — 켜진 출력·비트(알람 아닌 것). 예전 이상 신호 응답이면 언제부터를 붙인다
        const items = (d.items || []).map(it => it.kindText !== undefined ? it : ({ ...it, label:`${it.label} · ${it.sinceText}` }))
        const errs = (d.errors || []).length ? `\n\n[확인 못 한 곳]\n${d.errors.map(e => `  · ${e}`).join("\n")}` : ""
        const nFault = items.filter(it => it.section === "fault").length
        const nOut = items.filter(it => it.kindText === "출력" && it.section !== "fault").length
        const more = (d.total || items.length) > items.length ? ` (앞의 ${items.length}건만 표시)` : ""
        msg = items.length
          ? { text:[
                `[지금 ON되어 있는 신호]${more}`,
                `  · 이상신호 ${nFault}건 (알람·ON이면 이상인 신호)`,
                `  · 정상신호 — 출력(Y) ${nOut}건 · 비트(M 등) ${items.length - nFault - nOut}건`,
                "",
                "입력 X는 빼고, 코멘트가 있는 것만 보여 줍니다.",
                "아래에서 골라 점검하거나, 주소·낱말을 입력하세요.",
              ].join("\n") + errs, plcCandidates:items }
          : { text:[
                "[지금 ON되어 있는 신호]",
                `  · 없음 (신호 ${d.checked || 0}개 확인)`,
                "",
                "주소·낱말을 입력하세요.",
              ].join("\n") + errs }
      }
    } catch (e) {
      console.error("발생 중 이상 조회 실패", e)
      msg = { text:"입출력 신호를 확인하지 못했습니다. 주소·낱말을 입력하세요." }
    }
    setMessages(prev => prev.map(m => m.activeKey === key ? { ...m, ...msg } : m))
  }

  // 2026-12-16: PLC 입출력 모달을 닫으면(닫기·X·바깥 누르기) 그 PLC의 지금 켜져 있는 신호 목록을 다시 보여 준다
  const lastPlcModalRef = useRef(null)
  const afterPlcModalCloseRef = useRef(null)
  afterPlcModalCloseRef.current = () => {
    const p = lastPlcModalRef.current
    if (p?.plcCode) showActiveFaults(p)
  }

  // 진단 결과 문구 — 간단 요약(있으면)을 맨 위에
  const plcDiagText = (d) => (d.brief ? `${d.brief}\n\n` : "") + plcSummaryText(d)

  const searchPlcDevices = async (keyword, plc = plcIo, echo = true) => {
    if (!keyword || loading || !plc) return
    setLoading(true)
    if (echo) setMessages(prev => [...prev, { role:"user", text:keyword, time:new Date() }])
    try {
      const res = await axios.get(`${API_URL}/api/chat/plc/search`, {
        params:{ session_id:sessionId, user_id:userId, plc_code:plc.plcCode, q:keyword }
      })
      if (res.data.error) {
        setMessages(prev => [...prev, { role:"bot", text:res.data.message, time:new Date() }])
        return
      }
      const items = res.data.items || []
      setMessages(prev => [...prev, items.length === 0
        ? { role:"bot", text:`'${keyword}'에 해당하는 주소나 코멘트를 찾지 못했습니다. 다른 주소나 낱말로 입력해주세요.`, time:new Date() }
        : { role:"bot", text:`${items.length}건을 찾았습니다.${res.data.statusSummary ? ` 지금 상태: ${res.data.statusSummary}.` : ""} 확인할 주소를 골라주세요.`, time:new Date(), plcCandidates:items }])
    } catch (e) {
      console.error("PLC 주소 검색 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"검색 중 오류가 발생했습니다.", time:new Date() }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ 후보를 고르면 대화창에서 바로 진단 — 판정 결과와 막고 있는 조건을 말풍선에 먼저 보여 준다 (2026-11-26 사용자 요청)
  //    래더(그림·판정 근거 전체)는 그 말풍선의 [⛶ 래더 보기] → 모달. 모달에는 이 진단 결과를 넘겨 다시 읽지 않게 한다.
  //    DB에 없던 설명(LLM)은 뒤이어 받아 같은 말풍선에 붙인다.
  const diagnosePlc = async (item) => {
    if (loading) return
    const it = { ...item, plcCode: item.plcCode || plcIo?.plcCode }
    const key = `plc-${Date.now()}`
    const body = { session_id:sessionId, user_id:userId, plc_code:it.plcCode, device:it.device }
    setLoading(true)
    setMessages(prev => [...prev, { role:"user", text:it.label, time:new Date() }])
    try {
      const { data:d } = await axios.post(`${API_URL}/api/chat/plc/diagnose`, body, { timeout:60000 })
      if (d.error) {
        setMessages(prev => [...prev, { role:"bot", text:d.message || "진단하지 못했습니다.", time:new Date() }])
        return
      }
      setMessages(prev => [...prev, { role:"bot", time:new Date(), plcKey:key, plcReopen:it, plcDiag:d,
                                      text:plcDiagText(d) + (d.pendingExplain ? "\n\n(설명을 만드는 중…)" : "") }])
      if (d.pendingExplain) {
        axios.post(`${API_URL}/api/chat/plc/explain`, body, { timeout:120000 })
          .then(({ data:e }) => {
            const merged = e.error ? { ...d, pendingExplain:false }
              : { ...d, answer:e.answer, explanations:e.explanations, io:e.io || d.io, parts:e.parts || d.parts,
                  signals:e.signals || d.signals, pendingExplain:false }
            setMessages(prev => prev.map(m => m.plcKey === key ? { ...m, plcDiag:merged, text:plcDiagText(merged) } : m))
          })
          .catch(err => {
            console.error("[EZ BOT][PLC] 설명 생성 실패:", err)
            setMessages(prev => prev.map(m => m.plcKey === key ? { ...m, plcDiag:{ ...d, pendingExplain:false }, text:plcDiagText(d) } : m))
          })
      }
    } catch (e) {
      console.error("PLC 진단 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"PLC 값을 읽고 판정하지 못했습니다. 잠시 뒤 다시 시도해주세요.", time:new Date() }])
    } finally {
      setLoading(false)
    }
  }

  // ✅ 확인할 실제 신호 체크리스트 (2026-12-15) — 확인 표시는 메시지(화면)에만 둔다(저장 안 함)
  //   래더 모달 [차근차근 점검]과 BroadcastChannel로 맞춘다 (사람이 누른 쪽만 보낸다)
  const messagesRef = useRef(messages)
  messagesRef.current = messages
  const checkChannelRef = useRef(null)
  useEffect(() => {
    const ch = openCheckChannel({
      onChecks: (key, checks) => setMessages(prev => prev.map(m => m.plcKey === key ? { ...m, plcChecks: checks } : m)),
      onHello: (key) => {
        const m = messagesRef.current.find(x => x.plcKey === key)
        if (m) checkChannelRef.current?.sendChecks(key, m.plcChecks || {})
      },
    })
    checkChannelRef.current = ch
    return () => ch.close()
  }, [])
  const markPlcCheck = (key, device, status) => {
    const m = messagesRef.current.find(x => x.plcKey === key)
    const checks = { ...(m?.plcChecks || {}) }
    if (status) checks[device] = status; else delete checks[device]
    setMessages(prev => prev.map(x => x.plcKey === key ? { ...x, plcChecks: checks } : x))
    checkChannelRef.current?.sendChecks(key, checks)
  }
  const [plcRecheckKey, setPlcRecheckKey] = useState(null)
  //   [다시 진단] — 같은 말풍선을 새 결과로 바꾼다. 풀린 신호는 "풀림", [정상]인데 여전히 막는 신호는 "다시 확인"
  const rediagnosePlcMsg = async (msg) => {
    if (plcRecheckKey) return
    const it = msg.plcReopen
    const body = { session_id:sessionId, user_id:userId, plc_code:it.plcCode || plcIo?.plcCode, device:it.device }
    setPlcRecheckKey(msg.plcKey)
    try {
      const { data:d } = await axios.post(`${API_URL}/api/chat/plc/diagnose`, body, { timeout:60000 })
      if (d.error) { alert(d.message || "다시 진단하지 못했습니다."); return }
      const now = new Set(physicalItems(d).map(s => s.device))
      const before = physicalItems(msg.plcCheckDiag || msg.plcDiag)
      const checks = {}
      Object.entries(msg.plcChecks || {}).forEach(([dev, st]) => {
        if (now.has(dev)) checks[dev] = st === "ok" ? "recheck" : st
      })
      const resolved = before.filter(s => !now.has(s.device)).map(s => ({ device:s.device, comment:s.comment }))
      checkChannelRef.current?.sendChecks(msg.plcKey, checks)      // 열려 있는 래더 모달도 "다시 확인"으로
      // 일반 채팅 답변(plcCheckDiag)은 원래 답변 글을 그대로 두고 체크리스트만 새 결과로
      setMessages(prev => prev.map(m => m.plcKey !== msg.plcKey ? m
        : m.plcCheckDiag ? { ...m, plcCheckDiag:d, plcChecks:checks, plcResolved:resolved }
        : { ...m, plcDiag:d, text:plcDiagText(d), plcChecks:checks, plcResolved:resolved }))
    } catch (e) {
      console.error("[EZ BOT][PLC] 다시 진단 실패", e)
      alert("PLC 값을 읽고 판정하지 못했습니다. 잠시 뒤 다시 시도해주세요.")
    } finally {
      setPlcRecheckKey(null)
    }
  }

  // ✅ 래더 모달은 호스트(포털/MES)가 띄우는 확대 모달에 연다 — 래더가 넓어서 대화창 안에서는 보기 어렵다
  // announce=false — 이미 있는 메시지의 [⛶ 래더 보기]로 다시 열 때는 안내 메시지를 또 쌓지 않는다
  // initial — 대화창에서 이미 진단한 결과(있으면 모달이 다시 진단하지 않는다)
  // guide — 차근차근 점검 안내를 켠 채로 연다 (2026-11-30)
  // checkKey/checks — 대화 말풍선의 체크리스트와 [차근차근 점검] 확인 표시를 맞출 때 (2026-12-15)
  const openPlcModal = (item, announce = true, initial = undefined, guide = false, checkKey = undefined, checks = undefined) => {
    // 2026-12-16: 이 모달을 닫으면 그 PLC의 "지금 켜져 있는 신호" 목록을 다시 보여 주려고 기억해 둔다
    const code = item.plcCode || plcIo?.plcCode
    lastPlcModalRef.current = code ? { plcCode:code, plcName:item.plcName || (plcIo?.plcCode === code ? plcIo.plcName : code) } : null
    const payload = {
      type:"OPEN_MODAL", title:`PLC 입출력 — ${item.label}`, tableType:"plc_io",
      // plcCode — 칩 흐름은 고른 PLC, 일반 채팅의 PLC 질문은 서버가 찾아 준 PLC(item.plcCode)
      data:{ sessionId, userId, plcCode:item.plcCode || plcIo?.plcCode, device:item.device, initial, guide, checkKey, checks }
    }
    try {
      if (window.top && typeof window.top.__ezBotHandleModal === 'function') window.top.__ezBotHandleModal(payload)
      else window.top.postMessage(payload, "*")
    } catch (err) {
      console.error('[EZ BOT][PLC] 모달 열기 실패, postMessage로 폴백:', err)
      window.top.postMessage(payload, "*")
    }
    if (!announce) return
    setMessages(prev => [...prev, {
      role:"bot", time:new Date(), plcReopen:item,
      text:`${item.label} 래더를 열었습니다. 판정 결과와 PLC 값은 모달에서 확인하세요.` +
           (item.hasLadder ? "" : " (이 주소는 래더에서 출력으로 쓰이지 않아 조건이 없을 수 있습니다)")
    }])
  }

  // ✅ 칩 클릭 공용 디스패치 — 고정 3개는 각자 정해진 동작, 커스텀(doc_type 있는 것)은
  //    전부 동일하게 "그 doc_type의 매뉴얼모드"로 진입함 (품질보고서/작업보고서 등)
  const handleChipClick = (chip) => {
    if (chip.chip_key === "today_dashboard") {
      setActiveQuestionArea("dashboard")
      showTodayDashboard(currentFac?.fac_code)
    }
    else if (chip.chip_key === "parts_manual_mode") togglePartsManualMode()
    else if (chip.chip_key === "lot_product_lookup") startLotProductLookup()
    // ✅ "🖥️ PLC 입출력" 칩은 2026-10-23부터 새 래더 진단 흐름으로 간다 (옛 설비상태조회 startEquipmentStatusLookup 은 코드만 남김)
    else if (chip.chip_key === "equipment_status") startPlcIo()
    else if (chip.doc_type) enterManualMode(chip.doc_type, chip.doc_type)
  }

  // ✅ 분류 칩 클릭 시 — 타이핑 없이 정확히 일치하는 분류로 바로 검색 (제일 확실한 방법)
  const searchByCategory = async (category) => {
    if (loading) return
    setLoading(true)
    setActiveManualCategory(category)  // 이후 질문부터는 계속 이 분류로 고정
    setPartsManualMode(true)  // "매뉴얼 어떤게 있어?" 목록에서 바로 고른 경우처럼, 칩 단계를 안 거쳐도
                                //    부품매뉴얼 모드(하단 상태바 + 입력 라우팅)가 확실히 켜지게 함
    setMessages(prev => [...prev, { role:"user", text:`[분류] ${category}`, time:new Date() }])
    try {
      const res = await axios.get(`${API_URL}/api/files/search`, {
        params: { doc_type:activeManualDocType, category, fac_code:currentFac?.fac_code }
      })
      const files = res.data.files || []

      // ✅ 이 조회도 대화이력에 남김 (요약답변 없이 목록만 보여주는 경우라 전용 엔드포인트로)
      axios.post(`${API_URL}/api/files/category-viewed`, {
        session_id: sessionId, category, filenames: files.map(f => f.filename)
      }).catch(e => console.error("분류 조회 로그 남기기 실패", e))

      if (!files.length) {
        setMessages(prev => [...prev, { role:"bot", text:`'${category}' 분류에 등록된 파일이 없어요. 아래 상태바의 [분류 변경]으로 다른 분류를 골라주세요.`, time:new Date() }])
        return
      }
      setMessages(prev => [...prev, {
        role:"bot",
        text:`'${category}' 분류로 고정했어요. 이제부터 분류명 없이 질문하셔도 이 분류 안에서 찾아드려요. (다른 분류는 아래 상태바의 [분류 변경]으로 고르실 수 있어요)`,
        time:new Date(),
        components: [{ type:"manual_file_list", title:`'${category}' 부품매뉴얼 (${files.length}건)`, data:files }]
      }])
      // 2026-12-16: 부품매뉴얼은 분류를 고른 뒤 질문·답변을 받는 흐름이라 분류 목록을 바로 다시 띄우지 않음 → 상태바 [분류 변경]으로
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
        ? { doc_type:activeManualDocType, category:activeManualCategory, fac_code:currentFac?.fac_code }
        : { doc_type:activeManualDocType, q:query, fac_code:currentFac?.fac_code }

      const res = await axios.get(`${API_URL}/api/files/search`, { params: searchParams })
      let files = res.data.files || []

      // ✅ 2단계 분류가 없는 문서종류(사용자매뉴얼·품질보고서 등)는 그 종류가 곧 "선택한 분류"다 — 이름(파일명·제품명)으로
      //    못 찾았으면 그 종류에서 이 설비가 볼 수 있는 파일 안에서 내용 검색을 한다. 단 확신 기준점 이상 근거만(strict).
      //    ⚠️ 분류가 있는 부품매뉴얼은 예전처럼 "분류를 골라 주세요" — 40여 개 전체를 넓게 찾으면 무관한 질문도
      //       기준점을 넘어(실측 0.55 안팎) LLM이 지어낸 답이 나왔다 (2026-10-24 "김치찌개 레시피")
      let broadened = false
      if (!files.length && !activeManualCategory && !manualHasCategories) {
        const all = await axios.get(`${API_URL}/api/files/search`, {
          params:{ doc_type:activeManualDocType, fac_code:currentFac?.fac_code }
        })
        files = all.data.files || []
        broadened = true
      }

      if (!files.length) {
        setMessages(prev => [...prev, {
          role:"bot", text:`'${query}' 관련 ${activeManualDocType}을(를) 찾지 못했어요. 위의 분류에서 선택해보시거나, 다른 이름으로 다시 시도해보시겠어요?`, time:new Date()
        }])
        return
      }

      // ✅ 찾은 파일들 안에서만 내용을 조합해 답변 + 참고 페이지도 같이 만들어봄
      //    (이 파일들 밖의 다른 매뉴얼 내용은 절대 안 섞이게 file_ids로 스코프를 좁혀서 요청)
      let answerBlock = null
      let pagesByFile = []
      try {
        const ansRes = await axios.post(`${API_URL}/api/files/manual-answer`, {
          query, file_ids: files.map(f => f.id), session_id: sessionId, strict: broadened
        })
        if (broadened) {
          // ✅ 종류 전체에서 내용 검색한 경우 — 근거가 없으면 지금까지처럼 "찾지 못했어요", 있으면 실제로 쓰인 파일만 목록에
          const used = new Set((ansRes.data.used_file_ids || []).map(String))
          const notFound = !ansRes.data.answer || String(ansRes.data.answer).startsWith("매뉴얼에서 관련 내용을 찾지 못했습니다")
          if (notFound || used.size === 0) {
            setMessages(prev => [...prev, {
              role:"bot", text:`'${query}' 관련 내용을 ${activeManualDocType}에서 찾지 못했어요. 위의 분류에서 선택해보시거나, 다른 이름으로 다시 시도해보시겠어요?`, time:new Date()
            }])
            return
          }
          files = files.filter(f => used.has(String(f.id)))
        }
        if (ansRes.data.answer) {
          pagesByFile = ansRes.data.pages_by_file || []
          answerBlock = ansRes.data.answer  // 페이지는 텍스트로 안 붙이고, 아래 클릭형 컴포넌트로 따로 보여줌
        } else if (ansRes.data.not_found) {
          // ✅ 서버 근거 검사에서 걸림(LLM이 매뉴얼에 없는 내용을 지어냈거나 못 찾았다고 함) — 2026-10-25
          answerBlock = `'${query}' 관련 내용을 ${activeManualCategory || activeManualDocType} 매뉴얼에서 찾지 못했어요. 아래 파일을 직접 열람해서 확인해보시겠어요?`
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
        title: broadened
          ? `'${query}' 내용이 들어 있는 ${activeManualDocType} (${files.length}건)`
          : `'${query}' 관련 ${activeManualDocType} (${files.length}건)`,
        data:files,
        pagesByFile  // 파일별로 자기한테 맞는 페이지를 따로 찾아서 보여주게 전체 맵을 넘김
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
      refreshTokenUsage()
    }
  }

  // ✅ 부품매뉴얼 파일 클릭 시 — 요약 없이 원본 파일을 모달로 그대로 열어줌
  // ✅ 부품매뉴얼 파일 클릭 시 — 알람표의 "⛶ 확대"와 동일한 경로(OPEN_MODAL)로 로더에 위임.
  //    로더가 별도의 큰 모달 iframe(ModalViewer)을 띄워주므로, 여기선 채팅창 안 작은 모달을 안 씀
  const openManualFile = (file, jumpPage) => {
    const ext = (file.filename.split(".").pop() || "").toLowerCase()
    const isExcel = ext === "xlsx" || ext === "xls"
    const isWord  = ext === "docx"

    var tableType = "pdf_viewer"
    if (isExcel) tableType = "excel_viewer"
    else if (isWord) tableType = "word_viewer"

    window.top.postMessage({
      type: "OPEN_MODAL",
      title: file.filename,
      tableType: tableType,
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
        session_id:sessionId, fac_code:facCode, remember, user_id:userId
      })
      setShowFacPopup(false)
      setFacForceSelect(false)
      await ensureInitialRoom(facCode, facilities)
    } catch (e) { console.error("설비 선택 실패", e) }
  }

  // ✅ 설정 패널 안에서 설비만 바꿀 때 — 팝업 안 닫고 지금 대화방(세션)의 설비만 조용히 갱신
  // ✅ 예전엔 지금 방의 설비만 조용히 바꿔치기했는데, 그러면 이전 대화 내용이랑 설비가
  //    안 맞게 남아서 헷갈릴 수 있음 — 그래서 설비를 바꾸면 그 설비로 새 대화창을 만들어서 시작함
  //    (createRoom을 그대로 재사용 — 이름을 안 주면 서버가 "새로운 대화 - N"으로 자동 채번함)
  // ✅ 예전엔 설정에서 설비를 바꾸면 바로 새 대화방을 만들었는데,
  //    이제는 그 설비의 대화이력을 먼저 보여주고 — 사용자가 기존 방으로 이동하거나
  //    "새 대화" 버튼을 직접 눌러야만 새로 만들어지게 함
  const saveFacilityInSettings = async (facCode) => {
    const fac = facilities.find(f => f.fac_code === facCode)
    await loadRooms(facCode)
    setRoomListTargetFac({ fac_code:facCode, fac_name:fac?.fac_name })
    setShowRoomListPopup(true)
  }

  const formatTime = (date) =>
    date.toLocaleTimeString("ko-KR", { hour:"2-digit", minute:"2-digit", second:"2-digit" })

  // ✅ 채팅창 헤더를 누르고 있으면 창 전체(부모 페이지 쪽 팝업)를 옮길 수 있게 —
  //    이 창 자체는 iframe 안에 있어서, 실제 이동은 부모(chatbot-loader.js)가 해야 함.
  //    그래서 커서 좌표를 postMessage로 계속 전달만 하고, 실제 위치 계산/저장은 로더가 함.
  const popupDraggingRef = useRef(false)

  const startPopupHeaderDrag = (e) => {
    // 헤더 오른쪽의 버튼들(➕/📜/⚙️ 등)을 누른 거면 드래그 시작 안 함 — 그 버튼 자체 클릭이 우선
    if (e.target.closest("button")) return
    popupDraggingRef.current = true
    window.top.postMessage({ type:"EZ_BOT_POPUP_DRAG_START", x:e.screenX, y:e.screenY }, "*")
    window.addEventListener("mousemove", onPopupHeaderDragMove)
    window.addEventListener("mouseup", endPopupHeaderDrag)
  }

  const onPopupHeaderDragMove = (e) => {
    if (!popupDraggingRef.current) return
    window.top.postMessage({ type:"EZ_BOT_POPUP_DRAG_MOVE", x:e.screenX, y:e.screenY }, "*")
  }

  const endPopupHeaderDrag = () => {
    if (!popupDraggingRef.current) return
    popupDraggingRef.current = false
    window.top.postMessage({ type:"EZ_BOT_POPUP_DRAG_END" }, "*")
    window.removeEventListener("mousemove", onPopupHeaderDragMove)
    window.removeEventListener("mouseup", endPopupHeaderDrag)
  }

  // ✅ 질문 하나 처리 끝날 때마다 이 방의 최신 토큰 사용량을 다시 받아와서 게이지에 반영
  const refreshTokenUsage = async () => {
    if (!currentRoomId) return
    try {
      const res = await axios.get(`${API_URL}/api/rooms/${currentRoomId}/token-usage`)
      setTokenUsage(res.data.token_usage || 0)
      setTokenUsageThreshold(res.data.token_usage_threshold || 8000)
    } catch (e) { console.error("토큰 사용량 조회 실패", e) }
  }

  const sendMessage = async (text=null) => {
    const question = text || input
    if (!question.trim()) return
    if (!currentFac) { setFacForceSelect(true); setShowFacPopup(true); return }

    // ✅ "정확한 LOT를 압니다" 이후 다음 입력은 그 LOT번호로 바로 조회
    if (awaitingExactLot) {
      setAwaitingExactLot(false)
      setInput("")
      setMessages(prev => [...prev, { role:"user", text:question, time:new Date() }])
      await selectLot(question.trim())
      return
    }

    if (awaitingExactProduct) {
      setAwaitingExactProduct(false)
      setInput("")
      setMessages(prev => [...prev, { role:"user", text:question, time:new Date() }])
      await searchLotsByProduct(question.trim())
      return
    }

    if (awaitingTagQuery) {
      setAwaitingTagQuery(false)
      setInput("")
      await askTagQuery(question.trim())
      return
    }

    // ✅ 부품매뉴얼 모드면 일반 질문(LLM)이 아니라 파일 찾기로 감
    if (partsManualMode) {
      setInput("")
      await searchPartsManual(question.trim())
      return
    }

    // ✅ 설비상태조회 모드면 ez_scada 실시간 조회로 감
    if (equipmentStatusMode) {
      setInput("")
      await askEquipmentStatus(question.trim())
      return
    }

    // ✅ "PLC 입출력" 중이면 입력은 주소/코멘트 검색으로 간다 (질문영역을 바꾸기 전까지 계속)
    if (activeQuestionArea === "plc_io") {
      setInput("")
      if (!plcIo) {
        await askPlcChoice(question.trim())
        return
      }
      await searchPlcDevices(question.trim())
      return
    }

    const sendTime = new Date()
    setMessages(prev => [...prev, { role:"user", text:question, time:sendTime }])
    setInput("")
    setLoading(true)

    try {
      const response = await axios.post(`${API_URL}/api/chat`, {
        question, session_id:sessionId, user_id:userId    // user_id — PLC 질문 권한 확인용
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
        feedback:      null,
        // ✅ 일반 채팅의 PLC 질문("M132 왜 안 켜져?") — 답 아래 [⛶ 래더 보기]로 칩 흐름과 같은 래더 모달을 연다
        plcReopen:     response.data.plc || undefined,
        // ✅ 주소 없이 "모터가 안돌아" — 코멘트에서 찾은 주소 후보 (2026-11-30). 고르면 칩 흐름과 같은 진단
        plcCandidates: response.data.plc_candidates || undefined,
        // ✅ 확인할 실제 신호 체크리스트 (2026-12-15) — 래더 모달에 넘기는 plcDiag(전체 결과)와 따로 둔다
        plcCheckDiag:  response.data.plc_diag || undefined,
        plcKey:        response.data.plc_diag ? `plc-${Date.now()}` : undefined
      }])
    } catch (error) {
      setMessages(prev => [...prev, {
        role:"bot", text:"오류가 발생했습니다. 다시 시도해주세요.", time:new Date()
      }])
    } finally {
      setLoading(false)
      refreshTokenUsage()
    }
  }

  // opts.relist — 목록에서 골랐으면, 정보를 다 보여준 뒤 같은 목록을 다시 띄운다 (2026-12-16)
  const selectLot = async (lotNo, opts = {}) => {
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
      pushRelist(opts.relist, "다른 LOT도 보시겠어요? 아래에서 선택해주세요.")
    } catch (error) {
      setMessages(prev => [...prev, {
        role:"bot", text:"오류가 발생했습니다. 다시 시도해주세요.", time:new Date()
      }])
    } finally {
      setLoading(false)
      refreshTokenUsage()
    }
  }

  const selectAlarm = async (alarmNm, opts = {}) => {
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
      pushRelist(opts.relist, "다른 알람도 보시겠어요? 아래에서 선택해주세요.")
    } catch (error) {
      setMessages(prev => [...prev, {
        role:"bot", text:"오류가 발생했습니다. 다시 시도해주세요.", time:new Date()
      }])
    } finally {
      setLoading(false)
      refreshTokenUsage()
    }
  }

  // 알림의 기준정보 — 확대창의 [기준정보 확인]이 대화창에 맡긴 것 (작은 모달과 같은 API)
  const showNoticeStandard = async (id) => {
    try {
      const { data } = await axios.get(`${API_URL}/api/chat/notices/${id}/standard`,
        { params:{ session_id:sessionId, user_id:userId }, timeout:30000 })
      const text = data?.error ? (data.message || "기준정보를 불러오지 못했습니다.") : (data.text || "")
      setMessages(prev => [...prev, { role:"bot", text, time:new Date() }])
    } catch (e) {
      console.error("기준정보 조회 실패", e)
      setMessages(prev => [...prev, { role:"bot", text:"기준정보를 불러오지 못했습니다.", time:new Date() }])
    }
  }
  // 표 [확대] — 호스트 확대창으로 (2026-12-03)
  //   2026-12-15: 위젯만 단독으로 연 경우(호스트 없음)는 위젯 안 가운데 창으로
  const expandPlcTable = ({ items, multiPlc, active }) => {
    const title = `PLC 입출력 — ${active ? "이상 상태인 입출력 신호" : "주소 검색 결과"} (${currentFac?.fac_name || ""})`
    expandTable({ tableType:"plc_active", data:{ items, multiPlc }, title })
  }
  const expandNotices = (tableType, filter) => openHostModal({
    type:"OPEN_MODAL", tableType,
    title: `알림 — ${currentFac?.fac_name || ""}`,   // 창 안에서 목록/이력을 오가므로 제목은 공통, 구분은 창 안 왼쪽 위 글자로
    data:{ sessionId, userId, facName:currentFac?.fac_name || "", filter },
  })

  // ✅ 확대(모달)창에서 행을 선택하면, 로더(chatbot-loader.js)가 이 메시지로
  //    중계해줌 — 별도 iframe이라 거기서 직접 이 함수들을 못 부르기 때문
  useEffect(() => {
    function handleModalAction(e) {
      const msg = e.data
      if (!msg) return
      // 위젯 단독이면 확대창(위젯 안 가운데 창)이 보낸 EZ_BOT_MODAL_ACTION 이 중계 없이 바로 온다 — 창을 닫고 같은 처리
      // 위젯 단독이면 확대창 안의 [닫기](PLC 입출력·알림 목록 등)가 보낸 닫기 요청도 여기로 온다 (2026-12-16)
      if (msg.type === "EZ_BOT_CLOSE_MODAL" && !isHosted()) { setLocalExpand(null); return }
      // 관리 화면(호스트)이 PLC 입출력 모달을 닫았다고 알려 줌 → 켜져 있는 신호 목록 (2026-12-16)
      if (msg.type === "EZ_BOT_MODAL_CLOSED" && msg.tableType === "plc_io") { afterPlcModalCloseRef.current?.(); return }
      if (msg.type === "EZ_BOT_MODAL_ACTION" && !isHosted()) setLocalExpand(null)
      else if (msg.type !== "EZ_BOT_APPLY_MODAL_ACTION") return
      if (msg.action === "selectCategory") searchByCategory(msg.payload?.category, { relist: msg.payload?.relist })
      else if (msg.action === "selectFile") openManualFile(msg.payload)
      else if (msg.action === "selectLot") selectLot(msg.payload?.lot_no, {
        relist: msg.payload?.relistRows?.length
          ? withRelist({ type:"lot_select_table", title:"검색한 LOT (선택하면 상세정보를 보여드려요)", data:msg.payload.relistRows }).relist
          : msg.payload?.relist })
      else if (msg.action === "selectProduct") showProductLots(msg.payload || {})
      else if (msg.action === "selectAlarm" && msg.payload?.alarm_nm) selectAlarm(msg.payload.alarm_nm, { relist: msg.payload?.relist })
      // 확대창의 PLC 입출력 표 / 알림 목록에서 고른 것 (2026-12-03)
      else if (msg.action === "plc_diagnose" && msg.payload?.item) diagnosePlc(msg.payload.item)
      else if (msg.action === "notice_standard" && msg.payload?.id) showNoticeStandard(msg.payload.id)
      else if (msg.action === "notice_plc" && msg.payload?.item) {
        // 호스트가 확대창을 닫은 뒤에 래더 모달을 새로 열도록 한 박자 늦춘다
        const { item, guide } = msg.payload
        setTimeout(() => guide ? openPlcModal(item, false, undefined, true) : openPlcModal(item, false), 120)
      }
    }
    window.addEventListener("message", handleModalAction)
    return () => window.removeEventListener("message", handleModalAction)
  }, [searchByCategory, openManualFile, selectLot, showProductLots, selectAlarm, diagnosePlc, openPlcModal, showNoticeStandard])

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

  useEffect(() => {
    if (sugSkip.current) { sugSkip.current = false; return }
    const q = input.trim()
    if (!q || loading) { setSugItems([]); setSugOpen(false); return }
    let alive = true
    const t = setTimeout(() => {
      axios.get(`${API_URL}/api/chat/suggest`, { params:{ q, fac_code: currentFac?.fac_code || "", plc_code: (activeQuestionArea === "plc_io" && plcIo?.plcCode) || "" } })
        .then(res => { if (!alive) return; const items = res.data?.items || []; setSugItems(items); setSugIdx(-1); setSugOpen(items.length > 0) })
        .catch(() => { if (alive) { setSugItems([]); setSugOpen(false) } })
    }, 150)
    return () => { alive = false; clearTimeout(t) }
  }, [input, currentFac?.fac_code, loading, activeQuestionArea, plcIo?.plcCode])

  const closeSuggest = () => { setSugOpen(false); setSugIdx(-1) }
  const pickSuggest = (item) => { sugSkip.current = true; setInput(item.text); setSugItems([]); closeSuggest() }
  // 주소 줄 — 왼쪽(주소)·오른쪽(이름)을 누르면 그 PLC 에서 그 글자로 바로 조회 (PLC 입출력 주소/코멘트 검색과 같은 흐름)
  const lookupDevice = (item, text) => {
    sugSkip.current = true; setInput(""); setSugItems([]); closeSuggest()
    searchPlcDevices(text, { plcCode: item.plc })
  }

  const handleKeyDown = (e) => {
    if (e.nativeEvent?.isComposing) return            // 한글 조합 중 Enter 두 번 처리 방지
    if (sugOpen && sugItems.length) {
      if (e.key === "ArrowDown") { e.preventDefault(); setSugIdx(i => Math.min(i + 1, sugItems.length - 1)); return }
      if (e.key === "ArrowUp")   { e.preventDefault(); setSugIdx(i => Math.max(i - 1, -1)); return }
      if (e.key === "Escape")    { closeSuggest(); return }
      if ((e.key === "Enter" || e.key === "Tab") && sugIdx >= 0) {
        e.preventDefault()
        const it = sugItems[sugIdx]
        if (it.kind === "주소" && e.key === "Enter") lookupDevice(it, it.device)   // Enter = 주소로 조회, Tab = 입력칸에 넣기
        else pickSuggest(it)
        return
      }
    }
    if (e.key==="Enter") { sugSkip.current = true; closeSuggest(); sendMessage() }
  }

  // ✅ "대화 가이드" 플로팅 버튼용 — 가장 최근 가이드(칩) 메시지의 인덱스 (그 메시지가 스크롤로 안 보이면 배너를 띄움)
  const uiZoom = (Number(userSettings.font_size) || FONT_SIZE_RANGE.default) / FONT_SIZE_RANGE.default
  const lastGuideIdx = messages.reduce((last, m, i) => (m.showQuickChips ? i : last), -1)

  return (
    <div style={{ ...styles.container, ...themeVars(userSettings.theme_color, headerKey) }}>
      <InjectCSS />

      {localExpand && (
        <div style={modalStyles.overlay}>{/* 2026-12-22: 배경을 눌러도 닫히지 않는다(사용자 요청) */}
          <div style={localExpand.tableType === "plc_io"
                 ? { ...modalStyles.container, width:"99vw", maxWidth:"none", height:"94vh" }   /* 2026-12-22 래더 오른쪽 잘림 */
                 : { ...modalStyles.container, maxWidth:"1000px" }}>
            <div style={{ ...modalStyles.header, display:"flex", alignItems:"center" }}>
              <span style={{ flex:1 }}>{localExpand.title || "크게 보기"}</span>
            </div>
            <div style={localExpand.tableType === "plc_active"
                   ? { flex:1, minHeight:0, display:"flex", flexDirection:"column" }
                   : { flex:1, minHeight:0, overflowY:"auto", padding:"12px 16px" }}>
              <ModalBody payload={localExpand} />
            </div>
            {/* 닫기는 우측 하단으로 (2026-12-16) */}
            {!OWN_CLOSE_TYPES.includes(localExpand.tableType) && <ModalCloseBar onClose={() => setLocalExpand(null)} />}
          </div>
        </div>
      )}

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
          targetFac={roomListTargetFac}
          onSwitchRoom={switchRoom}
          onCreateNew={(facCode) => {
            const targetCode = facCode || roomListTargetFac?.fac_code
            const fac = facilities.find(f => f.fac_code === targetCode)
            const roomName = `${fac?.fac_name || "새로운 대화"} - ${rooms.length + 1}`
            createRoom(targetCode, roomName)
          }}
          onDeleteRooms={deleteRooms}
          onRenameRoom={renameRoom}
          onClose={() => setShowRoomListPopup(false)}
        />
      )}

      {showSettingsPopup && (
        <SettingsModal
          facilities={facilities}
          currentFacCode={currentFac?.fac_code}
          settings={userSettings}
          isAdmin={isAdmin}
          onSaveFacility={saveFacilityInSettings}
          onSaveSettings={saveSettings}
          headerKey={headerKey}
          onHeaderChange={(k) => { setHeaderKey(k); writeWidgetHeader(k) }}
          onClose={() => setShowSettingsPopup(false)}
        />
      )}

      {showDemoScriptPopup && (
        <DemoScriptModal onClose={() => setShowDemoScriptPopup(false)} />
      )}

      {/* 알림 목록 / 이력 (2026-12-02) */}
      {showNoticeList && (
        <NoticeListModal
          facName={currentFac?.fac_name}
          sessionId={sessionId}
          userId={userId}
          onOpenPlc={(item, guide) => {
            setShowNoticeList(false)
            if (guide) openPlcModal(item, false, undefined, true)
            else openPlcModal(item, false)
          }}
          onStandardText={(text) => setMessages(prev => [...prev, { role:"bot", text, time:new Date() }])}
          onChanged={() => setNoticeTick(t => t + 1)}
          onHistory={() => { setShowNoticeList(false); setShowNoticeHistory(true) }}
          onExpand={(cat) => { setShowNoticeList(false); expandNotices("notice_list", cat) }}
          onClose={() => setShowNoticeList(false)}
        />
      )}
      {showNoticeHistory && (
        <NoticeHistoryModal
          facName={currentFac?.fac_name}
          sessionId={sessionId}
          userId={userId}
          onExpand={(f) => { setShowNoticeHistory(false); expandNotices("notice_history", f) }}
          onClose={() => setShowNoticeHistory(false)}
        />
      )}
      {/* 새 알람 — 위젯 가운데 (2026-12-07). 다른 모달이 열려 있으면 닫힐 때까지 기다린다 */}
      {noticeAlert && noticeAlert.items.length > 0 && noticeAlert.facCode === currentFac?.fac_code && !noticeAlertBlocked && (
        <NoticeAlertModal
          facName={currentFac?.fac_name}
          items={noticeAlert.items}
          onConfirm={closeNoticeAlert}
          onList={() => { closeNoticeAlert(); setShowNoticeList(true) }}
          onOpenPlc={(item, guide) => {
            closeNoticeAlert()
            if (guide) openPlcModal(item, false, undefined, true)
            else openPlcModal(item, false)
          }}
        />
      )}

      {/* 헤더 */}
      <div style={{ ...styles.header, background:POINT, cursor:"move" }}
           onMouseDown={startPopupHeaderDrag}>
        <span onClick={() => setShowDemoScriptPopup(true)}
              style={{ cursor:"pointer", flex:1, minWidth:0, overflow:"hidden", textOverflow:"ellipsis", whiteSpace:"nowrap", marginRight:"8px" }}
              title="시연 테스트 시나리오 보기">
          EZ BOT{currentRoomId && (() => {
          const room = rooms.find(r => r.room_id === currentRoomId)
          return room ? <span style={{ fontWeight:400, fontSize:"12px", opacity:0.85 }}> · {room.room_name}</span> : null
        })()}</span>
        <div style={styles.headerRight}>
          {currentFac && <span style={styles.facName}>{currentFac.fac_name}</span>}
          {chatPerms.new_room && (
            <button style={{ ...RAISED_BTN, fontSize:"12px", fontWeight:"bold", padding:"3px 8px", flexShrink:0 }} title="새 대화창 만들기" onClick={() => setShowNewRoomPopup(true)}>새 대화</button>
          )}
          {chatPerms.room_history && (
            <button style={{ ...RAISED_BTN, fontSize:"12px", fontWeight:"bold", padding:"3px 8px", flexShrink:0 }} title="대화이력 보기" onClick={openRoomList}>이력</button>
          )}
          {chatPerms.settings && (
            <button style={{ ...RAISED_BTN, fontSize:"12px", fontWeight:"bold", padding:"3px 8px", flexShrink:0 }} title="설정" onClick={() => setShowSettingsPopup(true)}>설정</button>
          )}
        </div>
      </div>

      {/* ✅ 이 방에서 지금까지 쓴 토큰량 — 임계치에 가까워질수록 빨갛게, 답변이 느려지는 이유를
           짐작할 수 있게 게이지로 보여줌 (관리자가 bot_adm_config에서 임계치 조정 가능) */}
      {currentRoomId && (() => {
        const pct = Math.min(100, Math.round((tokenUsage / tokenUsageThreshold) * 100))
        const barColor = pct >= 100 ? "#E53E3E" : pct >= 70 ? "#D69E2E" : "#38A169"
        return (
          <div style={{ padding:"4px 16px", background:"#fff", borderBottom:"1px solid #F0F0F0" }}
               title={`이 대화방에서 사용한 토큰: ${tokenUsage.toLocaleString()} / ${tokenUsageThreshold.toLocaleString()}`}>
            <div style={{ display:"flex", justifyContent:"space-between", alignItems:"center", marginBottom:"2px" }}>
              <span style={{ fontSize:"10px", color:"#999" }}>대화 메모리 사용량</span>
              <span style={{ fontSize:"10px", color:"#999" }}>{tokenUsage.toLocaleString()} / {tokenUsageThreshold.toLocaleString()}</span>
            </div>
            <div style={{ height:"5px", background:"#EEE", borderRadius:"3px", overflow:"hidden" }}>
              <div style={{ width:`${pct}%`, height:"100%", background:barColor, transition:"width .3s ease" }} />
            </div>
          </div>
        )
      })()}

      {/* ✅ "질문종료" — 아이콘만으로는 눈에 안 띈다는 피드백이 있어서, 헤더 아이콘 줄에서
           빼고 이렇게 텍스트로 된 전용 줄로 옮김. 지금 설비 그대로 유지한 채 새 대화를 시작함 */}
      {chatPerms.new_room && currentFac && (
        <div style={{ padding:"5px 16px", background:"#F7FAFC", borderBottom:"1px solid #E2E8F0",
                      display:"flex", justifyContent:"flex-end" }}>
          <button onClick={endCurrentConversation}
            style={{ background:"none", border:"none", color:"#718096",
                     fontSize:"11.5px", fontWeight:600, cursor:"pointer",
                     display:"flex", alignItems:"center", gap:"4px" }}>
            질문종료 (지금 설비로 새 대화 시작)
          </button>
        </div>
      )}

      {/* 알림 배너 (2026-12-02) — 관리 화면 "배너 알림 설정"에서 고른 종류만. 이모지 없이 연한 주황 띠, 발생·경고가 있으면 연한 빨강 */}
      {(notices?.items?.length > 0) && noticeHidden !== noticeKey && (() => {
        const its = notices.items
        const hot = its.some(n => n.level === "fault")
        const top = its[0]
        return (
          <div style={{ padding:"6px 12px", background: hot ? "#fdecea" : "#fdf6e7", borderBottom: `1px solid ${hot ? "#f1c0ba" : "#ecd9a8"}`,
                        display:"flex", alignItems:"center", gap:"8px", fontSize:"12px", color:"#222", zoom:uiZoom }}>
            <span style={{ fontWeight:700, color: hot ? "#c0392b" : "#a86b00", whiteSpace:"nowrap" }}>
              {notices.summary?.text || noticeSummaryText(its) || `알림 ${its.length}건`}
            </span>
            <span style={{ flex:1, minWidth:0, overflow:"hidden", textOverflow:"ellipsis", whiteSpace:"nowrap" }}
                  title={its.map(n => `${n.test ? "[테스트] " : ""}${n.item} — ${n.content || ""}`).join("\n")}>
              {top.test ? "[테스트] " : ""}{top.item} — {top.content}
            </span>
            <button onClick={() => setShowNoticeList(true)}
                    style={{ ...RAISED_BTN, fontSize:"11px", fontWeight:700, padding:"2px 8px" }}>목록</button>
            <button onClick={() => setNoticeHidden(noticeKey)} title="닫기 (목록이 바뀌면 다시 보입니다)"
                    style={{ border:"none", background:"none", color:"#888", fontSize:"13px", cursor:"pointer", padding:"0 2px" }}>×</button>
          </div>
        )
      })()}

      {/* 메시지 영역 */}
      {/* 2026-12-15: 글씨 크기(pt)는 프롬프트창 전체에 — 글자·표·버튼이 고정 크기여도 같이 커지도록 기본 12pt 대비 배율(zoom)로 */}
      <div ref={messageAreaRef} style={{ ...styles.messageArea, zoom:uiZoom, position:"relative" }}>

        {/* ✅ "대화 가이드" 플로팅 버튼 — 가이드(칩) 메시지가 스크롤로 안 보일 때만 상단에 뜸 */}
        {showGuideBanner && (
          <div style={{ position:"sticky", top:0, zIndex:10, display:"flex", justifyContent:"center",
                        marginBottom:"4px", pointerEvents:"none" }}>
            <div style={{ pointerEvents:"auto", position:"relative" }}>
              <button onClick={() => setShowGuidePopup(p => !p)}
                style={{ background:"#fff", border:"1px solid #CBD5E0", borderRadius:"20px",
                         padding:"6px 16px", fontSize:"12px", fontWeight:600, color:"#4A5568",
                         boxShadow:"0 2px 6px rgba(0,0,0,0.12)", cursor:"pointer" }}>
                질문 영역 선택
              </button>
              {showGuidePopup && (
                <div style={{ position:"absolute", top:"110%", left:"50%", transform:"translateX(-50%)",
                               background:"#fff", border:"1px solid #e2e8f0", borderRadius:"10px",
                               boxShadow:"0 4px 12px rgba(0,0,0,0.15)", padding:"10px", minWidth:"260px",
                               display:"flex", flexDirection:"column", gap:"6px" }}>
                  {quickChips.map(chip => (
                    <button key={chip.chip_key} style={{ ...styles.suggestionBtn, textAlign:"left" }}
                      onClick={() => { setShowGuidePopup(false); handleChipClick(chip) }}>
                      {chip.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {messages.map((msg, idx) => {
          // ✅ 인트로 문구(showQuickChips)는 칩 목록이 늦게 로드되면 빈 문구로 굳어버리는
          //    문제가 있었음(실제로 확인됨) — msg.text 스냅샷 대신 렌더될 때마다
          //    최신 quickChips로 다시 계산해서 씀
          const displayText = msg.showQuickChips ? buildIntroText() : msg.text
          return (
          <div key={idx} style={{ alignSelf:msg.role==="user"?"flex-end":"flex-start", maxWidth:"92%", ...(msg.plcCandidates ? { width:"92%" } : {}) }}>

            {/* 말풍선 — 텍스트 답변이 없으면(컴포넌트만 있는 응답) 빈 말풍선을 안 그림 */}
            {!(msg.role==="bot" && !displayText?.trim()) && (
              <div style={msg.role==="user" ? styles.userMsg : styles.botMsg}>
                {/* PLC 답변(진단·설명)은 줄·들여쓰기를 그대로 — 마크다운이면 한 덩어리로 붙는다 (2026-12-15) */}
                {msg.role==="bot" && (msg.plcDiag || msg.plcCheckDiag || msg.source === "PLC")
                  ? <PlcText text={displayText} />
                  : msg.role==="bot" && idx===messages.length-1 && !loading && !msg.showQuickChips
                  ? <TypingText text={displayText} speed={15} />
                  : msg.role==="bot"
                    ? <BotText text={displayText} />
                    : <span style={{ whiteSpace:"pre-wrap" }}>{displayText}</span>
                }
              </div>
            )}

            {/* FAQ 다중 답변 */}
            {msg.type==="faq_table" && (
              (idx >= messages.length - RECENT_COMPONENT_LIMIT || expandedOldIdx.has(idx)) ? (
                <FAQTable rows={msg.rows} />
              ) : (
                <button
                  onClick={() => setExpandedOldIdx(prev => new Set(prev).add(idx))}
                  style={{ ...styles.suggestionBtn, marginTop:"6px" }}>
                  표 다시보기
                </button>
              )
            )}

            {/* ✅ 안내 칩 목록 ("대화 가이드"라는 이름으로 사용자에게 노출됨) */}
            {msg.showQuickChips && quickChips.length > 0 && (
              <div ref={idx === lastGuideIdx ? latestGuideRef : null}
                   style={{ marginTop:"4px", display:"flex", flexDirection:"column", gap:"6px" }}>
                {quickChips.map(chip => (
                  <button key={chip.chip_key} style={styles.suggestionBtn}
                    onClick={() => handleChipClick(chip)}>
                    {chip.label}
                  </button>
                ))}
              </div>
            )}

            {/* ✅ LOT/제품정보 조회 — 1단계: LOT vs 제품 선택 */}
            {msg.lotProductChoice && (
              <div style={{ marginTop:"4px", display:"flex", gap:"6px" }}>
                <button style={styles.suggestionBtn} onClick={() => chooseLotOrProduct("lot")}>LOT</button>
                <button style={styles.suggestionBtn} onClick={() => chooseLotOrProduct("product")}>제품</button>
              </div>
            )}

            {/* ✅ LOT/제품정보 조회 — 2단계: 정확한 LOT를 아는지 예/아니오 */}
            {msg.lotExactChoice && (
              <div style={{ marginTop:"4px", display:"flex", gap:"6px" }}>
                <button style={styles.suggestionBtn} onClick={() => chooseLotExact(true)}>예</button>
                <button style={styles.suggestionBtn} onClick={() => chooseLotExact(false)}>아니오</button>
              </div>
            )}

            {/* ✅ LOT/제품정보 조회 — 2단계(제품): 정확한 제품명을 아는지 예/아니오 */}
            {msg.productExactChoice && (
              <div style={{ marginTop:"4px", display:"flex", gap:"6px" }}>
                <button style={styles.suggestionBtn} onClick={() => chooseProductExact(true)}>예</button>
                <button style={styles.suggestionBtn} onClick={() => chooseProductExact(false)}>아니오</button>
              </div>
            )}

            {/* ✅ 설비상태조회 — 주소/코멘트를 아는지 예/아니오 */}
            {msg.equipmentAddrChoice && (
              <div style={{ marginTop:"4px", display:"flex", gap:"6px" }}>
                <button style={styles.suggestionBtn} onClick={() => chooseEquipmentAddrKnown(true)}>예</button>
                <button style={styles.suggestionBtn} onClick={() => chooseEquipmentAddrKnown(false)}>아니오</button>
              </div>
            )}

            {/* ✅ PLC 입출력 — PLC 고르기 / 주소 후보 / 모달 다시 열기 */}
            {msg.plcChoices && (
              <div style={{ marginTop:"4px", display:"flex", gap:"6px", flexWrap:"wrap" }}>
                {msg.plcChoices.map(p => (
                  <button key={p.plcCode} style={styles.suggestionBtn} onClick={() => choosePlc(p)}>{p.plcName} ({p.plcCode})</button>
                ))}
              </div>
            )}
            {msg.plcCandidates && (
              <PlcCandidateTable items={msg.plcCandidates} onPick={diagnosePlc} disabled={loading} onExpand={expandPlcTable} />
            )}
            {msg.plcReopen && (
              <div style={{ marginTop:"4px" }}>
                {/* 차근차근 점검 — 막고 있는 조건을 하나씩 "확인하셨나요?"로 안내 (래더 모달 위에) */}
                <button style={{ ...styles.suggestionBtn, ...RAISED_BTN, fontWeight:"bold", marginRight:"6px" }}
                        onClick={() => openPlcModal(msg.plcReopen, false, msg.plcDiag, true, msg.plcKey, msg.plcChecks)}>차근차근 점검</button>
                <button style={styles.suggestionBtn} onClick={() => openPlcModal(msg.plcReopen, false, msg.plcDiag, false, msg.plcKey, msg.plcChecks)}>래더 보기</button>
              </div>
            )}
            {(msg.plcCheckDiag || msg.plcDiag) && msg.plcKey && (
              <PlcCheckList diag={msg.plcCheckDiag || msg.plcDiag} checks={msg.plcChecks} resolved={msg.plcResolved}
                busy={plcRecheckKey === msg.plcKey}
                onMark={(dev, st) => markPlcCheck(msg.plcKey, dev, st)}
                onRediagnose={() => rediagnosePlcMsg(msg)} />
            )}

            {/* DB 컴포넌트 — 최근 것만 바로 그리고, 오래된 건 클릭해야 그림(성능) */}
            {msg.components?.length > 0 && (
              (idx >= messages.length - RECENT_COMPONENT_LIMIT || expandedOldIdx.has(idx)) ? (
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
                        리포트로 보기
                      </button>
                    </div>
                  )}
                </>
              ) : (
                <button
                  onClick={() => setExpandedOldIdx(prev => new Set(prev).add(idx))}
                  style={{ ...styles.suggestionBtn, marginTop:"6px" }}>
                  표/차트 다시보기
                </button>
              )
            )}

            {/* ✅ 제품 생산이력 — 검색폼 기간(보통 오늘 하루)만으론 부족할 수 있어서
                기간을 넓혀서 같은 제품을 바로 다시 조회할 수 있는 버튼들 */}
            {msg.productPeriodButtons && (
              <div style={{ marginTop:"6px", display:"flex", gap:"6px", flexWrap:"wrap", alignItems:"center" }}>
                <span style={{ fontSize:"10.5pt", color:"#a0aec0" }}>기간 넓혀보기:</span>
                <button style={styles.suggestionBtn}
                  onClick={() => changeProductPeriod(msg.productPeriodButtons.prod_code, msg.productPeriodButtons.prod_name, 7)}>
                  최근 7일
                </button>
                <button style={styles.suggestionBtn}
                  onClick={() => changeProductPeriod(msg.productPeriodButtons.prod_code, msg.productPeriodButtons.prod_name, 30)}>
                  최근 30일
                </button>
                <button style={styles.suggestionBtn}
                  onClick={() => changeProductPeriod(msg.productPeriodButtons.prod_code, msg.productPeriodButtons.prod_name, 365)}>
                  전체
                </button>
              </div>
            )}

            {/* 연관 질문 — ⚠️ 일단 주석처리 (부품매뉴얼/인터넷 검색 같은 의도치 않은 방향으로
                새는 질문을 유도할 수 있어서 임시 비활성화. 다시 켜려면 이 블록 주석만 풀면 됨) */}
            {/*
            {msg.suggestions?.length > 0 && (
              <SuggestionButtons
                suggestions={msg.suggestions}
                onSelect={(s) => sendMessage(s)}
              />
            )}
            */}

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
                      onClick={() => sendFeedback(idx, star, true)}>★</span>
                  ))}
                </div>
                <button style={styles.unsatisfiedBtn} onClick={() => sendFeedback(idx, 1, false)}>
                  원하는 답변 없음
                </button>
              </div>
            )}
            {msg.feedback && (
              <div style={styles.feedbackDone}>
                {msg.feedback.isSatisfied ? `별점 ${msg.feedback.star}점 접수` : "피드백 접수 완료"}
              </div>
            )}
          </div>
          )
        })}

        {/* 로딩 점 애니메이션 */}
        {loading && (
          <div style={{ alignSelf:"flex-start", maxWidth:"70%" }}>
            <div style={styles.botMsg}><LoadingDots /></div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* ✅ 특수 흐름(부품매뉴얼/설비상태 모드, LOT·제품·태그 입력대기) 표시 배너 —
           예전엔 부품매뉴얼/설비상태조회 모드에만 있었는데, 다른 흐름 중엔 전환할
           방법이 없어서 모든 흐름을 하나로 감지해서 항상 같은 자리에 보여주도록 통합함 */}
      {/* 2026-12-16: 매뉴얼 모드는 눈에 띄게 — 테마 진한색 바탕 + 흰 글씨, 모드명 크게 + 현재 분류 + [분류 변경] */}
      {inSpecialFlow && partsManualMode && (
        <div style={{
          zoom:uiZoom,
          padding:"8px 16px",
          background: "var(--ez-point, #2c6e74)",
          color: "#fff",
          display:"flex", justifyContent:"space-between", alignItems:"center", gap:"8px"
        }}>
          <div style={{ minWidth:0 }}>
            <div style={{ fontSize:"14px", fontWeight:700 }}>{activeManualDocType} 모드</div>
            <div style={{ fontSize:"12px", marginTop:"2px", color:"rgba(255,255,255,.9)" }}>
              분류: <b style={{ color:"#fff" }}>{activeManualCategory || "전체"}</b>
              {activeManualCategory && (
                <button onClick={() => setActiveManualCategory(null)}
                  style={{ marginLeft:"6px", background:"none", border:"none", padding:0,
                           color:"#fff", textDecoration:"underline", cursor:"pointer", fontSize:"11px" }}>
                  고정 해제
                </button>
              )}
            </div>
          </div>
          <div style={{ display:"flex", gap:"6px", flexShrink:0 }}>
            <button onClick={showManualCategories} disabled={loading}
              style={{ ...RAISED_BTN, padding:"4px 10px", fontSize:"12px", fontWeight:600 }}>
              분류 변경
            </button>
            <button onClick={switchQuestionArea}
              style={{ ...RAISED_BTN, padding:"4px 10px", fontSize:"12px" }}>
              질문영역 전환
            </button>
          </div>
        </div>
      )}
      {inSpecialFlow && !partsManualMode && (
        <div style={{
          zoom:uiZoom,
          padding:"6px 16px",
          background: "var(--ez-sel, #e7f1f1)",
          color: "var(--ez-grp-t, #1d5257)",
          fontSize:"12px", fontWeight:600,
          borderTop: "1px solid #b9d5d7",
          display:"flex", justifyContent:"space-between", alignItems:"center"
        }}>
          <span>
            {equipmentStatusMode && "설비상태조회 모드 — 알람/온도 상태를 실시간으로 조회합니다"}
            {awaitingExactLot && "LOT 번호 입력을 기다리는 중입니다"}
            {awaitingExactProduct && "제품명 입력을 기다리는 중입니다"}
            {awaitingTagQuery && "설비상태 - 주소/명칭 입력을 기다리는 중입니다"}
            {activeQuestionArea === "lot_product" && !awaitingExactLot && !awaitingExactProduct && "LOT/제품정보 조회 중입니다"}
            {activeQuestionArea === "equipment_status" && !equipmentStatusMode && !awaitingTagQuery && "설비상태조회 중입니다"}
            {activeQuestionArea === "dashboard" && "최근 생산현황 조회 중입니다"}
            {activeQuestionArea === "plc_io" && (plcIo ? `PLC 입출력 (${plcIo.plcCode}) — 주소/코멘트 입력` : "PLC 입출력 — PLC 선택")}
          </span>
          <button onClick={switchQuestionArea}
            style={{ background:"#fff",
                     border: "1px solid #b9d5d7",
                     color: "var(--ez-grp-t, #1d5257)",
                     borderRadius:"6px", padding:"3px 10px", fontSize:"11px", cursor:"pointer" }}>
            질문영역 전환
          </button>
        </div>
      )}

      {/* 입력 영역 */}
      <div style={{ ...styles.inputArea, position:"relative", zoom:uiZoom }}>
        {sugOpen && sugItems.length > 0 && (
          <div className="ezbot-suggest" style={styles.suggestBox} onMouseDown={e => e.preventDefault()}>
            {sugItems.map((it, i) => it.kind === "주소" ? (
              <div key={"주소" + it.plc + it.device} onMouseEnter={() => setSugIdx(i)}
                style={{ ...styles.suggestRow, background: i === sugIdx ? "#eef5f6" : "#fff", cursor:"default" }}>
                <span title="주소로 조회" onClick={() => lookupDevice(it, it.device)} style={styles.suggestAddr}>{it.device}</span>
                <span title="이름으로 조회" onClick={() => lookupDevice(it, it.name)} style={styles.suggestName}>{it.name}</span>
                <span style={styles.suggestKind}>{it.plc}</span>
              </div>
            ) : (
              <div key={it.kind + it.text} onClick={() => pickSuggest(it)} onMouseEnter={() => setSugIdx(i)}
                style={{ ...styles.suggestRow, background: i === sugIdx ? "#eef5f6" : "#fff" }}>
                <span style={styles.suggestText}>
                  <b>{it.text.slice(0, input.trim().length)}</b>{it.text.slice(input.trim().length)}
                </span>
                <span style={styles.suggestKind}>{it.kind}</span>
              </div>
            ))}
          </div>
        )}
        <input
          style={styles.input}
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          onBlur={closeSuggest}
          onFocus={() => { if (sugItems.length) setSugOpen(true) }}
          placeholder={
            partsManualMode ? `찾으시는 ${activeManualDocType} 이름을 입력하세요...`
            : equipmentStatusMode ? "예: 지금 알람 몇 개 켜져있어? / 1존 온도 몇도야?"
            : "질문을 입력하세요..."
          }
          disabled={loading}
        />
        <button style={{ ...styles.button, opacity:loading?0.6:1 }}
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
    background:"var(--ez-point, #2c6e74)", color:"white", padding:"16px",
    fontWeight:"bold", fontSize:"16px",
    display:"flex", justifyContent:"space-between", alignItems:"center"
  },
  // 2026-12-02: 좁아져도 버튼 글자가 줄바꿈되지 않게 — 줄어드는 건 왼쪽 방 이름(… 처리)과 설비 이름
  headerRight: { display:"flex", alignItems:"center", gap:"6px", flexShrink:1, minWidth:0 },
  facName: {
    fontSize:"13px", fontWeight:"normal", whiteSpace:"nowrap", overflow:"hidden", textOverflow:"ellipsis", minWidth:"40px",
    background:"rgba(255,255,255,0.2)", padding:"3px 10px", borderRadius:"12px"
  },
  settingBtn: { background:"none", border:"none", color:"white", fontSize:"18px", cursor:"pointer", padding:"0" },
  messageArea: {
    flex:1, padding:"16px", overflowY:"auto",
    display:"flex", flexDirection:"column", gap:"8px",
    backgroundColor: IS_MODERN ? "#EEF1F6" : "#ffffff", fontSize:"12pt"
  },
  userMsg: {
    alignSelf:"flex-end", background:"var(--ez-point, #2c6e74)", color:"white",
    padding:"10px 14px",
    borderRadius: IS_MODERN ? "14px 14px 3px 14px" : "12px 12px 0 12px",
    wordBreak:"break-word", fontSize:"12pt", lineHeight:"1.7",
    ...(IS_MODERN ? { boxShadow:"0 1px 3px rgba(0,0,0,0.08)" } : {})
  },
  botMsg: {
    alignSelf:"flex-start",
    background: IS_MODERN ? "#ffffff" : "#f1f1f1",
    color: IS_MODERN ? "#222a3d" : "#333",
    padding:"10px 14px",
    borderRadius: IS_MODERN ? "14px 14px 14px 3px" : "12px 12px 12px 0",
    ...(IS_MODERN ? { border:"1px solid #e2e8f0" } : {}),
    wordBreak:"break-word", fontSize:"12pt", lineHeight:"1.7"
  },
  expandBtn: {
    ...RAISED_BTN, padding:"2px 8px", fontSize:"10pt", fontWeight:"bold"
  },
  reportBtn: {
    padding:"5px 12px", background:"#fff", color:"var(--ez-point, #2c6e74)",
    border:"1px solid var(--ez-point, #2c6e74)", borderRadius:"6px", cursor:"pointer", fontSize:"10.5pt", fontWeight:600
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
  feedbackDone: { fontSize:"11px", color:"var(--ez-point, #2c6e74)", marginTop:"4px" },
  inputArea: { display:"flex", padding:"12px", borderTop:"1px solid #ddd", gap:"8px" },
  // 자동완성 목록 — 입력칸 바로 위로 펼침
  suggestBox: { position:"absolute", left:"12px", right:"12px", bottom:"100%", maxHeight:"260px", overflowY:"auto",
                background:"#fff", border:"1px solid #ccc", borderRadius:"6px", boxShadow:"0 -2px 8px rgba(0,0,0,0.12)",
                zIndex:50, fontSize:"13px" },
  suggestRow: { display:"flex", justifyContent:"space-between", alignItems:"center", gap:"8px",
                padding:"6px 12px", cursor:"pointer", borderBottom:"1px solid #f2f2f2" },
  suggestText: { color:"#222", overflow:"hidden", textOverflow:"ellipsis", whiteSpace:"nowrap" },
  suggestAddr: { flexShrink:0, minWidth:"64px", fontFamily:"monospace", fontWeight:"bold", color:"#222", cursor:"pointer",
                 padding:"1px 6px", border:"1px solid #ccc", borderRadius:"4px", background:"#fff" },
  suggestName: { flex:1, color:"#222", cursor:"pointer", overflow:"hidden", textOverflow:"ellipsis", whiteSpace:"nowrap",
                 padding:"1px 6px", border:"1px solid #e4e4e4", borderRadius:"4px", background:"#fff" },
  suggestKind: { flexShrink:0, color:"#222", border:"1px solid #ccc", borderRadius:"4px", padding:"0 6px", fontSize:"11px", background:"#fff" },
  input: {
    flex:1, padding:"10px 14px", borderRadius:"20px",
    border:"1px solid #ddd", outline:"none", fontSize:"12pt"
  },
  button: {
    ...RAISED_BTN, padding:"9px 16px", borderRadius:"3px", fontSize:"12pt", fontWeight:"bold"
  },
  suggestionBtn: {
    padding:"6px 12px", background:"#f7fafc", border:"1px solid #e2e8f0",
    borderRadius:"16px", cursor:"pointer", fontSize:"12px", color:"var(--ez-point, #2c6e74)", textAlign:"left"
  }
}

export default ChatWidget