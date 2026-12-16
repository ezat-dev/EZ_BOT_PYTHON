package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotMstUserDao;
import com.mes.domain.bot.BotMstUser;
import com.mes.service.bot.BotMstUserService;

@Service
public class BotMstUserServiceImpl implements BotMstUserService {

    @Autowired
    private BotMstUserDao botMstUserDao;

    @Override
    public Map<String, Object> getUserByLoginId(String loginId) {
        if (loginId == null || loginId.isEmpty()) return null;
        return botMstUserDao.getUserByLoginId(loginId);
    }

    @Override
    public boolean isAdmin(String loginId) {
        Map<String, Object> user = getUserByLoginId(loginId);
        if (user == null) return false;
        String gradeCode = String.valueOf(user.get("gradeCode"));  // user_val_009: 0/1/2/3
        return "2".equals(gradeCode) || "3".equals(gradeCode);
    }

    @Override
    public boolean isMainAdmin(String loginId) {
        Map<String, Object> user = getUserByLoginId(loginId);
        if (user == null) return false;
        return "3".equals(String.valueOf(user.get("gradeCode")));
    }

    // ===== 사용자 관리 화면(mst_user) =====

    @Override
    public List<Map<String, Object>> getUserList(Map<String, Object> param) {
        return botMstUserDao.getUserList(param);
    }

    @Override
    public List<Map<String, Object>> getBusoList() {
        return botMstUserDao.getBusoList();
    }

    @Override
    public void saveUser(BotMstUser domain) {
        if (domain.getId() == null) {
            botMstUserDao.insertUser(domain);
        }
    }

    @Override
    public void updateUser(BotMstUser domain) {
        if (domain.getId() != null) {
            botMstUserDao.updateUser(domain);
        }
    }

    // ez_bot 원본은 /save/Q_D가 항상 deleteUser(use_yn='N')를 불러서 "활성화" 버튼을 눌러도 비활성화됐다.
    // 화면은 {id, use_yn}을 보내므로, use_yn이 있으면 매퍼에 이미 있던 toggleUseYn으로 그 값을 넣는다
    // (설비·알람·패턴 토글과 같은 동작). use_yn 없이 오면 원본처럼 논리삭제한다.
    @Override
    public void deleteUser(BotMstUser domain) {
        if (domain.getUse_yn() != null && !domain.getUse_yn().isEmpty()) {
            botMstUserDao.toggleUseYn(domain);
        } else {
            botMstUserDao.deleteUser(domain);
        }
    }
}
