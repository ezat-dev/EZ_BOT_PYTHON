package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotAdmMaintenanceHistoryDao;
import com.mes.domain.bot.BotAdmMaintenanceHistory;
import com.mes.service.bot.BotAdmMaintenanceHistoryService;

@Service
public class BotAdmMaintenanceHistoryServiceImpl implements BotAdmMaintenanceHistoryService {

    @Autowired
    private BotAdmMaintenanceHistoryDao botAdmMaintenanceHistoryDao;

    @Override
    public List<Map<String, Object>> getHistoryList(Map<String, Object> param) {
        return botAdmMaintenanceHistoryDao.getHistoryList(param);
    }

    @Override
    public void saveHistory(BotAdmMaintenanceHistory domain) {
        botAdmMaintenanceHistoryDao.insertHistory(domain);
    }

    @Override
    public void updateHistory(BotAdmMaintenanceHistory domain) {
        botAdmMaintenanceHistoryDao.updateHistory(domain);
    }

    // 화면에서 {id, use_yn}만 보내는 토글(활성/비활성) 요청
    @Override
    public void deleteHistory(BotAdmMaintenanceHistory domain) {
        botAdmMaintenanceHistoryDao.toggleUseYn(domain);
    }
}
