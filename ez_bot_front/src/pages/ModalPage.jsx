import { useEffect, useState, useRef } from "react"
import LineChart from "../components/common/LineChart"   // ApexCharts 대신 인라인 SVG (UI 지침 3번)
import Tabulator from "../components/common/PlainTable"   // 일반 <table> (UI 지침 3번)

function TabulatorTable({ data, columns }) {
  const tableRef = useRef(null)

  useEffect(() => {
    if (tableRef.current && data && data.length > 0) {
      new Tabulator(tableRef.current, {
        data: data,
        columns: columns,
        layout: "fitColumns",
        height: "calc(100vh - 40px)"
      })
    }
  }, [data])

  return <div ref={tableRef} />
}

function ModalPage() {
  const [modalData, setModalData] = useState(null)

    useEffect(() => {
        const handleMessage = (event) => {
            if (event.data && event.data.type === 'MODAL_DATA') {
            setModalData(event.data)
            }
        }
        window.addEventListener('message', handleMessage)

        // 부모에게 준비됐다고 알림
        window.parent.postMessage({ type: 'MODAL_READY' }, '*')

        return () => window.removeEventListener('message', handleMessage)
    }, [])


  if (!modalData) return <div style={{ padding: 20 }}>데이터 로딩 중...</div>

  const { chart_type, data } = modalData

  if (chart_type === "temperature" && data) {
    return (
      <div style={{ padding: "16px", height: "calc(100vh - 32px)" }}>
        <LineChart categories={data.map(d => d.time)} series={[{ name: "온도", data: data.map(d => d.temp), unit: "℃" }]}
                   height={Math.max(300, window.innerHeight - 90)} big />
      </div>
    )
  }

  if (chart_type === "alarm_table" && data) {
    const columns = [
      { title: "경보코드", field: "alarm_cd", width: 120 },
      { title: "경보내용", field: "alarm_nm", widthGrow: 2 },
      { title: "발생시각", field: "alarm_dt", width: 160 },
      {
        title: "상태", field: "status", width: 100, hozAlign: "center",
        formatter: (cell) => {
          const val = cell.getValue()
          const color = val === "해제" ? "#4CAF50" : "#f44336"
          return `<span style="background:${color};color:white;padding:2px 8px;border-radius:10px;font-size:11px">${val}</span>`
        }
      }
    ]
    return (
      <div style={{ padding: "16px" }}>
        <TabulatorTable data={data} columns={columns} />
      </div>
    )
  }

  if (chart_type === "table" && data) {
    const columns = Object.keys(data[0] || {}).map(key => ({ title: key, field: key }))
    return (
      <div style={{ padding: "16px" }}>
        <TabulatorTable data={data} columns={columns} />
      </div>
    )
  }

  return <div style={{ padding: 20 }}>데이터가 없습니다.</div>
}

export default ModalPage