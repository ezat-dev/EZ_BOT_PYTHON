import { Fragment } from 'react';
import { PARAM_FEATURE_HELP } from './aiModelHelp';
import { HelpTip } from './detCommon';

/**
 * 부스팅 문제 발생 예측 — 설비 파라미터별 지표 (2026-12-31, 사용자 승인 "추천대로")
 *
 *   대상 칸이 없다. 지표가 파라미터별로 있고(예: "BCF 로 내온도 · 편차 평균", "BCF CP · 편차 변동폭"),
 *   체크한 지표의 설비가 대상 설비가 된다(화면에는 읽기 전용으로). 설비가 섞이면 서버가 저장을 막는다.
 *   "설비 보기"는 목록을 줄여 보는 필터일 뿐 저장하지 않는다.
 *   지표 코드 = "틀@설비:파라미터"(알람은 "틀@설비") — 틀(편차 평균 등)의 이름·추천은 지표 정의 화면에서 관리.
 *   ⚠️ 그래프 없음, 표만.
 */

/** 지표 코드 → 설비 코드 ("DEV_MEAN@BATCH-01:HEAT" → "BATCH-01") */
export const facOfCode = (c) => {
  const m = /^[A-Z0-9_]+@([A-Z0-9_-]+)/.exec(String(c || ''));
  return m ? m[1] : null;
};

/** 체크한 지표들 → { fac, mixed } */
export function paramFacility(codes) {
  const facs = [...new Set((codes ?? []).map(facOfCode).filter(Boolean))];
  return { fac: facs.length === 1 ? facs[0] : null, mixed: facs.length > 1, facs };
}

export default function ParamFeatureBlock({ catalog, view, onView, selected, onToggle, onSet, autoSet, error, renderDesc, children }) {
  const fac = catalog.find((f) => f.facCode === view) ?? null;
  const items = fac?.items ?? [];
  const usable = items.filter((i) => i.collected);
  const rec = usable.filter((i) => i.recommended).map((i) => i.code);
  const { fac: selFac, mixed, facs } = paramFacility(selected);
  const nameOf = (code) => catalog.find((f) => f.facCode === code)?.facName ?? code;
  const groups = [];
  items.forEach((i) => {
    const g = groups.find((x) => x.name === i.group);
    if (g) g.items.push(i); else groups.push({ name: i.group, items: [i] });
  });
  const others = selected.filter((c) => facOfCode(c) !== view).length;
  return (
    <>
      <div className="aim-note" style={{ marginTop: 0, marginBottom: 6 }}>{PARAM_FEATURE_HELP.guide} <HelpTip text={PARAM_FEATURE_HELP.help} label="사용 지표" /></div>
      <div className="aim-vf-bar">
        <span>
          설비 보기{' '}
          <select value={view || ''} onChange={(e) => onView(e.target.value)}>
            {catalog.map((f) => <option key={f.facCode} value={f.facCode}>{f.facName}</option>)}
          </select>
          {'  '}선택 <b>{selected.length}</b>개{others > 0 && <> (다른 설비 {others}개)</>} / 이 설비 {items.length}개
        </span>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!rec.length} title={rec.length ? '' : '추천으로 지정된 지표가 없습니다'}
          onClick={() => onSet(rec)}>추천 지표 선택</button>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!usable.length} onClick={() => onSet(usable.map((i) => i.code))}>이 설비 전체 선택</button>
        <button type="button" className="ui-btn ui-btn-sm" disabled={!selected.length} onClick={() => onSet([])}>전체 해제</button>
      </div>
      <div className={`aim-pf-target${mixed ? ' is-bad' : ''}`}>
        대상 설비: {mixed ? <b>설비가 섞여 있습니다({facs.map(nameOf).join(', ')}) — 한 설비의 지표만 고르십시오</b>
          : selFac ? <b>{nameOf(selFac)}</b> : <span>지표를 고르면 정해집니다</span>}
      </div>
      {children}
      {items.length === 0 ? <div className="aim-empty">이 설비에는 현재값·설정값 주소가 있는 파라미터가 없습니다.</div> : (
        <div className="det-scroll aim-fixbox aim-box-l">
          <table className="ui-grid-table aim-table aim-ftable">
            <thead><tr><th style={{ width: 44 }}>사용</th><th style={{ width: 250 }}>지표</th><th>설명</th><th style={{ width: 64 }}>단위</th></tr></thead>
            <tbody>
              {groups.map((g) => (
                <Fragment key={g.name}>
                  <tr className="aim-pf-group"><td colSpan={4}>{g.name}</td></tr>
                  {g.items.map((i) => (
                    <tr key={i.code} className={i.collected ? '' : 'is-off'} onClick={() => i.collected && onToggle(i.code)}>
                      <td className="c"><input type="checkbox" disabled={!i.collected} checked={selected.includes(i.code)}
                        onClick={(e) => e.stopPropagation()} onChange={() => onToggle(i.code)} /></td>
                      <td><b>{i.tplName}</b>{i.recommended && <span className="aim-rec">추천</span>}
                        {autoSet?.has(i.code) && <span className="aim-rec">자동</span>}</td>
                      {renderDesc(i)}
                      <td className="c">{i.unit || '-'}</td>
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error && <div className="ui-form-error">{error}</div>}
    </>
  );
}
