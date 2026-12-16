import { getErrorMessage } from '../../api/bot/botApi';
import { useToast } from '../../components/common/Toast';
import { useConfirm } from '../../components/common/ConfirmDialog';
import useStableCallback from '../useStableCallback';

/**
 * 마스터 화면의 "일괄 비활성화 / 일괄 활성화" 버튼.
 *
 * ez_bot 화면들(mst_user, mst_pattern …)에서는 이 버튼의 함수가 비어 있거나 체크박스 열이 깨져 있었다.
 * MstAlarmPage와 같은 방식으로 채운다 — 표에서 체크한 행마다 단건 토글 API({id, use_yn})를 부른다.
 * (mst_facility.jsp에는 동작하는 구현이 있었고, 문구도 그것을 따랐다.)
 *
 * @param gridRef   DataGrid ref(selectable 표)
 * @param toggleOne (row, useYn) => Promise — 단건 토글 API 호출
 * @param onDone    끝난 뒤 목록 다시 읽기
 * @returns bulkToggle(useYn)
 */
export default function useBulkUseYnToggle(gridRef, toggleOne, onDone) {
  const toast = useToast();
  const confirm = useConfirm();

  return useStableCallback(async (useYn) => {
    const label = useYn === 'N' ? '비활성화' : '활성화';
    const selected = gridRef.current?.getSelectedData() ?? [];
    if (selected.length === 0) {
      toast.error('선택된 항목이 없습니다.');
      return;
    }
    const targets = selected.filter((r) => r.use_yn !== useYn);
    if (targets.length === 0) {
      toast.info(`선택한 ${selected.length}건이 이미 모두 ${label} 상태입니다.`);
      return;
    }
    if (!(await confirm(`${targets.length}건을 ${label} 하시겠습니까?`))) return;

    const results = await Promise.allSettled(targets.map((r) => toggleOne(r, useYn)));
    const failed = results.filter((r) => r.status === 'rejected');
    if (failed.length === 0) {
      toast.success(`${targets.length}건 ${label} 완료`);
    } else {
      toast.error(`${targets.length - failed.length}건 완료, ${failed.length}건 실패\n${getErrorMessage(failed[0].reason)}`);
    }
    gridRef.current?.deselectAll();
    onDone?.();
  });
}
