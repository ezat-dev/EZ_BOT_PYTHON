/**
 * 추론모델 — 지표 설명 그림 (2026-12-22 사용자 요청)
 *   "지표별 설명에 마우스를 올리거나 클릭하면 도식화 또는 그래프로 '변경에 따라 이렇게 변경됩니다'가 보였으면"
 *
 *   지표마다 [평소] ↔ [이상 징후] 두 칸을 나란히 그리고, 칸 아래에 그때의 지표 값을 적는다.
 *   그림의 숫자는 설명용 예시다(실제 설비 값이 아님). 인라인 SVG — 라이브러리·그라데이션·그림자·애니메이션 없음(요청서 8번).
 */

const W = 168;          // 칸 하나 너비
const H = 84;           // 그림 높이
const PAD = 8;
const C = { pv: '#2c6e74', sv: '#6b7280', zone2: '#b7791f', alarm: '#b42318', area: 'rgba(44,110,116,.14)', grid: '#e5e7eb' };

/** 0~1 사이 고정 잡음(매번 같은 그림) */
const wig = (i, k = 1) => Math.sin(i * 1.7 + k) * 0.5 + Math.sin(i * 0.63 + k * 2.1) * 0.5;
const N = 40;
const xs = (i) => PAD + (i / (N - 1)) * (W - PAD * 2);
const line = (f) => Array.from({ length: N }, (_, i) => `${xs(i).toFixed(1)},${f(i).toFixed(1)}`).join(' ');
const MID = H / 2;

/** 온도류: 설정값(점선) + 현재값(실선) + 두 선 사이 면 */
function DevPanel({ pv, sv = () => MID, fill = true, extra = null }) {
  const area = `${line(pv)} ${Array.from({ length: N }, (_, j) => { const i = N - 1 - j; return `${xs(i).toFixed(1)},${sv(i).toFixed(1)}`; }).join(' ')}`;
  return (
    <>
      {fill && <polygon points={area} fill={C.area} stroke="none" />}
      <polyline points={line(sv)} fill="none" stroke={C.sv} strokeWidth="1.2" strokeDasharray="4 3" />
      <polyline points={line(pv)} fill="none" stroke={C.pv} strokeWidth="1.6" />
      {extra}
    </>
  );
}

/** 알람류: 시간 축 + 알람 표시 + 집계 구간 괄호 */
function AlarmPanel({ marks, window: win = null, decay = false, since = null, label }) {
  const y0 = H - 22;
  const tx = (h) => W - PAD - (h / 168) * (W - PAD * 2);   // h = 몇 시간 전 (0=지금, 168=7일 전)
  return (
    <>
      <line x1={PAD} x2={W - PAD} y1={y0} y2={y0} stroke={C.sv} strokeWidth="1" />
      <text x={W - PAD} y={y0 + 12} textAnchor="end" fontSize="9" fill="#555">지금</text>
      <text x={PAD} y={y0 + 12} fontSize="9" fill="#555">7일 전</text>
      {win != null && (
        <g>
          <rect x={tx(win)} y={8} width={W - PAD - tx(win)} height={y0 - 8} fill={C.area} stroke={C.pv} strokeWidth="1" />
          <text x={tx(win) + 3} y={18} fontSize="9" fill={C.pv}>{label}</text>
        </g>
      )}
      {marks.map((h) => {
        const hgt = decay ? 8 + 34 * Math.pow(0.5, h / 24) : 16;
        return <line key={h} x1={tx(h)} x2={tx(h)} y1={y0} y2={y0 - hgt} stroke={C.alarm} strokeWidth={decay ? 3 : 2} />;
      })}
      {since != null && (
        <g>
          <line x1={tx(since)} x2={W - PAD} y1={y0 - 26} y2={y0 - 26} stroke={C.pv} strokeWidth="1.4" />
          <line x1={W - PAD} x2={W - PAD - 5} y1={y0 - 26} y2={y0 - 29} stroke={C.pv} strokeWidth="1.4" />
          <line x1={W - PAD} x2={W - PAD - 5} y1={y0 - 26} y2={y0 - 23} stroke={C.pv} strokeWidth="1.4" />
        </g>
      )}
    </>
  );
}

/** 비트(문 닫힘): 계단 모양 */
function BitPanel({ opens }) {
  const hi = 22; const lo = H - 24;
  let d = `M ${PAD} ${hi}`;
  opens.forEach(([a, b]) => {
    const x1 = PAD + a * (W - PAD * 2); const x2 = PAD + b * (W - PAD * 2);
    d += ` L ${x1} ${hi} L ${x1} ${lo} L ${x2} ${lo} L ${x2} ${hi}`;
  });
  d += ` L ${W - PAD} ${hi}`;
  return (
    <>
      <text x={PAD} y={hi - 4} fontSize="9" fill="#555">닫힘</text>
      <text x={PAD} y={lo + 11} fontSize="9" fill="#555">열림</text>
      <path d={d} fill="none" stroke={C.pv} strokeWidth="1.6" />
    </>
  );
}

const ALARM_WIN = { ALARM_1H: [1, '1시간'], ALARM_24H: [24, '24시간'], ALARM_7D: [168, '7일'] };

/** 지표별 그림 정의 — normal/abnormal: { draw, value }, how: 한 줄 설명 */
export const DIAGRAMS = {
  DEV_MEAN: {
    how: '현재값이 설정값보다 꾸준히 높거나 낮아지면 값이 커집니다(높으면 +, 낮으면 −).',
    normal: { draw: <DevPanel pv={(i) => MID + wig(i) * 3} />, value: '편차 평균 +0.4℃' },
    abnormal: { draw: <DevPanel pv={(i) => MID - 18 + wig(i) * 3} />, value: '편차 평균 +8.0℃' },
  },
  DEV_STD: {
    how: '설정값 주변에서 현재값이 크게 출렁이면 값이 커집니다(제어가 불안정).',
    normal: { draw: <DevPanel pv={(i) => MID + wig(i) * 3} fill={false} />, value: '변동폭 0.5℃' },
    abnormal: { draw: <DevPanel pv={(i) => MID + Math.sin(i * 0.9) * 22} fill={false} />, value: '변동폭 4.2℃' },
  },
  DEV_SLOPE: {
    how: '편차가 시간에 따라 점점 벌어지면 값이 커집니다(지금은 괜찮아도 곧 벗어날 수 있음).',
    normal: { draw: <DevPanel pv={(i) => MID - 4 + wig(i) * 2} />, value: '기울기 0.1℃/시간' },
    abnormal: { draw: <DevPanel pv={(i) => MID - (i / (N - 1)) * 28 + wig(i) * 2} />, value: '기울기 +6.0℃/시간' },
  },
  ADJ_DIFF: {
    how: '이 존과 옆 존의 온도 차이가 평소보다 벌어지면 값이 커집니다(한쪽 히터·센서 이상 의심).',
    normal: {
      draw: <DevPanel pv={(i) => MID - 6 + wig(i) * 2} sv={(i) => MID + 2 + wig(i, 3) * 2} />,
      value: '인접 존 차이 8℃',
    },
    abnormal: {
      draw: <DevPanel pv={(i) => MID - 26 + wig(i) * 2} sv={(i) => MID + 14 + wig(i, 3) * 2} />,
      value: '인접 존 차이 40℃',
    },
    legend: ['이 존', '옆 존'],
  },
  ...Object.fromEntries(Object.entries(ALARM_WIN).map(([code, [h, lb]]) => [code, {
    how: `직전 ${lb} 안에 난 알람 수를 셉니다. 짧은 시간에 알람이 몰리면 값이 커집니다.`,
    normal: { draw: <AlarmPanel marks={[150]} window={h} label={lb} />, value: `알람 ${h >= 168 ? 1 : 0}건` },
    abnormal: {
      draw: <AlarmPanel marks={h === 1 ? [0.3, 0.6, 0.9, 30] : h === 24 ? [2, 6, 11, 19, 90] : [5, 30, 60, 100, 140]} window={h} label={lb} />,
      value: `알람 ${h === 1 ? 3 : h === 24 ? 4 : 5}건`,
    },
  }])),
  ALARM_DECAY: {
    how: '최근 알람일수록 크게 더합니다(반감기마다 절반). 오래된 알람은 거의 0이 되어 지금 상태를 잘 보여 줍니다.',
    normal: { draw: <AlarmPanel marks={[100, 150]} decay />, value: '감쇠 합 0.1' },
    abnormal: { draw: <AlarmPanel marks={[1, 4, 9, 100]} decay />, value: '감쇠 합 2.6' },
  },
  SINCE_LAST_ALARM: {
    how: '마지막 알람 뒤 지난 시간입니다. 값이 작을수록 방금 알람이 났다는 뜻입니다(7일 안에 없으면 168).',
    normal: { draw: <AlarmPanel marks={[120]} since={120} />, value: '경과 120시간' },
    abnormal: { draw: <AlarmPanel marks={[2, 40]} since={2} />, value: '경과 2시간' },
  },
  BELT_SPEED: {
    how: '벨트 인버터 값의 평균입니다. 속도가 떨어지거나 흔들리면 노 안에 머무는 시간이 바뀌어 온도·경도에 영향을 줍니다.',
    normal: { draw: <DevPanel pv={(i) => MID - 10 + wig(i) * 1.5} sv={() => MID - 10} fill={false} />, value: '평균 30.0Hz' },
    abnormal: { draw: <DevPanel pv={(i) => MID - 10 + (i > 22 ? 20 : 0) + wig(i) * 1.5} sv={() => MID - 10} fill={false} />, value: '평균 25.5Hz' },
  },
  OUT_MEAN: {
    how: '같은 온도를 유지하는 데 쓰는 히터 출력입니다. 출력이 평소보다 높으면 히터·단열 이상을 의심합니다(아직 수집 안 함).',
    normal: { draw: <DevPanel pv={(i) => MID + 4 + wig(i) * 2} sv={() => MID + 4} fill={false} />, value: '출력 45%' },
    abnormal: { draw: <DevPanel pv={(i) => MID - 22 + wig(i) * 2} sv={() => MID + 4} />, value: '출력 80%' },
  },
  DOOR_CLOSED: {
    how: '투입구 문이 닫혀 있던 비율입니다. 자주·오래 열리면 값이 작아지고 노 온도가 흔들립니다(아직 수집 안 함).',
    normal: { draw: <BitPanel opens={[[0.45, 0.5]]} />, value: '닫힘 95%' },
    abnormal: { draw: <BitPanel opens={[[0.1, 0.22], [0.4, 0.55], [0.7, 0.85]]} />, value: '닫힘 58%' },
  },
};

function Panel({ title, item, tone }) {
  return (
    <div className="aim-dg-cell">
      <div className={`aim-dg-head is-${tone}`}>{title}</div>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title} — ${item.value}`}>
        <rect x="0.5" y="0.5" width={W - 1} height={H - 1} fill="#fff" stroke={C.grid} />
        {item.draw}
      </svg>
      <div className="aim-dg-value">{item.value}</div>
    </div>
  );
}

/** 지표 하나의 설명 그림 — 없으면 null */
export default function AiFeatureDiagram({ code, name }) {
  const d = DIAGRAMS[code];
  if (!d) return null;
  const temp = ['DEV_MEAN', 'DEV_SLOPE', 'DEV_STD'].includes(code);
  return (
    <div className="aim-dg" role="note">
      <div className="aim-dg-title">{name} — 이렇게 바뀌면 이렇게 변합니다</div>
      <div className="aim-dg-row">
        <Panel title="평소" item={d.normal} tone="ok" />
        <div className="aim-dg-arrow" aria-hidden="true">→</div>
        <Panel title="이상 징후" item={d.abnormal} tone="warn" />
      </div>
      <div className="aim-dg-how">{d.how}</div>
      {(temp || d.legend) && (
        <div className="aim-dg-legend">
          <span><i className="is-pv" />{d.legend?.[0] ?? '현재값'}</span>
          <span><i className="is-sv" />{d.legend?.[1] ?? '설정값'}</span>
          {temp && <span><i className="is-area" />편차</span>}
        </div>
      )}
      <div className="aim-dg-note">그림의 숫자는 이해를 돕는 예시입니다.</div>
    </div>
  );
}
