import { useEffect, useRef, useState } from "react"
import Tabulator from "../../components/common/PlainTable"   // 일반 <table> (UI 지침 3번)
import axios from "axios"

function FeedbackManager() {
  const tableRef = useRef(null)
  const tabulatorRef = useRef(null)
  const [editId, setEditId] = useState(null)
  const [correctAnswer, setCorrectAnswer] = useState("")
  const [feedbacks, setFeedbacks] = useState([])

  useEffect(() => {
    tabulatorRef.current = new Tabulator(tableRef.current, {
      height: "calc(100vh - 200px)",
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
        {
          title: "별점", field: "star", width: 100, hozAlign: "center",
          formatter: (cell) => {
            const val = cell.getValue()
            return val ? "★".repeat(val) : "-"
          }
        },
        {
          title: "만족여부", field: "is_satisfied", width: 100, hozAlign: "center",
          formatter: (cell) => cell.getValue() ? "만족" : "불만족"
        },
        { title: "현장", field: "site", width: 100, hozAlign: "center",
          formatter: (cell) => cell.getValue() || "-"
        },
        { title: "수정 답변", field: "correct_answer", widthGrow: 1,
          formatter: (cell) => cell.getValue() || "-"
        },
        {
          title: "상태", field: "status", width: 90, hozAlign: "center",
          formatter: (cell) => {
            const val = cell.getValue()
            const color = val === "완료" ? "#4CAF50" : "#FF9800"
            return `<span style="background:${color};color:white;padding:2px 8px;border-radius:10px;font-size:11px">${val}</span>`
          }
        },
        {
          title: "처리", field: "id", width: 80, hozAlign: "center",
          formatter: (cell) => {
            const row = cell.getRow().getData()
            if (row.status === "완료") return "-"
            return `<button style="padding:4px 10px;background:#FF9800;color:white;border:none;border-radius:4px;cursor:pointer;font-size:12px">수정</button>`
          },
          cellClick: (e, cell) => {
            const row = cell.getRow().getData()
            if (row.status === "완료") return
            setEditId(row.id)
            setCorrectAnswer(row.correct_answer || "")
          }
        }
      ]
    })
    fetchFeedbacks()
  }, [])

  const fetchFeedbacks = async () => {
    try {
      const response = await axios.get("http://127.0.0.1:8082/api/feedback")
      setFeedbacks(response.data)
      tabulatorRef.current.setData(response.data)
    } catch (error) {
      console.error("피드백 조회 실패", error)
    }
  }

  const updateFeedback = async () => {
    try {
      await axios.put(`http://127.0.0.1:8082/api/feedback/${editId}`, {
        correct_answer: correctAnswer,
        status: "완료"
      })
      setEditId(null)
      setCorrectAnswer("")
      fetchFeedbacks()
    } catch (error) {
      console.error("피드백 수정 실패", error)
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div style={styles.header}>
        <h2 style={styles.title}>피드백 관리</h2>
        <button style={styles.refreshBtn} onClick={fetchFeedbacks}>새로고침</button>
      </div>

      {editId && (
        <div style={styles.editBox}>
          <h3 style={styles.editTitle}>답변 수정</h3>
          <textarea
            style={styles.textarea}
            value={correctAnswer}
            onChange={e => setCorrectAnswer(e.target.value)}
            placeholder="올바른 답변 입력..."
          />
          <div style={styles.editBtns}>
            <button style={styles.saveBtn} onClick={updateFeedback}>저장</button>
            <button style={styles.cancelBtn} onClick={() => setEditId(null)}>취소</button>
          </div>
        </div>
      )}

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
    background: "#fff",
    color: "#222", fontWeight: "bold",
    border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)",
    borderRadius: "3px",
    cursor: "pointer"
  },
  editBox: {
    background: "#f8f9fa",
    padding: "16px",
    borderRadius: "8px",
    marginBottom: "16px"
  },
  editTitle: { margin: "0 0 8px", fontSize: "16px" },
  textarea: {
    width: "100%",
    height: "80px",
    padding: "8px",
    border: "1px solid #ddd",
    borderRadius: "4px",
    fontSize: "13px",
    marginBottom: "8px"
  },
  editBtns: { display: "flex", gap: "8px" },
  saveBtn: {
    padding: "6px 16px",
    background: "#fff",
    color: "#222", fontWeight: "bold",
    border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)",
    borderRadius: "3px",
    cursor: "pointer"
  },
  cancelBtn: {
    padding: "6px 16px",
    background: "#fff",
    color: "#222", fontWeight: "bold",
    border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)",
    borderRadius: "3px",
    cursor: "pointer"
  }
}

export default FeedbackManager