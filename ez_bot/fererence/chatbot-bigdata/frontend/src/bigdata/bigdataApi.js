// 챗봇 백엔드(/api/bigdata/**)를 부르는 함수들. 수집기 API 키는 백엔드에만 있고 여기에는 없습니다.
// 백엔드 주소가 다르면 BASE 를 바꾸세요 (같은 도메인이면 그대로).
const BASE = "/api/bigdata";

async function getJson(path, signal) {
  const r = await fetch(BASE + path, { credentials: "include", signal });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || "요청 실패 (" + r.status + ")");
  return body;
}

const qs = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "")
  .map(([k, v]) => encodeURIComponent(k) + "=" + encodeURIComponent(Array.isArray(v) ? v.join(",") : v)).join("&");

/** 그룹 -> 설비 -> PLC: { groups, units, plcs } */
export const fetchHierarchy = (signal) => getJson("/hierarchy", signal);

/** 수집 중인 태그: { count, tags: [{ equipId, tagId, address, name, dataType, ... }] } */
export const fetchTags = ({ group, unit, equip, q } = {}, signal) => getJson("/tags?" + qs({ group, unit, equip, q }), signal);

/** 현재값: { now, plcs: [{equipId, connected}], values: [{ address, name, value, quality, ts }], notCollected } */
export const fetchValues = (equipId, addresses, signal) => getJson("/plc/" + equipId + "/values?" + qs({ address: addresses }), signal);

/** 과거값: { series: [{ address, name, points: [[epochMs, value], ...] }] } */
export const fetchHistory = (equipId, addresses, { from = "-1h", to = "now", every } = {}, signal) =>
  getJson("/plc/" + equipId + "/history?" + qs({ address: addresses, from, to, every }), signal);

/** quality 코드 -> 설명 */
export const QUALITY = { 0: "정상", 1: "통신 끊김", 2: "범위 밖", 3: "지연", 4: "소스 불량" };

/** 설비 파라미터(온도·속도·CP) 현재값/설정값: { setpointWrite, points: [{ pointId, kind, code, name, pv, sv, svMin, svMax, ... }] } */
export const fetchParams = ({ unit, kind } = {}, signal) => getJson("/params?" + qs({ unit, kind }), signal);

async function postJson(path, body) {
  const r = await fetch(BASE + path, {
    method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const res = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(res.error || "요청 실패 (" + r.status + ")");
  return res;
}

/**
 * 설정값 쓰기 (PLC 에 씀!). 먼저 dryRun 으로 확인 창을 띄우고, 사용자가 확인하면 실제로 쓰세요:
 *   const plan = await writeSetpoint(1, 850, true);   // { address, before, value, raw, simulated, svMin, svMax, note }
 *   if (confirm(`${plan.name} ${plan.before} → ${plan.value}${plan.unitLabel}`)) await writeSetpoint(1, 850);
 * 결과: { ok, readBack, result: "OK" | "MISMATCH", note }
 */
export const writeSetpoint = (pointId, value, dryRun = false) => postJson("/params/" + pointId + "/sv", { value, dryRun });

/** 설정값 쓰기 이력: { writes: [{ ts, pointId, address, oldValue, newValue, readBack, result, message, user }] } */
export const fetchSetpointWrites = ({ pointId, unit, limit = 50 } = {}, signal) =>
  getJson("/params/writes?" + qs({ pointId, unit, limit }), signal);
