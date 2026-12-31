"""
plc_diagnosis_service.py
=========================
챗봇 "PLC 입출력" 흐름의 진단 한 번 — md/plc-flow-contract.md §5·§6

  1) PLC 확인 (bot_adm_plc, 사용 중)
  2) 따라갈 조건 트리를 DB에서 먼저 모은다 (plc_ladder_db.collect_for_diagnosis)
  3) 필요한 주소를 PLC에서 **한 번만** 읽는다 (plc_gateway — PLC당 5초에 한 번이라 단계마다 읽으면 느려진다)
  4) 그 값으로 진단 (ladder_diagnosis, 3값 논리 — 판정은 코드가 한다)
  5) 출력별 설명문: DB(이상현상 캐시)에 있으면 DB, 없으면 LLM으로 만들어 저장 (plc_symptom_cache)
  6) 답변 = 판정 근거 목록 + 설명문 (판정 근거는 항상 같이 보인다)
  7) 막힌 말단이 X/Y면 I/O 마스터(plc_io_master)에서 현장 정보를 붙인다 → "결론 → [래더] → [I/O]" 한 답변
     (조회 실패해도 래더 답변은 그대로 나간다)

⚠️ 읽기 전용 — PLC에 값을 쓰지 않는다.
⚠️ DB 조회·진단·LLM은 동기 코드라 스레드에서 돌린다 — 이벤트 루프(PLC 읽기, 다른 요청)를 막지 않게.
"""
import asyncio

from app.core import ladder_diagnosis, plc_io_master
from app.core.ladder_eval import onoff_words
from app.core.plc_ladder_db import LadderDb, SnapshotSource
from app.core.plc_symptom_cache import EXPLAIN_TYPES, SymptomCacheStore, explain_output

MAX_LLM_PER_REQUEST = 3     # 한 번의 진단에서 LLM을 새로 부르는 출력 수 상한 (DB에 있는 설명은 상한 없음)


async def diagnose_device(plc_code, device, *, user=None, session_id=None, gateway=None, db=None, store=None,
                          io_store=None, llm=None, part_store=None, part_llm=None, max_depth=2, max_devices=8, max_llm=MAX_LLM_PER_REQUEST,
                          history=None):
    """→ dict {ok, error?, message?, plcCode, device, answer, explanations[], pendingExplain, readOk, readAt, plcState,
               warnings, ladder, values, result}
       max_llm=0 이면 LLM을 부르지 않고 DB에 있는 설명만 쓴다 — 판정을 먼저 보여주고 설명은 나중에 붙일 때(계약서 §6).
       pendingExplain: DB에 설명이 없어서 LLM으로 만들 수 있는 출력이 남았는지
       history: [이력] 칸 함수(테스트용 주입). None 이면 plc_problem_history.safe_lookup, False 면 붙이지 않는다"""
    if gateway is None:
        from app.core.plc_gateway import get_gateway
        gateway = get_gateway()
    db = db or LadderDb()
    store = store or SymptomCacheStore()
    dev = str(device or "").strip().upper()
    if not dev:
        return {"ok": False, "error": "bad_request", "message": "주소를 입력해주세요."}

    plc = await asyncio.to_thread(db.get_plc, plc_code)
    if not plc:
        return {"ok": False, "error": "plc_not_found", "message": "등록되지 않았거나 사용하지 않는 PLC입니다."}

    views, needed = await asyncio.to_thread(db.collect_for_diagnosis, plc["id"], dev, max_depth, max_devices)
    read = await gateway.read(plc_code, needed, user=user)
    body = read.body or {}
    if read.status == 400 or (read.status != 200 and "values" not in body):
        # 지원하지 않는 PLC·설정 누락 등 — 진단할 수 없다 (분류된 문구만 전달)
        return {"ok": False, "error": body.get("error") or "plc_unavailable",
                "message": body.get("message") or "PLC 값을 읽지 못했습니다."}

    values = body.get("values") or {}
    source = SnapshotSource(db, plc["id"], views, values)
    res = await asyncio.to_thread(ladder_diagnosis.diagnose, source, plc["id"], dev, max_depth, max_devices)

    explanations, shown = {}, []
    llm_left = max_llm
    pending = False
    for entry in res.get("outputs") or []:
        allow = llm_left > 0
        ex = await asyncio.to_thread(explain_output, plc_code, res["device"], res.get("comment"), entry,
                                     store=store, llm=llm, session_id=session_id, allow_llm=allow)
        if ex.get("llmCalled"):
            llm_left -= 1        # 결과를 버렸어도 호출은 비용이므로 센다
        if ex["text"]:
            ex["text"] = onoff_words(ex["text"])        # 켜져/꺼져 → ON되어/OFF되어 (2026-12-31)
            explanations[entry["output_id"]] = ex["text"]
            shown.append({"outputId": entry["output_id"], "controlType": entry["control_type"],
                          "source": ex["source"], "text": ex["text"]})
        elif (not allow and entry.get("result") is False and entry.get("blockers")
              and entry.get("control_type") in EXPLAIN_TYPES and entry.get("output_id") is not None):
            pending = True

    ladder_text = ladder_diagnosis.render_answer(res, explanations)
    # ✅ 관련 신호 "주소(코멘트) = 값" — 결론 바로 아래에 먼저 나열 (2026-11-26). 래더 그림은 모달의 [래더 보기]
    signals, more = ladder_diagnosis.collect_signals(res)
    steps = ladder_diagnosis.build_check_steps(res)                  # 차근차근 점검 순서 (2026-11-30)
    signals_text = ladder_diagnosis.render_signals(signals, values, more)
    io = {"items": [], "hints": [], "sample": False}
    roots = []
    try:
        roots = plc_io_master.root_leaves(res)
        io_devs = [(lf.get("node") or {}).get("device") for lf, _ in roots] + [dev] + plc_io_master.tree_io_devices(res)
        io_store = io_store or plc_io_master.IoMasterStore(query=getattr(db, "_q", None))
        points = await asyncio.to_thread(io_store.points, plc["id"], io_devs)
        io = plc_io_master.build_io(res, roots, points, values)
    except Exception as e:      # I/O는 덧붙이는 정보 — 실패해도 래더 답변은 나간다
        print(f"[PLC_IO] I/O 정보 붙이기 실패(래더만 답변): {e}")
        io = {"items": [], "hints": [], "sample": False}
    parts = plc_io_master.compose_parts(res, ladder_text, io, roots, signals_text,
                                        plc_io_master.ok_rows(signals, values))   # 결론: 이상 먼저, 정상 다음 (2026-12-31)
    # ✅ 2026-12-22: 결론 바로 아래 [이력] — 언제부터 이 상태인지 · 과거 같은 신호로 같은 상태였던 때 (수집기 이력)
    #    수집기에 없는 PLC·조회 실패면 None — 기존 답변은 그대로 나간다
    if history is None:
        from app.core.plc_problem_history import safe_lookup as history
    hist = await history(plc_code, res, signals, values) if history else None
    if isinstance(hist, str):          # 테스트에서 글자만 돌려주는 주입 함수 호환
        hist = {"text": hist, "data": None}
    if hist and hist.get("data") and parts.get("signals"):
        # ✅ 2026-12-31: [관련 신호] 머리 바로 아래 "문제신호 이력" — 출력(대상) 기준
        from app.core.plc_problem_history import brief_lines
        parts["signals"] = ladder_diagnosis.render_signals(signals, values, more, brief_lines(hist["data"], res.get("device")))
    if hist and hist.get("text"):
        parts = {"conclusion": parts.get("conclusion"), "history": hist["text"],
                 **{k: v for k, v in parts.items() if k != "conclusion"}}
    # ✅ 2026-12-08: 이 PLC에 I/O도면을 올렸으면 막힌 X/Y가 나오는 도면 줄을 붙인다 (없으면 래더만)
    try:
        from app.core import plc_io_doc
        io_items = io.get("items") or []
        io_shown = [i for i in io_items if i.get("blocked") or i.get("self")]   # shown(설명 목록)과 이름이 겹치지 않게
        # ✅ 2026-12-16: 막힌 X/Y만이 아니라 답변에 나온 관련 X/Y(줄의 나머지 X/Y·관련 신호·대상 주소)도 도면에 있으면 붙인다.
        #    순서: 막힌/대상 → 나머지 I/O → 관련 신호 → 뿌리 조건·대상 → 줄 안 X/Y (도면에 나온 것만 앞에서부터 붙는다)
        cand = ([i["device"] for i in io_shown] + [i.get("device") for i in io_items]
                + [s.get("device") for s in signals or []]
                + [(lf.get("node") or {}).get("device") for lf, _ in roots] + [dev]
                + list(plc_io_master.tree_io_devices(res) or []))
        devs, seen_dev = [], set()
        for d in cand:
            if d and plc_io_master.is_io_address(d) and str(d).upper() not in seen_dev:
                seen_dev.add(str(d).upper())
                devs.append(d)
        if devs:
            doc = await asyncio.to_thread(plc_io_doc.lookup, plc["id"], devs, getattr(db, "_q", None))
            names = {i["device"]: i.get("comment") for i in io_items if i.get("device")}
            names.update({s["device"]: s.get("comment") for s in signals or [] if s.get("device") and s.get("comment") and not names.get(s["device"])})
            if doc.get("found") and any(not names.get(d) for d in doc["found"]):
                # ✅ 2026-12-15: I/O 목록이 비어 대상 주소로 찾은 경우에도 래더 코멘트로 이름을 붙인다 ("Y263 (코멘트 없음)" 방지)
                try:
                    missing = [d for d in doc["found"] if not names.get(d)]
                    names.update({k: v for k, v in (await asyncio.to_thread(db.get_comments, plc["id"], missing)).items() if v})
                except Exception as e:
                    print(f"[PLC_IO_DOC] 도면 줄 코멘트 조회 생략: {e}")
            parts["ioDoc"] = plc_io_doc.render(doc, names) or None
    except Exception as e:      # 도면은 덧붙이는 정보 — 실패해도 래더 답변은 나간다
        print(f"[PLC_IO_DOC] I/O도면 내용 붙이기 실패(래더만 답변): {e}")
    # ✅ 2026-12-15: 막힌(이상) X/Y의 부품(차단기·온도조절계) 매뉴얼에 조치 내용이 있으면 붙인다 (없으면 안 붙임)
    #    LLM 판정은 /explain 단계(max_llm>0)에서만 — /diagnose(max_llm=0)는 저장된 판정만 쓰고 없으면 pendingExplain
    try:
        from app.core import plc_part_manual
        blocked = [{"device": i["device"], "comment": i.get("comment"), "need": i.get("need")}
                   for i in io.get("items") or [] if i.get("blocked")]
        if blocked:
            pm = await asyncio.to_thread(plc_part_manual.lookup, plc["id"], blocked, allow_llm=llm_left > 0,
                                         max_llm=max(llm_left, 0), session_id=session_id,
                                         query=getattr(db, "_q", None), store=part_store, llm=part_llm)
            parts["partManual"] = plc_part_manual.render(pm) or None
            pending = pending or pm.get("pending", False)
    except Exception as e:      # 매뉴얼은 덧붙이는 정보 — 실패해도 래더 답변은 나간다
        print(f"[PLC_PART_MANUAL] 부품매뉴얼 조치 붙이기 실패(생략): {e}")
    if read.status != 200 or not body.get("ok"):
        parts = {"notice": f"※ {body.get('message') or 'PLC 값을 읽지 못했습니다.'} "
                           f"지금은 값이 없어 판정할 수 없는 조건이 있습니다.", **parts}
    # ✅ 2026-12-22: [이력](과거 같은 문제·언제부터)은 대화창에 넣지 않고 모달(parts.history)에서만 보인다 (사용자 요청)
    answer = "\n\n".join(p for k, p in parts.items() if p and k != "history")

    return {
        "ok": True,
        "plcCode": plc_code,
        "device": dev,
        "answer": answer,
        "explanations": shown,
        "pendingExplain": pending,
        "readOk": read.status == 200 and bool(body.get("ok")),
        "readAt": body.get("readAt"),
        "retryAfterSec": body.get("retryAfterSec"),
        "plcState": body.get("state"),
        "message": body.get("message"),
        "warnings": body.get("warnings") or [],
        "ladder": views.get(dev) or source.get_device(plc["id"], dev),   # 모달에 그릴 대상 디바이스의 조건 트리
        "values": values,                                                # 게이트웨이 정규화 값 (모달 점등용)
        "io": io,                                                        # 막힌 X/Y(펼침) + 줄의 나머지 X/Y(접음)
        "steps": steps,                                                  # 점검 단계 [{no, kind, device, text, hint, via, …}]
        "signals": signals,                                              # 관련 신호 [{device, comment, group, need, blocked, via, target}]
        "parts": parts,                                                  # 답변 칸별 텍스트 {notice?, conclusion, signals, ladder, io, ioDoc?}
        "history": (hist or {}).get("data"),                             # [이력] 화면용 항목 — 모달 오른쪽 칸 (2026-12-22)
        "result": res,
    }
