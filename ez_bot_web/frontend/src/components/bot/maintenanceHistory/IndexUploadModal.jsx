import { useEffect, useState } from 'react';
import Modal from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { INDEX_DOC_TYPE, maintenanceFileApi } from '../../../api/bot/admMaintenanceHistoryApi';
import FileDropPicker, { mergeFiles } from './FileDropPicker';

/**
 * 인덱스 노드에 파일 첨부 — 고른 파일을 하나씩 차례로 Python /files/upload에 올린다(진행률 표시).
 * 실패한 파일이 있어도 나머지는 계속 올리고, 끝나면 성공/실패 개수를 알려 준다(원본과 같다).
 */
export default function IndexUploadModal({ open, nodeId, pathLabel, onClose, onDone }) {
  const toast = useToast();
  const [files, setFiles] = useState([]);
  const [progress, setProgress] = useState(null); // { index, total, name, percent }

  useEffect(() => {
    if (open) { setFiles([]); setProgress(null); }
  }, [open]);

  const upload = async () => {
    if (!files.length) { toast.info('파일을 선택해주세요.'); return; }
    if (!nodeId) { toast.info('트리에서 하위 항목을 먼저 선택해주세요.'); return; }

    const list = files.slice();
    let successCount = 0;
    const failList = [];
    for (let i = 0; i < list.length; i += 1) {
      const file = list[i];
      setProgress({ index: i + 1, total: list.length, name: file.name, percent: Math.round((i / list.length) * 100) });
      try {
        // eslint-disable-next-line no-await-in-loop
        await maintenanceFileApi.upload(file, INDEX_DOC_TYPE, nodeId);
        successCount += 1;
      } catch {
        failList.push(file.name);
      }
    }
    setProgress(null);
    if (failList.length === 0) toast.success(`${list.length}개 파일 업로드 완료`);
    else toast.error(`${successCount}개 성공, ${failList.length}개 실패 (${failList.join(', ')})`);
    setFiles([]);
    onDone();
  };

  const busy = progress !== null;

  return (
    <Modal open={open} title={`파일 첨부 — ${pathLabel}`} width={560} onClose={onClose} busy={busy}>
      <FileDropPicker
        disabled={busy}
        onFiles={(added) => setFiles((prev) => mergeFiles(prev, added))}
        dropText={files.length ? `${files.length}개 파일 선택됨` : '파일을 여기로 끌어다 놓거나, 클릭해서 선택하세요'}
        items={files.map((f, idx) => ({
          key: `${f.name}-${f.size}`,
          name: f.name,
          onRemove: () => !busy && setFiles((prev) => prev.filter((_, i) => i !== idx)),
        }))}
      />
      <button
        type="button"
        className="ui-btn ui-btn-primary"
        style={{ marginTop: 14, width: '100%', justifyContent: 'center' }}
        onClick={upload}
        disabled={busy}
      >
        업로드
      </button>
      {progress && (
        <div className="mh-progress">
          <div className="mh-progress-head">
            <span>업로드 중... {progress.name}</span>
            <span>{progress.index}/{progress.total}</span>
          </div>
          <div className="mh-progress-track">
            <div className="mh-progress-bar" style={{ width: `${progress.percent}%` }} />
          </div>
        </div>
      )}
    </Modal>
  );
}
