package com.mes.dao.bot;

import java.util.List;
import java.util.Map;

import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

import com.mes.domain.bot.BotMstUser;

/**
 * bot_mst_user(EZ BOT 사용자) 데이터 접근. ez_bot_mes 스키마를 본다.
 *
 * <p>
 * ez_bot의 BotMstUserDao(인터페이스) + BotMstUserDaoImpl을 ScadaDao처럼 클래스 하나로 합쳤다.
 * </p>
 */
@Repository
public class BotMstUserDao {

    private static final String NS = "BotMstUserMapper.";

    @Autowired
    @Qualifier("botSqlSessionTemplate")
    private SqlSessionTemplate sqlSession;

    /** 로그인 ID(user_val_011)로 사용 중인 사용자 1명. 없으면 null. */
    public Map<String, Object> getUserByLoginId(String loginId) {
        return sqlSession.selectOne(NS + "getUserByLoginId", loginId);
    }

    // ===== 사용자 관리 화면(mst_user) =====

    /** param: userBuso(부서 일치), useYn, searchVal(이름·로그인ID·부서 부분일치) — 비어 있으면 조건 없음 */
    public List<Map<String, Object>> getUserList(Map<String, Object> param) {
        return sqlSession.selectList(NS + "getUserList", param);
    }

    /** 사용 중인 사용자의 부서(user_val_003) 목록 — 필터 드롭다운용 */
    public List<Map<String, Object>> getBusoList() {
        return sqlSession.selectList(NS + "getBusoList");
    }

    public void insertUser(BotMstUser domain) {
        sqlSession.insert(NS + "insertUser", domain);
    }

    public void updateUser(BotMstUser domain) {
        sqlSession.update(NS + "updateUser", domain);
    }

    /** 논리삭제(use_yn='N') */
    public void deleteUser(BotMstUser domain) {
        sqlSession.update(NS + "deleteUser", domain);
    }

    /** 활성/비활성 토글(use_yn을 받은 값으로) */
    public void toggleUseYn(BotMstUser domain) {
        sqlSession.update(NS + "toggleUseYn", domain);
    }
}
