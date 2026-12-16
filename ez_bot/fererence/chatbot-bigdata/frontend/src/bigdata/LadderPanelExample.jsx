import React from "react";
import { useLadderValues } from "./useLadderValues";
import { LadderSignal } from "./LadderSignal";

/**
 * 사용 예: 챗봇이 "PLC 3 의 X8, D100 상태" 를 답할 때 그 래더 줄의 신호를 보여 주는 패널.
 * rungs 는 챗봇 응답(또는 래더 데이터)에서 받은 주소 목록이라고 가정합니다.
 */
export default function LadderPanelExample({ equipId = 3, rungs = [["X8", "X9", "Y20"], ["D100"]] }) {
  const addresses = rungs.flat();
  const { byAddress, plc, notCollected, error, updatedAt } = useLadderValues(equipId, addresses, 1000);

  return (
    <div style={{ border: "1px solid #d0d7de", borderRadius: 6, padding: 12 }}>
      <div style={{ marginBottom: 8, fontSize: 13 }}>
        PLC {equipId}{" "}
        {plc ? (plc.connected ? <span style={{ color: "#1a7f37" }}>● 연결</span> : <span style={{ color: "#cf222e" }}>● 통신 끊김</span>) : "…"}
        {updatedAt && <span style={{ color: "#57606a" }}> · {new Date(updatedAt).toLocaleTimeString("ko-KR")}</span>}
        {error && <span style={{ color: "#cf222e" }}> · {error}</span>}
      </div>
      {rungs.map((rung, i) => (
        <div key={i} style={{ display: "flex", gap: 8, alignItems: "center", margin: "6px 0" }}>
          <span style={{ color: "#8c959f", width: 24 }}>{i + 1}</span>
          {rung.map((a) => <LadderSignal key={a} address={a} v={byAddress[a.toUpperCase()]} />)}
        </div>
      ))}
      {notCollected.length > 0 && (
        <div style={{ fontSize: 12, color: "#9a6700" }}>수집하지 않는 주소: {notCollected.join(", ")} (수집기 관리 화면 태그 탭에서 '수집 사용')</div>
      )}
    </div>
  );
}
