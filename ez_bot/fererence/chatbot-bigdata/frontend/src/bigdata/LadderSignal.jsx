import React from "react";
import { QUALITY } from "./bigdataApi";

/**
 * 래더 접점/코일/워드 하나의 현재 상태 표시 예시.
 *   <LadderSignal address="X8" v={byAddress["X8"]} />
 * - BOOL: 1 이면 ON(초록), 0 이면 OFF(회색 테두리)
 * - 워드(D, W ...): 숫자 표시
 * - quality != 0 이거나 값이 없으면 빗금(신뢰 불가) + 이유 툴팁
 */
export function LadderSignal({ address, v, label }) {
  const missing = !v || v.value === null || v.value === undefined;
  const bad = missing || v.quality !== 0;
  const isBool = v && v.dataType === "BOOL";
  const on = !bad && isBool && v.value === 1;
  const title = [
    address + (v && v.name && v.name !== address ? " " + v.name : ""),
    missing ? "값 없음 (수집 대상 아님 또는 아직 읽기 전)" : "품질: " + (QUALITY[v.quality] || v.quality),
    v && v.ts ? "읽은 시각: " + new Date(v.ts).toLocaleTimeString("ko-KR") : "",
  ].filter(Boolean).join("\n");

  const style = {
    display: "inline-flex", alignItems: "center", gap: 4, padding: "2px 8px", borderRadius: 4, fontFamily: "monospace",
    fontSize: 13, border: "1px solid " + (on ? "#1a7f37" : "#8c959f"),
    background: bad ? "repeating-linear-gradient(45deg,#eee,#eee 4px,#ddd 4px,#ddd 8px)" : on ? "#2da44e" : "transparent",
    color: on ? "#fff" : bad ? "#57606a" : "inherit",
  };
  return (
    <span style={style} title={title}>
      {label || address}
      {!isBool && !missing && <b>{Number.isInteger(v.value) ? v.value : Number(v.value).toFixed(2)}</b>}
    </span>
  );
}
