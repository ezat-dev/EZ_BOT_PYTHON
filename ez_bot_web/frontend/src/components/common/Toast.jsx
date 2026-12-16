import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { IconAlertTriangle, IconCircleCheck, IconInfoCircle, IconX } from '@tabler/icons-react';

const ToastContext = createContext(null);

const ICONS = {
  success: IconCircleCheck,
  error: IconAlertTriangle,
  info: IconInfoCircle,
};

// 오류는 읽고 대처할 시간이 필요해서 더 오래 띄운다.
const DURATION = { success: 3000, info: 3000, error: 6000 };

/**
 * 화면 오른쪽 아래 알림. ez_bot 화면마다 있던 showToast()/alert(오류)를 대신한다.
 *
 * 사용: const toast = useToast(); toast.success('저장되었습니다.'); toast.error(msg);
 * 여러 개가 겹치면 위로 쌓이고, 클릭하면 바로 닫힌다. 메시지의 줄바꿈(\n)은 그대로 보인다 —
 * 서버의 DB 오류 안내가 여러 줄로 온다.
 */
export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const idRef = useRef(0);

  const dismiss = useCallback((id) => {
    setToasts((list) => list.filter((t) => t.id !== id));
  }, []);

  const show = useCallback((type, message) => {
    const id = ++idRef.current;
    setToasts((list) => [...list, { id, type, message: String(message ?? '') }]);
    setTimeout(() => dismiss(id), DURATION[type] ?? 3000);
  }, [dismiss]);

  const api = useMemo(() => ({
    success: (msg) => show('success', msg),
    error: (msg) => show('error', msg),
    info: (msg) => show('info', msg),
  }), [show]);

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="ui-toast-stack" role="status" aria-live="polite">
        {toasts.map((t) => {
          const Icon = ICONS[t.type] ?? IconInfoCircle;
          return (
            <div key={t.id} className={`ui-toast ui-toast-${t.type}`} onClick={() => dismiss(t.id)}>
              <Icon size={18} stroke={2} className="ui-toast-icon" />
              <span className="ui-toast-msg">{t.message}</span>
              <IconX size={14} className="ui-toast-close" />
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error('useToast는 ToastProvider 내부에서만 사용할 수 있습니다.');
  }
  return ctx;
}
