import { Fragment, useState } from 'react';
import { IconPlugConnected, IconPlus } from '@tabler/icons-react';
import admSysApi from '../../../api/bot/admSysApi';
import { getErrorMessage } from '../../../api/bot/botApi';
import Modal, { FormField, FormGrid, FormSection } from '../../common/Modal';
import { useToast } from '../../common/Toast';
import { useConfirm } from '../../common/ConfirmDialog';

const DB_TYPE_GROUPS = [
  {
    label: 'MariaDB / MySQL',
    options: [
      ['MARIADB_10', 'MariaDB 10.x 이상 (권장)'],
      ['MARIADB_5', 'MariaDB / MySQL 5.x'],
    ],
  },
  {
    label: 'MSSQL',
    options: [
      ['MSSQL_2008', 'MSSQL 2008 ~ 2019'],
      ['MSSQL_2022', 'MSSQL 2022 이상'],
      ['MSSQL_2000', 'MSSQL 2000 ~ 2005 (구버전, 접속 보장 안 됨)'],
    ],
  },
  {
    label: 'Oracle',
    options: [
      ['ORACLE_12', 'Oracle 12c ~ 19c'],
      ['ORACLE_21', 'Oracle 21c 이상'],
      ['ORACLE_11', 'Oracle 11g 이하 (조회 문법 미지원)'],
    ],
  },
  {
    label: 'PostgreSQL',
    options: [
      ['POSTGRES', 'PostgreSQL 9.x 이상'],
    ],
  },
];

// DB 종류별 기본 포트 — 종류를 바꿀 때 포트가 이전 종류의 기본값이면 새 기본값으로 바꿔 준다
const DEFAULT_PORT = { MSSQL: 1433, ORACLE: 1521, POSTGRES: 5432, MARIADB: 3306 };
const defaultPortOf = (dbType = '') =>
  DEFAULT_PORT[Object.keys(DEFAULT_PORT).find((k) => dbType.startsWith(k))] ?? 3306;

// 스키마 칸 안내 — Oracle은 서비스명(SID 접속은 "SID:ORCL"), MSSQL/PG는 데이터베이스명
const DB_NAME_HINT = { ORACLE: 'ORCLPDB (SID면 SID:ORCL)', MSSQL: 'DB명', POSTGRES: 'DB명' };
const dbNameHintOf = (dbType = '') =>
  DB_NAME_HINT[Object.keys(DB_NAME_HINT).find((k) => dbType.startsWith(k))] ?? 'htms';

// 출처 종류 (2026-11-28 연동 출처 일원화)
const SOURCE_KINDS = [
  ['MES_DB', 'MES DB — 이력·기준정보 동기화'],
  ['SCADA_DB', 'SCADA DB — 태그 정의·설비상태조회'],
  ['PLC_API', 'C# PLC 게이트웨이 — PLC 접속 목록(tb_plc)'],
  ['BIGDATA_API', 'EZ BigData 수집기 (API)'],
];
const KIND_LABEL = { MES_DB: 'MES', SCADA_DB: 'SCADA', PLC_API: 'PLC API', BIGDATA_API: '수집기' };
const isApiOnly = (kind) => kind === 'BIGDATA_API';
const hasApiUrl = (kind) => kind === 'BIGDATA_API' || kind === 'PLC_API' || kind === 'SCADA_DB';

const EMPTY_FORM = {
  srcDb: '', srcLabel: '', sourceKind: 'MES_DB', isSameServer: 'N', accessType: 'DIRECT_SELECT', sortOrder: 10, useYn: 'Y',
  dbType: 'MARIADB_10', dbHost: '', dbPort: 3306, dbName: '', dbSchema: '', credEnvKey: '', apiBaseUrl: '',
};

/** .env 계정 키 상태 — 값은 받지 않고 "있음/없음"만 */
function CredStatus({ s }) {
  const entries = Object.entries(s.credStatus ?? {});
  if (!s.credEnvKey) return <span className="sset-red">미설정</span>;
  return (
    <span>
      <code>{s.credEnvKey}</code>{' '}
      {entries.map(([k, ok]) => (
        <span key={k} className={`sset-badge ${ok ? 'is-y' : 'is-n'}`} title={k}>{k.slice(s.credEnvKey.length + 1)} {ok ? '있음' : '없음'}</span>
      ))}
    </span>
  );
}

/**
 * 시스템 설정 > DB 접속 설정 — 연동 출처(bot_adm_source) 등록/수정/삭제 + 접속 정보.
 * 2026-11-28: 출처 종류(MES/SCADA/PLC API/수집기)·실제 스키마 이름을 따로 두고, 계정·비밀번호는 화면에서 받지 않는다
 *   — ez_bot/.env 의 {계정 키}_USERNAME / {계정 키}_PASSWORD (수집기는 {계정 키}_API_KEY). 화면에는 있음/없음만 보인다.
 *
 * @param sources       접속정보 포함 소스 목록(/source/conn/list/Q_S) — 화면(SysSettingsPage)이 들고 있다
 * @param reloadSources 소스를 바꾼 뒤 부른다(다른 탭의 소스 드롭다운도 같이 바뀐다)
 */
export default function DbSourceTab({ sources, loaded, reloadSources }) {
  const [openSrc, setOpenSrc] = useState(() => new Set());   // [+]로 펼친 출처
  const toast = useToast();
  const confirm = useConfirm();

  const [modal, setModal] = useState(null); // null | 'add' | 'edit'
  const [form, setForm] = useState(EMPTY_FORM);
  const [dbNameTouched, setDbNameTouched] = useState(false);
  const [connResult, setConnResult] = useState(null); // { ok, text }
  const [saving, setSaving] = useState(false);

  const isEdit = modal === 'edit';
  const apiOnly = isApiOnly(form.sourceKind);
  const isSame = !apiOnly && form.isSameServer === 'Y';

  const openModal = (mode, s) => {
    if (mode === 'edit') {
      setForm({
        srcDb: s.srcDb,
        srcLabel: s.srcLabel ?? '',
        sourceKind: s.sourceKind || 'MES_DB',
        isSameServer: s.isSameServer ?? 'N',
        accessType: s.accessType || 'DIRECT_SELECT',
        sortOrder: s.sortOrder ?? 10,
        useYn: s.useYn ?? 'Y',
        dbType: s.dbType || 'MARIADB_10',
        dbHost: s.dbHost ?? '',
        dbPort: s.dbPort || 3306,
        dbName: s.dbName || (s.isSameServer === 'Y' ? '' : s.srcDb),
        dbSchema: s.dbSchema ?? '',
        credEnvKey: s.credEnvKey ?? '',
        apiBaseUrl: s.apiBaseUrl ?? '',
      });
    } else {
      setForm(EMPTY_FORM);
    }
    // 수정은 이미 실제 스키마 값이 있으니 자동 채움을 끄고, 신규는 스키마명을 따라가게 둔다
    setDbNameTouched(mode === 'edit');
    setConnResult(null);
    setModal(mode);
  };

  const setField = (name, value) => setForm((f) => ({ ...f, [name]: value }));

  // 신규 등록: 스키마(dbName)를 직접 고치기 전까지는 스키마명(srcDb)을 그대로 따라간다
  const setSrcDb = (value) => setForm((f) => ({ ...f, srcDb: value, ...(dbNameTouched ? {} : { dbName: value }) }));

  const save = async () => {
    const srcDb = form.srcDb.trim();
    const srcLabel = form.srcLabel.trim();
    if (!srcDb || !srcLabel) { toast.error('출처 키와 표시명은 필수입니다.'); return; }
    if (!/^[A-Za-z0-9_]{1,50}$/.test(srcDb)) { toast.error('출처 키는 영문·숫자·_ 만 쓸 수 있습니다.'); return; }

    const param = {
      srcDb,
      srcLabel,
      sourceKind: form.sourceKind,
      isSameServer: apiOnly ? 'N' : form.isSameServer,
      // 같은 서버: 실제 스키마 / 별도 서버 MariaDB: 접속 DB 이름과 같게
      dbSchema: isSame ? (form.dbSchema.trim() || srcDb) : (form.dbType.startsWith('MARIADB') ? (form.dbName || '').trim() : form.dbSchema.trim()),
      accessType: apiOnly ? 'API' : form.accessType,
      sortOrder: parseInt(form.sortOrder, 10) || 10,
      useYn: isEdit ? form.useYn : 'Y',
    };
    // 접속 정보 — 별도 서버면 DB 위치, 공통으로 계정 키(.env)·API 주소
    Object.assign(param, {
      credEnvKey: form.credEnvKey.trim(),
      apiBaseUrl: hasApiUrl(form.sourceKind) ? form.apiBaseUrl.trim() : '',
      ...(!isSame && !apiOnly ? {
        dbType: form.dbType,
        dbHost: form.dbHost,
        dbPort: parseInt(form.dbPort, 10) || defaultPortOf(form.dbType),
        dbName: form.dbName || srcDb,
      } : { dbType: null, dbHost: null, dbPort: null, dbName: null }),
    });

    setSaving(true);
    try {
      const msg = isEdit ? await admSysApi.updateSource(param) : await admSysApi.insertSource(param);
      {
        // 원본도 접속 정보 저장 결과와 상관없이 창을 닫고 목록을 다시 불렀다 — 실패만 알려 준다
        try {
          await admSysApi.saveSourceConn(param);
        } catch (e) {
          toast.error(`접속 정보 저장 실패: ${getErrorMessage(e)}`);
        }
      }
      toast.success(msg);
      setModal(null);
      reloadSources();
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (srcDb) => {
    if (!(await confirm({ title: '소스 삭제', message: `[${srcDb}] 소스를 삭제하시겠습니까?`, confirmText: '삭제', danger: true }))) return;
    try {
      toast.success(await admSysApi.deleteSource(srcDb));
      reloadSources();
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const testConnection = async () => {
    setConnResult({ ok: null, text: '연결 테스트 중...' });
    try {
      await admSysApi.testSourceConn({
        srcDb: form.srcDb,
        dbType: form.dbType,
        dbHost: form.dbHost,
        dbPort: form.dbPort,
        dbName: form.dbName,
        credEnvKey: form.credEnvKey.trim(),
      });
      setConnResult({ ok: true, text: '연결 성공' });
    } catch (e) {
      setConnResult({ ok: false, text: `연결 실패: ${getErrorMessage(e)}` });
    }
  };

  return (
    <>
      <div className="sset-card">
        <div className="sset-card-title">
          연동 출처 / 접속 정보
          <button type="button" className="ui-btn ui-btn-sm ui-btn-primary" onClick={() => openModal('add')}>
            <IconPlus size={13} />소스 추가
          </button>
        </div>

        {!loaded && <div className="sset-empty">로딩 중...</div>}
        {loaded && sources.length === 0 && <div className="sset-empty">등록된 소스가 없습니다.</div>}
        {/* 2026-12-02: 카드 → 표. 첫 줄에 종류·DB·IP·포트·스키마, [+]를 누르면 나머지(서버 구분·접근 방식·계정·API) */}
        {sources.length > 0 && (
          <div className="sset-src-scroll">
            <table className="ui-grid-table sset-src-table">
              <colgroup>
                <col style={{ width: 34 }} /><col style={{ width: 120 }} /><col style={{ minWidth: 120 }} /><col style={{ width: 70 }} />
                <col style={{ width: 96 }} /><col style={{ width: 150 }} /><col style={{ width: 52 }} /><col style={{ width: 100 }} />
                <col style={{ width: 44 }} /><col style={{ width: 132 }} />
              </colgroup>
              <thead>
                <tr><th></th><th>출처 키</th><th>이름</th><th>종류</th><th>DB 종류</th><th>IP · 주소</th><th>포트</th><th>스키마</th><th>사용</th><th>관리</th></tr>
              </thead>
              <tbody>
                {sources.map((s) => {
                  const same = s.isSameServer === 'Y';
                  const api = isApiOnly(s.sourceKind);
                  const open = openSrc.has(s.srcDb);
                  const toggle = () => setOpenSrc((o) => { const n = new Set(o); if (n.has(s.srcDb)) n.delete(s.srcDb); else n.add(s.srcDb); return n; });
                  return (
                    <Fragment key={s.srcDb}>
                      <tr className={open ? 'is-open' : ''}>
                        <td className="is-c"><button type="button" className="sset-src-toggle" onClick={toggle} title={open ? '접기' : '자세히'}>{open ? '-' : '+'}</button></td>
                        <td className="is-mono">{s.srcDb}</td>
                        <td><b>{s.srcLabel}</b></td>
                        <td className="is-c">{KIND_LABEL[s.sourceKind] ?? s.sourceKind}</td>
                        <td>{api ? 'API' : same ? '챗봇 DB' : (s.dbType || '-')}</td>
                        <td>{api ? (s.apiBaseUrl || <span className="sset-red">미설정</span>) : same ? '같은 서버' : (s.dbHost || <span className="sset-red">미설정</span>)}</td>
                        <td className="is-c">{api || same ? '-' : (s.dbPort || '-')}</td>
                        <td>{api ? '-' : (same ? (s.dbSchema || s.srcDb) : (s.dbName || s.srcDb))}</td>
                        <td className="is-c">{s.useYn}</td>
                        <td className="is-c">
                          <span className="sset-inline-actions">
                            <button type="button" className="ui-btn ui-btn-sm" onClick={() => openModal('edit', s)}>수정</button>
                            <button type="button" className="ui-btn ui-btn-sm" onClick={() => remove(s.srcDb)}>삭제</button>
                          </span>
                        </td>
                      </tr>
                      {open && (
                        <tr className="sset-src-detail">
                          <td />
                          <td colSpan={9}>
                            <div className="sset-src-detail-grid">
                              {!api && <div><label>서버</label><span>{same ? '같은 서버 — 챗봇 DB 연결로 조회' : '별도 서버'}</span></div>}
                              <div><label>접근 방식</label><span>{s.accessType || '-'}</span></div>
                              <div><label>{api ? 'API 키(.env)' : '계정(.env)'}</label><CredStatus s={s} /></div>
                              {!api && s.apiBaseUrl && <div><label>API</label><span>{s.apiBaseUrl}</span></div>}
                              {!api && same && <div><label>실제 스키마</label><span>{s.dbSchema || s.srcDb}</span></div>}
                              {s.hasTablePassword === 'Y' && <div className="sset-red">표에 비밀번호가 남아 있습니다 — 계정 키를 지정해 저장하면 지워집니다</div>}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="sset-info-box">
        <strong>같은 서버(Y)</strong> — 챗봇 DB와 같은 MariaDB. 실제 스키마 이름으로 조회합니다(서버가 바뀌면 N으로 바꾸고 접속 정보 입력).<br />
        <strong>같은 서버(N)</strong> — 별도 서버. 접속 정보 입력 후 연결 테스트를 해주세요.<br />
        <strong>계정·비밀번호</strong> — 화면·DB에 저장하지 않습니다. <code>ez_bot/.env</code> 에 <code>{'{계정 키}'}_USERNAME</code>, <code>{'{계정 키}'}_PASSWORD</code>
        (수집기는 <code>{'{계정 키}'}_API_KEY</code>)를 넣고, 여기에는 계정 키만 적습니다.<br />
        <strong>소스 삭제</strong> — 해당 소스의 매핑이 있으면 동기화가 동작하지 않습니다.
      </div>

      <Modal
        open={modal !== null}
        title={isEdit ? '연동 출처 수정' : '연동 출처 추가'}
        width={560}
        onClose={() => setModal(null)}
        busy={saving}
        footer={(
          <>
            {!isSame && !apiOnly && (
              <button type="button" className="ui-btn sset-btn-test" onClick={testConnection} disabled={saving}>
                <IconPlugConnected size={15} />연결 테스트
              </button>
            )}
            <button type="button" className="ui-btn" onClick={() => setModal(null)} disabled={saving}>취소</button>
            <button type="button" className="ui-btn ui-btn-primary" onClick={save} disabled={saving}>
              {saving ? '저장 중…' : '저장'}
            </button>
          </>
        )}
      >
        <FormField label="출처 키" required hint="이 출처를 가리키는 이름(영문·숫자·_). 등록 후 변경 불가. 실제 스키마 이름과 달라도 됩니다.">
          <input
            type="text"
            value={form.srcDb}
            maxLength={50}
            placeholder="예: mes_main, scada_dj, htms"
            disabled={isEdit}
            onChange={(e) => setSrcDb(e.target.value)}
          />
        </FormField>
        <FormField label="표시명" required>
          <input type="text" value={form.srcLabel} placeholder="예: 자체 MES, 기존 MES" onChange={(e) => setField('srcLabel', e.target.value)} />
        </FormField>
        <FormField label="출처 종류" required>
          <select value={form.sourceKind} onChange={(e) => setField('sourceKind', e.target.value)}>
            {SOURCE_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </FormField>
        {!apiOnly && <FormGrid>
          <FormField label="챗봇 DB와 같은 서버" required>
            <select value={form.isSameServer} onChange={(e) => setField('isSameServer', e.target.value)}>
              <option value="Y">Y — 같은 서버 (cross-schema)</option>
              <option value="N">N — 별도 서버</option>
            </select>
          </FormField>
          <FormField label="접근 방식">
            <select value={form.accessType} onChange={(e) => setField('accessType', e.target.value)}>
              <option value="DIRECT_SELECT">DIRECT_SELECT</option>
              <option value="API_VIEW">API_VIEW</option>
            </select>
          </FormField>
        </FormGrid>}
        {isSame && (
          <FormField label="실제 스키마" required hint="챗봇 DB 서버 안의 스키마 이름 (예: ez_scada). 비우면 출처 키와 같게 저장합니다.">
            <input type="text" value={form.dbSchema} maxLength={64} placeholder={form.srcDb || 'ez_scada'}
                   onChange={(e) => setField('dbSchema', e.target.value)} />
          </FormField>
        )}
        {hasApiUrl(form.sourceKind) && (
          <FormField label="API 주소" hint={form.sourceKind === 'SCADA_DB' ? 'SCADA 실시간 값 API (예: http://192.168.1.101:5050)' : '예: http://192.168.1.102:8090'}>
            <input type="text" value={form.apiBaseUrl} maxLength={200} onChange={(e) => setField('apiBaseUrl', e.target.value)} />
          </FormField>
        )}
        {(apiOnly || !isSame) && (
          <FormField label={apiOnly ? 'API 키 이름(.env)' : '계정 키(.env)'}
                     hint={apiOnly ? '.env 의 {키}_API_KEY 를 씁니다 (예: BIGDATA → BIGDATA_API_KEY)'
                                   : '.env 의 {키}_USERNAME / {키}_PASSWORD 를 씁니다 (예: SRC_HTMS)'}>
            <input type="text" value={form.credEnvKey} maxLength={64} placeholder={apiOnly ? 'BIGDATA' : 'SRC_HTMS'}
                   onChange={(e) => setField('credEnvKey', e.target.value.toUpperCase())} />
          </FormField>
        )}
        <FormGrid>
          <FormField label="정렬 순서">
            <input type="number" min={1} value={form.sortOrder} onChange={(e) => setField('sortOrder', e.target.value)} />
          </FormField>
          {isEdit ? (
            <FormField label="사용 여부">
              <select value={form.useYn} onChange={(e) => setField('useYn', e.target.value)}>
                <option value="Y">Y</option>
                <option value="N">N</option>
              </select>
            </FormField>
          ) : <div />}
        </FormGrid>

        {!isSame && !apiOnly && (
          <>
            <FormSection>DB 접속 정보</FormSection>
            <FormField label="DB 종류">
              <select
                value={form.dbType}
                onChange={(e) => {
                  const next = e.target.value;
                  setForm((f) => ({
                    ...f,
                    dbType: next,
                    ...(Number(f.dbPort) === defaultPortOf(f.dbType) || !f.dbPort ? { dbPort: defaultPortOf(next) } : {}),
                  }));
                }}
              >
                {DB_TYPE_GROUPS.map((g) => (
                  <optgroup key={g.label} label={g.label}>
                    {g.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </optgroup>
                ))}
              </select>
            </FormField>
            <div className="sset-form-grid-3">
              <FormField label="스키마">
                <input
                  type="text"
                  value={form.dbName}
                  placeholder={dbNameHintOf(form.dbType)}
                  onChange={(e) => { setDbNameTouched(true); setField('dbName', e.target.value); }}
                />
              </FormField>
              <FormField label="포트">
                <input type="number" value={form.dbPort} onChange={(e) => setField('dbPort', e.target.value)} />
              </FormField>
              <FormField label="호스트" required>
                <input type="text" value={form.dbHost} placeholder="192.168.1.101" onChange={(e) => setField('dbHost', e.target.value)} />
              </FormField>
            </div>
            {connResult && (
              <div className={`sset-conn-result${connResult.ok === true ? ' is-ok' : ''}${connResult.ok === false ? ' is-fail' : ''}`}>
                {connResult.text}
              </div>
            )}
          </>
        )}
      </Modal>
    </>
  );
}
