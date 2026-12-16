package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstUser;

public interface BotMstUserService {

    /** 로그인 ID로 사용자 1명(id, userName, loginId, gradeName, gradeCode). 없으면 null. */
    Map<String, Object> getUserByLoginId(String loginId);

    /** 등급 2(관리자) 또는 3(메인관리자) */
    boolean isAdmin(String loginId);

    /** 등급 3(메인관리자) — 모든 화면 허용, 권한 설정 화면은 이 등급만 */
    boolean isMainAdmin(String loginId);

    // ===== 사용자 관리 화면(mst_user) =====

    List<Map<String, Object>> getUserList(Map<String, Object> param);

    List<Map<String, Object>> getBusoList();

    /** 신규 등록(id가 없을 때만) — 사용여부는 항상 'Y'로 시작한다. */
    void saveUser(BotMstUser domain);

    /** 수정(id가 있을 때만) */
    void updateUser(BotMstUser domain);

    /** 활성/비활성 토글 — use_yn이 실려 오면 그 값으로, 없으면 논리삭제(use_yn='N'). */
    void deleteUser(BotMstUser domain);
}
