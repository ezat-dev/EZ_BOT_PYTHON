import { BrowserRouter, Routes, Route } from "react-router-dom"
import ChatWidget from "./components/ChatWidget"
import AdminPage from "./pages/admin/AdminPage"
import ModalPage from "./pages/ModalPage"

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<ChatWidget />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/modal" element={<ModalPage />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App