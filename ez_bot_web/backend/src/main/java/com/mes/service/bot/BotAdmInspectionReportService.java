package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotAdmInspectionReport;

public interface BotAdmInspectionReportService {

    List<Map<String, Object>> getList(Map<String, Object> param);

    void insertReport(BotAdmInspectionReport domain);

    void updateReport(BotAdmInspectionReport domain);

    void deleteReport(Long id);

    /** 엑셀 임포트 — 파싱된 행들을 한 번에 등록(전부 source='CHATBOT'으로 저장됨). 등록 건수를 돌려준다. */
    int importFromExcel(List<BotAdmInspectionReport> rows, String createdBy);
}
