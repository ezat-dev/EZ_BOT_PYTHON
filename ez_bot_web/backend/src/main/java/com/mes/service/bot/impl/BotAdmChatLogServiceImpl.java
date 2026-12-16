package com.mes.service.bot.impl;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.CellStyle;
import org.apache.poi.ss.usermodel.FillPatternType;
import org.apache.poi.ss.usermodel.IndexedColors;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotAdmChatLogDao;
import com.mes.service.bot.BotAdmChatLogService;

import jakarta.servlet.http.HttpServletResponse;

@Service
public class BotAdmChatLogServiceImpl implements BotAdmChatLogService {

    @Autowired
    private BotAdmChatLogDao botAdmChatLogDao;

    @Override
    public List<Map<String, Object>> getChatLogList(Map<String, Object> param) {
        return botAdmChatLogDao.getChatLogList(param);
    }

    @Override
    public void exportExcel(Map<String, Object> param, HttpServletResponse response) throws Exception {
        List<Map<String, Object>> list = botAdmChatLogDao.getChatLogList(param);

        try (Workbook wb = new XSSFWorkbook()) {
            Sheet sheet = wb.createSheet("대화이력");

            String[] headers = {"ID", "세션ID", "질문", "답변", "소스", "일시"};
            Row headerRow = sheet.createRow(0);
            CellStyle headerStyle = wb.createCellStyle();
            headerStyle.setFillForegroundColor(IndexedColors.GREY_25_PERCENT.getIndex());
            headerStyle.setFillPattern(FillPatternType.SOLID_FOREGROUND);
            for (int i = 0; i < headers.length; i++) {
                Cell cell = headerRow.createCell(i);
                cell.setCellValue(headers[i]);
                cell.setCellStyle(headerStyle);
            }

            int rowNum = 1;
            for (Map<String, Object> row : list) {
                Row dataRow = sheet.createRow(rowNum++);
                dataRow.createCell(0).setCellValue(str(row.get("id")));
                dataRow.createCell(1).setCellValue(str(row.get("session_id")));
                dataRow.createCell(2).setCellValue(str(row.get("question")));
                dataRow.createCell(3).setCellValue(str(row.get("answer")));
                dataRow.createCell(4).setCellValue(str(row.get("source")));
                dataRow.createCell(5).setCellValue(str(row.get("created_at")));
            }

            for (int i = 0; i < headers.length; i++) {
                sheet.autoSizeColumn(i);
            }

            response.setContentType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
            response.setHeader("Content-Disposition", attachment("대화이력.xlsx"));
            wb.write(response.getOutputStream());
        }
    }

    private static String str(Object v) {
        return v != null ? v.toString() : "";
    }

    /**
     * 한글 파일명 Content-Disposition 값.
     * 원본은 filename="%EB%8C%80..."(URL 인코딩)만 줬다. 그 모양은 남기고(botFile.js가 풀어 읽는다)
     * 표준 filename*(RFC 5987, UTF-8)도 붙여 어느 클라이언트든 한글 이름을 제대로 받게 한다.
     */
    private static String attachment(String filename) {
        String encoded = URLEncoder.encode(filename, StandardCharsets.UTF_8).replace("+", "%20");
        return "attachment; filename=\"" + encoded + "\"; filename*=UTF-8''" + encoded;
    }
}
