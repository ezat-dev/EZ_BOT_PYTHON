package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotAdmMaintenanceIndex;

public interface BotAdmMaintenanceIndexService {

    List<Map<String, Object>> getIndexList();

    Map<String, Object> getIndexDetail(Long id);

    /** 같은 부모 밑 맨 뒤(sort_order 최대 + 10)에 추가. 실행 후 domain.id에 새 id가 채워진다. */
    void saveIndex(BotAdmMaintenanceIndex domain);

    /** 요약 저장(이름은 안 건드림) */
    void updateIndex(BotAdmMaintenanceIndex domain);

    void renameIndex(Long id, String name);

    /** 이 노드 한 건만 삭제(하위 노드는 화면이 id마다 따로 부른다) */
    void deleteIndex(BotAdmMaintenanceIndex domain);

    /** direction: "up" | "down" — 같은 부모 안의 바로 위/아래 형제와 sort_order를 맞바꾼다 */
    void moveIndex(Long id, String direction);
}
