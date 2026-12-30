import { useState } from 'react';
import { AUTO_PICK_HELP } from './aiModelHelp';
import { HelpTip } from './detCommon';

/**
 * 자동 추천 지표 (2026-12-29 후속 F2·F3 — 사용자 승인 "추천대로")
 *
 *   [자동 추천] : 고를 수 있는 지표 전체(항상 제외는 뺌)로 테스트 실행과 같은 학습을 한 번 하고(저장·이력 없음),
 *                모델이 실제로 썼고 중요도 5% 이상인 지표를 고른다. 같이 움직이는 지표(ρ ≥ 0.9)는 중요도 높은 쪽만.
 *   [자동 추천 선택] : 위 결과를 사용 지표 체크에 그대로 넣는다(담당자 "추천"과 따로 표시: "자동").
 *   항상 포함 / 항상 제외 : 자동 추천에만 적용. 모델 설정(params_json)에 저장되며 재학습 필요는 되지 않는다.
 *   반복 선택(12-30) : 기록을 5등분해 한 덩어리씩 뺀 기록으로 다시 학습했을 때 그 지표가 뽑힌 횟수(서버 계산).
 *   ⚠️ 그래프 없음, 표만.
 */

const PIN_NAME = { '': '-', include: '항상 포함', exclude: '항상 제외' };

export function pinOf(pins, code) {
  if ((pins?.include ?? []).includes(code)) return 'include';
  if ((pins?.exclude ?? []).includes(code)) return 'exclude';
  return '';
}

function setPin(pins, code, v) {
  const inc = (pins?.include ?? []).filter((c) => c !== code);
  const exc = (pins?.exclude ?? []).filter((c) => c !== code);
  if (v === 'include') inc.push(code);
  if (v === 'exclude') exc.push(code);
  return { include: inc, exclude: exc };
}

/** candidates = [{ code, name }] (고를 수 있는 지표), pins = { include, exclude }, ap = { busy, err, res } */
export default function AutoPickPanel({ candidates, pins, onPins, ap, onRun, onApply, selected }) {
  const [open, setOpen] = useState(false);
  const res = ap?.res;
  const byCode = Object.fromEntries((res?.rows ?? []).map((r) => [r.code, r]));
  const nPin = (pins?.include?.length ?? 0) + (pins?.exclude?.length ?? 0);
  const rep = res?.repeat;
  const same = res?.codes && selected && res.codes.length === selected.length && res.codes.every((c) => selected.includes(c));
  const nameOf = Object.fromEntries(candidates.map((c) => [c.code, c.name]));
  const rows = (res?.rows?.length
    ? [...res.rows, ...candidates.filter((c) => !byCode[c.code]).map((c) => ({ code: c.code, name: c.name, why: pinOf(pins, c.code) === 'exclude' ? '항상 제외(학습에서 뺌)' : '' }))]
    : candidates.map((c) => ({ code: c.code, name: c.name, why: pinOf(pins, c.code) === 'exclude' ? '항상 제외(학습에서 뺌)' : '' })))
    .map((r) => ({ ...r, name: nameOf[r.code] ?? r.name }));
  return (
    <div className="aim-auto">
      <div className="aim-vf-bar">
        <span>
          자동 추천 <HelpTip text={AUTO_PICK_HELP.help} label="자동 추천" />
          {res && (res.trained ? <> — 지표 {res.tried}개로 학습, <b>{res.codes.length}</b>개 추천{rep?.runs ? `, 안정성 확인 ${rep.trained}/${rep.runs}회` : ''} ({ap.at})</> : <> — 추천할 수 없습니다: {res.reason}</>)}
          {nPin > 0 && <> · 고정 {nPin}개</>}
        </span>
        <button type="button" className="ui-btn ui-btn-sm" disabled={ap?.busy || !candidates.length} onClick={onRun}>
          {ap?.busy ? '자동 추천 중…' : '자동 추천'}</button>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!res?.codes?.length || same}
          title={same ? '이미 자동 추천과 같은 지표가 선택되어 있습니다' : ''} onClick={() => onApply(res.codes)}>자동 추천 선택</button>
        <button type="button" className="ui-btn ui-btn-sm" onClick={() => setOpen((o) => !o)}>
          {open ? '자세히 닫기' : '자세히 · 항상 포함/제외'}</button>
      </div>
      {ap?.err && <div className="ui-form-error">{ap.err}</div>}
      {res?.trained && (res.notes ?? []).map((n) => <div key={n} className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{n}</div>)}
      {open && (
        <>
          <div className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{AUTO_PICK_HELP.pins}</div>
          <div className="det-scroll aim-fixbox aim-box-s">
            <table className="ui-grid-table aim-table aim-auto-t">
              <thead><tr><th style={{ width: 200 }}>지표</th><th style={{ width: 70 }}>중요도</th><th style={{ width: 56 }}>결과</th><th style={{ width: 76 }}>반복 선택</th><th>이유</th><th style={{ width: 112 }}>고정</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.code} className={r.pick ? 'is-sel' : ''}>
                    <td><b>{r.name}</b></td>
                    <td className="r">{r.importance == null ? '-' : `${r.importance}%`}</td>
                    <td className="c">{r.pick ? '자동' : ''}</td>
                    <td className="c">{r.hits == null || !rep?.trained ? '-' : `${r.hits}/${rep.trained}`}</td>
                    <td>{r.why || (res ? '' : '자동 추천을 누르면 표시됩니다')}</td>
                    <td className="c">
                      <select value={pinOf(pins, r.code)} onChange={(e) => onPins(setPin(pins, r.code, e.target.value))}>
                        {Object.entries(PIN_NAME).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
