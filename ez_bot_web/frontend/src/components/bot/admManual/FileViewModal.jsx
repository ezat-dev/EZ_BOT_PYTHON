import { useEffect, useState } from 'react';
import Modal from '../../common/Modal';
import admManualApi from '../../../api/bot/admManualApi';
import loadSheetJs from './loadSheetJs';

/**
 * 파일 보기 모달(파일 행 더블클릭).
 *   - pdf        : 모달 안 iframe으로 미리보기
 *   - xlsx / xls : SheetJS로 읽어 서식 없이 값만 표로 보여 준다(시트가 여럿이면 위에 시트 탭)
 *   - 그 외       : 모달을 열지 않고 새 창으로 연다 — 부모(openFileView)가 처리한다
 *
 * @param file  열 파일 행(null이면 닫힘). { id, filename }
 */
export default function FileViewModal({ file, onClose }) {
  const ext = file ? (file.filename.split('.').pop() || '').toLowerCase() : '';
  const isExcel = ext === 'xlsx' || ext === 'xls';

  const [workbook, setWorkbook] = useState(null);
  const [sheet, setSheet] = useState(null);
  const [excelState, setExcelState] = useState('idle'); // idle | loading | error | ready

  useEffect(() => {
    setWorkbook(null);
    setSheet(null);
    if (!file || !isExcel) { setExcelState('idle'); return undefined; }

    let alive = true;
    setExcelState('loading');
    Promise.all([loadSheetJs(), admManualApi.fetchFileBuffer(file.id)])
      .then(([XLSX, buf]) => {
        if (!alive) return;
        const wb = XLSX.read(buf, { type: 'array' });
        setWorkbook(wb);
        setSheet(wb.SheetNames[0]);
        setExcelState('ready');
      })
      .catch(() => alive && setExcelState('error'));
    return () => { alive = false; };
  }, [file, isExcel]);

  if (!file) return null;

  // 서식(색상/병합 등)은 버리고 값만 — "표 형태로 데이터만"
  const sheetHtml = excelState === 'ready' && workbook && sheet && window.XLSX
    ? window.XLSX.utils.sheet_to_html(workbook.Sheets[sheet], { editable: false })
    : '';

  return (
    <Modal
      open
      width="min(80vw, 1000px)"
      title={isExcel ? `${file.filename} (서식 없이 데이터만 표시됩니다)` : `${file.filename}`}
      onClose={onClose}
    >
      <div className="mn-view-wrap">
        {isExcel && workbook && workbook.SheetNames.length > 1 && (
          <div className="mn-sheet-tabs">
            {workbook.SheetNames.map((name) => (
              <button
                key={name}
                type="button"
                className={`ui-btn ui-btn-sm${name === sheet ? ' ui-btn-primary' : ''}`}
                onClick={() => setSheet(name)}
              >
                {name}
              </button>
            ))}
          </div>
        )}
        <div className="mn-view-body">
          {!isExcel && (
            <iframe title={file.filename} className="mn-view-iframe" src={admManualApi.viewUrl(file.id)} />
          )}
          {isExcel && excelState === 'loading' && <div className="mn-view-msg">불러오는 중...</div>}
          {isExcel && excelState === 'error' && (
            <div className="mn-view-msg is-error">엑셀 파일을 읽는 데 실패했습니다.</div>
          )}
          {isExcel && excelState === 'ready' && (
            // eslint-disable-next-line react/no-danger
            <div className="mn-excel-area" dangerouslySetInnerHTML={{ __html: sheetHtml }} />
          )}
        </div>
      </div>
    </Modal>
  );
}
