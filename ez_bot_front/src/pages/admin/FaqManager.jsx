import { useEffect, useRef, useState } from "react"
import Tabulator from "../../components/common/PlainTable"   // 일반 <table> (UI 지침 3번)
import axios from "axios"

function FaqManager() {
  const tableRef = useRef(null)
  const tabulatorRef = useRef(null)
  const [editId, setEditId] = useState(null)
  const [form, setForm] = useState({ question: "", answer: "", category: "" })
  const [isAdding, setIsAdding] = useState(false)

  useEffect(() => {
    tabulatorRef.current = new Tabulator(tableRef.current, {
      height: "calc(100vh - 200px)",
      layout: "fitColumns",
      placeholder: "데이터가 없습니다.",
      columns: [
        { title: "카테고리", field: "category", width: 120,
          formatter: (cell) => cell.getValue() || "-"
        },
        { title: "질문", field: "question", widthGrow: 1 },
        { title: "답변", field: "answer", widthGrow: 2 },
        {
          title: "관리", field: "id", width: 120, hozAlign: "center",
          formatter: () => `
            <div style="display:flex;gap:4px;justify-content:center">
              <button style="padding:4px 10px;background:#FF9800;color:white;border:none;border-radius:4px;cursor:pointer;font-size:12px">수정</button>
              <button style="padding:4px 10px;background:#f44336;color:white;border:none;border-radius:4px;cursor:pointer;font-size:12px">삭제</button>
            </div>`,
          cellClick: (e, cell) => {
            const row = cell.getRow().getData()
            if (e.target.innerText === "수정") {
              setEditId(row.id)
              setForm({ question: row.question, answer: row.answer, category: row.category || "" })
            } else if (e.target.innerText === "삭제") {
              deleteFaq(row.id)
            }
          }
        }
      ]
    })
    fetchFaqs()
  }, [])

  const fetchFaqs = async () => {
    try {
      const response = await axios.get("http://127.0.0.1:8082/api/faq")
      tabulatorRef.current.setData(response.data)
    } catch (error) {
      console.error("FAQ 조회 실패", error)
    }
  }

  const createFaq = async () => {
    try {
      await axios.post("http://127.0.0.1:8082/api/faq", form)
      setForm({ question: "", answer: "", category: "" })
      setIsAdding(false)
      fetchFaqs()
    } catch (error) {
      console.error("FAQ 등록 실패", error)
    }
  }

  const updateFaq = async () => {
    try {
      await axios.put(`http://127.0.0.1:8082/api/faq/${editId}`, form)
      setEditId(null)
      setForm({ question: "", answer: "", category: "" })
      fetchFaqs()
    } catch (error) {
      console.error("FAQ 수정 실패", error)
    }
  }

  const deleteFaq = async (id) => {
    if (!window.confirm("삭제하시겠습니까?")) return
    try {
      await axios.delete(`http://127.0.0.1:8082/api/faq/${id}`)
      fetchFaqs()
    } catch (error) {
      console.error("FAQ 삭제 실패", error)
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div style={styles.header}>
        <h2 style={styles.title}>FAQ 관리</h2>
        <button style={styles.addBtn} onClick={() => { setIsAdding(true); setEditId(null) }}>+ 추가</button>
      </div>

      {(isAdding || editId) && (
        <div style={styles.formBox}>
          <h3 style={styles.formTitle}>{isAdding ? "FAQ 등록" : "FAQ 수정"}</h3>
          <input style={styles.input} placeholder="질문"
            value={form.question} onChange={e => setForm({ ...form, question: e.target.value })} />
          <textarea style={styles.textarea} placeholder="답변"
            value={form.answer} onChange={e => setForm({ ...form, answer: e.target.value })} />
          <input style={styles.input} placeholder="카테고리 (선택)"
            value={form.category} onChange={e => setForm({ ...form, category: e.target.value })} />
          <div style={styles.formBtns}>
            <button style={styles.saveBtn} onClick={isAdding ? createFaq : updateFaq}>저장</button>
            <button style={styles.cancelBtn} onClick={() => { setIsAdding(false); setEditId(null) }}>취소</button>
          </div>
        </div>
      )}

      <div ref={tableRef} />
    </div>
  )
}

const styles = {
  header: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "16px" },
  title: { margin: 0, fontSize: "20px" },
  addBtn: { padding: "8px 16px", background: "#fff", color: "#222", fontWeight: "bold", border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)", borderRadius: "3px", cursor: "pointer" },
  formBox: { background: "#f8f9fa", padding: "16px", borderRadius: "8px", marginBottom: "16px", display: "flex", flexDirection: "column", gap: "8px" },
  formTitle: { margin: "0 0 8px", fontSize: "16px" },
  input: { padding: "8px", border: "1px solid #ddd", borderRadius: "4px", fontSize: "13px", width: "100%" },
  textarea: { padding: "8px", border: "1px solid #ddd", borderRadius: "4px", fontSize: "13px", width: "100%", height: "80px" },
  formBtns: { display: "flex", gap: "8px" },
  saveBtn: { padding: "6px 16px", background: "#fff", color: "#222", fontWeight: "bold", border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)", borderRadius: "3px", cursor: "pointer" },
  cancelBtn: { padding: "6px 16px", background: "#fff", color: "#222", fontWeight: "bold", border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)", borderRadius: "3px", cursor: "pointer" }
}

export default FaqManager