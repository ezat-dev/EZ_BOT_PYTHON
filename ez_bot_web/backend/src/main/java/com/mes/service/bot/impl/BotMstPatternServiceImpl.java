package com.mes.service.bot.impl;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.mes.dao.bot.BotMstPatternDao;
import com.mes.domain.bot.BotMstPattern;
import com.mes.domain.bot.BotMstPatternComment;
import com.mes.service.bot.BotMstPatternService;

@Service
public class BotMstPatternServiceImpl implements BotMstPatternService {

    @Autowired
    private BotMstPatternDao botMstPatternDao;

    @Override
    public List<Map<String, Object>> getPatternList(Map<String, Object> param) {
        return botMstPatternDao.getPatternList(param);
    }

    @Override
    public List<Map<String, Object>> getFacList() {
        return botMstPatternDao.getFacList();
    }

    // 토글 버튼은 {id, use_yn}만 보내서 ptrn_code가 비어 있다 — 그 경우에만 토글로 처리(원본 그대로)
    @Override
    public Map<String, Object> getPatternDetail(Map<String, Object> param) {
        return botMstPatternDao.getPatternDetail(param);
    }

    @Override
    public List<Map<String, Object>> getProdList() {
        return botMstPatternDao.getProdList();
    }

    @Override
    public void savePattern(BotMstPattern domain) {
        if (domain.getId() != null) return;  // 원본과 같이 id가 있으면 등록하지 않는다
        if (isBlank(domain.getPtrn_code())) throw new IllegalArgumentException("패턴코드를 입력해주세요.");
        if (isBlank(domain.getFac_code())) throw new IllegalArgumentException("설비를 선택해주세요.");
        domain.setPtrn_code(domain.getPtrn_code().trim());
        if (botMstPatternDao.countByPtrnCode(domain.getPtrn_code()) > 0) {
            throw new IllegalArgumentException("이미 사용 중인 패턴코드입니다: " + domain.getPtrn_code());
        }
        botMstPatternDao.insertPattern(domain);
    }

    @Override
    public void updatePattern(BotMstPattern domain) {
        if (domain.getId() == null) return;
        if (isBlank(domain.getFac_code())) throw new IllegalArgumentException("설비를 선택해주세요.");
        if (isBlank(domain.getUse_yn())) domain.setUse_yn("Y");  // 빠지면 NULL로 덮여 목록에서 사라진다
        botMstPatternDao.updatePattern(domain);
    }

    private static boolean isBlank(String s) {
        return s == null || s.trim().isEmpty();
    }

    @Override
    public void deletePattern(BotMstPattern domain) {
        if (domain.getPtrn_code() == null) {
            botMstPatternDao.toggleUseYn(domain);
        }
    }

    @Override
    public List<Map<String, Object>> getPatternCommentList(Map<String, Object> param) {
        return botMstPatternDao.getPatternCommentList(param);
    }

    @Override
    public void savePatternComment(BotMstPatternComment domain) {
        if (domain.getId() == null) {
            botMstPatternDao.insertPatternComment(domain);
        }
    }

    @Override
    public void updatePatternComment(BotMstPatternComment domain) {
        if (domain.getId() != null) {
            botMstPatternDao.updatePatternComment(domain);
        }
    }

    @Override
    public void deletePatternComment(BotMstPatternComment domain) {
        botMstPatternDao.deletePatternComment(domain);
    }

    // ===== 기준값·편차 (bot_mst_pattern_tol) =====

    private static final Pattern PTRN_COL = Pattern.compile("^ptrn_val_\\d{3}$");
    private static final Pattern TEMP_COL = Pattern.compile("^temp_val_\\d{3}$");

    @Override
    public List<Map<String, Object>> getPatternTolList(Map<String, Object> param) {
        return botMstPatternDao.getPatternTolList(param);
    }

    @Override
    public List<Map<String, Object>> getTempColList(Map<String, Object> param) {
        return botMstPatternDao.getTempColList(param);
    }

    @Override
    public List<Map<String, Object>> getPatternRangeList(Map<String, Object> param) {
        return botMstPatternDao.getPatternRangeList(param);
    }

    @Override
    @Transactional("botTransactionManager")
    public int savePatternTol(Map<String, Object> body, String user) {
        String fac = str(body.get("facCode"));
        String ptrn = str(body.get("ptrnCode"));
        if (fac.isEmpty() || ptrn.isEmpty()) throw new IllegalArgumentException("설비와 패턴코드가 필요합니다.");
        Object raw = body.get("rows");
        if (!(raw instanceof List<?> rows)) throw new IllegalArgumentException("저장할 줄이 없습니다.");
        int n = 0;
        for (Object o : rows) {
            if (!(o instanceof Map<?, ?> r)) continue;
            String col = str(r.get("col_name"));
            if (!PTRN_COL.matcher(col).matches()) throw new IllegalArgumentException("패턴 값 칸 이름이 올바르지 않습니다: " + col);
            String temp = str(r.get("temp_col"));
            if (!temp.isEmpty() && !TEMP_COL.matcher(temp).matches()) {
                throw new IllegalArgumentException(col + ": 비교할 현재값 칸 이름이 올바르지 않습니다: " + temp);
            }
            Double lower = tol(col, "하한 편차", r.get("tol_lower"));
            Double upper = tol(col, "상한 편차", r.get("tol_upper"));
            Map<String, Object> p = new HashMap<>();
            p.put("facCode", fac);
            p.put("ptrnCode", ptrn);
            p.put("colName", col);
            if (temp.isEmpty() && lower == null && upper == null) {
                botMstPatternDao.deletePatternTol(p);   // 다 비우면 그 칸은 판정하지 않는다
                n++;
                continue;
            }
            p.put("tempCol", temp.isEmpty() ? null : temp);
            p.put("tolLower", lower);
            p.put("tolUpper", upper);
            p.put("useYn", "N".equalsIgnoreCase(str(r.get("use_yn"))) ? "N" : "Y");
            p.put("user", user);
            botMstPatternDao.upsertPatternTol(p);
            n++;
        }
        return n;
    }

    /** 빈칸 → null, 숫자가 아니거나 음수면 오류 */
    private static Double tol(String col, String label, Object v) {
        String s = str(v);
        if (s.isEmpty()) return null;
        try {
            double d = Double.parseDouble(s);
            if (d < 0 || Double.isNaN(d) || Double.isInfinite(d)) throw new NumberFormatException();
            return d;
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException(col + ": " + label + "는 0 이상 숫자로 넣어 주세요.");
        }
    }

    private static String str(Object v) {
        return v == null ? "" : String.valueOf(v).trim();
    }
}
