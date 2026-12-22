import { useEffect, useMemo, useRef, useState } from 'react';
import { IconPlus, IconRefresh } from '@tabler/icons-react';
import aiModelApi from '../../api/bot/aiModelApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal from '../../components/common/Modal';
import { Page, PageHeader } from '../../components/common/PageLayout';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useStableCallback from '../../hooks/useStableCallback';
import './AiAlarmAddrPage.css';

/**
 * 추론모델관리 › 알람별 지표 주소 (2026-12-22 사용자 요청)
 *   "격리, 랜덤, 부스팅의 알람별 판단의 지표가 되는 주소들을 지정하는 화면"
 *   알람(PLC + 알람 코일) 하나에 지표 주소 목록 1벌 — 세 알고리즘이 같이 쓴다. 이번에는 지정·저장까지(모델 연결은 다음 단계).
 *
 *   왼쪽: 수집기 PLC 의 알람 신호(알람 예상 규칙 화면과 같은 기준) · 오른쪽: 지정한 주소 표(집계 방식·구간·메모)
 *   [주소 추가] — 수집기에 등록된 태그(워드·비트)에서 고른다. 주소를 직접 적지 않는다.
 * 검증·저장은 서버(Python app/core/ai_alarm_feature.py)가 다시 한다. 입력 오류는 행 옆에 보인다.
 * ⚠️ 그라데이션·그림자·애니메이션·장식 아이콘 없음(요청서 8번).
 */

const KIND_NAME = { WORD: '워드', BIT: '비트' };
const toRow = (r) => ({ address: r.address, kind: r.kind, comment: r.comment || '', aggMethod: r.aggMethod, aggWindow: r.aggWindow, note: r.note || '' });

export default function AiAlarmAddrPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const [meta, setMeta] = useState({ items: [], methods: { WORD: [], BIT: [] }, windows: [], maxItems: 30 });
  const [plcCode, setPlcCode] = useState('');
  const [alarms, setAlarms] = useState({ items: [], setCount: 0 });
  const [listErr, setListErr] = useState('');
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');
  const [view, setView] = useState('all');
  const [sel, setSel] = useState(null);
  const [rows, setRows] = useState([]);          // 편집 중인 지표 주소
  const [origin, setOrigin] = useState('[]');    // 불러온 그대로(바뀜 확인용)
  const [audits, setAudits] = useState([]);
  const [saved, setSaved] = useState({ by: null, at: null });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [picker, setPicker] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    aiModelApi.alarmAddrPlcs()
      .then((d) => {
        setMeta({ items: d?.items ?? [], methods: d?.methods ?? { WORD: [], BIT: [] }, windows: d?.windows ?? [],
          maxItems: d?.maxItems ?? 30, defaultMethod: d?.defaultMethod ?? {}, defaultWindow: d?.defaultWindow ?? '1H' });
        if (d?.items?.length) setPlcCode((c) => c || d.items[0].plcCode);
      })
      .catch((e) => toast.error(getErrorMessage(e)));
  }, [toast]);

  const loadAlarms = useStableCallback(async () => {
    if (!plcCode) return;
    const s = ++seq.current;
    setLoading(true);
    try {
      const d = await aiModelApi.alarmAddrAlarms(plcCode);
      if (s === seq.current) { setAlarms({ items: d?.items ?? [], setCount: d?.setCount ?? 0 }); setListErr(''); }
    } catch (e) {
      if (s === seq.current) { setAlarms({ items: [], setCount: 0 }); setListErr(getErrorMessage(e)); }
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });
  useEffect(() => { setSel(null); setRows([]); setOrigin('[]'); loadAlarms(); }, [plcCode, loadAlarms]);

  const shown = useMemo(() => {
    const q = search.trim().toUpperCase();
    return alarms.items.filter((r) => {
      if (view === 'set' && !r.count) return false;
      if (view === 'unset' && r.count) return false;
      return !q || `${r.device} ${r.comment || ''}`.toUpperCase().includes(q);
    });
  }, [alarms.items, search, view]);

  const dirty = JSON.stringify(rows) !== origin;
  const current = alarms.items.find((a) => a.device === sel) || null;

  const openAlarm = async (a) => {
    if (a.device === sel) return;
    if (dirty && !(await confirm('저장하지 않은 변경이 있습니다. 다른 알람으로 옮길까요?'))) return;
    setSel(a.device);
    setErrors({});
    setRows([]);
    try {
      const d = await aiModelApi.alarmAddrDetail(plcCode, a.device);
      const items = (d?.items ?? []).map(toRow);
      setRows(items);
      setOrigin(JSON.stringify(items));
      setAudits(d?.audits ?? []);
      setSaved({ by: d?.updatedBy, at: d?.updatedAt });
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const changePlc = async (code) => {
    if (dirty && !(await confirm('저장하지 않은 변경이 있습니다. PLC를 바꿀까요?'))) return;
    setPlcCode(code);
  };

  const setRow = (i, k) => (e) => {
    const v = e.target.value;
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
    setErrors((er) => { const n = { ...er }; delete n[`items.${i}.${k}`]; return n; });
  };
  const removeRow = (i) => { setRows((rs) => rs.filter((_, j) => j !== i)); setErrors({}); };
  const move = (i, d) => setRows((rs) => {
    const j = i + d;
    if (j < 0 || j >= rs.length) return rs;
    const n = [...rs]; [n[i], n[j]] = [n[j], n[i]]; return n;
  });

  const addTags = (tags) => {
    const room = meta.maxItems - rows.length;
    if (tags.length > room) toast.info(`알람 하나에 ${meta.maxItems}개까지라 ${room}개만 넣었습니다.`);
    setRows((rs) => [...rs, ...tags.slice(0, Math.max(0, room)).map((t) => ({
      address: t.address, kind: t.kind, comment: t.comment || '',
      aggMethod: meta.defaultMethod?.[t.kind] || (t.kind === 'BIT' ? 'ON_RATIO' : 'MEAN'),
      aggWindow: meta.defaultWindow || '1H', note: '',
    }))]);
    setPicker(false);
  };

  /** 화면에서 먼저 보는 것(서버가 다시 본다): 같은 주소·방식·구간 중복 */
  const check = () => {
    const er = {}; const seen = new Set();
    rows.forEach((r, i) => {
      const k = `${r.address}|${r.aggMethod}|${r.aggWindow}`;
      if (seen.has(k)) er[`items.${i}.address`] = '같은 주소·집계 방식·구간이 이미 있습니다.';
      seen.add(k);
      if ((r.note || '').length > 200) er[`items.${i}.note`] = '메모는 200자 이하로 입력하세요.';
    });
    return er;
  };

  const save = async () => {
    const er = check();
    setErrors(er);
    if (Object.keys(er).length) { toast.error('입력값을 확인하세요.'); return; }
    setBusy(true);
    try {
      const d = await aiModelApi.alarmAddrSave({
        plcCode, alarmTag: sel,
        items: rows.map((r) => ({ address: r.address, aggMethod: r.aggMethod, aggWindow: r.aggWindow, note: r.note })),
      });
      const items = (d?.items ?? []).map(toRow);
      setRows(items);
      setOrigin(JSON.stringify(items));
      setAudits(d?.audits ?? []);
      setSaved({ by: d?.updatedBy, at: d?.updatedAt });
      toast.success(d?.summary && d.summary !== '변경 없음' ? `저장했습니다. ${d.summary}` : '저장했습니다.');
      setAlarms((al) => {
        const next = al.items.map((a) => (a.device === sel ? { ...a, count: items.length } : a));
        return { items: next, setCount: next.filter((a) => a.count).length };
      });
    } catch (e) {
      const f = e?.data?.fields;
      if (f && typeof f === 'object') setErrors(f);
      toast.error(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const revert = () => { setRows(JSON.parse(origin)); setErrors({}); };
  const plc = meta.items.find((p) => p.plcCode === plcCode);

  return (
    <Page>
      <PageHeader
        desc={(
          <>
            알람마다 <b>판단에 쓸 주소(지표)</b>를 정합니다. 여기서 정한 주소 목록은 <b>격리·랜덤·부스팅 모델이 같이</b> 씁니다
            (모델 연결은 다음 단계). 주소는 수집기에 등록된 태그에서만 고르고, 알람 자기 주소는 고를 수 없습니다.
          </>
        )}
        actions={<button type="button" className="ui-btn" onClick={loadAlarms} disabled={!plcCode}><IconRefresh size={15} />새로고침</button>}
      />

      <div className="ui-filter-bar aa-bar">
        <label htmlFor="aa-plc">PLC</label>
        <select id="aa-plc" value={plcCode} onChange={(e) => changePlc(e.target.value)} style={{ minWidth: 240 }}>
          {!meta.items.length && <option value="">등록된 PLC 없음</option>}
          {meta.items.map((p) => (
            <option key={p.plcCode} value={p.plcCode}>{p.plcName} ({p.plcCode})</option>
          ))}
        </select>
        <select value={view} onChange={(e) => setView(e.target.value)} aria-label="보기">
          <option value="all">알람 전체</option>
          <option value="set">지정한 알람</option>
          <option value="unset">지정 안 한 알람</option>
        </select>
        <input type="text" placeholder="주소·이름" value={search} onChange={(e) => setSearch(e.target.value)} style={{ width: 180 }} />
        <span className="aa-count">알람 {alarms.items.length}개 · 지정 {alarms.setCount}개</span>
      </div>

      <div className="aa-body">
        <div className="aa-card aa-list">
          <div className="aa-card-h">알람 신호 <span className="aa-sub">({shown.length})</span></div>
          <div className="aa-scroll">
            <table className="aa-table">
              <thead><tr><th style={{ width: 70 }}>주소</th><th>이름</th><th style={{ width: 52 }}>지표</th></tr></thead>
              <tbody>
                {loading && <tr><td colSpan={3} className="aa-empty">불러오는 중…</td></tr>}
                {!loading && !shown.length && <tr><td colSpan={3} className="aa-empty">{listErr || (plcCode ? '알람 신호가 없습니다.' : 'PLC를 골라주세요.')}</td></tr>}
                {!loading && shown.map((a) => (
                  <tr key={a.device} className={`${a.device === sel ? 'is-sel' : ''} ${a.missing ? 'is-missing' : ''}`} onClick={() => openAlarm(a)}>
                    <td className="aa-addr">{a.device}</td>
                    <td className="aa-ell" title={a.comment || ''}>{a.missing ? '지금 알람 목록에 없음' : (a.comment || '(코멘트 없음)')}</td>
                    <td className="aa-c">{a.count || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="aa-card aa-detail">
          {!current && <div className="aa-empty aa-pad">왼쪽에서 알람을 고르면 지표 주소를 정할 수 있습니다.</div>}
          {current && (
            <>
              <div className="aa-card-h">
                {current.label}
                <span className="aa-sub"> · {plc?.plcName || plcCode} · 지표 {rows.length}/{meta.maxItems}</span>
                {dirty && <span className="aa-dirty">저장 안 됨</span>}
              </div>
              <div className="aa-pad">
                {current.missing && <div className="aa-note">이 알람은 지금 수집기 알람 목록에 없습니다. 저장할 수 없고, 지정한 주소를 확인만 할 수 있습니다.</div>}
                <div className="aa-tools">
                  <button type="button" className="ui-btn" onClick={() => setPicker(true)} disabled={current.missing || rows.length >= meta.maxItems}>
                    <IconPlus size={15} />주소 추가
                  </button>
                  <span className="aa-sub">워드는 평균·변동폭·기울기·최댓값·최솟값, 비트는 ON 비율·변화 횟수로 집계합니다. 같은 주소를 방식·구간을 달리해 여러 번 넣을 수 있습니다.</span>
                </div>
                <table className="aa-table aa-edit">
                  <thead>
                    <tr>
                      <th style={{ width: 44 }}>순서</th><th style={{ width: 70 }}>주소</th><th>이름</th><th style={{ width: 52 }}>종류</th>
                      <th style={{ width: 96 }}>집계 방식</th><th style={{ width: 86 }}>집계 구간</th><th style={{ width: 150 }}>메모</th><th style={{ width: 140 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {!rows.length && <tr><td colSpan={8} className="aa-empty">지정한 주소가 없습니다. [주소 추가]로 고르세요.</td></tr>}
                    {rows.map((r, i) => {
                      const eAddr = errors[`items.${i}.address`]; const eM = errors[`items.${i}.aggMethod`];
                      const eW = errors[`items.${i}.aggWindow`]; const eN = errors[`items.${i}.note`];
                      return (
                        <tr key={`${r.address}-${i}`} className={eAddr || eM || eW || eN ? 'is-err' : ''}>
                          <td className="aa-c">{i + 1}</td>
                          <td className="aa-addr">{r.address}</td>
                          <td>
                            <span className="aa-name" title={r.comment || ''}>{r.comment || '(코멘트 없음)'}</span>
                            {eAddr && <div className="aa-err">{eAddr}</div>}
                          </td>
                          <td className="aa-c">{KIND_NAME[r.kind] || r.kind}</td>
                          <td>
                            <select value={r.aggMethod} onChange={setRow(i, 'aggMethod')} disabled={current.missing}>
                              {(meta.methods[r.kind] ?? []).map((m) => <option key={m.code} value={m.code}>{m.name}</option>)}
                            </select>
                            {eM && <div className="aa-err">{eM}</div>}
                          </td>
                          <td>
                            <select value={r.aggWindow} onChange={setRow(i, 'aggWindow')} disabled={current.missing}>
                              {meta.windows.map((w) => <option key={w.code} value={w.code}>{w.name}</option>)}
                            </select>
                            {eW && <div className="aa-err">{eW}</div>}
                          </td>
                          <td>
                            <input value={r.note} onChange={setRow(i, 'note')} maxLength={200} disabled={current.missing} placeholder="확인한 내용 등" />
                            {eN && <div className="aa-err">{eN}</div>}
                          </td>
                          <td className="aa-c aa-rowbtn">
                            <button type="button" className="ui-btn ui-btn-sm" onClick={() => move(i, -1)} disabled={i === 0 || current.missing} aria-label="위로">위</button>
                            <button type="button" className="ui-btn ui-btn-sm" onClick={() => move(i, 1)} disabled={i === rows.length - 1 || current.missing} aria-label="아래로">아래</button>
                            <button type="button" className="ui-btn ui-btn-sm" onClick={() => removeRow(i)} disabled={current.missing}>빼기</button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {errors.items && <div className="aa-err">{errors.items}</div>}
                {errors.alarmTag && <div className="aa-err">{errors.alarmTag}</div>}
                <div className="aa-actions">
                  <span className="aa-sub">{saved.at ? `마지막 저장 ${saved.at}${saved.by ? ` · ${saved.by}` : ''}` : '아직 저장한 적 없음'}</span>
                  <span className="aa-spacer" />
                  <button type="button" className="ui-btn" onClick={revert} disabled={!dirty || busy}>되돌리기</button>
                  <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={!dirty || busy || current.missing}>저장</button>
                </div>

                <div className="aa-sec">변경 이력</div>
                <table className="aa-table">
                  <thead><tr><th style={{ width: 150 }}>일시</th><th style={{ width: 100 }}>변경자</th><th>내용</th></tr></thead>
                  <tbody>
                    {!audits.length && <tr><td colSpan={3} className="aa-empty">이력이 없습니다.</td></tr>}
                    {audits.map((a, i) => (
                      <tr key={i}><td className="aa-c">{a.changedAt}</td><td className="aa-c">{a.changedBy || '-'}</td><td>{a.summary}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      </div>

      {picker && current && (
        <TagPicker plcCode={plcCode} alarm={current.device} taken={rows} onClose={() => setPicker(false)} onPick={addTags} />
      )}
    </Page>
  );
}

/** 주소 고르기 — 수집기 태그(워드·비트) + 래더 코멘트. 알람 자기 주소는 고를 수 없다 */
function TagPicker({ plcCode, alarm, taken, onClose, onPick }) {
  const toast = useToast();
  const [kind, setKind] = useState('');
  const [q, setQ] = useState('');
  const [data, setData] = useState({ items: [], total: 0, truncated: false });
  const [loading, setLoading] = useState(false);
  const [checked, setChecked] = useState({});
  const seq = useRef(0);

  const load = useStableCallback(async () => {
    const s = ++seq.current;
    setLoading(true);
    try {
      const d = await aiModelApi.alarmAddrTags(plcCode, { q: q.trim() || undefined, kind: kind || undefined });
      if (s === seq.current) setData({ items: d?.items ?? [], total: d?.total ?? 0, truncated: !!d?.truncated });
    } catch (e) {
      if (s === seq.current) toast.error(getErrorMessage(e));
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });
  useEffect(() => { load(); }, [kind, load]);

  const usedAddr = new Set(taken.map((t) => t.address));
  const picked = data.items.filter((t) => checked[t.address]);
  const toggle = (t) => setChecked((c) => ({ ...c, [t.address]: !c[t.address] }));

  return (
    <Modal open title="지표 주소 고르기" onClose={onClose} width={760}
      footer={<button type="button" className="ui-btn ui-btn-primary" onClick={() => onPick(picked)} disabled={!picked.length}>{picked.length ? `${picked.length}개 넣기` : '넣기'}</button>}>
      <div className="aa-pick-bar">
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="종류">
          <option value="">워드 + 비트</option>
          <option value="WORD">워드</option>
          <option value="BIT">비트</option>
        </select>
        <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') load(); }} placeholder="주소·이름·설명" style={{ width: 220 }} />
        <button type="button" className="ui-btn" onClick={load}>찾기</button>
        <span className="aa-sub">수집기 태그 {data.total}개{data.truncated ? ` 중 ${data.items.length}개 표시 — 검색으로 좁히세요` : ''}</span>
      </div>
      <div className="aa-pick-scroll">
        <table className="aa-table">
          <thead><tr><th style={{ width: 36 }} /><th style={{ width: 80 }}>주소</th><th style={{ width: 52 }}>종류</th><th>이름</th><th style={{ width: 160 }}>설명</th></tr></thead>
          <tbody>
            {loading && <tr><td colSpan={5} className="aa-empty">불러오는 중…</td></tr>}
            {!loading && !data.items.length && <tr><td colSpan={5} className="aa-empty">고를 수 있는 주소가 없습니다. 수집기에서 태그를 먼저 등록하세요.</td></tr>}
            {!loading && data.items.map((t) => {
              const self = t.address === alarm;
              return (
                <tr key={t.address} className={self ? 'is-off' : ''} onClick={() => !self && toggle(t)}>
                  <td className="aa-c"><input type="checkbox" checked={!!checked[t.address]} disabled={self} onChange={() => toggle(t)} onClick={(e) => e.stopPropagation()} aria-label={`${t.address} 선택`} /></td>
                  <td className="aa-addr">{t.address}</td>
                  <td className="aa-c">{KIND_NAME[t.kind]}</td>
                  <td>
                    {t.comment || <span className="aa-sub">(코멘트 없음)</span>}
                    {self && <span className="aa-sub"> · 이 알람 자신</span>}
                    {!self && t.isAlarm && <span className="aa-sub"> · 다른 알람</span>}
                    {!self && usedAddr.has(t.address) && <span className="aa-sub"> · 이미 넣음</span>}
                  </td>
                  <td className="aa-ell" title={t.description || ''}>{t.description || ''}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="aa-sub aa-pick-note">선택 {picked.length}개 — 넣은 뒤 표에서 집계 방식·구간을 고르세요.</div>
    </Modal>
  );
}
