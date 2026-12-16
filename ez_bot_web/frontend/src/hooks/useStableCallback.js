import { useCallback, useLayoutEffect, useRef } from 'react';

/**
 * 항상 같은 함수 객체이면서, 부를 때는 최신 렌더의 fn을 실행하는 콜백.
 *
 * DataGrid의 컬럼 정의(수정·활성화 버튼)처럼 한 번 만들어 두고 계속 쓰는 곳에 넘긴다.
 * 그냥 함수를 넘기면 표를 만든 시점의 state(검색 조건 등)에 갇히고,
 * useCallback 의존성을 걸면 state가 바뀔 때마다 표를 통째로 다시 만든다.
 */
export default function useStableCallback(fn) {
  const ref = useRef(fn);
  useLayoutEffect(() => {
    ref.current = fn;
  });
  return useCallback((...args) => ref.current(...args), []);
}
