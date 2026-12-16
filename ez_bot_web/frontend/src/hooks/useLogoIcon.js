import { useEffect, useState } from 'react';
import { logoIconApi } from '../api/bot/sysPyApi';

/**
 * 시스템 설정 › 로고/아이콘 관리에 등록된 이미지 (2026-12-03)
 *   logo — 관리 포털 좌측 상단, icon — 챗봇 런처 버튼·브라우저 탭 아이콘
 * 등록이 없거나 불러오지 못하면 null → 화면은 기본 모양(빨간 마크 + EZ BOT, 로봇 그림)을 쓴다.
 * 한 번 받아 온 값은 모듈에 두고 같이 쓴다. 로고를 바꾸면 refreshLogoIcon()으로 다시 읽는다.
 */
let cache = null;
let pending = null;
const listeners = new Set();

function urlOf(type, info) {
  if (!info?.exists) return null;
  // 파일 이름이 바뀔 때만 주소가 바뀌게 — 매번 Date.now()를 붙이면 화면마다 다시 받는다
  const base = logoIconApi.imageUrl(type).replace(/\?t=\d+$/, '');
  return `${base}?v=${encodeURIComponent(info.filename || '1')}`;
}

function load(force = false) {
  if (cache && !force) return Promise.resolve(cache);
  if (pending && !force) return pending;
  pending = logoIconApi
    .config()
    .then((c) => ({ logo: urlOf('logo', c?.logo), icon: urlOf('icon', c?.icon) }))
    .catch(() => ({ logo: null, icon: null }))
    .then((v) => {
      cache = v;
      pending = null;
      listeners.forEach((fn) => fn(v));
      return v;
    });
  return pending;
}

export function refreshLogoIcon() {
  return load(true);
}

export default function useLogoIcon() {
  const [v, setV] = useState(cache || { logo: null, icon: null });
  useEffect(() => {
    listeners.add(setV);
    load().then(setV);
    return () => listeners.delete(setV);
  }, []);
  return v;
}
