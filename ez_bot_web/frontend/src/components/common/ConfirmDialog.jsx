import { createContext, useCallback, useContext, useRef, useState } from 'react';
import Modal from './Modal';

const ConfirmContext = createContext(null);

/**
 * window.confirm 대신 쓰는 확인창.
 *
 * 사용: const confirm = useConfirm();
 *       if (!(await confirm('비활성화 하시겠습니까?'))) return;
 *       await confirm({ title: '삭제', message: '...', confirmText: '삭제', danger: true });
 *
 * 브라우저 confirm은 화면 전체를 멈추고 모양을 바꿀 수 없어서, 위험한 동작(삭제·DROP)을
 * 빨간 버튼으로 구분할 수가 없었다.
 */
export function ConfirmProvider({ children }) {
  const [state, setState] = useState(null);
  const resolveRef = useRef(null);

  const confirm = useCallback((opts) => {
    const o = typeof opts === 'string' ? { message: opts } : opts;
    return new Promise((resolve) => {
      resolveRef.current = resolve;
      setState({
        title: o.title ?? '확인',
        message: o.message,
        confirmText: o.confirmText ?? '확인',
        cancelText: o.cancelText ?? '취소',
        danger: Boolean(o.danger),
      });
    });
  }, []);

  const close = (result) => {
    resolveRef.current?.(result);
    resolveRef.current = null;
    setState(null);
  };

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      <Modal
        open={state !== null}
        title={state?.title}
        width={380}
        onClose={() => close(false)}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => close(false)}>{state?.cancelText}</button>
            <button
              type="button"
              className={`ui-btn ${state?.danger ? 'ui-btn-danger' : 'ui-btn-primary'}`}
              onClick={() => close(true)}
              autoFocus
            >
              {state?.confirmText}
            </button>
          </>
        )}
      >
        <div className="ui-confirm-msg">{state?.message}</div>
      </Modal>
    </ConfirmContext.Provider>
  );
}

export function useConfirm() {
  const ctx = useContext(ConfirmContext);
  if (!ctx) {
    throw new Error('useConfirm은 ConfirmProvider 내부에서만 사용할 수 있습니다.');
  }
  return ctx;
}
