package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotMstFacilityDao;
import com.mes.domain.bot.BotMstFacility;
import com.mes.domain.bot.BotMstFacilityComment;
import com.mes.service.bot.BotMstFacilityService;

@Service
public class BotMstFacilityServiceImpl implements BotMstFacilityService {

    @Autowired
    private BotMstFacilityDao botMstFacilityDao;

    @Override
    public List<Map<String, Object>> getFacilityList(Map<String, Object> param) {
        return botMstFacilityDao.getFacilityList(param);
    }

    // ===== 설비 관리 화면(mst_facility) =====

    @Override
    public List<Map<String, Object>> getFacTypeList() {
        return botMstFacilityDao.getFacTypeList();
    }

    @Override
    public void saveFacility(BotMstFacility domain) {
        if (domain.getId() == null) {
            botMstFacilityDao.insertFacility(domain);
        }
    }

    @Override
    public void updateFacility(BotMstFacility domain) {
        if (domain.getId() != null) {
            botMstFacilityDao.updateFacility(domain);
        }
    }

    // 토글 버튼은 {id, use_yn}만 보내서 fac_name이 비어 있다 — 그 경우에만 토글로 처리(원본 그대로)
    @Override
    public void deleteFacility(BotMstFacility domain) {
        if (domain.getFac_name() == null) {
            botMstFacilityDao.toggleUseYn(domain);
        }
    }

    @Override
    public List<Map<String, Object>> getCommentList(Map<String, Object> param) {
        return botMstFacilityDao.getCommentList(param);
    }

    @Override
    public void saveComment(BotMstFacilityComment domain) {
        if (domain.getId() == null) {
            botMstFacilityDao.insertComment(domain);
        }
    }

    @Override
    public void updateComment(BotMstFacilityComment domain) {
        if (domain.getId() != null) {
            botMstFacilityDao.updateComment(domain);
        }
    }

    @Override
    public void deleteComment(BotMstFacilityComment domain) {
        botMstFacilityDao.deleteComment(domain);
    }
}
