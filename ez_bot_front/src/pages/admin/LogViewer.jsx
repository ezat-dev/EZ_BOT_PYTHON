import { useEffect, useRef } from "react"
import { TabulatorFull as Tabulator } from "tabulator-tables"
import "tabulator-tables/dist/css/tabulator.min.css"
import axios from "axios"

function LogViewer() {
  const tableRef = useRef(null)
  const tabulatorRef = useRef(null)

  useEffect(() => {
    tabulatorRef.current = new Tabulator(tableRef.current, {
      height: "calc(100vh - 120px)",
      layout: "fitColumns",
      placeholder: "데이터가 없습니다.",
      columns: [
        {
          title: "시간", field: "created_at", width: 160,
          formatter: (cell) => {
            const val = cell.getValue()
            return val ? new Date(val).toLocaleString("ko-KR") : "-"
          }
        },
        { title: "질문", field: "question", width: 150 },
        { title: "답변", field: "answer", widthGrow: 2 },
        {
          title: "출처", field: "source", width: 100, hozAlign: "center",
          formatter: (cell) => {
            const val = cell.getValue()
            const colors = {
              KEYWORD: "#4CAF50",
              FAQ: "#2196F3",
              RAG: "#FF9800",
              GENERAL: "#9E9E9E"
            }
            const color = colors[val] || "#9E9E9E"
            return `<span style="background:${color};color:white;padding:2px 8px;border-radius:10px;font-size:11px;white-space:nowrap">${val}</span>`
          }
        },
        {
          title: "별점", field: "star", width: 100, hozAlign: "center",
          formatter: (cell) => {
            const val = cell.getValue()
            return val ? "⭐".repeat(val) : "-"
          }
        },
        { title: "현장", field: "site", width: 100, hozAlign: "center",
          formatter: (cell) => cell.getValue() || "-"
        },
      ]
    })

    fetchLogs()
  }, [])

  const fetchLogs = async () => {
    try {
      const response = await axios.get("http://127.0.0.1:8000/api/chat/logs")
      tabulatorRef.current.setData(response.data.reverse())
    } catch (error) {
      console.error("로그 조회 실패", error)
    }
  }

  return (
    <div>
      <div style={styles.header}>
        <h2 style={styles.title}>📋 대화 로그</h2>
        <button style={styles.refreshBtn} onClick={fetchLogs}>새로고침</button>
      </div>
      <div ref={tableRef} />
    </div>
  )
}

const styles = {
  header: {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: "16px"
  },
  title: { margin: 0, fontSize: "20px" },
  refreshBtn: {
    padding: "8px 16px",
    background: "#4A90E2",
    color: "white",
    border: "none",
    borderRadius: "6px",
    cursor: "pointer"
  }
}

export default LogViewer