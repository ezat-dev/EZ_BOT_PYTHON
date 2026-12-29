/**
 * 감지 모델 — 격리 점수 분포 (2026-12-24 claude-code-prompt-isolation-threshold-screen.md)
 *   - 알림 기준 표 [미리보기] 버튼에 마우스를 올리면: 분포 그림(기준선) · 점수 분포표 · 백분위표 (사용자 결정: 버튼 + 올리면 보임)
 *   - 표가 주고 그림은 보조. 그림은 순수 SVG(단색 막대 + 가는 세로선) — 라이브러리·그라데이션·그림자·애니메이션 없음
 *   - "상위 N%"·"하루 예상 횟수"는 서버가 준 1/1000 세밀 건수로 화면에서 바로 계산(입력값 바꿔도 서버 안 부름)
 */
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { HelpTip } from './detCommon';
import { HELP, T } from './detText';

const FINE = 1000;
export const LV_COLOR = { OBSERVE: '#6b7280', CAUTION: '#b7791f', WARNING: '#b42318' };
const LV_NAME = { OBSERVE: '주의', CAUTION: '경고', WARNING: '심각' };
const TOP_KEYS = [['top10', '상위 10%'], ['top5', '상위 5%'], ['top1', '상위 1%'], ['top01', '상위 0.1%']];

const num = (v) => v !== '' && v !== null && v !== undefined && Number.isFinite(Number(v));
const trim = (s) => s.replace(/\.?0+$/, '');

/** 이 점수 이상이 전체의 몇 비율인지 (0~1). 분포가 없으면 null */
export function shareAtLeast(dist, x) {
  if (!dist?.count || !num(x)) return null;
  const k = Math.ceil(Number(x) * FINE - 1e-9);
  let c = 0;
  for (const [i, n] of dist.fine) if (i >= k) c += n;
  return c / dist.count;
}

/** 상위 p 비율(0~1)이 되는 점수 — 이 점수 이상이 p 이하가 되는 가장 낮은 1/1000 점수 */
export function scoreAtTop(dist, p) {
  if (!dist?.count || !num(p)) return null;
  let cum = 0;
  let best = Math.min(FINE, (dist.fine[dist.fine.length - 1]?.[0] ?? FINE) + 1);
  for (let j = dist.fine.length - 1; j >= 0; j -= 1) {
    const [i, n] = dist.fine[j];
    if ((cum + n) / dist.count > p + 1e-12) break;
    cum += n;
    best = i;
  }
  return Math.min(1, best / FINE);
}

export function fmtPct(share) {
  if (share === null || share === undefined) return '-';
  const v = share * 100;
  if (v === 0) return '0%';
  if (v >= 10) return `${Math.round(v)}%`;
  if (v >= 1) return `${trim(v.toFixed(1))}%`;
  if (v >= 0.1) return `${trim(v.toFixed(2))}%`;
  if (v >= 0.001) return `${trim(v.toFixed(3))}%`;
  return '0.001% 미만';
}

/** 하루 예상 횟수 — 작으면 "일주일에 약 1번"처럼 */
export function perDayText(share, perDay) {
  if (share === null || share === undefined || !perDay) return '-';
  const n = share * perDay;
  const r = (x) => (x >= 10 ? String(Math.round(x)) : trim(x.toFixed(1)));
  if (n === 0) return '평소에 없음';
  if (n >= 1) return `약 ${r(n)}번`;
  if (n * 7 >= 1) return `일주일에 약 ${r(n * 7)}번`;
  if (n * 30 >= 1) return `한 달에 약 ${r(n * 30)}번`;
  return '한 달에 1번 미만';
}

/** 그림에 그릴 기준선 — 비교가 크면(>, ≥)이고 0~1 값만 */
export function thLines(thresholds) {
  return (thresholds ?? []).filter((t) => (t.op === '>=' || t.op === '>') && num(t.value) && Number(t.value) >= 0 && Number(t.value) <= 1)
    .map((t) => ({ level: t.level, value: Number(t.value) }));
}

/** 버튼에 올리면 보이고, 누르면 고정(다시 누르거나 바깥을 누르면 닫힘). 화면 아래가 모자라면 버튼 위로 띄운다 */
export function HoverPop({ label, width, className = 'ui-btn det-mini-btn', ariaLabel, children }) {
  const [pos, setPos] = useState(null);
  const btn = useRef(null);
  const pop = useRef(null);
  const timer = useRef(null);
  const place = (pinned) => {
    const r = btn.current.getBoundingClientRect();
    const w = Math.min(width, window.innerWidth - 16);
    const left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8));
    const below = window.innerHeight - r.bottom - 12;
    const above = r.top - 12;
    return below >= 360 || below >= above
      ? { pinned, left, width: w, top: r.bottom + 4, maxHeight: below }
      : { pinned, left, width: w, bottom: window.innerHeight - r.top + 4, maxHeight: above };
  };
  const stop = () => { clearTimeout(timer.current); };
  const later = () => { stop(); timer.current = setTimeout(() => setPos((p) => (p?.pinned ? p : null)), 180); };
  useEffect(() => () => stop(), []);
  useEffect(() => {
    if (!pos?.pinned) return undefined;
    const off = (ev) => { if (!btn.current?.contains(ev.target) && !pop.current?.contains(ev.target)) setPos(null); };
    document.addEventListener('mousedown', off);
    return () => document.removeEventListener('mousedown', off);
  }, [pos?.pinned]);
  return (
    <>
      <button type="button" ref={btn} className={className} aria-expanded={!!pos} aria-label={ariaLabel}
        onMouseEnter={() => { stop(); setPos((p) => (p?.pinned ? p : place(false))); }}
        onMouseLeave={later}
        onClick={() => setPos((p) => (p?.pinned ? null : place(true)))}>{label}</button>
      {pos && createPortal(
        <div ref={pop} className="det-hpop" role="dialog" aria-label={ariaLabel}
          style={{ left: pos.left, width: pos.width, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxHeight }}
          onMouseEnter={stop} onMouseLeave={later}>
          {children}
          {pos.pinned && <div className="det-hpop-foot"><button type="button" className="ui-btn" onClick={() => setPos(null)}>닫기</button></div>}
        </div>,
        document.body,
      )}
    </>
  );
}

/** 분포 그림 — 가로 점수 구간, 세로 건수, 기준선(주의·경고·심각) */
function DistChart({ dist, lines }) {
  const W = 660; const H = 190; const L = 44; const R = 12; const TOP = 16 + lines.length * 12; const B = 26;
  const bins = dist.bins;
  const step = 0.05;
  let lo = bins[0].from; let hi = bins[bins.length - 1].to;
  for (const l of lines) { lo = Math.min(lo, Math.floor(l.value / step) * step); hi = Math.max(hi, Math.ceil((l.value + 1e-9) / step) * step); }
  lo = Math.max(0, +lo.toFixed(2)); hi = Math.min(1, +hi.toFixed(2));
  if (hi - lo < step) hi = Math.min(1, lo + step);
  const sx = (v) => L + ((v - lo) / (hi - lo)) * (W - L - R);
  const maxC = Math.max(...bins.map((b) => b.count), 1);
  const sy = (c) => H - B - (c / maxC) * (H - B - TOP);
  const nTicks = Math.round((hi - lo) / step);
  const every = nTicks > 14 ? 2 : 1;
  return (
    <svg className="det-dist-svg" width="100%" viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={`점수 분포 그림 — ${bins.length}구간, 기준선 ${lines.map((l) => `${LV_NAME[l.level]} ${l.value}`).join(', ') || '없음'}`}>
      <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke="#6b7280" strokeWidth="1" />
      <line x1={L} x2={L} y1={TOP} y2={H - B} stroke="#d1d5db" strokeWidth="1" />
      <text x={L - 4} y={TOP + 4} textAnchor="end" fontSize="10" fill="#555">{maxC}</text>
      <text x={L - 4} y={H - B} textAnchor="end" fontSize="10" fill="#555">0</text>
      <text x={4} y={11} fontSize="10" fill="#555">건수</text>
      {bins.map((b) => b.count > 0 && (
        <rect key={b.from} x={sx(b.from) + 1} y={sy(b.count)} width={Math.max(1, sx(b.to) - sx(b.from) - 2)} height={H - B - sy(b.count)} fill="#7d93a8" />
      ))}
      {Array.from({ length: nTicks + 1 }, (_, i) => +(lo + i * step).toFixed(2)).filter((_, i) => i % every === 0).map((v) => (
        <text key={v} x={sx(v)} y={H - B + 13} textAnchor="middle" fontSize="10" fill="#444">{v.toFixed(2)}</text>
      ))}
      <text x={W - R} y={H - 2} textAnchor="end" fontSize="10" fill="#555">점수</text>
      {lines.map((l, i) => (
        <g key={l.level}>
          <line x1={sx(l.value)} x2={sx(l.value)} y1={TOP - 2} y2={H - B} stroke={LV_COLOR[l.level]} strokeWidth="1.5" />
          <text x={sx(l.value) + (sx(l.value) > W - 90 ? -4 : 4)} y={12 + i * 12} textAnchor={sx(l.value) > W - 90 ? 'end' : 'start'}
            fontSize="11" fontWeight="700" fill={LV_COLOR[l.level]}>{LV_NAME[l.level]} {l.value}</text>
        </g>
      ))}
    </svg>
  );
}

/**
 * 분포 보기 — 점수 기준 기간·조회 기간 고르기 + 안내 + 그림 + 분포표 + 백분위표.
 * dist: GET /det/score-dist 응답(없으면 불러오는 중), thresholds: 지금 입력칸 값(선만 즉시 다시 그림)
 */
export function IsoScoreView({ dist, loading, thresholds, src, setSrc, days, setDays, saved = true }) {
  const lines = thLines(thresholds);
  const used = dist?.used;
  return (
    <div className="det-iso">
      <div className="det-iso-bar">
        <label className="det-f-inline"><span className="det-lab">{T.scoreSource}<HelpTip text={HELP.scoreSource} label={T.scoreSource} /></span>
          <select value={src} onChange={(e) => setSrc(e.target.value)} disabled={!saved}>
            <option value="operate">운영 점수</option><option value="train">학습 기간 점수</option>
          </select></label>
        <label className="det-f-inline"><span>조회 기간</span>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} disabled={!saved || used === 'train'}>
            {[1, 3, 7, 14, 30].map((d) => <option key={d} value={d}>최근 {d}일</option>)}
          </select></label>
      </div>
      {!saved && <div className="det-empty">저장하고 학습한 뒤에 점수가 쌓입니다.</div>}
      {saved && !dist && <div className="det-empty">{loading ? '불러오는 중…' : '점수를 불러오지 못했습니다.'}</div>}
      {saved && dist && !dist.trained && <div className="det-empty">학습 후에 점수가 쌓입니다.</div>}
      {saved && dist?.trained && (
        <>
          {dist.source === 'operate' && !dist.enough && (
            <div className="det-warn">분포를 보기에는 데이터가 부족합니다 (현재 {dist.operCount}건, 기준 {dist.minDays}일치 {dist.minDays * dist.perDay}건 초과).
              {dist.fallback ? ' 학습 기간 점수 분포를 대신 보여 줍니다.' : ''}</div>
          )}
          {used === 'train' && <div className="det-warn">학습 기간 점수는 실제보다 낮게 나옵니다. 모델이 그 기간을 이미 평소로 배웠기 때문입니다.</div>}
          {used === 'train' && !dist.trainAvailable && <div className="det-empty">학습 기간 점수 분포가 없습니다. 다시 학습하면 보입니다.</div>}
          {!dist.count ? (
            (used !== 'train' || dist.trainAvailable) && <div className="det-empty">점수 건수가 0건입니다.</div>
          ) : (
            <>
              <div className="det-iso-sum">
                총 <b>{dist.count.toLocaleString()}</b>건 · 기간 {dist.from ?? '-'} ~ {dist.to ?? '-'} · {used === 'train' ? '학습 기간 점수' : '운영 점수'}
                {' '}· 판정 주기 {dist.stepMin}분(하루 {dist.perDay}회)
              </div>
              <DistChart dist={dist} lines={lines} />
              {!lines.length && <div className="det-sub">기준이 비어 있어 기준선을 그리지 않았습니다.</div>}
              <div className="det-iso-tables">
                <div>
                  <div className="det-iso-cap">점수 분포표</div>
                  <div className="det-iso-scroll">
                    <table className="det-table">
                      <thead><tr><th>점수 구간</th><th>건수</th><th>비율</th><th>누적 상위</th></tr></thead>
                      <tbody>
                        {[...dist.bins].reverse().map((b) => (
                          <tr key={b.from}>
                            <td className="c">{b.from.toFixed(2)} ~ {b.to.toFixed(2)}</td>
                            <td className="num">{b.count.toLocaleString()}</td>
                            <td className="num">{fmtPct(b.ratio / 100)}</td>
                            <td className="num">{fmtPct(b.topCum / 100)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
                <div>
                  <div className="det-iso-cap">백분위표</div>
                  <table className="det-table">
                    <thead><tr><th>구분</th><th>점수</th></tr></thead>
                    <tbody>{TOP_KEYS.map(([k, n]) => <tr key={k}><td className="c">{n}</td><td className="num">{dist.tops?.[k] ?? '-'}</td></tr>)}</tbody>
                  </table>
                  {lines.length > 0 && (
                    <>
                      <div className="det-iso-cap" style={{ marginTop: 8 }}>지금 기준</div>
                      <table className="det-table">
                        <thead><tr><th>단계</th><th>점수</th><th>상위</th><th>하루</th></tr></thead>
                        <tbody>{lines.map((l) => {
                          const sh = shareAtLeast(dist, l.value);
                          return (
                            <tr key={l.level}><td className="c" style={{ color: LV_COLOR[l.level], fontWeight: 700 }}>{LV_NAME[l.level]}</td>
                              <td className="num">{l.value}</td><td className="num">{fmtPct(sh)}</td><td className="c">{perDayText(sh, dist.perDay)}</td></tr>
                          );
                        })}</tbody>
                      </table>
                    </>
                  )}
                </div>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
