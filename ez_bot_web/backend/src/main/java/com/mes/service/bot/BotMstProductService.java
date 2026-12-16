package com.mes.service.bot;

import java.util.List;
import java.util.Map;

import com.mes.domain.bot.BotMstProduct;

public interface BotMstProductService {

    List<Map<String, Object>> getProductList(Map<String, Object> param);

    List<Map<String, Object>> getCorpList();

    List<Map<String, Object>> getGubnList();

    /** 신규 등록(id가 없을 때만) */
    void saveProduct(BotMstProduct domain);

    /** 수정(id가 있을 때만) */
    void updateProduct(BotMstProduct domain);

    /** 활성/비활성 토글 — {id, use_yn}만 실린 요청(제품명 없음)일 때만 처리한다. */
    void deleteProduct(BotMstProduct domain);
}
