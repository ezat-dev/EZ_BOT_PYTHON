import { useRef, useState } from 'react';
import Modal from '../../common/Modal';
import { useToast } from '../../common/Toast';
import admManualApi from '../../../api/bot/admManualApi';
import '../../../pages/bot/AdmManualPage.css';

export const IO_DOC_TYPE = 'I/O도면';

/**
 * I/O도면 업로드 모달 — PLC관리 > I/O도면 관리, 기준관리 > 설비별 PLC관리 가 같이 쓴다.
 *
 * Python /files/upload 에 doc_type='I/O도면', ref_id=PLC id, 대상 설비 = 그 PLC의 설비 연결로 올린다.
 * (대상 설비는 따로 고르지 않는다 — 연결이 바뀌면 관리 백엔드가 도면 대상 설비도 맞춘다)
 * 올리면 Python이 바로 학습(챗봇 지식 등록)까지 해서 시간이 걸릴 수 있다.
 *
 * @param plc { id, plc_code, plc_name, fac_codes: [...], fac_names } — plcApi.list 행
 */
export default function IoDocUploadModal({ open, onClose, plc, onUploaded }) {
  const toast = useToast();
  const inputRef = useRef(null);
  const [pending, setPending] = useState([]);
  const [desc, setDesc] = useState('');
  const [dragOver, setDragOver] = useState(false);
  const [progress, setProgress] = useState(null);
  const uploading = progress !== null;

  const addFiles = (list) => {
    const incoming = Array.from(list ?? []);
    setPending((prev) => {
      const next = [...prev];
      incoming.forEach((f) => { if (!next.some((p) => p.name === f.name && p.size === f.size)) next.push(f); });
      return next;
    });
  };
  const onDrag = (e, over) => { e.preventDefault(); e.stopPropagation(); setDragOver(over); };

  const upload = async () => {
    if (!plc) return;
    const facCodes = plc.fac_codes ?? [];
    if (!facCodes.length) {
      toast.error('이 PLC에 연결된 설비가 없습니다. 기준관리 > 설비별 PLC관리에서 먼저 설비를 연결해주세요.');
      return;
    }
    if (!pending.length) { toast.error('파일을 선택해주세요.'); return; }
    const list = pending.slice();
    const fails = [];
    for (let i = 0; i < list.length; i += 1) {
      setProgress({ label: `업로드·학습 중... ${list[i].name}`, done: i, total: list.length });
      const fd = new FormData();
      fd.append('file', list[i]);
      fd.append('doc_type', IO_DOC_TYPE);
      fd.append('scope_type', 'FACILITY');
      fd.append('ref_id', String(plc.id));
      fd.append('fac_codes', JSON.stringify(facCodes));
      fd.append('product_name', desc || `${plc.plc_name} (${plc.plc_code})`);
      try {
        // eslint-disable-next-line no-await-in-loop
        await admManualApi.upload(fd);
      } catch {
        fails.push(list[i].name);
      }
    }
    setProgress(null);
    if (fails.length) toast.error(`${list.length - fails.length}개 성공, ${fails.length}개 실패 (${fails.join(', ')})`);
    else toast.success(`${list.length}개 파일 업로드 완료`);
    setPending([]);
    setDesc('');
    onUploaded?.();
    onClose();
  };

  const percent = progress ? Math.round((progress.done / progress.total) * 100) : 0;

  return (
    <Modal
      open={open}
      width={600}
      busy={uploading}
      onClose={onClose}
      title={`I/O도면 업로드${plc ? ` — ${plc.plc_name}` : ''}`}
      footer={(
        <button type="button" className="ui-btn ui-btn-primary" onClick={upload} disabled={uploading}>
          업로드 및 학습 시작
        </button>
      )}
    >
      <div className="ui-form-row">
        <label>챗봇 대상 설비 (PLC 연결 그대로)</label>
        <div className="mn-muted">{plc?.fac_names || '없음 — 설비를 먼저 연결하세요'}</div>
      </div>
      <div className="ui-form-row">
        <label>설명 <span className="mn-muted">(비우면 PLC 이름)</span></label>
        <input type="text" value={desc} placeholder="예: 침탄로 6호 I/O 할당표 Rev.2" onChange={(e) => setDesc(e.target.value)} />
      </div>
      <div className="ui-form-row">
        <label>파일 선택 (PDF 권장, XLSX 가능) — 여러 개 가능</label>
        <div className="mn-drop-row">
          <div
            className={`mn-drop-zone${dragOver ? ' drag-over' : ''}`}
            style={{ flex: 0.7 }}
            onClick={() => inputRef.current?.click()}
            onDragEnter={(e) => onDrag(e, true)}
            onDragOver={(e) => onDrag(e, true)}
            onDragLeave={(e) => onDrag(e, false)}
            onDrop={(e) => { onDrag(e, false); addFiles(e.dataTransfer.files); }}
          >
            <div>{pending.length ? `${pending.length}개 파일 선택됨` : '끌어다 놓거나 클릭해서 선택'}</div>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.xlsx,.xls"
              multiple
              style={{ display: 'none' }}
              onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }}
            />
          </div>
          <div className="mn-drop-zone mn-preview-zone" style={{ flex: 1.3 }}>
            {!pending.length && <div className="mn-preview-empty">선택된 파일이 여기 표시됩니다</div>}
            <div className="mn-preview-list">
              {pending.map((f, idx) => (
                <div key={`${f.name}-${f.size}`} className="mn-file-chip">
                  <span title={f.name}>{f.name}</span>
                  <button
                    type="button"
                    className="mn-file-chip-remove"
                    disabled={uploading}
                    onClick={(e) => { e.stopPropagation(); setPending((p) => p.filter((_, i) => i !== idx)); }}
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
      {progress && (
        <div className="mn-progress">
          <div className="mn-progress-text">
            <span>{progress.label}</span>
            <span>{progress.done + 1}/{progress.total}</span>
          </div>
          <div className="mn-progress-track">
            <div className="mn-progress-bar" style={{ width: `${percent}%` }} />
          </div>
        </div>
      )}
    </Modal>
  );
}
