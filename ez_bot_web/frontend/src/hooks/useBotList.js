import { useRef, useState } from 'react';
import { getErrorMessage } from '../api/bot/botApi';
import { useToast } from '../components/common/Toast';
import useStableCallback from './useStableCallback';

/**
 * 목록 화면의 "조회 → 표에 뿌리기" 흐름.
 *
 * @param loader 목록을 돌려주는 함수(Promise). 매 렌더의 최신 것을 쓰므로
 *               `() => api.list(filters)`처럼 현재 검색 조건을 그대로 담아 넘기면 된다.
 * @returns rows, loading, load() — load는 항상 같은 함수라 컬럼 정의 안에서 불러도 된다.
 *
 * 조회를 빠르게 여러 번 누르면 늦게 도착한 옛 응답이 새 결과를 덮어쓰지 않게 마지막 요청만 반영한다.
 * 실패하면 목록은 그대로 두고 오류 토스트만 띄운다.
 */
export default function useBotList(loader) {
  const toast = useToast();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const seqRef = useRef(0);

  const load = useStableCallback(async () => {
    const seq = ++seqRef.current;
    setLoading(true);
    try {
      const data = await loader();
      if (seq === seqRef.current) setRows(Array.isArray(data) ? data : []);
    } catch (e) {
      if (seq === seqRef.current) toast.error(getErrorMessage(e));
    } finally {
      if (seq === seqRef.current) setLoading(false);
    }
  });

  return { rows, loading, load, setRows };
}
