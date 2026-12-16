package com.mes.service.bot;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.mes.dao.bot.BotAdmPlcIoDao;

/**
 * PLC I/O 마스터(bot_adm_plc_io_point) 관리 — PLC관리 > I/O 마스터 관리 화면.
 *
 * 챗봇은 래더 진단에서 막고 있는 X/Y를 이 표에서 주소로 찾아 기기·단자·전원/COM·점검 메모를 보여준다.
 * M(내부 릴레이)은 "X/Y에서 한 단계"인 것만 두고 linked_devices·link_dir 만 쓴다.
 * 비어 있는 칸은 챗봇이 보여주지 않으므로 아는 칸만 채워도 된다.
 */
@Service
public class BotAdmPlcIoService {

    public static final List<String> IO_KINDS = List.of("IN", "OUT", "AI", "AO", "M");
    private static final Pattern DEVICE = Pattern.compile("^[A-Z]{1,3}[0-9A-F]{1,8}(\\.[0-9A-F])?$");

    /** 텍스트 칸과 최대 길이(테이블 정의와 같다) — 화면에서 보낸 그대로 받는 칸 */
    private static final Map<String, Integer> TEXT_COLS = new LinkedHashMap<>();
    static {
        TEXT_COLS.put("signal_name", 200);
        TEXT_COLS.put("device_name", 200);
        TEXT_COLS.put("location", 200);
        TEXT_COLS.put("device_type", 100);
        TEXT_COLS.put("voltage", 30);
        TEXT_COLS.put("slot_no", 30);
        TEXT_COLS.put("module_name", 100);
        TEXT_COLS.put("channel", 30);
        TEXT_COLS.put("terminal_no", 50);
        TEXT_COLS.put("cable_no", 50);
        TEXT_COLS.put("power_group", 50);
        TEXT_COLS.put("com_group", 50);
        TEXT_COLS.put("check_note", 1000);
        TEXT_COLS.put("output_path", 500);
        TEXT_COLS.put("linked_devices", 500);
    }

    @Autowired
    private BotAdmPlcIoDao dao;

    public List<Map<String, Object>> getList(Long plcId, String ioKind, String searchVal) {
        return dao.getIoPointList(plcId, blankToNull(ioKind), blankToNull(searchVal));
    }

    public List<Map<String, Object>> getCandidates(Long plcId) {
        return dao.getIoCandidates(plcId);
    }

    /**
     * 한 행 저장. origDevice 가 있고 device 와 다르면 주소를 바꾼 것 — 새 주소가 이미 있으면 거부, 아니면 옛 행을 지운다.
     */
    @Transactional("botTransactionManager")
    public void save(Long plcId, Map<String, Object> body, String loginId) {
        String device = normDevice(body.get("device"));
        String orig = body.get("origDevice") == null ? null : normDevice(body.get("origDevice"));
        boolean renamed = orig != null && !orig.equals(device);
        if ((orig == null || renamed) && dao.getIoPoint(plcId, device) != null) {
            throw new IllegalArgumentException(device + " 은(는) 이미 등록돼 있습니다. 목록에서 그 행을 고쳐주세요.");
        }

        String ioKind = upper(body.get("io_kind"));
        if (!IO_KINDS.contains(ioKind)) throw new IllegalArgumentException("구분(IN/OUT/AI/AO/M)을 골라주세요.");

        Map<String, Object> row = new LinkedHashMap<>();
        row.put("plcId", plcId);
        row.put("device", device);
        row.put("io_kind", ioKind);
        for (Map.Entry<String, Integer> c : TEXT_COLS.entrySet()) {
            String v = text(body.get(c.getKey()));
            if (v != null && v.length() > c.getValue()) {
                throw new IllegalArgumentException(label(c.getKey()) + "은(는) " + c.getValue() + "자까지 입력할 수 있습니다.");
            }
            row.put(c.getKey(), v);
        }
        row.put("linked_devices", normDeviceList((String) row.get("linked_devices")));
        row.put("contact_type", oneOf(body.get("contact_type"), "접점", "NO", "NC"));
        row.put("normal_state", oneOf(body.get("normal_state"), "정상 시 상태", "ON", "OFF"));
        row.put("link_dir", oneOf(body.get("link_dir"), "연결 방향", "IN", "OUT", "BOTH"));
        row.put("is_sample", truthy(body.get("is_sample")) ? 1 : 0);
        Object so = body.get("sort_order");
        row.put("sort_order", so == null || String.valueOf(so).isBlank()
                ? dao.getMaxSortOrder(plcId) + 1 : Integer.parseInt(String.valueOf(so).trim()));
        row.put("updatedBy", loginId);

        dao.upsertIoPoint(row);
        if (renamed) dao.deleteIoPoints(plcId, List.of(orig));
    }

    /** 래더에서 가져오기 — X는 IN, Y는 OUT 으로 빈 행을 만든다 → 실제로 추가된 수 */
    @Transactional("botTransactionManager")
    public int importFromLadder(Long plcId, List<String> devices, String loginId) {
        if (devices == null || devices.isEmpty()) return 0;
        int sort = dao.getMaxSortOrder(plcId);
        List<Map<String, Object>> rows = new ArrayList<>();
        for (String d : new LinkedHashSet<>(devices)) {
            String dev = normDevice(d);
            if (!dev.startsWith("X") && !dev.startsWith("Y")) continue;
            Map<String, Object> r = new LinkedHashMap<>();
            r.put("device", dev);
            r.put("io_kind", dev.startsWith("X") ? "IN" : "OUT");
            r.put("sort_order", ++sort);
            rows.add(r);
        }
        return rows.isEmpty() ? 0 : dao.insertIoPointStubs(plcId, rows, loginId);
    }

    @Transactional("botTransactionManager")
    public int delete(Long plcId, List<String> devices) {
        if (devices == null || devices.isEmpty()) return 0;
        List<String> list = new ArrayList<>();
        for (String d : devices) list.add(normDevice(d));
        return dao.deleteIoPoints(plcId, list);
    }

    public int clearSample(Long plcId, String loginId) {
        return dao.clearSampleFlag(plcId, loginId);
    }

    // ---------------------------------------------------------------

    private static String normDevice(Object v) {
        String d = upper(v);
        if (d == null || !DEVICE.matcher(d).matches()) {
            throw new IllegalArgumentException("주소 형식이 올바르지 않습니다: " + (v == null ? "(비어 있음)" : v) + " (예: X0F, Y40, M110)");
        }
        return d;
    }

    /** "x0f, X10 ,y40" → "X0F,X10,Y40" (형식이 틀린 주소가 있으면 거부) */
    private static String normDeviceList(String v) {
        if (v == null) return null;
        Set<String> out = new LinkedHashSet<>();
        for (String s : v.split("[,\\s]+")) {
            if (!s.isBlank()) out.add(normDevice(s));
        }
        return out.isEmpty() ? null : String.join(",", out);
    }

    private static String oneOf(Object v, String name, String... allowed) {
        String s = upper(v);
        if (s == null) return null;
        for (String a : allowed) if (a.equals(s)) return s;
        throw new IllegalArgumentException(name + " 값이 올바르지 않습니다: " + v);
    }

    private static String text(Object v) {
        if (v == null) return null;
        String s = String.valueOf(v).trim();
        return s.isEmpty() ? null : s;
    }

    private static String upper(Object v) {
        String s = text(v);
        return s == null ? null : s.toUpperCase();
    }

    private static String blankToNull(String s) {
        return s == null || s.isBlank() ? null : s.trim();
    }

    private static boolean truthy(Object v) {
        if (v == null) return false;
        String s = String.valueOf(v).trim();
        return s.equals("1") || s.equalsIgnoreCase("true") || s.equalsIgnoreCase("Y");
    }

    private static String label(String col) {
        return switch (col) {
            case "signal_name" -> "신호명";
            case "device_name" -> "기기명";
            case "location" -> "위치";
            case "device_type" -> "기기 타입";
            case "voltage" -> "전압";
            case "slot_no" -> "슬롯/국";
            case "module_name" -> "모듈";
            case "channel" -> "채널/핀";
            case "terminal_no" -> "단자";
            case "cable_no" -> "전선번호";
            case "power_group" -> "전원 그룹";
            case "com_group" -> "COM 그룹";
            case "check_note" -> "점검 메모";
            case "output_path" -> "출력 경로";
            case "linked_devices" -> "연결 X/Y";
            default -> col;
        };
    }
}
