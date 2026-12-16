package com.mes.service.bot.ladder;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.nio.charset.StandardCharsets;
import java.util.List;

import org.junit.jupiter.api.Test;

class DeviceCommentCsvReaderTest {

    @Test
    void gxWorksStyleWithHeaderAndTabs() {
        String text = "\"Comment\"\r\n"
                + "\"Device Name\"\t\"Comment\"\r\n"
                + "\"M170\"\t\"1실 자동운전 중\"\r\n"
                + "\"x4a\"\t\"도어 닫힘\"\r\n"
                + "\"M999\"\t\"\"\r\n"          // 코멘트 없음 → 건너뜀
                + "\"합계\"\t\"무시\"\r\n";      // 디바이스 모양 아님 → 건너뜀
        DeviceCommentCsvReader.Result r = DeviceCommentCsvReader.parse(text);
        assertEquals(List.of(new DeviceCommentCsvReader.Entry("M170", "1실 자동운전 중"),
                new DeviceCommentCsvReader.Entry("X4A", "도어 닫힘")), r.entries());
        assertEquals(2, r.skipped());
    }

    @Test
    void koreanHeaderCommaSeparatedAndQuotedComma() {
        String text = "설명,디바이스\n\"온도, 상한\",D100\n히터 ON,Y20\n";
        DeviceCommentCsvReader.Result r = DeviceCommentCsvReader.parse(text);
        assertEquals(List.of(new DeviceCommentCsvReader.Entry("D100", "온도, 상한"),
                new DeviceCommentCsvReader.Entry("Y20", "히터 ON")), r.entries());
    }

    @Test
    void noHeaderTwoColumnsAndUtf16Bom() {
        byte[] body = "SM400\t항상 ON\r\nB0AAA\t인터록\r\n".getBytes(StandardCharsets.UTF_16LE);
        byte[] bytes = new byte[body.length + 2];
        bytes[0] = (byte) 0xFF;
        bytes[1] = (byte) 0xFE;
        System.arraycopy(body, 0, bytes, 2, body.length);
        DeviceCommentCsvReader.Result r = DeviceCommentCsvReader.read(bytes);
        assertEquals(2, r.entries().size());
        assertEquals("인터록", r.entries().get(1).comment());
    }
}
