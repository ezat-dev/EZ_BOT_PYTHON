package com.mes.service.bot;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.mes.dao.bot.BotAdmPlcDao;
import com.mes.domain.bot.BotAdmPlcUploadResult;
import com.mes.service.bot.impl.BotPlcPythonClient;

/**
 * PLC 프로그램 파일(GX Works2 .gxw)을 직접 업로드 (2026-11-28).
 *
 * <ol>
 *   <li>Python(/api/plc/project/convert)이 파일에서 프로그램별 래더 CSV 글과 디바이스 코멘트를 꺼낸다.</li>
 *   <li>프로그램마다 기존 CSV 업로드({@link BotAdmPlcService#upload})로 저장한다 — 분류 코드는 프로그램 이름에서 앞 순번을 뗀 것
 *       (01_MAIN → MAIN). 같은 분류가 있으면 통째로 바뀐다.</li>
 *   <li>코멘트는 기본으로 "비어 있는 디바이스만" 채운다(관리자가 고친 코멘트를 지키기 위해). overwrite=true 면 덮어쓴다.</li>
 * </ol>
 * 파일 원본은 저장하지 않는다(각 분류의 raw_csv 에 변환한 글이 남는다).
 */
@Service
public class BotAdmPlcProjectService {

    private static final Logger log = LoggerFactory.getLogger(BotAdmPlcProjectService.class);
    private static final int BATCH = 500;

    @Autowired
    private BotPlcPythonClient pythonClient;

    @Autowired
    private BotAdmPlcService plcService;

    @Autowired
    private BotAdmPlcDao plcDao;

    @SuppressWarnings("unchecked")
    public Map<String, Object> uploadProject(Long plcId, String fileName, byte[] content, boolean overwriteComments,
                                             String loginId) {
        if (plcId == null) throw new IllegalArgumentException("PLC를 선택해주세요.");
        if (plcDao.getPlc(plcId) == null) throw new IllegalArgumentException("존재하지 않는 PLC입니다: " + plcId);
        if (content == null || content.length == 0) throw new IllegalArgumentException("빈 파일입니다.");
        String lower = fileName == null ? "" : fileName.toLowerCase(Locale.ROOT);
        if (!lower.endsWith(".gxw")) {
            throw new IllegalArgumentException("GX Works2 프로젝트 파일(.gxw)만 올릴 수 있습니다.");
        }

        BotPlcPythonClient.Result r = pythonClient.convertProject(content, fileName);
        Map<String, Object> body = r.body();
        if (r.status() != 200 || body == null || !Boolean.TRUE.equals(body.get("ok"))) {
            String msg = body != null && body.get("message") != null ? String.valueOf(body.get("message"))
                    : "프로그램 파일을 해석하지 못했습니다.";
            throw new IllegalArgumentException(msg);
        }

        List<Map<String, Object>> results = new ArrayList<>();
        for (Map<String, Object> p : (List<Map<String, Object>>) body.getOrDefault("programs", List.of())) {
            String name = String.valueOf(p.get("name"));
            String code = String.valueOf(p.get("categoryCode"));
            byte[] csv = String.valueOf(p.get("csv")).getBytes(StandardCharsets.UTF_8);
            Map<String, Object> one = new LinkedHashMap<>();
            one.put("program", name);
            one.put("categoryCode", code);
            one.put("instructionCount", p.get("instructionCount"));
            one.put("inferred", p.get("inferred"));
            try {
                BotAdmPlcUploadResult u = plcService.upload(plcId, code, name, fileName + " › " + name, csv, loginId);
                one.put("ok", true);
                one.put("result", u);
            } catch (IllegalArgumentException e) {
                one.put("ok", false);
                one.put("message", e.getMessage());
            }
            results.add(one);
        }

        Map<String, Object> comments = (Map<String, Object>) body.getOrDefault("comments", Map.of());
        int saved = saveComments(plcId, comments, overwriteComments, loginId);
        // 래더 교체(replaceFromCollector)가 "새 프로젝트에 없는 코멘트"를 지울 때 쓰는 목록
        Set<String> commentDevices = new HashSet<>();
        for (Map.Entry<String, Object> e : comments.entrySet()) {
            if (e.getValue() != null && !String.valueOf(e.getValue()).trim().isEmpty()) {
                commentDevices.add(e.getKey().toUpperCase(Locale.ROOT));
            }
        }

        log.info("[PLC] 프로그램 파일 업로드 plcId={} file={} 프로그램 {}개 코멘트 {}/{}건 저장 (덮어쓰기={})",
                plcId, fileName, results.size(), saved, comments.size(), overwriteComments);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("cpu", body.get("cpu"));
        out.put("plcInformation", body.get("plcInformation"));
        out.put("programs", results);
        out.put("commentTotal", comments.size());
        out.put("commentSaved", saved);
        out.put("commentCount", plcDao.countComments(plcId));
        out.put("commentDevices", commentDevices);
        return out;
    }

    /**
     * 수집기 보관소의 래더로 교체 (Python 수집기 동기화가 내부 통로로 부른다, 2026-12-14).
     * 파일마다 uploadProject(코멘트 덮어쓰기)를 하고, 모든 프로그램이 성공했을 때만 새 프로젝트에 없는 분류를 지운다.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> replaceFromCollector(Long plcId, List<Map<String, Object>> files, String loginId) {
        if (files == null || files.isEmpty()) throw new IllegalArgumentException("파일이 없습니다.");
        List<Map<String, Object>> perFile = new ArrayList<>();
        Set<String> codes = new HashSet<>();
        Set<String> keepComments = new HashSet<>();
        boolean allOk = true;
        for (Map<String, Object> f : files) {
            String name = String.valueOf(f.get("name"));
            byte[] data = (byte[]) f.get("data");
            Map<String, Object> r = uploadProject(plcId, name, data, true, loginId);
            for (Map<String, Object> p : (List<Map<String, Object>>) r.get("programs")) {
                codes.add(String.valueOf(p.get("categoryCode")));
                if (!Boolean.TRUE.equals(p.get("ok"))) allOk = false;
            }
            keepComments.addAll((Set<String>) r.remove("commentDevices"));
            r.put("file", name);
            perFile.add(r);
        }
        List<String> removed = new ArrayList<>();
        int removedComments = 0;
        if (allOk && !codes.isEmpty()) {
            for (Map<String, Object> c : plcDao.getCategoryList(plcId)) {
                String code = String.valueOf(c.get("category_code"));
                if (!codes.contains(code)) {
                    plcDao.deleteCategory(((Number) c.get("id")).longValue());
                    removed.add(code);
                }
            }
            // ✅ 다른 프로젝트로 바뀌면 예전 코멘트는 엉뚱한 뜻이 된다 → 새 프로젝트에 없는 디바이스 코멘트는 지운다.
            // ⚠️ 새 프로젝트에 코멘트가 하나도 없으면(해석 실패 가능성) 지우지 않는다.
            if (!keepComments.isEmpty()) {
                for (Map<String, Object> c : plcDao.getCommentList(plcId, null, 1_000_000)) {
                    String dev = String.valueOf(c.get("device")).toUpperCase(Locale.ROOT);
                    if (!keepComments.contains(dev)) {
                        plcDao.deleteDeviceComment(plcId, String.valueOf(c.get("device")));
                        removedComments++;
                    }
                }
            }
        }
        log.info("[PLC] 수집기 래더 교체 plcId={} 파일 {}개 분류 {}개, 지운 분류 {}, 지운 코멘트 {}건",
                plcId, files.size(), codes.size(), removed, removedComments);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("files", perFile);
        out.put("categories", codes);
        out.put("removedCategories", removed);
        out.put("removedComments", removedComments);
        out.put("allOk", allOk);
        return out;
    }

    private int saveComments(Long plcId, Map<String, Object> comments, boolean overwrite, String loginId) {
        Set<String> existing = new HashSet<>();
        if (!overwrite) {
            for (Map<String, Object> c : plcDao.getCommentList(plcId, null, 1_000_000)) {
                existing.add(String.valueOf(c.get("device")).toUpperCase(Locale.ROOT));
            }
        }
        int saved = 0;
        List<Map<String, String>> rows = new ArrayList<>();
        for (Map.Entry<String, Object> e : comments.entrySet()) {
            String dev = e.getKey().toUpperCase(Locale.ROOT);
            String text = e.getValue() == null ? "" : String.valueOf(e.getValue()).trim();
            if (text.isEmpty() || existing.contains(dev)) continue;
            rows.add(Map.of("device", dev, "comment", text.length() > 200 ? text.substring(0, 200) : text));
            saved++;
            if (rows.size() == BATCH) {
                plcDao.upsertDeviceComments(plcId, rows, loginId);
                rows = new ArrayList<>();
            }
        }
        if (!rows.isEmpty()) plcDao.upsertDeviceComments(plcId, rows, loginId);
        return saved;
    }
}
