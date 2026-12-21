import { useEffect, useMemo, useRef, useState } from 'react';
import { IconArrowDown, IconArrowUp, IconDeviceFloppy, IconPlus, IconRefresh, IconUpload, IconX } from '@tabler/icons-react';
import mstPlcFacilityApi from '../../api/bot/mstPlcFacilityApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { usePlcList } from '../../components/bot/plc/PlcSelect';
import IoDocUploadModal from '../../components/bot/plc/IoDocUploadModal';
import CommPlcPanel from '../../components/bot/plc/CommPlcPanel';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';
import './MstPlcFacilityPage.css';

/**
 * 기준관리 > 설비별 PLC관리 (2026-11-09).
 *
 * [설비 ↔ PLC 연결] 탭
 *   왼쪽: 설비 목록(연결된 PLC 수·이름). 행을 누르면 오른쪽에 그 설비의 PLC가 나온다.
 *   오른쪽: 연결 PLC 추가·빼기·순서 바꾸기 → [저장]. 순서는 챗봇이 그 설비에서 PLC 주소를 찾는 순서다.
 *   연결된(저장된) PLC마다 I/O도면을 바로 올릴 수 있다 — 목록·보기·삭제는 PLC관리 > I/O도면 관리.
 * [통신 PLC] 탭 — C# 게이트웨이가 접속하는 PLC(tb_plc, 연동 출처 PLC_API) 설정과 포트 통신 테스트(CommPlcPanel).
 *
 * PLC관리 > PLC·래더 업로드의 "연결 설비"와 같은 테이블(bot_adm_plc_facility)이라 어느 쪽에서 바꿔도 같이 보인다.
 * 저장하면 그 PLC들의 I/O도면 대상 설비도 백엔드가 같이 맞춘다.
 */
export default function MstPlcFacilityPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const gridRef = useRef(null);

  const [filters, setFilters] = useState({ useYn: 'Y', searchVal: '' });
  const { rows, loading, load } = useBotList(() => mstPlcFacilityApi.summary(filters));
  const [plcReload, setPlcReload] = useState(0);
  const { list: allPlcs } = usePlcList(plcReload);

  const [selected, setSelected] = useState(null);      // 고른 설비 행
  const selectedRef = useRef(null);
  const [linked, setLinked] = useState([]);            // 편집 중인 연결 PLC(순서대로)
  const [original, setOriginal] = useState([]);        // 서버에 저장된 연결 — 바뀌었는지 비교용
  const [linkedLoading, setLinkedLoading] = useState(false);
  const [addId, setAddId] = useState('');
  const [saving, setSaving] = useState(false);
  const [tab, setTab] = useState('link');               // 'link' | 'comm'
  const [uploadPlc, setUploadPlc] = useState(null);     // I/O도면 올릴 PLC(plcApi.list 행)

  useEffect(() => { load(); }, [load]);

  const openIoUpload = (p) => {
    const full = allPlcs.find((x) => x.id === p.id);
    if (!full) { toast.error('PLC 정보를 불러오지 못했습니다. 새로고침 후 다시 시도해주세요.'); return; }
    setUploadPlc(full);
  };

  const dirty = useMemo(
    () => linked.map((p) => p.id).join(',') !== original.map((p) => p.id).join(','),
    [linked, original],
  );

  const loadLinked = useStableCallback(async (fac) => {
    setLinkedLoading(true);
    try {
      const data = (await mstPlcFacilityApi.list(fac.fac_code)) ?? [];
      if (selectedRef.current?.fac_code !== fac.fac_code) return;
      setLinked(data);
      setOriginal(data);
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setLinkedLoading(false);
    }
  });

  const selectFacility = useStableCallback(async (row) => {
    if (selectedRef.current?.fac_code === row.fac_code) return;
    if (dirty && !(await confirm('저장하지 않은 변경이 있습니다. 버리고 다른 설비로 넘어갈까요?'))) return;
    selectedRef.current = row;
    setSelected(row);
    setAddId('');
    setLinked([]);
    setOriginal([]);
    gridRef.current?.getTable()?.getRows().forEach((r) => {
      r.getElement().classList.toggle('pf-row-selected', r.getData().fac_code === row.fac_code);
    });
    loadLinked(row);
  });

  const gridOptions = useMemo(() => ({
    rowFormatter: (row) => {
      row.getElement().classList.toggle('pf-row-selected', row.getData().fac_code === selectedRef.current?.fac_code);
    },
  }), []);

  const columns = useMemo(() => [
    { title: '설비코드', field: 'fac_code', width: 100 },
    { title: '설비명', field: 'fac_name', widthGrow: 1, minWidth: 120 },
    { title: 'PLC 수', field: 'plc_count', width: 76, hozAlign: 'center' },
    { title: '연결된 PLC', field: 'plc_names', widthGrow: 2, minWidth: 160, tooltip: true,
      formatter: (cell) => cell.getValue() || '—' },
  ].map((c) => ({ ...c, cellClick: (e, cell) => selectFacility(cell.getRow().getData()) })), [selectFacility]);

  // ── 연결 편집 ──
  const candidates = allPlcs.filter((p) => !linked.some((l) => l.id === p.id));

  const addPlc = () => {
    const plc = allPlcs.find((p) => String(p.id) === String(addId));
    if (!plc) { toast.info('추가할 PLC를 골라주세요.'); return; }
    setLinked((prev) => [...prev, { ...plc, fac_count: (plc.fac_codes ?? []).length }]);
    setAddId('');
  };

  const removePlc = (id) => setLinked((prev) => prev.filter((p) => p.id !== id));

  const move = (idx, delta) => setLinked((prev) => {
    const to = idx + delta;
    if (to < 0 || to >= prev.length) return prev;
    const next = prev.slice();
    [next[idx], next[to]] = [next[to], next[idx]];
    return next;
  });

  const save = async () => {
    if (!selected) return;
    setSaving(true);
    try {
      await mstPlcFacilityApi.save(selected.fac_code, linked.map((p) => p.id));
      toast.success('저장되었습니다.');
      setPlcReload((n) => n + 1);
      await loadLinked(selected);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const filterFields = [
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS },
    { name: 'searchVal', label: '검색', placeholder: '설비코드 · 설비명 검색' },
  ];

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            설비마다 연결된 PLC를 정합니다. 한 설비에 PLC 여러 개, 한 PLC를 여러 설비에 연결할 수 있습니다.
            {' '}챗봇은 위에서부터 순서대로 PLC 주소를 찾습니다.
          </>
        )}
        actions={(
          <button type="button" className="ui-btn" onClick={() => { load(); setPlcReload((n) => n + 1); }}>
            <IconRefresh size={15} />새로고침
          </button>
        )}
      />

      <div className="pf-tabs">
        <button type="button" className={`pf-tab${tab === 'link' ? ' is-active' : ''}`} onClick={() => setTab('link')}>
          설비 ↔ PLC 연결
        </button>
        <button type="button" className={`pf-tab${tab === 'comm' ? ' is-active' : ''}`} onClick={() => setTab('comm')}>
          통신 PLC · 통신 테스트
        </button>
      </div>

      {tab === 'comm' && <div className="pf-tab-body"><CommPlcPanel /></div>}

      <div className="pf-tab-body" style={tab === 'link' ? undefined : { display: 'none' }}>
      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={load}
        right={<span className="ui-count-badge">전체 {rows.length.toLocaleString()}건</span>}
      />

      <div className="pf-split">
        <Panel title="설비 목록">
          <div className="pf-grid" style={{ height: '100%' }}>
            <DataGrid
              ref={gridRef}
              columns={columns}
              data={rows}
              loading={loading}
              index="fac_code"
              options={gridOptions}
              placeholder="설비가 없습니다."
            />
          </div>
        </Panel>

        <Panel
          title="연결된 PLC"
          actions={(
            <>
              <span className={`pf-selected${selected ? '' : ' is-empty'}`}>
                {selected ? `${selected.fac_name} (${selected.fac_code})` : '왼쪽에서 설비를 고르세요'}
              </span>
              <div className="pf-push-right">
                {dirty && <span className="pf-dirty">저장 안 됨</span>}
                <button
                  type="button"
                  className="ui-btn ui-btn-sm"
                  disabled={!dirty || saving}
                  onClick={() => setLinked(original)}
                >
                  되돌리기
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn-sm ui-btn-primary"
                  disabled={!selected || !dirty || saving}
                  onClick={save}
                >
                  <IconDeviceFloppy size={14} />저장
                </button>
              </div>
            </>
          )}
        >
          <div className="pf-body">
            {!selected && <div className="pf-empty">설비를 고르면 연결된 PLC가 여기에 나옵니다.</div>}
            {selected && (
              <>
                <div className="pf-add">
                  <select value={addId} onChange={(e) => setAddId(e.target.value)} disabled={linkedLoading}>
                    <option value="">
                      {candidates.length ? '-- 연결할 PLC 선택 --' : '추가할 수 있는 PLC가 없습니다'}
                    </option>
                    {candidates.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.plc_name} ({p.plc_code}){p.fac_names ? ` — 연결: ${p.fac_names}` : ''}
                      </option>
                    ))}
                  </select>
                  <button type="button" className="ui-btn ui-btn-sm" onClick={addPlc} disabled={!addId}>
                    <IconPlus size={14} />추가
                  </button>
                </div>

                {linkedLoading && <div className="pf-empty">불러오는 중…</div>}
                {!linkedLoading && linked.length === 0 && (
                  <div className="pf-empty">연결된 PLC가 없습니다. 위에서 PLC를 골라 추가하세요.</div>
                )}
                <div className="pf-list">
                  {linked.map((p, idx) => (
                    <div key={p.id} className={`pf-item${p.use_yn === 'N' ? ' is-off' : ''}`}>
                      <span className="pf-order">{idx + 1}</span>
                      <div className="pf-name">
                        <strong title={p.plc_name}>{p.plc_name}</strong>
                        <span>
                          {p.plc_code}
                          {p.plc_type ? ` · ${p.plc_type}` : ''}
                          {p.use_yn === 'N' ? ' · 미사용' : ''}
                          {p.io_doc_count ? ` · I/O도면 ${p.io_doc_count}개` : ''}
                        </span>
                      </div>
                      <div className="pf-item-actions">
                        {original.some((o) => o.id === p.id) ? (
                          <button
                            type="button"
                            className="ui-btn ui-btn-sm"
                            title="이 PLC의 I/O도면 올리기"
                            onClick={() => openIoUpload(p)}
                          >
                            <IconUpload size={14} />I/O도면
                          </button>
                        ) : (
                          <span className="pf-io" title="저장한 뒤 I/O도면을 올릴 수 있습니다">저장 후 업로드</span>
                        )}
                        <button type="button" className="ui-btn ui-btn-sm" title="위로" disabled={idx === 0} onClick={() => move(idx, -1)}>
                          <IconArrowUp size={14} />
                        </button>
                        <button
                          type="button"
                          className="ui-btn ui-btn-sm"
                          title="아래로"
                          disabled={idx === linked.length - 1}
                          onClick={() => move(idx, 1)}
                        >
                          <IconArrowDown size={14} />
                        </button>
                        <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-red" title="연결 해제" onClick={() => removePlc(p.id)}>
                          <IconX size={14} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="pf-hint">
                  · 순서: 챗봇이 "X20 뭐야?"처럼 주소를 물으면 1번 PLC부터 찾습니다.<br />
                  · PLC 등록·래더 업로드는 <b>PLC관리 &gt; PLC·래더 업로드</b>에서 합니다.<br />
                  · [I/O도면]으로 업로드한 도면은 그 PLC에 연결된 모든 설비의 챗봇이 씁니다. 목록·보기·삭제는 <b>PLC관리 &gt; I/O도면 관리</b>.<br />
                  · 연결을 빼면 그 PLC의 I/O도면도 이 설비 챗봇에서 더 이상 보이지 않습니다.
                </div>
              </>
            )}
          </div>
        </Panel>
      </div>
      </div>

      <IoDocUploadModal
        open={Boolean(uploadPlc)}
        plc={uploadPlc}
        onClose={() => setUploadPlc(null)}
        onUploaded={() => { if (selected) loadLinked(selected); load(); }}
      />
    </Page>
  );
}
