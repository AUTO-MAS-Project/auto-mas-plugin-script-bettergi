/** 三流程设置（flow_version=2）的前端模型与纯操作。 */

export type ActivityKind = 'leyline_overflow' | 'material_overflow' | 'stygian_outbreak'
export type CombatType = '自动秘境' | '自动地脉花' | '自动幽境危战' | '自动首领讨伐'
export type RewardKey = 'mail' | 'serenitea' | 'daily'
export type FreeKind = 'custom' | 'js' | 'pathing' | 'scriptgroup' | 'keymouse'
/** 运行日编号：1=周一 … 7=周日。 */
export type RunWeekday = 1 | 2 | 3 | 4 | 5 | 6 | 7
export const RUN_WEEKDAYS: readonly RunWeekday[] = [1, 2, 3, 4, 5, 6, 7]
const FREE_GROUP_KINDS: readonly FreeKind[] = ['custom', 'scriptgroup']

export type ActivityTask = { enabled: boolean; stepUid: string }
export type StaminaItem = {
  uid: string
  type: CombatType
  enabled: boolean
  /** 旧队列左栏的重命名展示信息；不参与执行，但迁移/复制后保持原样。 */
  displayName?: string
  suffix?: string
}
export type FreeItem = {
  uid?: number
  kind: FreeKind
  name: string
  displayName?: string
  suffix?: string
  enabled?: boolean
  step?: string
  planUid?: string
  /** 仅自由流程自定义配置组有效；缺省=每天，空数组=每天都不运行。 */
  runWeekdays?: RunWeekday[]
}
/** 两段自由流程的配置字段：freeBefore=日常前，free=日常后（沿用旧字段名）。 */
export type FreeFlowConfigKey = 'freeBefore' | 'free'
export type FreeFlowConfig = { enabled: boolean; items: FreeItem[] }
export type FlowsConfig = {
  version: 2
  activity: { enabled: boolean; tasks: Record<ActivityKind, ActivityTask> }
  freeBefore: FreeFlowConfig
  daily: {
    enabled: boolean
    staminaOrder: StaminaItem[]
    /** enabled=普通合成树脂；beforeStaminaEnabled=体力作战前的独立树脂任务。 */
    resin: { enabled: boolean; beforeStaminaEnabled: boolean }
    rewards: Record<RewardKey, boolean>
  }
  free: FreeFlowConfig
}

/** 执行/展示固定顺序：活动 → 自由（日常前）→ 日常 → 自由（日常后）。 */
export const FLOW_KEYS = ['activity', 'freeBefore', 'daily', 'free'] as const
export type FlowKey = (typeof FLOW_KEYS)[number]
export const FREE_FLOW_KEYS: readonly FreeFlowConfigKey[] = ['freeBefore', 'free']

/** 新用户固定展示顺序（与后端 DEFAULT_STAMINA_ORDER 一致）。 */
export const DEFAULT_STAMINA_ORDER: CombatType[] = [
  '自动幽境危战',
  '自动地脉花',
  '自动首领讨伐',
  '自动秘境',
]
export const COMBAT_TYPES: CombatType[] = [...DEFAULT_STAMINA_ORDER]
export const ACTIVITY_ORDER: ActivityKind[] = [
  'leyline_overflow',
  'material_overflow',
  'stygian_outbreak',
]
export const REWARD_ORDER: RewardKey[] = ['mail', 'serenitea', 'daily']

/** 与后端 flows.FREE_BEFORE_INSTANCE_UID_BASE 一致：日常前实例键的数字后缀起点。 */
export const FREE_BEFORE_INSTANCE_UID_BASE = 900_000_000

/** 仅改变体力作战内部顺序；不触碰启用状态和其他流程。 */
export function moveStamina(list: StaminaItem[], from: number, to: number): StaminaItem[] {
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return list.slice()
  const next = list.slice()
  next.splice(to, 0, ...next.splice(from, 1))
  return next
}

/** 自由流程只接受非默认组；运行期资产后端会再次拒绝。 */
export function isFreeEligibleName(name: string): boolean {
  const value = String(name ?? '').trim()
  if (!value) return false
  if (COMBAT_TYPES.includes(value as CombatType)) return false
  if (['领取邮件', '合成树脂', '领取尘歌壶奖励', '领取每日奖励'].includes(value)) return false
  if (
    ['MAS切换账号', 'MAS一条龙', 'MAS独立配置', 'MAS共享配置', 'MASOneDragon'].includes(value) ||
    value.startsWith('MAS-')
  ) {
    return false
  }
  return true
}

/** 自由流程里的条目是否代表一个完整自定义配置组（独立 JS/路径/录制不算）。 */
export function isFreeGroupKind(kind: FreeKind): boolean {
  return FREE_GROUP_KINDS.includes(kind)
}

/** 统一前端读取口径：旧条目没有字段时默认七天全选；显式空数组保持为空。 */
export function freeRunWeekdays(item: Pick<FreeItem, 'runWeekdays'>): RunWeekday[] {
  if (!Array.isArray(item.runWeekdays)) return [...RUN_WEEKDAYS]
  return RUN_WEEKDAYS.filter(day => item.runWeekdays?.includes(day))
}

/** 把复选框值规范成后端接受的升序星期编号；全不选得到空数组。 */
export function normalizeRunWeekdays(values: readonly unknown[]): RunWeekday[] {
  return RUN_WEEKDAYS.filter(day => values.includes(day))
}

/** 与后端 plan_daily 同口径的预览序列，用于标题摘要/顺序提示。 */
export function dailySequence(flows: FlowsConfig): { kind: string; label: string }[] {
  if (!flows.daily.enabled) return []
  const items: { kind: string; label: string }[] = []
  const stamina = flows.daily.staminaOrder.filter(item => item.enabled)
  if (flows.daily.resin.beforeStaminaEnabled && stamina.length) {
    items.push({ kind: 'resin-before', label: '合成树脂（战前）' })
  }
  for (const item of stamina) items.push({ kind: 'stamina', label: item.type })
  if (flows.daily.resin.enabled) items.push({ kind: 'resin-after', label: '合成树脂' })
  for (const key of REWARD_ORDER) {
    if (flows.daily.rewards[key]) items.push({ kind: `reward-${key}`, label: key })
  }
  return items
}

export function dailySummary(flows: FlowsConfig): string {
  const seq = dailySequence(flows)
  if (!seq.length) return '未启用可运行步骤'
  const resinCount = seq.filter(x => x.kind.startsWith('resin')).length
  const text = seq.map(x => x.label).join(' → ')
  return resinCount === 2 ? `${text}（合成树脂共 2 次）` : text
}

/**
 * 某自由项的实例名（owner 副本/执行层读写键），与后端 flows.free_instance_names 同口径：
 * 显式 step 优先；旧 free 无 step 时同组最小 uid 用基名，其余用「基名-uid」。
 */
export function freeInstanceName(item: FreeItem, items: FreeItem[]): string {
  if (!item) return ''
  if (item.step) return item.step
  const rowId = (entry: FreeItem, index: number) => {
    const uid = Number(entry.uid)
    return Number.isFinite(uid) ? Math.abs(uid) : 900000 + index
  }
  const own = rowId(item, items.indexOf(item))
  const same = items
    .map((entry, index) => ({ entry, index }))
    .filter(({ entry }) => entry.kind === item.kind && entry.name === item.name)
  const first = Math.min(...same.map(({ entry, index }) => rowId(entry, index)))
  return own === first ? item.name : `${item.name}-${own}`
}

/**
 * 为自由流程（日常前）的新条目分配稳定且独立的实例键（写入 item.step）。
 * 高位数字后缀不会撞上旧 free 的基名或「基名-{小uid}」，保存/读取/执行都使用它。
 */
export function allocateFreeBeforeInstanceKey(
  beforeItems: FreeItem[],
  afterItems: FreeItem[],
  name: string,
  uid: number,
): string {
  const used = new Set<string>()
  for (const entry of beforeItems) {
    used.add(entry.name)
    if (entry.step) used.add(entry.step)
  }
  for (const entry of afterItems) {
    used.add(entry.name)
    used.add(freeInstanceName(entry, afterItems))
    if (entry.step) used.add(entry.step)
  }
  let suffix = FREE_BEFORE_INSTANCE_UID_BASE + Math.abs(Math.trunc(Number(uid) || 0))
  let candidate = `${name}-${suffix}`
  while (used.has(candidate)) {
    suffix += 1
    candidate = `${name}-${suffix}`
  }
  return candidate
}
