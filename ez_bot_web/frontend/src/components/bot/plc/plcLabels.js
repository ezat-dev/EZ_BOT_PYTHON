// PLC 래더 화면들이 같이 쓰는 표시 문구·선택지

/** 출력 종류 → 블록 제목 / 뱃지 */
export const OUTPUT_TYPES = [
  { value: 'OUT', title: '코일 조건', badge: 'COIL' },
  { value: 'SET', title: 'SET 조건', badge: 'SET' },
  { value: 'RST', title: 'RST 조건', badge: 'RST' },
  { value: 'FF', title: 'FF(반전) 조건', badge: 'FF' },
  { value: 'PLS', title: 'PLS(상승 1스캔) 조건', badge: 'PLS' },
  { value: 'PLF', title: 'PLF(하강 1스캔) 조건', badge: 'PLF' },
];
export const OUTPUT_TYPE_MAP = Object.fromEntries(OUTPUT_TYPES.map((t) => [t.value, t]));

/** 데모와 같은 분류 이름 — 없는 코드는 분류 이름(파일명)을 그대로 쓴다 */
export const CATEGORY_LABEL = { AUTO: '자동운전조건', MAIN: '메인', ALARM: '알람', DATA: '데이터' };
export const categoryLabel = (code, name) => CATEGORY_LABEL[code] ?? name ?? code;

/** 명령 역할 — 백엔드 InstructionRole과 같은 값 */
export const ROLES = [
  { value: 'LOAD', label: '접점 블록 시작 (LD 계열)', group: 'contact' },
  { value: 'AND', label: '직렬 접점 (AND 계열)', group: 'contact' },
  { value: 'OR', label: '병렬 접점 (OR 계열)', group: 'contact' },
  { value: 'COMPARE_LOAD', label: '비교 블록 시작 (LD= …)', group: 'compare' },
  { value: 'COMPARE_AND', label: '직렬 비교 (AND> …)', group: 'compare' },
  { value: 'COMPARE_OR', label: '병렬 비교 (OR<= …)', group: 'compare' },
  { value: 'BLOCK_AND', label: '블록 직렬 결합 (ANB)', group: 'block' },
  { value: 'BLOCK_OR', label: '블록 병렬 결합 (ORB)', group: 'block' },
  { value: 'PUSH', label: '분기 저장 (MPS)', group: 'branch' },
  { value: 'READ', label: '분기 읽기 (MRD)', group: 'branch' },
  { value: 'POP', label: '분기 꺼내기 (MPP)', group: 'branch' },
  { value: 'OUTPUT', label: '출력 (OUT/SET/RST …)', group: 'output' },
  { value: 'INVERT', label: '연산결과 반전 (INV)', group: 'modify' },
  { value: 'PULSE', label: '연산결과 펄스화 (MEP/MEF)', group: 'modify' },
  { value: 'MASTER_ON', label: '마스터 컨트롤 시작 (MC)', group: 'master' },
  { value: 'MASTER_OFF', label: '마스터 컨트롤 해제 (MCR)', group: 'master' },
  { value: 'APPLICATION', label: '응용명령 — 트리 미반영, 명령 끝 (MOV …)', group: 'application' },
  { value: 'IGNORE', label: '영향 없음 (NOP …)', group: 'ignore' },
];
export const ROLE_MAP = Object.fromEntries(ROLES.map((r) => [r.value, r]));

export const EDGES = [
  { value: '', label: '없음' },
  { value: 'RISING', label: '상승 ↑' },
  { value: 'FALLING', label: '하강 ↓' },
];
export const COMPARE_OPS = ['=', '<>', '>', '<', '>=', '<='];

/** 비교 크기 — 백엔드 compare_size와 같은 값. 16비트(W)는 기본이라 화면에 따로 표시하지 않는다. */
export const COMPARE_SIZES = [
  { value: 'W', label: '16비트 (LD= AND> …)' },
  { value: 'D', label: '32비트 (LDD= ANDD> …)', badge: '32비트' },
  { value: 'E', label: '실수 (LDE= ANDE> …)', badge: '실수' },
  { value: '$', label: '문자열 (LD$= AND$> …)', badge: '문자열' },
];
const COMPARE_SIZE_MAP = Object.fromEntries(COMPARE_SIZES.map((s) => [s.value, s]));
/** 비교 노드 옆에 붙일 글자 — 16비트·모름이면 '' */
export const compareSizeBadge = (size) => COMPARE_SIZE_MAP[size]?.badge ?? '';

export const edgeMark = (edge) => (edge === 'RISING' ? '↑' : edge === 'FALLING' ? '↓' : '');

/** 분류 행의 unknown_summary(JSON 문자열) → [{ instr, count, sampleSteps }] */
export function parseUnknownSummary(json) {
  if (!json) return [];
  try {
    return Object.entries(JSON.parse(json)).map(([instr, v]) => ({ instr, ...v }));
  } catch {
    return [];
  }
}
