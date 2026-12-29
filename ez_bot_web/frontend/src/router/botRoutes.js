import { BOT_MENU_ITEMS } from '../constants/botMenu';
import BotPlaceholderPage from '../pages/bot/BotPlaceholderPage';
import MstAlarmPage from '../pages/bot/MstAlarmPage';
import MstCorpPage from '../pages/bot/MstCorpPage';
import MstProductPage from '../pages/bot/MstProductPage';
import MstTechinPage from '../pages/bot/MstTechinPage';
import AdmChatLogPage from '../pages/bot/AdmChatLogPage';
import AdmFaqPage from '../pages/bot/AdmFaqPage';
import AdmInspectionReportPage from '../pages/bot/AdmInspectionReportPage';
import MstCommCodePage from '../pages/bot/MstCommCodePage';
import AdmManualPage from '../pages/bot/AdmManualPage';
import AdmMaintenanceHistoryPage from '../pages/bot/AdmMaintenanceHistoryPage';
import MstUserPage from '../pages/bot/MstUserPage';
import MstFacilityPage from '../pages/bot/MstFacilityPage';
import MstPatternPage from '../pages/bot/MstPatternPage';
import AdmPermissionPage from '../pages/bot/AdmPermissionPage';
import SysSchemaPage from '../pages/bot/SysSchemaPage';
import SysSchemaColumnCommentPage from '../pages/bot/SysSchemaColumnCommentPage';
import SysMappingPage from '../pages/bot/SysMappingPage';
import SysBaseDataPage from '../pages/bot/SysBaseDataPage';
import SysSettingsPage from '../pages/bot/SysSettingsPage';
import SysSyncSchedulePage from '../pages/bot/SysSyncSchedulePage';
import SysQuickChipPage from '../pages/bot/SysQuickChipPage';
import PlcLadderPage from '../pages/bot/PlcLadderPage';
import PlcManagePage from '../pages/bot/PlcManagePage';
import PlcInstructionPage from '../pages/bot/PlcInstructionPage';
import PlcIoDocPage from '../pages/bot/PlcIoDocPage';
import PlcIoPointPage from '../pages/bot/PlcIoPointPage';
import PlcSignalMeaningPage from '../pages/bot/PlcSignalMeaningPage';
import PlcDocPage from '../pages/bot/PlcDocPage';
import PlcAlarmRulePage from '../pages/bot/PlcAlarmRulePage';
import PlcAlarmPlanPage from '../pages/bot/PlcAlarmPlanPage';
import MstPlcFacilityPage from '../pages/bot/MstPlcFacilityPage';
import AiModelIsolationPage from '../pages/bot/AiModelIsolationPage';
import AiModelRandomPage from '../pages/bot/AiModelRandomPage';
import AiModelBoostingPage from '../pages/bot/AiModelBoostingPage';
import AiAlarmAddrPage from '../pages/bot/AiAlarmAddrPage';
import AiFeatureDefPage from '../pages/bot/AiFeatureDefPage';
import DetRulePage from '../pages/bot/DetRulePage';
import DetTrendPage from '../pages/bot/DetTrendPage';
import DetIsolationPage from '../pages/bot/DetIsolationPage';
import DetMonitorPage from '../pages/bot/DetMonitorPage';
import DetPatternRunPage from '../pages/bot/DetPatternRunPage';
import DetDowntimePage from '../pages/bot/DetDowntimePage';
import DetEventPage from '../pages/bot/DetEventPage';

// EZ BOT 관리 포털(BotLayout) 하위 화면.
// 경로와 권한은 constants/botMenu.js 한곳에서 오고, 여기서는 화면 key → 컴포넌트만 정한다.
// 화면을 하나 옮길 때마다 아래 PAGES에 한 줄씩 추가한다 — 없는 key는 "이전 작업 중" 화면이 뜬다.
const PAGES = {
  mst_alarm: MstAlarmPage,
  mst_corp: MstCorpPage,
  mst_product: MstProductPage,
  mst_techin: MstTechinPage,
  adm_chatlog: AdmChatLogPage,
  adm_faq: AdmFaqPage,
  adm_inspection_report: AdmInspectionReportPage,
  mst_comm_code: MstCommCodePage,
  adm_manual: AdmManualPage,
  adm_maintenance_history: AdmMaintenanceHistoryPage,
  mst_user: MstUserPage,
  mst_facility: MstFacilityPage,
  mst_pattern: MstPatternPage,
  sys_permission: AdmPermissionPage,
  sys_schema: SysSchemaPage,
  sys_schema_comment: SysSchemaColumnCommentPage,
  sys_mapping: SysMappingPage,
  sys_base_data: SysBaseDataPage,
  sys_settings: SysSettingsPage,
  sys_sync_schedule: SysSyncSchedulePage,
  sys_quick_chip: SysQuickChipPage,
  plc_ladder: PlcLadderPage,
  plc_manage: PlcDocPage,       // 2026-12-14 PLC/도면 관리 (예전 PLC·래더 업로드는 그 안의 'PLC 등록·설정' 탭)
  plc_instruction: PlcInstructionPage,
  plc_io_doc: PlcIoDocPage,
  plc_io_point: PlcIoPointPage,
  plc_signal_meaning: PlcSignalMeaningPage,
  ai_isolation: AiModelIsolationPage,
  ai_random: AiModelRandomPage,
  ai_boosting: AiModelBoostingPage,
  ai_alarm_addr: AiAlarmAddrPage,
  ai_feature_def: AiFeatureDefPage,
  det_rule: DetRulePage,
  det_trend: DetTrendPage,
  det_isolation: DetIsolationPage,
  det_monitor: DetMonitorPage,
  det_event: DetEventPage,
  det_pattern_run: DetPatternRunPage,
  det_downtime: DetDowntimePage,
  plc_alarm_rule: PlcAlarmRulePage,
  plc_alarm_plan: PlcAlarmPlanPage,
  mst_plc_facility: MstPlcFacilityPage,
};

const botRoutes = BOT_MENU_ITEMS.map((item) => ({
  // BotLayout이 /bot에 걸려 있으므로 그 아래 상대 경로로 바꾼다('/bot/mst/alarm' → 'mst/alarm').
  path: item.path.replace(/^\/bot\//, ''),
  item,
  element: PAGES[item.key] ?? BotPlaceholderPage,
}));

export default botRoutes;

/**
 * 메뉴에서 없앤 예전 화면 주소 → 합쳐진 화면의 탭 (2026-12-07 알람 관리 통합).
 * path 는 BotLayout(/bot) 아래 상대 경로, keep 은 이어 붙일 원래 쿼리 이름.
 */
export const BOT_REDIRECTS = [
  { path: 'adm/plc/banner', to: '/bot/adm/plc/alarmPlan?tab=hist' },
  { path: 'adm/plc/tempPoint', to: '/bot/adm/plc/alarmPlan?tab=etc&sub=tempPoint' },
  { path: 'adm/plc/sim', to: '/bot/adm/plc/alarmPlan?tab=etc&sub=sim', keep: ['equip', 'addr'] },
  // 2026-12-14 PLC/도면 관리 통합
  { path: 'adm/plc/ladder', to: '/bot/adm/plc?tab=ladder', keep: ['device', 'plc'] },
  { path: 'adm/plc/ioDoc', to: '/bot/adm/plc?tab=files', keep: ['plc'] },
  { path: 'adm/plc/ioPoint', to: '/bot/adm/plc?tab=io', keep: ['plc'] },
  { path: 'adm/plc/instruction', to: '/bot/adm/plc?help=instr', keep: ['instrSet', 'instr'] },
];
