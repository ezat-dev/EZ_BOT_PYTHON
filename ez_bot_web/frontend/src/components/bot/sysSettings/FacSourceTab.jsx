import { useEffect, useState } from 'react';
import admSysApi from '../../../api/bot/admSysApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import { useToast } from '../../common/Toast';

const NONE = 'NONE';
const KIND_LABEL = { SCADA_DB: 'SCADA', BIGDATA_API: '수집기' };

/**
 * 시스템 설정 > 설비 실시간 출처 (2026-11-28) — 챗봇 "설비상태조회"(지금 알람·온도)를 설비마다 어디서 읽을지.
 *   SCADA DB 출처: 폴더 매핑(bot_adm_scada_mapping) + 그 SCADA 의 실시간 API
 *   수집기: 그 설비에 연결된 수집기 PLC(값 출처 BIGDATA)의 알람 태그·온도 태그
 *   연결 없음: "이 설비는 실시간 상태 데이터가 연결되어 있지 않습니다"로 안내
 *
 * @param sources 연동 출처 목록(접속정보 포함) — SCADA_DB / BIGDATA_API 종류만 고를 수 있다
 */
export default function FacSourceTab({ sources }) {
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [savingFac, setSavingFac] = useState(null);

  const options = (sources ?? []).filter((s) => KIND_LABEL[s.sourceKind]);

  const load = async () => {
    try {
      setRows((await admSysApi.facSourceList()) ?? []);
    } catch (e) {
      setRows([]);
      toast.error(getErrorMessage(e));
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async (row, srcDb) => {
    setSavingFac(row.fac_code);
    try {
      await admSysApi.saveFacSource({ facCode: row.fac_code, srcDb });
      toast.success(`${row.fac_name || row.fac_code}: 저장했습니다.`);
      await load();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSavingFac(null);
    }
  };

  const hint = (r) => {
    const kind = (sources ?? []).find((s) => s.srcDb === r.src_db)?.sourceKind;
    if (kind === 'SCADA_DB' && !Number(r.folder_count)) return '설비 매핑(SCADA 폴더)이 없습니다';
    if (kind === 'BIGDATA_API' && !Number(r.bigdata_plc_count)) return '이 설비에 연결된 수집기 PLC가 없습니다';
    if (!r.src_db || r.src_db === NONE) {
      if (Number(r.bigdata_plc_count)) return '수집기 PLC가 연결돼 있습니다 — 수집기를 고를 수 있습니다';
      return '';
    }
    return '';
  };

  return (
    <>
      <div className="sset-card">
        <div className="sset-card-title">설비 실시간 출처 (챗봇 설비상태조회)</div>
        {rows === null && <div className="sset-empty">로딩 중...</div>}
        {rows && rows.length === 0 && <div className="sset-empty">설비가 없습니다.</div>}
        {rows && rows.length > 0 && (
          <table className="sset-tbl">
            <thead>
              <tr><th>설비</th><th>실시간 출처</th><th>참고</th><th>변경</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.fac_code}>
                  <td><strong>{r.fac_name}</strong> <code>{r.fac_code}</code></td>
                  <td>
                    <select
                      value={r.src_db || NONE}
                      disabled={savingFac === r.fac_code}
                      onChange={(e) => save(r, e.target.value)}
                    >
                      <option value={NONE}>연결 없음</option>
                      {options.map((s) => (
                        <option key={s.srcDb} value={s.srcDb}>[{KIND_LABEL[s.sourceKind]}] {s.srcLabel} ({s.srcDb})</option>
                      ))}
                      {r.src_db && r.src_db !== NONE && !options.some((s) => s.srcDb === r.src_db) && (
                        <option value={r.src_db}>{r.src_db} (사용 안 함·없는 출처)</option>
                      )}
                    </select>
                  </td>
                  <td className="sset-muted">{hint(r)}</td>
                  <td className="sset-muted">{r.updated_at ? `${r.updated_at} ${r.updated_by ?? ''}` : '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="sset-info-box">
        <strong>SCADA</strong> — 설비 매핑 탭에서 연결한 SCADA 폴더의 알람·온도를 그 SCADA 실시간 API로 읽습니다.<br />
        <strong>수집기</strong> — 이 설비에 연결된 PLC(값 출처: 수집기)의 알람 태그와 온도 태그를 읽습니다.<br />
        <strong>연결 없음</strong> — MES·SCADA 가 없는 현장. 챗봇은 연결된 데이터가 없다고 안내합니다.
      </div>
    </>
  );
}
