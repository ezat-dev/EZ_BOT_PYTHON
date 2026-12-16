import { useEffect, useMemo, useRef, useState } from 'react';
import { IconRefresh } from '@tabler/icons-react';
import admConfigApi from '../../../api/bot/admConfigApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal from '../../common/Modal';
import { formatDateTime } from '../../common/DataGrid';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

// "온도상한 이상"/"온도 상한이상"처럼 띄어쓰기만 다른 걸 같은 알람으로 보려고 공백을 전부 없앤다.
// (파이썬 db_query.py의 _alarm_cache_key()와 반드시 같은 규칙 — 한쪽만 바뀌면 어긋난다)
const alarmNmToCacheKey = (s) => (s || '').replace(/\s+/g, '');

/**
 * 시스템 설정 > 알림 설정 — 반복 알람 매뉴얼 자동안내.
 *  - 전역 기본값(bot_adm_config: REPEATED_ALARM_MANUAL_ENABLED / REPEATED_ALARM_THRESHOLD)
 *  - 알람별 개별 설정(bot_adm_alarm_config) + 파이썬의 알람별 매뉴얼 요약 캐시 상태
 *
 * @param facilities 챗봇 설비 목록
 */
export default function NotifyTab({ facilities, initialFacCode = '' }) {
  const toast = useToast();
  const confirm = useConfirm();

  // ===== 전역 기본값 =====
  const [enabled, setEnabled] = useState('Y');
  const [threshold, setThreshold] = useState('3');
  const [configResult, setConfigResult] = useState('');
  const thresholdRef = useRef('3');
  thresholdRef.current = threshold;

  useEffect(() => {
    admConfigApi.list().then((v) => {
      const values = v || {};
      setEnabled(values.REPEATED_ALARM_MANUAL_ENABLED || 'Y');
      setThreshold(String(values.REPEATED_ALARM_THRESHOLD || 3));
    }, () => { /* 원본도 실패하면 기본값 그대로 둔다 */ });
  }, []);

  const saveConfig = async () => {
    setConfigResult('저장 중...');
    try {
      await admConfigApi.save({
        REPEATED_ALARM_MANUAL_ENABLED: enabled,
        REPEATED_ALARM_THRESHOLD: String(parseInt(threshold, 10) || 3),
      });
      setConfigResult('저장되었습니다.');
    } catch (e) {
      setConfigResult(`저장 실패: ${getErrorMessage(e)}`);
    }
  };

  // ===== 알람별 개별 설정 =====
  const [facCode, setFacCode] = useState('');
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [keyword, setKeyword] = useState('');
  const [cacheFilter, setCacheFilter] = useState(''); // '' | 'Y' | 'N'
  const [detail, setDetail] = useState(null);
  const seqRef = useRef(0);

  const loadAlarms = async (fac = facCode) => {
    const seq = ++seqRef.current;
    if (!fac) { setRows([]); setLoading(false); return; }
    setLoading(true);
    try {
      const list = (await admConfigApi.alarmList(fac)) ?? [];
      // 매뉴얼 요약 캐시 상태도 같이 — 실패하면 캐시 정보 없이 보여 준다
      let cacheMap = {};
      try {
        const items = (await admConfigApi.manualCacheList(fac)) ?? [];
        items.forEach((it) => { cacheMap[it.cache_key] = it; });
      } catch {
        cacheMap = {};
        console.warn('[알람별 설정] 매뉴얼 캐시 상태 조회 실패 — 캐시 컬럼 없이 표시');
      }
      if (seq !== seqRef.current) return;
      const defaultThreshold = parseInt(thresholdRef.current, 10) || 3;
      setRows(list.map((r, i) => {
        const cached = cacheMap[alarmNmToCacheKey(r.alarm_nm)];
        const custom = r.use_yn !== null && r.use_yn !== undefined;
        return {
          key: `${r.alarm_cd}-${i}`,
          fac_code: fac,
          alarm_cd: r.alarm_cd,
          alarm_nm: r.alarm_nm,
          total_occurred: r.total_occurred,
          use_yn: custom ? r.use_yn : 'Y',
          threshold: r.threshold !== null && r.threshold !== undefined ? r.threshold : defaultThreshold,
          isCustom: custom,
          cache_updated_at: cached ? cached.updated_at : null,
          manual_summary: cached ? cached.manual_summary : null,
        };
      }));
    } catch (e) {
      if (seq === seqRef.current) toast.error(getErrorMessage(e));
    } finally {
      if (seq === seqRef.current) setLoading(false);
    }
  };
  // 알람 관리 화면 왼쪽에서 고른 설비를 따라간다 (2026-12-03)
  useEffect(() => {
    if (initialFacCode && initialFacCode !== facCode) { setFacCode(initialFacCode); loadAlarms(initialFacCode); }
  }, [initialFacCode]); // eslint-disable-line react-hooks/exhaustive-deps


  const patchRow = (key, patch) => setRows((list) => list.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  // 원본 화면은 alarm_cd를 빼고 보내서 서버(alarm_cd 기준 저장/삭제)와 맞지 않았다 — 목록의 alarm_cd를 같이 보낸다
  const saveRow = async (r) => {
    try {
      await admConfigApi.alarmSave({
        facCode: r.fac_code,
        alarm_cd: r.alarm_cd,
        alarm_nm: r.alarm_nm,
        use_yn: r.use_yn,
        threshold: parseInt(r.threshold, 10) || 3,
      });
      toast.success('저장되었습니다.');
      loadAlarms();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const resetRow = async (r) => {
    if (!(await confirm(`[${r.alarm_nm}] 개별 설정을 지우고 전역 기본값을 따르게 하시겠습니까?`))) return;
    try {
      await admConfigApi.alarmDelete({ facCode: r.fac_code, alarm_cd: r.alarm_cd, alarm_nm: r.alarm_nm });
      loadAlarms();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  // 캐시만 지운다 — 새 요약은 이 알람이 다음에 반복 기준을 넘을 때 자동 생성된다
  const clearCache = async (r) => {
    if (!(await confirm({
      title: '매뉴얼 캐시 삭제',
      message: `[${r.alarm_nm}] 캐시된 매뉴얼 요약을 지우시겠습니까?\n다음에 이 알람이 반복 기준을 넘으면 새로 생성됩니다.`,
      confirmText: '삭제',
      danger: true,
    }))) return;
    try {
      await admConfigApi.manualCacheDelete(r.fac_code, r.alarm_nm);
      loadAlarms();
    } catch (e) {
      toast.error(`캐시 삭제 실패: ${getErrorMessage(e)}`);
    }
  };

  const visibleRows = useMemo(() => {
    const kw = keyword.trim();
    return rows.filter((d) => {
      if (kw && !(d.alarm_nm || '').includes(kw)) return false;
      if (cacheFilter === 'Y' && !d.cache_updated_at) return false;
      if (cacheFilter === 'N' && d.cache_updated_at) return false;
      return true;
    });
  }, [rows, keyword, cacheFilter]);

  return (
    <div className="sset-notify">
      <div className="sset-card">
        <div className="sset-card-title">반복 알람 매뉴얼 자동안내 — 전역 기본값</div>
        <div className="sset-filter-row" style={{ marginBottom: 0 }}>
          <label>전체 사용 여부</label>
          <select value={enabled} onChange={(e) => setEnabled(e.target.value)}>
            <option value="Y">Y — 사용함 (기본값)</option>
            <option value="N">N — 전체 사용 안 함</option>
          </select>
          <label style={{ marginLeft: 8 }}>기본 기준 발생 건수</label>
          <input type="number" min={1} value={threshold} onChange={(e) => setThreshold(e.target.value)} style={{ width: 70 }} />
          <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={saveConfig}>저장</button>
          <span className="sset-small">{configResult}</span>
        </div>
        <div className="sset-hint">
          전체 사용 여부를 N으로 하면 아래 알람별 설정과 상관없이 매뉴얼 자동안내 기능 자체가 전부 꺼집니다.
          기준 발생 건수는 아래에서 개별 설정을 안 한 알람에 적용되는 기본값입니다.
        </div>
      </div>

      <div className="sset-card sset-alarm-card">
        <div className="sset-card-title">
          알람별 개별 설정
          <div className="sset-inline-actions">
            <select
              className="sset-select-sm"
              value={facCode}
              onChange={(e) => { setFacCode(e.target.value); loadAlarms(e.target.value); }}
            >
              <option value="">설비를 선택하세요</option>
              {facilities.map((f) => <option key={f.fac_code} value={f.fac_code}>{f.fac_code} - {f.fac_name}</option>)}
            </select>
            <button type="button" className="ui-btn ui-btn-sm" onClick={() => loadAlarms()}>
              <IconRefresh size={13} />새로고침
            </button>
          </div>
        </div>
        <div className="sset-filter-row">
          <input
            type="text"
            placeholder="알람 내용 검색"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            style={{ width: 220 }}
          />
          <select value={cacheFilter} onChange={(e) => setCacheFilter(e.target.value)}>
            <option value="">매뉴얼 캐시: 전체</option>
            <option value="Y">생성됨</option>
            <option value="N">- 없음</option>
          </select>
          {loading && <span className="sset-muted sset-small">불러오는 중…</span>}
        </div>
        <div className="sset-table-scroll sset-alarm-scroll">
          <table className="sset-tbl is-sticky">
            <thead>
              <tr>
                <th>알람 내용</th>
                <th style={{ width: 100, textAlign: 'center' }}>누적 발생</th>
                <th style={{ width: 100 }}>사용 여부</th>
                <th style={{ width: 100 }}>기준 건수</th>
                <th style={{ width: 190, textAlign: 'center' }}>매뉴얼 캐시</th>
                <th style={{ width: 230, textAlign: 'center' }}>관리</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.length === 0 && (
                <tr><td colSpan={6}><div className="sset-empty">{facCode ? '데이터가 없습니다' : '설비를 선택하세요'}</div></td></tr>
              )}
              {visibleRows.map((r) => (
                <tr key={r.key} onDoubleClick={() => setDetail(r)} title="더블클릭하면 캐시된 매뉴얼 요약을 봅니다">
                  <td>
                    {r.alarm_nm}
                    {!r.isCustom && <span className="sset-light sset-small"> (기본값 사용중)</span>}
                  </td>
                  <td className="is-center">{r.total_occurred}</td>
                  <td>
                    <select className="sset-cell-input" value={r.use_yn} onChange={(e) => patchRow(r.key, { use_yn: e.target.value })}>
                      <option value="Y">Y</option>
                      <option value="N">N</option>
                    </select>
                  </td>
                  <td>
                    <input
                      type="number"
                      min={1}
                      className="sset-cell-input"
                      value={r.threshold}
                      onChange={(e) => patchRow(r.key, { threshold: e.target.value })}
                    />
                  </td>
                  <td className="is-center">
                    {r.cache_updated_at
                      ? <span className="sset-badge is-y" title={String(r.cache_updated_at)}>생성됨</span>
                      : <span className="sset-badge is-n">- 없음(다음 발생시 생성)</span>}
                  </td>
                  <td>
                    <div className="sset-inline-actions is-center">
                      <button type="button" className="ui-btn ui-btn-sm ui-btn-outline-blue" onClick={() => saveRow(r)}>저장</button>
                      <button type="button" className="ui-btn ui-btn-sm" onClick={() => resetRow(r)}>기본값</button>
                      <button
                        type="button"
                        className="ui-btn ui-btn-sm ui-btn-outline-red"
                        title="캐시를 지우면 다음에 이 알람이 반복될 때 매뉴얼 요약을 새로 생성합니다"
                        onClick={() => clearCache(r)}
                      >
                        캐시삭제
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sset-info-box">
        <strong>우선순위</strong> — 알람별로 설정을 지정하면 그게 우선 적용되고, 지정 안 한 알람은 위 전역 기본값을 따릅니다.<br />
        <strong>원복</strong> — &quot;기본값&quot; 버튼을 누르면 개별 설정을 지우고 다시 전역 기본값을 따르게 됩니다.
      </div>

      <Modal open={detail !== null} title="알람별 매뉴얼 요약" width={640} onClose={() => setDetail(null)}>
        {detail && (
          <div className="sset-detail">
            <div className="sset-detail-inline">
              <div className="sset-detail-field">
                <div className="sset-detail-label">알람 내용</div>
                <div className="sset-detail-value">{detail.alarm_nm || '-'}</div>
              </div>
              <div className="sset-detail-field">
                <div className="sset-detail-label">캐시 생성시각</div>
                <div className="sset-detail-value">
                  {detail.cache_updated_at ? formatDateTime(detail.cache_updated_at) : '아직 생성되지 않음'}
                </div>
              </div>
            </div>
            <div className="sset-detail-field is-block">
              <div className="sset-detail-label">캐시된 원인/조치 요약</div>
              <div className="sset-detail-value">
                {detail.manual_summary || '아직 캐시된 매뉴얼 요약이 없습니다. (이 알람이 반복 기준을 넘으면 자동 생성됩니다)'}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
