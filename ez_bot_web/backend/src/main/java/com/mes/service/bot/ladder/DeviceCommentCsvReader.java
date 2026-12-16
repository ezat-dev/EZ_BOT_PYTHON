package com.mes.service.bot.ladder;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * 디바이스 코멘트 CSV 읽기 — GX Works의 "디바이스 코멘트" 내보내기(또는 직접 만든 2열 표).
 *
 * <ul>
 *   <li>구분자: 탭이 있으면 탭, 없으면 쉼표. 큰따옴표 감싸기 지원.</li>
 *   <li>머리줄: 칸 중에 "Device"/"디바이스"와 "Comment"/"코멘트"/"설명"이 있는 줄을 찾아 그 열을 쓴다.
 *       머리줄이 없으면 1열 = 디바이스, 2열 = 코멘트.</li>
 *   <li>디바이스 칸이 디바이스 모양(영문 1~3자 + 숫자/16진수, 예: M170, X4A, SM400, D100.F)이 아니거나
 *       코멘트가 빈 줄은 건너뛴다. 같은 디바이스가 여러 번 나오면 마지막 것을 쓴다.</li>
 * </ul>
 * 인코딩은 래더 CSV와 같이 {@link LadderCsvReader#decode}로 판별한다.
 */
public final class DeviceCommentCsvReader {

    private static final Pattern DEVICE = Pattern.compile("^[A-Z]{1,3}[0-9A-F]+(\\.[0-9A-F])?$");
    private static final Pattern DEVICE_HEADER = Pattern.compile("(?i)^(device( name)?|디바이스(명)?|주소)$");
    private static final Pattern COMMENT_HEADER = Pattern.compile("(?i)^(comment|코멘트|설명|이름)$");

    /** @param device 대문자 디바이스, @param comment 앞뒤 공백 뺀 코멘트(최대 200자) */
    public record Entry(String device, String comment) {
    }

    /** @param entries 읽은 것, @param skipped 건너뛴 데이터 줄 수 */
    public record Result(List<Entry> entries, int skipped) {
    }

    private DeviceCommentCsvReader() {
    }

    public static Result read(byte[] bytes) {
        return parse(LadderCsvReader.decode(bytes));
    }

    public static Result parse(String text) {
        String[] lines = text.split("\r\n|\r|\n");
        char delim = text.indexOf('\t') >= 0 ? '\t' : ',';

        int devCol = 0;
        int comCol = 1;
        int start = 0;
        for (int i = 0; i < Math.min(lines.length, 20); i++) {
            List<String> cells = split(lines[i], delim);
            int d = indexOf(cells, DEVICE_HEADER);
            int c = indexOf(cells, COMMENT_HEADER);
            if (d >= 0 && c >= 0) {
                devCol = d;
                comCol = c;
                start = i + 1;
                break;
            }
        }

        Map<String, String> map = new LinkedHashMap<>();
        int skipped = 0;
        for (int i = start; i < lines.length; i++) {
            if (lines[i].isBlank()) continue;
            List<String> cells = split(lines[i], delim);
            String device = cells.size() > devCol ? cells.get(devCol).trim().toUpperCase(Locale.ROOT) : "";
            String comment = cells.size() > comCol ? cells.get(comCol).trim() : "";
            if (!DEVICE.matcher(device).matches() || comment.isEmpty()) {
                skipped++;
                continue;
            }
            map.put(device, comment.length() > 200 ? comment.substring(0, 200) : comment);
        }
        List<Entry> entries = new ArrayList<>();
        map.forEach((d, c) -> entries.add(new Entry(d, c)));
        return new Result(entries, skipped);
    }

    private static int indexOf(List<String> cells, Pattern p) {
        for (int i = 0; i < cells.size(); i++) {
            if (p.matcher(cells.get(i).trim()).matches()) return i;
        }
        return -1;
    }

    /** 한 줄을 구분자로 나눈다(큰따옴표 안의 구분자는 칸의 일부, "" 는 " ). */
    static List<String> split(String line, char delim) {
        List<String> cells = new ArrayList<>();
        StringBuilder cell = new StringBuilder();
        boolean inQuotes = false;
        for (int i = 0; i < line.length(); i++) {
            char ch = line.charAt(i);
            if (inQuotes) {
                if (ch == '"') {
                    if (i + 1 < line.length() && line.charAt(i + 1) == '"') {
                        cell.append('"');
                        i++;
                    } else {
                        inQuotes = false;
                    }
                } else {
                    cell.append(ch);
                }
            } else if (ch == '"') {
                inQuotes = true;
            } else if (ch == delim) {
                cells.add(cell.toString());
                cell.setLength(0);
            } else {
                cell.append(ch);
            }
        }
        cells.add(cell.toString());
        return cells;
    }
}
