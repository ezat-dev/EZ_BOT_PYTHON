import { TEST_RESULT_HELP } from './aiModelHelp';
import { HelpTip } from './detCommon';

/**
 * 부스팅 테스트 실행 결과·기준 확률별 시험 결과 표 (2026-12-29, 6단계 B — 사용자 승인 "추천대로")
 *
 *   서버가 학습 때(또는 테스트 실행 때 같은 코드로) 계산한 표를 그대로 보여 준다 — 화면에서 다시 계산하지 않는다.
 *   결과 틀은 예측 종류와 무관: valid = {kind, summary, table, notes, ...}. 값 예측은 5c 시험 결과(ValueTestResult)를 쓴다.
 *   ⚠️ 그래프·애니메이션 없음, 표만(요청서 8번).
 */

const num = (v) => (v == null ? '-' : String(Math.round(Number(v) * 1000) / 1000));
const dt16 = (s) => (s ? String(s).slice(0, 16) : '');

/** 먼저 알린 시간(시간) → "약 1일 18시간" */
export function leadText(h) {
  if (h == null) return '-';
  const r = Math.round(Number(h));
  if (r < 24) return `약 ${r}시간`;
  const d = Math.floor(r / 24);
  const hh = r % 24;
  return hh ? `약 ${d}일 ${hh}시간` : `약 ${d}일`;
}

/** 기준 확률별 결과 표(문제 발생 예측). valid.table 이 없으면 null */
export function EventResultTable({ valid, maxHeight = 300 }) {
  const table = valid?.table;
  if (!table) return null;
  return (
    <>
      {(valid.notes ?? []).map((n) => <div key={n} className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{n}</div>)}
      {table.length === 0 ? <div className="aim-empty">시험 기간 확률로 만들 수 있는 기준이 없습니다(모든 확률이 0%).</div> : (
        <div className="det-scroll aim-fixbox" style={{ maxHeight }}>
          <table className="ui-grid-table aim-table aim-evt">
            <thead><tr><th>기준 확률</th><th>알림 횟수 (주당)</th><th>오경보 (주당)</th><th>놓침</th><th>먼저 알린 시간 (중앙값)</th></tr></thead>
            <tbody>{table.map((r) => (
              <tr key={r.th}>
                <td className="is-num">{num(r.th)}%</td>
                <td className="is-num">{r.alerts}회 ({r.alertsPw})</td>
                <td className="is-num">{r.fa}회 ({r.faPw})</td>
                <td className="is-num">{r.missed == null ? '-' : `${r.missed} / ${r.events}건`}</td>
                <td className="is-num">{leadText(r.leadH)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </>
  );
}

/**
 * 알림 기준 입력값의 예상 결과(6단계 C) — 저장된 표에서 가장 가까운 줄. 서버를 부르지 않는다.
 * 표에 정확히 있으면 그 줄, 없으면 "표에 없는 값입니다" + 가까운 줄. 표의 범위 밖이면 어느 쪽으로 달라지는지 덧붙인다.
 */
export function expectText(table, raw) {
  if (raw === '' || raw == null || !table?.length) return '';
  const v = Number(raw);
  if (Number.isNaN(v)) return '';
  const near = table.reduce((b, r) => (Math.abs(r.th - v) < Math.abs(b.th - v) ? r : b), table[0]);
  const body = `알림 주당 ${near.alertsPw}회, 오경보 주당 ${near.faPw}회, 놓침 ${near.missed == null ? '계산 불가' : `${near.missed} / ${near.events}건`}`;
  if (Math.abs(near.th - v) < 0.05) return `시험 기간 기준 ${body}`;
  const lo = Math.min(...table.map((r) => r.th));
  const hi = Math.max(...table.map((r) => r.th));
  let side = '';
  if (v > hi) side = ' · 표의 가장 높은 기준보다 높아 알림이 이보다 적거나 같습니다';
  else if (v < lo) side = ' · 표의 가장 낮은 기준보다 낮아 알림이 이보다 많거나 같습니다';
  return `표에 없는 값입니다. 가장 가까운 기준 ${num(near.th)}%: ${body}${side}`;
}

/** 요약 한 줄(문제 발생 예측) */
export function eventSummary(s) {
  if (!s) return '';
  return `학습 기록 ${s.trainRows}건 / 시험 기록 ${s.testRows}건 (시험 기간 ${dt16(s.testFrom)} ~ ${dt16(s.testTo)}, ${s.testDays}일) · `
    + `시험 기간 문제 기록 ${s.events}건 · 사용 지표 ${s.usedFeatures}개 / 선택 ${s.selectedFeatures}개`;
}

/** 이전 → 현재 비교 칸 */
function summaryItems(r, isValue) {
  if (!r) return {};
  if (!r.trained) return { _reason: `평가 불가 — ${r.reason ?? '사유 없음'}` };
  const used = (r.usage?.features ?? []).filter((f) => f.used).length;
  const sel = (r.usage?.features ?? []).length;
  const v = r.valid ?? {};
  const base = { 걸린시간: `${Math.round((r.elapsedMs ?? 0) / 100) / 10}초` };
  if (isValue) {
    const u = v.unit ? ` ${v.unit}` : '';
    return {
      ...base,
      기록: `학습 ${v.trainRows ?? '-'} / 검증 ${v.validRows ?? '-'} / 시험 ${v.testRows ?? '-'}배치`,
      기간: v.testFrom ? `${dt16(v.testFrom)} ~ ${dt16(v.testTo)}` : '-',
      오차: `평균 ${num(v.mae)}${u} · 가장 큰 ${num(v.maxErr)}${u}`,
      지표: `사용 ${used}개 / 선택 ${sel}개`,
    };
  }
  const s = v.summary ?? {};
  return {
    ...base,
    기록: `학습 ${s.trainRows ?? '-'}건 / 시험 ${s.testRows ?? '-'}건`,
    기간: s.testFrom ? `${dt16(s.testFrom)} ~ ${dt16(s.testTo)} (${s.testDays}일)` : '-',
    문제: `${s.events ?? '-'}건`,
    지표: `사용 ${s.usedFeatures ?? used}개 / 선택 ${s.selectedFeatures ?? sel}개`,
    구분력: s.auc == null ? '-' : String(s.auc),
  };
}

const EVENT_ROWS = [['기록', '학습·시험 기록'], ['기간', '시험 기간'], ['문제', '시험 기간 문제 기록'], ['지표', '사용 지표'], ['구분력', '검증 구분력(AUC)'], ['걸린시간', '걸린 시간']];
const VALUE_ROWS = [['기록', '학습·검증·시험'], ['기간', '시험 기간'], ['오차', '시험 오차'], ['지표', '사용 지표'], ['걸린시간', '걸린 시간']];

/**
 * 테스트 실행 결과(등록·수정 창 안) — bt = {busy, err, cur, prev}. 직전 결과(prev)가 있으면 "이전 → 현재" 두 열.
 * renderValue(v) = 값 예측 시험 결과, renderUsage(v) = 지표 사용 현황(부모 화면의 표를 그대로 쓴다)
 */
export function BoostTestResult({ bt, isValue, renderValue, renderUsage }) {
  if (bt.busy && !bt.cur) return <div className="aim-note" style={{ marginTop: 0 }}>테스트 실행 중… 학습 데이터 범위의 기록을 읽고 학습합니다(저장하지 않음).</div>;
  const cur = bt.cur;
  const prev = bt.prev;
  const rowsDef = isValue ? VALUE_ROWS : EVENT_ROWS;
  const a = summaryItems(prev, isValue);
  const b = summaryItems(cur, isValue);
  return (
    <div className="aim-btest">
      {bt.busy && <div className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>테스트 실행 중… 끝나면 아래 결과가 바뀌고 지금 결과는 "이전"으로 옮겨집니다.</div>}
      {bt.err && <div className="ui-form-error" style={{ marginBottom: 6 }}>{bt.err}</div>}
      {cur && (
        <>
          <div className="aim-usage-title"><b>요약{prev ? ' (직전 결과와 비교)' : ''}</b><HelpTip text={TEST_RESULT_HELP} label="테스트 결과" /></div>
          <table className="ui-grid-table aim-table aim-kv aim-cmp">
            <thead><tr><th style={{ width: 150 }}>항목</th>{prev && <th>이전</th>}<th>현재</th></tr></thead>
            <tbody>
              {(a._reason || b._reason) ? (
                <tr><th>결과</th>{prev && <td>{a._reason ?? '학습함(아래 이전 표)'}</td>}<td>{b._reason ?? '학습함'}</td></tr>
              ) : null}
              {rowsDef.map(([k, label]) => ((a[k] ?? b[k]) == null ? null : (
                <tr key={k}><th>{label}</th>{prev && <td>{a[k] ?? '-'}</td>}<td className={prev && a[k] !== b[k] ? 'aim-cmp-diff' : ''}>{b[k] ?? '-'}</td></tr>
              )))}
            </tbody>
          </table>
          {cur.trained && !isValue && (
            <>
              <div className="aim-usage-title"><b>기준 확률별 결과 (시험 기간 기준)</b><span>표의 숫자는 시험 기간 결과이며 앞으로의 보장이 아닙니다</span></div>
              {prev?.trained && prev.valid?.table ? (
                <div className="aim-cmp-grid">
                  <div><div className="aim-cmp-cap">이전</div><EventResultTable valid={prev.valid} maxHeight={260} /></div>
                  <div><div className="aim-cmp-cap">현재</div><EventResultTable valid={cur.valid} maxHeight={260} /></div>
                </div>
              ) : <EventResultTable valid={cur.valid} />}
            </>
          )}
          {cur.trained && isValue && renderValue?.({ valid: cur.valid, usage: cur.usage, status: 'TRAINED', evalNote: cur.evalNote })}
          {cur.trained && renderUsage?.({ versionNo: null, label: '테스트 결과', usage: cur.usage, status: 'TRAINED' })}
        </>
      )}
    </div>
  );
}
