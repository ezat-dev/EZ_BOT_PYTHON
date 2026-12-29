/**
 * 추론모델 — 지표 설명 그림 (2026-12-22 사용자 요청)
 *   "지표별 설명에 마우스를 올리거나 클릭하면 도식화 또는 그래프로 '변경에 따라 이렇게 변경됩니다'가 보였으면"
 *   + "현재 설정된 값에서 +하거나 -하거나 두 경우 모두" (같은 날 추가 요청)
 *
 *   지표마다 [− 낮아짐] ← [평소] → [+ 높아짐] 세 칸을 나란히 그리고, 칸 아래에 그때의 지표 값을 적는다.
 *   칸 머리 색: 이상 징후 빨강 / 평소·안정 청록. 어느 쪽이 위험한지는 지표마다 다르다(예: 경과 시간은 작을수록 위험).
 *   그림의 숫자는 설명용 예시다(실제 설비 값이 아님). 인라인 SVG — 라이브러리·그라데이션·그림자·애니메이션 없음(요청서 8번).
 *
 *   2026-12-24 격리 점수 그림(IsoScoreDiagram) 추가 — 같은 칸(Panel)·같은 팝업 스타일을 재사용, 4칸(평소·주의·경고·심각).
 */
import './aiDiagram.css';

const W = 150;          // 칸 하나 너비
const H = 80;           // 그림 높이
const PAD = 7;
const C = { pv: '#2c6e74', sv: '#6b7280', alarm: '#b42318', area: 'rgba(44,110,116,.14)', grid: '#e5e7eb' };

/** 고정 잡음(매번 같은 그림) */
const wig = (i, k = 1) => Math.sin(i * 1.7 + k) * 0.5 + Math.sin(i * 0.63 + k * 2.1) * 0.5;
const N = 40;
const xs = (i) => PAD + (i / (N - 1)) * (W - PAD * 2);
const line = (f) => Array.from({ length: N }, (_, i) => `${xs(i).toFixed(1)},${f(i).toFixed(1)}`).join(' ');
const MID = H / 2;
const T = (i) => i / (N - 1);

/** 온도류: 설정값(점선) + 현재값(실선) + 두 선 사이 면 */
function DevPanel({ pv, sv = () => MID, fill = true }) {
  const back = Array.from({ length: N }, (_, j) => { const i = N - 1 - j; return `${xs(i).toFixed(1)},${sv(i).toFixed(1)}`; }).join(' ');
  return (
    <>
      {fill && <polygon points={`${line(pv)} ${back}`} fill={C.area} stroke="none" />}
      <polyline points={line(sv)} fill="none" stroke={C.sv} strokeWidth="1.2" strokeDasharray="4 3" />
      <polyline points={line(pv)} fill="none" stroke={C.pv} strokeWidth="1.6" />
    </>
  );
}

/** 알람류: 시간 축(7일) + 알람 표시 + 집계 구간 상자 */
function AlarmPanel({ marks, win = null, decay = false, since = null, label }) {
  const y0 = H - 20;
  const tx = (h) => W - PAD - (h / 168) * (W - PAD * 2);   // h = 몇 시간 전 (0=지금, 168=7일 전)
  return (
    <>
      <line x1={PAD} x2={W - PAD} y1={y0} y2={y0} stroke={C.sv} strokeWidth="1" />
      <text x={W - PAD} y={y0 + 12} textAnchor="end" fontSize="9" fill="#555">지금</text>
      <text x={PAD} y={y0 + 12} fontSize="9" fill="#555">7일 전</text>
      {win != null && (
        <g>
          <rect x={tx(win)} y={8} width={Math.max(2, W - PAD - tx(win))} height={y0 - 8} fill={C.area} stroke={C.pv} strokeWidth="1" />
          <text x={Math.min(tx(win) + 3, W - PAD - 30)} y={18} fontSize="9" fill={C.pv}>{label}</text>
        </g>
      )}
      {marks.map((h) => {
        const hgt = decay ? 6 + 34 * Math.pow(0.5, h / 24) : 16;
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
  const hi = 22; const lo = H - 22;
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

const flat = (y, a = 2) => (i) => y + wig(i) * a;

const ALARM_WIN = {
  ALARM_1H: { h: 1, lb: '1시간', low: [[60], '0건'], mid: [[0.5, 60], '1건'], high: [[0.2, 0.5, 0.8, 60], '3건'] },
  ALARM_24H: { h: 24, lb: '24시간', low: [[60, 150], '0건'], mid: [[10, 60], '1건'], high: [[2, 6, 11, 19, 90], '4건'] },
  ALARM_7D: { h: 168, lb: '7일', low: [[], '0건'], mid: [[40, 130], '2건'], high: [[5, 30, 60, 90, 120, 150], '6건'] },
};

/**
 * 지표별 그림 — low/normal/high: { draw, value, note, tone }
 *   tone: 'warn'(이상 징후) | 'ok'(평소·안정) | 'info'(참고)
 */
export const DIAGRAMS = {
  DEV_MEAN: {
    low: { draw: <DevPanel pv={flat(MID + 18, 3)} />, value: '편차 평균 −8.0℃', note: '현재값이 설정값보다 꾸준히 낮음', tone: 'warn' },
    normal: { draw: <DevPanel pv={flat(MID, 3)} />, value: '편차 평균 +0.4℃', note: '설정값 근처', tone: 'ok' },
    high: { draw: <DevPanel pv={flat(MID - 18, 3)} />, value: '편차 평균 +8.0℃', note: '현재값이 설정값보다 꾸준히 높음', tone: 'warn' },
    how: '현재값이 설정값에서 어느 쪽으로든 꾸준히 벗어나면 값의 크기가 커집니다. 낮으면 −, 높으면 + 입니다.',
  },
  DEV_STD: {
    low: { draw: <DevPanel pv={() => MID - 6} fill={false} />, value: '변동폭 0.0℃', note: '값이 멈춤 — 센서 고정 의심', tone: 'warn' },
    normal: { draw: <DevPanel pv={flat(MID, 3)} fill={false} />, value: '변동폭 0.5℃', note: '작게 흔들림', tone: 'ok' },
    high: { draw: <DevPanel pv={(i) => MID + Math.sin(i * 0.9) * 22} fill={false} />, value: '변동폭 4.2℃', note: '크게 출렁임 — 제어 불안정', tone: 'warn' },
    how: '값이 줄어 0에 가까우면 값이 멈춘 것(센서·통신 이상)일 수 있고, 커지면 온도 제어가 불안정한 것입니다.',
  },
  DEV_SLOPE: {
    low: { draw: <DevPanel pv={(i) => MID - 4 + T(i) * 28 + wig(i) * 2} />, value: '기울기 −6.0℃/시간', note: '점점 내려감', tone: 'warn' },
    normal: { draw: <DevPanel pv={flat(MID - 3)} />, value: '기울기 0.1℃/시간', note: '편차가 일정', tone: 'ok' },
    high: { draw: <DevPanel pv={(i) => MID + 4 - T(i) * 28 + wig(i) * 2} />, value: '기울기 +6.0℃/시간', note: '점점 올라감', tone: 'warn' },
    how: '편차가 시간에 따라 벌어지는 속도입니다. 지금은 범위 안이어도 기울기가 크면 곧 벗어날 수 있습니다.',
  },
  ADJ_DIFF: {
    low: { draw: <DevPanel pv={flat(MID + 18)} sv={(i) => MID - 18 + wig(i, 3) * 2} />, value: '인접 존 차이 −40℃', note: '이 존이 옆 존보다 훨씬 낮음', tone: 'warn' },
    normal: { draw: <DevPanel pv={flat(MID - 4)} sv={(i) => MID + 4 + wig(i, 3) * 2} />, value: '인접 존 차이 +8℃', note: '평소 차이', tone: 'ok' },
    high: { draw: <DevPanel pv={flat(MID - 22)} sv={(i) => MID + 14 + wig(i, 3) * 2} />, value: '인접 존 차이 +40℃', note: '이 존이 옆 존보다 훨씬 높음', tone: 'warn' },
    how: '이 존 평균 − 옆 존 평균입니다. 평소 차이에서 어느 쪽으로든 크게 벌어지면 한쪽 히터·센서 이상을 의심합니다.',
    legend: ['이 존', '옆 존'],
  },
  ...Object.fromEntries(Object.entries(ALARM_WIN).map(([code, a]) => [code, {
    low: { draw: <AlarmPanel marks={a.low[0]} win={a.h} label={a.lb} />, value: `알람 ${a.low[1]}`, note: '안정', tone: 'ok' },
    normal: { draw: <AlarmPanel marks={a.mid[0]} win={a.h} label={a.lb} />, value: `알람 ${a.mid[1]}`, note: '가끔 발생', tone: 'info' },
    high: { draw: <AlarmPanel marks={a.high[0]} win={a.h} label={a.lb} />, value: `알람 ${a.high[1]}`, note: '짧은 시간에 몰림', tone: 'warn' },
    how: `직전 ${a.lb} 상자 안에 난 알람 수입니다. 줄면 안정, 늘면 이상 징후입니다(0보다 작아지지 않음).`,
  }])),
  ALARM_DECAY: {
    low: { draw: <AlarmPanel marks={[150]} decay />, value: '감쇠 합 0.0', note: '최근 알람 없음', tone: 'ok' },
    normal: { draw: <AlarmPanel marks={[50, 120]} decay />, value: '감쇠 합 0.3', note: '며칠 전 알람', tone: 'info' },
    high: { draw: <AlarmPanel marks={[1, 4, 9, 100]} decay />, value: '감쇠 합 2.6', note: '방금 연달아 발생', tone: 'warn' },
    how: '최근 알람일수록 크게 더합니다(반감기마다 절반). 오래된 알람은 거의 0이 되어 지금 상태를 잘 보여 줍니다.',
  },
  SINCE_LAST_ALARM: {
    low: { draw: <AlarmPanel marks={[2, 40]} since={2} />, value: '경과 2시간', note: '방금 알람이 남', tone: 'warn' },
    normal: { draw: <AlarmPanel marks={[40]} since={40} />, value: '경과 40시간', note: '이틀 전 알람', tone: 'info' },
    high: { draw: <AlarmPanel marks={[]} since={168} />, value: '경과 168시간', note: '7일 동안 알람 없음', tone: 'ok' },
    how: '마지막 알람 뒤 지난 시간입니다. 다른 지표와 반대로 작을수록 위험합니다(7일 안에 없으면 168).',
  },
  BELT_SPEED: {
    low: { draw: <DevPanel pv={(i) => MID - 4 + (i > 20 ? 20 : 0) + wig(i, 2) * 1.5} sv={() => MID - 4} />, value: '평균 25.5Hz', note: '속도 떨어짐 — 노 안 체류 길어짐', tone: 'warn' },
    normal: { draw: <DevPanel pv={flat(MID - 4, 1.5)} sv={() => MID - 4} fill={false} />, value: '평균 30.0Hz', note: '일정한 속도', tone: 'ok' },
    high: { draw: <DevPanel pv={(i) => MID - 4 - (i > 20 ? 20 : 0) + wig(i, 2) * 1.5} sv={() => MID - 4} />, value: '평균 34.5Hz', note: '속도 빨라짐 — 체류 짧아짐', tone: 'warn' },
    how: '벨트 인버터 값의 평균입니다. 느려지거나 빨라지면 노 안에 머무는 시간이 바뀌어 온도·경도에 영향을 줍니다.',
    legend: ['속도', '평소 속도'],
  },
  OUT_MEAN: {
    low: { draw: <DevPanel pv={flat(MID + 22)} sv={() => MID + 4} />, value: '출력 20%', note: '출력이 너무 적음 — 센서·설정 확인', tone: 'warn' },
    normal: { draw: <DevPanel pv={flat(MID + 4)} sv={() => MID + 4} fill={false} />, value: '출력 45%', note: '평소 출력', tone: 'ok' },
    high: { draw: <DevPanel pv={flat(MID - 22)} sv={() => MID + 4} />, value: '출력 80%', note: '같은 온도에 출력이 더 필요 — 히터·단열 의심', tone: 'warn' },
    how: '같은 온도를 유지하는 데 쓰는 히터 출력입니다. 평소보다 어느 쪽으로든 크게 다르면 점검합니다(아직 수집 안 함).',
    legend: ['출력', '평소 출력'],
  },
  DOOR_CLOSED: {
    low: { draw: <BitPanel opens={[[0.1, 0.22], [0.4, 0.55], [0.7, 0.85]]} />, value: '닫힘 58%', note: '자주·오래 열림 — 온도 흔들림', tone: 'warn' },
    normal: { draw: <BitPanel opens={[[0.45, 0.5]]} />, value: '닫힘 95%', note: '투입 때만 잠깐 열림', tone: 'ok' },
    high: { draw: <BitPanel opens={[]} />, value: '닫힘 100%', note: '한 번도 안 열림 — 투입 없음 또는 센서 고정', tone: 'info' },
    how: '투입구 문이 닫혀 있던 비율입니다. 줄면 문이 자주 열린 것이고, 100%로 붙어 있으면 투입이 없거나 센서가 멈춘 것일 수 있습니다(아직 수집 안 함).',
  },
};

const TEMP_CODES = ['DEV_MEAN', 'DEV_SLOPE', 'DEV_STD'];

function Panel({ title, item }) {
  return (
    <div className="aim-dg-cell">
      <div className={`aim-dg-head is-${item.tone}`}>{title}</div>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title} — ${item.value}`}>
        <rect x="0.5" y="0.5" width={W - 1} height={H - 1} fill="#fff" stroke={C.grid} />
        {item.draw}
      </svg>
      <div className="aim-dg-value">{item.value}</div>
      <div className="aim-dg-cnote">{item.note}</div>
    </div>
  );
}

/** 격리 점수 그림 — 회색 점 구름(평소 기간의 값) + 진한 점 하나(현재 기록). 실제 데이터 아님, 모든 모델 같은 그림 */
const CLOUD = Array.from({ length: 46 }, (_, i) => {
  const a = i * 2.39996;                       // 황금각 — 고르게 퍼진 고정 점
  const r = Math.sqrt((i + 0.5) / 46);
  return [44 + Math.cos(a) * r * 26 + wig(i, 3) * 2, MID + 4 + Math.sin(a) * r * 17 + wig(i, 5) * 1.5];
});
function CloudPanel({ at }) {
  return (
    <>
      {CLOUD.map(([x, y], i) => <circle key={i} cx={x.toFixed(1)} cy={y.toFixed(1)} r="2.2" fill="#b8bcc2" />)}
      <circle cx={at[0]} cy={at[1]} r="4" fill="#222" />
    </>
  );
}
const ISO_CELLS = [
  { title: '평소', item: { draw: <CloudPanel at={[46, MID + 3]} />, value: '점수 0.4', note: '평소와 같은 조합', tone: 'ok' } },
  { title: '주의', item: { draw: <CloudPanel at={[78, MID - 10]} />, value: '점수 0.55', note: '조금 낯섦', tone: 'warn' } },
  { title: '경고', item: { draw: <CloudPanel at={[102, MID - 20]} />, value: '점수 0.62', note: '많이 낯섦', tone: 'warn' } },
  { title: '심각', item: { draw: <CloudPanel at={[136, 10]} />, value: '점수 0.70', note: '평소에 거의 없던 조합', tone: 'warn' } },
];
export function IsoScoreDiagram() {
  return (
    <div className="aim-dg" role="note">
      <div className="aim-dg-title">점수가 올라가면 — 평소와 얼마나 다른가</div>
      <div className="aim-dg-row">
        {ISO_CELLS.map((c, i) => (
          <div key={c.title} style={{ display: 'contents' }}>
            {i > 0 && <div className="aim-dg-arrow" aria-hidden="true">→</div>}
            <Panel title={c.title} item={c.item} />
          </div>
        ))}
      </div>
      <div className="aim-dg-legend">
        <span><i className="is-dot-g" />평소 기간의 값</span>
        <span><i className="is-dot-k" />현재 기록</span>
      </div>
      <div className="aim-dg-how">
        <p>점수는 평소 기간의 값들이 모인 모습에서 현재 기록이 얼마나 떨어져 있는지를 0~1로 나타낸 값입니다. 클수록 낯섭니다.</p>
        <p>한 지표의 값만 보면 정상 범위 안이어도, 지표들의 조합이 평소와 다르면 점수가 높아질 수 있습니다.</p>
      </div>
      <div className="aim-dg-note">칸 머리 빨강 = 이상 징후, 청록 = 평소·안정, 회색 = 참고. 그림의 숫자는 이해를 돕는 예시입니다.</div>
    </div>
  );
}

/** 지표 하나의 설명 그림 — 없으면 null */
export default function AiFeatureDiagram({ code, name }) {
  const d = DIAGRAMS[code];
  if (!d) return null;
  const temp = TEMP_CODES.includes(code);
  return (
    <div className="aim-dg" role="note">
      <div className="aim-dg-title">{name} — 값이 내려가면 / 올라가면</div>
      <div className="aim-dg-row">
        <Panel title="− 낮아짐" item={d.low} />
        <div className="aim-dg-arrow" aria-hidden="true">←</div>
        <Panel title="평소" item={d.normal} />
        <div className="aim-dg-arrow" aria-hidden="true">→</div>
        <Panel title="+ 높아짐" item={d.high} />
      </div>
      <div className="aim-dg-how">{d.how}</div>
      {(temp || d.legend) && (
        <div className="aim-dg-legend">
          <span><i className="is-pv" />{d.legend?.[0] ?? '현재값'}</span>
          <span><i className="is-sv" />{d.legend?.[1] ?? '설정값'}</span>
          {temp && <span><i className="is-area" />편차</span>}
        </div>
      )}
      <div className="aim-dg-note">칸 머리 빨강 = 이상 징후, 청록 = 평소·안정, 회색 = 참고. 그림의 숫자는 이해를 돕는 예시입니다.</div>
    </div>
  );
}
