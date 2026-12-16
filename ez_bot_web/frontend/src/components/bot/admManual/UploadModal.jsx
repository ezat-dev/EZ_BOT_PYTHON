import { useEffect, useRef, useState } from 'react';
import Modal from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useFacilities } from '../FacilitySelect';
import admManualApi from '../../../api/bot/admManualApi';

/**
 * 문서 업로드 모달.
 *
 * 이 컴포넌트는 화면에 계속 붙어 있고(Modal만 열고 닫는다) 입력값을 직접 들고 있다 —
 * 원본처럼 모달을 닫았다 열어도 대상범위·설비·분류·설명·고른 파일이 남아 있고,
 * 업로드가 끝났을 때만 파일 목록과 설명을 비운다.
 *
 * 파일은 여러 번 끌어다 놓거나 골라도 누적되고(이름+크기가 같으면 중복 제외), 칩의 ×로 하나씩 뺄 수 있다.
 * 올릴 때는 하나씩 순서대로 /files/upload로 보내고, 하나가 실패해도 나머지는 계속한다.
 *
 * @param docType         지금 선택된 문서유형(code_value) — 업로드 doc_type
 * @param pathLabel       제목 옆 "— 부품매뉴얼 > 센서" 표시
 * @param isPartsManual   부품매뉴얼이면 분류 선택이 보이고 필수
 * @param categories      PROD_MANUAL_CAT 코드 목록(useYn='Y')
 * @param defaultCategory 트리에서 분류 노드를 고르면 그 분류가 기본 선택된다
 * @param onUploaded      다 올린 뒤 파일 목록을 다시 받게 한다
 */
export default function UploadModal({
  open, onClose, docType, pathLabel, isPartsManual, categories, defaultCategory, onUploaded,
}) {
  const toast = useToast();
  const facilities = useFacilities();
  const fileInputRef = useRef(null);

  const [scopeType, setScopeType] = useState('COMMON');
  const [facCodes, setFacCodes] = useState([]);
  const [category, setCategory] = useState('');
  const [productName, setProductName] = useState('');
  const [pendingFiles, setPendingFiles] = useState([]);
  const [dragOver, setDragOver] = useState(false);
  const [progress, setProgress] = useState(null); // null | { label, done, total }

  // 트리에서 분류 노드를 고르면 업로드 모달의 분류도 그걸로 맞춘다(원본 selectCategory)
  useEffect(() => {
    if (defaultCategory) setCategory(defaultCategory);
  }, [defaultCategory]);

  const uploading = progress !== null;

  // ── 파일 누적 ──
  const addFiles = (fileList) => {
    const incoming = Array.from(fileList ?? []);
    if (!incoming.length) return;
    setPendingFiles((prev) => {
      const next = [...prev];
      incoming.forEach((f) => {
        if (!next.some((pf) => pf.name === f.name && pf.size === f.size)) next.push(f);
      });
      return next;
    });
  };

  const removeFile = (idx) => setPendingFiles((prev) => prev.filter((_, i) => i !== idx));

  const onDrag = (e, over) => {
    e.preventDefault();
    e.stopPropagation();
    setDragOver(over);
  };

  const toggleFac = (code, checked) => {
    setFacCodes((prev) => (checked ? [...prev, code] : prev.filter((c) => c !== code)));
  };

  // ── 업로드 ──
  const upload = async () => {
    if (!docType) { toast.error('문서유형(탭)을 먼저 선택해주세요.'); return; }
    if (!pendingFiles.length) { toast.error('파일을 선택해주세요.'); return; }
    // 부품매뉴얼은 분류 없이 못 올리게 막음 (이후로 "미분류" 파일이 새로 생기지 않도록)
    if (isPartsManual && !category) { toast.error('부품매뉴얼은 분류를 반드시 선택해야 합니다.'); return; }

    // 설비 목록에 실제로 있는 체크만 보낸다
    const selectedFacs = scopeType === 'FACILITY'
      ? facilities.map((f) => f.fac_code).filter((c) => facCodes.includes(c))
      : [];
    if (scopeType === 'FACILITY' && !selectedFacs.length) { toast.error('특정 설비를 선택해주세요.'); return; }

    const files = pendingFiles.slice(); // 업로드 도중에 목록이 바뀌어도 영향 없게 복사본
    const cat = isPartsManual ? category : null;
    const name = productName;

    let successCount = 0;
    const failList = [];

    for (let i = 0; i < files.length; i += 1) {
      const file = files[i];
      setProgress({ label: `업로드 중... ${file.name}`, done: i, total: files.length });

      const fd = new FormData();
      fd.append('file', file);
      fd.append('doc_type', docType);
      fd.append('scope_type', scopeType);
      if (cat) fd.append('category', cat);
      if (name) fd.append('product_name', name);
      if (selectedFacs.length) fd.append('fac_codes', JSON.stringify(selectedFacs));

      try {
        // eslint-disable-next-line no-await-in-loop
        await admManualApi.upload(fd);
        successCount += 1;
      } catch {
        failList.push(file.name); // 하나 실패해도 나머지는 계속 진행
      }
    }

    setProgress(null);
    if (failList.length === 0) {
      toast.success(`${files.length}개 파일 업로드 완료`);
    } else {
      toast.error(`${successCount}개 성공, ${failList.length}개 실패 (${failList.join(', ')})`);
    }
    setPendingFiles([]);
    setProductName('');
    onUploaded?.();
    onClose();
  };

  const percent = progress ? Math.round((progress.done / progress.total) * 100) : 0;

  return (
    <Modal
      open={open}
      width={640}
      busy={uploading}
      onClose={onClose}
      title={`문서 업로드${pathLabel ? ` — ${pathLabel}` : ''}`}
      footer={(
        <button type="button" className="ui-btn ui-btn-primary" onClick={upload} disabled={uploading}>
          업로드 및 학습 시작
        </button>
      )}
    >
      <div className="ui-form-row">
        <label>대상범위<span className="ui-required"> *</span></label>
        <div className="mn-radio-group">
          <label>
            <input
              type="radio"
              name="mnScopeType"
              value="COMMON"
              checked={scopeType === 'COMMON'}
              onChange={() => setScopeType('COMMON')}
            />
            공통 (전체 설비)
          </label>
          <label>
            <input
              type="radio"
              name="mnScopeType"
              value="FACILITY"
              checked={scopeType === 'FACILITY'}
              onChange={() => setScopeType('FACILITY')}
            />
            특정 설비 선택
          </label>
        </div>
        {scopeType === 'FACILITY' && (
          <div className="mn-fac-list">
            {facilities.length === 0 && <span className="mn-muted">설비 목록이 없습니다.</span>}
            {facilities.map((f) => (
              <label key={f.fac_code}>
                <input
                  type="checkbox"
                  checked={facCodes.includes(f.fac_code)}
                  onChange={(e) => toggleFac(f.fac_code, e.target.checked)}
                />
                {f.fac_name} ({f.fac_code})
              </label>
            ))}
          </div>
        )}
      </div>

      <div className="ui-form-grid" style={{ gridTemplateColumns: 'repeat(2, 1fr)' }}>
        {isPartsManual && (
          <div className="ui-form-row">
            <label>분류 (부품매뉴얼 전용)</label>
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">-- 선택 --</option>
              {categories.map((c) => (
                <option key={c.id ?? c.codeValue} value={c.codeValue}>{c.codeName}</option>
              ))}
            </select>
          </div>
        )}
        <div className="ui-form-row">
          <label>
            제품명 / 문서 설명 <span className="mn-muted">(여러 파일 선택 시 전부 동일하게 적용됨)</span>
          </label>
          <input
            type="text"
            value={productName}
            placeholder="예: NA-T20RF, 또는 자유롭게"
            onChange={(e) => setProductName(e.target.value)}
          />
        </div>
      </div>

      <div className="ui-form-row">
        <label>파일 선택 (PDF, XLSX) — 여러 개 한 번에 선택 가능</label>
        <div className="mn-drop-row">
          <div
            className={`mn-drop-zone${dragOver ? ' drag-over' : ''}`}
            style={{ flex: 0.7 }}
            onClick={() => fileInputRef.current?.click()}
            onDragEnter={(e) => onDrag(e, true)}
            onDragOver={(e) => onDrag(e, true)}
            onDragLeave={(e) => onDrag(e, false)}
            onDrop={(e) => { onDrag(e, false); addFiles(e.dataTransfer.files); }}
          >
            <div>
              {pendingFiles.length
                ? `${pendingFiles.length}개 파일 선택됨`
                : '파일을 여기로 끌어다 놓거나, 클릭해서 선택하세요'}
            </div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.xlsx,.xls,.docx"
              multiple
              style={{ display: 'none' }}
              onChange={(e) => {
                addFiles(e.target.files);
                e.target.value = ''; // 같은 파일을 다시 골라도 change가 또 나도록
              }}
            />
          </div>
          <div className="mn-drop-zone mn-preview-zone" style={{ flex: 1.3 }}>
            {!pendingFiles.length && <div className="mn-preview-empty">선택된 파일이 여기 표시됩니다</div>}
            <div className="mn-preview-list">
              {pendingFiles.map((f, idx) => (
                <div key={`${f.name}-${f.size}`} className="mn-file-chip">
                  <span title={f.name}>{f.name}</span>
                  <button
                    type="button"
                    className="mn-file-chip-remove"
                    disabled={uploading}
                    onClick={(e) => { e.stopPropagation(); removeFile(idx); }}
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
