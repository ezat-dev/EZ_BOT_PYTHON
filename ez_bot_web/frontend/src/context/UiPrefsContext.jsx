import { createContext, useContext } from 'react';

/**
 * 관리 화면 표시 설정 — 테마색 · 글씨 크기 (2026-12-15)
 * · 프롬프트창(챗봇 위젯)의 테마색·글씨 크기와는 따로다(위젯은 위젯 ⚙ 설정에서).
 * · 값은 BotLayout 이 들고 적용하며(<html data-theme>, 본문·팝업 배율), 바꾸는 화면은 시스템 설정 › 화면 설정.
 * · 계정별로 이 브라우저의 localStorage 에 기억한다.
 */

// 테마 — 지침(ezbot_ui_claude_code_prompt.md 8번) 순서: 보라 → 자주 → 딥 틸 → 올리브 → 먹색+테라코타 → 변경 전. 기본 딥 틸
export const THEMES = [
  { v: 'purple', label: '보라', color: '#5b4b8a' },
  { v: 'wine', label: '자주', color: '#8a3a63' },
  { v: 'teal', label: '딥 틸', color: '#2c6e74' },
  { v: 'olive', label: '올리브', color: '#5f6b3a' },
  { v: 'terra', label: '먹색+테라코타', color: '#a4553a' },
  { v: 'legacy', label: '변경 전', color: '#3b82f6' },
];
export const THEME_DEFAULT = 'teal';

// 글씨 크기(pt) — 기본 10pt(=13px). 화면마다 px 로 고정된 글자가 많아 배율(zoom)로 키운다
export const FONT_PTS = [9, 10, 11, 12, 13, 14, 16];
export const FONT_DEFAULT = 10;

export const UiPrefsContext = createContext({
  theme: THEME_DEFAULT,
  setTheme: () => {},
  fontPt: FONT_DEFAULT,
  setFontPt: () => {},
});

export const useUiPrefs = () => useContext(UiPrefsContext);
