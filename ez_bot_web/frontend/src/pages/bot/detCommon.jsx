import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import detApi, { LEVEL_NAME, fmtNum } from '../../api/bot/detApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal from '../../components/common/Modal';
import { useToast } from '../../components/common/Toast';
import useStableCallback from '../../hooks/useStableCallback';

/**
 * 감지 모델 화면 공통 (2026-12-23) — 단계 글자, 주소 고르기, 점수 분포 표.
 * ⚠️ 색은 단계 구분에만 최소한으로, 색만으로 구분하지 않고 글자로도 쓴다(요청서 5번). 그래프·애니메이션 없음.
 */

export function LevelText({ level }) {
  if (!level) return <span className="det-lv">-</span>;
  return <span className={`det-lv det-lv-${level}`}>{LEVEL_NAME[level] || level}</span>;
}

/** 12-24 명명 규칙 — 라벨 옆 ? 도움말. 마우스를 올리면 열리고, 누르면 고정(다시 누르거나 바깥을 누르면 닫힘). 효과 없음 */
export function HelpTip({ text, label = '설명' }) {
  const [pos, setPos] = useState(null);
  const [pinned, setPinned] = useState(false);
  const btn = useRef(null);
  const pop = useRef(null);
  useEffect(() => {
    if (!pinned) return undefined;
    const off = (ev) => {
      if (btn.current?.contains(ev.target) || pop.current?.contains(ev.target)) return;
      setPinned(false); setPos(null);
    };
    document.addEventListener('mousedown', off);
    return () => document.removeEventListener('mousedown', off);
  }, [pinned]);
  const place = () => {
    const r = btn.current.getBoundingClientRect();
    setPos({ top: r.bottom + 4, left: Math.max(8, Math.min(r.left, window.innerWidth - 336)) });
  };
  if (!text) return null;
  return (
    <>
      <button type="button" ref={btn} className="det-help-btn det-help-sm" aria-label={`${label} 도움말`} aria-expanded={!!pos}
        onMouseEnter={() => { if (!pinned) place(); }} onMouseLeave={() => { if (!pinned) setPos(null); }}
        onClick={(ev) => { ev.preventDefault(); ev.stopPropagation(); if (pinned) { setPinned(false); setPos(null); } else { setPinned(true); place(); } }}>?</button>
      {pos && createPortal(
        <div ref={pop} className="det-help-pop det-help-tip" role="note" style={{ top: pos.top, left: pos.left }}>
          {String(text).split('\n').map((l) => <div key={l}>{l}</div>)}
        </div>,
        document.body,
      )}
    </>
  );
}

/** 라벨 + ? (det-f 첫 칸). req 면 * */
export function Lab({ text, help, req = false }) {
  return <span className="det-lab">{text}{req ? ' *' : ''}<HelpTip text={help} label={text} /></span>;
}

const KIND_NAME = { WORD: '워드', BIT: '비트', ALARM: '알람', DB: 'DB' };
export { KIND_NAME };

/** 수집기 태그 고르기 — multi 면 두 칸, 아니면 한 개. kind 를 주면 그 종류만
 *  12-23 사용자 요청: 두 칸 = 지표 주소 1 : 연관 주소 N.
 *   왼쪽 — 래더 OUT·SET·RST 코일 비트(알람 제외)에서 1개만 고른다(다시 고르면 바뀐다).
 *   오른쪽 — 그 주소를 켜고 끄는 래더 조건 주소 + 직접 추가(OUT·SET·RST 코일이 아닌 비트·워드). 여러 개 체크. */
export function TagPicker({ plcCode, kind, kinds, multi = false, title = '주소 설정', onClose, onPick }) {
  const toast = useToast();
  const allowed = kinds || (kind ? [kind] : ['WORD', 'BIT']);
  const [k, setK] = useState(allowed.length === 1 ? allowed[0] : '');
  const [q, setQ] = useState('');
  const [data, setData] = useState({ items: [], total: 0, truncated: false });
  const [loading, setLoading] = useState(false);
  const [main, setMain] = useState(null);             // 왼쪽 지표 주소 1개
  const [rel, setRel] = useState(null);               // 래더 연관 주소
  const [extra, setExtra] = useState([]);             // 직접 추가한 연관 주소
  const [checked, setChecked] = useState({});        // 오른쪽 체크 — 주소 → 태그
  const [aq, setAq] = useState('');
  const [found, setFound] = useState(null);           // 직접 추가 검색 결과
  const seq = useRef(0);
  const relSeq = useRef(0);

  const load = useStableCallback(async () => {
    const s = ++seq.current;
    setLoading(true);
    try {
      const d = await detApi.tags(plcCode, { q: q.trim() || undefined, kind: multi ? 'COIL' : (k || undefined) });
      const items = (d?.items ?? []).filter((t) => allowed.includes(t.kind));
      if (s === seq.current) setData({ items, total: d?.total ?? 0, truncated: !!d?.truncated });
    } catch (e) {
      if (s === seq.current) toast.error(getErrorMessage(e));
    } finally {
      if (s === seq.current) setLoading(false);
    }
  });
  useEffect(() => { load(); }, [k, load]);

  const chooseMain = async (t) => {
    if (!multi) { onPick([t]); return; }
    if (main?.address === t.address) return;
    setMain(t);
    setRel(null);
    setExtra([]);
    setChecked({});
    setFound(null);
    const s = ++relSeq.current;
    try {
      const d = await detApi.related(plcCode, t.address);
      if (s === relSeq.current) setRel({ ...d, items: (d?.items ?? []).filter((x) => allowed.includes(x.kind)) });
    } catch (e) {
      if (s === relSeq.current) { setRel({ items: [], skipped: 0, ladder: false }); toast.error(getErrorMessage(e)); }
    }
  };
  const toggle = (t) => setChecked((c) => {
    const n = { ...c };
    if (n[t.address]) delete n[t.address]; else n[t.address] = t;
    return n;
  });
  const rightRows = [...(rel?.items ?? []), ...extra];
  const inRight = (a) => a === main?.address || rightRows.some((x) => x.address === a);
  const searchAdd = async () => {
    if (!main) return;
    try {
      const d = await detApi.tags(plcCode, { q: aq.trim() || undefined, kind: 'PLAIN' });
      setFound({ items: (d?.items ?? []).filter((t) => allowed.includes(t.kind)).slice(0, 50), total: d?.total ?? 0 });
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };
  const addExtra = (t) => {
    if (inRight(t.address)) return;
    const x = { ...t, how: '직접 추가', outputs: '-' };
    setExtra((v) => [...v, x]);
    setChecked((c) => ({ ...c, [t.address]: x }));
  };
  const picked = Object.values(checked);
  const allOn = rightRows.length > 0 && rightRows.every((x) => checked[x.address]);
  const someOn = rightRows.some((x) => checked[x.address]);
  const setAll = (on) => setChecked(() => {
    const n = {};
    if (on) rightRows.forEach((x) => { n[x.address] = x; });
    return n;
  });

  const left = (
    <div className="det-pick-scroll">
      <table className="det-table">
        <thead><tr>{multi && <th style={{ width: 34 }} />}<th style={{ width: 76 }}>주소</th><th style={{ width: 46 }}>종류</th><th>이름</th>
          {multi ? <th style={{ width: 96 }} title="래더에서 이 비트를 켜고 끄는 출력 명령">출력</th> : <th style={{ width: 180 }}>설명</th>}</tr></thead>
        <tbody>
          {loading && <tr><td colSpan={5} className="det-empty">불러오는 중…</td></tr>}
          {!loading && !data.items.length && <tr><td colSpan={5} className="det-empty">{multi ? '래더에 OUT·SET·RST 코일로 쓰인 수집 비트가 없습니다(알람 제외).' : '고를 수 있는 주소가 없습니다.'}</td></tr>}
          {!loading && data.items.map((t) => (
            <tr key={t.address} className={`det-click${main?.address === t.address ? ' is-cur' : ''}`} onClick={() => chooseMain(t)}>
              {multi && <td className="c"><input type="radio" name="det-main" checked={main?.address === t.address} onChange={() => chooseMain(t)} onClick={(e) => e.stopPropagation()} aria-label={`${t.address} 지표 주소로`} /></td>}
              <td className="det-addr">{t.address}</td>
              <td className="c">{KIND_NAME[t.kind]}</td>
              <td className="det-ell" title={t.description || ''}>{t.comment || <span className="det-sub">(코멘트 없음)</span>}</td>
              {multi
                ? <td className="c">{t.ladderTypes || '-'}</td>
                : <td className="det-ell" title={t.description || ''}>{t.description || ''}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  return (
    <Modal open title={title} onClose={onClose} width={multi ? 1400 : 780} fit
      footer={multi && <button type="button" className="ui-btn ui-btn-primary" onClick={() => onPick([main, ...picked])} disabled={!main}>
        {main ? `지표 1 + 연관 ${picked.length}개 적용` : '적용'}</button>}>
      <div className="det-pick-bar">
        {!multi && allowed.length > 1 && (
          <select value={k} onChange={(e) => setK(e.target.value)} aria-label="종류">
            <option value="">{allowed.map((a) => KIND_NAME[a]).join(' + ')}</option>
            {allowed.map((a) => <option key={a} value={a}>{KIND_NAME[a]}</option>)}
          </select>
        )}
        <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') load(); }} placeholder="주소·이름·설명" style={{ width: 220 }} />
        <button type="button" className="ui-btn" onClick={load}>찾기</button>
        <span className="det-sub">{multi ? `래더 OUT·SET·RST 코일 비트 ${data.total}개(알람 제외)` : `수집 중인 태그 ${data.total}개`}{data.truncated ? ` 중 ${data.items.length}개 표시 — 검색으로 좁히세요` : ''}. {multi ? '지표 주소는 1개만 고릅니다.' : '문자열 태그는 나오지 않습니다.'}</span>
      </div>
      {!multi && left}
      {multi && (
        <div className="det-pick2">
          <div>
            <div className="det-pick2-head"><b>지표 주소 (1개)</b><span className="det-sub">행을 누르면 고르고, 오른쪽에 연관 주소가 나옵니다.</span></div>
            {left}
          </div>
          <div className="det-pick-right">
            <div>
              <div className="det-pick2-head">
                <b>연관 주소 (여러 개)</b>
                <span className="det-sub">{main ? `${main.address} ${main.comment || ''}을(를) 켜고 끄는 래더 조건 + 아래에서 추가한 주소` : '왼쪽에서 지표 주소를 고르세요'}</span>
              </div>
              <div className="det-pick-scroll det-pick-rel">
                <table className="det-table">
                  <thead><tr>
                    <th style={{ width: 34 }} className="c">
                      <input type="checkbox" checked={allOn} disabled={!rightRows.length} aria-label="연관 주소 전체 선택"
                        ref={(el) => { if (el) el.indeterminate = someOn && !allOn; }} onChange={() => setAll(!allOn)} />
                    </th>
                    <th style={{ width: 76 }}>주소</th><th style={{ width: 46 }}>종류</th><th>이름</th><th style={{ width: 70 }}>쓰임</th><th style={{ width: 70 }}>출력</th></tr></thead>
                  <tbody>
                    {!main && <tr><td colSpan={6} className="det-empty">왼쪽 지표 주소를 고르면 래더에서 찾은 연관 주소가 나옵니다.</td></tr>}
                    {main && !rel && <tr><td colSpan={6} className="det-empty">불러오는 중…</td></tr>}
                    {main && rel && !rightRows.length && (
                      <tr><td colSpan={6} className="det-empty">{rel.ladder ? '수집기에서 모으는 연관 주소가 없습니다.' : '래더에 이 주소를 켜는 줄이 없습니다.'} 아래 [추가 주소]에서 넣을 수 있습니다.</td></tr>
                    )}
                    {rightRows.map((x) => (
                      <tr key={x.address} className="det-click" onClick={() => toggle(x)}>
                        <td className="c"><input type="checkbox" checked={!!checked[x.address]} onChange={() => toggle(x)} onClick={(e) => e.stopPropagation()} aria-label={`${x.address} 선택`} /></td>
                        <td className="det-addr">{x.address}</td>
                        <td className="c">{KIND_NAME[x.kind]}</td>
                        <td className="det-ell" title={x.comment || ''}>{x.comment || <span className="det-sub">(코멘트 없음)</span>}</td>
                        <td className="c">{x.how}</td>
                        <td className="c">{x.outputs}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="det-sub det-pick-note">{rel?.skipped > 0 ? `수집기에서 모으지 않는 연관 주소 ${rel.skipped}개는 지표로 쓸 수 없어 뺐습니다.` : ""}</div>
            </div>
            <div>
              <div className="det-pick2-head">
                <b>추가 주소</b>
                <span className="det-sub">래더에 없는 주소를 직접 찾아 연관 주소에 넣습니다 — 코일(OUT·SET·RST) 아닌 비트·워드</span>
              </div>
              <div className="det-pick-add">
                <input value={aq} onChange={(e) => setAq(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') searchAdd(); }} disabled={!main}
                  placeholder="주소·이름" style={{ width: 220 }} />
                <button type="button" className="ui-btn ui-btn-sm" onClick={searchAdd} disabled={!main}>찾기</button>
                {found?.total > found?.items.length && <span className="det-sub">{found.total}개 중 {found.items.length}개 — 검색으로 좁히세요.</span>}
              </div>
              <div className="det-pick-scroll det-pick-found">
                <table className="det-table">
                  <thead><tr><th style={{ width: 76 }}>주소</th><th style={{ width: 46 }}>종류</th><th>이름</th><th style={{ width: 90 }} /></tr></thead>
                  <tbody>
                    {!main && <tr><td colSpan={4} className="det-empty">지표 주소를 고른 뒤 찾을 수 있습니다.</td></tr>}
                    {main && !found && <tr><td colSpan={4} className="det-empty">주소·이름을 넣고 [찾기]를 누르세요. 행을 누르면 위 연관 주소에 체크된 채로 들어갑니다.</td></tr>}
                    {found && !found.items.length && <tr><td colSpan={4} className="det-empty">찾은 주소가 없습니다.</td></tr>}
                    {(found?.items ?? []).map((t) => {
                      const has = inRight(t.address);
                      return (
                        <tr key={t.address} className={has ? '' : 'det-click'} onClick={() => addExtra(t)}>
                          <td className="det-addr">{t.address}</td><td className="c">{KIND_NAME[t.kind]}</td>
                          <td className="det-ell">{t.comment || <span className="det-sub">(코멘트 없음)</span>}</td>
                          <td className="c">{has ? '목록에 있음' : '추가'}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
      {multi && (
        // 12-23: 고를 때 화면이 움직이지 않게 항상 같은 자리·같은 높이(내용이 길면 줄 안에서 줄임)
        <div className="det-pick-sel det-pick-sel-fix"><b>지표 주소</b>{main ? main.address : '-'}<b style={{ marginLeft: 12 }}>연관 {picked.length}개</b>
          <span className="det-pick-sel-list" title={picked.map((t) => t.address).join(', ')}>{picked.map((t) => t.address).join(', ') || '-'}</span>
          <button type="button" className="ui-btn ui-btn-sm" onClick={() => setChecked({})} disabled={!picked.length}>연관 모두 해제</button></div>
      )}
      {!multi && <div className="det-sub" style={{ marginTop: 6 }}>행을 누르면 바로 들어갑니다.</div>}
    </Modal>
  );
}

/** 추세 감시 값·기준 설정 (2026-12-23 사용자 요청) — "어떤 값이 기준이 되고, 어떤 값이 그 기준 범위 안에 있어야 하는지"
 *   왼쪽 ① 감시 값 1개 — PLC 워드 / 경도(검사) / 온도(이력)
 *   오른쪽 ② 기준 — 패턴(그 시각 작업 LOT 의 작업표준패턴 하한·상한) / 제품(제품 규격) / 설정값 주소 ± 허용폭 / 직접 입력
 *   DB 설정에 나오는 4가지: 경도·온도는 감시 값, 제품·패턴은 기준 */
const BASIS_TABS = [['PATTERN', '패턴'], ['PRODUCT', '제품 규격'], ['SETPOINT', '설정값 ± 허용폭'], ['FIXED', '직접 입력']];   // 12-24 명명 규칙: 상·하한을 어디서 가져오나
const WATCH_TABS = [['WORD', 'PLC 워드'], ['bot_prc_spc', '경도'], ['bot_prc_temp', '온도']];
const rangeText = (lo, hi, unit = '') => (lo == null && hi == null ? '-' : `${fmtNum(lo)} ~ ${fmtNum(hi)}${unit ? ` ${unit}` : ''}`);
const patKey = (t) => (t?.patternType === 'TOL' ? `TOL:${t.patternCol}` : t?.patternLo ? `RANGE:${t.patternLo}:${t.patternHi}` : '');

export function TrendPicker({ plcCode, indicator, trend, onClose, onPick }) {
  const toast = useToast();
  const [db, setDb] = useState(null);
  const ind0 = indicator;
  const [wtab, setWtab] = useState(ind0?.sourceType === 'DB' ? ind0.refAddress : 'WORD');
  const [watch, setWatch] = useState(ind0 ? (ind0.sourceType === 'DB'
    ? { type: 'DB', table: ind0.refAddress, column: ind0.address, label: ind0.label }
    : { type: 'WORD', address: ind0.address, label: ind0.label }) : null);
  const [b, setB] = useState({
    basis: trend?.basis || 'PATTERN', patternKey: patKey(trend), specKey: trend?.specKey || '',
    setAddr: trend?.setAddr || '', tolLo: trend?.tolLo ?? '', tolHi: trend?.tolHi ?? '',
    limitLo: trend?.limitLo ?? '', limitHi: trend?.limitHi ?? '',
  });
  const [q, setQ] = useState('');
  const [words, setWords] = useState({ items: [], total: 0, truncated: false });
  const [sq, setSq] = useState('');
  const [svFound, setSvFound] = useState(null);
  const seq = useRef(0);

  useEffect(() => {
    detApi.dbCols(plcCode).then(setDb).catch((e) => { toast.error(getErrorMessage(e)); setDb({ tables: [], basis: {} }); });
  }, [plcCode, toast]);
  const loadWords = useStableCallback(async () => {
    const s = ++seq.current;
    try {
      const d = await detApi.tags(plcCode, { q: q.trim() || undefined, kind: 'WORD' });
      if (s === seq.current) setWords({ items: (d?.items ?? []).filter((t) => t.kind === 'WORD'), total: d?.total ?? 0, truncated: !!d?.truncated });
    } catch (e) {
      if (s === seq.current) toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { loadWords(); }, [loadWords]);
  // 12-23 사용자 요청: 설정값 기준 탭을 열면 PLC 워드 주소가 먼저 다 보이고, 검색은 그 안에서 좁힌다
  const searchSv = useStableCallback(async () => {
    try {
      const d = await detApi.tags(plcCode, { q: sq.trim() || undefined, kind: 'WORD' });
      setSvFound({ items: (d?.items ?? []).filter((t) => t.kind === 'WORD'), total: d?.total ?? 0, truncated: !!d?.truncated });
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  });
  useEffect(() => { if (b.basis === 'SETPOINT' && !svFound) searchSv(); }, [b.basis, svFound, searchSv]);

  const basis = db?.basis ?? {};
  const work = basis.work;
  const pats = basis.patterns ?? [];
  const prods = basis.products ?? [];
  const tbl = (name) => db?.tables?.find((x) => x.table === name);
  const tempLabel = (col) => tbl('bot_prc_temp')?.columns?.find((c) => c.column === col)?.label;
  const watchCol = watch?.type === 'DB' ? watch.column : null;

  // 감시 값을 고르면 일치하는 기준을 먼저 골라 둔다 — 온도 칸 ↔ 패턴 하한·상한, 경도 칸 ↔ 제품 규격
  const chooseWatch = (w) => {
    setWatch(w);
    if (w.type !== 'DB') return;
    if (w.table === 'bot_prc_temp') {
      const p = pats.find((x) => x.tempCol === w.column && x.patternType === 'RANGE') || pats.find((x) => x.tempCol === w.column);
      if (p) setB((v) => ({ ...v, basis: 'PATTERN', patternKey: p.key }));
    } else if (w.table === 'bot_prc_spc') {
      const p = prods.find((x) => w.column.startsWith(x.specKey));
      if (p) setB((v) => ({ ...v, basis: 'PRODUCT', specKey: p.specKey }));
    }
  };

  const pat = pats.find((x) => x.key === b.patternKey);
  const prod = prods.find((x) => x.specKey === b.specKey);
  const num = (v) => v !== '' && v !== null && v !== undefined && Number.isFinite(Number(v));
  const basisOk = {
    PATTERN: !!pat,
    PRODUCT: !!prod,
    SETPOINT: !!b.setAddr && num(b.tolLo) && num(b.tolHi) && Number(b.tolLo) + Number(b.tolHi) > 0,
    FIXED: (num(b.limitLo) || num(b.limitHi)) && !(num(b.limitLo) && num(b.limitHi) && Number(b.limitLo) >= Number(b.limitHi)),
  }[b.basis];
  const basisText = {
    PATTERN: pat ? `패턴 · ${pat.label} (지금 ${rangeText(pat.nowLo, pat.nowHi, pat.unit)})` : '패턴 항목을 고르세요',
    PRODUCT: prod ? `제품 규격 · ${prod.name} (지금 ${rangeText(prod.nowLo, prod.nowHi)})` : '규격 항목을 고르세요',
    SETPOINT: b.setAddr ? `설정값 ${b.setAddr} −${b.tolLo || 0} / +${b.tolHi || 0}` : '설정값 주소를 고르세요',
    FIXED: `직접 입력 ${rangeText(num(b.limitLo) ? b.limitLo : null, num(b.limitHi) ? b.limitHi : null)}`,
  }[b.basis];
  const watchText = watch ? (watch.type === 'DB' ? `${watch.label} (${watch.column})` : `${watch.address} ${watch.label || ''}`) : '-';

  const submit = () => {
    const ind = watch.type === 'DB'
      ? { sourceType: 'DB', address: watch.column, refAddress: watch.table, aggMethod: 'LAST', aggWindowMin: 1440, label: watch.label }
      : { sourceType: 'WORD', address: watch.address, refAddress: '', aggMethod: 'MEAN', aggWindowMin: 10, label: watch.label || watch.address };
    if (ind0 && ind0.sourceType === ind.sourceType && ind0.address === ind.address && ind0.aggMethod !== 'DEV_MEAN') {
      ind.aggMethod = ind0.aggMethod; ind.aggWindowMin = ind0.aggWindowMin; ind.label = ind0.label || ind.label;
    }
    const t = { basis: b.basis, patternType: null, patternLo: null, patternHi: null, patternCol: null, specKey: null, setAddr: null, tolLo: '', tolHi: '', limitLo: '', limitHi: '' };
    if (b.basis === 'PATTERN') Object.assign(t, { patternType: pat.patternType, patternLo: pat.patternLo, patternHi: pat.patternHi, patternCol: pat.patternCol });
    if (b.basis === 'PRODUCT') t.specKey = prod.specKey;
    if (b.basis === 'SETPOINT') Object.assign(t, { setAddr: b.setAddr, tolLo: b.tolLo, tolHi: b.tolHi });
    if (b.basis === 'FIXED') Object.assign(t, { limitLo: b.limitLo, limitHi: b.limitHi });
    t.basisLabel = basisText;
    // 12-28 파트 2 — 감시 값 단위(패턴 단위 → DB 칸 단위 → 같은 감시 값이면 저장된 단위). 화면·알림 문장 표시용
    const same = ind0 && ind0.sourceType === ind.sourceType && ind0.address === ind.address;
    t.unit = (b.basis === 'PATTERN' && pat?.unit) || watch.unit || (same ? trend?.unit : '') || '';
    // 12-24 최소 기울기 기본값용 — 지금 기준 범위 폭(상한−하한). 한쪽만 있으면 모름(null)
    const w = (lo, hi) => (num(lo) && num(hi) && Number(hi) > Number(lo) ? Number(hi) - Number(lo) : null);
    const width = {
      PATTERN: pat ? w(pat.nowLo, pat.nowHi) : null,
      PRODUCT: prod ? w(prod.nowLo, prod.nowHi) : null,
      SETPOINT: Number(b.tolLo || 0) + Number(b.tolHi || 0) || null,
      FIXED: w(b.limitLo, b.limitHi),
    }[b.basis];
    onPick(ind, t, watch.type === 'DB' && watch.table === 'bot_prc_spc', width);
  };

  const dbRows = (name) => {
    const t = tbl(name);
    if (!db) return <tr><td colSpan={5} className="det-empty">불러오는 중…</td></tr>;
    if (!t) return <tr><td colSpan={5} className="det-empty">이 설비에 고를 수 있는 값이 없습니다.</td></tr>;
    return t.columns.map((c) => {
      const on = watch?.type === 'DB' && watch.table === name && watch.column === c.column;
      const w = { type: 'DB', table: name, column: c.column, label: `${c.label} (${t.name})`, unit: c.unit || '' };
      return (
        <tr key={c.column} className={`det-click${on ? ' is-cur' : ''}`} onClick={() => chooseWatch(w)}>
          <td className="c"><input type="radio" name="det-watch" checked={on} onChange={() => chooseWatch(w)} onClick={(e) => e.stopPropagation()} aria-label={`${c.label} 감시 값으로`} /></td>
          <td className="det-ell" title={c.label}>{c.label}</td>
          <td className="det-addr">{c.column}</td>
          <td className="c">{c.unit || '-'}</td>
          <td className="num">{c.count30d}</td>
        </tr>
      );
    });
  };

  return (
    <Modal open title="감시 값 설정" onClose={onClose} width={1400} fit
      footer={<button type="button" className="ui-btn ui-btn-primary" onClick={submit} disabled={!watch || !basisOk}>적용</button>}>
      <div className="det-pick-bar">
        <span className="det-sub">
          {db ? <>설비 {db.facCode || '-'} · 지금 작업 {work ? `LOT ${work.lotNo} · 제품 ${work.prodCode} · 패턴 ${work.ptrnCode} (${work.workStrt}~${work.running ? ' 진행 중' : ` ${work.workEnd}`})` : '없음'}
            {' '}— 패턴·제품 규격은 판정 시각마다 그때 작업 중인 LOT 의 값을 씁니다.</> : '불러오는 중…'}
        </span>
      </div>
      <div className="det-pick2">
        <div>
          <div className="det-pick2-head"><b>① 감시 값 (1개)</b><span className="det-sub">범위 안에 있어야 하는 값 — 행을 누르면 고릅니다.</span></div>
          <div className="det-tabs det-tabs-in">
            {WATCH_TABS.map(([k, n]) => <button key={k} type="button" className={wtab === k ? 'is-on' : ''} onClick={() => setWtab(k)}>{n}</button>)}
          </div>
          {wtab === 'WORD' && (
            <div className="det-pick-add">
              <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') loadWords(); }} placeholder="주소·이름·설명" style={{ width: 220 }} />
              <button type="button" className="ui-btn ui-btn-sm" onClick={loadWords}>찾기</button>
              <span className="det-sub">수집 중인 워드 {words.total}개{words.truncated ? ` 중 ${words.items.length}개 — 검색으로 좁히세요` : ''}</span>
            </div>
          )}
          <div className="det-pick-scroll det-pick-watch">
            <table className="det-table">
              {wtab === 'WORD' ? (
                <>
                  <thead><tr><th style={{ width: 34 }} /><th style={{ width: 80 }}>주소</th><th>이름</th><th style={{ width: 200 }}>설명</th></tr></thead>
                  <tbody>
                    {!words.items.length && <tr><td colSpan={4} className="det-empty">고를 수 있는 워드 주소가 없습니다.</td></tr>}
                    {words.items.map((t) => {
                      const on = watch?.type === 'WORD' && watch.address === t.address;
                      const w = { type: 'WORD', address: t.address, label: t.comment || t.address };
                      return (
                        <tr key={t.address} className={`det-click${on ? ' is-cur' : ''}`} onClick={() => chooseWatch(w)}>
                          <td className="c"><input type="radio" name="det-watch" checked={on} onChange={() => chooseWatch(w)} onClick={(e) => e.stopPropagation()} aria-label={`${t.address} 감시 값으로`} /></td>
                          <td className="det-addr">{t.address}</td>
                          <td className="det-ell" title={t.comment || ''}>{t.comment || <span className="det-sub">(코멘트 없음)</span>}</td>
                          <td className="det-ell" title={t.description || ''}>{t.description || ''}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </>
              ) : (
                <>
                  <thead><tr><th style={{ width: 34 }} /><th>이름</th><th style={{ width: 120 }}>칸</th><th style={{ width: 56 }}>단위</th><th style={{ width: 100 }}>최근 30일 건수</th></tr></thead>
                  <tbody>{dbRows(wtab)}</tbody>
                </>
              )}
            </table>
          </div>
        </div>
        <div>
          <div className="det-pick2-head"><b>② 상·하한</b><span className="det-apply">적용: {BASIS_TABS.find(([k]) => k === b.basis)?.[1] || '-'}</span><span className="det-sub det-ell">[적용] 때 열려 있는 탭 하나만 적용됩니다</span></div>
          <div className="det-tabs det-tabs-in">
            {BASIS_TABS.map(([k, n]) => <button key={k} type="button" className={b.basis === k ? 'is-on' : ''} onClick={() => setB((v) => ({ ...v, basis: k }))}>{n}</button>)}
          </div>
          {/* 12-23: 탭을 바꿔도 창 높이가 그대로이게 고정 높이 틀 안에 둔다 */}
          <div className="det-basis-body">
          {b.basis === 'PATTERN' && (
            <div className="det-pick-scroll det-pick-basis">
              <table className="det-table">
                <thead><tr><th style={{ width: 34 }} /><th>패턴 항목</th><th style={{ width: 64 }}>구분</th><th style={{ width: 150 }}>일치 온도 칸</th><th style={{ width: 150 }}>지금 패턴 값</th></tr></thead>
                <tbody>
                  {db && !pats.length && <tr><td colSpan={5} className="det-empty">이 설비에 등록된 패턴 상·하한 항목이 없습니다.</td></tr>}
                  {pats.map((p) => {
                    const on = b.patternKey === p.key;
                    const pair = watchCol && p.tempCol === watchCol;
                    return (
                      <tr key={p.key} className={`det-click${on ? ' is-cur' : ''}`} onClick={() => setB((v) => ({ ...v, patternKey: p.key }))}>
                        <td className="c"><input type="radio" name="det-pat" checked={on} onChange={() => setB((v) => ({ ...v, patternKey: p.key }))} onClick={(e) => e.stopPropagation()} aria-label={`${p.label} 상·하한으로`} /></td>
                        <td className="det-ell" title={p.label}>{p.label}</td>
                        <td className="c">{p.patternType === 'TOL' ? '허용폭' : p.category}</td>
                        <td className="det-ell" title={p.tempCol || ''}>{p.tempCol ? `${tempLabel(p.tempCol) || p.tempCol}${pair ? ' (일치)' : ''}` : '-'}</td>
                        <td className="c">{rangeText(p.nowLo, p.nowHi, p.unit)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {b.basis === 'PRODUCT' && (
            <div className="det-pick-scroll det-pick-basis">
              <table className="det-table">
                <thead><tr><th style={{ width: 34 }} /><th>규격 항목</th><th style={{ width: 200 }}>규격 칸</th><th style={{ width: 150 }}>지금 제품 규격</th></tr></thead>
                <tbody>
                  {db && !prods.length && <tr><td colSpan={4} className="det-empty">이 설비에 제품 규격이 기록된 검사가 없습니다.</td></tr>}
                  {prods.map((p) => {
                    const on = b.specKey === p.specKey;
                    return (
                      <tr key={p.specKey} className={`det-click${on ? ' is-cur' : ''}`} onClick={() => setB((v) => ({ ...v, specKey: p.specKey }))}>
                        <td className="c"><input type="radio" name="det-prod" checked={on} onChange={() => setB((v) => ({ ...v, specKey: p.specKey }))} onClick={(e) => e.stopPropagation()} aria-label={`${p.name} 상·하한으로`} /></td>
                        <td>{p.name}{watchCol && watchCol.startsWith(p.specKey) ? ' (일치)' : ''}</td>
                        <td className="det-addr">{p.loCol} ~ {p.hiCol}</td>
                        <td className="c">{rangeText(p.nowLo, p.nowHi)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="det-sub" style={{ padding: 6 }}>경도 검사 값은 그 검사 행에 함께 적힌 규격을, 그 밖의 값은 판정 시각에 작업 중인 제품의 규격을 씁니다.</div>
            </div>
          )}
          {b.basis === 'SETPOINT' && (
            <>
              <div className="det-pick-add">
                <input value={sq} onChange={(e) => setSq(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') searchSv(); }} placeholder="설정값 주소·이름" style={{ width: 200 }} />
                <button type="button" className="ui-btn ui-btn-sm" onClick={searchSv}>찾기</button>
                <label className="det-inl" title="설정값에서 뺀 값이 범위의 아래 끝">하한 <input type="number" value={b.tolLo} onChange={(e) => setB((v) => ({ ...v, tolLo: e.target.value }))} style={{ width: 70 }} /></label>
                <label className="det-inl" title="설정값에 더한 값이 범위의 위 끝">상한 <input type="number" value={b.tolHi} onChange={(e) => setB((v) => ({ ...v, tolHi: e.target.value }))} style={{ width: 70 }} /></label>
                <span className="det-sub">{svFound ? `워드 ${svFound.total}개${svFound.truncated ? ` 중 ${svFound.items.length}개 — 검색으로 좁히세요` : ''}` : '불러오는 중…'}{b.setAddr ? ` · 고른 주소 ${b.setAddr}` : ''}</span>
              </div>
              <div className="det-pick-scroll det-pick-basis-s">
                <table className="det-table">
                  <thead><tr><th style={{ width: 34 }} /><th style={{ width: 80 }}>주소</th><th>이름</th><th style={{ width: 200 }}>설명</th></tr></thead>
                  <tbody>
                    {!svFound && <tr><td colSpan={4} className="det-empty">불러오는 중…</td></tr>}
                    {svFound && !svFound.items.length && <tr><td colSpan={4} className="det-empty">찾은 주소가 없습니다.</td></tr>}
                    {(svFound?.items ?? []).map((t) => {
                      const on = b.setAddr === t.address;
                      return (
                        <tr key={t.address} className={`det-click${on ? ' is-cur' : ''}`} onClick={() => setB((v) => ({ ...v, setAddr: t.address }))}>
                          <td className="c"><input type="radio" name="det-sv" checked={on} onChange={() => setB((v) => ({ ...v, setAddr: t.address }))} onClick={(e) => e.stopPropagation()} aria-label={`${t.address} 설정값으로`} /></td>
                          <td className="det-addr">{t.address}</td>
                          <td className="det-ell" title={t.comment || ''}>{t.comment || <span className="det-sub">(코멘트 없음)</span>}</td>
                          <td className="det-ell" title={t.description || ''}>{t.description || ''}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="det-sub det-basis-note">범위 = (설정값 − 하한) ~ (설정값 + 상한). 예: 설정값 930 · 하한 5 · 상한 10 → 925 ~ 940</div>
            </>
          )}
          {b.basis === 'FIXED' && (
            <div className="det-pick-basis det-fixed-box">
              <label className="det-inl">하한 <input type="number" value={b.limitLo} onChange={(e) => setB((v) => ({ ...v, limitLo: e.target.value }))} style={{ width: 110 }} /></label>
              <label className="det-inl">상한 <input type="number" value={b.limitHi} onChange={(e) => setB((v) => ({ ...v, limitHi: e.target.value }))} style={{ width: 110 }} /></label>
              <div className="det-sub" style={{ marginTop: 8 }}>LOT·제품과 상관없이 늘 같은 범위입니다. 하나만 넣으면 그쪽 한계만 봅니다.</div>
            </div>
          )}
          </div>
        </div>
      </div>
      <div className="det-pick-sel det-pick-sel-fix"><b>감시 값</b><span className="det-pick-sel-list" style={{ flex: '0 1 auto', maxWidth: '40%' }} title={watchText}>{watchText}</span>
        <b style={{ marginLeft: 12 }}>상·하한</b><span className="det-pick-sel-list" title={basisText}>{basisText}</span></div>
    </Modal>
  );
}

/** DB 칸 고르기 (2026-12-23, 추세 모델) — 경도 검사·온도 이력 표의 숫자 칸. 이 PLC 설비 값만. 행을 누르면 바로 들어간다. */
export function DbPicker({ plcCode, onClose, onPick }) {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [table, setTable] = useState('');
  useEffect(() => {
    detApi.dbCols(plcCode).then((d) => {
      setData(d);
      setTable(d?.tables?.[0]?.table || '');
    }).catch((e) => { toast.error(getErrorMessage(e)); setData({ tables: [] }); });
  }, [plcCode, toast]);
  const t = data?.tables?.find((x) => x.table === table);
  return (
    <Modal open title="DB 칸 설정" onClose={onClose} width={780} fit>
      <div className="det-pick-bar">
        <select value={table} onChange={(e) => setTable(e.target.value)} aria-label="표">
          {(data?.tables ?? []).map((x) => <option key={x.table} value={x.table}>{x.name} ({x.table})</option>)}
        </select>
        <span className="det-sub">{data ? `설비 ${data.facCode || '-'}의 값만 읽습니다.${t?.lastAt ? ` 마지막 기록 ${t.lastAt}` : ''}` : '불러오는 중…'}</span>
      </div>
      <div className="det-pick-scroll">
        <table className="det-table">
          <thead><tr><th>이름</th><th style={{ width: 140 }}>칸</th><th style={{ width: 60 }}>단위</th><th style={{ width: 110 }}>최근 30일 건수</th><th style={{ width: 120 }}>상·하한</th></tr></thead>
          <tbody>
            {data && !t && <tr><td colSpan={5} className="det-empty">이 설비에 고를 수 있는 DB 값이 없습니다.</td></tr>}
            {(t?.columns ?? []).map((c) => (
              <tr key={c.column} className="det-click" onClick={() => onPick(t, c)}>
                <td>{c.label}</td>
                <td className="det-addr">{c.column}</td>
                <td className="c">{c.unit || '-'}</td>
                <td className="num">{c.count30d}</td>
                <td className="c">{c.limitLo != null || c.limitHi != null ? `${fmtNum(c.limitLo)} ~ ${fmtNum(c.limitHi)}` : '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="det-sub" style={{ marginTop: 6 }}>행을 누르면 바로 들어갑니다. 경도처럼 규격이 있으면 상·하한이 비어 있을 때 규격으로 채웁니다.</div>
    </Modal>
  );
}

/** 점수·값 분포 표 — 구간별 건수 + 백분위 (그래프 대신 표) */
export function DistTable({ dist, label = '점수' }) {
  if (!dist || !dist.count) return <div className="det-empty-line">쌓인 값이 없습니다.</div>;
  return (
    <>
      <table className="det-table det-dist">
        <thead><tr><th>{label} 구간</th>{dist.bins.map((b) => <th key={b.from}>{fmtNum(b.from)}~{fmtNum(b.to)}</th>)}</tr></thead>
        <tbody><tr><th>건수</th>{dist.bins.map((b) => <td key={b.from} className="c">{b.count}</td>)}</tr></tbody>
      </table>
      <div className="det-sub" style={{ marginTop: 4 }}>
        전체 {dist.count}건 · 중앙값 {fmtNum(dist.pct?.p50)} · 상위 10% {fmtNum(dist.pct?.p90)} · 상위 5% {fmtNum(dist.pct?.p95)} · 상위 1% {fmtNum(dist.pct?.p99)} · 최대 {fmtNum(dist.pct?.max)}
      </div>
    </>
  );
}

export function fieldError(errors, key) {
  return errors?.[key] ? <div className="det-err">{errors[key]}</div> : null;
}
