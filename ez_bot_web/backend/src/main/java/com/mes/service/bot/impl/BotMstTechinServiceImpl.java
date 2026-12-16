package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotMstTechinDao;
import com.mes.domain.bot.BotMstTechin;
import com.mes.service.bot.BotMstTechinService;

@Service
public class BotMstTechinServiceImpl implements BotMstTechinService {

    @Autowired
    private BotMstTechinDao botMstTechinDao;

    @Override
    public List<Map<String, Object>> getTechinList(Map<String, Object> param) {
        return botMstTechinDao.getTechinList(param);
    }

    @Override
    public List<Map<String, Object>> getHtList() {
        return botMstTechinDao.getHtList();
    }

    @Override
    public void saveTechin(BotMstTechin domain) {
        if (domain.getId() == null) {
            botMstTechinDao.insertTechin(domain);
        }
    }

    @Override
    public void updateTechin(BotMstTechin domain) {
        if (domain.getId() != null) {
            botMstTechinDao.updateTechin(domain);
        }
    }

    // 기술루트(techin_val_001)가 없으면 활성/비활성 토글만 — 원본 그대로
    @Override
    public void deleteTechin(BotMstTechin domain) {
        if (domain.getTechin_val_001() == null) {
            botMstTechinDao.toggleUseYn(domain);
        }
    }
}
