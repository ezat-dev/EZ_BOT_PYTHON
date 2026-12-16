package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotMstCorpDao;
import com.mes.domain.bot.BotMstCorp;
import com.mes.service.bot.BotMstCorpService;

@Service
public class BotMstCorpServiceImpl implements BotMstCorpService {

    @Autowired
    private BotMstCorpDao botMstCorpDao;

    @Override
    public List<Map<String, Object>> getCorpList(Map<String, Object> param) {
        return botMstCorpDao.getCorpList(param);
    }

    @Override
    public List<Map<String, Object>> getGubnList() {
        return botMstCorpDao.getGubnList();
    }

    @Override
    public void saveCorp(BotMstCorp domain) {
        botMstCorpDao.insertCorp(domain);
    }

    @Override
    public void updateCorp(BotMstCorp domain) {
        botMstCorpDao.updateCorp(domain);
    }

    // 거래처명(corp_val_001)이 없으면 활성/비활성 토글만 — 원본 그대로
    @Override
    public void deleteCorp(BotMstCorp domain) {
        if (domain.getCorp_val_001() == null) {
            botMstCorpDao.toggleUseYn(domain);
        }
    }
}
