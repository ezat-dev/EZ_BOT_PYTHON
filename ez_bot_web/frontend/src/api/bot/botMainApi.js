import axiosInstance from '../axiosInstance';

// 현재 로그인 사용자의 EZ BOT 등급과 메뉴 권한(bot_mst_user / bot_adm_permission 기준).
// 반환: { loginId, registered, userName, gradeCode, isAdmin, isMainAdmin, perms }
export function getBotMe() {
  return axiosInstance.get('/bot/main/me').then((res) => res.data.data);
}

// ⚠️ 테스트 전용 — ez_bot main.jsp의 "테스트 계정 전환"과 같다. 비밀번호 없이 서버 세션에 ID만 넣는다.
export function botTestLogin(id) {
  return axiosInstance.get('/bot/test/login', { params: { id } }).then((res) => res.data.data);
}
