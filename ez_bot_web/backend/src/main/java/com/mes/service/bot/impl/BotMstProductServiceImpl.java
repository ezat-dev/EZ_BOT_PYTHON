package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotMstProductDao;
import com.mes.domain.bot.BotMstProduct;
import com.mes.service.bot.BotMstProductService;

@Service
public class BotMstProductServiceImpl implements BotMstProductService {

    @Autowired
    private BotMstProductDao botMstProductDao;

    @Override
    public List<Map<String, Object>> getProductList(Map<String, Object> param) {
        return botMstProductDao.getProductList(param);
    }

    @Override
    public List<Map<String, Object>> getCorpList() {
        return botMstProductDao.getCorpList();
    }

    @Override
    public List<Map<String, Object>> getGubnList() {
        return botMstProductDao.getGubnList();
    }

    @Override
    public void saveProduct(BotMstProduct domain) {
        if (domain.getId() == null) {
            botMstProductDao.insertProduct(domain);
        }
    }

    @Override
    public void updateProduct(BotMstProduct domain) {
        if (domain.getId() != null) {
            botMstProductDao.updateProduct(domain);
        }
    }

    // 제품명(prd_val_001)이 없으면 활성/비활성 토글만 — 원본 그대로
    @Override
    public void deleteProduct(BotMstProduct domain) {
        if (domain.getPrd_val_001() == null) {
            botMstProductDao.toggleUseYn(domain);
        }
    }
}
