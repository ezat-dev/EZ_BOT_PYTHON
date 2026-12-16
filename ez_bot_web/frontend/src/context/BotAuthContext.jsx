import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { getBotMe } from '../api/bot/botMainApi';

const BotAuthContext = createContext(null);

const GUEST = {
  loginId: 'guest',
  registered: false,
  userName: null,
  gradeCode: null,
  isAdmin: false,
  isMainAdmin: false,
  perms: {},
};

/**
 * EZ BOT 관리 포털의 "나는 누구이고 무엇을 볼 수 있나".
 *
 * SCADA 쪽 AuthContext(로그인 여부)와는 기준이 다르다. 로그인 자체는 SCADA 로그인을 쓰지만,
 * 등급과 메뉴 권한은 서버가 세션의 로그인 ID로 bot_mst_user / bot_adm_permission을 보고
 * 판단한다(/bot/main/me). 그래서 여기서는 그 응답을 받아 두기만 하고 직접 판정하지 않는다 —
 * 판정 규칙(canViewMenu)만 한곳에 둔다.
 */
export function BotAuthProvider({ children }) {
  const [me, setMe] = useState(null);
  const [error, setError] = useState(null);

  const reload = useCallback(() => {
    setError(null);
    return getBotMe()
      .then((data) => setMe({ ...GUEST, ...data, perms: data?.perms ?? {} }))
      .catch((e) => {
        // 서버가 죽었을 때 메뉴를 다 열어 주면 안 된다 — 게스트로 두고 오류만 알린다.
        setMe(GUEST);
        setError(e);
      });
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  /** main.jsp의 `isMainAdmin || perms[...]` 판정과 같다. */
  const canViewMenu = useCallback(
    (item) => {
      if (!me || !item) return false;
      if (me.isMainAdmin) return true;
      if (item.mainAdminOnly) return false;
      return Boolean(item.perm && me.perms[item.perm]);
    },
    [me],
  );

  return (
    <BotAuthContext.Provider value={{ me, loading: me === null, error, reload, canViewMenu }}>
      {children}
    </BotAuthContext.Provider>
  );
}

export function useBotAuth() {
  const ctx = useContext(BotAuthContext);
  if (!ctx) {
    throw new Error('useBotAuth는 BotAuthProvider 내부에서만 사용할 수 있습니다.');
  }
  return ctx;
}
