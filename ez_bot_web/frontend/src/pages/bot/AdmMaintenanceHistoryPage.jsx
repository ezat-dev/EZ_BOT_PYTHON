import { useEffect, useMemo, useRef, useState } from 'react';
import { getErrorMessage } from '../../api/bot/botApi';
import mstFacilityApi from '../../api/bot/mstFacilityApi';
import mstCommCodeApi from '../../api/bot/mstCommCodeApi';
import {
  INDEX_DOC_TYPE, maintenanceFileApi, maintenanceHistoryApi, maintenanceIndexApi,
} from '../../api/bot/admMaintenanceHistoryApi';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useBotList from '../../hooks/useBotList';
import MaintTree, { collectNodeAndDescendants } from '../../components/bot/maintenanceHistory/MaintTree';
import IndexView from '../../components/bot/maintenanceHistory/IndexView';
import HistoryView from '../../components/bot/maintenanceHistory/HistoryView';
import HistoryModal, { fmtDate } from '../../components/bot/maintenanceHistory/HistoryModal';
import ExtraFacModal, { EXTRA_FAC_GROUP } from '../../components/bot/maintenanceHistory/ExtraFacModal';
import NamePromptModal from '../../components/bot/maintenanceHistory/NamePromptModal';
import './AdmMaintenanceHistoryPage.css';

/**
 * 보전이력관리 — ez_bot adm_maintenance_history.jsp를 옮긴 것.
 *
 * 왼쪽 트리: 설비(bot_mst_facility) + MES 외 설비(공통코드 MAINT_EXTRA_FAC) → 그 아래 인덱스 노드
 *   (bot_adm_maintenance_index, parent_id로 여러 단계). 노드 추가(➕)/이름변경(✏️)/삭제(－, 하위+첨부파일까지)/위아래 이동.
 * 오른쪽 토글:
 *   📌 인덱스   — 고른 노드의 요약(챗봇 검색 대상) + 첨부파일(Python /files, doc_type=보전이력인덱스)
 *   📋 이력등록 — 고른 설비의 보전이력 목록(bot_adm_maintenance_history) + 등록/수정/활성토글 + 첨부파일(doc_type=보전이력)
 */

const HISTORY_TYPE_GROUP = 'MAINT_HISTORY_TYPE';

function defaultFilters() {
  // 첫 조회기간 — 시작일 7일 전, 종료일 오늘(원본과 같다)
  const today = new Date();
  const weekAgo = new Date();
  weekAgo.setDate(weekAgo.getDate() - 7);
  return { historyType: '', dateFrom: fmtDate(weekAgo), dateTo: fmtDate(today), searchVal: '' };
}

export default function AdmMaintenanceHistoryPage() {
  const toast = useToast();
  const confirm = useConfirm();

  // ===== 트리 데이터 =====
  const [facilities, setFacilities] = useState([]);
  const [extraFacs, setExtraFacs] = useState([]);
  const [indexNodes, setIndexNodes] = useState([]);
  const [loadedFlags, setLoadedFlags] = useState({ fac: false, extra: false, index: false });
  const treeLoaded = loadedFlags.fac && loadedFlags.extra && loadedFlags.index;

  const [typeOptions, setTypeOptions] = useState([]);

  /** 선택: { facCode, facName, nodeId(null=설비 자체), seq } — 고를 때마다 새 객체라 같은 걸 다시 눌러도 다시 읽는다 */
  const [selection, setSelection] = useState(null);
  const seqRef = useRef(0);
  const [view, setView] = useState('index'); // 'index' | 'history'

  const [filters, setFilters] = useState(defaultFilters);
  const { rows, loading, load } = useBotList(() => maintenanceHistoryApi.list({
    facCode: selection?.facCode ?? '',
    ...filters,
  }));

  const [historyModal, setHistoryModal] = useState(null); // null | { mode: 'add' } | { mode: 'edit', row }
  const [extraFacOpen, setExtraFacOpen] = useState(false);
  const [prompt, setPrompt] = useState(null); // NamePromptModal용 { title, label, initial, onSubmit }

  const loadTreeData = () => {
    const mark = (k) => setLoadedFlags((f) => (f[k] ? f : { ...f, [k]: true }));
    mstFacilityApi.list({ useYn: 'Y' }).then(
      (data) => { setFacilities(data ?? []); mark('fac'); },
      (e) => toast.error(getErrorMessage(e)),
    );
    mstCommCodeApi.codeList({ groupCode: EXTRA_FAC_GROUP }).then(
      (data) => {
        // MES에 없는(집진기 등) 설비도 "설비처럼" 취급 — fac_code/fac_name 모양을 맞춘다
        setExtraFacs((data ?? []).map((c) => ({ fac_code: c.codeValue, fac_name: c.codeName || c.codeValue })));
        mark('extra');
      },
      (e) => toast.error(getErrorMessage(e)),
    );
    maintenanceIndexApi.list().then(
      (data) => { setIndexNodes(data ?? []); mark('index'); },
      (e) => toast.error(getErrorMessage(e)),
    );
  };

  useEffect(() => {
    loadTreeData();
    mstCommCodeApi.codeList({ groupCode: HISTORY_TYPE_GROUP }).then(
      (data) => setTypeOptions((data ?? []).map((r) => ({ value: r.codeValue, label: r.codeName || r.codeValue }))),
      (e) => toast.error(getErrorMessage(e)),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const facOptions = useMemo(() => facilities.concat(extraFacs), [facilities, extraFacs]);

  const selectFacility = (facCode, facName) => {
    seqRef.current += 1;
    setSelection({ facCode, facName, nodeId: null, seq: seqRef.current });
  };

  const selectIndexNode = (facCode, facName, nodeId) => {
    seqRef.current += 1;
    setSelection({ facCode, facName, nodeId, seq: seqRef.current });
  };

  // 처음 다 받으면 첫 설비를 고른다
  useEffect(() => {
    if (treeLoaded && !selection && facOptions.length) {
      selectFacility(facOptions[0].fac_code, facOptions[0].fac_name);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [treeLoaded, facOptions]);

  // 설비/노드를 고를 때마다 이력 목록을 다시 읽는다(원본 selectFacility/selectIndexNode → loadList)
  useEffect(() => {
    if (selection) load();
  }, [selection, load]);

  const currentNode = selection?.nodeId ? indexNodes.find((n) => n.id === selection.nodeId) : null;
  const pathLabel = !selection
    ? '노드를 선택해주세요'
    : selection.nodeId
      ? `${selection.facName} > ${currentNode?.name ?? ''}`
      : `${selection.facName} (설비 전체)`;

  // ===== 트리 노드 조작 =====

  const addChildNode = (fac, parentId) => {
    setPrompt({
      title: '하위 항목 추가',
      label: '추가할 항목 이름은?',
      initial: '',
      onSubmit: async (name) => {
        try {
          await maintenanceIndexApi.insert({ fac_code: fac.fac_code, parent_id: parentId, name, summary: '' });
          setPrompt(null);
          loadTreeData();
        } catch (e) {
          toast.error(getErrorMessage(e));
        }
      },
    });
  };

  const renameIndexNode = (node) => {
    setPrompt({
      title: '이름변경',
      label: '새 이름은?',
      initial: node.name,
      onSubmit: async (name) => {
        if (name === node.name) { setPrompt(null); return; }
        try {
          await maintenanceIndexApi.rename(node.id, name);
          setPrompt(null);
          loadTreeData();
        } catch (e) {
          toast.error(getErrorMessage(e));
        }
      },
    });
  };

  /** 이 노드의 인덱스 첨부파일을 모두 지운다(실패는 무시하고 다음으로 — 원본과 같다) */
  const deleteIndexFiles = async (nodeId) => {
    let files = [];
    try {
      files = await maintenanceFileApi.list(INDEX_DOC_TYPE, nodeId);
    } catch {
      return;
    }
    for (const f of files) {
      try {
        // eslint-disable-next-line no-await-in-loop
        await maintenanceFileApi.remove(f.id);
      } catch { /* 다음 파일로 */ }
    }
  };

  const deleteIndexNode = async (treeNode) => {
    const targets = collectNodeAndDescendants(treeNode);
    const { name } = treeNode.data;
    const message = targets.length > 1
      ? `"${name}"과(와) 그 하위 ${targets.length - 1}개 항목을 삭제하시겠습니까? 첨부한 파일들도 함께 삭제됩니다.`
      : `"${name}"을(를) 삭제하시겠습니까? 첨부한 파일들도 함께 삭제됩니다.`;
    if (!(await confirm({ title: '항목 삭제', message, confirmText: '삭제', danger: true }))) return;

    for (const t of targets) {
      // eslint-disable-next-line no-await-in-loop
      await deleteIndexFiles(t.id);
      try {
        // eslint-disable-next-line no-await-in-loop
        await maintenanceIndexApi.remove({ id: t.id });
      } catch { /* 원본도 결과와 상관없이 다음으로 넘어갔다 */ }
    }
    toast.success('삭제되었습니다.');
    if (selection && targets.some((t) => t.id === selection.nodeId)) {
      selectFacility(selection.facCode, selection.facName);
    }
    loadTreeData();
  };

  const moveIndexNode = async (id, direction) => {
    try {
      await maintenanceIndexApi.move(id, direction);
      loadTreeData();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  // ===== 이력 =====

  const toggleActive = async (row, useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    if (!(await confirm(`${label} 하시겠습니까?`))) return;
    try {
      await maintenanceHistoryApi.remove({ id: row.id, use_yn: useYn });
      toast.success(`${label} 완료`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  return (
    <Page>
      <PageHeader
        desc="왼쪽 트리에서 노드를 선택하면, 그 노드의 인덱스(요약+파일) 또는 해당 설비의 이력등록 목록을 오른쪽에서 볼 수 있습니다."
      />

      <div className="mh-layout">
        <div className="mh-tree-panel">
          <div className="mh-tree-top">
            <button type="button" className="ui-btn ui-btn-sm" onClick={() => setExtraFacOpen(true)}>MES 외 설비등록</button>
          </div>
          <div className="mh-tree-scroll">
            <MaintTree
              facilities={facilities}
              extraFacs={extraFacs}
              indexNodes={indexNodes}
              loaded={treeLoaded}
              selection={selection}
              onSelectFac={(f) => selectFacility(f.fac_code, f.fac_name)}
              onSelectNode={(f, n) => selectIndexNode(f.fac_code, f.fac_name, n.id)}
              onAddChild={addChildNode}
              onRename={renameIndexNode}
              onDelete={deleteIndexNode}
              onMove={moveIndexNode}
            />
          </div>
          <div className="mh-tree-footer">설비 행의 + 버튼을 누르면 하위 항목을 추가할 수 있어요.</div>
        </div>

        <div className="mh-content">
          <div className="mh-view-toggle">
            <button type="button" className={view === 'index' ? 'is-active' : ''} onClick={() => setView('index')}>인덱스</button>
            <button type="button" className={view === 'history' ? 'is-active' : ''} onClick={() => setView('history')}>이력등록</button>
          </div>

          {/* 인덱스 뷰는 숨겨도 남겨 둔다(작성 중인 요약이 토글로 사라지지 않게 — 원본도 display만 바꿨다).
              이력 뷰는 숨긴 채 Tabulator를 그리면 높이가 0으로 잡혀서, 보일 때만 그린다. */}
          <div className="mh-view-body" style={view === 'index' ? undefined : { display: 'none' }}>
            <IndexView
              nodeId={selection?.nodeId ?? null}
              selectSeq={selection?.seq}
              pathLabel={pathLabel}
            />
          </div>
          <div className="mh-view-body" style={view === 'history' ? undefined : { display: 'none' }}>
            {view === 'history' && (
              <HistoryView
                rows={rows}
                loading={loading}
                filters={filters}
                onFilterChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
                onSearch={load}
                typeOptions={typeOptions}
                facName={selection?.facName}
                onAdd={() => setHistoryModal({ mode: 'add' })}
                onEdit={(row) => setHistoryModal({ mode: 'edit', row })}
                onToggle={toggleActive}
              />
            )}
          </div>
        </div>
      </div>

      <HistoryModal
        open={historyModal}
        facOptions={facOptions}
        typeOptions={typeOptions}
        defaultFacCode={selection?.facCode}
        onClose={() => setHistoryModal(null)}
        onSaved={() => { setHistoryModal(null); load(); }}
      />

      <ExtraFacModal
        open={extraFacOpen}
        onClose={() => setExtraFacOpen(false)}
        onChanged={loadTreeData}
      />

      <NamePromptModal
        open={prompt}
        onClose={() => setPrompt(null)}
        onSubmit={(name) => prompt?.onSubmit(name)}
      />
    </Page>
  );
}
