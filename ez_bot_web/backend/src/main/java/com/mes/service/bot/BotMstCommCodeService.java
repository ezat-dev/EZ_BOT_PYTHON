package com.mes.service.bot;

import java.util.List;

import com.mes.domain.bot.BotMstCommCode;
import com.mes.domain.bot.BotMstCommCodeComment;

public interface BotMstCommCodeService {

    // ── 그룹(부모) ──────────────────────────
    List<BotMstCommCode> getGroups();
    void addGroup(BotMstCommCode dto);
    void modifyGroup(Long id, BotMstCommCode dto);
    void deleteGroup(Long id);

    // ── 코드값(자식) ────────────────────────
    List<BotMstCommCodeComment> getCodes(String groupCode);
    void addCode(BotMstCommCodeComment dto);
    void modifyCode(Long id, BotMstCommCodeComment dto);
    void deleteCode(Long id);
}
