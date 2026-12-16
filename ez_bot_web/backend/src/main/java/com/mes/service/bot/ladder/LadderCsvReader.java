package com.mes.service.bot.ladder;

import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.Charset;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * GX Works에서 내보낸 래더 instruction-list CSV를 읽는다.
 *
 * <p>파일 모양(실제 내보내기 기준):</p>
 * <pre>
 * "(Untitled Project)"
 * "PLC Information:"  "QCPU (Q mode) Q03UDV"
 * "Step No."  "Line Statement"  "Instruction"  "I/O(Device)"  "Blank"  "PI Statement"  "Note"
 * "0"  "[Title]…"  ""  ""  …
 * "8"  ""  "LD"  "X0F"  …
 * </pre>
 * <ul>
 *   <li>구분자는 탭, 칸은 큰따옴표로 감싸져 있다(안의 큰따옴표는 "" 두 개).</li>
 *   <li>"Step No." 머리줄 다음부터가 데이터다. 칸이 4개 미만인 줄은 건너뛴다(파이썬 레퍼런스와 같음).</li>
 *   <li>인코딩: 원본은 UTF-16LE(BOM 있음)이다. 파이썬 레퍼런스는 미리 UTF-8로 바꾼 파일을 읽었다 —
 *       여기서는 BOM(UTF-16LE/BE, UTF-8)을 보고, BOM이 없으면 UTF-8로 읽어 보고 깨지면 MS949로 읽는다.</li>
 * </ul>
 */
public final class LadderCsvReader {

    private static final String HEADER_FIRST_CELL = "Step No.";
    private static final Charset MS949 = Charset.forName("MS949");

    private LadderCsvReader() {
    }

    public static List<LadderRow> read(InputStream in) throws IOException {
        return parseRows(decode(in.readAllBytes()));
    }

    /** BOM → UTF-8 → MS949 순으로 판별해 문자열로 바꾼다. */
    public static String decode(byte[] bytes) {
        if (bytes.length >= 2 && (bytes[0] & 0xFF) == 0xFF && (bytes[1] & 0xFF) == 0xFE) {
            return new String(bytes, 2, bytes.length - 2, StandardCharsets.UTF_16LE);
        }
        if (bytes.length >= 2 && (bytes[0] & 0xFF) == 0xFE && (bytes[1] & 0xFF) == 0xFF) {
            return new String(bytes, 2, bytes.length - 2, StandardCharsets.UTF_16BE);
        }
        if (bytes.length >= 3 && (bytes[0] & 0xFF) == 0xEF && (bytes[1] & 0xFF) == 0xBB && (bytes[2] & 0xFF) == 0xBF) {
            return new String(bytes, 3, bytes.length - 3, StandardCharsets.UTF_8);
        }
        try {
            return StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(bytes))
                    .toString();
        } catch (CharacterCodingException e) {
            return new String(bytes, MS949);
        }
    }

    /** 문자열 전체를 줄·칸으로 나누고, 머리줄 다음의 데이터 줄만 LadderRow로 만든다. */
    public static List<LadderRow> parseRows(String text) {
        List<LadderRow> rows = new ArrayList<>();
        boolean headerSeen = false;
        for (List<String> cells : splitTsv(text)) {
            if (cells.size() < 4) continue;
            if (HEADER_FIRST_CELL.equals(cells.get(0))) {
                headerSeen = true;
                continue;
            }
            if (!headerSeen) continue;
            rows.add(new LadderRow(cells.get(0), cells.get(1), cells.get(2), cells.get(3)));
        }
        return rows;
    }

    /**
     * 화면에 보여 줄 표 — 원문 전체를 줄·칸으로 나눈다(파싱과 달리 칸 수가 적은 줄도 버리지 않는다).
     *
     * @param preamble "Step No." 머리줄 앞의 줄들(프로젝트명·PLC 형식 등) — 칸을 탭으로 다시 이어 한 줄로
     * @param header   머리줄 칸들(없으면 빈 목록)
     * @param rows     머리줄 다음 줄들(머리줄이 없으면 전체)
     */
    public record Table(List<String> preamble, List<String> header, List<List<String>> rows) {
    }

    public static Table table(String text) {
        List<String> preamble = new ArrayList<>();
        List<String> header = List.of();
        List<List<String>> rows = new ArrayList<>();
        List<List<String>> lines = splitTsv(text == null ? "" : text);
        boolean headerSeen = lines.stream().anyMatch(c -> !c.isEmpty() && HEADER_FIRST_CELL.equals(c.get(0)));
        boolean inBody = !headerSeen;
        for (List<String> cells : lines) {
            if (!inBody) {
                if (!cells.isEmpty() && HEADER_FIRST_CELL.equals(cells.get(0))) {
                    header = cells;
                    inBody = true;
                } else {
                    preamble.add(String.join("\t", cells).strip());
                }
                continue;
            }
            rows.add(cells);
        }
        return new Table(preamble, header, rows);
    }

    /**
     * 탭 구분 + 큰따옴표 감싸기 규칙으로 나눈다(파이썬 csv.reader(delimiter="\t")와 같은 규칙).
     * 따옴표 안의 탭·줄바꿈은 칸의 일부로 본다. CRLF/LF 모두 줄 끝으로 본다.
     */
    static List<List<String>> splitTsv(String text) {
        List<List<String>> lines = new ArrayList<>();
        List<String> cells = new ArrayList<>();
        StringBuilder cell = new StringBuilder();
        boolean inQuotes = false;
        boolean lineHasContent = false;

        int n = text.length();
        for (int i = 0; i < n; i++) {
            char c = text.charAt(i);
            if (inQuotes) {
                if (c == '"') {
                    if (i + 1 < n && text.charAt(i + 1) == '"') {
                        cell.append('"');
                        i++;
                    } else {
                        inQuotes = false;
                    }
                } else {
                    cell.append(c);
                }
                continue;
            }
            switch (c) {
                case '"' -> {
                    inQuotes = true;
                    lineHasContent = true;
                }
                case '\t' -> {
                    cells.add(cell.toString());
                    cell.setLength(0);
                    lineHasContent = true;
                }
                case '\r' -> {
                    // CRLF의 CR — 다음 LF에서 줄을 끝낸다. 단독 CR도 줄 끝으로 본다.
                    if (i + 1 >= n || text.charAt(i + 1) != '\n') {
                        lineHasContent = endLine(lines, cells, cell, lineHasContent);
                        cells = new ArrayList<>();
                    }
                }
                case '\n' -> {
                    lineHasContent = endLine(lines, cells, cell, lineHasContent);
                    cells = new ArrayList<>();
                }
                default -> {
                    cell.append(c);
                    lineHasContent = true;
                }
            }
        }
        endLine(lines, cells, cell, lineHasContent || cell.length() > 0);
        return lines;
    }

    private static boolean endLine(List<List<String>> lines, List<String> cells, StringBuilder cell, boolean hasContent) {
        if (hasContent) {
            cells.add(cell.toString());
            lines.add(cells);
        }
        cell.setLength(0);
        return false;
    }
}
