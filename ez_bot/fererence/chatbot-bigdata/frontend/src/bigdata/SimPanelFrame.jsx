import { useEffect, useState } from "react";

/**
 * 시험용: 수집기의 "시뮬레이터 값 변경" 화면을 iframe 으로 띄웁니다.
 * 주소(키 포함)는 챗봇 백엔드 /api/bigdata/sim-panel-url 에서 받아 옵니다 (관리자만 보이게 하세요).
 *
 *   <SimPanelFrame />                       PLC 선택부터
 *   <SimPanelFrame equip={7} addr="D100" />  해당 태그를 바로 열기
 *   <SimPanelFrame unit={1} kind="CP" />     설비 파라미터 화면 (설비 1 의 CP 현재값/설정값; kind 생략 = 온도·속도·CP 전체)
 */
export default function SimPanelFrame({ equip, addr, unit, kind, height = 820 }) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    const q = new URLSearchParams();
    if (equip != null) q.set("equip", equip);
    if (addr) q.set("addr", addr);
    if (unit != null) q.set("unit", unit);
    if (kind) q.set("kind", kind);
    const ac = new AbortController();
    fetch("/api/bigdata/sim-panel-url?" + q, { signal: ac.signal, credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
      .then((d) => setUrl(d.url))
      .catch((e) => { if (e.name !== "AbortError") setError(e.message); });
    return () => ac.abort();
  }, [equip, addr, unit, kind]);

  if (error) return <p>시뮬레이터 패널을 열 수 없습니다: {error}</p>;
  if (!url) return <p>불러오는 중…</p>;
  return (
    <iframe
      title="시뮬레이터 값 변경"
      src={url}
      width="100%"
      height={height}
      referrerPolicy="no-referrer"
      sandbox="allow-scripts allow-same-origin allow-modals"
      style={{ border: "1px solid #dde1e7", borderRadius: 8 }}
    />
  );
}
