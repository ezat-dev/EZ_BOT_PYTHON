import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { IconPlus, IconRefresh, IconUpload } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { formatDateTime, gridFormatters } from '../../components/common/DataGrid';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import FacilityMultiSelect from '../../components/bot/FacilityMultiSelect';
import { readSelectedPlc, rememberSelectedPlc } from '../../components/bot/plc/PlcSelect';
import { categoryLabel, parseUnknownSummary } from '../../components/bot/plc/plcLabels';
import LadderCsvModal from '../../components/bot/plc/LadderCsvModal';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';
import './PlcManagePage.css';

/**
 * PLC·래더 업로드 — PLC 등록과, PLC별 래더 CSV(분류 = AUTO/MAIN/ALARM/DATA …) 업로드·다시 파싱.
 *
 *  - 업로드하면 원본 CSV를 보관하고 PLC의 명령 사전으로 파싱해 그 분류의 조건트리를 통째로 바꾼다.
 *  - 사전에 없는 명령은 무시하고 알려 준다(해당 렁 출력은 "불완전"). 칩을 누르면 명령 사전 등록 화면으로 간다.
 *  - 명령을 등록한 뒤 [다시 파싱]하면 보관한 원본으로 다시 만든다(파일을 다시 올릴 필요 없음).
 */

// 새 PLC 기본 값 출처 = 수집기(시계열 DB) — 2026-11-29 사용자 결정: 현재값은 수집기에 모은 값으로 답한다
const EMPTY_PLC = { id: null, plc_code: '', plc_name: '', instr_set: 'MELSEC_Q', plc_type: '', value_source: 'BIGDATA', fac_codes: [], sort_order: '', use_yn: 'Y' };
const CATEGORY_SUGGEST = ['AUTO', 'MAIN', 'ALARM', 'DATA'];

export default function PlcManagePage() {
  const toast = useToast();
  const confirm = useConfirm();

  const { rows: plcs, loading, load } = useBotList(() => plcApi.list({}));
  const [selectedId, setSelectedId] = useState(readSelectedPlc);
  const selected = plcs.find((p) => p.id === selectedId) ?? null;
  const [instrSets, setInstrSets] = useState([]);

  useEffect(() => {
    load();
    plcApi.instructionSets().then((d) => setInstrSets(d ?? []), () => {});
  }, [load]);

  // 목록을 처음 받았는데 고른 PLC가 없으면 첫 PLC
  useEffect(() => {
    if (plcs.length && !plcs.some((p) => p.id === selectedId)) setSelectedId(plcs[0].id);
  }, [plcs, selectedId]);

  const choose = useStableCallback((row) => {
    setSelectedId(row.id);
    rememberSelectedPlc(row.id);
  });

  // ===== PLC 등록/수정 =====

  const [modal, setModal] = useState(null);
  const [form, setForm] = useState(EMPTY_PLC);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  const openAdd = () => {
    setForm(EMPTY_PLC);
    setErrors({});
    setModal('add');
  };
  const openEdit = useStableCallback((row) => {
    setForm({
      id: row.id,
      plc_code: row.plc_code ?? '',
      plc_name: row.plc_name ?? '',
      instr_set: row.instr_set ?? 'MELSEC_Q',
      plc_type: row.plc_type ?? '',
      value_source: row.value_source ?? 'PLC_API',
      fac_codes: row.fac_codes ?? [],
      sort_order: row.sort_order ?? '',
      use_yn: row.use_yn ?? 'Y',
    });
    setErrors({});
    setModal('edit');
  });
  const setField = (k, v) => {
    setForm((f) => ({ ...f, [k]: v }));
    if (errors[k]) setErrors((e) => ({ ...e, [k]: undefined }));
  };

  const savePlc = async () => {
    const next = {};
    if (!form.plc_code.trim()) next.plc_code = 'PLC 코드를 입력해주세요.';
    if (!form.plc_name.trim()) next.plc_name = 'PLC 이름을 입력해주세요.';
    if (!form.instr_set) next.instr_set = '명령 세트를 선택해주세요.';
    setErrors(next);
    if (Object.keys(next).length) return;
    const body = {
      ...form,
      plc_code: form.plc_code.trim(),
      plc_name: form.plc_name.trim(),
      plc_type: form.plc_type.trim() || null,
      sort_order: form.sort_order === '' ? null : Number(form.sort_order),
    };
    setSaving(true);
    try {
      toast.success(modal === 'add' ? await plcApi.insert(body) : await plcApi.update(body));
      setModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const togglePlc = useStableCallback(async (row) => {
    const useYn = row.use_yn === 'Y' ? 'N' : 'Y';
    const label = useYn === 'N' ? '비활성화' : '활성화';
    if (!(await confirm(`[${row.plc_code}] ${row.plc_name}\n${label} 하시겠습니까?`))) return;
    try {
      await plcApi.toggle({ id: row.id, use_yn: useYn });
      toast.success(`${label} 완료`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const deletePlc = useStableCallback(async (row) => {
    let s;
    try {
      s = await plcApi.deleteSummary(row.id);
    } catch (e) {
      toast.error(getErrorMessage(e));
      return;
    }
    const message = `[${row.plc_code}] ${row.plc_name}\n\n`
      + '이 PLC와 함께 아래 데이터가 모두 지워지며 되돌릴 수 없습니다.\n'
      + `· 래더 분류 ${s.category_count}개 (보관한 원본 CSV 포함)\n`
      + `· 조건트리 출력 ${s.output_count}개\n`
      + `· 디바이스 코멘트 ${s.comment_count}개\n`
      + `· 설비 연결 ${s.facility_count}개\n`
      + '· 테스트 현재값\n\n'
      + '잠시 쓰지 않을 PLC라면 [비활성화]를 쓰세요.';
    if (!(await confirm({ title: 'PLC 삭제', message, confirmText: '삭제', danger: true }))) return;
    try {
      await plcApi.remove(row.id);
      toast.success(`[${row.plc_code}] 삭제 완료`);
      if (modal === 'edit' && form.id === row.id) setModal(null);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const columns = useMemo(() => {
    const cols = [
      { title: 'PLC 코드', field: 'plc_code', width: 120, formatter: gridFormatters.bold },
      { title: 'PLC 이름', field: 'plc_name', minWidth: 160, widthGrow: 2 },
      { title: '명령 세트', field: 'instr_set', width: 110, hozAlign: 'center' },
      {
        // 현재값 출처 — BIGDATA: EZ BigData 수집기(plc_code = 수집기 PLC 코드), 그 외: C# PLC API
        title: '값 출처', field: 'value_source', width: 90, hozAlign: 'center',
        formatter: (cell) => (cell.getValue() === 'BIGDATA' ? '수집기' : 'PLC API'),
      },
      { title: '연결 설비', field: 'fac_names', width: 150, tooltip: true },
      { title: '분류', field: 'category_count', width: 70, hozAlign: 'center' },
      { title: '상태', field: 'use_yn', width: 80, hozAlign: 'center', formatter: gridFormatters.useYn },
      {
        title: '관리', width: 200, hozAlign: 'center', headerSort: false,
        formatter: gridFormatters.actions((row) => [
          { label: '수정', variant: 'blue', onClick: openEdit },
          { label: row.use_yn === 'Y' ? '비활성화' : '활성화', variant: 'blue', onClick: togglePlc },
          { label: '삭제', variant: 'red', onClick: deletePlc },
        ]),
      },
    ];
    return cols.map((c) => ({ ...c, cellClick: (e, cell) => choose(cell.getRow().getData()) }));
  }, [openEdit, togglePlc, deletePlc, choose]);

  // 고른 PLC 행 표시
  const selectedRef = useRef(selectedId);
  selectedRef.current = selectedId;
  const gridRef = useRef(null);
  const gridOptions = useMemo(() => ({
    rowFormatter: (row) => row.getElement().classList.toggle('pm-row-selected', row.getData().id === selectedRef.current),
  }), []);
  useEffect(() => {
    gridRef.current?.getTable()?.getRows().forEach((r) => {
      r.getElement().classList.toggle('pm-row-selected', r.getData().id === selectedId);
    });
  }, [selectedId, plcs]);

  return (
    <Page>
      <PageHeader
        desc="bot_adm_plc · PLC 등록과 래더 CSV(분류별) 업로드 · 다시 파싱"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}><IconRefresh size={15} />새로고침</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}><IconPlus size={15} />PLC 추가</button>
          </>
        )}
      />

      <div className="pm-split">
        <Panel title="PLC 목록" count={plcs.length}>
          <DataGrid ref={gridRef} columns={columns} data={plcs} loading={loading} options={gridOptions}
                    placeholder="등록된 PLC가 없습니다. [PLC 추가]로 등록하세요" onRowDblClick={openEdit} />
        </Panel>

        <CategoryPanel plc={selected} onChanged={load} />
      </div>

      <Modal
        open={modal !== null}
        title={modal === 'add' ? 'PLC 추가' : 'PLC 수정'}
        onClose={() => setModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={savePlc} disabled={saving}>{saving ? '저장 중…' : '저장'}</button>
          </>
        )}
      >
        <FormGrid>
          <FormField label="PLC 코드" required error={errors.plc_code}>
            <input type="text" value={form.plc_code} maxLength={30} placeholder="예: CB1_Q03" onChange={(e) => setField('plc_code', e.target.value)} />
          </FormField>
          <FormField label="PLC 이름" required error={errors.plc_name}>
            <input type="text" value={form.plc_name} maxLength={100} placeholder="예: 침탄로 1호 PLC" onChange={(e) => setField('plc_name', e.target.value)} />
          </FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="명령 세트" required error={errors.instr_set} hint="래더 명령 해석 기준 — PLC 명령 사전 화면에서 관리">
            <select value={form.instr_set} onChange={(e) => setField('instr_set', e.target.value)}>
              {instrSets.length === 0 && <option value="MELSEC_Q">MELSEC_Q</option>}
              {instrSets.map((s) => <option key={s.instr_set} value={s.instr_set}>{s.instr_set} ({s.active_count}개)</option>)}
            </select>
          </FormField>
          <FormField label="현재값 출처" required
                     hint={form.value_source === 'BIGDATA'
                       ? 'PLC 코드를 수집기의 PLC 코드와 같게 입력하세요 (예: BATCH-01-ACF)'
                       : 'C# PLC 게이트웨이(통신 PLC 탭)의 PLC ID와 같게 입력하세요'}>
            <select value={form.value_source} onChange={(e) => setField('value_source', e.target.value)}>
              <option value="BIGDATA">수집기 (EZ BigData · 시계열 DB)</option>
              <option value="PLC_API">C# PLC 게이트웨이 (직접 읽기)</option>
            </select>
          </FormField>
          <FormField label="CPU 형식">
            <input type="text" value={form.plc_type} maxLength={100} placeholder="예: QCPU (Q mode) Q03UDV" onChange={(e) => setField('plc_type', e.target.value)} />
          </FormField>
        </FormGrid>
        <FormGrid>
          <FormField label="정렬순서">
            <input type="number" value={form.sort_order} onChange={(e) => setField('sort_order', e.target.value)} />
          </FormField>
          {modal === 'edit' ? (
            <FormField label="사용여부">
              <select value={form.use_yn} onChange={(e) => setField('use_yn', e.target.value)}>
                <option value="Y">활성</option>
                <option value="N">비활성</option>
              </select>
            </FormField>
          ) : <div />}
        </FormGrid>
        <FormField label={`연결 설비 (${form.fac_codes.length}개)`} hint="이 PLC가 제어하는 설비 — 여러 개 고를 수 있습니다. 설비별 PLC 조회(facCode)에 쓰입니다.">
          <FacilityMultiSelect value={form.fac_codes} onChange={(v) => setField('fac_codes', v)} />
        </FormField>
      </Modal>
    </Page>
  );
}

// ===================== 오른쪽: 분류 · 업로드 =====================

function CategoryPanel({ plc, onChanged }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [cats, setCats] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState(null);
  const [upload, setUpload] = useState({ code: '', name: '', file: null });
  const fileRef = useRef(null);
  const [viewCat, setViewCat] = useState(null); // 원본 CSV 보기

  const loadCats = useCallback(() => {
    if (!plc) {
      setCats([]);
      return;
    }
    setLoading(true);
    plcApi.categoryList(plc.id)
      .then((d) => setCats(d ?? []))
      .catch((e) => toast.error(getErrorMessage(e)))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plc?.id]);

  useEffect(() => {
    loadCats();
    setResults(null);
  }, [loadCats]);

  const pickFile = (file) => {
    if (!file) return;
    setUpload((u) => {
      // 파일명에서 분류 코드를 짐작한다(01_MAIN.csv → MAIN) — 비어 있을 때만
      const guess = CATEGORY_SUGGEST.find((c) => file.name.toUpperCase().includes(c)) ?? '';
      return { file, code: u.code || guess, name: u.name || file.name };
    });
  };

  const doUpload = async () => {
    if (!upload.file) return toast.info('CSV 파일을 선택해주세요.');
    if (!upload.code.trim()) return toast.info('분류 코드를 입력해주세요. (예: AUTO)');
    const code = upload.code.trim().toUpperCase();
    if (cats.some((c) => c.category_code === code)
        && !(await confirm(`[${code}] 분류의 기존 조건트리를 이 파일로 바꿉니다. 계속할까요?`))) return;
    setBusy(true);
    try {
      const r = await plcApi.upload({ plcId: plc.id, categoryCode: code, categoryName: upload.name.trim(), file: upload.file });
      setResults([r]);
      toast[r.incompleteCount ? 'info' : 'success'](r.incompleteCount ? '업로드했지만 미등록 명령이 있습니다' : '업로드 완료');
      setUpload({ code: '', name: '', file: null });
      if (fileRef.current) fileRef.current.value = '';
      loadCats();
      onChanged?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const doReparse = async (cat) => {
    const target = cat ? `[${cat.category_code}] 분류` : '이 PLC의 모든 분류';
    if (!(await confirm(`${target}를 보관한 원본 CSV로 재업로드합니다.\n지금 명령 사전 기준으로 조건트리가 다시 만들어집니다.`))) return;
    setBusy(true);
    try {
      const r = await plcApi.reparse(plc.id, cat?.id);
      setResults(r);
      toast.success(`재업로드 완료 (${r.length}개 분류)`);
      loadCats();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (!plc) {
    return (
      <Panel title="래더 분류">
        <div className="pm-empty">왼쪽에서 PLC를 선택하세요.</div>
      </Panel>
    );
  }

  return (
    <Panel
      title={`래더 분류 — ${plc.plc_name}`}
      actions={(
        <>
          <span className="pm-instr-set">명령 세트 {plc.instr_set}</span>
          <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue pm-head-btn" onClick={() => doReparse(null)}
                  disabled={busy || !cats.some((c) => Number(c.has_raw_csv))}>
            <IconRefresh size={13} />전체 재업로드
          </button>
        </>
      )}
    >
      <div className="pm-body">
        <ProjectUpload
          plc={plc}
          busy={busy}
          setBusy={setBusy}
          hasCats={cats.length > 0}
          onDone={(list) => { setResults(list); loadCats(); onChanged?.(); }}
        />

        <div className="pm-upload">
          <div className="pm-upload-row">
            <label>분류 코드</label>
            <input type="text" list="pm-cat-codes" value={upload.code} maxLength={30} placeholder="AUTO"
                   onChange={(e) => setUpload((u) => ({ ...u, code: e.target.value }))} />
            <datalist id="pm-cat-codes">
              {[...new Set([...cats.map((c) => c.category_code), ...CATEGORY_SUGGEST])].map((c) => <option key={c} value={c} />)}
            </datalist>
            <label>분류 이름</label>
            <input type="text" value={upload.name} maxLength={100} placeholder="예: 01_MAIN.csv"
                   onChange={(e) => setUpload((u) => ({ ...u, name: e.target.value }))} />
          </div>
          <div className="pm-upload-row">
            <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={(e) => pickFile(e.target.files?.[0])} />
            <button type="button" className="ui-btn ui-btn-primary" onClick={doUpload} disabled={busy}>
              <IconUpload size={15} />{busy ? '처리 중…' : '업로드'}
            </button>
          </div>
          <div className="pm-hint">GX Works에서 내보낸 instruction-list CSV(UTF-16/UTF-8/MS949 자동 판별). 같은 분류로 다시 올리면 그 분류만 바뀝니다.</div>
        </div>

        <CommentUpload plc={plc} onUploaded={onChanged} />

        {results && <ResultBox results={results} instrSet={plc.instr_set} onClose={() => setResults(null)} />}

        <table className="pm-table">
          <thead>
            <tr>
              <th>분류</th><th>파일</th><th>출력</th><th>노드</th><th>미등록 명령 / 불완전</th><th>업로드 · 파싱</th><th />
            </tr>
          </thead>
          <tbody>
            {loading && cats.length === 0 && <tr><td colSpan={7} className="pm-empty">불러오는 중…</td></tr>}
            {!loading && cats.length === 0 && <tr><td colSpan={7} className="pm-empty">업로드된 분류가 없습니다. 위에서 CSV를 올려주세요.</td></tr>}
            {cats.map((c) => {
              const unknown = parseUnknownSummary(c.unknown_summary);
              return (
                <tr key={c.id} className={Number(c.has_raw_csv) ? 'pm-row-viewable' : ''}
                    title={Number(c.has_raw_csv) ? '더블클릭: 업로드한 파일 내용 보기' : '원본 CSV가 보관되어 있지 않습니다'}
                    onDoubleClick={() => (Number(c.has_raw_csv) ? setViewCat(c) : toast.info('원본 CSV가 보관되어 있지 않은 분류입니다.'))}>
                  <td>
                    <div className="pm-cat-code">{c.category_code}</div>
                    <div className="pm-sub">{categoryLabel(c.category_code, c.category_name)}</div>
                  </td>
                  <td className="pm-file">{c.file_name || '—'}</td>
                  <td className="pm-num">{c.output_count ?? '—'}</td>
                  <td className="pm-num">{c.node_count ?? '—'}</td>
                  <td>
                    {unknown.length === 0
                      ? <span className="pm-ok">없음</span>
                      : (
                        <>
                          <UnknownChips list={unknown} instrSet={plc.instr_set} />
                          <div className="pm-warn">불완전 출력 {c.incomplete_count}건</div>
                        </>
                      )}
                  </td>
                  <td className="pm-sub">
                    <div>{formatDateTime(c.uploaded_at).slice(0, 16)} {c.uploaded_by ?? ''}</div>
                    <div>파싱 {formatDateTime(c.parsed_at).slice(0, 16)}</div>
                  </td>
                  <td>
                    <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue" onClick={() => doReparse(c)}
                            disabled={busy || !Number(c.has_raw_csv)}>재업로드</button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {cats.length > 0 && <div className="pm-sub pm-table-hint">행을 더블클릭하면 업로드한 파일 내용을 볼 수 있습니다.</div>}
      </div>
      <LadderCsvModal category={viewCat} onClose={() => setViewCat(null)} />
    </Panel>
  );
}

/**
 * PLC 프로그램 파일 직접 업로드 (GX Works2 .gxw) — CSV로 내보내지 않아도 된다.
 * 프로그램(POU)마다 분류가 만들어지고(01_MAIN → MAIN), 같은 분류는 통째로 바뀐다. 디바이스 코멘트도 같이 들어온다.
 */
function ProjectUpload({ plc, busy, setBusy, hasCats, onDone }) {
  const toast = useToast();
  const confirm = useConfirm();
  const fileRef = useRef(null);
  const [file, setFile] = useState(null);
  const [overwrite, setOverwrite] = useState(false);
  const [last, setLast] = useState(null);

  useEffect(() => { setLast(null); setFile(null); }, [plc.id]);

  const upload = async () => {
    if (!file) return toast.info('PLC 프로그램 파일(.gxw)을 선택해주세요.');
    if (!/\.gxw$/i.test(file.name)) return toast.info('GX Works2 프로젝트 파일(.gxw)만 올릴 수 있습니다.');
    if (hasCats && !(await confirm('프로그램 이름과 같은 분류는 이 파일 내용으로 바뀝니다. 계속할까요?'))) return;
    setBusy(true);
    try {
      const r = await plcApi.uploadProject({ plcId: plc.id, file, overwriteComments: overwrite });
      setLast(r);
      const okList = (r.programs ?? []).filter((p) => p.ok);
      const failed = (r.programs ?? []).filter((p) => !p.ok);
      failed.forEach((p) => toast.error(`${p.program}: ${p.message}`));
      const incomplete = okList.some((p) => p.result?.incompleteCount);
      toast[incomplete || failed.length ? 'info' : 'success'](
        `프로그램 ${okList.length}개 저장, 코멘트 ${r.commentSaved}개 반영${incomplete ? ' — 미등록 명령이 있습니다' : ''}`);
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
      onDone(okList.map((p) => p.result));
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const inferred = (last?.programs ?? []).flatMap((p) => Object.entries(p.inferred ?? {}));

  return (
    <div className="pm-upload pm-project">
      <div className="pm-comment-head">
        <b>PLC 프로그램 파일 올리기</b>
        <span className="pm-sub">GX Works2 프로젝트(.gxw) — CSV로 내보내지 않아도 됩니다</span>
      </div>
      <div className="pm-upload-row">
        <input ref={fileRef} type="file" accept=".gxw" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <label className="pm-check">
          <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} />
          코멘트 덮어쓰기
        </label>
        <button type="button" className="ui-btn ui-btn-primary" onClick={upload} disabled={busy}>
          <IconUpload size={15} />{busy ? '처리 중…' : '프로그램 업로드'}
        </button>
      </div>
      <div className="pm-hint">
        프로그램(POU)마다 분류로 저장합니다(01_MAIN → MAIN). 코멘트는 기본으로 비어 있는 디바이스만 채우고, 고쳐 둔 코멘트는 그대로 둡니다.
        {last && (
          <> · 방금 {last.plcInformation || last.cpu || ''} 프로그램 {(last.programs ?? []).length}개,
            코멘트 {last.commentSaved}/{last.commentTotal}개 반영{inferred.length ? ` · 추정 해석 명령: ${inferred.map(([k, v]) => `${k} ${v}건`).join(', ')}` : ''}</>
        )}
      </div>
    </div>
  );
}

/**
 * 디바이스 코멘트 일괄 등록 — GX Works "디바이스 코멘트" 내보내기 CSV(또는 디바이스·코멘트 2열 표).
 * 같은 디바이스는 새 코멘트로 바뀌고, 파일에 없는 디바이스의 코멘트는 그대로 둔다.
 * 하나씩은 래더 조회 화면에서 이름을 더블클릭해 고친다.
 */
function CommentUpload({ plc, onUploaded }) {
  const toast = useToast();
  const fileRef = useRef(null);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [last, setLast] = useState(null);

  useEffect(() => { setLast(null); setFile(null); }, [plc.id]);

  const upload = async () => {
    if (!file) return toast.info('코멘트 CSV 파일을 선택해주세요.');
    setBusy(true);
    try {
      const r = await plcApi.uploadComments(plc.id, file);
      setLast(r);
      toast.success(`코멘트 ${r.total}개를 저장했습니다.`);
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
      onUploaded?.();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pm-comment">
      <div className="pm-comment-head">
        <b>디바이스 코멘트</b>
        <span className="pm-sub">등록 {Number(plc.comment_count ?? 0).toLocaleString()}개 — 래더 조회 화면에 주소 대신 보여 줄 이름</span>
      </div>
      <div className="pm-upload-row">
        <input ref={fileRef} type="file" accept=".csv,.txt,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue" onClick={upload} disabled={busy}>
          <IconUpload size={13} />{busy ? '올리는 중…' : '코멘트 올리기'}
        </button>
      </div>
      <div className="pm-hint">
        GX Works [디바이스 코멘트] 내보내기 CSV 또는 디바이스·코멘트 2열 표(머리줄 Device / Comment). 같은 디바이스는 새 코멘트로 바뀝니다.
        {last && <> · 방금 {last.total}개 저장{last.skipped ? `, 형식이 맞지 않아 ${last.skipped}줄 건너뜀` : ''}</>}
      </div>
    </div>
  );
}

/** 미등록 명령 칩 — 누르면 명령 사전 화면에서 그 명령을 등록하는 창이 열린다 */
function UnknownChips({ list, instrSet }) {
  return (
    <div className="pm-unknowns">
      {list.map((u) => (
        <Link
          key={u.instr}
          className="pm-unknown"
          to={`/bot/adm/plc/instruction?instrSet=${encodeURIComponent(instrSet)}&instr=${encodeURIComponent(u.instr)}`}
          title={`${u.count}건 · Step ${(u.sampleSteps ?? []).join(', ')}${u.count > (u.sampleSteps ?? []).length ? ' …' : ''} — 눌러서 명령 사전에 등록`}
        >
          {u.instr} <b>{u.count}</b>
        </Link>
      ))}
    </div>
  );
}

function ResultBox({ results, instrSet, onClose }) {
  const hasUnknown = results.some((r) => Object.keys(r.unknownInstructions ?? {}).length > 0);
  return (
    <div className={`pm-result${hasUnknown ? ' is-warn' : ''}`}>
      <div className="pm-result-head">
        <b>{hasUnknown ? '처리 결과 — 미등록 명령이 있습니다' : '처리 결과'}</b>
        <button type="button" className="pm-result-close" onClick={onClose} aria-label="닫기">×</button>
      </div>
      {results.map((r) => (
        <div key={r.categoryId} className="pm-result-item">
          <div className="pm-result-title">
            [{r.categoryCode}] {r.fileName} — 출력 {r.outputCount} (이전 {r.replacedOutputCount}), 노드 {r.nodeCount}
          </div>
          <div className="pm-result-msg">{r.message}</div>
          {Object.keys(r.unknownInstructions ?? {}).length > 0 && (
            <UnknownChips
              list={Object.entries(r.unknownInstructions).map(([instr, v]) => ({ instr, ...v }))}
              instrSet={instrSet}
            />
          )}
        </div>
      ))}
    </div>
  );
}
