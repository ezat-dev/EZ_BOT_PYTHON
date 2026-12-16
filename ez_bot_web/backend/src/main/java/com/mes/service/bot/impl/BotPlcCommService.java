package com.mes.service.bot.impl;

import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.http.HttpClient;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import com.mes.dao.bot.BotAdmPlcDao;

/**
 * 설비별 PLC관리 &gt; 통신 PLC — C# 게이트웨이가 접속하는 PLC(tb_plc) 목록과 통신 테스트 (2026-11-09).
 * 2026-11-28: tb_plc 는 연동 출처 중 종류 PLC_API 인 출처의 연결·스키마로 읽는다(ez_scada 고정 없음). 출처가 없으면 빈 목록.
 *
 * <p>
 * 통신 테스트는 이 서버(서비스 PC)에서 그 PLC의 IP:포트로 TCP 접속만 해 보고 바로 끊는다 — 데이터는 보내지 않는다.
 * PLC 값 읽기는 Python을 거친다는 원칙(md/plc-flow-contract.md)을 지키려고 여기서는 값을 읽지 않는다.
 * 게이트웨이 상태는 C#의 GET /api/plc/status-all(캐시만 보고 PLC와 통신하지 않음)로 함께 보여준다.
 * </p>
 *
 * <p>
 * ⚠️ 접속을 하나만 받는 포트(MC 프로토콜 고정 버퍼 등)는 게이트웨이가 이미 붙어 있으면 이 테스트가 실패할 수 있다 —
 * 그때는 게이트웨이 상태가 "연결됨"이면 정상으로 본다.
 * </p>
 */
@Service
public class BotPlcCommService {

    private static final Logger log = LoggerFactory.getLogger(BotPlcCommService.class);
    private static final int CONNECT_TIMEOUT_MS = 3000;
    private static final Pattern IPV4 = Pattern.compile(
            "^((25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)\\.){3}(25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)$");
    private static final Pattern HOSTNAME = Pattern.compile("^[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\\.[A-Za-z0-9-]{1,63})*$");
    private static final ParameterizedTypeReference<List<Map<String, Object>>> LIST_TYPE = new ParameterizedTypeReference<>() {
    };

    private final BotAdmPlcDao botAdmPlcDao;
    private final BotSourceRegistry sources;
    private final RestClient gateway;

    public BotPlcCommService(BotAdmPlcDao botAdmPlcDao, BotSourceRegistry sources,
                             @Value("${plc-api.base-url}") String gatewayUrl) {
        this.botAdmPlcDao = botAdmPlcDao;
        this.sources = sources;
        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(2))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofSeconds(4));
        this.gateway = RestClient.builder().baseUrl(gatewayUrl.replaceAll("/+$", "")).requestFactory(factory).build();
    }

    /**
     * 통신 PLC 목록 → { gatewayOnline, rows: [{ plc_id, label, plc_type, ip, port, enabled, updated_at,
     *   bot_plcs: "챗봇 PLC 이름(코드), …"(plc_code가 같은 것), gw_ok, gw_message }] }
     */
    public Map<String, Object> list() {
        String src = sources.firstOfKind(BotSourceRegistry.KIND_PLC_API);
        List<Map<String, Object>> rows = new ArrayList<>();
        String sourceMessage = null;
        if (src == null) {
            sourceMessage = "C# PLC 게이트웨이 출처(PLC_API)가 등록되지 않았습니다 — 시스템설정 › DB 소스에서 등록하세요.";
        } else {
            try {
                rows = new ArrayList<>(sources.jdbc(src).queryForList(
                    "SELECT plc_id, label, plc_type, ip, port, enabled, DATE_FORMAT(updated_at, '%Y-%m-%d %H:%i') AS updated_at "
                    + "FROM " + sources.table(src, "tb_plc") + " ORDER BY plc_id"));
            } catch (Exception e) {
                log.warn("[PLC-COMM] {} 에서 tb_plc 를 읽지 못함: {}", src, e.getClass().getSimpleName());
                sourceMessage = "출처 " + src + " 에서 PLC 목록(tb_plc)을 읽지 못했습니다.";
            }
        }

        Map<String, List<String>> botByCode = new HashMap<>();
        for (Map<String, Object> p : botAdmPlcDao.getPlcList(new HashMap<>())) {
            String code = String.valueOf(p.get("plc_code"));
            botByCode.computeIfAbsent(code, k -> new ArrayList<>()).add(p.get("plc_name") + " (" + code + ")");
        }

        Map<String, Map<String, Object>> status = new HashMap<>();
        boolean online = false;
        try {
            List<Map<String, Object>> st = gateway.get().uri("/api/plc/status-all").retrieve().body(LIST_TYPE);
            if (st != null) {
                st.forEach(s -> status.put(String.valueOf(s.get("id")), s));
                online = true;
            }
        } catch (Exception e) {
            log.warn("[PLC-COMM] 게이트웨이 상태 조회 실패: {}", e.getMessage());
        }

        for (Map<String, Object> r : rows) {
            String id = String.valueOf(r.get("plc_id"));
            List<String> bots = botByCode.get(id);
            r.put("bot_plcs", bots == null ? null : String.join(", ", bots));
            Map<String, Object> s = status.get(id);
            r.put("gw_ok", s == null ? null : Boolean.TRUE.equals(s.get("ok")));
            r.put("gw_message", s == null ? (online ? "no data" : "게이트웨이 응답 없음") : s.get("message"));
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("gatewayOnline", online);
        out.put("source", src);
        out.put("sourceMessage", sourceMessage);
        out.put("rows", rows);
        return out;
    }

    /** IP:포트 TCP 접속 테스트 → { plc_id, ip, port, ok, ms, message, tested_at } */
    public Map<String, Object> test(String plcId) {
        if (plcId == null || plcId.isBlank()) throw new IllegalArgumentException("PLC ID가 필요합니다.");
        String src = sources.firstOfKind(BotSourceRegistry.KIND_PLC_API);
        if (src == null) throw new IllegalArgumentException("C# PLC 게이트웨이 출처(PLC_API)가 등록되지 않았습니다.");
        List<Map<String, Object>> found = sources.jdbc(src).queryForList(
            "SELECT plc_id, label, plc_type, ip, port, enabled FROM " + sources.table(src, "tb_plc") + " WHERE plc_id = ?",
            plcId.trim());
        Map<String, Object> plc = found.isEmpty() ? null : found.get(0);
        if (plc == null) throw new IllegalArgumentException("등록되지 않은 통신 PLC입니다: " + plcId);

        String ip = String.valueOf(plc.get("ip")).trim();
        int port = plc.get("port") instanceof Number n ? n.intValue() : -1;
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("plc_id", plc.get("plc_id"));
        out.put("ip", ip);
        out.put("port", port);
        out.put("tested_at", java.time.LocalDateTime.now().withNano(0).toString().replace('T', ' '));

        if (!IPV4.matcher(ip).matches() && !(HOSTNAME.matcher(ip).matches() && !ip.matches("[\\d.]+"))) {
            return fail(out, 0, "IP 형식이 올바르지 않습니다: " + ip);
        }
        if (port < 1 || port > 65535) return fail(out, 0, "포트가 올바르지 않습니다: " + port);

        long t0 = System.nanoTime();
        try (Socket s = new Socket()) {
            s.connect(new InetSocketAddress(ip, port), CONNECT_TIMEOUT_MS);
            long ms = (System.nanoTime() - t0) / 1_000_000;
            out.put("ok", true);
            out.put("ms", ms);
            out.put("message", ip + ":" + port + " 포트 접속 성공");
        } catch (java.net.SocketTimeoutException e) {
            fail(out, (System.nanoTime() - t0) / 1_000_000, "응답 없음(" + CONNECT_TIMEOUT_MS / 1000 + "초) — 전원·네트워크·IP를 확인하세요");
        } catch (java.net.ConnectException e) {
            fail(out, (System.nanoTime() - t0) / 1_000_000, "접속 거부 — 기기는 있으나 이 포트가 닫혀 있거나 다른 연결이 쓰는 중");
        } catch (java.net.NoRouteToHostException e) {
            fail(out, (System.nanoTime() - t0) / 1_000_000, "경로 없음 — 이 PC에서 그 대역으로 갈 수 없습니다");
        } catch (Exception e) {
            fail(out, (System.nanoTime() - t0) / 1_000_000, "실패: " + e.getMessage());
        }
        log.info("[PLC-COMM] 통신 테스트 plc={} {}:{} ok={} {}ms", plc.get("plc_id"), ip, port, out.get("ok"), out.get("ms"));
        return out;
    }

    private static Map<String, Object> fail(Map<String, Object> out, long ms, String message) {
        out.put("ok", false);
        out.put("ms", ms);
        out.put("message", message);
        return out;
    }
}
