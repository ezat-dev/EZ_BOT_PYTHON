import { Children, Fragment, isValidElement, useEffect, useRef } from 'react';
import { IconX } from '@tabler/icons-react';
import useDragMove from '../../hooks/useDragMove';

/** 지금 열려 있는 모달들(나중에 열린 것이 끝). Esc를 맨 위 모달에만 주려고 둔다. */
const openStack = [];

/** 버튼 안 글자만 모은다(공백 제거). */
function textOf(node) {
  if (node == null || typeof node === 'boolean') return '';
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (isValidElement(node)) return textOf(node.props.children);
  return '';
}

const CLOSE_WORDS = new Set(['취소', '닫기']);

/**
 * footer에서 창만 닫는 '취소'·'닫기' 버튼을 뺀다 — 닫기는 모달이 맨 오른쪽에 하나로 붙인다 (2026-12-16).
 * 화면마다 넣던 취소/닫기는 모두 onClose와 같은 일(창 닫기)만 했다.
 */
function withoutCloseButtons(node) {
  return Children.map(node, (child) => {
    if (!isValidElement(child)) return child;
    if (child.type === Fragment) return withoutCloseButtons(child.props.children);
    if (child.type === 'button' && CLOSE_WORDS.has(textOf(child.props.children).replace(/\s/g, ''))) return null;
    return child;
  });
}

/**
 * 공통 모달(등록/수정 폼 등).
 *
 * 배경을 눌러도 닫히지 않는다(2026-12-22 사용자 요청). 닫기 버튼(우측 상단 X·우측 하단 닫기)과 Esc 로 닫는다.
 *
 * @param open     열림 여부(닫혀 있으면 아무것도 그리지 않는다 — 열 때마다 폼이 새로 그려진다)
 * @param footer   아래 버튼 영역(저장 등). 맨 오른쪽 '닫기'는 모달이 항상 붙이고,
 *                 여기 넣은 '취소'·'닫기' 버튼은 빠진다.
 * @param width    본문 너비(px). 기본 480 — ez_bot 모달 크기
 * @param busy     저장 중이면 Esc·닫기로 닫히지 않는다
 * @param fit      true 면 본문(모달 전체)은 스크롤하지 않는다 — 안의 표만 남은 높이를 나눠 갖고 그 안에서 스크롤 (2026-12-24 사용자 요청, 감지 모델 화면)
 */
export default function Modal({ open, title, onClose, footer, width = 480, busy = false, fit = false, children }) {
  // 제목줄을 끌어 옮긴다(2026-12-22). 열 때마다 가운데에서 시작, 제목줄 더블클릭으로 제자리.
  const drag = useDragMove();
  const { reset: resetDrag } = drag;
  useEffect(() => { if (open) resetDrag(); }, [open, resetDrag]);

  // onClose는 보통 매 렌더 새로 만든 화살표 함수라, 의존성에 넣으면 렌더마다 스택 순서가 바뀐다.
  const latestRef = useRef({ onClose, busy });
  latestRef.current = { onClose, busy };

  useEffect(() => {
    if (!open) return undefined;
    // 수정 모달 위에 확인창이 뜨는 식으로 겹칠 수 있다 — Esc는 맨 위 하나만 닫는다.
    const token = {};
    openStack.push(token);
    const onKey = (e) => {
      const { onClose: close, busy: isBusy } = latestRef.current;
      if (e.key === 'Escape' && !isBusy && openStack[openStack.length - 1] === token) close?.();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      const i = openStack.indexOf(token);
      if (i >= 0) openStack.splice(i, 1);
    };
  }, [open]);

  if (!open) return null;

  return (
    // 2026-12-22: 배경을 눌러도 닫히지 않는다(사용자 요청) — 닫기 버튼·Esc 로만 닫는다
    <div className="ui-modal-bg">
      <div className="ui-modal" data-drag-box style={{ width, ...drag.style }} role="dialog" aria-modal="true" aria-label={title}>
        <div className="ui-modal-header" {...drag.handleProps} title="끌어서 옮기기 · 더블클릭하면 가운데로">
          <h3>{title}</h3>
          <button type="button" className="ui-modal-close" onClick={onClose} disabled={busy} aria-label="닫기">
            <IconX size={18} />
          </button>
        </div>
        <div className={fit ? 'ui-modal-body ui-modal-fit' : 'ui-modal-body'}>{children}</div>
        {/* 모든 모달의 우측 하단에는 항상 닫기 (2026-12-16) */}
        <div className="ui-modal-footer">
          {footer && withoutCloseButtons(footer)}
          {onClose && (
            <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>닫기</button>
          )}
        </div>
      </div>
    </div>
  );
}

/** 폼 안의 소제목(기본정보 등) */
export function FormSection({ children }) {
  return <div className="ui-form-section">{children}</div>;
}

/** 두 칸짜리 줄. 안에 FormField를 나란히 둔다. */
export function FormGrid({ cols = 2, children }) {
  return <div className="ui-form-grid" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>{children}</div>;
}

/**
 * 라벨 + 입력칸 한 줄. 입력칸은 children으로 넣는다(input/select/textarea 아무거나).
 * error가 있으면 입력칸 아래 빨간 글씨로 보인다.
 */
export function FormField({ label, required, error, hint, children }) {
  return (
    <div className={`ui-form-row${error ? ' has-error' : ''}`}>
      {label && (
        <label>
          {label}
          {required && <span className="ui-required"> *</span>}
        </label>
      )}
      {children}
      {error ? <div className="ui-form-error">{error}</div> : hint && <div className="ui-form-hint">{hint}</div>}
    </div>
  );
}
