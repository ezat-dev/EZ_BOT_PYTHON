import { useRef, useState } from 'react';

/**
 * 왼쪽: 파일 끌어다 놓기/클릭 선택 영역, 오른쪽: 파일 칩 목록.
 * ez_bot 매뉴얼관리·보전이력 화면의 드래그앤드롭 UI(.drop-zone + .file-preview-zone)를 옮긴 것.
 *
 * @param onFiles  (File[]) => void — 고르거나 떨어뜨린 파일들
 * @param dropText 왼쪽 영역 문구(선택 개수 등)
 * @param items    오른쪽 칩 [{ key, name, onRemove }]
 */
export default function FileDropPicker({ onFiles, dropText, items, emptyText = '선택된 파일이 여기 표시됩니다', disabled = false }) {
  const inputRef = useRef(null);
  const [over, setOver] = useState(false);

  const stop = (e) => { e.preventDefault(); e.stopPropagation(); };

  return (
    <div className="mh-drop-wrap">
      <div
        className={`mh-drop-zone${over ? ' is-over' : ''}`}
        onClick={() => !disabled && inputRef.current?.click()}
        onDragEnter={(e) => { stop(e); setOver(true); }}
        onDragOver={(e) => { stop(e); setOver(true); }}
        onDragLeave={(e) => { stop(e); setOver(false); }}
        onDrop={(e) => {
          stop(e);
          setOver(false);
          if (!disabled) onFiles(Array.from(e.dataTransfer.files || []));
        }}
      >
        <div>{dropText}</div>
        <input
          ref={inputRef}
          type="file"
          multiple
          style={{ display: 'none' }}
          onChange={(e) => {
            onFiles(Array.from(e.target.files || []));
            e.target.value = '';
          }}
        />
      </div>
      <div className="mh-drop-preview">
        {items.length === 0 ? (
          <div className="mh-drop-preview-empty">{emptyText}</div>
        ) : (
          <div className="mh-drop-preview-list">
            {items.map((it) => (
              <div key={it.key} className="mh-file-chip">
                <span title={it.name}>{it.name}</span>
                <button
                  type="button"
                  className="mh-file-chip-remove"
                  onClick={(e) => { e.stopPropagation(); it.onRemove(); }}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

/** 같은 이름·크기의 파일은 한 번만 담는다(원본 규칙). */
export function mergeFiles(prev, added) {
  const next = [...prev];
  added.forEach((f) => {
    if (!next.some((p) => p.name === f.name && p.size === f.size)) next.push(f);
  });
  return next;
}
