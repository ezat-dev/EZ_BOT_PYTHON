package com.mes.common.session;

import java.util.Map;

import jakarta.servlet.http.HttpSession;

/**
 * EZ BOT 관리화면이 로그인 사용자를 알아내는 곳.
 *
 * <p>
 * ez_bot(JSP)에는 자체 로그인이 없었다. MES에 로그인하면 MES가 세션에 {@code loginEmp}
 * (Map, "id" = 로그인 ID)를 넣어 두고, ez_bot은 그 ID로 bot_mst_user(user_val_011)를 찾아
 * 등급(user_val_009)과 bot_adm_permission 권한을 판단했다.
 * </p>
 *
 * <p>
 * ez_mate에서는 SCADA 로그인({@code ScadaController.login})이 같은 모양으로 loginEmp를 넣어 준다.
 * 판단 기준은 그대로 bot_mst_user다 — 세션은 "누구인지"만 알려 준다.
 * ez_bot 컨트롤러마다 흩어져 있던 세션 읽기 코드는 전부 이 클래스로 모은다.
 * </p>
 */
public final class BotLoginSession {

    /** MES 시절과 같은 세션 속성 이름. 바꾸면 ez_bot 쪽 규칙과 어긋난다. */
    public static final String ATTR = "loginEmp";

    private BotLoginSession() {
    }

    /** 로그인 ID. 세션에 없으면 null(비로그인/게스트). */
    public static String getLoginId(HttpSession session) {
        if (session == null) return null;
        Object attr = session.getAttribute(ATTR);
        if (!(attr instanceof Map<?, ?> loginEmp)) return null;
        Object id = loginEmp.get("id");
        return id == null ? null : id.toString();
    }
}
