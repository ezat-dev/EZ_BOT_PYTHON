import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid, { gridFormatters } from '../../components/common/DataGrid';
import FilterBar, { USE_YN_OPTIONS } from '../../components/common/FilterBar';
import Modal, { FormField, FormGrid } from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import { COMPARE_OPS, COMPARE_SIZES, EDGES, OUTPUT_TYPES, ROLES, ROLE_MAP, compareSizeBadge, edgeMark } from '../../components/bot/plc/plcLabels';
import useBotList from '../../hooks/useBotList';
import useStableCallback from '../../hooks/useStableCallback';

/**
 * PLC 명령 사전 — 명령 세트(MELSEC_Q …)별로 래더 명령이 파서에서 어떤 역할인지 등록한다.
 *
 * 사전에 없는(또는 사용 안 함인) 명령은 업로드 때 무시되고 "미등록"으로 알려진다. 여기서 역할을 정해 등록한 뒤
 * PLC·래더 업로드 화면에서 [다시 파싱]하면 반영된다. 업로드 화면의 미등록 명령 칩을 누르면
 * ?instrSet=…&instr=… 로 들어와 등록 창이 바로 열린다.
 * 역할 자체(스택에서 무엇을 하는지)는 코드다 — 기존 역할로 표현할 수 없는 명령은 개발이 필요하다.
 */

const EMPTY = {
  id: null, instr_set: 'MELSEC_Q', instr: '', role: 'LOAD', negated_yn: 'N', edge: '',
  compare_op: '=', compare_size: 'W', output_type: 'OUT', description: '', sort_order: '', use_yn: 'Y',
};

const CONTACT_GROUPS = new Set(['contact']);

export default function PlcInstructionPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const [params, setParams] = useSearchParams();

  const [filters, setFilters] = useState({ instrSet: params.get('instrSet') ?? 'MELSEC_Q', role: '', useYn: '', searchVal: '' });
  const { rows, loading, load } = useBotList(() => plcApi.instructionList(filters));
  const [sets, setSets] = useState([]);

  const [modal, setModal] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [savedFromUnknown, setSavedFromUnknown] = useState(false);

  useEffect(() => {
    load();
    plcApi.instructionSets().then((d) => setSets(d ?? []), () => {});
  }, [load]);

  // 업로드 화면의 미등록 명령 칩에서 들어온 경우 — 등록 창을 바로 연다
  useEffect(() => {
    const instr = params.get('instr');
    if (!instr) return;
    const up = instr.toUpperCase();
    setForm({ ...EMPTY, instr_set: params.get('instrSet') || 'MELSEC_Q', instr: up, ...guessRule(up) });
    setErrors({});
    setModal('add');
    setSavedFromUnknown(false);
    setParams((p) => {
      const next = new URLSearchParams(p);
      next.delete('instr');
      return next;
    }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openAdd = () => {
    setForm({ ...EMPTY, instr_set: filters.instrSet || 'MELSEC_Q' });
    setErrors({});
    setModal('add');
  };

  const openEdit = useStableCallback((row) => {
    setForm({
      id: row.id,
      instr_set: row.instr_set,
      instr: row.instr,
      role: row.role,
      negated_yn: row.negated_yn ?? 'N',
      edge: row.edge ?? '',
      compare_op: row.compare_op ?? '=',
      compare_size: row.compare_size ?? 'W',
      output_type: row.output_type ?? 'OUT',
      description: row.description ?? '',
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

  const group = ROLE_MAP[form.role]?.group;
  const showNegated = CONTACT_GROUPS.has(group);
  const showEdge = CONTACT_GROUPS.has(group) || form.role === 'PULSE';
  const showCompare = group === 'compare';
  const showOutput = form.role === 'OUTPUT';

  const save = async () => {
    const next = {};
    if (!form.instr_set.trim()) next.instr_set = '명령 세트를 입력해주세요.';
    if (!form.instr.trim()) next.instr = '명령을 입력해주세요.';
    if (form.role === 'PULSE' && !form.edge) next.edge = 'PULSE는 펄스(상승/하강)를 골라야 합니다.';
    setErrors(next);
    if (Object.keys(next).length) return;

    const body = {
      id: form.id,
      instr_set: form.instr_set.trim().toUpperCase(),
      instr: form.instr.trim().toUpperCase(),
      role: form.role,
      negated_yn: showNegated ? form.negated_yn : 'N',
      edge: showEdge && form.edge ? form.edge : null,
      compare_op: showCompare ? form.compare_op : null,
      compare_size: showCompare ? form.compare_size : null,
      output_type: showOutput ? form.output_type : null,
      description: form.description.trim() || null,
      sort_order: form.sort_order === '' ? null : Number(form.sort_order),
      use_yn: form.use_yn,
    };
    setSaving(true);
    try {
      toast.success(modal === 'add' ? await plcApi.instructionInsert(body) : await plcApi.instructionUpdate(body));
      setModal(null);
      setSavedFromUnknown(true);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const toggle = useStableCallback(async (row) => {
    const useYn = row.use_yn === 'Y' ? 'N' : 'Y';
    const msg = useYn === 'N'
      ? `[${row.instr}] 사용 안 함으로 바꾸면 다음 파싱부터 미등록 명령으로 처리됩니다. 계속할까요?`
      : `[${row.instr}] 다시 사용합니다. 계속할까요?`;
    if (!(await confirm({ message: msg, danger: useYn === 'N' }))) return;
    try {
      await plcApi.instructionToggle({ id: row.id, use_yn: useYn });
      toast.success('처리되었습니다.');
      setSavedFromUnknown(true);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });

  const columns = useMemo(() => [
    { title: '세트', field: 'instr_set', width: 110 },
    { title: '명령', field: 'instr', width: 110, formatter: gridFormatters.bold },
    { title: '역할', field: 'role', minWidth: 220, widthGrow: 2, formatter: (c) => ROLE_MAP[c.getValue()]?.label ?? c.getValue() },
    { title: 'b접점', field: 'negated_yn', width: 75, hozAlign: 'center', formatter: (c) => (c.getValue() === 'Y' ? 'Y' : '') },
    { title: '펄스', field: 'edge', width: 75, hozAlign: 'center', formatter: (c) => edgeMark(c.getValue()) },
    {
      title: '비교', field: 'compare_op', width: 100, hozAlign: 'center',
      formatter: (c) => {
        const badge = compareSizeBadge(c.getRow().getData().compare_size);
        return (c.getValue() ?? '') + (c.getValue() && badge ? ` (${badge})` : '');
      },
    },
    { title: '출력', field: 'output_type', width: 75, hozAlign: 'center' },
    { title: '설명', field: 'description', minWidth: 200, widthGrow: 2 },
    { title: '상태', field: 'use_yn', width: 90, hozAlign: 'center', formatter: gridFormatters.useYn, formatterParams: { labels: ['사용', '사용 안 함'] } },
    {
      title: '관리', width: 160, hozAlign: 'center', headerSort: false,
      formatter: gridFormatters.actions((row) => [
        { label: '수정', variant: 'blue', onClick: openEdit },
        { label: row.use_yn === 'Y' ? '사용 안 함' : '사용', variant: row.use_yn === 'Y' ? 'red' : 'blue', onClick: toggle },
      ]),
    },
  ], [openEdit, toggle]);

  const filterFields = [
    {
      name: 'instrSet', label: '명령 세트', type: 'select',
      options: [{ value: '', label: '전체' }, ...sets.map((s) => ({ value: s.instr_set, label: `${s.instr_set} (${s.active_count}/${s.instr_count})` }))],
    },
    { name: 'role', label: '역할', type: 'select', options: [{ value: '', label: '전체' }, ...ROLES.map((r) => ({ value: r.value, label: r.label }))] },
    { name: 'useYn', label: '상태', type: 'select', options: USE_YN_OPTIONS.map((o) => ({ ...o, label: o.value === 'Y' ? '사용' : o.value === 'N' ? '사용 안 함' : o.label })) },
    { name: 'searchVal', label: '검색', placeholder: '명령 · 설명' },
  ];

  return (
    <Page>
      <PageHeader
        desc="bot_adm_plc_instruction · 래더 명령 → 파서 역할. 사전에 없는 명령은 업로드 때 무시되고 미등록으로 알려집니다"
        actions={(
          <>
            <button type="button" className="ui-btn" onClick={load}><IconRefresh size={15} />새로고침</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={openAdd}><IconPlus size={15} />명령 등록</button>
          </>
        )}
      />

      {savedFromUnknown && (
        <div className="ui-filter-bar" style={{ background: 'var(--sel)', borderColor: 'rgba(var(--point-rgb), .35)', fontSize: 13 }}>
          사전이 바뀌었습니다. 이미 올린 래더에 반영하려면&nbsp;
          <Link to="/bot/adm/plc">PLC·래더 업로드</Link>&nbsp;화면에서 [재업로드]를 눌러주세요.
        </div>
      )}

      <FilterBar
        fields={filterFields}
        values={filters}
        onChange={(name, v) => setFilters((f) => ({ ...f, [name]: v }))}
        onSearch={load}
        right={<span className="ui-count-badge">전체 {rows.length.toLocaleString()}건</span>}
      />

      <Panel title="명령 목록" count={rows.length}>
        <DataGrid columns={columns} data={rows} loading={loading} onRowDblClick={openEdit} />
      </Panel>

      <Modal
        open={modal !== null}
        title={modal === 'add' ? '명령 등록' : '명령 수정'}
        width={520}
        onClose={() => setModal(null)}
        busy={saving}
        footer={(
          <>
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>{saving ? '저장 중…' : '저장'}</button>
          </>
        )}
      >
        <FormGrid>
          <FormField label="명령 세트" required error={errors.instr_set} hint={modal === 'edit' ? '수정할 수 없습니다' : undefined}>
            <input type="text" list="pi-sets" value={form.instr_set} maxLength={30} disabled={modal === 'edit'}
                   onChange={(e) => setField('instr_set', e.target.value)} />
            <datalist id="pi-sets">{sets.map((s) => <option key={s.instr_set} value={s.instr_set} />)}</datalist>
          </FormField>
          <FormField label="명령" required error={errors.instr} hint={modal === 'edit' ? '수정할 수 없습니다' : '예: LDP, AND>, BMOVP'}>
            <input type="text" value={form.instr} maxLength={20} disabled={modal === 'edit'}
                   onChange={(e) => setField('instr', e.target.value.toUpperCase())} />
          </FormField>
        </FormGrid>
        <FormField label="역할" required hint="파서가 이 명령을 만났을 때 할 일">
          <select value={form.role} onChange={(e) => setField('role', e.target.value)}>
            {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
        </FormField>
        {(showNegated || showEdge) && (
          <FormGrid>
            {showNegated ? (
              <FormField label="접점 종류">
                <select value={form.negated_yn} onChange={(e) => setField('negated_yn', e.target.value)}>
                  <option value="N">a접점 (평상시 열림)</option>
                  <option value="Y">b접점 (평상시 닫힘, NOT)</option>
                </select>
              </FormField>
            ) : <div />}
            <FormField label="펄스" error={errors.edge}>
              <select value={form.edge} onChange={(e) => setField('edge', e.target.value)}>
                {EDGES.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
              </select>
            </FormField>
          </FormGrid>
        )}
        {showCompare && (
          <FormGrid>
            <FormField label="비교 연산자" required hint="S1(명령 줄의 디바이스) 연산자 S2(다음 줄의 값)">
              <select value={form.compare_op} onChange={(e) => setField('compare_op', e.target.value)}>
                {COMPARE_OPS.map((op) => <option key={op} value={op}>{op}</option>)}
              </select>
            </FormField>
            <FormField label="비교 크기" required hint="값을 어떻게 읽어 비교하는지 — 챗봇 판정에 쓰인다">
              <select value={form.compare_size} onChange={(e) => setField('compare_size', e.target.value)}>
                {COMPARE_SIZES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
              </select>
            </FormField>
          </FormGrid>
        )}
        {showOutput && (
          <FormField label="출력 종류" required>
            <select value={form.output_type} onChange={(e) => setField('output_type', e.target.value)}>
              {OUTPUT_TYPES.map((t) => <option key={t.value} value={t.value}>{t.value} — {t.title}</option>)}
            </select>
          </FormField>
        )}
        <FormField label="설명">
          <input type="text" value={form.description} maxLength={200} onChange={(e) => setField('description', e.target.value)} />
        </FormField>
        <FormGrid>
          <FormField label="정렬순서">
            <input type="number" value={form.sort_order} onChange={(e) => setField('sort_order', e.target.value)} />
          </FormField>
          {modal === 'edit' ? (
            <FormField label="상태">
              <select value={form.use_yn} onChange={(e) => setField('use_yn', e.target.value)}>
                <option value="Y">사용</option>
                <option value="N">사용 안 함</option>
              </select>
            </FormField>
          ) : <div />}
        </FormGrid>
      </Modal>
    </Page>
  );
}

/**
 * 미등록 명령 이름으로 역할·옵션을 짐작해 등록 창의 기본값으로 쓴다(사람이 확인하고 저장한다).
 *   LD/AND/ANI/OR/ORI + P(상승)/F(하강) + I(b접점, iQ-R의 LDPI 등)  → 접점
 *   LD/AND/OR + (D/E/$) + 비교연산자                                → 비교(크기: 없음 W, D, E, $)
 *   그 외                                                            → 응용명령
 */
function guessRule(instr) {
  const cmp = /^(LD|AND|OR)(D|E|\$)?(=|<>|>=|<=|>|<)$/.exec(instr);
  if (cmp) {
    const role = cmp[1] === 'LD' ? 'COMPARE_LOAD' : cmp[1] === 'AND' ? 'COMPARE_AND' : 'COMPARE_OR';
    return { role, compare_op: cmp[3], compare_size: cmp[2] || 'W' };
  }
  const c = /^(LD|AND|AN|OR)(I)?(P|F)?(I)?$/.exec(instr);
  if (c && !(c[1] === 'AN' && !c[2] && !c[4])) {
    const role = c[1] === 'LD' ? 'LOAD' : c[1] === 'OR' ? 'OR' : 'AND';
    return {
      role,
      negated_yn: c[2] || c[4] ? 'Y' : 'N',
      edge: c[3] === 'P' ? 'RISING' : c[3] === 'F' ? 'FALLING' : '',
    };
  }
  return { role: 'APPLICATION' };
}
