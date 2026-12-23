import { useCallback, useRef, useState } from 'react';

/**
 * ⚠️ 관리 화면(ez_bot_web/frontend/src/hooks/useDragMove.js) 사본 — 위젯 PLC 값 변경 창에서 쓴다.
 * 모달을 제목줄로 끌어 옮기기 (2026-12-22 — MES↔챗봇 연동의 데이터 미리보기처럼 모든 모달을 이동 가능하게)
 *
 * 가운데 정렬(flex)은 그대로 두고 transform 으로만 옮긴다 — 화면마다 배치 CSS를 바꾸지 않아도 된다.
 *   const drag = useDragMove();
 *   <div style={{ ...drag.style }}> <div {...drag.handleProps}>제목</div> … </div>
 * 버튼·입력칸을 누른 것은 끌기로 보지 않는다. 제목줄이 화면 밖으로 나가 다시 못 잡는 일이 없게 범위를 막는다.
 * 끄는 동안 iframe 이 마우스를 가져가지 않게 body 에 ui-dragging 을 붙인다(common.css).
 */
const SKIP = 'button, input, select, textarea, a, label, [data-no-drag]';
const KEEP = 60; // 화면 안에 남겨 둘 최소 폭(px)

export default function useDragMove() {
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const offsetRef = useRef(offset);
  offsetRef.current = offset;

  const reset = useCallback(() => setOffset({ x: 0, y: 0 }), []);

  const onMouseDown = useCallback((e) => {
    if (e.button !== 0 || e.target.closest(SKIP)) return;
    const box = e.currentTarget.closest('[data-drag-box]') || e.currentTarget.parentElement;
    if (!box) return;
    e.preventDefault();
    const rect = box.getBoundingClientRect();
    const start = { x: e.clientX, y: e.clientY, ox: offsetRef.current.x, oy: offsetRef.current.y };
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const move = (ev) => {
      let dx = ev.clientX - start.x;
      let dy = ev.clientY - start.y;
      // 상자 왼쪽이 -(폭-KEEP) ~ (화면폭-KEEP), 위쪽이 0 ~ (화면높이-40) 안에 있게
      dx = Math.min(Math.max(dx, -(rect.left + rect.width - KEEP)), vw - KEEP - rect.left);
      dy = Math.min(Math.max(dy, -rect.top), vh - 40 - rect.top);
      setOffset({ x: start.ox + dx, y: start.oy + dy });
    };
    const up = () => {
      document.removeEventListener('mousemove', move);
      document.removeEventListener('mouseup', up);
      document.body.classList.remove('ui-dragging');
    };
    document.body.classList.add('ui-dragging');
    document.addEventListener('mousemove', move);
    document.addEventListener('mouseup', up);
  }, []);

  const moved = offset.x !== 0 || offset.y !== 0;
  return {
    offset,
    reset,
    style: moved ? { transform: `translate(${offset.x}px, ${offset.y}px)` } : undefined,
    handleProps: { onMouseDown, onDoubleClick: (e) => { if (!e.target.closest(SKIP)) reset(); }, style: { cursor: 'move' } },
  };
}
