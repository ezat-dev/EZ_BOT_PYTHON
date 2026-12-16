package com.mes.service.bot.impl;

import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.mes.dao.bot.BotMstCommCodeDao;
import com.mes.domain.bot.BotMstCommCode;
import com.mes.domain.bot.BotMstCommCodeComment;
import com.mes.service.bot.BotMstCommCodeService;

@Service
public class BotMstCommCodeServiceImpl implements BotMstCommCodeService {

    private static final Logger log = LoggerFactory.getLogger(BotMstCommCodeServiceImpl.class);

    @Autowired
    private BotMstCommCodeDao botMstCommCodeDao;

    // ── 그룹(부모) ──────────────────────────

    @Override
    public List<BotMstCommCode> getGroups() {
        return botMstCommCodeDao.getGroups();
    }

    @Override
    public void addGroup(BotMstCommCode dto) {
        validateRequired(dto.getGroupCode(), "그룹코드");
        validateRequired(dto.getGroupName(), "그룹명");
        validateGroupCode(dto.getGroupCode());
        dto.setGroupCode(dto.getGroupCode().trim().toUpperCase());
        botMstCommCodeDao.addGroup(dto);
    }

    @Override
    public void modifyGroup(Long id, BotMstCommCode dto) {
        validateRequired(dto.getGroupName(), "그룹명");
        botMstCommCodeDao.modifyGroup(id, dto);
    }

    @Override
    public void deleteGroup(Long id) {
        botMstCommCodeDao.deleteGroup(id);
    }

    // ── 코드값(자식) ────────────────────────

    @Override
    public List<BotMstCommCodeComment> getCodes(String groupCode) {
        validateRequired(groupCode, "그룹코드");
        return botMstCommCodeDao.getCodes(groupCode);
    }

    @Override
    public void addCode(BotMstCommCodeComment dto) {
        validateRequired(dto.getGroupCode(), "그룹코드");
        validateRequired(dto.getCodeValue(), "코드값");
        autoFillCodeName(dto);
        botMstCommCodeDao.addCode(dto);
    }

    // ===== 매뉴얼 분류코드 연결 유지 (2026-10-24, 결정 M3) =====
    // uploaded_files.doc_type·category, bot_adm_chip_quick.doc_type 는 코드값을 글자 그대로 들고 있다.
    // 코드값을 바꾸면 같이 바꾸고(같은 트랜잭션), 파일이 있는 코드는 지우지 못하게 한다 — 예전에는 연결이 조용히 끊겼다.
    // (Chroma 청크 메타데이터의 category 는 바뀌지 않지만, 검색 범위는 DB에서 파일을 찾아 file_id 로 좁히므로 영향 없음)
    private static final String DOC_TYPE = "DOC_TYPE";
    private static final String PROD_MANUAL_CAT = "PROD_MANUAL_CAT";
    private static final String PARTS_MANUAL = "부품매뉴얼";

    @Override
    @Transactional("botTransactionManager")
    public void modifyCode(Long id, BotMstCommCodeComment dto) {
        validateRequired(dto.getCodeValue(), "코드값");
        autoFillCodeName(dto);
        Map<String, Object> before = botMstCommCodeDao.getCodeById(id);

        // 고정 항목(기본 제공)이면 codeValue(내부 식별자)는 못 바꾸게 원래 값으로 되돌림
        // codeName(화면에 보이는 이름)만 자유롭게 수정 가능
        String isFixed = botMstCommCodeDao.getCodeIsFixed(id);
        if ("Y".equals(isFixed)) {
            List<BotMstCommCodeComment> existing = botMstCommCodeDao.getCodes(dto.getGroupCode());
            existing.stream()
                    .filter(c -> c.getId().equals(id))
                    .findFirst()
                    .ifPresent(orig -> dto.setCodeValue(orig.getCodeValue()));
        }

        botMstCommCodeDao.modifyCode(id, dto);

        if (before != null) {
            String group = String.valueOf(before.get("group_code"));
            String oldValue = String.valueOf(before.get("code_value"));
            String newValue = dto.getCodeValue();
            if (newValue != null && !newValue.equals(oldValue)) {
                if (DOC_TYPE.equals(group)) {
                    Map<String, Integer> r = botMstCommCodeDao.renameDocType(oldValue, newValue);
                    log.info("[MANUAL] 문서종류 이름 변경 '{}' → '{}': 파일 {}건, 칩 {}건 같이 변경", oldValue, newValue, r.get("files"), r.get("chips"));
                } else if (PROD_MANUAL_CAT.equals(group)) {
                    int n = botMstCommCodeDao.renameFileCategory(PARTS_MANUAL, oldValue, newValue);
                    log.info("[MANUAL] 부품매뉴얼 분류 이름 변경 '{}' → '{}': 파일 {}건 같이 변경", oldValue, newValue, n);
                }
            }
        }
    }

    @Override
    @Transactional("botTransactionManager")
    public void deleteCode(Long id) {
        // 고정 항목(제품매뉴얼/사용자매뉴얼/품질보고서 등 기본 제공)은 삭제 불가 — 이름만 바꿔서 쓰도록 유도
        String isFixed = botMstCommCodeDao.getCodeIsFixed(id);
        if ("Y".equals(isFixed)) {
            throw new IllegalArgumentException("기본 제공 항목은 삭제할 수 없습니다. 이름만 수정해서 사용해주세요.");
        }
        // ✅ 파일이 쓰고 있는 문서종류·분류는 지우지 못하게 한다 — 지우면 파일이 어느 분류에도 안 보이게 된다
        Map<String, Object> before = botMstCommCodeDao.getCodeById(id);
        if (before != null) {
            String group = String.valueOf(before.get("group_code"));
            String value = String.valueOf(before.get("code_value"));
            int used = DOC_TYPE.equals(group) ? botMstCommCodeDao.countFilesByDocType(value)
                    : PROD_MANUAL_CAT.equals(group) ? botMstCommCodeDao.countFilesByPartsCategory(PARTS_MANUAL, value)
                    : 0;
            if (used > 0) {
                throw new IllegalArgumentException("'" + value + "'에 올라온 파일이 " + used
                        + "개 있어 지울 수 없습니다. 파일을 다른 분류로 옮기거나 지운 뒤 삭제하세요. (쓰지 않게 하려면 사용여부를 끄세요)");
            }
        }
        botMstCommCodeDao.deleteCode(id);
    }

    // ── 검증 / 보조 로직 ──────────────────────────────

    private void validateRequired(String value, String label) {
        if (value == null || value.trim().isEmpty()) {
            throw new IllegalArgumentException(label + "는 필수입니다.");
        }
    }

    private void validateGroupCode(String groupCode) {
        if (!groupCode.trim().toUpperCase().matches("^[A-Z0-9_]+$")) {
            throw new IllegalArgumentException(
                "그룹코드는 영문 대문자, 숫자, 언더바(_)만 사용 가능합니다.");
        }
    }

    private void autoFillCodeName(BotMstCommCodeComment dto) {
        // 설명(codeName)을 안 넣으면 코드값을 그대로 채운다 (구분 기준은 코드값)
        if (dto.getCodeName() == null || dto.getCodeName().trim().isEmpty()) {
            dto.setCodeName(dto.getCodeValue());
        }
    }
}
