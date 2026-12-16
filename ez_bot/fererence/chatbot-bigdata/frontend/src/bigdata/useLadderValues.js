import { useEffect, useMemo, useRef, useState } from "react";
import { fetchValues } from "./bigdataApi";

/**
 * 래더 화면용 현재값 폴링 훅.
 *   const { byAddress, plc, error, updatedAt } = useLadderValues(3, ["X8", "D100"], 1000);
 *   byAddress["X8"] -> { value, quality, ts, name, ... }
 * - 화면이 숨겨져 있으면(다른 탭) 호출을 쉬고, 요청이 끝나야 다음 요청을 보냅니다(밀림 방지).
 */
export function useLadderValues(equipId, addresses, intervalMs = 1000) {
  const key = useMemo(() => [...new Set(addresses || [])].sort().join(","), [addresses]);
  const [state, setState] = useState({ byAddress: {}, plc: null, notCollected: [], error: null, updatedAt: null });
  const timer = useRef(null);

  useEffect(() => {
    if (!equipId || !key) return undefined;
    let stopped = false;
    const ctrl = new AbortController();

    const tick = async () => {
      if (stopped) return;
      if (document.visibilityState === "hidden") { timer.current = setTimeout(tick, intervalMs); return; }
      try {
        const r = await fetchValues(equipId, key.split(","), ctrl.signal);
        const byAddress = {};
        for (const v of r.values) byAddress[v.address.toUpperCase()] = v;
        if (!stopped) setState({ byAddress, plc: r.plcs[0] || null, notCollected: r.notCollected || [], error: null, updatedAt: r.now });
      } catch (e) {
        if (!stopped && e.name !== "AbortError") setState((s) => ({ ...s, error: e.message }));
      }
      if (!stopped) timer.current = setTimeout(tick, intervalMs);
    };
    tick();
    return () => { stopped = true; ctrl.abort(); clearTimeout(timer.current); };
  }, [equipId, key, intervalMs]);

  return state;
}
