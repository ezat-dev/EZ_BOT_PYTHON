import { useCallback, useEffect, useRef, useState } from 'react';
import pyApiInstance, { CHAT_UI_URL } from '../../api/bot/pyApiInstance';
import { logoIconApi } from '../../api/bot/sysPyApi';
import './ChatbotWidget.css';
import useLogoIcon from '../../hooks/useLogoIcon';
import useDragMove from '../../hooks/useDragMove';

/**
 * 오른쪽 아래 플로팅 챗봇 — ez_bot의 chatbot-loader.js(main.jsp가 불러 쓰던 것)를 옮긴 것.
 *
 *  - 아이콘: 흰 선 로봇 SVG(열리면 X) — UI 지침 6번(2026-12-02). 크기는 사용자 설정(icon_size_px).
 *    관리자가 등록한 아이콘 이미지(/api/logo-icon)는 이 버튼에는 쓰지 않는다(설정 화면에는 그대로 있음).
 *    끌어서 옮길 수 있고 위치는 브라우저에 기억한다(ezBotIconPos — 원본과 같은 키).
 *  - 누르면 챗봇 UI(Vite, CHAT_UI_URL)를 iframe으로 연다. iframe은 처음 열 때 만든다.
 *    원본은 /ez_bot/chatbot JSP가 한 번 더 감쌌지만 챗봇 UI가 window.top으로만 메시지를 보내므로 바로 띄운다.
 *    ez_mate는 새 디자인을 쓰므로 주소에 ui=modern을 붙인다(없으면 챗봇 UI가 예전 디자인으로 그린다 — ez_bot JSP 쪽).
 *  - 창 크기는 8방향으로 조절, 사용자별로 Python 설정에 저장(popup_width/height). 위치는 챗봇 머리를 끌면
 *    챗봇 UI가 보내 주는 좌표로 옮기고 브라우저에 기억한다(ezBotPopupPos).
 *  - 챗봇 UI의 [확대]는 이 컴포넌트가 두 번째 iframe(?mode=modal)으로 띄우고, 확대창에서 고른 행은
 *    원래 대화창으로 중계한다.
 */

const ICON_POS_KEY = 'ezBotIconPos';
const POPUP_POS_KEY = 'ezBotPopupPos';
const MIN_W = 380;
const MIN_H = 500;
const RESIZE_DIRS = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'];

function readPos(key) {
  try {
    const p = JSON.parse(localStorage.getItem(key) || 'null');
    return p && typeof p.left === 'number' && typeof p.top === 'number' ? p : null;
  } catch {
    return null;
  }
}

function writePos(key, left, top) {
  try { localStorage.setItem(key, JSON.stringify({ left, top })); } catch { /* 저장 못 해도 동작은 한다 */ }
}

const clamp = (v, min, max) => Math.max(min, Math.min(max, v));

/** 챗봇 버튼 아이콘 — 이모지·이미지 대신 흰 선 로봇 (UI 지침 6번) */
function RobotIcon({ size }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="1.7"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="4" y="8" width="16" height="11" rx="2" />
      <path d="M12 8V5" />
      <circle cx="12" cy="4" r="1" />
      <circle cx="9" cy="13" r="1.2" />
      <circle cx="15" cy="13" r="1.2" />
      <path d="M9.5 16.5h5" />
      <path d="M2 12v3M22 12v3" />
    </svg>
  );
}

function CloseIcon({ size }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2"
         strokeLinecap="round" aria-hidden="true">
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  );
}

export default function ChatbotWidget({ userId = 'guest' }) {
  const btnRef = useRef(null);
  const popupRef = useRef(null);
  const chatFrameRef = useRef(null);
  const modalFrameRef = useRef(null);

  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState(false); // iframe은 처음 열 때 만든다
  const [iconSize, setIconSize] = useState(52);
  const logoIcon = useLogoIcon();
  const [iconBroken, setIconBroken] = useState(false);
  const [iconImg, setIconImg] = useState(null);
  const [modal, setModal] = useState(null); // 확대창에 넘길 데이터
  // 확대창은 안이 iframe 이라 잡을 곳이 없다 — 위에 얇은 제목줄을 두고 그걸 끌어 옮긴다 (2026-12-22)
  const modalDrag = useDragMove();
  const { reset: resetModalDrag } = modalDrag;
  const modalOpen = !!modal;
  useEffect(() => { if (modalOpen) resetModalDrag(); }, [modalOpen, resetModalDrag]);
  const modalRef = useRef(null);
  modalRef.current = modal;
  // 2026-12-16: 확대창 닫기(닫기·X·바깥 누르기) — PLC 입출력 모달이면 대화창에 알려 "지금 켜져 있는 신호" 목록을 다시 띄우게 한다
  const closeModal = () => {
    if (modalRef.current?.tableType === 'plc_io') {
      chatFrameRef.current?.contentWindow?.postMessage({ type: 'EZ_BOT_MODAL_CLOSED', tableType: 'plc_io' }, '*');
    }
    setModal(null);
  };

  // ── 사용자 설정(아이콘 크기·창 크기) / 전역 아이콘 이미지 ──
  useEffect(() => {
    pyApiInstance.get('/settings', { params: { user_id: userId } })
      .then(({ data }) => {
        if (typeof data?.icon_size_px === 'number') setIconSize(data.icon_size_px);
        if (typeof data?.popup_width === 'number' && typeof data?.popup_height === 'number' && popupRef.current) {
          popupRef.current.style.width = `${data.popup_width}px`;
          popupRef.current.style.height = `${data.popup_height}px`;
        }
      })
      .catch((e) => console.warn('[EZ BOT] 아이콘/창 크기 설정 조회 실패(기본값 사용):', e));
    logoIconApi.config()
      .then((d) => { if (d?.icon?.exists) setIconImg(logoIconApi.imageUrl('icon')); })
      .catch((e) => console.warn('[EZ BOT] 아이콘 설정 조회 실패(기본 아이콘 사용):', e));
  }, [userId]);

  // ── 아이콘 위치: 저장된 위치를 크기에 맞게 화면 안으로 ──
  const placeIcon = useCallback((left, top) => {
    const btn = btnRef.current;
    if (!btn) return null;
    const l = clamp(left, 4, window.innerWidth - btn.offsetWidth - 4);
    const t = clamp(top, 4, window.innerHeight - btn.offsetHeight - 4);
    Object.assign(btn.style, { left: `${l}px`, top: `${t}px`, right: 'auto', bottom: 'auto' });
    return { left: l, top: t };
  }, []);

  useEffect(() => {
    const saved = readPos(ICON_POS_KEY);
    if (!saved) return;
    const p = placeIcon(saved.left, saved.top);
    if (p && (p.left !== saved.left || p.top !== saved.top)) writePos(ICON_POS_KEY, p.left, p.top);
  }, [iconSize, placeIcon]);

  // ── 아이콘 끌기 / 누르기 ──
  const drag = useRef(null);
  const onBtnDown = (e) => {
    const r = btnRef.current.getBoundingClientRect();
    drag.current = { x: e.clientX, y: e.clientY, left: r.left, top: r.top, moved: false };
    btnRef.current.setPointerCapture(e.pointerId);
  };
  const onBtnMove = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) d.moved = true;
    if (d.moved) {
      e.preventDefault();
      placeIcon(d.left + dx, d.top + dy);
    }
  };
  const onBtnUp = (e) => {
    const d = drag.current;
    if (!d) return;
    try { btnRef.current.releasePointerCapture(e.pointerId); } catch { /* 이미 풀림 */ }
    if (d.moved) {
      const r = btnRef.current.getBoundingClientRect();
      writePos(ICON_POS_KEY, r.left, r.top);
    }
    // click 이벤트가 바로 뒤따르므로 moved는 click에서 보고 지운다
  };
  const onBtnClick = () => {
    if (drag.current?.moved) {
      drag.current = null;
      return;
    }
    drag.current = null;
    setLoaded(true);
    if (!open) {
      // 창은 기본 우측하단 — 머리를 끌어 옮겨 둔 적이 있으면 그 자리
      const popup = popupRef.current;
      const saved = readPos(POPUP_POS_KEY);
      if (popup && saved) {
        popup.style.display = 'block'; // 크기를 재려면 보여야 한다
        Object.assign(popup.style, {
          left: `${clamp(saved.left, 4, window.innerWidth - popup.offsetWidth - 4)}px`,
          top: `${clamp(saved.top, 4, window.innerHeight - popup.offsetHeight - 4)}px`,
          right: 'auto', bottom: 'auto',
        });
        popup.style.display = '';
      }
    }
    setOpen((v) => !v);
  };

  // ── 창 크기 조절(8방향) ──
  const resize = useRef(null);
  const onResizeDown = (e, dir) => {
    const r = popupRef.current.getBoundingClientRect();
    resize.current = { dir, x: e.clientX, y: e.clientY, w: r.width, h: r.height, left: r.left, top: r.top };
    e.currentTarget.setPointerCapture(e.pointerId);
    e.preventDefault();
    e.stopPropagation();
  };
  const onResizeMove = (e) => {
    const s = resize.current;
    if (!s) return;
    const dx = e.clientX - s.x;
    const dy = e.clientY - s.y;
    let { w, h, left, top } = s;
    if (s.dir.includes('e')) w = s.w + dx;
    if (s.dir.includes('w')) { w = s.w - dx; left = s.left + dx; }
    if (s.dir.includes('s')) h = s.h + dy;
    if (s.dir.includes('n')) { h = s.h - dy; top = s.top + dy; }
    if (w < MIN_W) { if (s.dir.includes('w')) left = s.left + (s.w - MIN_W); w = MIN_W; }
    if (h < MIN_H) { if (s.dir.includes('n')) top = s.top + (s.h - MIN_H); h = MIN_H; }
    w = Math.min(w, window.innerWidth - 16);
    h = Math.min(h, window.innerHeight - 16);
    Object.assign(popupRef.current.style, {
      width: `${w}px`, height: `${h}px`, left: `${left}px`, top: `${top}px`, right: 'auto', bottom: 'auto',
    });
  };
  const onResizeUp = (e) => {
    if (!resize.current) return;
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* 이미 풀림 */ }
    resize.current = null;
    const r = popupRef.current.getBoundingClientRect();
    pyApiInstance.post('/settings', { user_id: userId, popup_width: Math.round(r.width), popup_height: Math.round(r.height) })
      .catch((err) => console.warn('[EZ BOT] 채팅창 크기 저장 실패:', err));
  };

  // ── 챗봇 UI → 이 창 메시지 ──
  useEffect(() => {
    let popupDrag = null;
    const onMessage = (e) => {
      const chatWin = chatFrameRef.current?.contentWindow;
      const modalWin = modalFrameRef.current?.contentWindow;
      if (!e.source || (e.source !== chatWin && e.source !== modalWin)) return; // 우리 iframe에서 온 것만
      const msg = e.data;
      if (!msg || !msg.type) return;
      const popup = popupRef.current;

      switch (msg.type) {
        case 'EZ_BOT_ICON_SETTINGS_CHANGED':
          if (typeof msg.icon_size_px === 'number') setIconSize(msg.icon_size_px);
          break;
        case 'EZ_BOT_POPUP_DRAG_START': {
          // iframe 안 좌표와 이 창 좌표는 원점이 다르지만 움직인 양(델타)은 같다
          const r = popup.getBoundingClientRect();
          popupDrag = { x: msg.x, y: msg.y, left: r.left, top: r.top };
          break;
        }
        case 'EZ_BOT_POPUP_DRAG_MOVE':
          if (!popupDrag) break;
          Object.assign(popup.style, {
            left: `${clamp(popupDrag.left + msg.x - popupDrag.x, 4, window.innerWidth - popup.offsetWidth - 4)}px`,
            top: `${clamp(popupDrag.top + msg.y - popupDrag.y, 4, window.innerHeight - popup.offsetHeight - 4)}px`,
            right: 'auto', bottom: 'auto',
          });
          break;
        case 'EZ_BOT_POPUP_DRAG_END': {
          popupDrag = null;
          const r = popup.getBoundingClientRect();
          writePos(POPUP_POS_KEY, r.left, r.top);
          break;
        }
        case 'OPEN_MODAL':
        case 'OPEN_FAQ_TABLE_MODAL':
          setModal({
            type: 'RENDER_MODAL_CONTENT',
            title: msg.title,
            data: msg.data,
            rows: msg.rows,
            components: msg.components,
            tableType: msg.type === 'OPEN_FAQ_TABLE_MODAL' ? 'faq_table' : msg.tableType,
            relist: msg.relist,   // 최근 생산현황 LOT 표 — 고른 뒤 표를 다시 띄울지 (2026-12-16)
          });
          break;
        case 'EZ_BOT_MODAL_READY':
          // 확대창이 준비되면 그때 데이터를 보낸다(먼저 보내면 놓친다)
          if (modalWin && modalRef.current) modalWin.postMessage(modalRef.current, '*');
          break;
        case 'EZ_BOT_CLOSE_MODAL':
          closeModal();
          break;
        case 'EZ_BOT_MODAL_ACTION':
          // 확대창에서 고른 행 → 원래 대화창으로 중계하고 확대창은 닫는다
          chatWin?.postMessage({ type: 'EZ_BOT_APPLY_MODAL_ACTION', action: msg.action, payload: msg.payload }, '*');
          setModal(null);
          break;
        default:
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, []);

  const imgSize = Math.round(iconSize * 0.54);
  // 시스템 설정 › 로고/아이콘 관리의 챗봇 런처 아이콘 (없거나 깨지면 기본 로봇 그림)

  return (
    <>
      <button
        ref={btnRef}
        type="button"
        className="ezbw-btn"
        title="EZ BOT 열기"
        style={{ width: iconSize, height: iconSize, fontSize: Math.round(iconSize * 0.5) }}
        onPointerDown={onBtnDown}
        onPointerMove={onBtnMove}
        onPointerUp={onBtnUp}
        onPointerCancel={onBtnUp}
        onClick={onBtnClick}
      >
        {open ? <CloseIcon size={Math.round(iconSize * 0.42)} />
          : logoIcon.icon && !iconBroken
            ? <img className="ezbw-btn-img" src={logoIcon.icon} alt="" draggable={false} onError={() => setIconBroken(true)} />
            : <RobotIcon size={imgSize} />}
      </button>

      <div ref={popupRef} className={`ezbw-popup${open ? ' is-open' : ''}`}>
        <div className="ezbw-popup-inner">
          {loaded && (
            <iframe ref={chatFrameRef} title="EZ BOT" src={`${CHAT_UI_URL}/?userId=${encodeURIComponent(userId)}&ui=modern`} />
          )}
        </div>
        {RESIZE_DIRS.map((dir) => (
          <div
            key={dir}
            className={`ezbw-resize ${dir}`}
            onPointerDown={(e) => onResizeDown(e, dir)}
            onPointerMove={onResizeMove}
            onPointerUp={onResizeUp}
            onPointerCancel={onResizeUp}
          />
        ))}
      </div>

      {modal && (
        // 2026-12-22: 배경을 눌러도 닫히지 않는다(사용자 요청) — 제목줄의 닫기로 닫는다
        <div className="ezbw-modal-overlay">
          {/* PLC 입출력(래더) 모달은 래더가 넓어서 더 크게 연다 */}
          <div className={`ezbw-modal-box${modal.tableType === 'plc_io' ? ' is-wide' : ''}`} data-drag-box style={modalDrag.style}>
            {/* 2026-12-22: PLC 입출력 창은 제목줄을 두지 않는다(사용자 요청 — 창 안에 자체 제목·닫기가 있음) */}
            {modal.tableType !== 'plc_io' && (
              <div className="ezbw-modal-bar" {...modalDrag.handleProps} title="끌어서 옮기기 · 더블클릭하면 가운데로">
                <span>EZ BOT</span>
                <button type="button" className="ezbw-modal-bar-close" onClick={closeModal}>닫기</button>
              </div>
            )}
            <iframe ref={modalFrameRef} title="EZ BOT 확대" src={`${CHAT_UI_URL}/?mode=modal&userId=${encodeURIComponent(userId)}&ui=modern`} />
          </div>
        </div>
      )}
    </>
  );
}
