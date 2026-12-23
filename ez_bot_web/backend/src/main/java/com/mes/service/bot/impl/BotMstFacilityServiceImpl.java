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

    /** 설비코드 — 영문 대문자·숫자·-·_ 50자 이내 (PLC 연결·MES 매핑·알람 등 다른 표가 이 코드로 설비를 찾는다) */
    private static final java.util.regex.Pattern FAC_CODE = java.util.regex.Pattern.compile("[A-Z0-9][A-Z0-9_-]{0,49}");

    // 2026-12-22: 등록 화면이 설비코드를 보내지 않아 "fac_code cannot be null" 로 막히던 문제 — 화면에 칸을 넣고 여기서 확인한다
    @Override
    public void saveFacility(BotMstFacility domain) {
        if (domain.getId() == null) {
            String code = domain.getFac_code() == null ? "" : domain.getFac_code().trim().toUpperCase();
            if (code.isEmpty()) {
                throw new IllegalArgumentException("설비코드를 입력해주세요.");
            }
            if (!FAC_CODE.matcher(code).matches()) {
                throw new IllegalArgumentException("설비코드는 영문·숫자·-·_ 로 50자 이내여야 합니다. (예: BATCH-02)");
            }
            if (botMstFacilityDao.countByFacCode(code) > 0) {
                throw new IllegalArgumentException("이미 있는 설비코드입니다: " + code + " (비활성 설비 포함)");
            }
            domain.setFac_code(code);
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
