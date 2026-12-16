import { useEffect, useRef, useState } from 'react';
import { getErrorMessage } from '../../../api/bot/botApi';
import { INDEX_DOC_TYPE, maintenanceFileApi, maintenanceIndexApi } from '../../../api/bot/admMaintenanceHistoryApi';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';
import IndexUploadModal from './IndexUploadModal';

/**
 * 📌 인덱스 뷰 — 선택한 트리 노드의 요약(챗봇 검색 대상) + 첨부파일(Python /files, doc_type=보전이력인덱스).
 * 설비 자체(노드 아님)를 고르면 안내 문구만 보인다.
 *
 * @param nodeId     선택 노드 id(없으면 설비 자체 선택)
 * @param selectSeq  트리에서 다시 고를 때마다 바뀌는 값 — 같은 노드를 다시 눌러도 원본처럼 다시 읽는다
 * @param pathLabel  "설비명 > 노드명"
 */
export default function IndexView({ nodeId, selectSeq, pathLabel }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [summary, setSummary] = useState('');
  const [files, setFiles] = useState([]);
  const [saving, setSaving] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const seqRef = useRef(0);

  const loadFiles = async (id = nodeId) => {
    if (!id) { setFiles([]); return; }
    const seq = seqRef.current;
    try {
      const list = await maintenanceFileApi.list(INDEX_DOC_TYPE, id);
      if (seq === seqRef.current) setFiles(list);
    } catch {
      if (seq === seqRef.current) setFiles([]);
    }
  };

  useEffect(() => {
    const seq = ++seqRef.current;
    setSummary('');
    setFiles([]);
    if (!nodeId) return;
    maintenanceIndexApi.detail(nodeId).then(
      (data) => {
        if (seq !== seqRef.current) return;
        if (!data) { setSummary(''); setFiles([]); return; }
        setSummary(data.summary || '');
        loadFiles(nodeId);
      },
      (e) => seq === seqRef.current && toast.error(getErrorMessage(e)),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodeId, selectSeq]);

  const saveSummary = async () => {
    if (!nodeId) { toast.info('트리에서 하위 항목을 먼저 선택해주세요.'); return; }
    setSaving(true);
    try {
      await maintenanceIndexApi.update({ id: nodeId, summary });
      toast.success('저장되었습니다.');
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const deleteFile = async (f) => {
    if (!(await confirm({ title: '파일 삭제', message: '이 파일을 삭제하시겠습니까?', confirmText: '삭제', danger: true }))) return;
    try {
      await maintenanceFileApi.remove(f.id);
      loadFiles();
    } catch {
      toast.error('파일 삭제 실패');
    }
  };

  if (!nodeId) {
    return (
      <div className="mh-index-empty">
        설비 자체에는 인덱스가 없어요. 왼쪽 트리에서 하위 항목을 선택하거나 + 버튼으로 추가해주세요.
      </div>
    );
  }

  return (
    <div className="mh-index-content">
      <div className="mh-summary-box">
        <div className="mh-summary-head">
          <strong>{pathLabel}</strong>
          <button type="button" className="ui-btn ui-btn-sm" onClick={saveSummary} disabled={saving}>
            {saving ? '저장 중…' : '요약 저장'}
          </button>
        </div>
        <textarea
          value={summary}
          onChange={(e) => setSummary(e.target.value)}
          placeholder="이 항목과 관련된 보전이력을 간단히 요약해주세요 (이 텍스트가 챗봇 검색 대상이 됩니다)"
        />
      </div>
      <div className="mh-file-box">
        <div className="mh-file-box-head">
          <span>첨부파일</span>
          <button type="button" className="ui-btn ui-btn-sm" onClick={() => setUploadOpen(true)}>+ 파일 추가</button>
        </div>
        {files.length === 0 ? (
          <div className="mh-file-none">첨부된 파일이 없습니다.</div>
        ) : files.map((f) => (
          <div key={f.id} className="mh-file-row">
            <span>{f.filename}</span>
            <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red" onClick={() => deleteFile(f)}>삭제</button>
          </div>
        ))}
      </div>

      <IndexUploadModal
        open={uploadOpen}
        nodeId={nodeId}
        pathLabel={pathLabel}
        onClose={() => setUploadOpen(false)}
        onDone={() => { setUploadOpen(false); loadFiles(); }}
      />
    </div>
  );
}
