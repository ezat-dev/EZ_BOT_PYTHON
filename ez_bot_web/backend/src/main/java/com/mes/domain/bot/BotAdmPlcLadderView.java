package com.mes.domain.bot;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import lombok.Data;

/**
 * 디바이스 래더 조회 응답(GET /bot/adm/plc/ladder/device/Q_S).
 *
 * <pre>
 * DeviceView { device, outputs: { "OUT": [OutputView…], "SET": […], "RST": […], … } }
 *   OutputView { outputId, categoryId, categoryCode, categoryName, section, startStepNo, endStepNo, incomplete, tree }
 *     NodeView { id, type, device, compareOp, compareSize, constValue, edge, expandable, expansion?, children[] }
 * </pre>
 *
 * <ul>
 *   <li>expandable — 이 접점 디바이스가 다른 곳에서 출력(코일)으로 쓰인다 → 화면이 "펼치기"로 그 디바이스를 다시 조회한다.</li>
 *   <li>expansion — depth&gt;0으로 조회했을 때 서버가 미리 붙여 준 그 디바이스의 조회 결과(순환은 펼치지 않는다).</li>
 * </ul>
 * 테이블 행이 아니라 새로 만든 중첩 응답이라 키를 camelCase로 둔다.
 */
public final class BotAdmPlcLadderView {

    private BotAdmPlcLadderView() {
    }

    @Data
    public static class DeviceView {
        private String device;
        /** 디바이스 코멘트(bot_adm_plc_device_comment) — 없으면 null */
        private String comment;
        /** 출력 종류(OUT/SET/RST/FF/PLS/PLF) → 출력 목록. 있는 종류만 담는다. */
        private Map<String, List<OutputView>> outputs = new LinkedHashMap<>();
    }

    @Data
    public static class OutputView {
        private Long outputId;
        private Long categoryId;
        private String categoryCode;
        private String categoryName;
        private String section;
        private Integer startStepNo;
        private Integer endStepNo;
        /** 렁에 미등록 명령이 있어 조건이 불완전할 수 있음 */
        private boolean incomplete;
        private NodeView tree;
    }

    @Data
    public static class NodeView {
        private Long id;
        private String type;
        private String device;
        private String compareOp;
        /** 비교 크기 — W(16비트) / D(32비트) / E(실수) / $(문자열). COMPARE만, 크기 저장 전에 파싱한 노드는 null */
        private String compareSize;
        private String constValue;
        private String edge;
        /** device의 코멘트 — 없으면 null */
        private String comment;
        /** 비교의 S2(constValue)가 디바이스면 그 코멘트 */
        private String constComment;
        private boolean expandable;
        /** depth&gt;0일 때만 — 이 접점 디바이스의 조회 결과 */
        private DeviceView expansion;
        private List<NodeView> children = new ArrayList<>();
    }
}
