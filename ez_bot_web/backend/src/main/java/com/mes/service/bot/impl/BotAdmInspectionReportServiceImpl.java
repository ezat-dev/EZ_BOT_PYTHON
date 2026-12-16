package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotAdmInspectionReportDao;
import com.mes.domain.bot.BotAdmInspectionReport;
import com.mes.service.bot.BotAdmInspectionReportService;

@Service
public class BotAdmInspectionReportServiceImpl implements BotAdmInspectionReportService {

    @Autowired
    private BotAdmInspectionReportDao botAdmInspectionReportDao;

    @Override
    public List<Map<String, Object>> getList(Map<String, Object> param) {
        return botAdmInspectionReportDao.getList(param);
    }

    @Override
    public void insertReport(BotAdmInspectionReport domain) {
        botAdmInspectionReportDao.insertReport(domain);
    }

    @Override
    public void updateReport(BotAdmInspectionReport domain) {
        botAdmInspectionReportDao.updateReport(domain);
    }

    @Override
    public void deleteReport(Long id) {
        botAdmInspectionReportDao.deleteReport(id);
    }

    // 원본과 같이 트랜잭션 없이 한 행씩 등록한다(중간에 실패하면 앞 행들은 남는다).
    @Override
    public int importFromExcel(List<BotAdmInspectionReport> rows, String createdBy) {
        int count = 0;
        for (BotAdmInspectionReport row : rows) {
            row.setCreated_by(createdBy);
            botAdmInspectionReportDao.insertReport(row);  // insertReport 안에서 source='CHATBOT' 고정됨
            count++;
        }
        return count;
    }
}
