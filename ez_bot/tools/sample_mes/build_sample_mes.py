"""
샘플 MES 3종 만들기 + 챗봇 DB 연동 (2026-12-02)
================================================
자동차 볼트 열처리 회사(가상)의 MES 를 흉내 낸 스키마 3개를 192.168.1.101 에 만들고,
온도·알람은 EZ BigData 수집기(읽기 전용 GET)에서 실제 값을 받아 채운다.
그 다음 챗봇 DB(ez_bot_mes)에 출처·매핑·동기화 설정을 등록하고 첫 동기화를 돌린다.

  스키마          챗봇 설비   PLC (수집기 code / equipId)
  ez_bot_batch    BATCH-01    BATCH-01-ACF(7) 침탄로, BATCH-01-TF(4) 템퍼링로·알람
  ez_bot_mesh     MESH-01     MESH-01-MAIN(3), MESH-01-SUB(6)
  ez_bot_cm       CONT-01     CONT-01-CCF(5) 연속침탄로·알람, CONT-01-CM(8) 세정기

실행 (ez_bot 폴더에서)
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes build      # 3개 스키마 다시 만들기
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes register   # ez_bot_mes 출처·매핑·동기화 설정
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes sync       # 관리포털(8081) 동기화 실행 + 건수 확인
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes all        # 위 셋을 차례로
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes migrate    # ez_bot_mes 표 변경(ez_bot_web/docs/sql 3개) 적용
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes reset      # 챗봇 DB 의 세 설비 동기화 행 지우기(다시 build 전에)
  ..\\venv\\Scripts\\python -X utf8 -m tools.sample_mes.build_sample_mes notices    # 세 설비 알림 판정 1회 + 경도값알람 목록
  다시 만들 때 순서: reset → build → register → sync → notices   (migrate 는 처음 한 번)

  매시간 이어 붙이기 (2026-12-07 — 미래 시각 없음)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py daily       # 매시간(run_daily.bat). 같은 시에 다시 돌리면 LOT 안 만듦
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py daily-sync  # daily + 실적·온도 표만 챗봇 동기화
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py fix-future            # 미래 시각 정리 — 건수만 (기본)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py fix-future --apply    # 실제로 정리 + 챗봇 DB 맞추기
  옵션: --keep-days 365 (보관 일수, run_daily.bat 기준)
  매시간 규칙 (설비마다)
    * 마지막 활동(LOT 시작·검사) 뒤 ~ 지금-15분 사이(최근 1시간까지)에 LOT 4~6개 (설비·시각으로 정한 난수).
      이번 시(時)에 이미 만들었거나(reg_dt) 창이 20분보다 짧으면 만들지 않는다.
      서로 이어서 진행: 앞 LOT 종료 = 다음 LOT 시작. 마지막(가장 최근) LOT 하나만 진행 중(종료 없음),
      다음 실행에서 새 첫 LOT 시작 시각으로 닫힌다. 작업이 오래 멈췄어도 창은 1시간만.
    * 입고는 LOT 시작 직전(0~5분 전), 닫힌 LOT 은 종료 1~3분 뒤 최종검사(공정순회가 없으면 중간검사도),
      진행 LOT 은 3분마다 공정순회(최근 1시간만, 뒤쪽은 상한 쪽 쏠림 — 경도값알람 시험용),
      출고는 종료 4~36시간 뒤 그 시각이 지난 뒤의 실행에서. 모든 시각 ≤ 지금. '계획' LOT 는 만들지 않는다.
    * 알람은 만들지 않는다(챗봇이 시험 알람을 직접 만든다). 있던 tb_alarm_log 행은 보관 기간까지 그대로.
    * 온도는 그대로 — 매 실행 지금 직전 분까지 수집기 1분 값.
  backfill 은 예전(하루 5~6개) 방식의 1회용 도구로 남겨 둔다.

  메시벨트로 존 확장 (2026-12-03): 소입 1~5존 · 소려 1~5존 현재값/설정값
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py mesh-zones  # 다시 실행해도 됨
  설비 파라미터 30개 중 새 항목을 온도 추이에 추가 (2026-12-07, 다시 실행해도 됨, --temp-days 만큼 과거값 채움)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py add-params --temp-days 30
  온도 = 수집기 온도 주소 표(temp_point) 그대로 (2026-12-03)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py temp-from-points  # 수집 항목·온도 기록 다시 만들기
  — 현재값 = point 의 pv 주소 값(수집기가 태그 배율을 적용한 값 그대로), 설정값 = sv 주소 값, 없으면 진행 LOT 패턴 값.
    예전 환산 기록은 지우고 수집기에 그 주소 기록이 있는 기간(--temp-days, 기본 6일)만 다시 채운 뒤 챗봇 bot_prc_temp·커서를 비운다.
    daily 는 같은 규칙으로 이어 붙이고, 관리 화면에서 주소를 바꾸면 그 다음 실행부터 새 주소로 기록한다.
  기준 범위 (2026-12-07): 패턴 절대 하한·상한 → 챗봇 온도·CP·속도 알람
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py pattern-limits          # 컬럼·샘플 값·매핑·코멘트 (다시 실행해도 됨)
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py sync                    # 패턴 동기화
  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py pattern-range [--apply] # bot_mst_pattern_range 짝 (기본 미리 보기)
  옵션: --schema ez_bot_batch (하나만), --seed 20261202

규칙
  * 101 에서는 위 3개 스키마만 만들고 지운다(표는 DROP 후 다시 생성 — 다시 실행해도 같은 모양).
    ⚠️ build 를 다시 하면 tb_temp_log.snapshot_id 가 1부터 다시 시작한다 → 챗봇 쪽 bot_prc_temp 를
       이어서 동기화하려면 해당 설비 행과 bot_adm_sync_config.last_code 를 먼저 정리해야 한다.
  * 101 접속 계정은 기존 htms 출처 계정(.env SRC_HTMS_USERNAME/_PASSWORD)을 그대로 쓴다. 값은 출력하지 않는다.
  * ez_bot_mes 에는 새 출처 3개·그 매핑·동기화 설정, 설비 BATCH-01/MESH-01/CONT-01 의 코멘트 행만 쓴다.
  * 회사·거래처·사람 이름은 모두 가상이다.
  * 온도는 수집기 온도 주소 표(PLC관리 › 온도 주소 관리 화면 / tools/sample_mes/temp_points_seed.py)의 주소 값을
    변환 없이 기록한다(tb_collect_tag.scale 1, offset_val 0). 2026-12-03 이전의 "원시값 × scale + offset" 환산·
    "패턴값 + 흔들림" 합성은 없앴다 — 챗봇 온도 추이가 수집기 값과 같아야 해서.
    설정값 주소가 없는 항목은 그 시각 진행 LOT 의 열처리 패턴 값을 상수로 기록한다.
  * 알람: build 만 수집기 이벤트(고른 태그, 최근 24시간)를 넣는다. daily 는 2026-12-07부터 알람을 만들지 않는다.
"""
import argparse
import asyncio
import bisect
import math
import os
import pathlib
import random
import re
import sys
from datetime import datetime, time as dtime, timedelta
from urllib.parse import quote_plus

HERE = pathlib.Path(__file__).resolve().parent
EZ_BOT = HERE.parent.parent
if str(EZ_BOT) not in sys.path:
    sys.path.insert(0, str(EZ_BOT))

import app.core.db_query as dbq  # noqa: E402  (.env 를 읽고 ez_bot_mes engine 을 만든다)
from app.core.bigdata_client import BigDataClient  # noqa: E402
from app.core import mes_tables as mt  # noqa: E402  (2026-12-22 표 이름 mesh_/batch_/comm_)
from sqlalchemy import create_engine, event, text  # noqa: E402

DDL_FILE = HERE / "sample_mes_ddl.sql"
MES_HOST, MES_PORT = "192.168.1.101", 3306
CRED_KEY = "SRC_HTMS"            # 기존 htms 출처 계정 재사용
BACKEND = "http://localhost:8081"
WHO = "sample_mes"

# =====================================================================
# 공통 기준정보 (세 스키마에 같은 값 — 회사 공통 마스터를 라인별 MES 가 복제해 쓰는 모양)
# =====================================================================
USERS = [  # user_id, 이름, 부서, 직책, 입사일
    ("H2101", "김도현", "생산팀", "반장", "2012-03-02"),
    ("H2102", "이서준", "생산팀", "조장", "2015-07-13"),
    ("H2103", "박지훈", "생산팀", "사원", "2019-01-07"),
    ("H2104", "최민재", "생산팀", "사원", "2021-04-19"),
    ("H2105", "정우진", "생산팀", "사원", "2023-09-04"),
    ("H2106", "강태윤", "품질팀", "과장", "2011-05-16"),
    ("H2107", "윤하은", "품질팀", "대리", "2017-02-20"),
    ("H2108", "장예린", "품질팀", "사원", "2022-08-01"),
    ("H2109", "임성호", "설비보전팀", "과장", "2010-11-08"),
    ("H2110", "한지민", "물류팀", "대리", "2018-06-11"),
    ("H2111", "오세훈", "물류팀", "사원", "2024-02-26"),
    ("H2112", "서동욱", "생산관리팀", "차장", "2008-09-01"),
]
WORKERS = ["H2101", "H2102", "H2103", "H2104", "H2105"]
INSPECTORS = ["H2106", "H2107", "H2108"]
LOGISTICS = [("H2110", "한지민"), ("H2111", "오세훈")]

CUSTOMERS = [  # 숫자 코드, 가상 회사명, 가상 주소
    (5001, "가람오토파츠(주)", "경남 창원시 성산구 가상로 101"),
    (5002, "누리모빌리티(주)", "울산 북구 가상산업로 22"),
    (5003, "한결샤시(주)", "경기 화성시 가상공단1길 7"),
    (5004, "새벽드라이브텍(주)", "충남 아산시 가상테크로 58"),
    (5005, "솔빛오토텍(주)", "대구 달서구 가상산단로 300"),
    (5006, "하늬차량부품(주)", "광주 광산구 가상첨단로 41"),
]

# 제품: 코드, 종류, 호칭, 피치, 길이, 등급, 재질, 열처리, 단중(g), 거래처
PRODUCTS = [
    ("FB0825-QT", "플랜지볼트", "M8", 1.25, 25, "10.9", "10B21", "QT", 16.5, 5001),
    ("HB0830-QT", "육각볼트", "M8", 1.25, 30, "10.9", "SWCH45K", "QT", 17.8, 5002),
    ("FB1035-QT", "플랜지볼트", "M10", 1.25, 35, "10.9", "10B21", "QT", 33.0, 5003),
    ("HB1040-QT", "육각볼트", "M10", 1.25, 40, "10.9", "SCM435", "QT", 35.2, 5001),
    ("FB1240-QT", "플랜지볼트", "M12", 1.25, 40, "10.9", "SCM435", "QT", 52.4, 5004),
    ("HB1245-QT", "육각볼트", "M12", 1.75, 45, "10.9", "SWCH45K", "QT", 55.0, 5005),
    ("HB1250-HT", "육각볼트", "M12", 1.25, 50, "12.9", "SCM435", "QT", 60.1, 5002),
    ("FB1455-HT", "플랜지볼트", "M14", 1.5, 55, "12.9", "SCM435", "QT", 88.7, 5006),
    ("HB1660-HT", "육각볼트", "M16", 1.5, 60, "12.9", "SCM435", "QT", 122.5, 5003),
    ("FB0820-CB", "플랜지볼트", "M8", 1.25, 20, "10.9", "10B21", "CARB", 13.9, 5004),
    ("FB1030-CB", "플랜지볼트", "M10", 1.5, 30, "10.9", "10B21", "CARB", 29.6, 5001),
    ("HB1025-CB", "육각볼트", "M10", 1.25, 25, "10.9", "10B21", "CARB", 24.8, 5005),
    ("FB1230-CB", "플랜지볼트", "M12", 1.25, 30, "10.9", "10B21", "CARB", 43.1, 5002),
    ("FB1440-CB", "플랜지볼트", "M14", 1.5, 40, "10.9", "10B21", "CARB", 70.3, 5006),
    ("HB1650-CB", "육각볼트", "M16", 1.5, 50, "10.9", "10B21", "CARB", 104.6, 5003),
]
CUST_PART_PREFIX = {5001: "GA", 5002: "NR", 5003: "HG", 5004: "SB", 5005: "SV", 5006: "HN"}


def hardness_spec(p):
    """→ (표면 하한, 상한, 심부 하한, 상한, ECD 하한, 상한)"""
    _, _, size, _, _, grade, _, treat, _, _ = p
    if treat == "CARB":
        ecd = (0.20, 0.40) if size in ("M8", "M10") else (0.30, 0.50)
        return 52.0, 58.0, 30.0, 39.0, ecd[0], ecd[1]
    if grade == "12.9":
        return 39.0, 44.0, 39.0, 44.0, None, None
    return 33.0, 39.0, 32.0, 39.0, None, None


SIZE_FACTOR = {"M8": 0, "M10": 1, "M12": 2, "M14": 3, "M16": 4}

# =====================================================================
# 스키마별 설정
# =====================================================================
SCHEMAS = {
    "ez_bot_batch": dict(
        fac="BATCH-01", fac_nm="배치로 1호기", fac_type="배치로", prefix="B", mode="batch", lot_min=180,
        alarm_seq_start=9100000001, zone_cnt=3, capa=1200.0,
        zone_desc="가열실(침탄·확산) / 소입유조 / 템퍼링로(TF#1)", plcs="BATCH-01-ACF,BATCH-01-TF",
        maker="가상열기(주)", install="2019-04-15",
        products=["FB0820-CB", "FB1030-CB", "HB1025-CB", "FB1230-CB", "FB1440-CB", "HB1650-CB"],
        # 온도 항목 (2026-12-03 수집기 온도 주소 표 temp_point 기준) — col, 이름, 역할, 수집기 point code, 단위, 패턴 컬럼
        #   현재값 = 그 point 의 pvAddress 값 그대로 / 설정값 = svAddress 값, 없으면 진행 LOT 의 패턴 컬럼 값
        #   (PV 의 패턴 컬럼은 기준정보알람 편차 비교용). 칸 순서(tag_val ↔ temp_val)는 바꾸지 않는다.
        temp_tags=[
            ("tag_val_01", "침탄 현재값", "PV", "CARB", "℃", "carb_temp"),
            ("tag_val_02", "침탄 설정값", "SP", "CARB", "℃", "carb_temp"),
            ("tag_val_03", "확산 현재값", "PV", "DIFF", "℃", "diff_temp"),
            ("tag_val_04", "확산 설정값", "SP", "DIFF", "℃", "diff_temp"),
            ("tag_val_05", "CP 현재값", "PV", "CP", "%C", "carb_cp"),
            ("tag_val_06", "CP 설정값", "SP", "CP", "%C", "carb_cp"),
            ("tag_val_07", "소입유조 현재값", "PV", "QUENCH", "℃", "quench_oil_temp"),
            ("tag_val_08", "소입유조 설정값", "SP", "QUENCH", "℃", "quench_oil_temp"),
            ("tag_val_09", "템퍼링 현재값", "PV", "TEMPER", "℃", "temper_temp"),
            ("tag_val_10", "템퍼링 설정값", "SP", "TEMPER", "℃", "temper_temp"),
            # 2026-12-07 수집기 설비 파라미터 30개로 늘어난 항목 — 온도 추이용. 패턴 컬럼 없음(None) = 알람 기준 범위 없음(값 받으면 추가)
            ("tag_val_11", "가열실 현재값", "PV", "HEAT", "℃", None),
            ("tag_val_12", "가열실 설정값", "SP", "HEAT", "℃", None),
            ("tag_val_13", "발생기 현재값", "PV", "GEN", "℃", None),
            ("tag_val_14", "발생기 설정값", "SP", "GEN", "℃", None),
            ("tag_val_15", "RC-FAN 회전속도 현재값", "PV", "RCFAN", "Hz", None),
            ("tag_val_16", "RC-FAN 회전속도 설정값", "SP", "RCFAN", "Hz", None),
        ],
        alarm_plc=("BATCH-01-TF", 4), alarm_pick=["M601", "M602", "M613", "M640"],
        ptrn_cols=[  # tb_pattern 컬럼 → 챗봇 ptrn_val_NNN (순서대로), 코멘트, 단위
            ("carb_temp", "침탄 온도", "℃"), ("carb_time_min", "침탄 시간", "분"), ("carb_cp", "침탄 CP", "%C"),
            ("diff_temp", "확산 온도", "℃"), ("diff_time_min", "확산 시간", "분"), ("diff_cp", "확산 CP", "%C"),
            ("quench_temp", "소입 온도", "℃"), ("quench_oil_temp", "소입유 온도", "℃"),
            ("temper_temp", "템퍼링 온도", "℃"), ("temper_time_min", "템퍼링 시간", "분"), ("cycle_min", "총 사이클", "분"),
        ],
    ),
    "ez_bot_mesh": dict(
        fac="MESH-01", fac_nm="메시벨트로 1호기", fac_type="메시벨트로", prefix="M", mode="seq", rate_kg_h=480.0, lot_min=240,
        alarm_seq_start=9200000001, zone_cnt=4, capa=480.0,
        zone_desc="소입로 1존 / 소입로 2존 / 소입유조 / 소려로", plcs="MESH-01-MAIN,MESH-01-SUB",
        maker="가상로공업(주)", install="2021-08-23",
        products=["FB0825-QT", "HB0830-QT", "FB1035-QT", "HB1040-QT", "FB1240-QT", "HB1245-QT",
                  "HB1250-HT", "FB1455-HT", "HB1660-HT"],
        # 온도 항목 (2026-12-03 수집기 온도 주소 표 temp_point 기준) — col, 이름, 역할, 수집기 point code, 단위, 패턴 컬럼
        #   현재값 = 그 point 의 pvAddress 값 그대로 / 설정값 = svAddress 값, 없으면 진행 LOT 의 패턴 컬럼 값
        #   (PV 의 패턴 컬럼은 기준정보알람 편차 비교용). 칸 순서(tag_val ↔ temp_val)는 바꾸지 않는다.
        # 2026-12-08 사용자 요청 "칸 위치까지 다시": 소입1~5존 → 소려1~5존 → CP → 소입속도·소려속도·교반기 → 소입유조·중간세정
        #   (예전 칸에서 옮긴 방법: mesh-reorder 동작 — tb_temp_log 컬럼 이름 바꿈 + bot_prc_temp 값 옮김)
        temp_tags=[
            ("tag_val_01", "소입1존 현재값", "PV", "Q1", "℃", "heat_temp"),
            ("tag_val_02", "소입1존 설정값", "SP", "Q1", "℃", "heat_temp"),
            ("tag_val_03", "소입2존 현재값", "PV", "Q2", "℃", "quench_temp"),
            ("tag_val_04", "소입2존 설정값", "SP", "Q2", "℃", "quench_temp"),
            ("tag_val_05", "소입3존 현재값", "PV", "Q3", "℃", "quench_z3_temp"),
            ("tag_val_06", "소입3존 설정값", "SP", "Q3", "℃", "quench_z3_temp"),
            ("tag_val_07", "소입4존 현재값", "PV", "Q4", "℃", "quench_z4_temp"),
            ("tag_val_08", "소입4존 설정값", "SP", "Q4", "℃", "quench_z4_temp"),
            ("tag_val_09", "소입5존 현재값", "PV", "Q5", "℃", "quench_z5_temp"),
            ("tag_val_10", "소입5존 설정값", "SP", "Q5", "℃", "quench_z5_temp"),
            ("tag_val_11", "소려1존 현재값", "PV", "T1", "℃", "temper_temp"),
            ("tag_val_12", "소려1존 설정값", "SP", "T1", "℃", "temper_temp"),
            ("tag_val_13", "소려2존 현재값", "PV", "T2", "℃", "temper_z2_temp"),
            ("tag_val_14", "소려2존 설정값", "SP", "T2", "℃", "temper_z2_temp"),
            ("tag_val_15", "소려3존 현재값", "PV", "T3", "℃", "temper_z3_temp"),
            ("tag_val_16", "소려3존 설정값", "SP", "T3", "℃", "temper_z3_temp"),
            ("tag_val_17", "소려4존 현재값", "PV", "T4", "℃", "temper_z4_temp"),
            ("tag_val_18", "소려4존 설정값", "SP", "T4", "℃", "temper_z4_temp"),
            ("tag_val_19", "소려5존 현재값", "PV", "T5", "℃", "temper_z5_temp"),
            ("tag_val_20", "소려5존 설정값", "SP", "T5", "℃", "temper_z5_temp"),
            ("tag_val_21", "CP 현재값", "PV", "CP", "%C", "atm_cp"),
            ("tag_val_22", "CP 설정값", "SP", "CP", "%C", "atm_cp"),
            ("tag_val_23", "소입속도 현재값", "PV", "BELT", "Hz", "belt_speed"),
            ("tag_val_24", "소입속도 설정값", "SP", "BELT", "Hz", "belt_speed"),
            ("tag_val_25", "소려속도 현재값", "PV", "TSPD", "Hz", "temper_speed"),
            ("tag_val_26", "소려속도 설정값", "SP", "TSPD", "Hz", "temper_speed"),
            ("tag_val_27", "교반기 현재값", "PV", "AGIT", "Hz", "agit_speed"),
            ("tag_val_28", "교반기 설정값", "SP", "AGIT", "Hz", "agit_speed"),
            ("tag_val_29", "소입유조 현재값", "PV", "OIL", "℃", None),
            ("tag_val_30", "소입유조 설정값", "SP", "OIL", "℃", None),
            ("tag_val_31", "중간세정 현재값", "PV", "WASH", "℃", None),
            ("tag_val_32", "중간세정 설정값", "SP", "WASH", "℃", None),
        ],
        # 기준정보알람 편차 첫 값 (bot_mst_pattern_tol) — 패턴 관리 › 기준값·편차 에서 바꾼다
        tol_seed={"℃": ("abs", 10.0), "%C": ("abs", 0.05), "Hz": ("pct", 5.0)},
        alarm_plc=("MESH-01-MAIN", 3), alarm_pick=["M601"],
        ptrn_cols=[   # 2026-12-08 칸 순서 다시: 소입1~5존 → 소려1~5존 → CP → 속도 3 → 소입유 → 시간 (그 뒤 하한·상한 같은 순서)
            ("heat_temp", "소입1존 온도", "℃"), ("quench_temp", "소입2존 온도", "℃"),
            ("quench_z3_temp", "소입3존 온도", "℃"), ("quench_z4_temp", "소입4존 온도", "℃"),
            ("quench_z5_temp", "소입5존 온도", "℃"),
            ("temper_temp", "소려1존 온도", "℃"), ("temper_z2_temp", "소려2존 온도", "℃"),
            ("temper_z3_temp", "소려3존 온도", "℃"), ("temper_z4_temp", "소려4존 온도", "℃"),
            ("temper_z5_temp", "소려5존 온도", "℃"),
            ("atm_cp", "분위기 CP", "%C"),
            ("belt_speed", "소입속도", "Hz"), ("temper_speed", "소려속도", "Hz"), ("agit_speed", "교반기", "Hz"),
            ("quench_oil_temp", "소입유 온도", "℃"), ("heat_time_min", "가열 시간", "분"), ("temper_time_min", "소려 시간", "분"),
        ],
    ),
    "ez_bot_cm": dict(
        fac="CONT-01", fac_nm="공통연속로 1호기", fac_type="공통연속로", prefix="C", mode="seq", rate_kg_h=400.0, lot_min=240,
        alarm_seq_start=9300000001, zone_cnt=5, capa=400.0,
        zone_desc="가열존 / 침탄존 / 확산존 / 균열존 / 소입유조 + 세정기(CM)", plcs="CONT-01-CCF,CONT-01-CM",
        maker="가상써멀(주)", install="2020-02-10",
        products=["FB0820-CB", "FB1030-CB", "HB1025-CB", "FB1230-CB"],
        # 온도 항목 (2026-12-03 수집기 온도 주소 표 temp_point 기준) — col, 이름, 역할, 수집기 point code, 단위, 패턴 컬럼
        #   현재값 = 그 point 의 pvAddress 값 그대로 / 설정값 = svAddress 값, 없으면 진행 LOT 의 패턴 컬럼 값
        #   (PV 의 패턴 컬럼은 기준정보알람 편차 비교용). 칸 순서(tag_val ↔ temp_val)는 바꾸지 않는다.
        temp_tags=[
            ("tag_val_01", "가열존 현재값", "PV", "HEAT", "℃", "heat_temp"),
            ("tag_val_02", "가열존 설정값", "SP", "HEAT", "℃", "heat_temp"),
            ("tag_val_03", "침탄존 현재값", "PV", "CARB", "℃", "carb_temp"),
            ("tag_val_04", "침탄존 설정값", "SP", "CARB", "℃", "carb_temp"),
            ("tag_val_05", "확산존 현재값", "PV", "DIFF", "℃", "diff_temp"),
            ("tag_val_06", "확산존 설정값", "SP", "DIFF", "℃", "diff_temp"),
            ("tag_val_07", "CP 현재값", "PV", "CP", "%C", "carb_cp"),
            ("tag_val_08", "CP 설정값", "SP", "CP", "%C", "carb_cp"),
            ("tag_val_09", "세정조 현재값", "PV", "WASH", "℃", "wash_temp"),
            ("tag_val_10", "세정조 설정값", "SP", "WASH", "℃", "wash_temp"),
            # 2026-12-07 수집기 설비 파라미터 30개로 늘어난 항목 — 온도 추이용. 패턴 컬럼 없음(None) = 알람 기준 범위 없음(값 받으면 추가)
            ("tag_val_11", "침탄존 인버터 현재값", "PV", "CARB_INV", "Hz", None),
            ("tag_val_12", "침탄존 인버터 설정값", "SP", "CARB_INV", "Hz", None),
            ("tag_val_13", "확산존 인버터 현재값", "PV", "DIFF_INV", "Hz", None),
            ("tag_val_14", "확산존 인버터 설정값", "SP", "DIFF_INV", "Hz", None),
            ("tag_val_15", "교반기 현재값", "PV", "AGIT", "Hz", None),
            ("tag_val_16", "교반기 설정값", "SP", "AGIT", "Hz", None),
        ],
        alarm_plc=("CONT-01-CCF", 5), alarm_pick=["M603", "M611", "M627", "M637"],
        ptrn_cols=[
            ("heat_temp", "가열존 온도", "℃"), ("carb_temp", "침탄존 온도", "℃"), ("carb_cp", "침탄 CP", "%C"),
            ("diff_temp", "확산존 온도", "℃"), ("diff_cp", "확산 CP", "%C"), ("carb_time_min", "침탄 시간", "분"),
            ("diff_time_min", "확산 시간", "분"), ("quench_temp", "소입 온도", "℃"),
            ("quench_oil_temp", "소입유 온도", "℃"), ("wash_temp", "세정조 온도", "℃"),
            ("temper_temp", "템퍼링 온도", "℃"), ("cycle_min", "택트", "분"),
        ],
    ),
}

CCF_ALARM_NAMES = [
    "가열존 온도 상한", "가열존 온도 하한", "침탄존 온도 상한", "침탄존 온도 하한", "확산존 온도 상한", "확산존 온도 하한",
    "균열1존 온도 상한", "균열1존 온도 하한", "균열2존 온도 상한", "균열2존 온도 하한",
    "침탄존 CP 상한", "침탄존 CP 하한", "확산존 CP 상한", "확산존 CP 하한",
    "열전대 단선(가열존)", "열전대 단선(침탄존)", "열전대 단선(확산존)", "산소센서 이상",
    "RX가스 유량 저하", "프로판(C3H8) 유량 이상", "암모니아(NH3) 유량 이상", "N2 퍼지 압력 저하", "버너 실화",
    "순환팬1 정지", "순환팬2 정지", "순환팬3 정지",
    "가열존 로내롤러 과부하", "침탄존 로내롤러 과부하", "균열1존 로내롤러 과부하", "균열2존 로내롤러 과부하",
    "로내롤러 속도 편차", "장입문 개폐 이상", "추출문 개폐 이상", "중간문 개폐 이상", "트레이 푸셔 동작 이상",
    "트레이 추출 시간 초과", "소입유 온도 상한", "소입유 온도 하한", "소입유 교반기 정지", "소입유 레벨 저하",
    "소입 엘리베이터 이상", "냉각수 압력 저하", "냉각수 온도 상한", "히터 전원 이상", "SCR 이상", "제어반 온도 상한",
    "비상정지 작동", "화염 감시 이상", "배기팬 정지", "가스 누설 감지", "정전·UPS 전환", "PLC 통신 이상",
    "에어 압력 저하", "로압 저하",
]
GENERIC_FAULTS = ["정위치 미도달", "이동시간 초과", "모터 과부하(OCR)", "인버터 이상", "전진 리미트 이상",
                  "후진 리미트 이상", "트레이 감지 이상", "도어 인터록", "체인 장력 이상", "상승 리미트 이상",
                  "하강 리미트 이상", "근접센서 이상", "브레이크 이상", "에어압 저하", "푸셔 동작 이상",
                  "스토퍼 동작 이상", "컨베이어 정지", "유압 저하"]
HEAVY_WORDS = ("비상", "누설", "실화", "과부하", "정지", "단선", "인버터", "정전")

# =====================================================================
# 기준 범위 (절대 하한·상한) — 2026-12-07 사용자 결정: 온도·CP·속도 알람은 패턴의 절대 하한/상한 밖이면 발생
#   tb_pattern 에 <패턴 컬럼>_lo / _hi. 판정 항목 = 현재값(PV) 태그가 있고 그 패턴 컬럼이 ptrn_cols 에 있는 것.
#   챗봇: ptrn_cols 다음 칸(ptrn_val_NNN)부터 항목마다 하한·상한 순서, 코멘트 "X 온도 하한" / "CP 상한" / "벨트속도 하한"
#   (X = 온도 코멘트 "X 현재값" 의 X — app/core/pattern_range.py 가 이 이름으로 짝을 찾는다)
# =====================================================================
LIMIT_COLS = [  # 세 스키마 공통 DDL 순서 — 패턴 컬럼, 공통 설명, 타입
    ("heat_temp", "가열(메시벨트로 소입1존 / 연속로 가열존) 온도", "DECIMAL(6,1)"),
    ("carb_temp", "침탄(침탄존) 온도", "DECIMAL(6,1)"),
    ("carb_cp", "침탄 CP", "DECIMAL(4,2)"),
    ("diff_temp", "확산(확산존) 온도", "DECIMAL(6,1)"),
    ("atm_cp", "분위기 CP", "DECIMAL(4,2)"),
    ("quench_temp", "소입(메시벨트로 소입2존) 온도", "DECIMAL(6,1)"),
    ("quench_z3_temp", "소입3존 온도", "DECIMAL(6,1)"),
    ("quench_z4_temp", "소입4존 온도", "DECIMAL(6,1)"),
    ("quench_z5_temp", "소입5존 온도", "DECIMAL(6,1)"),
    ("quench_oil_temp", "소입유(소입유조) 온도", "DECIMAL(6,1)"),
    ("temper_temp", "템퍼링(메시벨트로 소려1존) 온도", "DECIMAL(6,1)"),
    ("temper_z2_temp", "소려2존 온도", "DECIMAL(6,1)"),
    ("temper_z3_temp", "소려3존 온도", "DECIMAL(6,1)"),
    ("temper_z4_temp", "소려4존 온도", "DECIMAL(6,1)"),
    ("temper_z5_temp", "소려5존 온도", "DECIMAL(6,1)"),
    ("belt_speed", "메시벨트 속도(소입속도)", "DECIMAL(7,2)"),
    ("temper_speed", "소려속도", "DECIMAL(7,2)"),      # 2026-12-08 메시벨트로
    ("agit_speed", "교반기 속도", "DECIMAL(7,2)"),      # 2026-12-08 메시벨트로
    ("wash_temp", "세정조 온도", "DECIMAL(6,1)"),
]
LIMIT_UNIT = {"carb_cp": "%C", "atm_cp": "%C", "belt_speed": "Hz", "temper_speed": "Hz", "agit_speed": "Hz"}   # 2026-12-08 속도 단위는 모두 Hz (사용자 요청)   # 그 밖 ℃
LIMIT_RULE = {"℃": ("abs", 10.0), "%C": ("abs", 0.05), "Hz": ("pct", 5.0)}   # 샘플 값: 설정값 ±10℃ / ±0.05 / ±5%
# 2026-12-08 사용자가 준 고정 기준 (모든 패턴 같음) — 설정값 ± 규칙 대신 이 값
LIMIT_FIXED = {"belt_speed": (55.0, 65.0), "temper_speed": (25.0, 35.0), "agit_speed": (55.0, 65.0)}
LIMIT_AFTER = "cycle_min"     # tb_pattern 에서 이 컬럼 뒤에 붙인다


def limit_items(cfg):
    """판정 항목 → [(패턴 컬럼, 항목 이름 X, 단위)] — 온도 태그 순서"""
    pcols = {c for c, _, _ in cfg["ptrn_cols"]}
    out, seen = [], set()
    for col, nm, role, code, unit, pcol in cfg["temp_tags"]:
        if role == "PV" and pcol in pcols and pcol not in seen:
            seen.add(pcol)
            out.append((pcol, re.sub(r"\s*현재값\s*$", "", nm).strip(), unit))
    return out


def limit_label(item, unit, side):
    return f"{item} 온도 {side}" if unit == "℃" else f"{item} {side}"


def limit_cols(cfg):
    """→ [(tb_pattern 하한·상한 컬럼, 챗봇 코멘트, 단위)] — 항목마다 하한, 상한"""
    out = []
    for pcol, item, unit in limit_items(cfg):
        out.append((f"{pcol}_lo", limit_label(item, unit, "하한"), unit))
        out.append((f"{pcol}_hi", limit_label(item, unit, "상한"), unit))
    return out


def ptrn_map(cfg):
    """챗봇 ptrn_val_001.. 순서 = ptrn_cols 다음에 limit_cols (최대 50칸)"""
    cols = list(cfg["ptrn_cols"]) + limit_cols(cfg)
    assert len(cols) <= 50, f"{cfg['fac']}: 패턴 칸 {len(cols)}개 > 50"
    return cols


def limit_values(base, unit, pcol=None):
    """설정값 → (하한, 상한). 단위 규칙 LIMIT_RULE, 고정 기준(LIMIT_FIXED)이 있으면 그것"""
    if pcol in LIMIT_FIXED:
        return LIMIT_FIXED[pcol]
    if base is None:
        return None, None
    kind, v = LIMIT_RULE.get(unit, ("abs", 10.0))
    b = float(base)
    d = b * v / 100.0 if kind == "pct" else v
    nd = 2
    return round(b - d, nd), round(b + d, nd)


def fill_limits(cfg, r):
    """패턴 한 줄(dict)에 _lo/_hi 를 채운다 — 공통 컬럼은 모두 None 부터, 판정 항목만 값"""
    for pcol, _, _ in LIMIT_COLS:
        r[f"{pcol}_lo"] = r[f"{pcol}_hi"] = None
    for pcol, _, unit in limit_items(cfg):
        r[f"{pcol}_lo"], r[f"{pcol}_hi"] = limit_values(r.get(pcol), unit, pcol)
    return r


def log(msg):
    print(f"[sample_mes] {msg}", flush=True)


# =====================================================================
# 접속
# =====================================================================
def mes_engine(schema=None):
    user, pw = os.getenv(f"{CRED_KEY}_USERNAME"), os.getenv(f"{CRED_KEY}_PASSWORD")
    if not user:
        raise SystemExit(f".env 에 {CRED_KEY}_USERNAME 이 없습니다.")
    if schema is not None and schema not in SCHEMAS:
        raise SystemExit(f"허용하지 않은 스키마: {schema}")
    db = schema or ""
    eng = create_engine(f"mysql+pymysql://{quote_plus(user)}:{quote_plus(pw or '')}@{MES_HOST}:{MES_PORT}/{db}"
                        f"?charset=utf8mb4", pool_pre_ping=True)
    if schema:
        # 2026-12-22 표 이름 변경(tb_pattern → mesh_mst_pattern 등, app/core/mes_tables.py).
        # 이 스크립트와 sample_mes_ddl.sql 은 예전 이름을 "논리 이름"으로 쓰고, 실행 직전에 이 스키마의 실제 이름으로 바꾼다.
        @event.listens_for(eng, "before_cursor_execute", retval=True)
        def _rename(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
            return mt.translate(schema, statement), parameters
    return eng


def ddl_statements():
    lines = [ln for ln in DDL_FILE.read_text(encoding="utf-8").splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


# =====================================================================
# 수집기
# =====================================================================
def ms(dt):
    return str(int(dt.timestamp() * 1000))


async def fetch_temp_series(tags, start, end):
    """→ {분(datetime): {col: 수집기 값}} — 1분 평균. equip 하나씩, 하루씩 끊어서 부른다.
    tags: resolve_temp_tags() 결과 중 주소가 있는 것 (현재값 PV·설정값 SV 주소). 값은 수집기가 준 그대로(배율은 수집기 태그에서 적용)."""
    c = BigDataClient()
    out = {}
    try:
        by_eq = {}
        for t in tags:
            if t.get("addr") and t.get("eq"):
                by_eq.setdefault(int(t["eq"]), {}).setdefault(t["addr"], []).append(t["col"])
        for eq, addr2cols in by_eq.items():
            t0 = start
            while t0 < end:
                t2 = min(t0 + timedelta(days=1), end)
                h = await c.history(eq, list(addr2cols), frm=ms(t0), to=ms(t2), every="1m")
                for addr, s in h["series"].items():
                    for ts, v in s["points"]:
                        if v is None:
                            continue
                        k = datetime.fromtimestamp(ts).replace(second=0, microsecond=0)
                        for col in addr2cols.get(addr, []):
                            out.setdefault(k, {})[col] = float(v)
                t0 = t2
    finally:
        await c.aclose()
    return out


async def fetch_alarm_tags(cfg):
    c = BigDataClient()
    try:
        plc, eq = cfg["alarm_plc"]
        return [t for t in await c.tags(eq) if t.get("storeMode") == "ALARM"]
    finally:
        await c.aclose()


async def fetch_alarm_events(cfg, addrs, start, end):
    c = BigDataClient()
    try:
        _, eq = cfg["alarm_plc"]
        h = await c.history(eq, addrs, frm=ms(start), to=ms(end))
        return {a: sorted(s["points"]) for a, s in h["series"].items()}
    finally:
        await c.aclose()


# =====================================================================
# 데이터 만들기
# =====================================================================
def r1(x):
    return None if x is None else round(float(x), 1)


def mesh_zone_temps(p):
    """메시벨트로 조질 존 온도 — 소입 1~5존 840~885℃ 로 올라가고, 소려 1~5존은 목표 소려온도 -30/-15/0/0/0.
    재질 보정: 10B21 +5, SWCH45K -5. 소려 목표: 12.9 → 440, SWCH45K → 460, 그 밖 10.9 → 450.
    (heat_temp = 소입1존, quench_temp = 소입2존, temper_temp = 소려1존 — 기존 컬럼 이름 유지)"""
    m = {"10B21": 5.0, "SWCH45K": -5.0}.get(p[6], 0.0)
    q = [845.0 + m, 860.0 + m, 870.0 + m, 880.0 + m, 880.0 + m]
    t = 440.0 if p[5] == "12.9" else (460.0 if p[6] == "SWCH45K" else 450.0)
    tz = [t - 30, t - 15, t, t, t]
    return dict(heat_temp=q[0], quench_temp=q[1], quench_z3_temp=q[2], quench_z4_temp=q[3], quench_z5_temp=q[4],
                temper_temp=tz[0], temper_z2_temp=tz[1], temper_z3_temp=tz[2], temper_z4_temp=tz[3], temper_z5_temp=tz[4])


def make_patterns(cfg, rng):
    rows = []
    prods = {p[0]: p for p in PRODUCTS}
    for code in cfg["products"]:
        p = prods[code]
        sf = SIZE_FACTOR[p[2]]
        r = dict(ptrn_cd=f"P{cfg['prefix']}-{code}", prod_cd=code, equip_cd=cfg["fac"], heat_temp=None,
                 heat_time_min=None, carb_temp=None, carb_time_min=None, carb_cp=None, diff_temp=None,
                 diff_time_min=None, diff_cp=None, atm_cp=None, quench_temp=None, quench_oil_temp=None,
                 temper_temp=None, temper_time_min=None, belt_speed=None, wash_temp=None, cycle_min=None, note=None,
                 temper_speed=None, agit_speed=None,
                 quench_z3_temp=None, quench_z4_temp=None, quench_z5_temp=None,
                 temper_z2_temp=None, temper_z3_temp=None, temper_z4_temp=None, temper_z5_temp=None)
        spec = f"{p[2]}×{p[3]}×{p[4]}"
        if cfg["mode"] == "batch":
            r.update(carb_temp=930.0, carb_time_min=150 + 30 * sf, carb_cp=1.05, diff_temp=880.0,
                     diff_time_min=60 + 10 * sf, diff_cp=0.85, quench_temp=850.0, quench_oil_temp=80.0,
                     temper_temp=175.0 if sf < 3 else 180.0, temper_time_min=120)
            r["cycle_min"] = 60 + r["carb_time_min"] + r["diff_time_min"] + 30 + 20 + r["temper_time_min"]
            r["ptrn_nm"] = f"배치 침탄 {spec} (ECD {'0.20~0.40' if sf < 2 else '0.30~0.50'})"
            r["note"] = "장입 1,200kg 이하, 트레이 4단"
        elif cfg["fac"] == "MESH-01":
            r.update(mesh_zone_temps(p), atm_cp=0.40 if p[6] != "SWCH45K" else 0.42,
                     belt_speed=60.0, temper_speed=30.0, agit_speed=60.0,   # 2026-12-08 소입·소려속도·교반기 (Hz)
                     heat_time_min=45 + 5 * sf, quench_oil_temp=70.0,
                     temper_time_min=90)
            r["cycle_min"] = r["heat_time_min"] + 20 + r["temper_time_min"]
            r["ptrn_nm"] = f"메시 조질 {spec} {p[5]} {p[6]}"
            r["note"] = "벨트 적재 높이 40mm 이하" if sf >= 3 else None
        else:
            r.update(heat_temp=900.0, carb_temp=930.0, carb_cp=1.05, diff_temp=880.0, diff_cp=0.85,
                     carb_time_min=140 + 30 * sf, diff_time_min=70 + 10 * sf, quench_temp=850.0,
                     quench_oil_temp=80.0, wash_temp=65.0, temper_temp=175.0, cycle_min=30 + 5 * sf)
            r["ptrn_nm"] = f"연속 침탄 {spec} (택트 {r['cycle_min']}분)"
        rows.append(fill_limits(cfg, r))
    return rows


def biz_hour(dt, rng):
    """입고·출고 시각을 08~18시로 당긴다"""
    if dt.hour < 8:
        dt = (dt - timedelta(days=1)).replace(hour=rng.randint(14, 17), minute=rng.randint(0, 59))
    elif dt.hour >= 19:
        dt = dt.replace(hour=rng.randint(15, 18), minute=rng.randint(0, 59))
    return dt.replace(second=0, microsecond=0)


def make_orders(cfg, patterns, now, rng):
    """→ receipts, work_orders, shipments, inspections"""
    prods = {p[0]: p for p in PRODUCTS}
    ptrn_by_prod = {p["prod_cd"]: p for p in patterns}
    pfx = cfg["prefix"]
    horizon = now - timedelta(days=28, hours=12)

    def dur_of(prod, weight):
        pt = ptrn_by_prod[prod]
        if cfg["mode"] == "batch":
            return timedelta(minutes=pt["cycle_min"])
        return timedelta(minutes=max(90, weight / cfg["rate_kg_h"] * 60))

    units = []  # (start, end, [(prod, weight)…], status)
    # 현재 진행 LOT — 5시간 30분 전에 시작(경도 순회검사 여러 번 나오도록)
    cur_prod = rng.choice(cfg["products"])
    cur_w = 1100.0 if cfg["mode"] == "batch" else round(cfg["rate_kg_h"] * 8.5, -1)
    cur_start = (now - timedelta(hours=5, minutes=30)).replace(second=0, microsecond=0)
    cur_dur = dur_of(cur_prod, cur_w)
    if cur_dur < timedelta(hours=7):
        cur_dur = timedelta(hours=8, minutes=20)
    units.append((cur_start, cur_start + cur_dur, [(cur_prod, cur_w)], "진행"))
    # 과거 완료 LOT — 거꾸로 채운다
    t = cur_start
    while True:
        prod = rng.choice(cfg["products"])
        if cfg["mode"] == "batch":
            k = rng.choices([1, 2, 3], [0.05, 0.25, 0.7])[0]
            ws = [round(rng.uniform(300, 1150 / k + 150), -1) if k > 1 else round(rng.uniform(700, 1150), -1)
                  for _ in range(k)]
            gap = timedelta(minutes=rng.randint(30, 100))
        else:
            ws = [round(rng.uniform(700, 2200), -1)]
            gap = timedelta(minutes=rng.choice([0, 5, 10, 15, 20, 30, 45]))
        d = dur_of(prod, sum(ws))
        end = t - gap
        start = end - d
        if start < horizon:
            break
        units.append((start.replace(second=0, microsecond=0), end.replace(second=0, microsecond=0),
                      [(prod, w) for w in ws], "완료"))
        t = start
    # 계획 LOT 4개
    t = cur_start + cur_dur
    for _ in range(4):
        prod = rng.choice(cfg["products"])
        w = round(rng.uniform(700, 1150 if cfg["mode"] == "batch" else 2000), -1)
        d = dur_of(prod, w)
        start = t + timedelta(minutes=rng.randint(20, 60))
        units.append((start.replace(second=0, microsecond=0), (start + d).replace(second=0, microsecond=0),
                      [(prod, w)], "계획"))
        t = start + d
    units.sort(key=lambda u: u[0])

    # LOT 펼치기 + 입고일시
    lots = []
    charge_seq = 0
    for start, end, items, status in units:
        charge_seq += 1
        charge_no = f"CH{pfx}{start:%y%m%d}-{charge_seq % 100:02d}" if cfg["mode"] == "batch" else None
        for prod, w in items:
            if status == "계획":
                rcv = now - timedelta(hours=rng.uniform(2, 30))
            else:
                rcv = start - timedelta(hours=rng.uniform(4, 40))
            rcv = biz_hour(rcv, rng)
            if rcv > now - timedelta(minutes=10):
                rcv = (now - timedelta(minutes=rng.randint(30, 120))).replace(second=0, microsecond=0)
            lots.append(dict(start=start, end=end, prod=prod, weight=w, status=status, charge_no=charge_no, rcv_dt=rcv))
    lots.sort(key=lambda x: (x["rcv_dt"], x["start"]))

    receipts, wos = [], []
    day_cnt, mon_cnt = {}, {}
    for lot in lots:
        p = prods[lot["prod"]]
        rd = lot["rcv_dt"]
        day_cnt[rd.date()] = day_cnt.get(rd.date(), 0) + 1
        mon_cnt[rd.strftime("%y%m")] = mon_cnt.get(rd.strftime("%y%m"), 0) + 1
        lot_no = f"{pfx}{rd:%y%m%d}-{day_cnt[rd.date()]:02d}"
        rcv_no = f"I{pfx}{rd:%y%m}-{mon_cnt[rd.strftime('%y%m')]:04d}"
        qty = int(round(lot["weight"] * 1000 / p[8], -2))
        due = (rd + timedelta(days=rng.randint(4, 9))).replace(hour=17, minute=0)
        recv = rng.choice(LOGISTICS)
        receipts.append(dict(rcv_no=rcv_no, rcv_dt=rd, equip_cd=cfg["fac"], cust_cd=p[9], prod_cd=p[0], lot_no=lot_no, qty=qty, unit="EA",
                             weight_kg=lot["weight"], spec=f"{p[2]}×{p[3]}×{p[4]}", due_dt=due,
                             recv_user_id=recv[0], recv_user_nm=recv[1],
                             remark=rng.choice([None, None, None, "긴급", "도금 전 열처리", "부분 입고"])))
        lot.update(rcv_no=rcv_no, lot_no=lot_no, qty=qty)

    for i, lot in enumerate(sorted(lots, key=lambda x: (x["start"], x["lot_no"])), 1):
        st = lot["start"]
        wo_no = f"W{pfx}{st:%y%m}-{i:04d}"
        wo_dt = min(lot["rcv_dt"] + timedelta(minutes=rng.randint(30, 180)), st - timedelta(minutes=10))
        if wo_dt < lot["rcv_dt"]:
            wo_dt = lot["rcv_dt"]
        status = lot["status"]
        wos.append(dict(wo_no=wo_no, wo_dt=wo_dt, rcv_no=lot["rcv_no"], lot_no=lot["lot_no"], charge_no=lot["charge_no"],
                        prod_cd=lot["prod"], ptrn_cd=ptrn_by_prod[lot["prod"]]["ptrn_cd"], equip_cd=cfg["fac"],
                        qty=lot["qty"], unit="EA", weight_kg=lot["weight"], plan_start_dt=st,
                        start_dt=None if status == "계획" else st,
                        end_dt=lot["end"] if status == "완료" else None, plan_end_dt=lot["end"],
                        work_status=status, user_id=None if status == "계획" else rng.choice(WORKERS),
                        judge=None, remark=None))

    # 경도 검사
    insps = []
    seq = 0

    def insp_row(wo, typ, when, surf, core, ecd, judge, reason):
        nonlocal seq
        seq += 1
        pts = [round(surf + rng.gauss(0, 0.3), 1) for _ in range(3)]
        return dict(insp_no=f"Q{pfx}{when:%y%m}-{seq:05d}", wo_no=wo["wo_no"], lot_no=wo["lot_no"], prod_cd=wo["prod_cd"],
                    equip_cd=cfg["fac"], insp_type=typ, insp_dt=when.replace(second=0, microsecond=0),
                    surf_hrc_1=pts[0], surf_hrc_2=pts[1], surf_hrc_3=pts[2], surf_hrc_avg=round(sum(pts) / 3, 1),
                    core_hrc=r1(core), ecd_mm=None if ecd is None else round(ecd, 2), judge=judge, ng_reason=reason,
                    inspector_id=rng.choice(INSPECTORS))

    def clip(v, lo, hi, m=0.3):
        return max(lo + m, min(hi - m, v))

    for wo in wos:
        p = prods[wo["prod_cd"]]
        s_lo, s_hi, c_lo, c_hi, e_lo, e_hi = hardness_spec(p)
        s_mid, c_mid = (s_lo + s_hi) / 2, (c_lo + c_hi) / 2
        if wo["work_status"] == "완료":
            ng = rng.random() < HARD_NG_RATE
            rows = []
            for typ, when in (("중간", wo["start_dt"] + (wo["end_dt"] - wo["start_dt"]) * 0.5),
                              ("최종", wo["end_dt"] + timedelta(minutes=rng.randint(15, 45)))):
                if when > now:
                    when = now - timedelta(minutes=5)
                surf = hard_mid(rng.gauss(s_mid, (s_hi - s_lo) / 12), s_lo, s_hi)
                core = clip(rng.gauss(c_mid, (c_hi - c_lo) / 9), c_lo, c_hi) if p[7] == "CARB" else surf - rng.uniform(0.2, 1.0)
                ecd = clip(rng.gauss((e_lo + e_hi) / 2, (e_hi - e_lo) / 9), e_lo, e_hi, 0.02) if e_lo else None
                rows.append([typ, when, surf, core, ecd, "OK", None])
            if ng:
                kind = rng.choice(["high", "low", "ecd"] if e_lo else ["high", "low"])
                row = rows[-1]
                if kind == "high":
                    row[2] = s_hi + rng.uniform(0.4, 1.5)
                    row[6] = f"표면경도 상한 초과 (기준 {s_lo:g}~{s_hi:g} HRC)"
                elif kind == "low":
                    row[2] = s_lo - rng.uniform(0.4, 1.5)
                    row[6] = f"표면경도 하한 미달 (기준 {s_lo:g}~{s_hi:g} HRC)"
                else:
                    row[4] = e_lo - rng.uniform(0.03, 0.06)
                    row[6] = f"유효경화깊이 미달 (기준 {e_lo:g}~{e_hi:g} mm)"
                row[5] = "NG"
                wo["judge"], wo["remark"] = "NG", "경도 NG — 재열처리 검토(출고 보류)"
            else:
                wo["judge"] = "OK"
            for r in rows:
                insps.append(insp_row(wo, *r))
        elif wo["work_status"] == "진행":
            # 공정 순회검사 45분 간격, 마지막 4번은 상한 쪽으로 올라간다 (경도 추세 규칙 시험용)
            times = []
            t = wo["start_dt"] + timedelta(minutes=40)
            while t < now - timedelta(minutes=5):
                times.append(t)
                t += timedelta(minutes=45)
            n = len(times)
            base = s_mid - (s_hi - s_lo) * 0.08
            for i, when in enumerate(times):
                k = i - (n - 4)
                if k < 0:
                    surf = base + rng.uniform(-0.25, 0.25)
                else:   # 상한 쪽 25% 띠 안에서 점점 올라감 (경도값알람 쏠림: 최근 5개 중 4개)
                    surf = s_hi - (s_hi - s_lo) * (0.22 - 0.055 * k)
                core = (rng.gauss(c_mid, 0.6) if p[7] == "CARB" else surf - 0.5)
                ecd = ((e_lo + e_hi) / 2 + 0.01 * (k + 1 if k >= 0 else 0)) if e_lo else None
                seq += 1
                pts = [round(surf + d, 1) for d in (-0.1, 0.0, 0.1)] if k >= 0 else \
                      [round(surf + rng.gauss(0, 0.25), 1) for _ in range(3)]
                pts = [min(p_, s_hi - 0.1) for p_ in pts]
                insps.append(dict(insp_no=f"Q{pfx}{when:%y%m}-{seq:05d}", wo_no=wo["wo_no"], lot_no=wo["lot_no"],
                                  prod_cd=wo["prod_cd"], equip_cd=cfg["fac"], insp_type="공정순회",
                                  insp_dt=when.replace(second=0, microsecond=0), surf_hrc_1=pts[0], surf_hrc_2=pts[1],
                                  surf_hrc_3=pts[2], surf_hrc_avg=round(sum(pts) / 3, 1), core_hrc=r1(core),
                                  ecd_mm=None if ecd is None else round(ecd, 2), judge="OK", ng_reason=None,
                                  inspector_id=rng.choice(INSPECTORS)))

    # 출고 — 완료·OK LOT, 종료 4~36시간 뒤
    ships = []
    rcv_by_no = {r["rcv_no"]: r for r in receipts}
    mon_cnt = {}
    for wo in sorted(wos, key=lambda w: w["end_dt"] or now):
        if wo["work_status"] != "완료" or wo["judge"] != "OK":
            continue
        sd = biz_hour(wo["end_dt"] + timedelta(hours=rng.uniform(4, 36)), rng)
        if sd <= wo["end_dt"]:
            sd = wo["end_dt"] + timedelta(hours=3)
        if sd > now - timedelta(minutes=30):
            continue
        mon_cnt[sd.strftime("%y%m")] = mon_cnt.get(sd.strftime("%y%m"), 0) + 1
        rc = rcv_by_no[wo["rcv_no"]]
        who = rng.choice(LOGISTICS)
        ships.append(dict(ship_no=f"S{pfx}{sd:%y%m}-{mon_cnt[sd.strftime('%y%m')]:04d}", ship_dt=sd, equip_cd=cfg["fac"],
                          rcv_no=wo["rcv_no"], wo_no=wo["wo_no"], cust_cd=rc["cust_cd"], lot_no=wo["lot_no"],
                          qty=wo["qty"], unit="EA", weight_kg=wo["weight_kg"], ship_type="1", ship_user_nm=who[1],
                          remark=rng.choice([None, None, None, "성적서 동봉", "고객 차량 상차"])))
    return receipts, wos, ships, insps


def alarm_name(addr, tag, idx, cfg, counters):
    if cfg["fac"] == "CONT-01":
        return CCF_ALARM_NAMES[idx] if idx < len(CCF_ALARM_NAMES) else f"공통연속로 알람 {addr}"
    if cfg["fac"] == "MESH-01":
        return "메시벨트 트래킹 데이터 이동 이상"
    desc = str(tag.get("description") or "")
    parts = [x.strip() for x in desc.split("/")]
    group = parts[-1] if len(parts) > 1 else "TF#1"
    group = {"장입카 PC자동제어 자동주행": "장입카 자동주행"}.get(group, group)
    n = counters.get(group, 0)
    counters[group] = n + 1
    name = f"{group} {GENERIC_FAULTS[n % len(GENERIC_FAULTS)]}"
    if n >= len(GENERIC_FAULTS):
        name += f" {n // len(GENERIC_FAULTS) + 1}"
    return name


def guide_for(name):
    if "온도" in name:
        return "설정값·열전대·히터(SCR) 출력 확인, 지속 시 패턴 일시정지 후 보전팀 연락"
    if "CP" in name or "가스" in name or "유량" in name:
        return "가스 유량계·산소센서 확인, CP 보정 후 시험편 경도 확인"
    if "과부하" in name or "모터" in name or "인버터" in name:
        return "구동부 이물·걸림 확인 후 리셋, 반복 시 보전팀 연락"
    return "현장 확인 후 리셋, 반복 발생 시 보전팀 연락"


# =====================================================================
# 공용 — 작업 시간표 / 온도 행 / 알람 짝짓기 (build · daily 가 같이 쓴다)
# =====================================================================
def fetch_temp_points():
    """수집기 온도 주소 표 → {(설비코드, point code): point}, {equipId: PLC 코드} (읽기 전용 GET)"""
    from app.core import temp_points as tp

    async def _go():
        return await tp.list_points(None, values=False)
    try:
        data = asyncio.run(_go())
    except tp.TempPointError as e:
        raise RuntimeError(f"수집기 온도 주소 표를 읽지 못했습니다: {e.message}")
    points = {(p.get("facCode"), str(p.get("code") or "").upper()): p for p in data["points"]}
    plc_code = {p["equipId"]: p["code"] for f in data["facilities"] for p in f["plcs"]}
    return points, plc_code


def resolve_temp_tags(cfg, points, plc_code):
    """cfg['temp_tags'] + 수집기 온도 주소 표 → 칸마다 {col, nm, role, code, unit, pcol, eq, plc, addr, dtype, scale, missing, disabled}
    현재값(PV) = point.pvAddress (없으면 addr None → 그 칸은 비움)
    설정값(SP) = point.svAddress, 없으면 addr None → 진행 LOT 패턴 값(pcol). 사용 안 함(enabled=false) 점은 주소 없음으로 본다."""
    out = []
    for col, nm, role, code, unit, pcol in cfg["temp_tags"]:
        p = points.get((cfg["fac"], code.upper()))
        eq = p.get("equipId") if p else None
        disabled = bool(p) and p.get("enabled") is False
        addr = (p.get("pvAddress") if role == "PV" else p.get("svAddress")) if p and not disabled else None
        out.append(dict(col=col, nm=nm, role=role, code=code, unit=unit, pcol=pcol, eq=eq,
                        plc=plc_code.get(eq) if eq else None, addr=str(addr).upper() if addr else None,
                        dtype=p.get("dataType") if p else None, scale=p.get("scale") if p else None,
                        missing=p is None, disabled=disabled))
    return out


def describe_tags(tags):
    """로그용 — 칸별 출처 요약 + 비는 칸"""
    gaps = [f"{t['nm']}({t['code']}: {'표에 없음' if t['missing'] else '사용 안 함' if t['disabled'] else 'PV 주소 없음'})"
            for t in tags if t["role"] == "PV" and not t["addr"]]
    pv = sum(1 for t in tags if t["role"] == "PV" and t["addr"])
    sv = sum(1 for t in tags if t["role"] == "SP" and t["addr"])
    n_pv = sum(1 for t in tags if t["role"] == "PV")
    return (f"현재값 주소 {pv}/{n_pv}, 설정값 주소 {sv} (나머지 설정값은 패턴)"
            + (f" — 비는 칸: {', '.join(gaps)}" if gaps else ""))


def temp_col_comments(c, cfg, tags):
    """tb_temp_log.tag_val_NN 코멘트 = 이 설비에서의 뜻"""
    for t in tags:
        if t["addr"]:
            where = f"{t['plc']} {t['addr']} (수집기 {t['code']} 값 그대로)"
        elif t["role"] == "SP":
            where = f"패턴 {t['pcol']}"
        else:
            where = f"수집기 {t['code']} 현재값 주소 없음"
        c.execute(text(f"ALTER TABLE tb_temp_log MODIFY COLUMN {t['col']} DECIMAL(10,4) NULL COMMENT :cm"),
                  {"cm": f"{t['nm']} ({t['unit']}) ← {where}"[:1000]})


def temp_tag_rows(cfg, tags):
    """tb_collect_tag 의 TEMP 행 — 수집기 온도 주소 표 그대로. scale 1 / offset 0 (값 변환 없음).
    현재값 주소가 없는 칸은 행을 만들지 않는다(그 칸은 비어 있음)."""
    rows = []
    for i, t in enumerate(tags, 1):
        if t["addr"]:
            src = "TAG" if t["role"] == "SP" else None
            sc = t["scale"] if t["scale"] is not None else "-"
            remark = f"수집기 온도 주소 {t['code']} — 값 그대로(배율 {sc}은 수집기 태그에서 적용)"
            addr = t["addr"]
        elif t["role"] == "SP" and t["eq"]:
            src, addr = "PATTERN", t["pcol"]
            remark = f"수집기 {t['code']} 에 설정값 주소가 없어 진행 LOT 의 열처리 패턴 값을 기록"
        else:
            continue
        rows.append(dict(equip_cd=cfg["fac"], plc_cd=t["plc"], bd_equip_id=t["eq"], address=addr, tag_nm=t["nm"],
                         plc_comment=None, data_type=t["dtype"] if t["addr"] else None, kind="TEMP",
                         value_role=t["role"], sp_source=src, pattern_col=t["pcol"], unit=t["unit"], scale=1.0,
                         offset_val=0.0, target_col=t["col"], sort_no=i, use_yn="Y", remark=remark[:200]))

    async def _names():
        c = BigDataClient()
        try:
            out = {}
            by_eq = {}
            for r in rows:
                if r["sp_source"] != "PATTERN":
                    by_eq.setdefault(r["bd_equip_id"], []).append(r["address"])
            for eq, addrs in by_eq.items():
                for t in await c.tags(eq, addresses=addrs):
                    out[(eq, str(t.get("address")).upper())] = t
            return out
        finally:
            await c.aclose()
    try:
        names = asyncio.run(_names())
    except Exception as e:  # noqa: BLE001  — 이름은 참고용, 못 받아도 진행
        log(f"  수집기 태그 이름 조회 실패({type(e).__name__}) — plc_comment 비워 둠")
        names = {}
    for r in rows:
        info = names.get((r["bd_equip_id"], r["address"]))
        if info:
            r["plc_comment"] = (f"{info.get('name')} | {info.get('description') or ''}")[:100]
            r["data_type"] = info.get("dataType") or r["data_type"]
    return rows


def tags_from_db(c):
    """tb_collect_tag TEMP 행 → resolve_temp_tags 와 같은 모양 (daily 이어 붙이기용).
    예전 환산식 행(scale≠1 또는 offset≠0)이 남아 있으면 None — temp-from-points 를 먼저 돌려야 한다."""
    rows = [dict(r) for r in c.execute(text(
        "SELECT target_col, tag_nm, value_role, address, bd_equip_id, plc_cd, sp_source, pattern_col, unit, scale, "
        "offset_val FROM tb_collect_tag WHERE kind = 'TEMP' AND use_yn = 'Y' AND target_col IS NOT NULL")).mappings()]
    if any(float(r["scale"]) != 1.0 or float(r["offset_val"]) != 0.0 for r in rows):
        return None
    return [dict(col=r["target_col"], nm=r["tag_nm"], role=r["value_role"], code=None, unit=r["unit"],
                 pcol=r["pattern_col"], eq=r["bd_equip_id"], plc=r["plc_cd"],
                 addr=None if r["sp_source"] == "PATTERN" else r["address"]) for r in rows]


def same_tag_set(a, b):
    key = lambda ts: sorted((t["col"], t["role"], t["eq"] if t["addr"] else None, t["addr"]) for t in ts  # noqa: E731
                            if t["addr"] or (t["role"] == "SP" and t["eq"]))
    return key(a) == key(b)


def make_lot_at(wos, now):
    """작업지시 목록 → lot_at(t) = (그 시각 진행 중 LOT 또는 None, 마지막으로 시작한 LOT — 패턴 유지용)"""
    running = sorted([w for w in wos if w.get("start_dt")], key=lambda w: w["start_dt"])
    starts = [w["start_dt"] for w in running]

    def lot_at(t):
        i = bisect.bisect_right(starts, t) - 1
        if i < 0:
            return None, None
        w = running[i]
        end = w.get("end_dt") or now + timedelta(days=1)
        return (w if t < end else None), w
    return lot_at


def temp_rows(cfg, tags, series, lot_at, ptrn_by_cd):
    """수집기 1분 평균 {분: {col: 값}} → tb_temp_log 행. 값은 수집기 값 그대로(반올림 4자리), 변환·합성 없음.
    현재값 칸이 하나도 없는 분은 건너뜀. 설정값 주소가 없는 칸은 그 시각 LOT(없으면 마지막 LOT)의 패턴 값.
    tb_temp_log 의 칸 가운데 tags 에 없는 칸은 비워 둔다."""
    pv_cols = [t["col"] for t in tags if t["role"] == "PV" and t["addr"]]
    all_cols = [t[0] for t in cfg["temp_tags"]]
    by_col = {t["col"]: t for t in tags}
    out = []
    for k in sorted(series):
        vals = series[k]
        if not any(c_ in vals for c_ in pv_cols):
            continue
        w, last = lot_at(k)
        ptn = ptrn_by_cd.get((w or last or {}).get("ptrn_cd"))
        row = dict(record_time=k, equip_cd=cfg["fac"], wo_no=w["wo_no"] if w else None, lot_no=w["lot_no"] if w else None)
        for col in all_cols:
            t = by_col.get(col)
            if t is None:
                row[col] = None
            elif t["addr"]:
                v = vals.get(col)
                row[col] = None if v is None else round(v, 4)
            elif t["role"] == "SP" and t.get("pcol"):
                row[col] = None if ptn is None or ptn.get(t["pcol"]) is None else float(ptn[t["pcol"]])
            else:
                row[col] = None
        out.append(row)
    return out


def pair_alarm_events(events, open_at=None):
    """{주소: [(epoch초, 1|2|3)…]} → [(주소, 발생, 해제 또는 None)] (발생 순).
    1 발생 / 3 구간 시작 때 이미 발생 중 → 열림, 2 해제 → 닫힘.
    open_at: {주소: 발생시각} — 이미 저장된 '발생 중' 알람(이어 받기 때 그 알람의 해제를 찾는다)."""
    out = []
    for addr, pts in events.items():
        open_t = (open_at or {}).get(addr)
        for ts, ev in sorted(pts):
            t = datetime.fromtimestamp(ts).replace(microsecond=0)
            if open_t is not None and t < open_t:
                continue
            if ev in (1, 3, 1.0, 3.0):
                if open_t is None:
                    open_t = t
            elif ev in (2, 2.0) and open_t is not None:
                out.append((addr, open_t, t))
                open_t = None
        if open_t is not None:
            out.append((addr, open_t, None))
    out.sort(key=lambda a: a[1])
    return out


def alarm_row(cfg, plc, master_by_cd, addr, t1, t2, lot_at):
    m = master_by_cd.get(addr, {})
    w, _ = lot_at(t1)
    return dict(equip_cd=cfg["fac"], plc_cd=plc, alarm_cd=addr, alarm_nm=m.get("alarm_nm"),
                alarm_grade=m.get("alarm_grade"), occur_dt=t1, clear_dt=t2, alarm_state="N" if t2 else "Y",
                duration_sec=int((t2 - t1).total_seconds()) if t2 else None,
                wo_no=w["wo_no"] if w else None, lot_no=w["lot_no"] if w else None)


# =====================================================================
# build
# =====================================================================
def insert_rows(conn, table, rows, batch=1000):
    if not rows:
        return 0
    cols = list(rows[0].keys())
    sql = text(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})")
    for i in range(0, len(rows), batch):
        conn.execute(sql, rows[i:i + batch])
    return len(rows)


def build_schema(schema, seed):
    cfg = SCHEMAS[schema]
    rng = random.Random(f"{seed}-{schema}")
    now = datetime.now().replace(second=0, microsecond=0)
    log(f"── {schema} ({cfg['fac']}) 만들기 시작 — 기준 시각 {now:%Y-%m-%d %H:%M}")

    with mes_engine().begin() as c:
        c.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema} DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci"))
    eng = mes_engine(schema)
    with eng.begin() as c:
        cur = c.execute(text("SELECT DATABASE()")).scalar()
        assert cur == schema, f"접속 스키마가 다릅니다: {cur}"
        for st in ddl_statements():
            c.execute(text(st))
        c.execute(text(f"ALTER TABLE tb_alarm_log AUTO_INCREMENT = {int(cfg['alarm_seq_start'])}"))

    # ── 기준정보
    patterns = make_patterns(cfg, rng)
    receipts, wos, ships, insps = make_orders(cfg, patterns, now, rng)
    prods = []
    for p in PRODUCTS:
        s_lo, s_hi, c_lo, c_hi, e_lo, e_hi = hardness_spec(p)
        code, btype, size, pitch, length, grade, mat, treat, wt, cust = p
        prods.append(dict(
            prod_cd=code, prod_nm=f"{btype} {size}×{pitch}×{length} {grade} ({'침탄' if treat == 'CARB' else '조질'})",
            cust_cd=cust, cust_part_no=f"{CUST_PART_PREFIX[cust]}-{size[1:]:0>2}{length:03d}-{'C' if treat == 'CARB' else 'Q'}{grade.replace('.', '')}",
            bolt_type=btype, spec=f"{size}×{pitch}×{length}", size_cd=size, grade=grade, material=mat,
            treat_type="침탄소입" if treat == "CARB" else "조질(QT)", unit_wt_g=wt,
            surf_hrc_min=s_lo, surf_hrc_max=s_hi, core_hrc_min=c_lo, core_hrc_max=c_hi, ecd_min_mm=e_lo, ecd_max_mm=e_hi,
            surf_spec_txt=f"HRC {s_lo:g}~{s_hi:g}", core_spec_txt=f"HRC {c_lo:g}~{c_hi:g}",
            ecd_spec_txt=f"{e_lo:.2f}~{e_hi:.2f} mm (550HV)" if e_lo else None))
    users = [dict(user_id=u[0], emp_no=u[0], user_nm=u[1], dept_nm=u[2], duty_nm=u[3],
                  phone_no=f"010-0000-{int(u[0][1:]) % 10000:04d}", hire_dt=u[4]) for u in USERS]
    custs = [dict(cust_cd=c_[0], cust_nm=c_[1], biz_no=f"000-00-{c_[0]:05d}", ceo_nm="(가상)", addr=c_[2],
                  tel_no=f"000-000-{c_[0]:04d}") for c_ in CUSTOMERS]
    equip = [dict(equip_cd=cfg["fac"], equip_nm=cfg["fac_nm"], equip_type=cfg["fac_type"], zone_cnt=cfg["zone_cnt"],
                  zone_desc=cfg["zone_desc"], capa_kg_h=cfg["capa"], plc_codes=cfg["plcs"], maker_nm=cfg["maker"],
                  install_dt=cfg["install"])]

    # ── 온도 (2026-12-03) — 수집기 온도 주소 표(temp_point)의 주소, 수집기 1분 평균 값 그대로
    points, plc_code = fetch_temp_points()
    ttags = resolve_temp_tags(cfg, points, plc_code)
    log(f"  온도 항목: {describe_tags(ttags)}")
    with eng.begin() as c:
        temp_col_comments(c, cfg, ttags)
    t_start = now - TEMP_LOOKBACK
    series = asyncio.run(fetch_temp_series(ttags, t_start, now))

    # ── 수집 항목
    alarm_tags = asyncio.run(fetch_alarm_tags(cfg))
    tags = temp_tag_rows(cfg, ttags)

    plc, eq = cfg["alarm_plc"]
    counters, amaster = {}, []
    for idx, at in enumerate(sorted(alarm_tags, key=lambda t: int(re.sub(r"\D", "", t["address"]) or 0))):
        nm = alarm_name(at["address"], at, idx, cfg, counters)
        grade = "중알람" if any(w in nm for w in HEAVY_WORDS) else "경알람"
        amaster.append(dict(equip_cd=cfg["fac"], alarm_cd=at["address"], alarm_nm=nm, plc_cd=plc, bd_equip_id=eq,
                            alarm_grade=grade, action_guide=guide_for(nm)))
        tags.append(dict(equip_cd=cfg["fac"], plc_cd=plc, bd_equip_id=eq, address=at["address"], tag_nm=nm,
                         plc_comment=(f"{at.get('name')} | {at.get('description') or ''}")[:100], data_type=at.get("dataType"),
                         kind="ALARM", value_role=None, sp_source=None, pattern_col=None, unit=None, scale=1.0, offset_val=0.0,
                         target_col=None, sort_no=200 + idx, use_yn="Y" if at["address"] in cfg["alarm_pick"] else "N",
                         remark=None))
    master_by_cd = {a["alarm_cd"]: a for a in amaster}

    # ── 작업지시 시간표 (온도·알람에 LOT 붙이기)
    ptrn_by_cd = {p["ptrn_cd"]: p for p in patterns}
    lot_at = make_lot_at(wos, now)

    # ── 온도 행
    temps = temp_rows(cfg, ttags, series, lot_at, ptrn_by_cd)
    log(f"  수집기 온도 {len(temps)}분 ({temps[0]['record_time'] if temps else '-'} ~ {temps[-1]['record_time'] if temps else '-'})")

    # ── 알람 (선택한 태그, 최근 24시간)
    a_start = now - timedelta(hours=24)
    events = asyncio.run(fetch_alarm_events(cfg, cfg["alarm_pick"], a_start, now))
    alarm_rows = [alarm_row(cfg, plc, master_by_cd, a, t1, t2, lot_at) for a, t1, t2 in pair_alarm_events(events)]

    # ── 쓰기
    counts = {}
    with eng.begin() as c:
        counts["tb_user"] = insert_rows(c, "tb_user", users)
        counts["tb_equipment"] = insert_rows(c, "tb_equipment", equip)
        counts["tb_customer"] = insert_rows(c, "tb_customer", custs)
        counts["tb_product"] = insert_rows(c, "tb_product", prods)
        counts["tb_pattern"] = insert_rows(c, "tb_pattern", patterns)
        counts["tb_receipt"] = insert_rows(c, "tb_receipt", receipts)
        counts["tb_work_order"] = insert_rows(c, "tb_work_order", wos)
        counts["tb_shipment"] = insert_rows(c, "tb_shipment", ships)
        counts["tb_collect_tag"] = insert_rows(c, "tb_collect_tag", tags)
        counts["tb_temp_log"] = insert_rows(c, "tb_temp_log", temps, batch=2000)
        counts["tb_alarm_master"] = insert_rows(c, "tb_alarm_master", amaster)
        counts["tb_alarm_log"] = insert_rows(c, "tb_alarm_log", alarm_rows)
        counts["tb_hardness_inspect"] = insert_rows(c, "tb_hardness_inspect", insps)
    cur = [w for w in wos if w["work_status"] == "진행"][0]
    log(f"  건수: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    log(f"  진행 LOT: {cur['wo_no']} / {cur['lot_no']} / {cur['prod_cd']} 시작 {cur['start_dt']:%m-%d %H:%M}, "
        f"계획 {sum(1 for w in wos if w['work_status'] == '계획')}건, NG {sum(1 for w in wos if w['judge'] == 'NG')}건")
    return counts


# =====================================================================
# register — ez_bot_mes 출처·매핑·동기화 설정·코멘트
# =====================================================================
LABELS = {"ez_bot_batch": "샘플 MES - 배치로", "ez_bot_mesh": "샘플 MES - 메시벨트로", "ez_bot_cm": "샘플 MES - 공통연속로"}

MST_USER = ("tb_user", [("user_id", "user_code"), ("emp_no", "user_val_001"), ("user_nm", "user_val_002"),
                        ("dept_nm", "user_val_003"), ("duty_nm", "user_val_004"), ("hire_dt", "user_val_006"),
                        ("phone_no", "user_val_013")])
MST_PRODUCT = ("tb_product", [("prod_cd", "prod_code"), ("cust_cd", "corp_code"), ("prod_nm", "prd_val_001"),
                              ("grade", "prd_val_003"), ("spec", "prd_val_004"), ("material", "prd_val_005"),
                              ("treat_type", "prd_val_007"), ("bolt_type", "prd_val_008"),
                              ("cust_part_no", "prd_val_011"), ("unit_wt_g", "prd_val_016"),
                              ("surf_spec_txt", "prd_val_061"), ("core_spec_txt", "prd_val_062"),
                              ("ecd_spec_txt", "prd_val_063"), ("surf_hrc_min", "prd_val_076"),
                              ("surf_hrc_max", "prd_val_077"), ("core_hrc_min", "prd_val_078"),
                              ("core_hrc_max", "prd_val_079"), ("ecd_min_mm", "prd_val_080")])
MST_ALARM = ("tb_alarm_master", [("equip_cd", "fac_code"), ("alarm_cd", "alarm_cd"), ("alarm_nm", "alarm_nm")])
# 입고·출고는 뷰로 읽는다 — 관리포털 실적 동기화(최신순 LIMIT)는 원천에 updated_at 이 있으면 그것으로 정렬하는데,
# 이 두 표는 정렬 기준 컬럼이 없어 PK 순으로 잘렸다(새 행을 못 가져옴). 뷰가 rcv_dt/ship_dt 를 updated_at 으로 내준다.
PRC_IN = ("vw_bot_receipt", [("rcv_no", "in_code"), ("equip_cd", "fac_code"), ("prod_cd", "prod_code"), ("cust_cd", "tend_code"), ("lot_no", "lot_no"),
                         ("rcv_dt", "in_date"), ("due_dt", "nap_date"), ("recv_user_nm", "in_name"), ("qty", "in_amnt"),
                         ("unit", "in_danw"), ("weight_kg", "in_jung"), ("spec", "in_gyu"), ("remark", "in_bigo")])
PRC_WORK = ("vw_bot_work_order", [("wo_no", "work_code"), ("equip_cd", "fac_code"), ("prod_cd", "prod_code"),
                                  ("ptrn_cd", "ptrn_code"), ("user_id", "user_code"), ("lot_no", "lot_no"),
                                  ("start_dt", "work_strt"), ("end_dt", "work_end"), ("qty", "work_amnt"),
                                  ("unit", "work_danw"), ("weight_kg", "work_jung"), ("judge", "work_okng"),
                                  ("remark", "work_bigo"), ("work_status", "work_val_001"), ("rcv_no", "work_val_002"),
                                  ("charge_no", "work_val_003"), ("plan_end_dt", "work_val_004")])
PRC_OUT = ("vw_bot_shipment", [("ship_no", "out_code"), ("equip_cd", "fac_code"), ("rcv_no", "in_code"), ("wo_no", "work_code"), ("cust_cd", "tend_code"),
                           ("lot_no", "lot_no"), ("ship_dt", "out_date"), ("ship_user_nm", "out_name"), ("qty", "out_amnt"),
                           ("unit", "out_danw"), ("weight_kg", "out_jung"), ("ship_type", "out_gubn"), ("remark", "out_bigo")])
PRC_SPC = ("vw_bot_hardness", [("insp_no", "spc_code"), ("equip_cd", "fac_code"), ("wo_no", "work_code"),
                               ("lot_no", "lot_no"), ("prod_cd", "prod_code"), ("insp_type", "insp_type"),
                               ("insp_dt", "insp_dt"), ("surf_hrc_1", "surf_hrc_1"), ("surf_hrc_2", "surf_hrc_2"),
                               ("surf_hrc_3", "surf_hrc_3"), ("surf_hrc_avg", "surf_hrc_avg"), ("core_hrc", "core_hrc"),
                               ("ecd_mm", "ecd_mm"), ("judge", "judge"), ("ng_reason", "ng_reason"),
                               ("inspector_nm", "inspector"), ("surf_hrc_min", "surf_hrc_min"),
                               ("surf_hrc_max", "surf_hrc_max"), ("core_hrc_min", "core_hrc_min"),
                               ("core_hrc_max", "core_hrc_max"), ("ecd_min_mm", "ecd_min"), ("ecd_max_mm", "ecd_max")])
PRC_ALARM = ("tb_alarm_log", [("alarm_seq", "alarm_code"), ("equip_cd", "fac_code"), ("occur_dt", "alarm_dt"),
                              ("alarm_cd", "alarm_cd"), ("alarm_nm", "alarm_nm"), ("alarm_grade", "alarm_type"),
                              ("alarm_state", "status"), ("clear_dt", "clear_dt")])

SYNC_VIEWS = {
    "vw_bot_receipt": ("tb_receipt",
                       "SELECT rcv_no, rcv_dt, equip_cd, cust_cd, prod_cd, lot_no, qty, unit, weight_kg, spec, due_dt, "
                       "recv_user_id, recv_user_nm, remark, rcv_dt AS updated_at FROM tb_receipt"),
    "vw_bot_shipment": ("tb_shipment",
                        "SELECT ship_no, ship_dt, equip_cd, rcv_no, wo_no, cust_cd, lot_no, qty, unit, weight_kg, "
                        "ship_type, ship_user_nm, remark, ship_dt AS updated_at FROM tb_shipment"),
}


def ensure_sync_views(c):
    """원천 스키마에 입고·출고 동기화 뷰 (CREATE OR REPLACE — 여러 번 실행해도 같음)"""
    for name, (_, sql) in SYNC_VIEWS.items():
        c.execute(text(f"CREATE OR REPLACE VIEW {name} AS {sql}"))


def switch_sync_views(c_bot, schema):
    """챗봇 매핑의 입고·출고 원천 표를 뷰로 (예전 등록분)"""
    n = 0
    for name, (table, _) in SYNC_VIEWS.items():
        n += c_bot.execute(text("UPDATE ez_bot_mes.bot_adm_mapping SET src_table = :v, updated_by = :w "
                                "WHERE src_db = :s AND src_table = :t"),
                           {"v": mt.name(schema, name), "t": mt.name(schema, table), "s": schema, "w": WHO}).rowcount
    return n


# (챗봇 표, 매핑, 매핑/설정의 fac_code 사용 여부, max_count)
def mapping_plan(schema):
    cfg = SCHEMAS[schema]
    ptrn = ("tb_pattern", [("ptrn_cd", "ptrn_code"), ("prod_cd", "prod_code"), ("equip_cd", "fac_code")]
            + [(col, f"ptrn_val_{i:03d}") for i, (col, _, _) in enumerate(ptrn_map(cfg), 1)] + [("note", "ptrn_note")])
    temp = ("tb_temp_log", [("record_time", "measured_dt")]
            + [(t[0], f"temp_val_{i:03d}") for i, t in enumerate(cfg["temp_tags"], 1)])
    return [
        ("bot_mst_user", MST_USER, True, 1000),
        ("bot_mst_product", MST_PRODUCT, True, 1000),
        ("bot_mst_pattern", ptrn, True, 1000),
        ("bot_mst_alarm", MST_ALARM, True, 1000),
        ("bot_prc_in", PRC_IN, True, 1000),       # 2026-12-03 bot_prc_in/out 에 fac_code 추가 → 설비별
        ("bot_prc_work", PRC_WORK, True, 1000),
        ("bot_prc_out", PRC_OUT, True, 1000),
        ("bot_prc_alarm", PRC_ALARM, True, 5000),
        ("bot_prc_spc", PRC_SPC, True, 5000),      # 경도 검사 (SPC)
        ("bot_prc_temp", temp, True, 10000),
    ]


def register(schemas):
    eng = dbq.engine
    with eng.begin() as c:
        for i, schema in enumerate(schemas):
            cfg = SCHEMAS[schema]
            fac = cfg["fac"]
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_adm_source (src_db, src_label, source_kind, access_type, is_same_server, "
                " sort_order, use_yn, created_at, db_host, db_port, db_name, db_schema, db_type, cred_env_key) "
                "VALUES (:s, :l, 'MES_DB', 'DIRECT_SELECT', 'N', :o, 'Y', NOW(), :h, :p, :s, :s, 'MARIADB_10', :k) "
                "ON DUPLICATE KEY UPDATE src_label = VALUES(src_label), source_kind = 'MES_DB', is_same_server = 'N', "
                " db_host = VALUES(db_host), db_port = VALUES(db_port), db_name = VALUES(db_name), "
                " db_schema = VALUES(db_schema), db_type = VALUES(db_type), cred_env_key = VALUES(cred_env_key), use_yn = 'Y'"),
                {"s": schema, "l": LABELS[schema], "o": 50 + list(SCHEMAS).index(schema), "h": MES_HOST, "p": MES_PORT,
                 "k": CRED_KEY})
            c.execute(text("UPDATE ez_bot_mes.bot_mst_facility SET mes_fac_code = :f WHERE fac_code = :f"), {"f": fac})
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_adm_mapping_fac (src_db, src_fac_id, fac_code, description, use_yn) "
                "VALUES (:s, :f, :f, '샘플 MES 설비코드 = 챗봇 설비코드', 'Y') "
                "ON DUPLICATE KEY UPDATE fac_code = VALUES(fac_code), use_yn = 'Y'"), {"s": schema, "f": fac})

            c.execute(text("DELETE FROM ez_bot_mes.bot_adm_mapping WHERE src_db = :s"), {"s": schema})
            # 예전(설비 없는) 입고·출고 동기화 설정 정리 — 이제 설비별
            c.execute(text("DELETE FROM ez_bot_mes.bot_adm_sync_config WHERE src_db = :s AND fac_code IS NULL "
                           "AND tgt_table IN ('bot_prc_in', 'bot_prc_out')"), {"s": schema})
            n_map = 0
            for tgt, (src_table, pairs), use_fac, max_cnt in mapping_plan(schema):
                fac_v = fac if use_fac else None
                for src_col, tgt_col in pairs:
                    c.execute(text(
                        "INSERT INTO ez_bot_mes.bot_adm_mapping (map_group_nm, fac_code, src_db, src_table, src_column, "
                        " tgt_table, tgt_column, use_yn, created_at, created_by, updated_by) "
                        "VALUES (:g, :f, :s, :st, :sc, :tt, :tc, 'Y', NOW(), :w, :w)"),
                        {"g": f"{tgt} 매핑", "f": fac_v, "s": schema, "st": mt.name(schema, src_table), "sc": src_col, "tt": tgt,
                         "tc": tgt_col, "w": WHO})
                    n_map += 1
                ex = c.execute(text("SELECT id FROM ez_bot_mes.bot_adm_sync_config WHERE tgt_table = :t AND src_db = :s "
                                    "AND fac_code <=> :f"), {"t": tgt, "s": schema, "f": fac_v}).scalar()
                if ex:
                    c.execute(text("UPDATE ez_bot_mes.bot_adm_sync_config SET max_count = :m, use_yn = 'Y', "
                                   "updated_by = :w WHERE id = :id"), {"m": max_cnt, "w": WHO, "id": ex})
                else:
                    c.execute(text(
                        "INSERT INTO ez_bot_mes.bot_adm_sync_config (tgt_table, fac_code, src_db, max_count, sync_cycle, "
                        " use_yn, created_at, created_by, updated_at, updated_by) "
                        "VALUES (:t, :f, :s, :m, 0, 'Y', NOW(), :w, NOW(), :w)"),
                        {"t": tgt, "f": fac_v, "s": schema, "m": max_cnt, "w": WHO})

            # 코멘트 (이 설비 행만 지우고 다시 쓴다)
            c.execute(text("DELETE FROM ez_bot_mes.bot_prc_temp_comment WHERE fac_code = :f"), {"f": fac})
            for i2, (col, nm, role, code, unit, pcol) in enumerate(cfg["temp_tags"], 1):
                c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_prc_temp_comment (fac_code, col_name, col_comment, col_unit, scale_factor, "
                    " sort_order, use_yn, created_at, created_by) VALUES (:f, :c, :cm, :u, 1.0, :o, 'Y', NOW(), :w)"),
                    {"f": fac, "c": f"temp_val_{i2:03d}", "cm": nm, "u": unit, "o": i2, "w": WHO})
            c.execute(text("DELETE FROM ez_bot_mes.bot_mst_pattern_comment WHERE fac_code = :f"), {"f": fac})
            for i2, (col, nm, unit) in enumerate(ptrn_map(cfg), 1):   # 2026-12-07 하한·상한 칸 포함
                c.execute(text(
                    "INSERT INTO ez_bot_mes.bot_mst_pattern_comment (fac_code, col_name, col_comment, col_unit, "
                    " scale_factor, sort_order, use_yn, created_at, created_by) "
                    "VALUES (:f, :c, :cm, :u, 1.0, :o, 'Y', NOW(), :w)"),
                    {"f": fac, "c": f"ptrn_val_{i2:03d}", "cm": nm, "u": unit, "o": i2, "w": WHO})
            log(f"{schema}: 출처·설비매핑 등록, 컬럼 매핑 {n_map}행, 동기화 설정 {len(mapping_plan(schema))}건, "
                f"온도 코멘트 {len(cfg['temp_tags'])}, 패턴 코멘트 {len(ptrn_map(cfg))}")


HARDNESS_SETTING = {"table": "bot_prc_spc", "colFac": "fac_code", "colLot": "lot_no", "colValue": "surf_hrc_avg",
                    "colMin": "surf_hrc_min", "colMax": "surf_hrc_max", "colTime": "insp_dt",
                    "recentHours": 24, "watchN": 5, "watchM": 4, "bandPct": 25}


def register_hardness_banner():
    """경도값알람(bot_adm_banner_setting HARDNESS) → bot_prc_spc. 설비 제한 없음(fac_codes NULL)."""
    from app.core import banner as bn
    cur = bn.load_settings()["HARDNESS"]
    s = bn.save_setting("HARDNESS", {"enabled": True, "withinMin": cur.get("withinMin"), "facCodes": [],
                                      "options": HARDNESS_SETTING}, WHO)
    log(f"경도값알람 설정 저장: enabled={s['enabled']}, table={s['options']['table']}")


MIGRATIONS = ["bot_mst_pattern_unique.sql", "bot_prc_in_out_fac_code.sql", "bot_prc_spc.sql"]


def migrate():
    """ez_bot_web/docs/sql 의 표 변경 3개 적용 (여러 번 실행해도 결과 같음)"""
    d = EZ_BOT.parent / "ez_bot_web" / "docs" / "sql"
    raw = dbq.engine.raw_connection()
    try:
        cur = raw.cursor()
        for f in MIGRATIONS:
            lines = [ln for ln in (d / f).read_text(encoding="utf-8").splitlines() if not ln.strip().startswith("--")]
            for st in [x.strip() for x in "\n".join(lines).split(";") if x.strip()]:
                n = cur.execute(st)
                if st.upper().startswith(("DELETE", "UPDATE")):
                    log(f"  {f}: {' '.join(st.split())[:60]}… → {n}행")
            log(f"{f} 적용")
        raw.commit()
    finally:
        raw.close()


FAC_TABLES = ["bot_prc_temp", "bot_prc_work", "bot_prc_alarm", "bot_prc_spc", "bot_prc_in", "bot_prc_out",
              "bot_mst_pattern", "bot_mst_alarm"]


def reset(schemas):
    """챗봇 DB 에서 이 설비들의 동기화 행만 지우고 커서를 되돌린다 (build 를 다시 하기 전에).
    공통 기준정보(bot_mst_user / bot_mst_product)는 다른 출처와 겹칠 수 있어 그대로 둔다(동기화가 덮어씀)."""
    with dbq.engine.begin() as c:
        for schema in schemas:
            fac = SCHEMAS[schema]["fac"]
            out = []
            for t in FAC_TABLES:
                n = c.execute(text(f"DELETE FROM ez_bot_mes.{t} WHERE fac_code = :f"), {"f": fac}).rowcount
                out.append(f"{t}={n}")
            c.execute(text("UPDATE ez_bot_mes.bot_adm_sync_config SET last_code = NULL, last_sync_at = NULL "
                           "WHERE src_db = :s"), {"s": schema})
            log(f"{fac} 지움: " + ", ".join(out))


def notices(schemas):
    """세 설비 알림 판정 1회 (notice.run_facility) → 열린 경도값알람 목록"""
    from sqlalchemy import bindparam
    from app.core import notice as nt
    facs = [SCHEMAS[s]["fac"] for s in schemas]
    for fac in facs:
        log(f"{fac} 판정: {asyncio.run(nt.run_facility(fac))}")
    with dbq.engine.connect() as c:
        rows = c.execute(text(
            "SELECT fac_code, level, item, content, lot_no FROM ez_bot_mes.bot_adm_notice "
            "WHERE category = 'HARDNESS' AND status = 'OPEN' AND fac_code IN :f ORDER BY fac_code, id")
            .bindparams(bindparam("f", expanding=True)), {"f": facs}).mappings().all()
    for r in rows:
        log(f"  HARDNESS {r['fac_code']} {r['level']} [{r['item']}] {r['content']} (LOT {r['lot_no']})")
    if not rows:
        log("  열린 경도값알람 없음")


# =====================================================================
# daily / backfill — 거래 데이터를 날마다 이어 붙여 약 3달치를 유지 (2026-12-03)
#   기준정보(사용자·거래처·제품·패턴·수집항목·알람마스터)는 그대로 둔다.
# =====================================================================
LOTS_PER_DAY = (5, 6)          # 하루 입고·작업지시 수
GAP_MIN = (10, 40)             # LOT 사이 빈 시간(분)
PATROL_MIN = 30                # 진행 LOT 공정순회 검사 간격(분)
ALARM_CHUNK = timedelta(days=3)
TEMP_LOOKBACK = timedelta(days=6)


def day_rng(seed, schema, d, tag=""):
    return random.Random(f"{seed}-{schema}-{d:%Y%m%d}-{tag}")


def key_rng(seed, schema, key):
    return random.Random(f"{seed}-{schema}-{key}")


def plan_slots(seed, schema, d, have, t_cursor, limit_end=None):
    """그 날(d) 부족한 LOT 의 (시작, 종료) 목록 — (schema, 날짜) 로 정한 난수라 다시 돌려도 같다.
    하루 목표 5~6개, 하루를 목표 수로 나눈 칸 길이로 앞 LOT 끝(t_cursor) 뒤에 이어 붙인다(설비 하나라 겹치지 않음).
    이미 have 개 있으면 모자란 만큼만. 그 날 안에 시작할 자리가 없으면 덜 만든다."""
    rng = day_rng(seed, schema, d, "plan")
    target = rng.choice(LOTS_PER_DAY)
    need = target - have
    day0 = datetime.combine(d, dtime.min)
    day1 = day0 + timedelta(days=1)
    slot = timedelta(hours=24) / target
    out = []
    t = max(t_cursor or day0, day0 + timedelta(minutes=rng.randint(0, 30)))
    while need > 0:
        start = (t + timedelta(minutes=rng.randint(*GAP_MIN))).replace(second=0, microsecond=0)
        if start >= day1:
            break
        end = (start + slot - timedelta(minutes=rng.randint(*GAP_MIN))).replace(second=0, microsecond=0)
        if limit_end is not None and end > limit_end:
            break
        out.append((start, end))
        t = end
        need -= 1
    return target, out


# 2026-12-08 사용자 요청 "경도도 기준 안에서만": 샘플 경도는 기준 가운데 50% 안에서만, 일부러 넣던 NG(3%)·상한 쪽 상승은 끔
#   → 경도 기준 초과·미달 / 상한·하한 이상 알람은 경도알람 테스트로 넣을 때만 난다.
HARD_NG_RATE = 0.0
HARD_BAND = 0.25      # 위·아래 끝에서 기준 폭의 25% 는 비운다 (상한·하한 이상 판정 띠 bandPct 25 와 같음)


def hard_mid(v, lo, hi):
    w = hi - lo
    return max(lo + w * HARD_BAND + 0.1, min(hi - w * HARD_BAND - 0.1, v))


def surf_for_progress(rng, s_lo, s_hi, prog):
    """진행 LOT 공정순회 표면경도 — 기준 가운데 근처 (2026-12-08 전에는 30% 진행 뒤 상한 쪽 띠로 올라가게 만들었다)"""
    w = s_hi - s_lo
    return hard_mid((s_lo + s_hi) / 2 + rng.uniform(-w * 0.1, w * 0.1), s_lo, s_hi)


class Codes:
    """새 코드 번호 — 남아 있는 코드의 최댓값 다음 (보관 기간이 지나 지워도 앞으로만 간다)"""

    def __init__(self, c, pfx):
        self.pfx = pfx
        self.rcv_m, self.ship_m, self.lot_d, self.ch_d = {}, {}, {}, {}
        self.wo = self.insp = 0
        for (no,) in c.execute(text("SELECT rcv_no FROM tb_receipt")):
            m = re.match(rf"^I{pfx}(\d{{4}})-(\d+)$", no or "")
            if m:
                self.rcv_m[m[1]] = max(self.rcv_m.get(m[1], 0), int(m[2]))
        for (no,) in c.execute(text("SELECT lot_no FROM tb_receipt")):
            m = re.match(rf"^{pfx}(\d{{6}})-(\d+)$", no or "")
            if m:
                self.lot_d[m[1]] = max(self.lot_d.get(m[1], 0), int(m[2]))
        for (no,) in c.execute(text("SELECT ship_no FROM tb_shipment")):
            m = re.match(rf"^S{pfx}(\d{{4}})-(\d+)$", no or "")
            if m:
                self.ship_m[m[1]] = max(self.ship_m.get(m[1], 0), int(m[2]))
        for (no,) in c.execute(text("SELECT wo_no FROM tb_work_order")):
            m = re.match(rf"^W{pfx}\d{{4}}-(\d+)$", no or "")
            if m:
                self.wo = max(self.wo, int(m[1]))
        for (no,) in c.execute(text("SELECT insp_no FROM tb_hardness_inspect")):
            m = re.match(rf"^Q{pfx}\d{{4}}-(\d+)$", no or "")
            if m:
                self.insp = max(self.insp, int(m[1]))
        for (no,) in c.execute(text("SELECT charge_no FROM tb_work_order WHERE charge_no IS NOT NULL")):
            m = re.match(rf"^CH{pfx}(\d{{6}})-(\d+)$", no or "")
            if m:
                self.ch_d[m[1]] = max(self.ch_d.get(m[1], 0), int(m[2]))

    def _next(self, d, k):
        d[k] = d.get(k, 0) + 1
        return d[k]

    def rcv(self, dt):
        return f"I{self.pfx}{dt:%y%m}-{self._next(self.rcv_m, f'{dt:%y%m}'):04d}"

    def lot(self, dt):
        return f"{self.pfx}{dt:%y%m%d}-{self._next(self.lot_d, f'{dt:%y%m%d}'):02d}"

    def ship(self, dt):
        return f"S{self.pfx}{dt:%y%m}-{self._next(self.ship_m, f'{dt:%y%m}'):04d}"

    def charge(self, dt):
        return f"CH{self.pfx}{dt:%y%m%d}-{self._next(self.ch_d, f'{dt:%y%m%d}'):02d}"

    def wo_no(self, dt):
        self.wo += 1
        return f"W{self.pfx}{dt:%y%m}-{self.wo:04d}"

    def insp_no(self, dt):
        self.insp += 1
        return f"Q{self.pfx}{dt:%y%m}-{self.insp:05d}"


def _ins(c, table, row, ignore=False):
    cols = list(row)
    c.execute(text(f"INSERT {'IGNORE ' if ignore else ''}INTO {table} ({', '.join(cols)}) "
                   f"VALUES ({', '.join(':' + x for x in cols)})"), row)


def _masters(c):
    prods = {r["prod_cd"]: dict(r) for r in c.execute(text("SELECT * FROM tb_product")).mappings()}
    ptrns = {r["ptrn_cd"]: dict(r) for r in c.execute(text("SELECT * FROM tb_pattern")).mappings()}
    return prods, {p["prod_cd"]: p for p in ptrns.values()}, ptrns


def _spec(prod):
    f = lambda v: None if v is None else float(v)  # noqa: E731
    return (f(prod["surf_hrc_min"]), f(prod["surf_hrc_max"]), f(prod["core_hrc_min"]), f(prod["core_hrc_max"]),
            f(prod["ecd_min_mm"]), f(prod["ecd_max_mm"]))


def add_lots(c, cfg, schema, seed, codes, days, t_cursor, now, limit_end=None):
    """days 의 모자란 LOT 를 '계획' 으로 만든다(입고 + 작업지시). 상태는 advance() 가 시계에 맞춰 바꾼다."""
    prods, ptrn_by_prod, _ = _masters(c)
    have = {r[0]: int(r[1]) for r in c.execute(text(
        "SELECT DATE(plan_start_dt), COUNT(*) FROM tb_work_order GROUP BY DATE(plan_start_dt)"))}
    added = 0
    for d in days:
        n0 = have.get(d, 0)
        _, slots = plan_slots(seed, schema, d, n0, t_cursor, limit_end)
        for j, (start, end) in enumerate(slots):
            rng = day_rng(seed, schema, d, f"lot{n0 + j}")
            prod = rng.choice(cfg["products"])
            p = prods[prod]
            if cfg["mode"] == "batch":
                w = round(rng.uniform(700, 1150), -1)
            else:
                w = round(max(300.0, (end - start).total_seconds() / 3600 * cfg["rate_kg_h"] * rng.uniform(0.85, 1.0)), -1)
            rd = biz_hour(start - timedelta(hours=rng.uniform(4, 40)), rng)
            if rd > now - timedelta(minutes=5):          # 미래 계획 LOT 도 입고는 이미 끝난 것으로
                rd = (now - timedelta(minutes=rng.randint(5, 60))).replace(second=0, microsecond=0)
            if rd >= start:
                rd = start - timedelta(hours=1)
            wo_dt = max(rd, min(rd + timedelta(minutes=rng.randint(30, 180)), start - timedelta(minutes=10)))
            qty = int(round(w * 1000 / float(p["unit_wt_g"]), -2))
            rcv_no, lot_no = codes.rcv(rd), codes.lot(rd)
            recv = rng.choice(LOGISTICS)
            _ins(c, "tb_receipt", dict(
                rcv_no=rcv_no, rcv_dt=rd, equip_cd=cfg["fac"], cust_cd=p["cust_cd"], prod_cd=prod, lot_no=lot_no,
                qty=qty, unit="EA", weight_kg=w, spec=p["spec"],
                due_dt=(rd + timedelta(days=rng.randint(4, 9))).replace(hour=17, minute=0),
                recv_user_id=recv[0], recv_user_nm=recv[1],
                remark=rng.choice([None, None, None, "긴급", "도금 전 열처리", "부분 입고"])))
            _ins(c, "tb_work_order", dict(
                wo_no=codes.wo_no(start), wo_dt=wo_dt, rcv_no=rcv_no, lot_no=lot_no,
                charge_no=codes.charge(start) if cfg["mode"] == "batch" else None,
                prod_cd=prod, ptrn_cd=ptrn_by_prod[prod]["ptrn_cd"], equip_cd=cfg["fac"], qty=qty, unit="EA",
                weight_kg=w, plan_start_dt=start, start_dt=None, end_dt=None, plan_end_dt=end,
                work_status="계획", user_id=None, judge=None, remark=None))
            t_cursor = end
            added += 1
    return added


def _insp(c, cfg, codes, wo, typ, when, surf, core, ecd, judge, reason, rng, s_hi=None):
    pts = [round(surf + rng.gauss(0, 0.3), 1) for _ in range(3)] if s_hi is None else \
          [min(round(surf + d, 1), s_hi - 0.1) for d in (-0.1, 0.0, 0.1)]
    _ins(c, "tb_hardness_inspect", dict(
        insp_no=codes.insp_no(when), wo_no=wo["wo_no"], lot_no=wo["lot_no"], prod_cd=wo["prod_cd"], equip_cd=cfg["fac"],
        insp_type=typ, insp_dt=when.replace(second=0, microsecond=0), surf_hrc_1=pts[0], surf_hrc_2=pts[1],
        surf_hrc_3=pts[2], surf_hrc_avg=round(sum(pts) / 3, 1), core_hrc=r1(core),
        ecd_mm=None if ecd is None else round(ecd, 2), judge=judge, ng_reason=reason,
        inspector_id=rng.choice(INSPECTORS)))


def advance(c, cfg, schema, seed, codes, now):
    """시계에 맞춰 상태를 옮긴다 — 시작 / 종료(검사 2건·판정) / 진행 LOT 공정순회 / 출고"""
    prods, _, _ = _masters(c)
    st = dict(started=0, closed=0, insp=0, shipped=0)

    def clip(v, lo, hi, m=0.3):
        return max(lo + m, min(hi - m, v))

    rows = [dict(r) for r in c.execute(text(
        "SELECT * FROM tb_work_order WHERE work_status IN ('계획', '진행') ORDER BY plan_start_dt, wo_no")).mappings()]
    # 진행 LOT 가 없고 다음 계획이 1시간 안이면 지금 시작(늘 하나는 진행 중이도록)
    if not any(w["work_status"] == "진행" and (w["plan_end_dt"] or now) > now for w in rows):
        nxt = [w for w in rows if w["work_status"] == "계획" and w["plan_start_dt"] > now]
        if nxt and nxt[0]["plan_start_dt"] - now <= timedelta(hours=1):
            c.execute(text("UPDATE tb_work_order SET plan_start_dt = :n, upd_dt = NOW() WHERE wo_no = :w"),
                      {"n": now, "w": nxt[0]["wo_no"]})
            nxt[0]["plan_start_dt"] = now
    for w in rows:
        rng = key_rng(seed, schema, w["wo_no"])
        if w["work_status"] == "계획" and w["plan_start_dt"] <= now:
            w.update(work_status="진행", start_dt=w["plan_start_dt"], user_id=rng.choice(WORKERS))
            c.execute(text("UPDATE tb_work_order SET work_status = '진행', start_dt = :s, user_id = :u, upd_dt = NOW() "
                           "WHERE wo_no = :w"), {"s": w["start_dt"], "u": w["user_id"], "w": w["wo_no"]})
            st["started"] += 1
        if w["work_status"] != "진행":
            continue
        p = prods[w["prod_cd"]]
        s_lo, s_hi, c_lo, c_hi, e_lo, e_hi = _spec(p)
        carb = e_lo is not None
        end = w["plan_end_dt"]
        if end is not None and end <= now:
            # 종료 — 중간(공정순회 기록이 없을 때)·최종 검사, 약 3% NG
            n_patrol = c.execute(text("SELECT COUNT(*) FROM tb_hardness_inspect WHERE wo_no = :w AND insp_type = '공정순회'"),
                                 {"w": w["wo_no"]}).scalar()
            plan = []
            if not n_patrol:
                plan.append(("중간", w["start_dt"] + (end - w["start_dt"]) / 2))
            plan.append(("최종", min(now, end + timedelta(minutes=rng.randint(10, 30)))))
            ng = rng.random() < HARD_NG_RATE
            judge, remark = "OK", None
            for i, (typ, when) in enumerate(plan):
                surf = hard_mid(rng.gauss((s_lo + s_hi) / 2, (s_hi - s_lo) / 12), s_lo, s_hi)
                core = clip(rng.gauss((c_lo + c_hi) / 2, (c_hi - c_lo) / 9), c_lo, c_hi) if carb else surf - rng.uniform(0.2, 1.0)
                ecd = clip(rng.gauss((e_lo + e_hi) / 2, (e_hi - e_lo) / 9), e_lo, e_hi, 0.02) if carb else None
                j, why = "OK", None
                if ng and i == len(plan) - 1:
                    kind = rng.choice(["high", "low", "ecd"] if carb else ["high", "low"])
                    if kind == "high":
                        surf, why = s_hi + rng.uniform(0.4, 1.5), f"표면경도 상한 초과 (기준 {s_lo:g}~{s_hi:g} HRC)"
                    elif kind == "low":
                        surf, why = s_lo - rng.uniform(0.4, 1.5), f"표면경도 하한 미달 (기준 {s_lo:g}~{s_hi:g} HRC)"
                    else:
                        ecd, why = e_lo - rng.uniform(0.03, 0.06), f"유효경화깊이 미달 (기준 {e_lo:g}~{e_hi:g} mm)"
                    j, judge, remark = "NG", "NG", "경도 NG — 재열처리 검토(출고 보류)"
                _insp(c, cfg, codes, w, typ, when, surf, core, ecd, j, why, rng)
                st["insp"] += 1
            c.execute(text("UPDATE tb_work_order SET work_status = '완료', end_dt = :e, judge = :j, remark = :r, "
                           "upd_dt = NOW() WHERE wo_no = :w"), {"e": end, "j": judge, "r": remark, "w": w["wo_no"]})
            st["closed"] += 1
            continue
        # 진행 중 — 공정순회 검사를 PATROL_MIN 간격으로 이어 붙임 (뒤쪽은 상한 쪽 쏠림)
        last = c.execute(text("SELECT MAX(insp_dt) FROM tb_hardness_inspect WHERE wo_no = :w AND insp_type = '공정순회'"),
                         {"w": w["wo_no"]}).scalar()
        t = (last + timedelta(minutes=PATROL_MIN)) if last else w["start_dt"] + timedelta(minutes=40)
        span = ((end or now + timedelta(hours=4)) - w["start_dt"]).total_seconds() or 1
        while t <= now - timedelta(minutes=2):
            r2 = key_rng(seed, schema, f"{w['wo_no']}-{t:%Y%m%d%H%M}")
            prog = (t - w["start_dt"]).total_seconds() / span
            surf = surf_for_progress(r2, s_lo, s_hi, prog)
            core = r2.gauss((c_lo + c_hi) / 2, 0.6) if carb else surf - 0.5
            ecd = ((e_lo + e_hi) / 2 + 0.04 * max(0.0, prog - 0.3)) if carb else None
            _insp(c, cfg, codes, w, "공정순회", t, surf, core, ecd, "OK", None, r2,
                  s_hi=s_hi if prog >= 0.3 else None)
            st["insp"] += 1
            t += timedelta(minutes=PATROL_MIN)

    # 출고 — 완료·OK LOT, 종료 4~36시간 뒤(그 시각이 지나면)
    due = c.execute(text(
        "SELECT w.wo_no, w.rcv_no, w.lot_no, w.qty, w.weight_kg, w.end_dt, r.cust_cd FROM tb_work_order w "
        "JOIN tb_receipt r ON r.rcv_no = w.rcv_no LEFT JOIN tb_shipment s ON s.wo_no = w.wo_no "
        "WHERE w.work_status = '완료' AND w.judge = 'OK' AND s.ship_no IS NULL ORDER BY w.end_dt")).mappings().all()
    for w in due:
        rng = key_rng(seed, schema, f"{w['wo_no']}-ship")
        sd = biz_hour(w["end_dt"] + timedelta(hours=rng.uniform(4, 36)), rng)
        if sd <= w["end_dt"]:
            sd = w["end_dt"] + timedelta(hours=3)
        if sd > now:
            continue
        who = rng.choice(LOGISTICS)
        _ins(c, "tb_shipment", dict(
            ship_no=codes.ship(sd), ship_dt=sd, equip_cd=cfg["fac"], rcv_no=w["rcv_no"], wo_no=w["wo_no"],
            cust_cd=w["cust_cd"], lot_no=w["lot_no"], qty=w["qty"], unit="EA", weight_kg=w["weight_kg"], ship_type="1",
            ship_user_nm=who[1], remark=rng.choice([None, None, None, "성적서 동봉", "고객 차량 상차"])))
        st["shipped"] += 1
    return st


def _lot_at_db(c, now):
    wos = [dict(r) for r in c.execute(text(
        "SELECT wo_no, lot_no, ptrn_cd, start_dt, end_dt FROM tb_work_order WHERE start_dt IS NOT NULL")).mappings()]
    return make_lot_at(wos, now)


def append_temp(c, cfg, now, points=None):
    """마지막 기록 다음 분부터 지금 직전 분까지 수집기 1분 평균을 값 그대로 이어 붙임 (2026-12-03 temp_point 기준).
    points: fetch_temp_points() 결과 — 주면 수집기 온도 주소 표와 tb_collect_tag 를 비교해 바뀐 주소를 반영한다
    (관리 화면에서 주소를 바꾼 경우. 지난 기록은 그대로 두고 이후부터 새 주소). 예전 환산식 행이면 건너뛴다."""
    tags = tags_from_db(c)
    if tags is None:
        log(f"  {cfg['fac']}: tb_collect_tag 가 예전 환산식(scale/offset) — 온도 건너뜀. temp-from-points 를 먼저 실행하세요.")
        return 0
    if points is not None:
        new = resolve_temp_tags(cfg, *points)
        if not same_tag_set(tags, new):
            rows_t = temp_tag_rows(cfg, new)
            c.execute(text("DELETE FROM tb_collect_tag WHERE kind = 'TEMP'"))
            insert_rows(c, "tb_collect_tag", rows_t)
            temp_col_comments(c, cfg, new)
            log(f"  {cfg['fac']}: 수집기 온도 주소가 바뀌어 수집 항목 TEMP {len(rows_t)}행으로 갱신 — {describe_tags(new)}")
            tags = new
    last = c.execute(text("SELECT MAX(record_time) FROM tb_temp_log")).scalar()
    end = now.replace(second=0, microsecond=0)          # 지금 분은 아직 덜 찼으므로 빼고
    start = (last + timedelta(minutes=1)) if last else end - TEMP_LOOKBACK
    if start >= end:
        return 0
    series = asyncio.run(fetch_temp_series(tags, start, end))        # 하루씩 끊어 부름(50주소·31일·10만점 안)
    series = {k: v for k, v in series.items() if start <= k < end}
    if not series and end - start > timedelta(minutes=10):
        log(f"  {cfg['fac']}: 수집기 과거값(/history)이 {start:%m-%d %H:%M} 이후 비어 있음 — 수집기의 기록 저장(InfluxDB) 확인 필요. "
            f"기록이 돌아오면 다음 실행에서 그 구간부터 이어 붙인다.")
    _, _, ptrns = _masters(c)
    rows = temp_rows(cfg, tags, series, _lot_at_db(c, now), ptrns)
    for i in range(0, len(rows), 2000):
        cols = list(rows[0])
        c.execute(text(f"INSERT IGNORE INTO tb_temp_log ({', '.join(cols)}) VALUES ({', '.join(':' + x for x in cols)})"),
                  rows[i:i + 2000])
    return len(rows)


# =============================================
# 지금 값 기록 (2026-12-08) — 수집기 과거값(/history)이 12-06 10:36 부터 비어 있어
#   LOT 온도추이가 안 나오던 문제. 1분마다 수집기 지금 값(PV/SV)을 그 분의 행으로 넣는다.
#   예약작업 "EZBOT 샘플 온도 기록"(run_live_temp.bat, 1분) → live-temp. 과거값이 돌아오면 작업만 끄면 된다
#   (append_temp 는 마지막 기록 다음 분부터 이어 붙이므로 겹치지 않는다).
# =============================================
def _code_of_col(cfg):
    return {col: str(code).upper() for col, nm, role, code, unit, pcol in cfg["temp_tags"]}


def live_values(cfg, tags, pts_by_code):
    """수집기 지금 값 → {col: 값} (주소가 있는 칸만, 품질 나쁜 값은 뺀다)"""
    code_of = _code_of_col(cfg)
    out = {}
    for t in tags:
        if not t["addr"]:
            continue
        p = pts_by_code.get(code_of.get(t["col"]))
        e = (p or {}).get("pv" if t["role"] == "PV" else "sv") or {}
        v = e.get("value")
        if v is None or e.get("quality") not in (0, None):
            continue
        out[t["col"]] = float(v)
    return out


def _temp_pairs(schema):
    tgt = next(p for t, p, _, _ in mapping_plan(schema) if t == "bot_prc_temp")
    return [(s, t) for s, t in tgt[1] if t != "measured_dt"]


def _insert_temp(c, rows):
    for i in range(0, len(rows), 2000):
        cols = list(rows[0])
        c.execute(text(f"INSERT IGNORE INTO tb_temp_log ({', '.join(cols)}) VALUES ({', '.join(':' + x for x in cols)})"),
                  rows[i:i + 2000])


def live_temp(schemas):
    """1분마다 — 수집기 지금 값을 이번 분 행으로 넣고 bot_prc_temp 로 동기화 (같은 분은 uk_temp_time 으로 한 번만)"""
    from app.core import temp_points as tp
    now = datetime.now().replace(second=0, microsecond=0)
    data = asyncio.run(tp.list_points(None, values=True))
    for schema in schemas:
        cfg = SCHEMAS[schema]
        pts = {str(p.get("code") or "").upper(): p for p in data["points"] if p.get("facCode") == cfg["fac"]}
        with mes_engine(schema).begin() as c:
            tags = tags_from_db(c)
            if tags is None:
                log(f"{schema}: tb_collect_tag 가 예전 환산식 — 건너뜀")
                continue
            vals = live_values(cfg, tags, pts)
            if not vals:
                log(f"{schema}: 수집기 지금 값이 없음 — 건너뜀")
                continue
            _, _, ptrns = _masters(c)
            rows = temp_rows(cfg, tags, {now: vals}, _lot_at_db(c, now), ptrns)
            _insert_temp(c, rows)
        n = temp_sync_fallback(schema, cfg["fac"], _temp_pairs(schema))
        log(f"{schema}: {now:%m-%d %H:%M} 지금 값 {len(vals)}칸 기록, bot_prc_temp +{n}")


GAP_BAND_DIV = 15     # 빈 구간 채우기 — 기준(하한~상한) 폭의 1/15 띠 안 (sim_range_align 과 같은 띠)


def _gap_center(t, ptn, pt):
    """칸 하나의 (가운데, 반폭) — 패턴 하한·상한 → 패턴 값 → 수집기 샘플 범위(simMin~simMax) 순"""
    pcol = t.get("pcol")
    if ptn and pcol:
        lo, hi = ptn.get(f"{pcol}_lo"), ptn.get(f"{pcol}_hi")
        if lo is not None and hi is not None and float(hi) > float(lo):
            lo, hi = float(lo), float(hi)
            return (lo + hi) / 2, (hi - lo) / GAP_BAND_DIV / 2
        if ptn.get(pcol) is not None:
            v = float(ptn[pcol])
            return v, max(abs(v) * 0.002, 0.01)
    if pt and pt.get("simMin") is not None and pt.get("simMax") is not None:
        a, b = float(pt["simMin"]), float(pt["simMax"])
        return (a + b) / 2, (b - a) / 2
    return None, None


def fill_temp_gap(schemas, seed, apply=False):
    """한 번만 — 마지막 기록 다음 분 ~ 지금 직전 분의 빈 구간을 '만든 값'으로 채운다 (2026-12-08 사용자 승인).
    수집기 기록이 없는 구간이므로 실제 값이 아니다. 값은 그 시각 LOT 패턴 기준의 가운데 띠 안(알람 없음).
    SP 칸은 패턴 값(없으면 수집기 지금 SV). 되돌리기: 로그에 찍힌 구간을 record_time 으로 지우면 된다."""
    from app.core import temp_points as tp
    now = datetime.now().replace(second=0, microsecond=0)
    data = asyncio.run(tp.list_points(None, values=True))
    for schema in schemas:
        cfg = SCHEMAS[schema]
        code_of = _code_of_col(cfg)
        pts = {str(p.get("code") or "").upper(): p for p in data["points"] if p.get("facCode") == cfg["fac"]}
        with mes_engine(schema).begin() as c:
            tags = tags_from_db(c)
            if tags is None:
                continue
            last = c.execute(text("SELECT MAX(record_time) FROM tb_temp_log WHERE record_time < :n - INTERVAL 5 MINUTE"),
                             {"n": now}).scalar()
            have = {r[0] for r in c.execute(text("SELECT record_time FROM tb_temp_log WHERE record_time > :l"),
                                            {"l": last or now})}
            # 챗봇 표(bot_prc_temp)에 이미 있는 시각(다른 경로로 복사된 12-06~12-07 등)은 건너뛴다 — 중복 방지
            with dbq.engine.connect() as cb:
                bot_last = cb.execute(text("SELECT MAX(measured_dt) FROM ez_bot_mes.bot_prc_temp WHERE fac_code = :f "
                                           "AND measured_dt < :n - INTERVAL 5 MINUTE"), {"f": cfg["fac"], "n": now}).scalar()
            last = max([x for x in (last, bot_last) if x is not None], default=None)
            start = (last + timedelta(minutes=1)) if last else now - timedelta(days=1)
            minutes = []
            t = start
            while t < now:
                if t not in have:
                    minutes.append(t)
                t += timedelta(minutes=1)
            if not minutes:
                log(f"{schema}: 빈 구간 없음")
                continue
            _, _, ptrns = _masters(c)
            lot_at = _lot_at_db(c, now)
            rng = key_rng(seed, schema, f"gap{start:%Y%m%d%H%M}")
            phase = {tg["col"]: rng.uniform(0, 6.283) for tg in tags}
            series = {}
            for k in minutes:
                w, lastw = lot_at(k)
                ptn = ptrns.get((w or lastw or {}).get("ptrn_cd"))
                vals = {}
                for tg in tags:
                    if not tg["addr"]:
                        continue
                    pt = pts.get(code_of.get(tg["col"]))
                    if tg["role"] == "SP":
                        if ptn and tg.get("pcol") and ptn.get(tg["pcol"]) is not None:
                            vals[tg["col"]] = float(ptn[tg["pcol"]])
                        elif pt and (pt.get("sv") or {}).get("value") is not None:
                            vals[tg["col"]] = float(pt["sv"]["value"])
                        continue
                    mid, half = _gap_center(tg, ptn, pt)
                    if mid is None:
                        continue
                    m = (k - start).total_seconds() / 60
                    wave = 0.6 * math.sin(m / 37 * 6.283 + phase[tg["col"]]) + 0.4 * rng.uniform(-1, 1)
                    vals[tg["col"]] = round(mid + half * wave, 2)
                series[k] = vals
            rows = temp_rows(cfg, tags, series, lot_at, ptrns)
            log(f"{schema}: 빈 구간 {minutes[0]:%m-%d %H:%M} ~ {minutes[-1]:%m-%d %H:%M} {len(rows)}분 "
                f"{'채움(만든 값)' if apply else '— 미리 보기 (--apply 로 적용)'}")
            if rows:
                ex = rows[len(rows) // 2]
                log("  예: " + ", ".join(f"{k}={v}" for k, v in ex.items() if v is not None and k.startswith('tag_val'))[:300])
            if apply and rows:
                _insert_temp(c, rows)
        if apply:
            n = temp_sync_fallback(schema, cfg["fac"], _temp_pairs(schema))
            log(f"  {schema}: bot_prc_temp +{n}")


async def _alarm_events_chunked(cfg, addrs, start, end):
    out = {}
    t = start
    while t < end:
        t2 = min(t + ALARM_CHUNK, end)
        part = await fetch_alarm_events(cfg, addrs, t, t2)
        for a, pts in part.items():
            out.setdefault(a, []).extend(pts)
        t = t2
    return out


DAILY_ALARM_MAX = 30   # 설비별 하루 알람 이력 최대 건수 (사용자 결정 2026-12-03, 알람 관리 달력과 같은 한도)


def append_alarms(c, cfg, now):
    """선택한 알람 태그(use_yn=Y) — 마지막 저장 이후 이벤트를 붙이고, '발생 중' 이던 알람은 해제되면 고친다"""
    plc, _ = cfg["alarm_plc"]
    addrs = [r[0] for r in c.execute(text("SELECT address FROM tb_collect_tag WHERE kind = 'ALARM' AND use_yn = 'Y'"))]
    if not addrs:
        return 0, 0
    last_by = {r[0]: r[1] for r in c.execute(text("SELECT alarm_cd, MAX(occur_dt) FROM tb_alarm_log GROUP BY alarm_cd"))}
    open_rows = {r["alarm_cd"]: r for r in c.execute(text(
        "SELECT alarm_seq, alarm_cd, occur_dt FROM tb_alarm_log WHERE alarm_state = 'Y'")).mappings()}
    starts = [v for v in last_by.values() if v] + [r["occur_dt"] for r in open_rows.values()]
    start = min(starts) if starts else now - timedelta(hours=24)
    start = max(start, now - timedelta(days=30))                       # /history 31일 제한
    events = asyncio.run(_alarm_events_chunked(cfg, addrs, start, now))
    master = {r["alarm_cd"]: dict(r) for r in c.execute(text("SELECT * FROM tb_alarm_master")).mappings()}
    lot_at = _lot_at_db(c, now)
    added = closed = 0
    # 2026-12-03: 하루 최대 DAILY_ALARM_MAX 건까지만 — 이미 있는 날짜별 건수부터 센다
    per_day = {r[0]: int(r[1]) for r in c.execute(text(
        "SELECT DATE(occur_dt), COUNT(*) FROM tb_alarm_log WHERE occur_dt >= :s GROUP BY DATE(occur_dt)"),
        {"s": start.replace(hour=0, minute=0, second=0, microsecond=0)})}
    for addr, t1, t2 in pair_alarm_events(events, {a: r["occur_dt"] for a, r in open_rows.items()}):
        o = open_rows.get(addr)
        if o is not None and t1 == o["occur_dt"]:
            if t2 is not None:
                c.execute(text("UPDATE tb_alarm_log SET clear_dt = :t, alarm_state = 'N', duration_sec = :d "
                               "WHERE alarm_seq = :s"), {"t": t2, "d": int((t2 - t1).total_seconds()), "s": o["alarm_seq"]})
                closed += 1
            continue
        if last_by.get(addr) is not None and t1 <= last_by[addr]:
            continue                                                    # 이미 저장된 구간
        if per_day.get(t1.date(), 0) >= DAILY_ALARM_MAX:
            continue                                                    # 그날 한도(30건)를 채웠다
        _ins(c, "tb_alarm_log", alarm_row(cfg, plc, master, addr, t1, t2, lot_at))
        per_day[t1.date()] = per_day.get(t1.date(), 0) + 1
        added += 1
    return added, closed


def _delete_loop(c, sql, params, batch=20000):
    n = 0
    while True:
        k = c.execute(text(sql + f" LIMIT {batch}"), params).rowcount
        n += k
        if k < batch:
            return n


def retention(c, now, keep_days):
    """keep_days 보다 오래된 LOT(완료, 종료일 기준)의 검사·출고·입고·작업지시, 그리고 온도·알람 기록을 지운다"""
    cut = now - timedelta(days=keep_days)
    p = {"cut": cut}
    old = "SELECT wo_no FROM tb_work_order WHERE work_status = '완료' AND end_dt < :cut"
    d = {}
    d["insp"] = c.execute(text(f"DELETE FROM tb_hardness_inspect WHERE wo_no IN ({old})"), p).rowcount
    d["ship"] = c.execute(text(f"DELETE FROM tb_shipment WHERE wo_no IN ({old})"), p).rowcount
    d["rcv"] = c.execute(text(
        "DELETE r FROM tb_receipt r JOIN tb_work_order w ON w.rcv_no = r.rcv_no "
        "WHERE w.work_status = '완료' AND w.end_dt < :cut"), p).rowcount
    d["wo"] = c.execute(text("DELETE FROM tb_work_order WHERE work_status = '완료' AND end_dt < :cut"), p).rowcount
    d["rcv"] += c.execute(text(
        "DELETE FROM tb_receipt WHERE rcv_dt < :cut AND rcv_no NOT IN (SELECT rcv_no FROM tb_work_order)"), p).rowcount
    d["temp"] = _delete_loop(c, "DELETE FROM tb_temp_log WHERE record_time < :cut", p)
    d["alarm"] = _delete_loop(c, "DELETE FROM tb_alarm_log WHERE occur_dt < :cut", p)
    return d


# =====================================================================
# 매시간 LOT (2026-12-07) — 미래 시각 없음, 늘 가장 최근 LOT 하나만 진행 중
# =====================================================================
HOUR_LOTS = (4, 6)             # 시간당 새 LOT 수
HOUR_WINDOW = timedelta(hours=1)   # 새 LOT 시작 창은 최근 1시간까지만 (오래 멈췄어도)
RUN_TAIL = timedelta(minutes=15)   # 마지막(진행) LOT 는 지금보다 15분 이상 전에 시작 — 공정순회 자리
MIN_WINDOW = timedelta(minutes=20) # 창이 이보다 짧으면 이번엔 만들지 않음
MIN_LOT_MIN = 4                # LOT 하나 최소 길이(분)
HOUR_PATROL_MIN = 30           # 진행 LOT 공정순회 간격(분) — 2026-12-16 LOT 3~4시간이 되며 3분 → 30분
PATROL_KEEP = timedelta(hours=5)   # 오래 멈췄다 돌 때 공정순회는 최근 5시간만 채운다
# 2026-12-16 사용자 요청: LOT 시작~종료 = 배치로 약 3시간, 메시벨트로·공통연속로 약 4시간 (SCHEMAS[..]["lot_min"])
#   하루를 lot_min 칸으로 나눈 자리(00:00, 03:00 … / 00:00, 04:00 …)에서 LOT_JITTER 분 늦게 시작한다.
#   챗봇 알람 발생 달력(app/core/alarm_plan.py LOT_MIN)이 같은 칸 안쪽(시작+25분 ~ 끝-10분)에만 알람을 넣어
#   모든 LOT 에 알람이 들어간다 → 두 곳의 칸 길이를 같이 바꿀 것.
LOT_JITTER = (2, 18)
FINAL_AFTER_MIN = (1, 3)       # 닫힌 LOT 최종검사 = 종료 1~3분 뒤 (≤ 지금)


def plan_hour(seed, schema, now, after, made_this_hour=False):
    """이번 실행에서 만들 새 LOT 시작 시각들 (오름차순) — 순수 함수.
    after: 이미 있는 마지막 활동 시각 = max(마지막 LOT 시작, 마지막 검사 시각). 새 LOT 는 그 뒤에서만 시작한다
           (진행 LOT 의 공정순회가 지금까지 쌓여 있으므로, 그보다 앞에 새 LOT 를 끼우면 닫힌 LOT 뒤에 검사가 남는다).
    창 = [max(after+1분, 지금-1시간), 지금-15분]. 창이 20분보다 짧거나 이번 시(時)에 이미 만들었으면 [].
    개수 4~6 (창이 짧으면 LOT 당 4분 이상이 되도록 줄임), (schema, 지금의 시) 로 정한 난수."""
    if made_this_hour:
        return []
    now = now.replace(second=0, microsecond=0)
    h0 = now.replace(minute=0)
    lo = now - HOUR_WINDOW
    if after is not None:
        lo = max(lo, after.replace(second=0, microsecond=0) + timedelta(minutes=1))
    hi = now - RUN_TAIL
    if hi - lo < MIN_WINDOW:
        return []
    span = int((hi - lo).total_seconds() // 60)
    rng = random.Random(f"{seed}-{schema}-{h0:%Y%m%d%H}-hour")
    n = min(rng.randint(*HOUR_LOTS), max(1, span // MIN_LOT_MIN))
    slot = span / n
    out = []
    for i in range(n):
        t = lo + timedelta(minutes=int(i * slot + rng.uniform(0, slot * 0.5)))
        if out and t <= out[-1]:
            t = out[-1] + timedelta(minutes=1)
        out.append(min(t, hi))
    return out


def grid_starts(seed, schema, lot_min, after, until):
    """LOT 시작 시각들 (after < t <= until, 오름차순) — 순수 함수. 날마다 00:00 부터 lot_min 칸, 칸마다
    (schema, 날짜, 칸 번호)로 정한 LOT_JITTER 분 늦게. 같은 입력이면 늘 같은 결과(다시 돌려도 같은 LOT)."""
    if until is None or (after is not None and until <= after):
        return []
    d = (after or until - timedelta(days=1)).date()
    out = []
    while datetime.combine(d, dtime.min) <= until:
        day0 = datetime.combine(d, dtime.min)
        for k in range(max(1, 1440 // lot_min)):
            j = random.Random(f"{seed}-{schema}-{d:%Y%m%d}-{k}-lot").randint(*LOT_JITTER)
            t = day0 + timedelta(minutes=k * lot_min + j)
            if (after is None or t > after) and t <= until:
                out.append(t)
        d += timedelta(days=1)
    return out


def chain_lots(starts):
    """시작 시각들 → [(시작, 종료)] — 앞 LOT 종료 = 다음 LOT 시작, 마지막은 종료 없음(None)"""
    return [(t, starts[i + 1] if i + 1 < len(starts) else None) for i, t in enumerate(starts)]


def _new_running_lot(c, cfg, schema, seed, codes, prods, ptrn_by_prod, start):
    rng = key_rng(seed, schema, f"lot-{start:%Y%m%d%H%M}")
    prod = rng.choice(cfg["products"])
    p = prods[prod]
    w = round(rng.uniform(700, 1150) if cfg["mode"] == "batch" else rng.uniform(300, 900), -1)
    rd = start - timedelta(minutes=rng.randint(0, 5))           # 입고 = 시작 직전
    qty = int(round(w * 1000 / float(p["unit_wt_g"]), -2))
    rcv_no, lot_no = codes.rcv(rd), codes.lot(rd)
    recv = rng.choice(LOGISTICS)
    _ins(c, "tb_receipt", dict(
        rcv_no=rcv_no, rcv_dt=rd, equip_cd=cfg["fac"], cust_cd=p["cust_cd"], prod_cd=prod, lot_no=lot_no,
        qty=qty, unit="EA", weight_kg=w, spec=p["spec"],
        due_dt=(rd + timedelta(days=rng.randint(4, 9))).replace(hour=17, minute=0, second=0, microsecond=0),
        recv_user_id=recv[0], recv_user_nm=recv[1], remark=rng.choice([None, None, None, "긴급", "도금 전 열처리"])))
    wo_no = codes.wo_no(start)
    _ins(c, "tb_work_order", dict(
        wo_no=wo_no, wo_dt=rd, rcv_no=rcv_no, lot_no=lot_no,
        charge_no=codes.charge(start) if cfg["mode"] == "batch" else None,
        prod_cd=prod, ptrn_cd=ptrn_by_prod[prod]["ptrn_cd"], equip_cd=cfg["fac"], qty=qty, unit="EA", weight_kg=w,
        plan_start_dt=start, start_dt=start, end_dt=None, plan_end_dt=None, work_status="진행",
        user_id=rng.choice(WORKERS), judge=None, remark=None))
    return wo_no


def close_lot(c, cfg, schema, seed, codes, prods, w, end, now):
    """LOT 닫기 — 종료 시각, 최종검사(공정순회가 없으면 중간검사도), 약 3% NG. 모든 검사 시각 ≤ now. → 검사 건수"""
    rng = key_rng(seed, schema, w["wo_no"])
    s_lo, s_hi, c_lo, c_hi, e_lo, e_hi = _spec(prods[w["prod_cd"]])
    carb = e_lo is not None

    def clip(v, lo, hi, m=0.3):
        return max(lo + m, min(hi - m, v))

    # 다음 LOT 가 시작된 뒤에 이 LOT 이름으로 남은 공정순회는 지운다 (칸 LOT 는 다음 실행에서 닫히므로)
    c.execute(text("DELETE FROM tb_hardness_inspect WHERE wo_no = :w AND insp_type = '공정순회' AND insp_dt > :e"),
              {"w": w["wo_no"], "e": end})
    n_patrol = c.execute(text("SELECT COUNT(*) FROM tb_hardness_inspect WHERE wo_no = :w AND insp_type = '공정순회'"),
                         {"w": w["wo_no"]}).scalar()
    plan = []
    if not n_patrol:
        plan.append(("중간", w["start_dt"] + (end - w["start_dt"]) / 2))
    plan.append(("최종", min(now, end + timedelta(minutes=rng.randint(*FINAL_AFTER_MIN)))))
    ng = rng.random() < HARD_NG_RATE
    judge, remark = "OK", None
    for i, (typ, when) in enumerate(plan):
        surf = hard_mid(rng.gauss((s_lo + s_hi) / 2, (s_hi - s_lo) / 12), s_lo, s_hi)
        core = clip(rng.gauss((c_lo + c_hi) / 2, (c_hi - c_lo) / 9), c_lo, c_hi) if carb else surf - rng.uniform(0.2, 1.0)
        ecd = clip(rng.gauss((e_lo + e_hi) / 2, (e_hi - e_lo) / 9), e_lo, e_hi, 0.02) if carb else None
        j, why = "OK", None
        if ng and i == len(plan) - 1:
            kind = rng.choice(["high", "low", "ecd"] if carb else ["high", "low"])
            if kind == "high":
                surf, why = s_hi + rng.uniform(0.4, 1.5), f"표면경도 상한 초과 (기준 {s_lo:g}~{s_hi:g} HRC)"
            elif kind == "low":
                surf, why = s_lo - rng.uniform(0.4, 1.5), f"표면경도 하한 미달 (기준 {s_lo:g}~{s_hi:g} HRC)"
            else:
                ecd, why = e_lo - rng.uniform(0.03, 0.06), f"유효경화깊이 미달 (기준 {e_lo:g}~{e_hi:g} mm)"
            j, judge, remark = "NG", "NG", "경도 NG — 재열처리 검토(출고 보류)"
        _insp(c, cfg, codes, w, typ, when, surf, core, ecd, j, why, rng)
    c.execute(text("UPDATE tb_work_order SET work_status = '완료', end_dt = :e, plan_end_dt = :e, judge = :j, "
                   "remark = :r, upd_dt = NOW() WHERE wo_no = :w"),
              {"e": end, "j": judge, "r": remark, "w": w["wo_no"]})
    return len(plan)


def patrol_running(c, cfg, schema, seed, codes, prods, w, now):
    """진행 LOT 공정순회 — HOUR_PATROL_MIN 간격, 지금 직전까지(최근 1시간만). 30% 이후는 상한 쪽 띠 안에서 상승."""
    s_lo, s_hi, c_lo, c_hi, e_lo, e_hi = _spec(prods[w["prod_cd"]])
    carb = e_lo is not None
    last = c.execute(text("SELECT MAX(insp_dt) FROM tb_hardness_inspect WHERE wo_no = :w AND insp_type = '공정순회'"),
                     {"w": w["wo_no"]}).scalar()
    t = (last + timedelta(minutes=HOUR_PATROL_MIN)) if last else w["start_dt"] + timedelta(minutes=2)
    t = max(t, now - PATROL_KEEP)
    span = max((now - w["start_dt"]).total_seconds(), 15 * 60)
    n = 0
    while t <= now - timedelta(minutes=1):
        r2 = key_rng(seed, schema, f"{w['wo_no']}-{t:%Y%m%d%H%M}")
        prog = (t - w["start_dt"]).total_seconds() / span
        surf = surf_for_progress(r2, s_lo, s_hi, prog)
        core = r2.gauss((c_lo + c_hi) / 2, 0.6) if carb else surf - 0.5
        ecd = ((e_lo + e_hi) / 2 + 0.04 * max(0.0, prog - 0.3)) if carb else None
        _insp(c, cfg, codes, w, "공정순회", t, surf, core, ecd, "OK", None, r2, s_hi=s_hi if prog >= 0.3 else None)
        n += 1
        t += timedelta(minutes=HOUR_PATROL_MIN)
    return n


def ship_due(c, cfg, schema, seed, codes, now):
    """출고 — 완료·OK LOT, 종료 4~36시간 뒤 시각이 지금 이전이 된 것만"""
    due = c.execute(text(
        "SELECT w.wo_no, w.rcv_no, w.lot_no, w.qty, w.weight_kg, w.end_dt, r.cust_cd FROM tb_work_order w "
        "JOIN tb_receipt r ON r.rcv_no = w.rcv_no LEFT JOIN tb_shipment s ON s.wo_no = w.wo_no "
        "WHERE w.work_status = '완료' AND w.judge = 'OK' AND s.ship_no IS NULL AND w.end_dt <= :n "
        "ORDER BY w.end_dt"), {"n": now}).mappings().all()
    n = 0
    for w in due:
        rng = key_rng(seed, schema, f"{w['wo_no']}-ship")
        sd = biz_hour(w["end_dt"] + timedelta(hours=rng.uniform(4, 36)), rng)
        if sd <= w["end_dt"]:
            sd = w["end_dt"] + timedelta(hours=3)
        if sd > now:
            continue
        who = rng.choice(LOGISTICS)
        _ins(c, "tb_shipment", dict(
            ship_no=codes.ship(sd), ship_dt=sd, equip_cd=cfg["fac"], rcv_no=w["rcv_no"], wo_no=w["wo_no"],
            cust_cd=w["cust_cd"], lot_no=w["lot_no"], qty=w["qty"], unit="EA", weight_kg=w["weight_kg"], ship_type="1",
            ship_user_nm=who[1], remark=rng.choice([None, None, None, "성적서 동봉", "고객 차량 상차"])))
        n += 1
    return n


def settle_running(c, cfg, schema, seed, codes, prods, now):
    """가장 최근에 시작한 LOT 하나만 진행 중으로 — 나머지 진행 LOT 는 '다음 LOT 시작' 시각(없거나 미래면 지금)으로 닫는다.
    → (닫은 수, 검사 수, 가장 최근 LOT 행 또는 None)"""
    starts = [r[0] for r in c.execute(text(
        "SELECT start_dt FROM tb_work_order WHERE start_dt IS NOT NULL ORDER BY start_dt"))]
    newest = c.execute(text("SELECT * FROM tb_work_order WHERE start_dt IS NOT NULL "
                            "ORDER BY start_dt DESC, wo_no DESC LIMIT 1")).mappings().first()
    opened = [dict(r) for r in c.execute(text(
        "SELECT * FROM tb_work_order WHERE work_status = '진행' ORDER BY start_dt, wo_no")).mappings()]
    closed = insp = 0
    for w in opened:
        if newest is not None and w["wo_no"] == newest["wo_no"]:
            continue
        i = bisect.bisect_right(starts, w["start_dt"])
        end = starts[i] if i < len(starts) and starts[i] <= now else now
        insp += close_lot(c, cfg, schema, seed, codes, prods, w, end, now)
        closed += 1
    return closed, insp, (dict(newest) if newest else None)


def hourly_lots(c, cfg, schema, seed, now):
    """매시간 한 번 — 칸 LOT(배치 3시간 / 메시·연속 4시간) 새로 시작한 것 + 이전 진행 LOT 닫기 + 공정순회 + 출고
    (2026-12-16 — 예전엔 매시간 4~6개, plan_hour)"""
    codes = Codes(c, cfg["prefix"])
    prods, ptrn_by_prod, _ = _masters(c)
    last_start = c.execute(text("SELECT MAX(start_dt) FROM tb_work_order")).scalar()
    starts = grid_starts(seed, schema, cfg["lot_min"], last_start, now - RUN_TAIL)
    for t in starts:
        _new_running_lot(c, cfg, schema, seed, codes, prods, ptrn_by_prod, t)
    closed, insp, newest = settle_running(c, cfg, schema, seed, codes, prods, now)
    if newest and newest["work_status"] == "진행":
        insp += patrol_running(c, cfg, schema, seed, codes, prods, newest, now)
    shipped = ship_due(c, cfg, schema, seed, codes, now)
    return dict(added=len(starts), closed=closed, insp=insp, shipped=shipped,
                running=newest["lot_no"] if newest else None)


# =====================================================================
# fix-future (2026-12-07) — 미래 시각 한 번 정리 (기본은 건수만, --apply 로 실제 적용)
# =====================================================================
BOT_CHECK = [  # 챗봇 표, 코드 컬럼, 시각 컬럼들, 원천 코드 SQL
    ("bot_prc_work", "work_code", ("work_strt", "work_end"),
     "SELECT wo_no FROM tb_work_order WHERE work_status IN ('진행', '완료')"),
    ("bot_prc_in", "in_code", ("in_date",), "SELECT rcv_no FROM tb_receipt"),
    ("bot_prc_out", "out_code", ("out_date",), "SELECT ship_no FROM tb_shipment"),
    ("bot_prc_spc", "spc_code", ("insp_dt",), "SELECT insp_no FROM tb_hardness_inspect"),
]


def fix_source(c, cfg, schema, seed, now):
    """원천 스키마 한 곳 — 미래/계획 LOT 삭제, 미래 시각 정리, 가장 최근 LOT 만 진행 중. → 건수 dict"""
    d = {}
    p = {"n": now}
    fut = ("SELECT wo_no FROM tb_work_order WHERE work_status = '계획' OR start_dt IS NULL OR start_dt > :n")
    fut_rcv = [r[0] for r in c.execute(text(
        "SELECT rcv_no FROM tb_work_order WHERE work_status = '계획' OR start_dt IS NULL OR start_dt > :n"), p)]
    d["insp_of_future_lot"] = c.execute(text(f"DELETE FROM tb_hardness_inspect WHERE wo_no IN ({fut})"), p).rowcount
    d["ship_of_future_lot"] = c.execute(text(f"DELETE FROM tb_shipment WHERE wo_no IN ({fut})"), p).rowcount
    d["future_lot"] = c.execute(text(
        "DELETE FROM tb_work_order WHERE work_status = '계획' OR start_dt IS NULL OR start_dt > :n"), p).rowcount
    d["rcv_of_future_lot"] = 0
    for i in range(0, len(fut_rcv), 500):
        part = fut_rcv[i:i + 500]
        d["rcv_of_future_lot"] += c.execute(text(
            f"DELETE FROM tb_receipt WHERE rcv_no IN ({', '.join(':r' + str(k) for k in range(len(part)))}) "
            "AND rcv_no NOT IN (SELECT rcv_no FROM tb_work_order)"), {f"r{k}": v for k, v in enumerate(part)}).rowcount
    d["future_insp"] = c.execute(text("DELETE FROM tb_hardness_inspect WHERE insp_dt > :n"), p).rowcount
    # 닫힌 LOT 의 종료 뒤에 남은 공정순회 (2026-12-07 fix-future 직후 daily 가 그보다 앞에 LOT 를 끼워 생긴 것)
    d["patrol_after_end"] = c.execute(text(
        "DELETE h FROM tb_hardness_inspect h JOIN tb_work_order w ON w.wo_no = h.wo_no "
        "WHERE h.insp_type = '공정순회' AND w.end_dt IS NOT NULL AND h.insp_dt > w.end_dt"), p).rowcount
    d["future_ship"] = c.execute(text("DELETE FROM tb_shipment WHERE ship_dt > :n"), p).rowcount
    d["rcv_moved_to_start"] = c.execute(text(
        "UPDATE tb_receipt r JOIN tb_work_order w ON w.rcv_no = r.rcv_no "
        "SET r.rcv_dt = LEAST(r.rcv_dt, w.start_dt), r.upd_dt = NOW() WHERE r.rcv_dt > :n"), p).rowcount
    d["future_rcv_deleted"] = c.execute(text(
        "DELETE FROM tb_receipt WHERE rcv_dt > :n AND rcv_no NOT IN (SELECT rcv_no FROM tb_work_order)"), p).rowcount
    d["wo_dt_fixed"] = c.execute(text(
        "UPDATE tb_work_order SET wo_dt = LEAST(wo_dt, start_dt) WHERE wo_dt > :n"), p).rowcount
    d["end_reopened"] = c.execute(text(
        "UPDATE tb_work_order SET end_dt = NULL, work_status = '진행', judge = NULL, upd_dt = NOW() "
        "WHERE end_dt > :n"), p).rowcount
    d["plan_end_fixed"] = c.execute(text(
        "UPDATE tb_work_order SET plan_end_dt = end_dt WHERE plan_end_dt > :n OR (end_dt IS NULL AND plan_end_dt IS NOT NULL)"),
        p).rowcount
    # 가장 최근 LOT 가 닫혀 있으면 다시 연다(최종·중간 검사와 출고는 지움 — 진행 중 LOT 에는 없어야 하므로)
    newest = c.execute(text("SELECT * FROM tb_work_order WHERE start_dt IS NOT NULL "
                            "ORDER BY start_dt DESC, wo_no DESC LIMIT 1")).mappings().first()
    d["newest_reopened"] = 0
    if newest is not None and newest["work_status"] != "진행":
        w = {"w": newest["wo_no"]}
        c.execute(text("DELETE FROM tb_hardness_inspect WHERE wo_no = :w AND insp_type <> '공정순회'"), w)
        c.execute(text("DELETE FROM tb_shipment WHERE wo_no = :w"), w)
        c.execute(text("UPDATE tb_work_order SET work_status = '진행', end_dt = NULL, plan_end_dt = NULL, judge = NULL, "
                       "remark = NULL, upd_dt = NOW() WHERE wo_no = :w"), w)
        d["newest_reopened"] = 1
    codes = Codes(c, cfg["prefix"])
    prods, _, _ = _masters(c)
    closed, insp, newest = settle_running(c, cfg, schema, seed, codes, prods, now)
    d["older_running_closed"] = closed
    d["insp_added"] = insp
    if newest:
        d["insp_added"] += patrol_running(c, cfg, schema, seed, codes, prods, newest, now)
    d["running_now"] = c.execute(text("SELECT COUNT(*) FROM tb_work_order WHERE work_status = '진행'")).scalar()
    d["newest_lot"] = newest["lot_no"] if newest else None
    return d


def fix_future(schemas, seed, apply=False):
    """미래 시각 정리 — 원천(101) 세 스키마와 챗봇 DB(ez_bot_mes) 의 BATCH-01/MESH-01/CONT-01 실적 행.
    기본은 한 트랜잭션 안에서 해 보고 되돌린다(건수만). --apply 면 커밋 + 입고·출고 동기화 뷰·매핑 전환."""
    now = datetime.now().replace(second=0, microsecond=0)
    log(f"fix-future {'적용' if apply else '건수만(되돌림)'} — 기준 시각 {now:%Y-%m-%d %H:%M}")
    for schema in schemas:
        cfg = SCHEMAS[schema]
        fac = cfg["fac"]
        eng = mes_engine(schema)
        conn = eng.connect()
        tx = conn.begin()
        try:
            d = fix_source(conn, cfg, schema, seed, now)
            src_codes = {t: {r[0] for r in conn.execute(text(sql))} for t, _, _, sql in BOT_CHECK}
            if apply:
                tx.commit()
            else:
                tx.rollback()
        except Exception:
            tx.rollback()
            raise
        finally:
            conn.close()
        log(f"{schema} 원천: " + ", ".join(f"{k} {v}" for k, v in d.items()))
        if apply:
            with eng.begin() as c:
                ensure_sync_views(c)
        # 챗봇 DB — 원천에 없거나 미래 시각인 행
        bot = dbq.engine.connect()
        btx = bot.begin()
        try:
            out = []
            for table, code_col, time_cols, _ in BOT_CHECK:
                rows = bot.execute(text(f"SELECT {code_col}, {', '.join(time_cols)} FROM ez_bot_mes.{table} "
                                        f"WHERE fac_code = :f"), {"f": fac}).fetchall()
                gone = [r[0] for r in rows if r[0] not in src_codes[table]
                        or any(v is not None and v > now for v in r[1:])]
                for i in range(0, len(gone), 500):
                    part = gone[i:i + 500]
                    bot.execute(text(f"DELETE FROM ez_bot_mes.{table} WHERE fac_code = :f AND {code_col} IN "
                                     f"({', '.join(':c' + str(k) for k in range(len(part)))})"),
                                {"f": fac, **{f"c{k}": v for k, v in enumerate(part)}})
                out.append(f"{table} {len(gone)}/{len(rows)}")
            n_map = switch_sync_views(bot, schema)
            if apply:
                btx.commit()
            else:
                btx.rollback()
        except Exception:
            btx.rollback()
            raise
        finally:
            bot.close()
        log(f"{fac} 챗봇 삭제(지울 행/전체): " + ", ".join(out) + f" | 입고·출고 매핑 → 뷰 {n_map}행")
    if not apply:
        log("건수만 본 것 — 실제로 바꾸려면 --apply")


# =====================================================================
# relot (2026-12-16) — since 이후 LOT 를 칸 LOT(배치 3시간 / 메시·연속 4시간)로 다시 만든다
#   원천: since 이후 시작한 작업지시와 그 입고·경도·출고를 지우고 칸 LOT 로 다시 만든 뒤, 온도·알람 기록의
#   LOT 번호를 새 LOT 로 맞춘다(값은 그대로). 챗봇 DB: 원천에 없는 실적 행을 지우고 동기화(--apply 일 때).
# =====================================================================
def relot_source(c, cfg, schema, seed, since, now):
    d = {}
    p = {"s": since}
    old = "SELECT wo_no FROM tb_work_order WHERE start_dt >= :s OR (start_dt IS NULL AND plan_start_dt >= :s)"
    rcv = [r[0] for r in c.execute(text(old.replace("SELECT wo_no", "SELECT rcv_no")), p)]
    d["insp"] = c.execute(text(f"DELETE FROM tb_hardness_inspect WHERE wo_no IN ({old})"), p).rowcount
    d["ship"] = c.execute(text(f"DELETE FROM tb_shipment WHERE wo_no IN ({old})"), p).rowcount
    d["wo"] = c.execute(text("DELETE FROM tb_work_order WHERE start_dt >= :s OR (start_dt IS NULL AND plan_start_dt >= :s)"),
                        p).rowcount
    d["rcv"] = 0
    for i in range(0, len(rcv), 500):
        part = rcv[i:i + 500]
        d["rcv"] += c.execute(text(f"DELETE FROM tb_receipt WHERE rcv_no IN ({', '.join(':r' + str(k) for k in range(len(part)))}) "
                                   "AND rcv_no NOT IN (SELECT rcv_no FROM tb_work_order)"),
                              {f"r{k}": v for k, v in enumerate(part)}).rowcount
    # since 직전 LOT — 종료가 since 뒤로 넘어가면 그 종료 뒤에서 새 칸 LOT 를 시작
    prev = c.execute(text("SELECT * FROM tb_work_order WHERE start_dt < :s ORDER BY start_dt DESC LIMIT 1"), p).mappings().first()
    after = since - timedelta(minutes=1)
    if prev is not None:
        after = max(after, prev["end_dt"] or prev["start_dt"])
    codes = Codes(c, cfg["prefix"])
    prods, ptrn_by_prod, _ = _masters(c)
    starts = grid_starts(seed, schema, cfg["lot_min"], after, now - RUN_TAIL)
    for t in starts:
        _new_running_lot(c, cfg, schema, seed, codes, prods, ptrn_by_prod, t)
    closed, insp, newest = settle_running(c, cfg, schema, seed, codes, prods, now)
    if newest and newest["work_status"] == "진행":
        insp += patrol_running(c, cfg, schema, seed, codes, prods, newest, now)
    d.update(new_lots=len(starts), closed=closed, new_insp=insp, shipped=ship_due(c, cfg, schema, seed, codes, now))
    # 온도·알람 기록의 LOT 번호 — 그 시각 진행 LOT 로
    wos = [dict(r) for r in c.execute(text("SELECT wo_no, lot_no, start_dt, end_dt FROM tb_work_order "
                                           "WHERE start_dt >= :s ORDER BY start_dt"), p).mappings()]
    d["temp_relinked"] = d["alarm_relinked"] = 0
    for w in wos:
        q = {"w": w["wo_no"], "l": w["lot_no"], "a": w["start_dt"], "b": w["end_dt"] or now + timedelta(days=1)}
        d["temp_relinked"] += c.execute(text("UPDATE tb_temp_log SET wo_no = :w, lot_no = :l "
                                             "WHERE record_time >= :a AND record_time < :b"), q).rowcount
        d["alarm_relinked"] += c.execute(text("UPDATE tb_alarm_log SET wo_no = :w, lot_no = :l "
                                              "WHERE occur_dt >= :a AND occur_dt < :b"), q).rowcount
    d["first"] = f"{starts[0]:%m-%d %H:%M}" if starts else None
    d["running"] = newest["lot_no"] if newest else None
    return d


def relot(schemas, seed, since, apply=False):
    now = datetime.now().replace(second=0, microsecond=0)
    log(f"relot {'적용' if apply else '미리 보기(되돌림)'} — {since:%Y-%m-%d %H:%M} ~ {now:%Y-%m-%d %H:%M}")
    for schema in schemas:
        cfg = SCHEMAS[schema]
        eng = mes_engine(schema)
        conn = eng.connect()
        tx = conn.begin()
        try:
            d = relot_source(conn, cfg, schema, seed, since, now)
            src_codes = {t: {r[0] for r in conn.execute(text(sql))} for t, _, _, sql in BOT_CHECK}
            tx.commit() if apply else tx.rollback()
        except Exception:
            tx.rollback()
            raise
        finally:
            conn.close()
        log(f"{schema} ({cfg['lot_min']}분 LOT): " + ", ".join(f"{k} {v}" for k, v in d.items()))
        if not apply:
            continue
        with dbq.engine.begin() as bot:
            out = []
            for table, code_col, _, _ in BOT_CHECK:
                rows = [r[0] for r in bot.execute(text(f"SELECT {code_col} FROM ez_bot_mes.{table} WHERE fac_code = :f"),
                                                  {"f": cfg["fac"]})]
                gone = [x for x in rows if x not in src_codes[table]]
                for i in range(0, len(gone), 500):
                    part = gone[i:i + 500]
                    bot.execute(text(f"DELETE FROM ez_bot_mes.{table} WHERE fac_code = :f AND {code_col} IN "
                                     f"({', '.join(':c' + str(k) for k in range(len(part)))})"),
                                {"f": cfg["fac"], **{f"c{k}": v for k, v in enumerate(part)}})
                out.append(f"{table} -{len(gone)}")
        log(f"  {cfg['fac']} 챗봇 옛 LOT 행 삭제: " + ", ".join(out))
    if apply:
        sync(schemas, tables=("bot_prc_in", "bot_prc_work", "bot_prc_out", "bot_prc_spc"))


def daily(schemas, seed, keep_days):
    """매시간 실행 — LOT(매시간 4~6개, 미래 없음) · 온도(지금 직전 분까지) · 보관 기간 정리. 알람은 만들지 않는다."""
    now = datetime.now().replace(second=0, microsecond=0)
    try:
        points = fetch_temp_points()
    except Exception as e:  # noqa: BLE001  — 수집기 표를 못 읽으면 tb_collect_tag 그대로 이어 붙인다
        log(f"수집기 온도 주소 표 읽기 실패 — 지금 수집 항목 그대로 사용 ({str(e)[:120]})")
        points = None
    for schema in schemas:
        cfg = SCHEMAS[schema]
        with mes_engine(schema).begin() as c:
            st = hourly_lots(c, cfg, schema, seed, now)
        with mes_engine(schema).begin() as c:
            n_temp = append_temp(c, cfg, now, points)
        with mes_engine(schema).begin() as c:
            dl = retention(c, now, keep_days)
            run = c.execute(text("SELECT COUNT(*) FROM tb_work_order WHERE work_status = '진행'")).scalar()
            fut = c.execute(text(
                "SELECT (SELECT COUNT(*) FROM tb_work_order WHERE start_dt > :n OR end_dt > :n OR work_status = '계획') "
                "+ (SELECT COUNT(*) FROM tb_hardness_inspect WHERE insp_dt > :n) "
                "+ (SELECT COUNT(*) FROM tb_shipment WHERE ship_dt > :n) "
                "+ (SELECT COUNT(*) FROM tb_receipt WHERE rcv_dt > :n)"), {"n": now}).scalar()
        log(f"{schema}: LOT +{st['added']}, 닫음 {st['closed']}, 검사 +{st['insp']}, 출고 +{st['shipped']}, "
            f"온도 +{n_temp}분 | 진행 {run} ({st['running']}){' ⚠️ 미래 시각 ' + str(fut) + '건 — fix-future' if fut else ''}"
            f" | 삭제 " + ", ".join(f"{k} {v}" for k, v in dl.items()))


def backfill(schemas, seed, keep_days):
    """한 번만 — 오늘-keep_days(+1일)부터 가장 오래된 기존 LOT 직전까지 입고·작업·검사·출고를 채운다.
    온도·알람은 수집기에 그 기간 기록이 없으므로 만들지 않는다. 다시 돌려도 날마다 모자란 만큼만 만든다."""
    now = datetime.now().replace(second=0, microsecond=0)
    first = (now - timedelta(days=keep_days)).date() + timedelta(days=1)
    for schema in schemas:
        cfg = SCHEMAS[schema]
        with mes_engine(schema).begin() as c:
            oldest = c.execute(text("SELECT MIN(plan_start_dt) FROM tb_work_order")).scalar() or now
            limit_end = oldest - timedelta(minutes=30)
            days = [first + timedelta(days=i) for i in range((oldest.date() - first).days + 1)]
            if not days:
                log(f"{schema}: 채울 날 없음 (가장 오래된 LOT {oldest})")
                continue
            codes = Codes(c, cfg["prefix"])
            t0 = datetime.combine(first, dtime.min)
            # 이미 채운 날이 있으면 그 끝 다음부터
            t_cursor = c.execute(text("SELECT MAX(plan_end_dt) FROM tb_work_order WHERE plan_end_dt < :o"),
                                 {"o": oldest}).scalar() or t0
            added = add_lots(c, cfg, schema, seed, codes, days, max(t_cursor, t0), now, limit_end)
            st = advance(c, cfg, schema, seed, codes, now)
        log(f"{schema}: {first} ~ {oldest:%Y-%m-%d %H:%M} 사이 LOT +{added}, 종료 {st['closed']}, 검사 +{st['insp']}, "
            f"출고 +{st['shipped']}")


# =====================================================================
# mesh-zones — 메시벨트로 소입 1~5존 · 소려 1~5존 (2026-12-03, 다시 실행해도 됨)
# =====================================================================
MESH_SCHEMA = "ez_bot_mesh"
NEW_PTRN_COLS = [("quench_z3_temp", "소입3존 온도 (℃)", "quench_temp"), ("quench_z4_temp", "소입4존 온도 (℃)", "quench_z3_temp"),
                 ("quench_z5_temp", "소입5존 온도 (℃)", "quench_z4_temp"), ("temper_z2_temp", "소려2존 온도 (℃)", "temper_temp"),
                 ("temper_z3_temp", "소려3존 온도 (℃)", "temper_z2_temp"), ("temper_z4_temp", "소려4존 온도 (℃)", "temper_z3_temp"),
                 ("temper_z5_temp", "소려5존 온도 (℃)", "temper_z4_temp")]


def tol_rows(schema, patterns):
    """기준정보알람 편차 첫 값 — 패턴 컬럼이 있는 현재값 칸마다 (ptrn_val_NNN ↔ temp_val_NNN).
    단위별 규칙 cfg['tol_seed']: abs = 그대로 ±값, pct = 그 패턴 값의 % 를 절대값으로."""
    cfg = SCHEMAS[schema]
    rule = cfg.get("tol_seed") or {}
    pidx = {col: i for i, (col, _, _) in enumerate(cfg["ptrn_cols"], 1)}
    out = []
    for ti, (col, nm, role, code, unit, pcol) in enumerate(cfg["temp_tags"], 1):
        if role != "PV" or pcol not in pidx or unit not in rule:
            continue
        kind, v = rule[unit]
        for pt in patterns:
            base = pt.get(pcol)
            if base is None:
                continue
            tol = v if kind == "abs" else round(float(base) * v / 100.0, 2)
            out.append(dict(fac_code=cfg["fac"], ptrn_code=pt["ptrn_cd"], col_name=f"ptrn_val_{pidx[pcol]:03d}",
                            temp_col=f"temp_val_{ti:03d}", tol_lower=tol, tol_upper=tol))
    return out


def seed_tol(schema, patterns, overwrite=False):
    """bot_mst_pattern_tol — 없는 행만 넣는다(관리 화면에서 고친 편차는 그대로). overwrite=True 면 덮어씀.
    비교할 현재값 칸(temp_col)이 비어 있으면 채운다."""
    rows = tol_rows(schema, patterns)
    upd = ("temp_col = VALUES(temp_col), tol_lower = VALUES(tol_lower), tol_upper = VALUES(tol_upper), use_yn = 'Y'"
           if overwrite else "temp_col = COALESCE(temp_col, VALUES(temp_col))")
    with dbq.engine.begin() as c:
        for r in rows:
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_mst_pattern_tol (fac_code, ptrn_code, col_name, temp_col, tol_lower, tol_upper, "
                " use_yn, updated_by) VALUES (:fac_code, :ptrn_code, :col_name, :temp_col, :tol_lower, :tol_upper, 'Y', :w) "
                f"ON DUPLICATE KEY UPDATE {upd}, updated_by = VALUES(updated_by)"), {**r, "w": WHO})
    return len(rows)


def mesh_zones(seed, keep_days, overwrite_tol=False):
    schema = MESH_SCHEMA
    cfg = SCHEMAS[schema]
    fac = cfg["fac"]
    now = datetime.now().replace(second=0, microsecond=0)
    eng = mes_engine(schema)
    # 1) ez_bot_mesh 표 — 컬럼 추가(있으면 건너뜀) + 패턴 존 온도
    patterns = make_patterns(cfg, random.Random(seed))
    with eng.begin() as c:
        assert c.execute(text("SELECT DATABASE()")).scalar() == schema
        for col, cm, after in NEW_PTRN_COLS:
            c.execute(text(f"ALTER TABLE tb_pattern ADD COLUMN IF NOT EXISTS {col} DECIMAL(6,1) NULL "
                           f"COMMENT '{cm}' AFTER {after}"))
        prev = "tag_val_12"
        for i in range(13, 25):
            c.execute(text(f"ALTER TABLE tb_temp_log ADD COLUMN IF NOT EXISTS tag_val_{i:02d} DECIMAL(10,4) NULL "
                           f"COMMENT '수집값 {i:02d}' AFTER {prev}"))
            prev = f"tag_val_{i:02d}"
        zone_cols = ["heat_temp", "quench_temp", "quench_z3_temp", "quench_z4_temp", "quench_z5_temp",
                     "temper_temp", "temper_z2_temp", "temper_z3_temp", "temper_z4_temp", "temper_z5_temp"]
        for pt in patterns:
            c.execute(text(f"UPDATE tb_pattern SET {', '.join(f'{z} = :{z}' for z in zone_cols)}, upd_dt = NOW() "
                           f"WHERE ptrn_cd = :ptrn_cd"), {**{z: pt[z] for z in zone_cols}, "ptrn_cd": pt["ptrn_cd"]})
        # 2026-12-07: register 가 하한·상한 칸도 매핑하므로 컬럼·값을 먼저 맞춘다 (pattern-limits 와 같음, 빈 칸만)
        alter_limits(c, cfg)
        fill_limit_values(c, cfg)
    log(f"{schema}: tb_pattern 존 컬럼·값 {len(patterns)}개 패턴, tb_temp_log tag_val_13~24 준비")

    # 2) 수집 항목 + 온도 기록 다시 만들기 — 수집기 온도 주소 표 기준, 값 그대로 (2026-12-03)
    r = rebuild_temp(schema, TEMP_LOOKBACK.days)
    log(f"{schema}: {r['summary']}")

    # 3) 챗봇 DB — 매핑·코멘트(register), 편차 첫 값, MESH-01 온도 이력·커서 비우기
    register([schema])
    n_tol = seed_tol(schema, patterns, overwrite_tol)
    n_tmp = clear_chatbot_temp(schema)
    log(f"{fac}: 편차 {n_tol}행({'덮어씀' if overwrite_tol else '없는 것만'}), bot_prc_temp {n_tmp}행 지움·커서 초기화 "
        f"→ 다음 sync 에서 다시 받음 (온도 max_count 10000 — 행이 더 많으면 sync 를 한 번 더)")


# =====================================================================
# pattern-limits — tb_pattern 절대 하한·상한 컬럼 + 샘플 값 + 챗봇 매핑·코멘트 (2026-12-07, 다시 실행해도 됨)
#   1) 세 스키마 tb_pattern 에 LIMIT_COLS 의 _lo/_hi (ADD COLUMN IF NOT EXISTS, 공통 DDL 과 같은 모양)
#   2) 판정 항목만 값: 설정값 ±10℃ / CP ±0.05 / 속도 ±5% — 비어 있는 칸만 (--overwrite-limits 면 다시 계산)
#   3) 챗봇 bot_adm_mapping(tb_pattern → bot_mst_pattern ptrn_val_NNN) · bot_mst_pattern_comment ("X 온도 하한" 등)
#   그 다음 sync(패턴 동기화) → pattern-range --apply (기준 범위 항목 짝 저장)
# =====================================================================
def limit_comment(cfg, pcol, desc, side_kw):
    unit = LIMIT_UNIT.get(pcol, "℃")
    own = {p: (item, u) for p, item, u in limit_items(cfg)}
    if pcol in own:
        item, u = own[pcol]
        return f"{limit_label(item, u, side_kw)} ({u})"
    return f"{desc} {side_kw} ({unit})"


def alter_limits(c, cfg):
    prev = LIMIT_AFTER
    for pcol, desc, typ in LIMIT_COLS:
        for side, kw in (("lo", "하한"), ("hi", "상한")):
            col = f"{pcol}_{side}"
            cm = limit_comment(cfg, pcol, desc, kw).replace("'", "")
            c.execute(text(f"ALTER TABLE tb_pattern ADD COLUMN IF NOT EXISTS {col} {typ} NULL COMMENT '{cm}' AFTER {prev}"))
            prev = col


def fill_limit_values(c, cfg, overwrite=False):
    items = limit_items(cfg)
    if not items:
        return 0
    rows = c.execute(text(f"SELECT ptrn_cd, {', '.join(p for p, _, _ in items)} FROM tb_pattern")).mappings().all()
    n = 0
    for r in rows:
        sets, prm = [], {"cd": r["ptrn_cd"]}
        for pcol, _, unit in items:
            lo, hi = limit_values(r[pcol], unit, pcol)
            if lo is None:
                continue
            prm[f"{pcol}_lo"], prm[f"{pcol}_hi"] = lo, hi
            for s in ("lo", "hi"):
                k = f"{pcol}_{s}"
                sets.append(f"{k} = :{k}" if overwrite else f"{k} = COALESCE({k}, :{k})")
        if sets:
            n += c.execute(text(f"UPDATE tb_pattern SET {', '.join(sets)}, upd_dt = NOW() WHERE ptrn_cd = :cd"), prm).rowcount
    return n


def register_limits(schema):
    """하한·상한 칸만 챗봇 매핑·코멘트에 넣는다 (register 의 나머지는 건드리지 않음).
    칸 번호 = ptrn_cols 다음부터(ptrn_map). 그 칸에 다른 이름의 코멘트가 있으면 멈춘다."""
    cfg = SCHEMAS[schema]
    fac = cfg["fac"]
    n0 = len(cfg["ptrn_cols"])
    plan = [(f"ptrn_val_{i:03d}", col, nm, unit) for i, (col, nm, unit) in enumerate(ptrn_map(cfg), 1) if i > n0]
    with dbq.engine.begin() as c:
        used = {r[0]: r[1] for r in c.execute(text(
            "SELECT col_name, col_comment FROM ez_bot_mes.bot_mst_pattern_comment WHERE fac_code = :f"), {"f": fac})}
        clash = [f"{t}={used[t]}" for t, _, nm, _ in plan if t in used and (used[t] or "") != nm]
        if clash:
            raise SystemExit(f"{fac}: 하한·상한에 쓸 칸이 이미 다른 이름으로 쓰이고 있습니다 — {', '.join(clash)}")
        for tgt_col, src_col, nm, unit in plan:
            c.execute(text("DELETE FROM ez_bot_mes.bot_adm_mapping WHERE src_db = :s AND tgt_table = 'bot_mst_pattern' "
                           "AND fac_code <=> :f AND (src_column = :sc OR tgt_column = :tc)"),
                      {"s": schema, "f": fac, "sc": src_col, "tc": tgt_col})
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_adm_mapping (map_group_nm, fac_code, src_db, src_table, src_column, "
                " tgt_table, tgt_column, use_yn, created_at, created_by, updated_by) "
                "VALUES ('bot_mst_pattern 매핑', :f, :s, :st, :sc, 'bot_mst_pattern', :tc, 'Y', NOW(), :w, :w)"),
                {"f": fac, "s": schema, "st": mt.name(schema, "tb_pattern"), "sc": src_col, "tc": tgt_col, "w": WHO})
            c.execute(text("DELETE FROM ez_bot_mes.bot_mst_pattern_comment WHERE fac_code = :f AND col_name = :c"),
                      {"f": fac, "c": tgt_col})
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_mst_pattern_comment (fac_code, col_name, col_comment, col_unit, "
                " scale_factor, sort_order, use_yn, created_at, created_by) "
                "VALUES (:f, :c, :cm, :u, 1.0, :o, 'Y', NOW(), :w)"),
                {"f": fac, "c": tgt_col, "cm": nm, "u": unit, "o": int(tgt_col[-3:]), "w": WHO})
    return plan


def planned_limit_comments(schemas):
    """미리 보기용 — 설비별 하한·상한 코멘트 계획 (DB 에 아직 없어도)"""
    out = {}
    for s in schemas:
        cfg = SCHEMAS[s]
        n0 = len(cfg["ptrn_cols"])
        out[cfg["fac"]] = [{"col_name": f"ptrn_val_{i:03d}", "col_comment": nm, "col_unit": unit, "use_yn": "Y"}
                           for i, (_, nm, unit) in enumerate(ptrn_map(cfg), 1) if i > n0]
    return out


def pattern_limits(schemas, overwrite=False):
    for schema in schemas:
        cfg = SCHEMAS[schema]
        with mes_engine(schema).begin() as c:
            assert c.execute(text("SELECT DATABASE()")).scalar() == schema
            alter_limits(c, cfg)
            n = fill_limit_values(c, cfg, overwrite)
        plan = register_limits(schema)
        log(f"{schema}: tb_pattern 하한·상한 컬럼 {len(LIMIT_COLS) * 2}개 확인, 값 {n}개 패턴"
            f"({'다시 계산' if overwrite else '빈 칸만'}), 챗봇 칸 {plan[0][0] if plan else '-'}~{plan[-1][0] if plan else '-'} "
            f"({len(plan)}칸) 매핑·코멘트")
        for tgt_col, src_col, nm, unit in plan:
            log(f"    {src_col:<18} → {tgt_col}  {nm} ({unit})")
    args = "" if len(schemas) == len(SCHEMAS) else f" --schema {schemas[0]}"
    log("다음 순서로 실행하세요 (ez_bot 폴더):")
    log(f"  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py sync{args}            # 패턴(bot_mst_pattern) 동기화")
    log(f"  ..\\venv\\Scripts\\python -X utf8 tools\\sample_mes\\build_sample_mes.py pattern-range --apply{args}  # 기준 범위 항목 짝 저장")


def pattern_range(schemas, apply=False):
    from app.core import pattern_range as pr
    facs = [SCHEMAS[s]["fac"] for s in schemas]
    # 미리 보기에서는 아직 등록 전인 하한·상한 코멘트도 계획대로 넣어 본다(이미 있으면 DB 값과 같다)
    extra = None if apply else planned_limit_comments(schemas)
    return pr.seed(facs, apply=apply, extra_by_fac=extra, who=WHO)


# =====================================================================
# temp-from-points — 수집기 온도 주소 표(temp_point)로 온도 수집 항목·기록 다시 만들기 (2026-12-03)
#   현재값 = pv 주소의 수집기 값 그대로 / 설정값 = sv 주소 값, 없으면 진행 LOT 패턴 값.
#   예전 환산식(scale/offset·패턴+흔들림)으로 만든 tb_temp_log 는 지우고, 수집기에 그 주소 기록이 있는 기간만 다시 채운다.
#   방금 등록한 주소는 기록이 없어서 비어 있다가 daily 가 이어 붙인다.
# =====================================================================
def rebuild_temp(schema, days, points=None):
    cfg = SCHEMAS[schema]
    now = datetime.now().replace(second=0, microsecond=0)
    points = points or fetch_temp_points()
    tags = resolve_temp_tags(cfg, points[0], points[1])
    series = asyncio.run(fetch_temp_series(tags, now - timedelta(days=days), now))
    series = {k: v for k, v in series.items() if k < now}
    tag_rows = temp_tag_rows(cfg, tags)
    eng = mes_engine(schema)
    with eng.begin() as c:
        assert c.execute(text("SELECT DATABASE()")).scalar() == schema
        temp_col_comments(c, cfg, tags)                  # ALTER 는 따로(암묵 커밋)
    with eng.begin() as c:
        n_tag_del = c.execute(text("DELETE FROM tb_collect_tag WHERE kind = 'TEMP'")).rowcount
        insert_rows(c, "tb_collect_tag", tag_rows)
        n_del = _delete_loop(c, "DELETE FROM tb_temp_log WHERE 1 = 1", {})
        _, _, ptrns = _masters(c)
        rows = temp_rows(cfg, tags, series, _lot_at_db(c, now), ptrns)
        insert_rows(c, "tb_temp_log", rows, batch=2000)
    filled = {t["col"]: sum(1 for r_ in rows if r_.get(t["col"]) is not None) for t in tags if t["addr"]}
    span = f"{rows[0]['record_time']:%m-%d %H:%M} ~ {rows[-1]['record_time']:%m-%d %H:%M}" if rows else "-"
    summary = (f"수집 항목 TEMP {n_tag_del}행 지우고 {len(tag_rows)}행, 온도 기록 {n_del}행 지우고 {len(rows)}분 다시 기록 "
               f"({span}) | {describe_tags(tags)}\n    칸별 값 있는 분: "
               + ", ".join(f"{t['nm']} {t['addr']}={filled.get(t['col'], 0)}" for t in tags if t["addr"]))
    return dict(tags=len(tag_rows), tag_deleted=n_tag_del, deleted=n_del, inserted=len(rows), summary=summary)


def clear_chatbot_temp(schema):
    """챗봇 DB 의 그 설비 온도 이력(bot_prc_temp)과 동기화 커서를 비운다 → 다음 sync 가 처음부터 다시 받는다"""
    fac = SCHEMAS[schema]["fac"]
    with dbq.engine.begin() as c:
        n = _delete_loop(c, "DELETE FROM ez_bot_mes.bot_prc_temp WHERE fac_code = :f", {"f": fac})
        c.execute(text("UPDATE ez_bot_mes.bot_adm_sync_config SET last_code = NULL, last_sync_at = NULL "
                       "WHERE tgt_table = 'bot_prc_temp' AND src_db = :s AND fac_code = :f"), {"s": schema, "f": fac})
    return n


def temp_from_points(schemas, days):
    points = fetch_temp_points()
    for schema in schemas:
        fac = SCHEMAS[schema]["fac"]
        r = rebuild_temp(schema, days, points)
        n_tmp = clear_chatbot_temp(schema)
        log(f"{schema} ({fac}): {r['summary']}")
        log(f"  챗봇 bot_prc_temp {n_tmp}행 지움·온도 동기화 커서 초기화 → 다음 sync 에서 다시 받음")


# =====================================================================
# add-params (2026-12-07) — 수집기 설비 파라미터가 30개로 늘어 생긴 항목을 온도 추이에 추가
#   (메시벨트로 소입유조·중간세정 / 배치로 가열실·발생기·RC-FAN / 공통연속로 인버터 2·교반기)
#   기존 칸과 기록은 그대로 두고: 칸 추가 → 수집 항목 갱신 → 새 칸만 수집기 과거값으로 채움 → 매핑·코멘트 등록
#   → 챗봇 bot_prc_temp 의 같은 분 행에 새 칸 값 채움. 다시 실행해도 됨(빈 칸만이 아니라 같은 값으로 덮어씀).
# =====================================================================
def add_params(schemas, days):
    points = fetch_temp_points()
    now = datetime.now().replace(second=0, microsecond=0)
    for schema in schemas:
        cfg = SCHEMAS[schema]
        fac = cfg["fac"]
        tags = resolve_temp_tags(cfg, points[0], points[1])
        eng = mes_engine(schema)
        with eng.begin() as c:
            assert c.execute(text("SELECT DATABASE()")).scalar() == schema
            have = {r[0] for r in c.execute(text("SHOW COLUMNS FROM tb_temp_log"))}
            new_cols = [t[0] for t in cfg["temp_tags"] if t[0] not in have]
            prev = None
            for col, nm, *_ in cfg["temp_tags"]:
                if col not in have:
                    c.execute(text(f"ALTER TABLE tb_temp_log ADD COLUMN IF NOT EXISTS {col} DECIMAL(10,4) NULL "
                                   f"COMMENT :cm{f' AFTER {prev}' if prev else ''}"), {"cm": nm})
                prev = col
            temp_col_comments(c, cfg, tags)
        with eng.begin() as c:
            rows_t = temp_tag_rows(cfg, tags)
            c.execute(text("DELETE FROM tb_collect_tag WHERE kind = 'TEMP'"))
            insert_rows(c, "tb_collect_tag", rows_t)
            first = c.execute(text("SELECT MIN(record_time) FROM tb_temp_log")).scalar()
        # 새 항목(패턴 컬럼 없는 칸) — 수집기 과거값으로 채운다
        fill = [t for t in tags if t["addr"] and t["pcol"] is None]
        start = max(first or now, now - timedelta(days=days))
        series = asyncio.run(fetch_temp_series(fill, start, now)) if fill else {}
        series = {k: v for k, v in series.items() if k < now}
        cols = [t["col"] for t in fill]
        n_src = 0
        if series and cols:
            with eng.begin() as c:
                upd = text(f"UPDATE tb_temp_log SET {', '.join(f'{x} = :{x}' for x in cols)} WHERE record_time = :k")
                batch = [{"k": k, **{x: (None if v.get(x) is None else round(v[x], 4)) for x in cols}}
                         for k, v in sorted(series.items())]
                for i in range(0, len(batch), 2000):
                    n_src += c.execute(upd, batch[i:i + 2000]).rowcount
        register([schema])
        # 챗봇 DB — 칸 번호 = temp_tags 순서 (tag_val_NN ↔ temp_val_0NN)
        idx = {t[0]: i for i, t in enumerate(cfg["temp_tags"], 1)}
        n_bot = 0
        if series and cols:
            with dbq.engine.begin() as c:
                upd = text("UPDATE ez_bot_mes.bot_prc_temp SET "
                           + ", ".join(f"temp_val_{idx[x]:03d} = :{x}" for x in cols)
                           + " WHERE fac_code = :f AND measured_dt = :k")
                batch = [{"f": fac, "k": k, **{x: (None if v.get(x) is None else round(v[x], 4)) for x in cols}}
                         for k, v in sorted(series.items())]
                for i in range(0, len(batch), 2000):
                    n_bot += c.execute(upd, batch[i:i + 2000]).rowcount
        filled = {t["nm"]: sum(1 for v in series.values() if v.get(t["col"]) is not None) for t in fill}
        log(f"{schema} ({fac}): 칸 추가 {new_cols or '없음'} | 수집 항목 TEMP {len(rows_t)}행 | "
            f"새 항목 {len(fill)}칸 과거값 {len(series)}분 → 원천 {n_src}행, 챗봇 {n_bot}행 채움\n    "
            + ", ".join(f"{k}={v}" for k, v in filled.items()))


# =====================================================================
# mesh-reorder — 메시벨트로 칸 순서 다시 (2026-12-08 사용자 요청 "칸 위치까지 다시 만들기")
#   소입1~5존 → 소려1~5존 → CP → 소입속도(예전 벨트속도)·소려속도(새)·교반기(새) → 소입유조·중간세정
#   0) 백업 표 (*_bak_20261208)  1) 수집기 파라미터 TSPD·AGIT 추가, BELT 이름 '소입속도'
#   2) tb_temp_log 컬럼 이름 바꿈(값이 따라감) + 물리 순서  3) tb_pattern 새 칸·고정 기준·물리 순서
#   4) add_params(칸 추가·코멘트·수집 항목·register)  5) bot_prc_temp MESH-01 값 옮김(백업 표에서)
#   6) 기준 범위 항목·편차 다시  7) 패턴 동기화. 되돌리기: 백업 표에서 복원.
# =====================================================================
MESH_OLD2NEW = {1: 1, 2: 2, 3: 3, 4: 4, 5: 21, 6: 22, 7: 23, 8: 24, 9: 11, 10: 12, 11: 5, 12: 6, 13: 7, 14: 8,
                15: 9, 16: 10, 17: 13, 18: 14, 19: 15, 20: 16, 21: 17, 22: 18, 23: 19, 24: 20,
                25: 29, 26: 30, 27: 31, 28: 32}
MESH_NEW_POINTS = [   # 비어 있는 시뮬레이터 주소(코멘트·수집 없음 확인) — 실제 PLC 주소가 정해지면 설비 파라미터에서 바꾼다
    dict(code="TSPD", name="소려속도", pvAddress="D2315", svAddress="D2322", sortOrder=13),
    dict(code="AGIT", name="교반기", pvAddress="D2316", svAddress="D2323", sortOrder=14),
]
BAK = "bak_20261208"


def mesh_reorder(apply=False):
    from app.core import temp_points as tp
    schema = MESH_SCHEMA
    cfg = SCHEMAS[schema]
    fac = cfg["fac"]
    eng = mes_engine(schema)
    with eng.connect() as c:
        have = [r[0] for r in c.execute(text("SHOW COLUMNS FROM tb_temp_log"))]
    done = "tag_val_32" in have
    log(f"{schema}: tb_temp_log 칸 {sum(1 for h in have if h.startswith('tag_val_'))}개, 이미 옮김={done}")
    if not apply:
        for o, n in sorted(MESH_OLD2NEW.items(), key=lambda x: x[1]):
            log(f"    tag_val_{o:02d} → tag_val_{n:02d}  {cfg['temp_tags'][n - 1][1]}")
        log("  미리 보기만 했습니다 — --apply 로 실행")
        return
    if done:
        raise SystemExit("이미 옮겨졌습니다(tag_val_32 있음). 다시 하려면 백업에서 먼저 되돌리세요.")

    # 0) 백업
    with eng.begin() as c:
        for t in ("tb_temp_log", "tb_pattern", "tb_collect_tag"):
            c.execute(text(f"CREATE TABLE IF NOT EXISTS {t}_{BAK} AS SELECT * FROM {t}"))
    with dbq.engine.begin() as c:
        for t, w in (("bot_prc_temp", "fac_code = 'MESH-01'"), ("bot_mst_pattern", "fac_code = 'MESH-01'"),
                     ("bot_mst_pattern_range", "fac_code = 'MESH-01'"), ("bot_mst_pattern_tol", "fac_code = 'MESH-01'"),
                     ("bot_prc_temp_comment", "fac_code = 'MESH-01'"), ("bot_mst_pattern_comment", "fac_code = 'MESH-01'"),
                     ("bot_adm_mapping", "src_db = 'ez_bot_mesh'")):
            c.execute(text(f"CREATE TABLE IF NOT EXISTS ez_bot_mes.{t}_mesh_{BAK} AS SELECT * FROM ez_bot_mes.{t} WHERE {w}"))
    log("  0) 백업 표 만듦 (*_" + BAK + ")")

    # 1) 수집기 파라미터
    async def points():
        cur = (await tp.list_points(fac, values=False)).get("points") or []
        by = {str(p.get("code")).upper(): p for p in cur}
        belt = by.get("BELT")
        if belt and belt.get("name") != "소입속도":
            await tp.save_point({"pointId": belt["pointId"], "name": "소입속도"}, user=WHO)
        for np_ in MESH_NEW_POINTS:
            if np_["code"] in by:
                continue
            await tp.save_point({"facCode": fac, "plcCode": "MESH-01-MAIN", "kind": "SPEED", "dataType": "INT16",
                                 "scale": 1.0, "unitLabel": "Hz", "simMin": None, "simMax": None,
                                 "svMin": 0.0, "svMax": 100.0, "enabled": True,
                                 "description": "PV·SV: 임의지정(래더·코멘트에 없는 주소) — 실제 PLC 주소 확인 필요", **np_},
                                user=WHO)
    asyncio.run(points())
    log("  1) 수집기 파라미터: BELT → 소입속도, TSPD 소려속도·AGIT 교반기 추가")

    # 2) tb_temp_log — 이름 바꿈(임시 → 최종) + 물리 순서
    typ = "DECIMAL(10,4) NULL"
    with eng.begin() as c:
        moved = [(o, n) for o, n in MESH_OLD2NEW.items() if o != n]
        c.execute(text("ALTER TABLE tb_temp_log " + ", ".join(
            f"CHANGE tag_val_{o:02d} tmp_val_{n:02d} {typ}" for o, n in moved)))
        c.execute(text("ALTER TABLE tb_temp_log " + ", ".join(
            f"CHANGE tmp_val_{n:02d} tag_val_{n:02d} {typ}" for o, n in moved)))
        prev = "lot_no"
        for i in range(1, 33):
            col = f"tag_val_{i:02d}"
            exists = c.execute(text("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = :s "
                                    "AND table_name = 'tb_temp_log' AND column_name = :c"), {"s": schema, "c": col}).scalar()
            verb = "MODIFY COLUMN" if exists else "ADD COLUMN"
            c.execute(text(f"ALTER TABLE tb_temp_log {verb} {col} {typ} AFTER {prev}"))
            prev = col
    log("  2) tb_temp_log 칸 이름·순서 바꿈 (tag_val_01~32)")

    # 3) tb_pattern — 새 칸, 고정 기준, 물리 순서
    with eng.begin() as c:
        c.execute(text("ALTER TABLE tb_pattern ADD COLUMN IF NOT EXISTS temper_speed DECIMAL(7,2) NULL "
                       "COMMENT '메시벨트 소려속도 (Hz)' AFTER belt_speed"))
        c.execute(text("ALTER TABLE tb_pattern ADD COLUMN IF NOT EXISTS agit_speed DECIMAL(7,2) NULL "
                       "COMMENT '교반기 속도 (Hz)' AFTER temper_speed"))
        alter_limits(c, cfg)
        sets = ["belt_speed = 60.0", "temper_speed = 30.0", "agit_speed = 60.0"]
        for pc, (lo, hi) in LIMIT_FIXED.items():
            sets += [f"{pc}_lo = {lo}", f"{pc}_hi = {hi}"]
        c.execute(text(f"UPDATE tb_pattern SET {', '.join(sets)}, upd_dt = NOW()"))
        info = {r["Field"]: r for r in c.execute(text("SHOW FULL COLUMNS FROM tb_pattern")).mappings()}

        def place(col, after):
            r = info[col]
            null = "NULL" if r["Null"] == "YES" else "NOT NULL"
            dflt = "" if r["Default"] is None else f" DEFAULT '{r['Default']}'"
            cm = str(r["Comment"] or "").replace("'", "")
            c.execute(text(f"ALTER TABLE tb_pattern MODIFY COLUMN {col} {r['Type']} {null}{dflt} COMMENT '{cm}' AFTER {after}"))
        prev = "equip_cd"
        for col, _, _ in cfg["ptrn_cols"]:
            place(col, prev)
            prev = col
        prev = LIMIT_AFTER
        for col, _, _ in limit_cols(cfg):
            place(col, prev)
            prev = col
        for pc, _, _ in LIMIT_COLS:              # 이 설비에서 안 쓰는 하한·상한 칸은 뒤로
            for sd in ("lo", "hi"):
                col = f"{pc}_{sd}"
                if col in info and col not in {x for x, _, _ in limit_cols(cfg)}:
                    place(col, prev)
                    prev = col
        pats = [dict(r) for r in c.execute(text("SELECT * FROM tb_pattern")).mappings()]
    log(f"  3) tb_pattern 칸 순서·소려속도·교반기·고정 기준 ({len(pats)}개 패턴)")

    # 4) 칸 추가·코멘트·수집 항목·매핑(register)
    add_params([schema], 7)
    log("  4) add-params (코멘트·수집 항목·매핑·코멘트 다시)")

    # 5) 챗봇 온도 이력 값 옮기기 (백업 표에서)
    with dbq.engine.begin() as c:
        sets = [f"t.temp_val_{n:03d} = b.temp_val_{o:03d}" for o, n in MESH_OLD2NEW.items() if o != n]
        sets += [f"t.temp_val_{n:03d} = NULL" for n in (25, 26, 27, 28)]
        n_rows = c.execute(text(f"UPDATE ez_bot_mes.bot_prc_temp t JOIN ez_bot_mes.bot_prc_temp_mesh_{BAK} b ON b.id = t.id "
                                f"SET {', '.join(sets)} WHERE t.fac_code = 'MESH-01'")).rowcount
    log(f"  5) bot_prc_temp MESH-01 {n_rows}행 값 옮김")

    # 6) 기준 범위 항목 · 편차
    n0 = len(cfg["ptrn_cols"])
    tidx = {t[5]: i for i, t in enumerate(cfg["temp_tags"], 1) if t[2] == "PV" and t[5]}
    pcode = {t[5]: t[3] for t in cfg["temp_tags"] if t[2] == "PV" and t[5]}
    cat = {"atm_cp": "CP", "belt_speed": "SPEED", "temper_speed": "SPEED", "agit_speed": "SPEED"}
    with dbq.engine.begin() as c:
        c.execute(text("DELETE FROM ez_bot_mes.bot_mst_pattern_range WHERE fac_code = :f"), {"f": fac})
        for k, (pc, item, unit) in enumerate(limit_items(cfg), 1):
            c.execute(text(
                "INSERT INTO ez_bot_mes.bot_mst_pattern_range (fac_code, item, category, temp_col, point_code, lo_col, hi_col, "
                " sort_order, use_yn, updated_by) VALUES (:f, :it, :ca, :tc, :pt, :lo, :hi, :o, 'Y', :w)"),
                {"f": fac, "it": item, "ca": cat.get(pc, "TEMP"), "tc": f"temp_val_{tidx[pc]:03d}", "pt": pcode[pc],
                 "lo": f"ptrn_val_{n0 + 2 * k - 1:03d}", "hi": f"ptrn_val_{n0 + 2 * k:03d}", "o": k, "w": WHO})
        c.execute(text("DELETE FROM ez_bot_mes.bot_mst_pattern_tol WHERE fac_code = :f"), {"f": fac})
    n_tol = seed_tol(schema, pats, overwrite=True)
    log(f"  6) 기준 범위 항목 {len(limit_items(cfg))}개 · 편차 {n_tol}행 다시")

    # 7) 패턴 동기화 (새 칸 번호로 bot_mst_pattern 덮어씀)
    sync([schema], tables=["bot_mst_pattern"])
    log("  7) 패턴 동기화 끝")


# =====================================================================
# sync — 관리포털 백엔드의 "실행" 버튼과 같은 엔드포인트
# =====================================================================
def temp_sync_fallback(schema, fac, mappings_cols):
    """관리포털 온도 동기화(별도 서버 경로)가 SELECT 에 '?' 를 남겨 실패할 때 — 같은 규칙으로 파이썬에서 실행.
    규칙: temp_code = snapshot_id, measured_dt = record_time, last_code 커서(이후만), max_count 건, 이력 1행."""
    bot = dbq.engine
    with bot.begin() as c:
        cfg_row = c.execute(text("SELECT id, max_count, last_code FROM ez_bot_mes.bot_adm_sync_config "
                                 "WHERE tgt_table = 'bot_prc_temp' AND src_db = :s AND fac_code = :f"),
                            {"s": schema, "f": fac}).mappings().first()
        max_cnt = int(cfg_row["max_count"] or 1000)
        last = int(cfg_row["last_code"] or 0)
        if last == 0:
            last = int(c.execute(text("SELECT IFNULL(MAX(CAST(temp_code AS UNSIGNED)), 0) FROM ez_bot_mes.bot_prc_temp "
                                      "WHERE fac_code = :f"), {"f": fac}).scalar() or 0)
    src_cols = [s for s, _ in mappings_cols]
    tgt_cols = [t for _, t in mappings_cols]
    with mes_engine(schema).connect() as m:
        rows = m.execute(text(f"SELECT snapshot_id, record_time, {', '.join(src_cols)} FROM tb_temp_log "
                              f"WHERE snapshot_id > :l ORDER BY snapshot_id ASC LIMIT :n"),
                         {"l": last, "n": max_cnt}).fetchall()
    status, err, count = "SUCCESS", None, 0
    try:
        with bot.begin() as c:
            if rows:
                cols = ["temp_code", "fac_code", "measured_dt"] + tgt_cols
                sql = text(f"INSERT INTO ez_bot_mes.bot_prc_temp ({', '.join(cols)}) "
                           f"VALUES ({', '.join(':' + x for x in cols)})")
                data = []
                for r in rows:
                    d = {"temp_code": str(r[0]), "fac_code": fac, "measured_dt": r[1]}
                    for i, t in enumerate(tgt_cols):
                        d[t] = None if r[2 + i] is None else float(r[2 + i])
                    data.append(d)
                for i in range(0, len(data), 2000):
                    c.execute(sql, data[i:i + 2000])
                count = len(data)
                c.execute(text("UPDATE ez_bot_mes.bot_adm_sync_config SET last_code = :l, updated_at = NOW(), "
                               "updated_by = :w, last_sync_at = NOW() WHERE id = :id"),
                          {"l": int(rows[-1][0]), "w": WHO, "id": cfg_row["id"]})
    except Exception as e:  # noqa: BLE001
        status, err = "FAIL", str(e)[:500]
    with bot.begin() as c:
        c.execute(text("INSERT INTO ez_bot_mes.bot_adm_sync_log (tgt_table, src_db, fac_code, sync_count, sync_status, "
                       " last_sync_at, created_by, max_count, sync_cycle, error_msg) "
                       "VALUES ('bot_prc_temp', :s, :f, :n, :st, NOW(), :w, :m, 0, :e)"),
                  {"s": schema, "f": fac, "n": count, "st": status, "w": WHO, "m": max_cnt, "e": err})
    if status != "SUCCESS":
        raise RuntimeError(err)
    return count


PRC_TABLES = ("bot_prc_in", "bot_prc_work", "bot_prc_out", "bot_prc_spc", "bot_prc_temp", "bot_prc_alarm")


def sync(schemas, tables=None):
    """실적 표(bot_prc_*, 온도 제외)는 최신순(DESC)으로 부른다 — 관리포털 실적 동기화는 커서가 없어
    오름차순이면 늘 가장 오래된 max_count 건만 다시 쓰고 새 행을 못 가져온다(알람처럼 행이 많은 표).
    최신순은 최근 max_count 건을 upsert(고유키 ON DUPLICATE KEY UPDATE) → 새 행 추가 + 진행→완료 갱신.
    온도는 snapshot_id 커서(last_code)로 오름차순."""
    import httpx
    results = {}
    with httpx.Client(base_url=BACKEND, timeout=300) as h:
        r = h.get("/bot/test/login", params={"id": "bot"})
        log(f"관리포털 로그인 HTTP {r.status_code}")
        for schema in schemas:
            fac = SCHEMAS[schema]["fac"]
            for tgt, (src_table, pairs), use_fac, _ in mapping_plan(schema):
                if tables and tgt not in tables:
                    continue
                params = {"tgtTable": tgt, "srcDb": schema}
                if use_fac:
                    params["facCode"] = fac
                if tgt.startswith("bot_prc_") and tgt != "bot_prc_temp":
                    params["direction"] = "DESC"
                resp = h.post("/bot/adm/sys/sync/execute/P_IU", params=params)
                try:
                    body = resp.json()
                except ValueError:
                    body = {"raw": resp.text[:200]}
                ok = resp.status_code == 200 and str(body.get("success", body.get("result", ""))).lower() not in ("false",) \
                    and "동기화 완료" in str(body)
                msg = body.get("data") or body.get("message") or body
                if not ok and tgt == "bot_prc_temp":
                    log(f"  {schema} {tgt}: 관리포털 실패({resp.status_code}: {str(msg)[:160]}) → 같은 규칙의 파이썬 경로로 실행")
                    try:
                        n = temp_sync_fallback(schema, fac, [(s, t) for s, t in pairs if t != "measured_dt"])
                        msg, ok = f"{n}건 동기화 완료 (파이썬 대체 경로)", True
                    except Exception as e:  # noqa: BLE001
                        msg = f"대체 경로 실패: {str(e)[:200]}"
                results[(schema, tgt)] = (ok, str(msg)[:200])
                log(f"  {schema} {tgt}: {'OK' if ok else 'FAIL'} — {str(msg)[:200]}")
    return results


def verify(schemas):
    with dbq.engine.connect() as c:
        for schema in schemas:
            fac, pfx = SCHEMAS[schema]["fac"], SCHEMAS[schema]["prefix"]
            q = {
                "bot_mst_user(H21xx)": "SELECT COUNT(*) FROM ez_bot_mes.bot_mst_user WHERE user_code LIKE 'H21%'",
                "bot_mst_product(샘플)": "SELECT COUNT(*) FROM ez_bot_mes.bot_mst_product WHERE prod_code REGEXP '^(FB|HB)[0-9]{4}-(QT|HT|CB)$'",
                "bot_mst_pattern": "SELECT COUNT(*) FROM ez_bot_mes.bot_mst_pattern WHERE fac_code = :f",
                "bot_mst_alarm": "SELECT COUNT(*) FROM ez_bot_mes.bot_mst_alarm WHERE fac_code = :f",
                "bot_prc_in": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_in WHERE fac_code = :f",
                "bot_prc_work": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_work WHERE fac_code = :f",
                "bot_prc_work(진행)": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_work WHERE fac_code = :f AND work_end IS NULL",
                "bot_prc_out": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_out WHERE fac_code = :f",
                "bot_prc_spc": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_spc WHERE fac_code = :f",
                "bot_prc_alarm": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_alarm WHERE fac_code = :f",
                "bot_prc_temp": "SELECT COUNT(*) FROM ez_bot_mes.bot_prc_temp WHERE fac_code = :f",
            }
            p = {"f": fac, "pi": f"I{pfx}%", "po": f"S{pfx}%"}
            log(f"{schema} → {fac}: " + ", ".join(f"{k}={c.execute(text(v), p).scalar()}" for k, v in q.items()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["migrate", "reset", "build", "register", "sync", "verify", "notices", "all",
                                       "daily", "backfill", "daily-sync", "mesh-zones", "temp-from-points",
                                       "fix-future", "pattern-limits", "pattern-range", "add-params", "mesh-reorder",
                                       "live-temp", "fill-temp-gap", "relot"])
    ap.add_argument("--since", default="2026-12-01", help="relot: 이 날짜(00:00) 이후 LOT 를 다시 만든다")
    ap.add_argument("--apply", action="store_true", help="fix-future / pattern-range: 실제로 적용 (없으면 미리 보기)")
    ap.add_argument("--overwrite-limits", action="store_true", help="pattern-limits: 하한·상한 값을 설정값으로 다시 계산")
    ap.add_argument("--overwrite-tol", action="store_true", help="mesh-zones: 편차 표를 첫 값으로 덮어씀")
    ap.add_argument("--keep-days", type=int, default=90)
    ap.add_argument("--temp-days", type=int, default=TEMP_LOOKBACK.days,
                    help="temp-from-points: 수집기에서 다시 받을 온도 기록 일수 (기본 6일)")
    ap.add_argument("--schema", choices=list(SCHEMAS))
    ap.add_argument("--seed", default="20261202")
    a = ap.parse_args()
    schemas = [a.schema] if a.schema else list(SCHEMAS)
    if a.action == "migrate":
        migrate()
    if a.action == "reset":
        reset(schemas)
    if a.action == "mesh-zones":
        mesh_zones(a.seed, a.keep_days, a.overwrite_tol)
    if a.action == "temp-from-points":
        temp_from_points(schemas, max(1, min(a.temp_days, a.keep_days)))
    if a.action == "pattern-limits":
        pattern_limits(schemas, a.overwrite_limits)
    if a.action == "add-params":
        add_params(schemas, max(1, min(a.temp_days, 30)))
    if a.action == "pattern-range":
        pattern_range(schemas, a.apply)
    if a.action == "live-temp":
        live_temp(schemas)
    if a.action == "fill-temp-gap":
        fill_temp_gap(schemas, a.seed, a.apply)
    if a.action == "mesh-reorder":
        mesh_reorder(a.apply)
    if a.action == "fix-future":
        fix_future(schemas, a.seed, a.apply)
    if a.action == "relot":
        relot(schemas, a.seed, datetime.strptime(a.since, "%Y-%m-%d"), a.apply)
    if a.action == "backfill":
        backfill(schemas, a.seed, a.keep_days)
    if a.action in ("daily", "daily-sync"):
        daily(schemas, a.seed, a.keep_days)
    if a.action == "daily-sync":
        sync(schemas, tables=PRC_TABLES)
    if a.action in ("build", "all"):
        for s in schemas:
            build_schema(s, a.seed)
    if a.action in ("register", "all"):
        register(schemas)
        register_hardness_banner()
    if a.action in ("sync", "all"):
        sync(schemas)
    if a.action in ("sync", "verify", "all"):
        verify(schemas)
    if a.action in ("notices", "all"):
        notices(schemas)


if __name__ == "__main__":
    main()
