// 12-29 사용자 요청: 사이드바 메뉴 이름은 한글 — 모델 4종은 예전 이름(규칙·추세·격리·부스팅). 화면 안 모델 이름은 modelNames.js(영문) 그대로
import {
  IconBuildingFactory2,
  IconRoute,
  IconPackage,
  IconBuilding,
  IconUser,
  IconSettingsCog,
  IconBell,
  IconCode,
  IconHelpCircle,
  IconMessages,
  IconBook,
  IconTool,
  IconClipboardCheck,
  IconArrowsExchange,
  IconCalendarTime,
  IconDatabase,
  IconTags,
  IconSettings,
  IconLock,
  IconHandClick,
  IconDatabaseCog,
  IconDatabaseEdit,
  IconMessageChatbot,
  IconServerCog,
  IconCpu,
  IconFileUpload,
  IconPlugConnected,
  IconTrafficLights,
  IconBrain,
  IconChartDots,
  IconChartBar,
  IconChartLine,
} from '@tabler/icons-react';

// EZ BOT 관리 포털 사이드메뉴 — ez_bot(JSP) main.jsp의 사이드바를 그대로 옮긴 것이다.
// 사이드메뉴, 라우팅(router/botRoutes.js), 상단 제목, 권한 차단이 모두 이 목록 하나를 본다.
//
// path: ez_bot 시절 화면 URL 그대로다(요청에 따라 URL을 바꾸지 않았다).
//
// perm: bot_adm_resource의 resource_key. 메인관리자(등급 3)는 perm과 상관없이 전부 보이고,
// 그 외는 /bot/main/me가 내려준 perms[perm]이 true일 때만 보인다 — main.jsp의
// `isMainAdmin || perms['sidebar.xxx']`와 같은 판정이다.
//
// mainAdminOnly: 메인관리자에게만 보인다(권한 설정 화면 — ez_bot에서도 하드코딩이었다).
//
// ⚠️ 점검보고서·질문영역 칩은 ez_bot 사이드메뉴에 없던 화면이다. 일단 메뉴에 올리되,
// bot_adm_resource에 아래 perm 키를 등록하기 전까지는 메인관리자에게만 보인다.
const BOT_MENU_GROUPS = [
  {
    key: 'mst',
    label: '기준관리',
    icon: IconDatabaseCog,
    items: [
      { key: 'mst_facility', label: '설비 관리', path: '/bot/mst/facility', perm: 'sidebar.mst_facility', icon: IconBuildingFactory2 },
      { key: 'mst_plc_facility', label: '설비별 PLC관리', path: '/bot/mst/plcFacility', perm: 'sidebar.mst_plc_facility', icon: IconPlugConnected },
      { key: 'mst_pattern', label: '패턴 관리', path: '/bot/mst/pattern', perm: 'sidebar.mst_pattern', icon: IconRoute },
      { key: 'mst_product', label: '제품 관리', path: '/bot/mst/product', perm: 'sidebar.mst_product', icon: IconPackage },
      { key: 'mst_corp', label: '거래처 관리', path: '/bot/mst/corp', perm: 'sidebar.mst_corp', icon: IconBuilding },
      { key: 'mst_user', label: '사용자 관리', path: '/bot/mst/user', perm: 'sidebar.mst_user', icon: IconUser },
      { key: 'mst_techin', label: '설비기준 관리', path: '/bot/mst/techin', perm: 'sidebar.mst_techin', icon: IconSettingsCog },
      { key: 'mst_alarm', label: '알람 마스터 관리', path: '/bot/mst/alarm', perm: 'sidebar.mst_alarm', icon: IconBell },
      { key: 'mst_comm_code', label: '공통코드 관리', path: '/bot/mst/commonCode', perm: 'sidebar.mst_comm_code', icon: IconCode },
    ],
  },
  {
    key: 'adm',
    label: '챗봇관리',
    icon: IconMessageChatbot,
    items: [
      { key: 'adm_faq', label: 'FAQ 관리', path: '/bot/adm/faq', perm: 'sidebar.adm_faq', icon: IconHelpCircle },
      { key: 'adm_chatlog', label: '대화 이력', path: '/bot/adm/chatlog', perm: 'sidebar.adm_chatlog', icon: IconMessages },
      { key: 'adm_manual', label: '매뉴얼 관리', path: '/bot/adm/manual', perm: 'sidebar.adm_manual', icon: IconBook },
      { key: 'adm_maintenance_history', label: '보전이력 관리', path: '/bot/adm/maintenanceHistory', perm: 'sidebar.adm_maintenance_history', icon: IconTool },
      { key: 'adm_inspection_report', label: '점검보고서', path: '/bot/adm/inspectionReport', perm: 'sidebar.adm_inspection_report', icon: IconClipboardCheck },
    ],
  },
  {
    key: 'sys',
    label: '시스템관리',
    icon: IconServerCog,
    items: [
      { key: 'sys_mapping', label: 'MES↔챗봇 연동', path: '/bot/adm/sys/mapping', perm: 'sidebar.sys_mapping', icon: IconArrowsExchange },
      // 2026-12-03: 101 서버 예시 MES 스키마(ez_bot_batch/mesh/cm) 표 직접 조회·추가·수정·삭제
      { key: 'sys_base_data', label: '기준데이터관리', path: '/bot/adm/sys/baseData', perm: 'sidebar.sys_base_data', icon: IconDatabaseEdit },
      // 2026-11-29: 시스템 설정의 탭에서 메뉴로 분리 — 권한은 그 탭과 같은 키(sys_settings.sync)
      { key: 'sys_sync_schedule', label: '동기화 스케줄', path: '/bot/adm/sys/syncSchedule', perm: 'sys_settings.sync', icon: IconCalendarTime },
      { key: 'sys_schema', label: '챗봇 테이블관리', path: '/bot/sys/schema', perm: 'sidebar.sys_schema', icon: IconDatabase },
      { key: 'sys_schema_comment', label: '챗봇 테이블관리상세', path: '/bot/sys/schemaColumnComment', perm: 'sidebar.sys_schema_comment', icon: IconTags },
      { key: 'sys_quick_chip', label: '질문영역 칩 관리', path: '/bot/sys/quickChip', perm: 'sidebar.sys_quick_chip', icon: IconHandClick },
      { key: 'sys_settings', label: '시스템 설정', path: '/bot/adm/sys/settings', perm: 'sidebar.sys_settings', icon: IconSettings },
      { key: 'sys_permission', label: '권한 설정', path: '/bot/adm/sys/permission', mainAdminOnly: true, icon: IconLock },
    ],
  },
  {
    key: 'plc',
    label: 'PLC관리',
    icon: IconCpu,
    items: [
      // 2026-12-14: PLC 래더 조회 · PLC·래더 업로드 · PLC 명령 사전 · I/O도면 관리를 'PLC/도면 관리' 한 화면(탭)으로 합침.
      //   예전 주소는 router/botRoutes.js BOT_REDIRECTS 가 그 탭으로 보낸다. 권한 키(sidebar.plc_ladder 등)는 DB에 남겨 둔다.
      { key: 'plc_manage', label: 'PLC/도면 관리', path: '/bot/adm/plc', perm: 'sidebar.plc_manage', icon: IconFileUpload },
      { key: 'plc_signal_meaning', label: '신호 의미 관리', path: '/bot/adm/plc/signalMeaning', perm: 'sidebar.plc_signal_meaning', icon: IconTrafficLights },
      // 2026-12-03 숨김(사용자 요청): 알람 예상 규칙 — 기준정보알람은 패턴 관리의 상·하한 편차로 판정한다. 화면·코드는 남겨 둠
      // { key: 'plc_alarm_rule', label: '알람 예상 규칙', path: '/bot/adm/plc/alarmRule', perm: 'sidebar.plc_alarm_rule', icon: IconChartLine },
      // 2026-12-07: 알람 이력 · 온도 주소 관리 · 시뮬레이터 값 변경을 '알람 관리' 한 화면(탭)으로 합침.
      //   예전 주소는 router/botRoutes.js BOT_REDIRECTS 가 그 탭으로 보낸다. 권한 키(sidebar.plc_banner 등)는 DB에 남겨 둔다.
      { key: 'plc_alarm_plan', label: '알람 관리', path: '/bot/adm/plc/alarmPlan', perm: 'sidebar.plc_alarm_plan', icon: IconCalendarTime },
      // 2026-12-14 숨김(사용자 요청): I/O 마스터 관리 — 도면이 있는 프로젝트로 진행. 화면·테이블(bot_adm_plc_io_point)은 남겨 둠
      // { key: 'plc_io_point', label: 'I/O 마스터 관리', path: '/bot/adm/plc/ioPoint', perm: 'sidebar.plc_io_point', icon: IconTable },
    ],
  },
  {
    // 2026-12-21 추론모델관리 — 알고리즘마다 한 화면(사용자 요청). 권한 키 하나(sidebar.ai_model, ez_bot_web/docs/sql/bot_ai_model.sql)
    key: 'ai',
    label: '추론모델관리',
    icon: IconBrain,
    items: [
      // 2026-12-23 감지 모델 — 규칙·추세·격리·부스팅 순서(사용자 요청), 랜덤은 화면에서 뺌.
      // 예전 격리·랜덤 화면은 메뉴에서만 숨기고 경로는 남긴다(hidden).
      { key: 'det_rule', label: '규칙 모델', path: '/bot/adm/det/rule', perm: 'sidebar.ai_model', icon: IconTags },
      { key: 'det_trend', label: '추세 모델', path: '/bot/adm/det/trend', perm: 'sidebar.ai_model', icon: IconChartLine },
      { key: 'det_isolation', label: '격리 모델', path: '/bot/adm/det/isolation', perm: 'sidebar.ai_model', icon: IconChartDots },
      { key: 'ai_boosting', label: '부스팅 모델', path: '/bot/adm/ai/boosting', perm: 'sidebar.ai_model', icon: IconChartBar },
      { key: 'det_monitor', label: '알림 목록', path: '/bot/adm/det/monitor', perm: 'sidebar.ai_model', icon: IconBell },
      { key: 'det_event', label: '문제 기록', path: '/bot/adm/det/event', perm: 'sidebar.ai_model', icon: IconTags },
      // 12-28 파트 3 R3 — Rule 패턴 규칙(LOT 단위) 운전 1회 결과
      { key: 'det_pattern_run', label: '패턴 운전 결과', path: '/bot/adm/det/patternRun', perm: 'sidebar.ai_model', icon: IconTags },
      // 12-29 파트 5 — 비가동 이력(현장 담당자 입력, 권한 따로)
      { key: 'det_downtime', label: '비가동 이력', path: '/bot/adm/downtime', perm: 'sidebar.det_downtime', icon: IconTags },
      { key: 'ai_isolation', label: '격리 모델(이전)', path: '/bot/adm/ai/isolation', perm: 'sidebar.ai_model', icon: IconChartDots, hidden: true },
      { key: 'ai_random', label: '랜덤 모델', path: '/bot/adm/ai/random', perm: 'sidebar.ai_model', icon: IconChartBar, hidden: true },
      // 2026-12-22 알람별 판단 지표 주소 — 세 모델 공통(지정·저장만, 모델 연결은 다음 단계)
      { key: 'ai_alarm_addr', label: '알람별 지표 주소', path: '/bot/adm/ai/alarmAddr', perm: 'sidebar.ai_model', icon: IconTags },
      // 12-29 후속 F4 — 지표 정의(이름·설명·추천 여부·순서, 변경 이력)
      { key: 'ai_feature_def', label: '지표 정의', path: '/bot/adm/ai/featureDef', perm: 'sidebar.ai_model', icon: IconTags },
    ],
  },
];

export default BOT_MENU_GROUPS;

/** 그룹을 펼친 화면 목록 — 라우팅과 권한 판정이 쓴다. */
export const BOT_MENU_ITEMS = BOT_MENU_GROUPS.flatMap((g) =>
  g.items.map((item) => ({ ...item, groupLabel: g.label })),
);

/** 현재 pathname에 해당하는 화면. 없으면(포털 홈 등) null. */
export function findBotMenu(pathname) {
  return BOT_MENU_ITEMS.find((m) => m.path === pathname) ?? null;
}
