import { FONT_DEFAULT, FONT_PTS, THEMES, useUiPrefs } from '../../../context/UiPrefsContext';

/**
 * 시스템 설정 › 화면 설정 — 관리 화면의 테마색 · 글씨 크기 (2026-12-15)
 * 고르는 즉시 적용되고, 계정별로 이 브라우저에 기억한다.
 * 프롬프트창(챗봇 위젯)은 따로 — 위젯 오른쪽 위 설정에서 바꾼다.
 */
export default function ScreenPrefsTab() {
  const { theme, setTheme, fontPt, setFontPt } = useUiPrefs();

  return (
    <div className="card" style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 720 }}>
      <div style={{ fontSize: 12, color: 'var(--sub)' }}>
        관리 화면에만 적용됩니다. 프롬프트창(챗봇)의 테마색·글씨 크기는 챗봇 창의 설정에서 따로 바꿉니다.
        고르면 바로 적용되고, 이 계정·이 브라우저에 기억됩니다.
      </div>

      <section>
        <div style={st.h}>테마색</div>
        <div style={st.row}>
          {THEMES.map((t) => {
            const on = t.v === theme;
            return (
              <button key={t.v} type="button" className="ui-btn" onClick={() => setTheme(t.v)}
                      style={{ ...st.opt, fontWeight: on ? 700 : 400, outline: on ? '2px solid #222' : 'none' }}>
                <span style={{ ...st.swatch, background: t.color }} />
                {t.label}
              </button>
            );
          })}
        </div>
      </section>

      <section>
        <div style={st.h}>글씨 크기</div>
        <div style={st.row}>
          {FONT_PTS.map((pt) => {
            const on = pt === fontPt;
            return (
              <button key={pt} type="button" className="ui-btn" onClick={() => setFontPt(pt)}
                      style={{ ...st.opt, fontWeight: on ? 700 : 400, outline: on ? '2px solid #222' : 'none' }}>
                {pt}pt{pt === FONT_DEFAULT ? ' (기본)' : ''}
              </button>
            );
          })}
        </div>
        <div style={{ marginTop: 8, fontSize: 12, color: 'var(--sub)' }}>
          본문 화면과 팝업(등록·수정 창, 확인창, 알림)이 같이 커집니다. 왼쪽 메뉴와 위쪽 제목줄은 그대로입니다.
        </div>
      </section>
    </div>
  );
}

const st = {
  h: { fontWeight: 700, fontSize: 13, marginBottom: 8 },
  row: { display: 'flex', flexWrap: 'wrap', gap: 6 },
  opt: { display: 'inline-flex', alignItems: 'center', gap: 6, outlineOffset: 1 },
  swatch: { width: 12, height: 12, borderRadius: 2, display: 'inline-block' },
};
