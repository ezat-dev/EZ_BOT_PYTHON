import { useEffect, useMemo, useRef, useState } from 'react';
import { IconDownload, IconPlus, IconRefresh, IconTrash } from '@tabler/icons-react';
import plcApi from '../../api/bot/plcApi';
import { getErrorMessage } from '../../api/bot/botApi';
import DataGrid from '../../components/common/DataGrid';
import Modal from '../../components/common/Modal';
import { Page, PageHeader, Panel } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import PlcSelect from '../../components/bot/plc/PlcSelect';
import useStableCallback from '../../hooks/useStableCallback';
import './PlcIoPointPage.css';

/**
 * PLC관리 > I/O 마스터 관리 (2026-11-13).
 *
 * bot_adm_plc_io_point — I/O도면의 "데이터판". 챗봇이 래더 진단에서 막고 있는 X/Y를 주소로 찾아
 * 기기·단자·전원/COM·점검 메모를 [I/O — 현장 점검]에 보여 준다. M/D/T/C 는 래더 코멘트로 설명하므로
 * M 은 "X/Y에서 한 단계"인 것(X를 받아 만드는 M, Y를 켜는 M)만 연결 주소를 적어 둔다.
 *
 * 심볼(결선도)은 여기서 그리지 않고, 적은 칸으로 "결선 텍스트"를 만들어 보여 준다.
 * 비어 있는 칸은 챗봇이 보여주지 않으니 아는 칸만 채워도 된다.
 */

const KINDS = [
  { v: 'IN', label: '입력(X)' },
  { v: 'OUT', label: '출력(Y)' },
  { v: 'AI', label: '아날로그 입력' },
  { v: 'AO', label: '아날로그 출력' },
  { v: 'M', label: '내부 릴레이(M)' },
];
const KIND_LABEL = Object.fromEntries(KINDS.map((k) => [k.v, k.label]));

const EMPTY = {
  device: '', io_kind: 'IN', signal_name: '', device_name: '', location: '', contact_type: '', device_type: '',
  voltage: '', slot_no: '', module_name: '', channel: '', terminal_no: '', cable_no: '', power_group: '',
  com_group: '', normal_state: '', check_note: '', output_path: '', linked_devices: '', link_dir: '',
  is_sample: 0, sort_order: '',
};

const isOut = (k) => k === 'OUT' || k === 'AO';

/** 심볼 대신 쓰는 결선 텍스트 — 적은 칸만 이어 붙인다 */
export function wiringText(r) {
  if (!r?.device) return '';
  const j = (...xs) => xs.filter(Boolean).join(' ');
  const slot = j(r.slot_no, r.module_name, r.channel);
  const term = r.terminal_no ? j(`단자 ${r.terminal_no}`, r.cable_no && `(전선 ${r.cable_no})`) : (r.cable_no && `전선 ${r.cable_no}`);
  const dev = [r.device_name || r.device_type, r.device_name && r.device_type, r.contact_type].filter(Boolean).join(' · ');
  if (r.io_kind === 'M') {
    const links = (r.linked_devices || '').split(',').filter(Boolean).join(', ');
    if (!links) return `${r.device} (연결된 X/Y 없음)`;
    if (r.link_dir === 'OUT') return `${r.device} → ${links}  (이 출력을 만드는 내부 신호)`;
    if (r.link_dir === 'BOTH') return `${links} ⇄ ${r.device}  (입력을 받아 출력까지)`;
    return `${links} → ${r.device}  (이 신호를 사용하는 내부 신호)`;
  }
  const com = r.com_group && (/COM/i.test(r.com_group) ? r.com_group : `COM ${r.com_group}`);
  if (isOut(r.io_kind)) {
    // 출력 경로가 주소로 시작하면(예: "Y40(슬롯2 …) → RY-40 → …") 그 앞부분은 이미 앞에 있으니 뺀다
    const path = (r.output_path || '').split('→').map((x) => x.trim()).filter(Boolean)
      .filter((x, i) => !(i === 0 && x.toUpperCase().startsWith(r.device))).join(' → ');
    const showDev = dev && !(r.device_name && path.includes(r.device_name));
    return [r.device, slot, term, path, showDev && `[${dev}]`, com].filter(Boolean).join(' → ');
  }
  return [r.power_group, dev && `[${dev}]`, term, slot, r.device, com].filter(Boolean).join(' → ');
}

function Field({ label, children, wide, hint }) {
  return (
    <div className={`ui-form-row${wide ? ' iop-wide' : ''}`}>
      <label>{label}</label>
      {children}
      {hint && <div className="ui-form-hint">{hint}</div>}
    </div>
  );
}

function EditModal({ open, row, plcId, onClose, onSaved }) {
  const toast = useToast();
  const isNew = !row?.device;
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) setF({ ...EMPTY, ...Object.fromEntries(Object.entries(row || {}).map(([k, v]) => [k, v ?? ''])) });
  }, [open, row]);

  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.type === 'checkbox' ? (e.target.checked ? 1 : 0) : e.target.value }));
  const txt = (k, ph) => <input type="text" value={f[k] ?? ''} placeholder={ph} onChange={set(k)} />;
  const m = f.io_kind === 'M';
  const out = isOut(f.io_kind);

  const save = async () => {
    if (!String(f.device).trim()) { toast.error('주소를 입력해주세요.'); return; }
    setBusy(true);
    try {
      await plcApi.ioSave({ ...f, plcId, origDevice: isNew ? null : row.device });
      toast.success('저장되었습니다.');
      onSaved();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title={isNew ? 'I/O 추가' : `I/O 수정 — ${row.device}`}
      onClose={onClose}
      busy={busy}
      width={760}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>취소</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={busy}>저장</button>
        </>
      )}
    >
      <div className="iop-preview" title="심볼 대신 적은 칸으로 만든 결선 텍스트">
        <span>결선</span>{wiringText({ ...f, device: String(f.device).toUpperCase() }) || '주소를 입력하면 여기에 결선이 텍스트로 보입니다.'}
      </div>

      <div className="ui-form-section">기본</div>
      <div className="iop-grid">
        <Field label="주소 *">{txt('device', 'X0F, Y40, M110')}</Field>
        <Field label="구분 *">
          <select value={f.io_kind} onChange={set('io_kind')}>
            {KINDS.map((k) => <option key={k.v} value={k.v}>{k.label}</option>)}
          </select>
        </Field>
        <Field label="순서">{<input type="number" value={f.sort_order} onChange={set('sort_order')} placeholder="비우면 맨 뒤" />}</Field>
        <Field label="신호명" wide hint={row?.ladder_comment ? `비우면 래더 코멘트 "${row.ladder_comment}"를 씁니다.` : '비우면 래더 코멘트를 씁니다.'}>
          {txt('signal_name', '예: 3존 과온방지')}
        </Field>
      </div>

      {m ? (
        <>
          <div className="ui-form-section">X/Y 연결 (한 단계만)</div>
          <div className="iop-grid">
            <Field label="연결된 X/Y" wide hint="쉼표로 구분 — 예: X0F, X10">{txt('linked_devices', 'X0F, X10')}</Field>
            <Field label="방향">
              <select value={f.link_dir} onChange={set('link_dir')}>
                <option value="">-</option>
                <option value="IN">IN — X를 받아 만듦</option>
                <option value="OUT">OUT — Y를 켬</option>
                <option value="BOTH">BOTH — 둘 다</option>
              </select>
            </Field>
          </div>
        </>
      ) : (
        <>
          <div className="ui-form-section">현장 기기</div>
          <div className="iop-grid">
            <Field label="기기명">{txt('device_name', out ? '예: 히터 SSR-3' : '예: 비상정지 릴레이 EMR-01')}</Field>
            <Field label="기기 타입">{txt('device_type', out ? '릴레이, SSR, 솔레노이드…' : '광전센서 PNP, 푸시버튼…')}</Field>
            <Field label="위치">{txt('location', '예: 제어반 A 도어')}</Field>
            <Field label="접점">
              <select value={f.contact_type} onChange={set('contact_type')}>
                <option value="">-</option><option value="NO">NO (a접점)</option><option value="NC">NC (b접점)</option>
              </select>
            </Field>
            <Field label="정상 운전 시">
              <select value={f.normal_state} onChange={set('normal_state')}>
                <option value="">모름</option><option value="ON">ON</option><option value="OFF">OFF</option>
              </select>
            </Field>
            <Field label="전압">{txt('voltage', 'DC24V')}</Field>
          </div>

          <div className="ui-form-section">배선</div>
          <div className="iop-grid">
            <Field label="슬롯/국">{txt('slot_no', '슬롯0, CC-Link 1국')}</Field>
            <Field label="모듈">{txt('module_name', 'QX41')}</Field>
            <Field label="채널/핀">{txt('channel', 'B19')}</Field>
            <Field label="단자">{txt('terminal_no', 'TB-I0-3')}</Field>
            <Field label="전선번호">{txt('cable_no', 'W12')}</Field>
            <Field label="COM 그룹" hint="같은 커먼을 쓰는 점끼리 같은 값">{txt('com_group', 'COM0')}</Field>
            <Field label="전원 그룹" hint="같은 SMPS 등">{txt('power_group', 'P24/N24 (SMPS-1)')}</Field>
            {out && <Field label="출력 경로" wide>{txt('output_path', '릴레이 CR-3 → 히터 차단기 MCB-5 → 히터')}</Field>}
          </div>

          <div className="ui-form-section">점검</div>
          <Field label="점검 메모" hint="챗봇이 현장 점검 순서로 그대로 보여줍니다.">
            <textarea rows={3} value={f.check_note} onChange={set('check_note')} placeholder="① 카드 LED 확인 ② 단자 ↔ COM 사이 DC24V 측정 ③ 센서 감지 확인" />
          </Field>
        </>
      )}

      <label className="iop-check">
        <input type="checkbox" checked={!!Number(f.is_sample)} onChange={set('is_sample')} />
        예시 데이터 (실제 도면 값이 아님 — 챗봇 답변에 "예시"로 표시)
      </label>
    </Modal>
  );
}

function ImportModal({ open, plcId, onClose, onDone }) {
  const toast = useToast();
  const grid = useRef(null);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open || !plcId) return;
    setLoading(true);
    plcApi.ioCandidates(plcId)
      .then((d) => setRows(d ?? []))
      .catch((e) => toast.error(getErrorMessage(e)))
      .finally(() => setLoading(false));
  }, [open, plcId, toast]);

  const columns = useMemo(() => [
    { title: '주소', field: 'device', width: 110 },
    { title: '구분', field: 'device', width: 100, formatter: (c) => (String(c.getValue()).startsWith('X') ? '입력' : '출력') },
    { title: '래더 코멘트', field: 'comment', widthGrow: 1, formatter: (c) => c.getValue() || '-' },
  ], []);

  const add = async (all) => {
    const devices = (all ? rows : grid.current?.getSelectedData() ?? []).map((r) => r.device);
    if (!devices.length) { toast.info('추가할 주소를 골라주세요.'); return; }
    setBusy(true);
    try {
      const n = await plcApi.ioImport(plcId, devices);
      toast.success(`${n}개를 추가했습니다. 기기·단자 등은 행을 눌러 채워주세요.`);
      onDone();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title="래더에서 가져오기 — 아직 등록 안 된 X/Y"
      onClose={onClose}
      busy={busy}
      width={620}
      footer={(
        <>
          <button type="button" className="ui-btn" onClick={onClose} disabled={busy}>닫기</button>
          <button type="button" className="ui-btn" onClick={() => add(true)} disabled={busy || !rows.length}>전체 추가 ({rows.length})</button>
          <button type="button" className="ui-btn ui-btn-primary" onClick={() => add(false)} disabled={busy}>선택 추가</button>
        </>
      )}
    >
      <div className="iop-note">래더 조건·출력에 나오는 X/Y 중 I/O 마스터에 없는 주소입니다. 주소와 구분만 들어가고, 신호명은 래더 코멘트를 씁니다.</div>
      <div className="iop-import-grid">
        <DataGrid ref={grid} columns={columns} data={rows} loading={loading} selectable index="device"
          placeholder="래더의 X/Y가 모두 등록돼 있습니다." />
      </div>
    </Modal>
  );
}

export default function PlcIoPointPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const grid = useRef(null);
  const [plcId, setPlcId] = useState(null);
  const [kind, setKind] = useState('');
  const [search, setSearch] = useState('');
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [edit, setEdit] = useState(null);       // null | {} (새로) | row
  const [importOpen, setImportOpen] = useState(false);
  const seq = useRef(0);

  const load = useStableCallback(async () => {
    if (!plcId) return;
    const s = ++seq.current;
    setLoading(true);
    try {
      const d = await plcApi.ioList({ plcId, ioKind: kind || undefined, searchVal: search.trim() || undefined });
      if (s === seq.current) setRows((d ?? []).map((r) => ({ ...r, _wiring: wiringText(r) })));
    } catch (e) {
      if (s === seq.current) toast.error(getErrorMessage(e));
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });
  useEffect(() => { load(); }, [plcId, kind, load]);

  const sampleCount = rows.filter((r) => Number(r.is_sample)).length;

  const removeSelected = async () => {
    const sel = grid.current?.getSelectedData() ?? [];
    if (!sel.length) { toast.info('삭제할 행을 체크해주세요.'); return; }
    if (!(await confirm({ title: 'I/O 삭제', message: `${sel.length}개 행을 삭제하시겠습니까? (${sel.slice(0, 5).map((r) => r.device).join(', ')}${sel.length > 5 ? ' …' : ''})`, confirmText: '삭제', danger: true }))) return;
    try {
      const n = await plcApi.ioDelete(plcId, sel.map((r) => r.device));
      toast.success(`${n}개 삭제했습니다.`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const clearSample = async () => {
    if (!(await confirm({ title: '예시 표시 해제', message: `예시 데이터로 표시된 ${sampleCount}개 행을 실제 값으로 바꿉니다. 실제 도면 값으로 모두 고친 뒤에만 해제하세요.`, confirmText: '해제' }))) return;
    try {
      const n = await plcApi.ioClearSample(plcId);
      toast.success(`${n}개 행의 예시 표시를 해제했습니다.`);
      load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const columns = useMemo(() => [
    { title: '주소', field: 'device', width: 90, frozen: true, cssClass: 'iop-addr' },
    { title: '구분', field: 'io_kind', width: 110, formatter: (c) => KIND_LABEL[c.getValue()] || c.getValue() },
    {
      title: '신호명', field: 'signal_name', width: 200,
      formatter: (c) => {
        const r = c.getRow().getData();
        if (r.signal_name) return r.signal_name;
        const s = document.createElement('span');
        s.className = 'iop-dim';
        s.title = '신호명이 비어 래더 코멘트를 씁니다';
        s.textContent = r.ladder_comment || '-';
        return s;
      },
    },
    { title: '기기명', field: 'device_name', width: 170, formatter: (c) => c.getValue() || '' },
    { title: '단자', field: 'terminal_no', width: 100, formatter: (c) => c.getValue() || '' },
    { title: 'COM', field: 'com_group', width: 80, formatter: (c) => c.getValue() || '' },
    { title: '결선 (텍스트)', field: '_wiring', minWidth: 320, widthGrow: 2, tooltip: true },
    {
      title: '예시', field: 'is_sample', width: 70, hozAlign: 'center',
      formatter: (c) => {
        if (!Number(c.getValue())) return '';
        const s = document.createElement('span');
        s.className = 'iop-badge';
        s.textContent = '예시';
        return s;
      },
    },
  ], []);

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            I/O도면의 내용을 표로 관리합니다. 챗봇은 래더 진단에서 막고 있는 X/Y를 여기서 찾아
            기기·단자·COM·전원·점검 메모를 함께 답합니다. M(내부 릴레이)은 X/Y와 바로 연결된 것만 적고, 나머지는 래더 코멘트로 설명합니다.
          </>
        )}
        actions={(
          <button type="button" className="ui-btn" onClick={load}><IconRefresh size={15} />새로고침</button>
        )}
      />

      <div className="ui-filter-bar iop-bar">
        <label>PLC</label>
        <PlcSelect value={plcId} onChange={setPlcId} style={{ minWidth: 240 }} />
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">구분 전체</option>
          {KINDS.map((k) => <option key={k.v} value={k.v}>{k.label}</option>)}
        </select>
        <input
          type="text"
          placeholder="주소·신호명·기기명·단자·COM"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) load(); }}
          style={{ width: 220 }}
        />
        <button type="button" className="ui-btn" onClick={load}>조회</button>
        <span className="iop-spacer" />
        <button type="button" className="ui-btn" onClick={() => setImportOpen(true)} disabled={!plcId}>
          <IconDownload size={15} />래더에서 가져오기
        </button>
        <button type="button" className="ui-btn ui-btn-primary" onClick={() => setEdit({})} disabled={!plcId}>
          <IconPlus size={15} />추가
        </button>
        <button type="button" className="ui-btn ui-btn-outline-red" onClick={removeSelected} disabled={!plcId}>
          <IconTrash size={15} />선택 삭제
        </button>
      </div>

      {sampleCount > 0 && (
        <div className="iop-sample-bar">
          이 PLC의 {sampleCount}개 행은 <b>예시 데이터</b>입니다(실제 도면 아님). 챗봇 답변에도 "예시"로 표시됩니다.
          <button type="button" className="ui-btn ui-btn-sm" onClick={clearSample}>예시 표시 해제</button>
        </div>
      )}

      <Panel title="I/O 목록" count={rows.length}>
        <DataGrid
          ref={grid}
          columns={columns}
          data={rows}
          loading={loading}
          selectable
          index="device"
          placeholder="등록된 I/O가 없습니다. '래더에서 가져오기'로 X/Y를 불러오거나 '추가'를 누르세요."
          onRowDblClick={(r) => setEdit(r)}
        />
      </Panel>
      <div className="iop-foot">행을 더블클릭하면 수정합니다.</div>

      <EditModal
        open={!!edit}
        row={edit}
        plcId={plcId}
        onClose={() => setEdit(null)}
        onSaved={() => { setEdit(null); load(); }}
      />
      <ImportModal
        open={importOpen}
        plcId={plcId}
        onClose={() => setImportOpen(false)}
        onDone={() => { setImportOpen(false); load(); }}
      />
    </Page>
  );
}
