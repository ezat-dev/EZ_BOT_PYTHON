import { useEffect, useRef, useState } from "react"
import Tabulator from "../../components/common/PlainTable"   // 일반 <table> (UI 지침 3번)
import axios from "axios"

function FileManager() {
  const tableRef = useRef(null)
  const tabulatorRef = useRef(null)
  const [uploading, setUploading] = useState(false)
  const [selectedFile, setSelectedFile] = useState(null)

  useEffect(() => {
    tabulatorRef.current = new Tabulator(tableRef.current, {
      height: "calc(100vh - 250px)",
      layout: "fitColumns",
      placeholder: "업로드된 파일이 없습니다.",
      columns: [
        { title: "파일명", field: "filename", widthGrow: 2 },
        {
          title: "상태", field: "status", width: 120, hozAlign: "center",
          formatter: (cell) => {
            const val = cell.getValue()
            const color = val === "completed" ? "#4CAF50" : "#FF9800"
            return `<span style="background:${color};color:white;padding:2px 8px;border-radius:10px;font-size:11px">${val}</span>`
          }
        },
        {
          title: "등록일", field: "created_at", width: 160,
          formatter: (cell) => {
            const val = cell.getValue()
            return val ? new Date(val).toLocaleString("ko-KR") : "-"
          }
        },
        {
          title: "관리", field: "id", width: 80, hozAlign: "center",
          formatter: () => `<button style="padding:4px 10px;background:#f44336;color:white;border:none;border-radius:4px;cursor:pointer;font-size:12px">삭제</button>`,
          cellClick: (e, cell) => {
            const row = cell.getRow().getData()
            deleteFile(row.id)
          }
        }
      ]
    })
    fetchFiles()
  }, [])

  const fetchFiles = async () => {
    try {
      const response = await axios.get("http://127.0.0.1:8082/api/files")
      tabulatorRef.current.setData(response.data)
    } catch (error) {
      console.error("파일 조회 실패", error)
    }
  }

  const uploadFile = async () => {
    if (!selectedFile) return
    setUploading(true)
    try {
      const formData = new FormData()
      formData.append("file", selectedFile)
      await axios.post("http://127.0.0.1:8082/api/files/upload", formData)
      setSelectedFile(null)
      fetchFiles()
    } catch (error) {
      console.error("파일 업로드 실패", error)
    } finally {
      setUploading(false)
    }
  }

  const deleteFile = async (id) => {
    if (!window.confirm("삭제하시겠습니까?")) return
    try {
      await axios.delete(`http://127.0.0.1:8082/api/files/${id}`)
      fetchFiles()
    } catch (error) {
      console.error("파일 삭제 실패", error)
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div style={styles.header}>
        <h2 style={styles.title}>파일 관리</h2>
      </div>

      <div style={styles.uploadBox}>
        <h3 style={styles.uploadTitle}>파일 업로드</h3>
        <div style={styles.uploadRow}>
          <input
            type="file"
            accept=".pdf"
            onChange={e => setSelectedFile(e.target.files[0])}
            style={styles.fileInput}
          />
          <button
            style={uploading ? styles.uploadingBtn : styles.uploadBtn}
            onClick={uploadFile}
            disabled={uploading || !selectedFile}
          >
            {uploading ? "업로드 중..." : "업로드"}
          </button>
        </div>
        {selectedFile && (
          <div style={styles.selectedFile}>
            선택된 파일: {selectedFile.name}
          </div>
        )}
      </div>

      <div ref={tableRef} />
    </div>
  )
}

const styles = {
  header: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "16px" },
  title: { margin: 0, fontSize: "20px" },
  uploadBox: { background: "#f8f9fa", padding: "16px", borderRadius: "8px", marginBottom: "16px" },
  uploadTitle: { margin: "0 0 12px", fontSize: "16px" },
  uploadRow: { display: "flex", gap: "8px", alignItems: "center" },
  fileInput: { fontSize: "13px" },
  uploadBtn: { padding: "8px 16px", background: "#fff", color: "#222", fontWeight: "bold", border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)", borderRadius: "3px", cursor: "pointer" },
  uploadingBtn: { padding: "8px 16px", background: "#fff", color: "#222", fontWeight: "bold", border: "1px solid #c3c8ce", borderBottomColor: "#9fa6ae", boxShadow: "0 1px 2px rgba(0,0,0,.14)", borderRadius: "3px", cursor: "not-allowed" },
  selectedFile: { marginTop: "8px", fontSize: "12px", color: "#666" }
}

export default FileManager