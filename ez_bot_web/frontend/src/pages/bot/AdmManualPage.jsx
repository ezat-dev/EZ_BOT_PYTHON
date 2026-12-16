import { useEffect, useMemo, useRef, useState } from 'react';
import mstCommCodeApi from '../../api/bot/mstCommCodeApi';
import admManualApi from '../../api/bot/admManualApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { useFacilities } from '../../components/bot/FacilitySelect';
import UploadModal from '../../components/bot/admManual/UploadModal';
import CategoryManageModal from '../../components/bot/admManual/CategoryManageModal';
import FileViewModal from '../../components/bot/admManual/FileViewModal';
import RenameModal from '../../components/bot/admManual/RenameModal';
import useStableCallback from '../../hooks/useStableCallback';
import './AdmManualPage.css';

/**
 * 매뉴얼 관리 — ez_bot adm_manual.jsp를 옮긴 것.
 *
 * 좌측 트리: 1단계 = 공통코드 DOC_TYPE(문서유형), "부품매뉴얼" 아래 2단계 = 공통코드 PROD_MANUAL_CAT(분류).
 * 우측: 선택한 노드의 파일 목록(Python GET /files?doc_type=&category=).
 * 업로드/분류 지정/삭제/보기는 Python API(/files/*)를 바로 부르고, 트리 코드 관리는 공통코드 codes/* API를 쓴다.
 */

const PARTS_MANUAL = '부품매뉴얼';

function badge(cls, text, title) {
  const s = document.createElement('span');
  s.className = `mn-badge ${cls}`;
  s.textContent = text;
  if (title) s.title = title;
  return s;
}

function dash() {
  const s = document.createElement('span');
  s.className = 'mn-dash';
  s.textContent = '-';
  return s;
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes}B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`;
}

export default function AdmManualPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const facilities = useFacilities();

  // ── 트리 데이터(공통코드) ──
  const [docTypes, setDocTypes] = useState(null);     // null = 아직 안 옴
  const [categories, setCategories] = useState(null); // PROD_MANUAL_CAT
  const [expanded, setExpanded] = useState({});       // { '부품매뉴얼': true/false }
  // 선택된 노드: { docType, docTypeName, category, categoryName } — category가 null이면 문서유형 전체
  const [sel, setSel] = useState(null);

  // ── 파일 목록 ──
  const [files, setFiles] = useState([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const filesSeq = useRef(0);

  // ── 모달 ──
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadDefaultCategory, setUploadDefaultCategory] = useState('');
  const [catTarget, setCatTarget] = useState(null); // { groupCode, title }
  const [viewFile, setViewFile] = useState(null);
  const [renameFile, setRenameFile] = useState(null);

  // 표 셀 편집기(분류 목록)는 표를 다시 만들지 않고 최신 값을 봐야 해서 ref로 들고 있는다
  const categoriesRef = useRef([]);
  categoriesRef.current = categories ?? [];

  // ===== 공통코드 로드 =====

  const loadDocTypes = useStableCallback(async () => {
    try {
      const data = await mstCommCodeApi.codeList({ groupCode: 'DOC_TYPE' });
      setDocTypes((data ?? []).filter((d) => d.useYn === 'Y'));
    } catch (e) {
      toast.error(`문서유형 조회 실패: ${getErrorMessage(e)}`);
    }
  });

  const loadCategories = useStableCallback(async () => {
    try {
      const data = await mstCommCodeApi.codeList({ groupCode: 'PROD_MANUAL_CAT' });
      setCategories((data ?? []).filter((d) => d.useYn === 'Y'));
    } catch {
      // 원본도 분류 조회 실패는 조용히 넘긴다
    }
  });

  useEffect(() => {
    loadDocTypes();
    loadCategories();
  }, [loadDocTypes, loadCategories]);

  const treeReady = docTypes !== null && categories !== null;

  // 둘 다 도착하면, 아직 아무것도 안 골랐을 때 첫 문서유형을 자동 선택(원본 renderTree)
  useEffect(() => {
    if (!treeReady || sel || docTypes.length === 0) return;
    setSel({ docType: docTypes[0].codeValue, docTypeName: docTypes[0].codeName, category: null, categoryName: '' });
  }, [treeReady, docTypes, sel]);

  // 부품매뉴얼(하위 분류가 있을 때)은 처음엔 펼쳐진 상태가 기본값
  useEffect(() => {
    if (!treeReady || !categories.length) return;
    setExpanded((prev) => {
      const next = { ...prev };
      let changed = false;
      docTypes.forEach((d) => {
        if (d.codeValue === PARTS_MANUAL && !(d.codeValue in next)) { next[d.codeValue] = true; changed = true; }
      });
      return changed ? next : prev;
    });
  }, [treeReady, docTypes, categories]);

  // ===== 파일 목록 =====

  const loadFiles = useStableCallback(async () => {
    if (!sel?.docType) return;
    const params = { doc_type: sel.docType };
    if (sel.category) params.category = sel.category;
    const seq = ++filesSeq.current;
    setFilesLoading(true);
    try {
      const data = await admManualApi.listFiles(params);
      if (seq === filesSeq.current) setFiles(Array.isArray(data) ? data : []);
    } catch {
      if (seq === filesSeq.current) toast.error('문서 목록 조회 실패 (파이썬 API 확인 필요)');
    } finally {
      if (seq === filesSeq.current) setFilesLoading(false);
    }
  });

  useEffect(() => {
    loadFiles();
  }, [sel, loadFiles]); // 같은 노드를 다시 눌러도 원본처럼 다시 조회한다(sel이 새 객체)

  // ===== 트리 선택 =====

  const selectDocType = (d, hasChildren) => {
    setSel({ docType: d.codeValue, docTypeName: d.codeName, category: null, categoryName: '' });
    if (hasChildren) setExpanded((p) => ({ ...p, [d.codeValue]: !p[d.codeValue] }));
  };

  const selectCategory = (d, c) => {
    setSel({ docType: d.codeValue, docTypeName: d.codeName, category: c.codeValue, categoryName: c.codeName });
    setUploadDefaultCategory(c.codeValue); // 업로드 모달 열 때 이 분류가 기본 선택되게
  };

  const isPartsManual = sel?.docType === PARTS_MANUAL;
  const pathLabel = sel ? (sel.category ? `${sel.docTypeName} > ${sel.categoryName}` : sel.docTypeName) : '';

  // ===== 파일 행 동작 =====

  const deleteFile = useStableCallback(async (row) => {
    if (!(await confirm('이 문서를 삭제하시겠습니까? (챗봇 지식에서도 함께 제거됩니다)'))) return;
    try {
      await admManualApi.remove(row.id);
      toast.success('삭제되었습니다.');
      loadFiles();
    } catch {
      toast.error('삭제 실패');
    }
  });

  const assignCategory = useStableCallback(async (row, newCategory) => {
    if (!newCategory) return;
    try {
      await admManualApi.updateCategory(row.id, newCategory);
      toast.success('분류가 지정되었습니다.');
      loadFiles();
      loadCategories();
    } catch {
      toast.error('분류 지정 실패');
      loadFiles(); // 화면에 잘못 반영된 값 되돌리기
    }
  });

  // PDF는 모달 iframe, 엑셀은 모달 표, 그 외(docx 등)는 iframe에서 깨지거나 다운로드만 돼서 새 창
  const openFileView = useStableCallback((row) => {
    const ext = (String(row.filename ?? '').split('.').pop() || '').toLowerCase();
    if (ext === 'pdf' || ext === 'xlsx' || ext === 'xls') {
      setViewFile(row);
    } else {
      window.open(admManualApi.viewUrl(row.id), '_blank');
    }
  });

  const columns = useMemo(() => {
    const facName = (fc) => facilities.find((f) => f.fac_code === fc)?.fac_name ?? fc;
    return [
      {
        title: '파일명', field: 'filename', widthGrow: 2, minWidth: 200,
        formatter: (cell) => {
          const s = document.createElement('span');
          s.className = 'mn-filename';
          s.title = '더블클릭하면 파일을 볼 수 있어요';
          s.textContent = cell.getValue() ?? '';
          return s;
        },
      },
      {
        title: '대상범위', field: 'scope_type', width: 110, hozAlign: 'center',
        formatter: (cell) => {
          const row = cell.getRow().getData();
          if (row.scope_type === 'COMMON') return badge('mn-badge-common', '공통');
          const codes = row.fac_codes || [];
          return badge('mn-badge-fac', `설비 ${codes.length}곳`, codes.map(facName).join(', '));
        },
      },
      {
        title: '분류', field: 'category', width: 120,
        formatter: (cell) => {
          const val = cell.getValue();
          if (val) return String(val);
          // 부품매뉴얼인데 분류가 없으면 "미분류" + 수정 가능 표시
          if (cell.getRow().getData().doc_type === PARTS_MANUAL) {
            return badge('mn-badge-uncat', '미분류 (지정)', '클릭해서 분류를 지정하세요');
          }
          return dash();
        },
        // 부품매뉴얼 + 아직 분류가 없는 행만 수정 가능
        editable: (cell) => {
          const row = cell.getRow().getData();
          return row.doc_type === PARTS_MANUAL && !row.category;
        },
        editor: 'list',
        // "미분류" 자체는 실제 분류값이 아니므로 선택지에서 제외
        editorParams: () => ({
          values: categoriesRef.current.map((c) => c.codeValue).filter((v) => v !== '미분류'),
        }),
        cellEdited: (cell) => assignCategory(cell.getRow().getData(), cell.getValue()),
      },
      { title: '제품명/설명', field: 'product_name', widthGrow: 1 },
      {
        title: '상태', field: 'status', width: 120, hozAlign: 'center',
        formatter: (cell) => {
          const row = cell.getRow().getData();
          const wrap = document.createElement('span');
          wrap.appendChild(row.status === 'completed'
            ? badge('mn-badge-ok', '완료')
            : badge('mn-badge-processing', '처리중'));
          if (row.ocr_used) {
            wrap.appendChild(badge('mn-badge-ocr', 'OCR', '텍스트 추출이 안 돼 OCR로 처리됨 - 정확도 낮을 수 있음'));
          }
          return wrap;
        },
      },
      {
        title: '용량', field: 'file_size', width: 90, hozAlign: 'center',
        formatter: (cell) => {
          const bytes = cell.getValue();
          return bytes == null ? dash() : formatSize(bytes);
        },
      },
      {
        title: '등록일', field: 'created_at', width: 140, hozAlign: 'center',
        formatter: (cell) => {
          const v = cell.getValue();
          return v ? formatDateTime(v).slice(0, 16) : '';
        },
      },
      {
        title: '관리', width: 140, hozAlign: 'center', headerSort: false,
        formatter: gridFormatters.actions(() => [
          { label: '이름변경', onClick: (row) => setRenameFile(row) },
          { label: '삭제', variant: 'red', onClick: deleteFile },
        ]),
      },
    ];
  }, [facilities, assignCategory, deleteFile]);

  // ===== 업로드 / 분류 모달 =====

  const openUploadModal = () => {
    if (!sel?.docType) { toast.info('왼쪽 트리에서 문서유형을 먼저 선택해주세요.'); return; }
    setUploadOpen(true);
  };

  const onCategorySaved = (groupCode) => {
    // 업로드 폼 드롭다운은 PROD_MANUAL_CAT(부품매뉴얼)일 때만 연결돼 있어서 그때만 갱신
    if (groupCode === 'PROD_MANUAL_CAT') loadCategories();
    if (groupCode === 'DOC_TYPE') loadDocTypes();
  };

  // ===== 트리 그리기 =====

  const renderTree = () => {
    if (!treeReady) return <span className="mn-tree-hint">로딩 중...</span>;
    if (!docTypes.length) {
      return (
        <span className="mn-tree-hint">
          등록된 문서유형이 없습니다. 공통코드 관리에서 DOC_TYPE 그룹을 확인해주세요.
        </span>
      );
    }
    return docTypes.map((d) => {
      const isParts = d.codeValue === PARTS_MANUAL;
      const hasChildren = isParts && categories.length > 0;
      const open = Boolean(expanded[d.codeValue]);
      const nodeSelected = sel && sel.docType === d.codeValue && !sel.category;
      return (
        <div key={d.id ?? d.codeValue}>
          <div
            className={`mn-tree-node${nodeSelected ? ' selected' : ''}`}
            onClick={() => selectDocType(d, hasChildren)}
          >
            <span className={`mn-caret${hasChildren ? '' : ' empty'}`}>{hasChildren ? (open ? '-' : '+') : ''}</span>
            <span className="mn-tree-name">{d.codeValue}</span>
            {hasChildren && <span className="mn-tree-count" title="하위 분류 수">{categories.length}</span>}
          </div>
          {isParts && open && categories.map((c) => {
            const childSelected = sel && sel.docType === d.codeValue && sel.category === c.codeValue;
            return (
              <div
                key={c.id ?? c.codeValue}
                className={`mn-tree-node child${childSelected ? ' selected' : ''}`}
                onClick={() => selectCategory(d, c)}
              >
                <span className="mn-caret empty" />
                <span className="mn-tree-name">{c.codeValue}</span>
              </div>
            );
          })}
        </div>
      );
    });
  };

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            부품매뉴얼/사용자매뉴얼/품질보고서 등 문서를 업로드하고 관리합니다. 왼쪽 트리(문서유형/분류)는{' '}
            <b>공통코드 관리 &gt; DOC_TYPE / PROD_MANUAL_CAT</b> 그룹에서 추가·이름변경할 수 있습니다.
          </>
        )}
        // ✅ 두 분류코드 버튼은 항상 같이 보이고, 각 버튼 옆에 목적과 챗봇 반영을 적는다 (2026-10-24)
        //    예전에는 선택한 문서유형에 따라 둘 중 하나만 보였고 설명이 없었다.
        actions={(
          <div style={st.catActions}>
            <div style={st.catAction}>
              <button
                type="button"
                className="ui-btn ui-btn-sm"
                onClick={() => setCatTarget({ groupCode: 'DOC_TYPE', title: '매뉴얼관리 문서유형' })}
              >
                매뉴얼관리 분류코드
              </button>
              <span style={st.catHint}>문서 종류(부품매뉴얼·사용자매뉴얼·품질보고서 …) — 추가하면 챗봇 질문영역에 칩이 생깁니다</span>
            </div>
            <div style={st.catAction}>
              <button
                type="button"
                className="ui-btn ui-btn-sm"
                onClick={() => setCatTarget({ groupCode: 'PROD_MANUAL_CAT', title: `${PARTS_MANUAL} 분류 관리` })}
              >
                {PARTS_MANUAL} 분류코드
              </button>
              <span style={st.catHint}>{PARTS_MANUAL} 안의 분류(차단기·케이블 …) — 추가하면 챗봇 {PARTS_MANUAL} 모드의 분류 칩에 나옵니다</span>
            </div>
          </div>
        )}
      />

      <div className="mn-layout">
        {/* 좌측: 트리 + 업로드 버튼 */}
        <div className="mn-tree-panel">
          <div className="mn-tree-head">
            <button type="button" className="ui-btn ui-btn-primary" onClick={openUploadModal}>문서 업로드</button>
          </div>
          <div className="mn-tree-scroll">{renderTree()}</div>
          <div className="mn-tree-foot">대상범위(참고용) — 파일목록 필터엔 미적용</div>
        </div>

        {/* 우측: 선택 노드의 파일목록 */}
        <div className="mn-content">
          <div className="mn-content-head">
            <h2><span className="mn-path">{sel ? pathLabel : '문서유형을 선택해주세요'}</span></h2>
          </div>
          <div className="ui-panel is-fill">
            <div className="ui-panel-body">
              <DataGrid
                columns={columns}
                data={files}
                loading={filesLoading}
                placeholder="업로드된 문서가 없습니다."
                onRowDblClick={openFileView}
              />
            </div>
          </div>
        </div>
      </div>

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        docType={sel?.docType}
        pathLabel={pathLabel}
        isPartsManual={isPartsManual}
        categories={categories ?? []}
        defaultCategory={uploadDefaultCategory}
        onUploaded={loadFiles}
      />

      <CategoryManageModal target={catTarget} onClose={() => setCatTarget(null)} onSaved={onCategorySaved} />

      <FileViewModal file={viewFile} onClose={() => setViewFile(null)} />

      <RenameModal file={renameFile} onClose={() => setRenameFile(null)} onRenamed={loadFiles} />
    </Page>
  );
}

const st = {
  catActions: { display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-end' },
  catAction: { display: 'flex', alignItems: 'center', gap: 8 },
  catHint: { fontSize: 12, color: '#64748b' },
};
