import { useEffect, useRef, useState } from 'react';
import Modal, { FormField } from '../../common/Modal';

/**
 * 원본의 window.prompt('추가할 항목 이름은?') / prompt('새 이름은?', 기존이름)를 대신하는 입력창.
 *
 * @param open         { title, label, initial } | null
 * @param onSubmit     (trimmedName) => Promise|void — 빈 값이면 부르지 않고 닫는다(원본과 같다)
 */
export default function NamePromptModal({ open, onClose, onSubmit }) {
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) {
      setValue(open.initial ?? '');
      setBusy(false);
      setTimeout(() => {
        inputRef.current?.focus();
        inputRef.current?.select();
      }, 0);
    }
  }, [open]);

  const submit = async () => {
    const name = value.trim();
    if (!name) { onClose(); return; }
    setBusy(true);
    try {
      await onSubmit(name);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open !== null}
      title={open?.title ?? ''}
      width={400}
      onClose={onClose}
      busy={busy}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>취소</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={submit} disabled={busy}>확인</button>
        </>
      )}
    >
      <FormField label={open?.label}>
        <input
          ref={inputRef}
          type="text"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.nativeEvent.isComposing) submit();
          }}
        />
      </FormField>
    </Modal>
  );
}
