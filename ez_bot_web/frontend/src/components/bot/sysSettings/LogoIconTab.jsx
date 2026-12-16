import { useEffect, useRef, useState } from 'react';
import { IconUpload } from '@tabler/icons-react';
import { logoIconApi, pyErrorMessage } from '../../../api/bot/sysPyApi';
import { useToast } from '../../common/Toast';
import { refreshLogoIcon } from '../../../hooks/useLogoIcon';

const ITEMS = [
  { type: 'logo', title: '메인 로고', name: '로고', hint: '관리 포털 좌측 상단에 표시됩니다. 배경이 투명한 PNG 권장.' },
  { type: 'icon', title: '챗봇 런처 아이콘', name: '아이콘', hint: '모든 페이지 우측 하단 플로팅 버튼에 표시됩니다. 정사각형 이미지 권장.' },
];

/**
 * 시스템 설정 > 로고/아이콘 관리 — 파이썬 /logo-icon/* 로 미리보기·업로드.
 * 여기서 바꾸면 전체 사용자에게 공통으로 적용된다.
 */
export default function LogoIconTab() {
  const toast = useToast();
  // { logo: { status: 'loading'|'ok'|'none'|'error', src } , icon: … }
  const [preview, setPreview] = useState({ logo: { status: 'loading' }, icon: { status: 'loading' } });
  const fileRefs = { logo: useRef(null), icon: useRef(null) };
  const [uploading, setUploading] = useState(null);

  const load = async () => {
    try {
      const res = await logoIconApi.config();
      const one = (type) => (res?.[type]?.exists
        ? { status: 'ok', src: logoIconApi.imageUrl(type) }
        : { status: 'none' });
      setPreview({ logo: one('logo'), icon: one('icon') });
    } catch {
      setPreview({ logo: { status: 'error' }, icon: { status: 'error' } });
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const upload = async (item) => {
    const input = fileRefs[item.type].current;
    if (!input?.files?.length) { toast.error('파일을 선택해주세요.'); return; }
    setUploading(item.type);
    try {
      await logoIconApi.upload(item.type, input.files[0]);
      refreshLogoIcon();   // 좌측 상단 로고·챗봇 버튼에 바로 반영
      toast.success(`${item.name} 업로드 완료`);
      input.value = '';
      load();
    } catch (e) {
      toast.error(pyErrorMessage(e, '업로드 실패'));
    } finally {
      setUploading(null);
    }
  };

  return (
    <>
      {ITEMS.map((item) => {
        const p = preview[item.type];
        return (
          <div key={item.type} className="sset-card">
            <div className="sset-card-title">{item.title}</div>
            <div className="sset-hint" style={{ marginTop: 0, marginBottom: 10 }}>{item.hint}</div>
            <div className="sset-logo-box">
              {p.status === 'loading' && <span className="sset-light sset-small">불러오는 중...</span>}
              {p.status === 'ok' && <img src={p.src} alt={item.title} />}
              {p.status === 'none' && <span className="sset-light sset-small">등록된 {item.name} 없음 (기본값 표시중)</span>}
              {p.status === 'error' && <span className="sset-red sset-small">조회 실패 (파이썬 API 확인 필요)</span>}
            </div>
            <div className="sset-inline-actions">
              <input type="file" accept="image/*" ref={fileRefs[item.type]} />
              <button
                type="button"
                className="ui-btn ui-btn-sm ui-btn-primary"
                onClick={() => upload(item)}
                disabled={uploading !== null}
              >
                <IconUpload size={13} />{uploading === item.type ? '업로드 중…' : `${item.name} 업로드`}
              </button>
            </div>
          </div>
        );
      })}

      <div className="sset-info-box">
        <strong>적용 범위</strong> — 여기서 바꾸면 관리자 개인 설정이 아니라, 전체 사용자에게 공통으로 적용됩니다.
      </div>
    </>
  );
}
