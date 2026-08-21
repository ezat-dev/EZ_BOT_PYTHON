import { useState } from "react"
import LogViewer from "./LogViewer"
import FeedbackManager from "./FeedbackManager"
import FaqManager from "./FaqManager"
import KeywordManager from "./KeywordManager"
import FileManager from "./FileManager"

function AdminPage() {
  const [activeMenu, setActiveMenu] = useState("logs")

  const menus = [
    { id: "logs", label: "📋 대화 로그" },
    { id: "feedback", label: "⭐ 피드백 관리" },
    { id: "faq", label: "❓ FAQ 관리" },
    { id: "keywords", label: "🔑 키워드 관리" },
    { id: "files", label: "📁 파일 관리" },
  ]

  const renderContent = () => {
    switch (activeMenu) {
      case "logs": return <LogViewer />
      case "feedback": return <FeedbackManager />
      case "faq": return <FaqManager />
      case "keywords": return <KeywordManager />
      case "files": return <FileManager />
      default: return <LogViewer />
    }
  }

  return (
    <div style={styles.container}>
      <div style={styles.sidebar}>
        <div style={styles.sidebarTitle}>⚙️ EZ Chat 관리자</div>
        {menus.map(menu => (
          <div
            key={menu.id}
            style={{
              ...styles.menuItem,
              background: activeMenu === menu.id ? "#4A90E2" : "none",
              color: activeMenu === menu.id ? "white" : "#333"
            }}
            onClick={() => setActiveMenu(menu.id)}
          >
            {menu.label}
          </div>
        ))}
      </div>
      <div style={styles.content}>
        {renderContent()}
      </div>
    </div>
  )
}

const styles = {
  container: {
    display: "flex",
    height: "100vh",
    width: "100vw",
    fontFamily: "sans-serif",
    overflow: "hidden"
  },
  sidebar: {
    width: "220px",
    minWidth: "220px",
    background: "#f8f9fa",
    borderRight: "1px solid #ddd",
    display: "flex",
    flexDirection: "column"
  },
  sidebarTitle: {
    padding: "20px 16px",
    fontWeight: "bold",
    fontSize: "16px",
    borderBottom: "1px solid #ddd",
    background: "#fff"
  },
  menuItem: {
    padding: "14px 16px",
    cursor: "pointer",
    fontSize: "14px",
    borderBottom: "1px solid #eee"
  },
  content: {
    flex: 1,
    padding: "24px",
    overflowY: "auto",
    background: "#fff",
    display: "flex",
    flexDirection: "column"
  }
}

export default AdminPage