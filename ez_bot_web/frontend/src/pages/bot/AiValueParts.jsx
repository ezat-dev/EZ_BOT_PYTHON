import { useEffect, useMemo, useState } from 'react';
import aiModelApi from '../../api/bot/aiModelApi';
import { getErrorMessage } from '../../api/bot/botApi';
import Modal, { FormField } from '../../components/common/Modal';
import { HelpTip, LevelText } from './detCommon';
import { FEATURE_PICK, VALUE_HELP } from './aiModelHelp';

/**
 * 값 예측(경도) 등록 화면 조각 (2026-12-29 파트 4 단계 5a)
 *   부스팅 화면에서 예측 종류를 '값 예측'으로 고르면 AiModelPage 가 이 조각들을 쓴다.
 *   · 값 예측 정의 — 맞힐 값, 정답 출처(읽기 전용), 판정 기준 = 규격(품번 마스터·최근 최종 검사에서 읽어 옴, 입력칸 없음)
 *   · 사용 지표    — 그 설비의 배치 요약 지표만(온도 칸 × 요약 방법 + 작업 시간). 추천 표시, [추천 지표 고르기], 선택 개수
 *   · 여유선       — 학습 후 입력(경도 단위, 규격 경계에서 안쪽으로)
 *   · 버전 표      — 평균 오차·가장 큰 오차, [운영 적용]/[운영 해제](5b). 시험 결과 상세 화면은 5c
 *   · 운영 예측    — 배치가 끝나면 예측한 결과(실제값은 최종 검사에서 읽어 붙임)와 배치별 알림(5b)
 *   · 시험 결과    — 고른 버전의 시험 배치(저장된 예측·실제)로 평균 오차, 여유선별 알림·오경보·놓침, 시험 배치 목록(5c)
 *   · 제품별 현황  — 설비 × 제품마다 모델 상태·학습 시점·기록 수·최근 예측 오차, 모델 없는 제품은 쌓인 배치 수(5c)
 * ⚠️ 그래프·애니메이션·장식 아이콘 없음. 검증은 서버가 다시 한다.
 */

const LEVEL_NAME = { OBSERVE: '주의', CAUTION: '경고', WARNING: '심각' };
const LEVELS = ['OBSERVE', 'CAUTION', 'WARNING'];
const fmt = (v) => (v == null ? '-' : String(Number(Number(v).toFixed(3))));
const dt16 = (s) => (s ? String(s).slice(0, 16) : '');

/** 규격 한 줄 — "52 ~ 58 HRC (품번 마스터: HRC 52~58)" */
export function specText(m) {
  if (!m) return '-';
  const num = m.lo == null && m.hi == null ? '숫자 규격 없음' : `${fmt(m.lo)} ~ ${fmt(m.hi)} ${m.unit}`;
  return m.text ? `${num} (품번 마스터: ${m.text})` : num;
}

export function ValueDefBlock({ target, measure, onMeasure, error }) {
  const ms = target?.measures ?? [];
  const cur = ms.find((m) => m.code === measure);
  return (
    <div className="aim-grid2">
      <FormField label="맞힐 값" required error={error} hint={cur ? `단위 ${cur.unit}` : '대상 제품을 먼저 고르세요'}>
        <select value={measure} disabled={!target} onChange={(e) => onMeasure(e.target.value)}>
          <option value="">선택</option>
          {ms.map((m) => <option key={m.code} value={m.code}>{m.name} ({m.unit})</option>)}
        </select>
      </FormField>
      <FormField label={<>정답 출처<HelpTip text={VALUE_HELP.answer} label="정답 출처" /></>}>
        <div className="aim-ro">경도 측정 기록의 최종 검사(자동 연결)</div>
      </FormField>
      <FormField label={<>판정 기준<HelpTip text={VALUE_HELP.spec} label="판정 기준" /></>} hint="여유선은 학습 후 시험 결과를 보고 입력합니다">
        <div className="aim-ro">{cur ? `규격 ${specText(cur)}` : '-'}</div>
      </FormField>
      <FormField label="배치 기록">
        <div className="aim-ro">{target ? `끝난 배치 ${target.batches}건` : '-'}</div>
      </FormField>
    </div>
  );
}

export function ValueFeatureBlock({ catalog, selected, onToggle, onSet, error, autoSet }) {
  const usable = catalog.filter((c) => c.hasData);
  const rec = usable.filter((c) => c.recommended).map((c) => c.code);
  return (
    <>
      <div className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{FEATURE_PICK.guide} <HelpTip text={FEATURE_PICK.help} label="사용 지표" /></div>
      <div className="aim-vf-bar">
        <span>선택 <b>{selected.length}</b>개 / 전체 {catalog.length}개 (최근 기록 있음 {usable.length}개)</span>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!rec.length} onClick={() => onSet(rec)}>추천 지표 선택</button>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!usable.length} onClick={() => onSet(usable.map((c) => c.code))}>전체 선택</button>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!selected.length} onClick={() => onSet([])}>전체 해제</button>
        <HelpTip text={VALUE_HELP.features} label="배치 요약 지표" />
      </div>
      {catalog.length === 0 ? <div className="aim-empty">대상 제품을 고르면 그 설비의 지표가 보입니다.</div> : (
        <div className="det-scroll aim-fixbox aim-box-l">
          <table className="ui-grid-table aim-table aim-ftable">
            <thead><tr><th style={{ width: 44 }}>사용</th><th style={{ width: 200 }}>지표</th><th style={{ width: 130 }}>요약 방법</th><th style={{ width: 64 }}>단위</th><th style={{ width: 56 }}>추천</th><th>상태</th></tr></thead>
            <tbody>
              {catalog.map((c) => (
                <tr key={c.code} className={c.hasData ? '' : 'is-off'} onClick={() => c.hasData && onToggle(c.code)}>
                  <td className="c"><input type="checkbox" disabled={!c.hasData} checked={selected.includes(c.code)}
                    onClick={(e) => e.stopPropagation()} onChange={() => onToggle(c.code)} /></td>
                  <td><b>{c.name}</b>{autoSet?.has(c.code) && <span className="aim-rec">자동</span>}</td>
                  <td>{c.methodName}</td>
                  <td className="c">{c.unit || '-'}</td>
                  <td className="c">{c.recommended ? '추천' : ''}</td>
                  <td>{c.hasData ? '' : '최근 7일 기록 없음'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error && <div className="ui-form-error">{error}</div>}
    </>
  );
}

export function MarginInputs({ values, onChange, errors, unit, example }) {
  return (
    <>
      <div className="aim-note" style={{ marginTop: 0, marginBottom: 8 }}>{VALUE_HELP.margin}</div>
      <div className="aim-grid3">
        {LEVELS.map((lv, i) => (
          <FormField key={lv} label={`${LEVEL_NAME[lv]} 여유선${unit ? ` (${unit})` : ''}`} error={errors[`thresholds.${lv}.margin`]}
            hint={`예) ${example?.[i] ?? ''} · 비우면 안 씀`}>
            <input type="number" step="any" min="0" value={values[lv]} onChange={(e) => onChange(lv, e.target.value)} />
          </FormField>
        ))}
      </div>
    </>
  );
}

export function ValueVersionTable({ versions, selVer, onSel, onOper }) {
  return (
    <div className="det-scroll aim-fixbox aim-box-s">
      <table className="ui-grid-table aim-table aim-ver">
        <thead><tr><th style={{ width: 54 }}>버전</th><th>학습 기간</th><th>시험 기간</th><th style={{ width: 86 }}>평균 오차</th><th style={{ width: 96 }}>가장 큰 오차</th><th style={{ width: 76 }}>상태</th><th>평가 메모</th>{onOper && <th style={{ width: 92 }}>관리</th>}</tr></thead>
        <tbody>{versions.map((v) => (
          <tr key={v.versionNo} className={selVer === v.versionNo ? 'is-sel' : ''} onClick={() => onSel(v.versionNo)}>
            <td>v{v.versionNo}</td><td>{dt16(v.trainFrom)} ~ {dt16(v.trainTo)}</td>
            <td>{v.validFrom ? `${dt16(v.validFrom)} ~ ${dt16(v.validTo)}` : '-'}</td>
            <td className="is-num">{v.valid?.mae != null ? `${fmt(v.valid.mae)} ${v.valid.unit ?? ''}` : '-'}</td>
            <td className="is-num">{v.valid?.maxErr != null ? `${fmt(v.valid.maxErr)} ${v.valid.unit ?? ''}` : '-'}</td>
            <td>{v.statusName}</td>
            <td className="aim-audit">{v.evalNote ?? '-'}</td>
            {onOper && (
              <td>{v.status !== 'NO_EVAL' && (v.status === 'ACTIVE'
                ? <button type="button" className="ui-btn ui-btn-sm" onClick={(e) => { e.stopPropagation(); onOper(null); }}>운영 해제</button>
                : <button type="button" className="ui-btn ui-btn-sm" onClick={(e) => { e.stopPropagation(); onOper(v.versionNo); }}>운영 적용</button>)}</td>
            )}
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/** 학습 가능 여부(값 예측) 문구 */
export function valueCheckText(r) {
  const head = `이 설정으로 조회된 배치 ${r.rows}건, 정답이 연결된 배치 ${r.labeled}건, 학습에 쓸 수 있는 배치 ${r.usable}건`;
  const v = r.verdict === 'OK' ? '학습 가능' : `배치 기록이 부족합니다 (최소 ${r.minRows}건)`;
  return { head, v };
}


/** 값 예측 운영 예측(5b) — 배치가 끝나면 운영 버전으로 예측한 결과. 실제값 = 최종 검사(읽기만), 알림 = 배치마다 한 건 */
export function ValueOperPanel({ modelId, reloadKey }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let alive = true;
    setErr(null);
    aiModelApi.oper(modelId).then((r) => { if (alive) setD(r?.oper ?? null); }).catch((e) => { if (alive) setErr(getErrorMessage(e)); });
    return () => { alive = false; };
  }, [modelId, reloadKey]);
  if (err) return <div className="aim-empty">{err}</div>;
  if (!d) return <div className="aim-empty">불러오는 중…</div>;
  const u = d.unit ? ` ${d.unit}` : '';
  const mg = LEVELS.filter((lv) => d.margins?.[lv] != null).map((lv) => `${LEVEL_NAME[lv]} ${fmt(d.margins[lv])}`).join(' · ');
  const open = d.alerts.filter((a) => !a.closedAt).length;
  return (
    <div className="aim-oper">
      <div className="aim-oper-head">
        <span><b>운영 버전</b>{d.activeVersion ? `v${d.activeVersion}` : '없음'}</span>
        <span><b>규격</b>{d.spec ? specText(d.spec) : '-'}</span>
        <span><b>여유선</b>{mg || '없음(알림 안 냄)'}</span>
        <span><b>열린 알림</b>{open ? `${open}건` : '없음'}</span>
      </div>
      {!d.activeVersion && (
        <div className="aim-note">모델 없음 — 운영 버전이 없어 이 제품의 배치를 예측하지 않습니다{d.waiting ? ` (최근 ${d.lookbackHours}시간 끝난 배치 ${d.waiting}건)` : ''}. 이력의 버전 표에서 [운영 적용]을 누르면 그때부터 끝나는 배치를 예측합니다.</div>
      )}
      {d.activeVersion && d.useYn !== 'Y' && <div className="aim-note">사용 여부가 미사용이라 예측하지 않습니다.</div>}
      {d.results.length === 0 ? (
        <div className="aim-empty">{d.activeVersion ? `아직 예측한 배치가 없습니다. 배치가 끝나고 ${d.settleMin}분 뒤(감지 판정 주기마다) 예측합니다.` : '운영 예측 결과가 없습니다.'}</div>
      ) : (
        <div className="det-scroll aim-fixbox aim-box-s">
          <table className="ui-grid-table aim-table aim-oper-t">
            <thead><tr><th style={{ width: 120 }}>배치(LOT)</th><th style={{ width: 118 }}>배치 종료</th><th style={{ width: 48 }}>버전</th>
              <th style={{ width: 84 }}>예측{u}</th><th style={{ width: 84 }}>실제{u}</th><th style={{ width: 70 }}>단계</th><th style={{ width: 100 }}>상태</th><th>근거</th></tr></thead>
            <tbody>{d.results.map((r) => (
              <tr key={r.w}><td>{r.lot || r.w}</td><td>{dt16(r.end)}</td><td>{r.versionNo ? `v${r.versionNo}` : '-'}</td>
                <td className="is-num">{fmt(r.value)}</td><td className="is-num">{r.actual == null ? '검사 전' : fmt(r.actual)}</td>
                <td>{r.level === 'NODATA' ? '-' : <LevelText level={r.level} />}{r.status === 'OUT_OF_RANGE' && r.level !== 'NORMAL' ? ' (참고)' : ''}</td>
                <td>{r.statusName}</td><td className="aim-audit">{r.detail ?? '-'}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {d.alerts.length > 0 && (
        <div className="det-scroll aim-fixbox aim-box-s" style={{ marginTop: 8 }}>
          <table className="ui-grid-table aim-table">
            <thead><tr><th style={{ width: 120 }}>배치(LOT)</th><th style={{ width: 118 }}>발생(배치 종료)</th><th style={{ width: 118 }}>해제</th>
              <th style={{ width: 70 }}>단계</th><th style={{ width: 90 }}>예측{u}</th><th>자동 판정</th></tr></thead>
            <tbody>{d.alerts.map((a) => (
              <tr key={a.alertId}><td>{a.lot || a.w || '-'}</td><td>{dt16(a.openedAt)}</td><td>{a.closedAt ? dt16(a.closedAt) : '열림(검사 전)'}</td>
                <td><LevelText level={a.level} /></td><td className="is-num">{fmt(a.lastValue)}</td><td>{a.judgeName}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <div className="aim-note">{VALUE_HELP.judge}</div>
    </div>
  );
}


/** 여유선 m 기준 시험 결과 — 알림 = 예측값이 규격 경계에서 m 이내이거나 규격 밖(운영 판정과 같은 규칙: 남은 거리 < m).
 *  오경보 = 알림이 났는데 실제값은 규격 안, 놓침 = 실제값이 규격 밖인데 알림 없음(사용자 결정 12-29: 요청서 정의 그대로). 배치 1건 = 1회 */
export function marginStats(rows, spec, m) {
  const lo = spec?.lo; const hi = spec?.hi;
  let alerts = 0; let fa = 0; let miss = 0; let hit = 0;
  rows.forEach((r) => {
    const ds = [];
    if (lo != null) ds.push(r.p - lo);
    if (hi != null) ds.push(hi - r.p);
    const alert = ds.length > 0 && Math.min(...ds) < m;
    const out = (lo != null && r.y < lo) || (hi != null && r.y > hi);
    if (alert) alerts += 1;
    if (alert && !out) fa += 1;
    if (alert && out) hit += 1;
    if (!alert && out) miss += 1;
  });
  return { alerts, fa, miss, hit };
}

/** 여유선 후보 — 규격 폭의 0~50%(최대 9개) + 지금 입력한 여유선, 최대 10행 */
export function marginCandidates(spec, current) {
  const w = spec?.lo != null && spec?.hi != null ? spec.hi - spec.lo : 10;
  const base = [0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5].map((k) => Number((w * k).toPrecision(2)));
  const cur = [...new Set(current.filter((v) => v != null && !Number.isNaN(v)))];
  const rest = base.filter((v) => !cur.includes(v)).slice(0, 10 - cur.length);   // 지금 입력한 여유선은 항상 남긴다
  return [...rest, ...cur].sort((a, b) => a - b);
}

/** 값 예측 시험 결과(5c, 요청서 3-6) — 저장된 시험 배치(예측·실제)로 계산. 학습 데이터를 다시 읽지 않는다 */
export function ValueTestResult({ v, thresholds }) {
  const [sortBy, setSortBy] = useState('diff');
  const valid = v?.valid;
  const rows = useMemo(() => valid?.rows ?? [], [valid]);
  const list = useMemo(() => {
    const out = rows.map((r) => ({ ...r, d: r.p - r.y }));
    return sortBy === 'diff' ? out.sort((a, b) => Math.abs(b.d) - Math.abs(a.d)) : out.sort((a, b) => String(b.t).localeCompare(String(a.t)));
  }, [rows, sortBy]);
  if (!v) return <div className="aim-empty">버전을 고르면 시험 결과가 보입니다.</div>;
  if (v.status === 'NO_EVAL' || !valid) return <div className="aim-empty">이 버전은 평가 불가라 시험 결과가 없습니다. {v.evalNote ?? ''}</div>;
  const u = valid.unit ? ` ${valid.unit}` : '';
  const spec = valid.spec ?? {};
  const cur = {};
  LEVELS.forEach((lv) => { const n = parseFloat(thresholds?.[lv]); if (!Number.isNaN(n)) cur[lv] = n; });
  const cands = marginCandidates(spec, Object.values(cur));
  const noOut = !valid.testOutOfSpec;
  const feats = v.usage?.features ?? [];
  const used = feats.filter((f) => f.used).length;
  const obs = cur.OBSERVE ?? cur.CAUTION ?? cur.WARNING;
  const obsName = cur.OBSERVE != null ? '주의' : cur.CAUTION != null ? '경고' : '심각';
  const st = obs != null ? marginStats(rows, spec, obs) : null;
  return (
    <div className="aim-vtest">
      <table className="ui-grid-table aim-table aim-kv">
        <tbody>
          <tr><th style={{ width: 120 }}>요약</th><td>학습 배치 {valid.trainRows}건 / 검증 배치 {valid.validRows}건 / 시험 배치 {valid.testRows}건 (시험 기간 {dt16(valid.testFrom)} ~ {dt16(valid.testTo)}) / 사용 지표 {used}개 / 선택 {feats.length || v.input?.features?.length || 0}개</td></tr>
          <tr><th>예측 정확도</th><td>평균 오차 {fmt(valid.mae)}{u}, 가장 큰 오차 {fmt(valid.maxErr)}{u} (시험 배치 기준)</td></tr>
          <tr><th>규격 판정</th><td>{noOut
            ? `시험 배치에 실제 규격 이탈이 없어 이탈 예측의 정확도는 확인할 수 없습니다. 값 예측 정확도(평균 오차)만 참고하세요. (규격 ${specText({ ...spec, unit: valid.unit })})`
            : st ? `여유선 ${fmt(obs)}${u}(${obsName}) 기준: 알림 ${st.alerts}건 → 오경보 ${st.fa}건, 놓침 ${st.miss}건 (실제 이탈 ${valid.testOutOfSpec}건)`
              : `실제 이탈 ${valid.testOutOfSpec}건. 여유선을 넣으면 그 기준으로 오경보·놓침을 계산합니다.`}</td></tr>
        </tbody>
      </table>
      <div className="aim-sub">여유선별 결과 <HelpTip text={VALUE_HELP.test} label="여유선별 결과" /></div>
      <div className="det-scroll aim-fixbox aim-box-s">
        <table className="ui-grid-table aim-table">
          <thead><tr><th style={{ width: 110 }}>여유선{u}</th><th style={{ width: 90 }}>알림 건수</th><th style={{ width: 80 }}>오경보</th><th style={{ width: 80 }}>놓침</th><th>지금 입력한 여유선</th></tr></thead>
          <tbody>{cands.map((m) => {
            const s = marginStats(rows, spec, m);
            const mark = LEVELS.filter((lv) => cur[lv] === m).map((lv) => LEVEL_NAME[lv]).join(', ');
            return (
              <tr key={m} className={mark ? 'is-sel' : ''}><td className="is-num">{fmt(m)}</td><td className="is-num">{s.alerts}</td>
                <td className="is-num">{s.fa}</td><td className="is-num">{noOut ? '-' : s.miss}</td><td>{mark}</td></tr>
            );
          })}</tbody>
        </table>
      </div>
      <div className="aim-sub">시험 배치 목록
        <span className="aim-ver-acts" style={{ marginLeft: 8 }}>
          <button type="button" className="ui-btn ui-btn-sm" disabled={sortBy === 'diff'} onClick={() => setSortBy('diff')}>차이 큰 순</button>
          <button type="button" className="ui-btn ui-btn-sm" disabled={sortBy === 'time'} onClick={() => setSortBy('time')}>최근 순</button>
        </span>
      </div>
      <div className="det-scroll aim-fixbox aim-box-s">
        <table className="ui-grid-table aim-table">
          <thead><tr><th style={{ width: 130 }}>배치(LOT)</th><th style={{ width: 130 }}>배치 종료</th><th style={{ width: 100 }}>예측{u}</th><th style={{ width: 100 }}>실제{u}</th><th style={{ width: 100 }}>차이</th><th>규격</th></tr></thead>
          <tbody>{list.map((r) => {
            const out = (spec.lo != null && r.y < spec.lo) || (spec.hi != null && r.y > spec.hi);
            return (
              <tr key={r.w}><td>{r.lot || r.w}</td><td>{dt16(r.t)}</td><td className="is-num">{fmt(r.p)}</td><td className="is-num">{fmt(r.y)}</td>
                <td className="is-num">{r.d > 0 ? '+' : ''}{fmt(r.d)}</td><td>{out ? '실제 이탈' : ''}</td></tr>
            );
          })}</tbody>
        </table>
      </div>
    </div>
  );
}

/** 제품별 모델 현황(5c, 요청서 3-7) — 재학습 필요는 표시만(자동 재학습 없음) */
export function ValueStatusModal({ open, onClose }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    setD(null); setErr(null);
    aiModelApi.valueStatus().then((r) => { if (alive) setD(r?.status ?? null); }).catch((e) => { if (alive) setErr(getErrorMessage(e)); });
    return () => { alive = false; };
  }, [open]);
  const rule = d?.rule;
  return (
    <Modal open={open} title="값 예측 제품별 모델 현황" onClose={onClose} width={1200}>
      <div className="aim-note" style={{ marginTop: 0, marginBottom: 8 }}>{VALUE_HELP.status}{rule ? ` 재학습 필요 = 실제값이 연결된 최근 ${rule.recentN}건 평균 오차가 학습 때 시험 평균 오차의 ${rule.ratio}배 이상(${rule.recentMin}건 미만이면 판정 안 함).` : ''}</div>
      {err ? <div className="aim-empty">{err}</div> : !d ? <div className="aim-empty">불러오는 중…</div> : (
        <div className="det-scroll aim-fixbox" style={{ maxHeight: 560 }}>
          <table className="ui-grid-table aim-table aim-wrap">
            <thead><tr><th style={{ width: 80 }}>설비</th><th style={{ width: 200 }}>제품</th><th style={{ width: 84 }}>맞힐 값</th><th style={{ width: 92 }}>상태</th>
              <th style={{ width: 118 }}>학습 시점</th><th style={{ width: 84 }}>학습 기록 수</th><th style={{ width: 80 }}>시험 오차</th><th style={{ width: 110 }}>최근 예측 오차</th>
              <th style={{ width: 120 }}>쌓인 배치</th><th>비고</th></tr></thead>
            <tbody>{d.items.map((x, i) => (
              <tr key={`${x.targetId}-${x.modelId ?? i}`}>
                <td>{x.facCode}</td><td>{x.prodCode}{x.prodName ? ` ${x.prodName}` : ''}{x.modelName ? <div className="aim-audit">{x.modelName}</div> : null}</td>
                <td>{x.measureName ?? '-'}</td><td>{x.statusName}</td><td>{x.trainedAt ? dt16(x.trainedAt) : '-'}</td>
                <td className="is-num">{x.trainRows != null ? `${x.trainRows}건` : '-'}</td>
                <td className="is-num">{x.testMae != null ? fmt(x.testMae) : '-'}</td>
                <td className="is-num">{x.recentMae != null ? `${fmt(x.recentMae)} (${x.recentN}건)` : '-'}</td>
                <td className="is-num" title="끝난 배치 / 정답(최종 검사) 연결 / 정답과 온도 기록이 모두 있는 배치">{x.ready}건 <span className="aim-audit">/ {x.batches}</span></td>
                <td className="aim-audit">{x.note || ''}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}
