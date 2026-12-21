import { useEffect, useMemo, useRef, useState } from 'react';
import { IconRefresh, IconUpload } from '@tabler/icons-react';
import admManualApi from '../../api/bot/admManualApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { rememberSelectedPlc, usePlcList } from '../../components/bot/plc/PlcSelect';
import FileViewModal from '../../components/bot/admManual/FileViewModal';
import IoDocUploadModal, { IO_DOC_TYPE as DOC_TYPE } from '../../components/bot/plc/IoDocUploadModal';
import useStableCallback from '../../hooks/useStableCallback';
import './AdmManualPage.css';

/**
 * PLC관리 > I/O도면 관리 (2026-11-09).
 *
 * I/O도면은 PLC에 묶는다 — Python /files 에 doc_type='I/O도면', ref_id=PLC id 로 올린다.
 * 대상 설비는 그 PLC에 연결된 설비(기준관리 > 설비별 PLC관리)를 그대로 쓰고, 연결이 바뀌면 관리 백엔드가 다시 맞춘다.
 * 그래서 챗봇은 예전처럼 "지금 설비에서 보이는 I/O도면"을 찾는다.
 * 업로드하면 Python이 바로 학습(챗봇 지식 등록)까지 하므로 시간이 걸릴 수 있다.
 * PLC 고르기는 '전체'(기본) + 사용 중인 PLC만. '전체'면 사용 중인 PLC들에 올린 도면을 모두 보여 준다.
 */

const ALL = 'ALL';

function formatSize(bytes) {
  if (bytes == null) return '-';
  if (bytes < 1024) return `${bytes}B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`;
}

function badge(cls, text, title) {
  const s = document.createElement('span');
  s.className = `mn-badge ${cls}`;
  s.textContent = text;
  if (title) s.title = title;
  return s;
}

export default function PlcIoDocPage() {
  const toast = useToast();
  const confirm = useConfirm();

  const [plcId, setPlcId] = useState(ALL);      // ALL | PLC id
  const [plcReload, setPlcReload] = useState(0);
  const { list: plcs, loaded: plcsLoaded } = usePlcList(plcReload);
  const isAll = plcId === ALL;
  const plc = isAll ? null : (plcs.find((p) => p.id === plcId) ?? null);
  const plcById = useMemo(() => new Map(plcs.map((p) => [String(p.id), p])), [plcs]);

  // 고른 PLC가 사용 안 함으로 바뀌었으면 '전체'로 돌린다
  useEffect(() => {
    if (plcsLoaded && !isAll && !plcs.some((p) => p.id === plcId)) setPlcId(ALL);
  }, [plcsLoaded, plcs, plcId, isAll]);
  const facCodes = plc?.fac_codes ?? [];

  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(false);
  const seq = useRef(0);
  const [viewFile, setViewFile] = useState(null);
  const [uploadOpen, setUploadOpen] = useState(false);

  const loadFiles = useStableCallback(async () => {
    if (!plcsLoaded) return;
    const s = ++seq.current;
    setLoading(true);
    try {
      const data = await admManualApi.listFiles(isAll ? { doc_type: DOC_TYPE } : { doc_type: DOC_TYPE, ref_id: String(plcId) });
      const rows = Array.isArray(data) ? data : [];
      // 전체 — 사용 중인 PLC에 묶인 도면만
      if (s === seq.current) setFiles(isAll ? rows.filter((f) => plcById.has(String(f.ref_id))) : rows);
    } catch {
      if (s === seq.current) toast.error('I/O도면 목록 조회 실패 (파이썬 API 확인 필요)');
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });

  useEffect(() => { loadFiles(); }, [plcId, plcsLoaded, plcById, loadFiles]);

  const openView = useStableCallback((row) => {
    const ext = (String(row.filename ?? '').split('.').pop() || '').toLowerCase();
    if (ext === 'pdf' || ext === 'xlsx' || ext === 'xls') setViewFile(row);
    else window.open(admManualApi.viewUrl(row.id), '_blank');
  });

  const deleteFile = useStableCallback(async (row) => {
    if (!(await confirm(`'${row.filename}'을(를) 삭제하시겠습니까? (챗봇 지식에서도 함께 제거됩니다)`))) return;
    try {
      await admManualApi.remove(row.id);
      toast.success('삭제되었습니다.');
      loadFiles();
    } catch {
      toast.error('삭제 실패');
    }
  });

  const columns = useMemo(() => [
    ...(isAll ? [{
      title: 'PLC', field: 'ref_id', width: 180,
      formatter: (cell) => {
        const p = plcById.get(String(cell.getValue()));
        return p ? `${p.plc_name} (${p.plc_code})` : '-';
      },
    }] : []),
    {
      title: '파일명', field: 'filename', widthGrow: 2, minWidth: 220,
      formatter: (cell) => {
        const s = document.createElement('span');
        s.className = 'mn-filename';
        s.title = '더블클릭하면 파일을 볼 수 있어요';
        s.textContent = cell.getValue() ?? '';
        return s;
      },
    },
    { title: '설명', field: 'product_name', widthGrow: 1, formatter: (cell) => cell.getValue() || '-' },
    {
      title: '챗봇 대상 설비', field: 'fac_codes', width: 140, hozAlign: 'center',
      formatter: (cell) => {
        const codes = cell.getValue() || [];
        return codes.length
          ? badge('mn-badge-fac', `설비 ${codes.length}곳`, codes.join(', '))
          : badge('mn-badge-uncat', '없음', 'PLC에 연결된 설비가 없어 챗봇에서 보이지 않습니다');
      },
    },
    {
      title: '상태', field: 'status', width: 110, hozAlign: 'center',
      formatter: (cell) => {
        const row = cell.getRow().getData();
        const wrap = document.createElement('span');
        wrap.appendChild(row.status === 'completed' ? badge('mn-badge-ok', '완료') : badge('mn-badge-processing', '처리중'));
        if (row.ocr_used) wrap.appendChild(badge('mn-badge-ocr', 'OCR', '텍스트 추출이 안 돼 OCR로 처리됨 - 정확도 낮을 수 있음'));
        return wrap;
      },
    },
    { title: '용량', field: 'file_size', width: 90, hozAlign: 'center', formatter: (cell) => formatSize(cell.getValue()) },
    {
      title: '등록일', field: 'created_at', width: 140, hozAlign: 'center',
      formatter: (cell) => (cell.getValue() ? formatDateTime(cell.getValue()).slice(0, 16) : ''),
    },
    {
      title: '관리', width: 130, hozAlign: 'center', headerSort: false,
      formatter: gridFormatters.actions(() => [
        { label: '보기', variant: 'blue', onClick: openView },
        { label: '삭제', variant: 'red', onClick: deleteFile },
      ]),
    },
  ], [openView, deleteFile, isAll, plcById]);

  const openUpload = () => {
    if (!plc) { toast.info('업로드할 PLC를 먼저 골라주세요. (전체에서는 업로드할 수 없습니다)'); return; }
    if (!facCodes.length) {
      toast.error('이 PLC에 연결된 설비가 없습니다. 기준관리 > 설비별 PLC관리에서 먼저 설비를 연결해주세요.');
      return;
    }
    setUploadOpen(true);
  };

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            PLC별 I/O도면(입출력 할당표·결선도)을 업로드하고 열람합니다. 업로드한 도면은 그 PLC에 연결된 설비의 챗봇이
            {' '}&quot;3존 과온방지 입력 주소가 뭐야?&quot; 같은 질문에 답할 때 씁니다.
          </>
        )}
        actions={(
          <button type="button" className="ui-btn" onClick={() => { setPlcReload((n) => n + 1); loadFiles(); }}>
            <IconRefresh size={15} />새로고침
          </button>
        )}
      />

      <div className="ui-filter-bar" style={st.bar}>
        <label style={st.label}>PLC</label>
        <select
          value={isAll ? ALL : plcId}
          onChange={(e) => {
            const v = e.target.value === ALL ? ALL : Number(e.target.value);
            if (v !== ALL) rememberSelectedPlc(v);
            setPlcId(v);
          }}
          style={{ minWidth: 260 }}
        >
          <option value={ALL}>전체 (사용 중인 PLC {plcs.length}대)</option>
          {plcs.map((p) => (
            <option key={p.id} value={p.id}>{p.plc_name} ({p.plc_code})</option>
          ))}
        </select>
        <span style={st.facs}>
          {isAll ? '업로드하려면 PLC를 고르세요.' : (
            <>연결 설비: {plc ? (plc.fac_names || <b style={{ color: '#c2410c' }}>없음 — 기준관리 &gt; 설비별 PLC관리에서 연결하세요</b>) : '-'}</>
          )}
        </span>
        <button type="button" className="ui-btn ui-btn-primary" style={{ marginLeft: 'auto' }} onClick={openUpload}>
          <IconUpload size={15} />I/O도면 업로드
        </button>
      </div>

      <Panel title="I/O도면 목록" count={files.length}>
        <DataGrid
          columns={columns}
          data={files}
          loading={loading}
          placeholder={isAll ? '사용 중인 PLC에 업로드한 I/O도면이 없습니다.' : '이 PLC에 업로드한 I/O도면이 없습니다.'}
          onRowDblClick={openView}
        />
      </Panel>

      <IoDocUploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        plc={plc}
        onUploaded={loadFiles}
      />
      <FileViewModal file={viewFile} onClose={() => setViewFile(null)} />
    </Page>
  );
}

const st = {
  bar: { display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' },
  label: { fontSize: 13, fontWeight: 600 },
  facs: { fontSize: 13, color: '#475569' },
};
