import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  // ✅ .env 파일에서 VITE_API_PROXY_TARGET을 읽어옴 — IP/포트를 바꿔야 하면
  //    이 파일이 아니라 .env만 고치면 됨 (수정 후 vite 재시작 필요)
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget = env.VITE_API_PROXY_TARGET || 'http://192.168.1.103:8082'

  return {
    plugins: [react()],
    server: {
      host: '0.0.0.0',  // ✅ 외부 접근 허용
      port: 5173,
      allowedHosts: [
        'ezat.iptime.org'
      ],
      // ✅ /api로 시작하는 요청은, 브라우저가 어떤 주소/포트로 접속했든 상관없이
      //    vite 개발서버가 "내부에서" 파이썬 API로 대신 전달해줌.
      //    외부포트(1038)와 내부포트(8082)가 달라서 생기던 문제를 근본적으로 우회함 —
      //    이제 프론트엔드는 그냥 같은 origin(/api/...)으로만 요청하면 되고,
      //    실제 포트로의 연결은 서버(vite)끼리 내부망에서 알아서 처리함.
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        }
      }
    }
  }
})
