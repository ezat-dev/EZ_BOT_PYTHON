import { useEffect, useRef } from 'react';
import { IconX } from '@tabler/icons-react';

/** 지금 열려 있는 모달들(나중에 열린 것이 끝). Esc를 맨 위 모달에만 주려고 둔다. */
const openStack = [];

/**
 * 공통 모달(등록/수정 폼 등).
 *
 * 배경을 눌러 닫을 때는 "누른 곳과 뗀 곳이 둘 다 배경"일 때만 닫는다. 입력칸에서 글자를
 * 드래그로 선택하다가 배경에서 마우스를 떼면 브라우저가 배경 클릭으로 처리해 모달이
 * 닫혀 버리던 문제를 ez_bot main.jsp에서 이렇게 고쳤고, 그 규칙을 그대로 가져왔다.
 *
 * @param open     열림 여부(닫혀 있으면 아무것도 그리지 않는다 — 열 때마다 폼이 새로 그려진다)
 * @param footer   아래 버튼 영역(취소/저장 등)
 * @param width    본문 너비(px). 기본 480 — ez_bot 모달 크기
 * @param busy     저장 중이면 배경 클릭·Esc로 닫히지 않는다
 */
export default function Modal({ open, title, onClose, footer, width = 480, busy = false, children }) {
  const downOnBgRef = useRef(false);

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
    <div
      className="ui-modal-bg"
      onMouseDown={(e) => { downOnBgRef.current = e.target === e.currentTarget; }}
      onMouseUp={(e) => {
        if (downOnBgRef.current && e.target === e.currentTarget && !busy) onClose?.();
        downOnBgRef.current = false;
      }}
    >
      <div className="ui-modal" style={{ width }} role="dialog" aria-modal="true" aria-label={title}>
        <div className="ui-modal-header">
          <h3>{title}</h3>
          <button type="button" className="ui-modal-close" onClick={onClose} disabled={busy} aria-label="닫기">
            <IconX size={18} />
          </button>
        </div>
        <div className="ui-modal-body">{children}</div>
        {footer && <div className="ui-modal-footer">{footer}</div>}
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
