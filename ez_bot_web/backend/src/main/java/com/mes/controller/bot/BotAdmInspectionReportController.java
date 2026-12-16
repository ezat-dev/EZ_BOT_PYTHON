package com.mes.controller.bot;

import java.io.IOException;
import java.io.OutputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.DataFormatter;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.ss.usermodel.WorkbookFactory;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import com.mes.common.response.ApiResponse;
import com.mes.common.session.BotLoginSession;
import com.mes.domain.bot.BotAdmInspectionReport;
import com.mes.service.bot.BotAdmInspectionReportService;

import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;

/**
 * 점검보고서 관리(bot_adm_inspection_report) — ez_bot adm_inspection_report.jsp의 API. URL은 원본 그대로다.
 *
 * <ul>
 *   <li>메인 데이터는 추후 MES와 주기적 동기화 예정(source='MES')이지만, 지금은 챗봇에서 직접
 *       추가/삭제한다(source='CHATBOT' — 매퍼에서 고정).</li>
 *   <li>삭제는 논리삭제(use_yn='N')다.</li>
 *   <li>엑셀 내려받기/올리기의 열 순서: 점검일자, 설비코드, 설비명, 점검자, 점검내용, 이상유무, 조치사항.
 *       올리기는 첫 행(헤더)을 건너뛰고, 점검일자가 빈 행도 건너뛴다.</li>
 * </ul>
 * 예외는 BotExceptionHandler가 받는다.
 */
@RestController
@RequestMapping("/bot/adm/inspectionReport")
public class BotAdmInspectionReportController {

    @Autowired
    private BotAdmInspectionReportService botAdmInspectionReportService;

    /** 사용자별 설비 제한(2026-12-07) — 목록 응답은 BotScopeResponseAdvice 가, 엑셀은 여기서 거른다 */
    @Autowired
    private com.mes.service.bot.BotFacilityScope botFacilityScope;

    @GetMapping("/list")
    public ApiResponse<List<Map<String, Object>>> getList(@RequestParam(required = false) String facCode,
                                                           @RequestParam(required = false) String startDate,
                                                           @RequestParam(required = false) String endDate,
                                                           @RequestParam(required = false) String searchVal) {
        return ApiResponse.success(botAdmInspectionReportService.getList(buildParam(facCode, startDate, endDate, searchVal)));
    }

    /** id가 없으면 등록, 있으면 수정 */
    @PostMapping("/save")
    public ApiResponse<String> save(@RequestBody BotAdmInspectionReport dto, HttpSession session) {
        dto.setCreated_by(BotLoginSession.getLoginId(session));
        if (dto.getId() == null) {
            botAdmInspectionReportService.insertReport(dto);
        } else {
            botAdmInspectionReportService.updateReport(dto);
        }
        return ApiResponse.success("저장되었습니다.");
    }

    /** 원본과 같이 폼 파라미터(id=…)로 받는다 — JSON 본문이 아니다. */
    @PostMapping("/delete")
    public ApiResponse<String> delete(@RequestParam Long id) {
        botAdmInspectionReportService.deleteReport(id);
        return ApiResponse.success("삭제되었습니다.");
    }

    /** 엑셀 내려받기 — 지금 조회 조건 그대로 내보낸다. 응답 본문이 xlsx 파일(점검보고서.xlsx)이다. */
    @GetMapping("/export")
    public void export(@RequestParam(required = false) String facCode,
                       @RequestParam(required = false) String startDate,
                       @RequestParam(required = false) String endDate,
                       @RequestParam(required = false) String searchVal,
                       HttpServletResponse response, HttpSession session) throws IOException {
        List<Map<String, Object>> rows = botFacilityScope.filter(BotLoginSession.getLoginId(session),
                botAdmInspectionReportService.getList(buildParam(facCode, startDate, endDate, searchVal)), "facCode");

        try (XSSFWorkbook wb = new XSSFWorkbook()) {
            Sheet sheet = wb.createSheet("점검보고서");
            String[] headers = { "점검일자", "설비코드", "설비명", "점검자", "점검내용", "이상유무", "조치사항" };
            Row headerRow = sheet.createRow(0);
            for (int i = 0; i < headers.length; i++) headerRow.createCell(i).setCellValue(headers[i]);

            int r = 1;
            for (Map<String, Object> row : rows) {
                Row excelRow = sheet.createRow(r++);
                excelRow.createCell(0).setCellValue(str(row.get("inspectionDate")));
                excelRow.createCell(1).setCellValue(str(row.get("facCode")));
                excelRow.createCell(2).setCellValue(str(row.get("facName")));
                excelRow.createCell(3).setCellValue(str(row.get("inspector")));
                excelRow.createCell(4).setCellValue(str(row.get("content")));
                excelRow.createCell(5).setCellValue("Y".equals(row.get("abnormalYn")) ? "이상" : "정상");
                excelRow.createCell(6).setCellValue(str(row.get("actionTaken")));
            }
            for (int i = 0; i < headers.length; i++) sheet.autoSizeColumn(i);

            response.setContentType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
            response.setHeader("Content-Disposition", attachment("점검보고서.xlsx"));
            try (OutputStream os = response.getOutputStream()) {
                wb.write(os);
            }
        }
    }

    /** 엑셀 올리기 — 파싱해서 전부 source='CHATBOT'으로 등록(insertReport 안에서 고정됨). 결과는 "N건 등록되었습니다." */
    @PostMapping("/import")
    public ApiResponse<String> importExcel(@RequestParam("file") MultipartFile file, HttpSession session) throws Exception {
        List<BotAdmInspectionReport> rows = new ArrayList<>();
        DataFormatter formatter = new DataFormatter();

        try (Workbook wb = WorkbookFactory.create(file.getInputStream())) {
            Sheet sheet = wb.getSheetAt(0);
            for (int i = 1; i <= sheet.getLastRowNum(); i++) {  // 0번째 행(헤더)은 스킵
                Row row = sheet.getRow(i);
                if (row == null) continue;

                String inspectionDate = cellStr(formatter, row, 0);
                if (inspectionDate == null || inspectionDate.trim().isEmpty()) continue;  // 빈 행 스킵

                BotAdmInspectionReport dto = new BotAdmInspectionReport();
                dto.setInspection_date(inspectionDate.trim());
                dto.setFac_code(cellStr(formatter, row, 1));
                dto.setFac_name(cellStr(formatter, row, 2));
                dto.setInspector(cellStr(formatter, row, 3));
                dto.setContent(cellStr(formatter, row, 4));
                String abnormal = cellStr(formatter, row, 5);
                dto.setAbnormal_yn(("이상".equals(abnormal) || "Y".equalsIgnoreCase(abnormal)) ? "Y" : "N");
                dto.setAction_taken(cellStr(formatter, row, 6));
                rows.add(dto);
            }
        }

        // 설비가 정해진 사용자는 자기 설비 행만 올릴 수 있다
        String loginId = BotLoginSession.getLoginId(session);
        for (BotAdmInspectionReport dto : rows) {
            if (!botFacilityScope.allows(loginId, dto.getFac_code()) || (botFacilityScope.isRestricted(loginId)
                    && (dto.getFac_code() == null || dto.getFac_code().isBlank()))) {
                throw new com.mes.common.exception.BotScopeDeniedException(
                        "볼 수 없는 설비의 행이 있습니다: " + (dto.getFac_code() == null ? "(설비 없음)" : dto.getFac_code()));
            }
        }
        int count = botAdmInspectionReportService.importFromExcel(rows, loginId);

        return ApiResponse.success(count + "건 등록되었습니다.");
    }

    // ── 내부 헬퍼 ──────────────────────────
    private static Map<String, Object> buildParam(String facCode, String startDate, String endDate, String searchVal) {
        Map<String, Object> param = new HashMap<>();
        param.put("facCode", facCode);
        param.put("startDate", startDate);
        param.put("endDate", endDate);
        param.put("searchVal", searchVal);
        return param;
    }

    private static String cellStr(DataFormatter formatter, Row row, int idx) {
        Cell cell = row.getCell(idx);
        if (cell == null) return null;
        String v = formatter.formatCellValue(cell);
        return v == null ? null : v.trim();
    }

    private static String str(Object v) {
        return v == null ? "" : String.valueOf(v);
    }

    /**
     * 한글 파일명 Content-Disposition 값.
     * 원본은 filename="%EC%A0%90..."(URL 인코딩)만 줬다. 그 모양은 남기고(botFile.js가 풀어 읽는다)
     * 표준 filename*(RFC 5987, UTF-8)도 붙인다.
     */
    private static String attachment(String filename) {
        String encoded = URLEncoder.encode(filename, StandardCharsets.UTF_8).replace("+", "%20");
        return "attachment; filename=\"" + encoded + "\"; filename*=UTF-8''" + encoded;
    }
}
