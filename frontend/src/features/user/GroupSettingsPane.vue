<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { FullscreenOutlined, QuestionCircleOutlined, ReloadOutlined } from '@ant-design/icons-vue'
import { ConfirmActionButton, NoData } from '@auto-mas/ui'
import type { UserActions } from './userActions'
import type { Boss, Domain, Option } from '../../shared/api'
import type { Value } from '../../shared/operations'
import {
  type DragonSettingField,
  type DragonSettingSection,
  type WeeklyDomainTableRow,
} from '../../shared/groupSettingsSchema'
import {
  AUTOFIGHT_ADVANCED_TITLE,
  autoFightOptionBlocks,
  builtinGroupSettingSections,
} from '../../shared/autofightSchema'
import SettingInput from './SettingInput.vue'
import SettingsField from './SettingsField.vue'
import SettingsPicker from './SettingsPicker.vue'
import SereniteaPotPurchase from './SereniteaPotPurchase.vue'
import TaskAdvancedStrategyCopy from './TaskAdvancedStrategyCopy.vue'
import { useGroupSettings, type GroupSettingsApi } from './useGroupSettings'
import { usePopupContainer } from '../../shared/popup'
import { domainNameLabel, domainRewardLabel } from '../../shared/domainLabels'
import { REWARD_NEEDS_CONFIRM, rewardSelectionUpdate } from '../../shared/domainRewardSelection'

const pluginPopupContainer = usePopupContainer()

const props = defineProps<{
  editor: UserActions
  /** 内置组基名（如「自动秘境」） */
  group: string
  /** 该行实例的执行层步骤名（形如 自动秘境-3） */
  instance: string
  strategies: Option[]
  domains: Domain[]
  /** 自动首领讨伐的候选首领（后端优先读取 BGI 原生路线清单，新增首领无需改前端） */
  bosses: Boss[]
  disabled: boolean
  t: (key: string) => string
  /** 页面级共享的设置状态（放大弹窗与内联面板共用一份草稿）；缺省则本组件自建 */
  settings?: GroupSettingsApi
  /** 嵌在放大弹窗里：不再显示自己的「放大」按钮 */
  embedded?: boolean
  /** 策略选择交给页面（与顶部「通用战斗策略」共用同一个弹窗） */
  onPickStrategy?: (field: DragonSettingField) => void
  /** 按流程固定、不在当前上下文开放的分区标题（例如活动任务固定体力后隐藏「次数与树脂」）。 */
  omitSections?: string[]
}>()

const emit = defineEmits<{ zoom: [] }>()

const { reloadContext } = props.editor
/** 模板内直接调用（词表前缀由页面翻译函数补全） */
const t = props.t
const editor = props.editor
const disabled = computed(() => props.disabled)
const strategies = computed(() => props.strategies)

type Settings = Record<string, Value>

/** 「根据提升指南选择秘境」哨兵：须与 BetterGI AutoDomainTask 常量逐字一致。 */
const GUIDE = '根据提升指南选择秘境'

const sections = computed<DragonSettingSection[]>(
  () => {
    const all = builtinGroupSettingSections(props.group)
    const omitted = new Set(props.omitSections || [])
    return omitted.size ? all.filter(section => !omitted.has(section.title)) : all
  }
)
const ADVANCED_COPY_SCOPES: Record<string, 'domain' | 'leyline' | 'boss' | 'stygian'> = {
  自动秘境: 'domain',
  自动地脉花: 'leyline',
  自动首领讨伐: 'boss',
  自动幽境危战: 'stygian',
} as const
const advancedCopyScope = computed(() => ADVANCED_COPY_SCOPES[props.group])
const activeTab = ref('')
watch(
  sections,
  next => {
    activeTab.value = next[0]?.title ?? ''
  },
  { immediate: true }
)

// 草稿 → 400ms 防抖落库 → 脏检查 → 串行提交。
// 页面级传入 settings 时状态由页面持有（切行/放大切换不丢草稿）；否则本组件自建一份。
const local = props.settings ? null : useGroupSettings(editor, {
  group: () => props.group,
  instance: () => props.instance,
  sections: () => sections.value,
})
const settings = (props.settings ?? local) as GroupSettingsApi
const data = settings.store
const loading = settings.loading
const loadError = settings.loadError

// 自建状态时自己负责读；页面级状态下由页面在切行时驱动 read()
watch(
  [() => props.instance, () => props.group, props.editor.panel.configRevision],
  () => {
    if (props.settings) return
    void settings.read()
  },
  { immediate: true }
)

// ── 首领讨伐「成功领奖次数限制」：当前累计（MAS 状态）+ 清空 ──────────────
const isBossGroup = computed(() => props.group === '自动首领讨伐')
const specifyRunCount = computed(() =>
  Boolean(data.value.dragon?.AutoBossSpecifyRunCount)
)
const showBossClaim = computed(() => isBossGroup.value && specifyRunCount.value)
const bossClaimCount = ref(0)
const bossClaimLoading = ref(false)
let bossClaimVersion = 0

async function loadBossClaim(): Promise<void> {
  if (!showBossClaim.value) {
    bossClaimCount.value = 0
    return
  }
  const version = ++bossClaimVersion
  const instance = props.instance
  bossClaimLoading.value = true
  try {
    const result = await editor.get<{ count: number }>('one-dragon/boss-claim-count', {
      groupName: instance,
    })
    if (version === bossClaimVersion && instance === props.instance) {
      bossClaimCount.value = Number(result?.count ?? 0)
    }
  } catch (cause) {
    if (version === bossClaimVersion) editor.report(cause)
  } finally {
    if (version === bossClaimVersion) bossClaimLoading.value = false
  }
}

async function resetBossClaim(): Promise<void> {
  try {
    await editor.post('one-dragon/boss-claim-count/reset', {
      groupName: props.instance,
    })
    bossClaimCount.value = 0
  } catch (cause) {
    editor.report(cause)
  }
}

watch(
  [
    () => props.instance,
    () => props.group,
    () => props.editor.panel.configRevision,
    specifyRunCount,
  ],
  () => {
    void loadBossClaim()
  },
  { immediate: true }
)

function fieldValue(field: DragonSettingField): Value | undefined {
  const value = data.value[field.source ?? 'dragon']?.[field.key]
  if (
    field.type === 'select' &&
    value === '0' &&
    field.options?.some(option => option.value === '') &&
    !field.options.some(option => option.value === '0')
  )
    return ''
  return value
}

function locked(field: DragonSettingField): boolean {
  if (field.enabledWhen?.length) {
    const source = data.value[field.source ?? 'dragon']
    return !field.enabledWhen.every(condition => {
      const actual = source?.[condition.key]
      // 下拉/输入控件写回的数字可能是字符串形态（如偏好 "0"），与后端回显的 int 0 语义相同。
      return actual === condition.equals || String(actual) === String(condition.equals)
    })
  }
  if (!field.masterKey) return false
  const master = data.value[field.source ?? 'dragon']?.[field.masterKey] ?? ''
  return (master === field.masterValue) === !!field.masterInvert
}

/** 周表/每日段的整段启用开关（invert 时界面语义与存储值相反）。 */
function sectionEnabled(section: DragonSettingSection): boolean {
  const field = section.enableField
  if (!field) return true
  const raw = Boolean(fieldValue(field))
  return field.invert ? !raw : raw
}

function toggleSection(section: DragonSettingSection, checked: boolean) {
  const field = section.enableField
  if (!field) return
  write(field, field.invert ? !checked : checked)
}

/** 首领候选：存名字、显示「名-地区」（与 BGI AutoBossName 语义一致）。 */
const bossOptions = computed<Option[]>(() =>
  props.bosses.map(item => ({
    value: item.name,
    label: t([item.name, item.region].filter(Boolean).join('-')),
  }))
)

function options(field: DragonSettingField): Option[] {
  if (field.type === 'strategy') return props.strategies
  if (field.type === 'boss') return bossOptions.value
  return field.options ?? []
}

const weeklyField = (
  key: string,
  label: string,
  type: DragonSettingField['type'],
  extra: Partial<DragonSettingField> = {}
) =>
  ({ key, label, type, ...extra }) as DragonSettingField

/** 购买日期与商品组合控件整体写回原生位置编码数组。 */
const purchaseField: DragonSettingField = {
  key: 'SecretTreasureObjects',
  label: '',
  type: 'multi',
}

/** 周表列定义：执行列只在有 runKey 的行存在时出现（default 行没有执行开关）。 */
function weeklyColumns(section: DragonSettingSection) {
  const columns = [
    { key: 'label', title: '', width: 76 },
    { key: 'party', title: t('bettergiColParty'), width: 168 },
    { key: 'strategy', title: t('bettergiColStrategy'), width: 184 },
    { key: 'domain', title: t('bettergiColDomain'), width: 220 },
    { key: 'reward', title: t('bettergiColReward'), width: 152 },
  ]
  if ((section.weeklyRows ?? []).some(row => row.runKey)) {
    columns.push({ key: 'run', title: t('bettergiColRun'), width: 84 })
  }
  return columns
}

/** 清空周表：队伍 / 策略 / 秘境 / 奖励归位（不动每日或每周的启用开关）。 */
function clearWeeklyTable(section: DragonSettingSection) {
  for (const row of section.weeklyRows ?? []) {
    write(weeklyField(row.partyKey, '', 'text'), '')
    write(weeklyField(row.strategyKey, '', 'strategy'), '')
    write(weeklyField(row.domainKey, '', 'select'), '')
    write(weeklyField(row.rewardKey, '', 'select'), '0', { [row.rewardNameKey]: '' })
  }
}

/**
 * 「按行给字段」的表（地脉花的每日/每周）：行内字段的 key 每行都不同
 * （LeyLineMondayTeam / LeyLineTuesdayTeam…），但 **label 相同**，所以列按 label 归并，
 * 单元格再用 label 从该行取字段。缺列的行（默认行没有「执行」）自然留空。
 */
type FieldTableRow = { uid: string; label: string; fields: Record<string, DragonSettingField> }
type FieldTableColumn = { key: string; title: string; type: DragonSettingField['type']; width: number }

function fieldTableRows(section: DragonSettingSection): FieldTableRow[] {
  const rows =
    section.weeklyFieldRows ?? (section.dailyFieldRow ? [section.dailyFieldRow] : [])
  return rows.map(row => ({
    uid: row.uid,
    label: row.label,
    fields: Object.fromEntries(row.fields.map(field => [field.label, field])),
  }))
}

/** 列＝行标签 + 各行字段 label 的并集（执行列固定放最后）。 */
function fieldTableColumns(section: DragonSettingSection): FieldTableColumn[] {
  const labelColumn: FieldTableColumn = { key: '__label', title: '', type: 'text', width: 76 }
  const columns: FieldTableColumn[] = []
  const seen = new Set<string>()
  for (const row of fieldTableRows(section)) {
    for (const field of Object.values(row.fields)) {
      if (seen.has(field.label)) continue
      seen.add(field.label)
      columns.push({
        key: field.label,
        title: t(field.label),
        type: field.type,
        width: field.type === 'bool' ? 84 : field.type === 'text' ? 168 : 184,
      })
    }
  }
  return [
    labelColumn,
    ...columns.filter(column => column.type !== 'bool'),
    ...columns.filter(column => column.type === 'bool'),
  ]
}

/** 清空「每周地脉花」表：清非开关字段，保留执行开关（与 v5.10.0-beta.1 同口径）。 */
function clearWeeklyFields(section: DragonSettingSection) {
  for (const row of section.weeklyFieldRows ?? []) {
    for (const field of row.fields) {
      if (field.type === 'bool') continue
      write(field, '')
    }
  }
}

// ---- 策略 / 首领：只读字段 + 挑选项弹窗（对齐 v5.10.0-beta.1）----
const pickerOpen = ref(false)
const pickerField = ref<DragonSettingField | null>(null)
const bossRegion = ref('')

const pickerIsBoss = computed(() => pickerField.value?.type === 'boss')
const pickerCurrent = computed(() =>
  pickerField.value ? String(fieldValue(pickerField.value) ?? '') : ''
)
const bossRegions = computed(() => [...new Set(props.bosses.map(item => item.region))])
const bossesInRegion = computed(() =>
  props.bosses
    .filter(item => !bossRegion.value || item.region === bossRegion.value)
    .map(item => ({
      value: item.name,
      label: t([item.name, item.region].filter(Boolean).join('-')),
    }))
)

function openPicker(field: DragonSettingField) {
  // 策略选择与顶部「通用战斗策略」共用页面上的那个弹窗（v5.10.0-beta.1 同口径）
  if (field.type === 'strategy' && props.onPickStrategy) {
    props.onPickStrategy(field)
    return
  }
  pickerField.value = field
  bossRegion.value =
    props.bosses.find(item => item.name === String(fieldValue(field) ?? ''))?.region ?? ''
  pickerOpen.value = true
}

function confirmPicker(value: string) {
  if (pickerField.value) write(pickerField.value, value)
  pickerOpen.value = false
}

// ---- 秘境：三级挑选（地区 → 秘境-类型 → 奖励物品）----
const domainOpen = ref(false)
const domainRow = ref<WeeklyDomainTableRow | null>(null)
const domainGuide = ref(false)
const domainRegion = ref('')
const domainPick = ref('')
/** 奖励选择：下标=具体奖励；'inherit'=继承；'confirm'=旧值待确认；null=默认。 */
const rewardPick = ref<number | 'inherit' | 'confirm' | null>(null)
/** 弹窗里用户是否明确点选了秘境/奖励；仅预填和直接确定不算修改。 */
const domainPicked = ref(false)
const rewardPicked = ref(false)
const rewardResetByDomain = ref(false)
const pickerDomain = ref('')
const pickerInitialReward = ref('')

/** 秘境类型 → 词表键（与 BGI DomainType 同口径）。 */
const DOMAIN_CATEGORY_LABELS: Record<string, string> = {
  MasteryDomain: 'bettergiDomainCategoryMastery',
  ForgeryDomain: 'bettergiDomainCategoryForgery',
  BlessDomain: 'bettergiDomainCategoryBless',
}

const domainRegions = computed(() => [...new Set(props.domains.map(item => item.region))])
const pickerDomains = computed(() =>
  props.domains.filter(item => item.region === domainRegion.value)
)
const pickedDomain = computed(() => props.domains.find(item => item.name === domainPick.value))
const pickerRewards = computed(() => pickedDomain.value?.rewards ?? [])
const pickedArtifact = computed(() => pickedDomain.value?.category === 'BlessDomain')

const categoryLabel = (category: string): string => {
  const key = DOMAIN_CATEGORY_LABELS[category]
  return key ? t(key) : ''
}

/** 秘境列的展示文本：指南哨兵 / `名称 · 地区` / 空。 */
function domainDisplay(row: WeeklyDomainTableRow): string {
  const name = String(domainValue(row) ?? '').trim()
  if (!name) return ''
  if (name === GUIDE) return t('bettergiDomainPickerGuide')
  const hit = props.domains.find(item => item.name === name)
  return hit ? [domainNameLabel(t, hit.name), t(hit.region)].filter(Boolean).join(' · ') : domainNameLabel(t, name)
}

function openDomainPicker(row: WeeklyDomainTableRow) {
  domainRow.value = row
  const current = effectiveDomainValue(row)
  const stored = rewardChoice(row)
  const hit = props.domains.find(item => item.name === current)
  domainGuide.value = current === GUIDE
  domainRegion.value = hit?.region ?? domainRegions.value[0] ?? ''
  domainPick.value = hit?.name ?? ''
  pickerDomain.value = current
  pickerInitialReward.value = stored
  domainPicked.value = false
  rewardPicked.value = false
  rewardResetByDomain.value = false
  rewardPick.value = rewardPickFor(stored)
  domainOpen.value = true
}

function rewardPickFor(choice: string): number | 'inherit' | 'confirm' | null {
  if (!choice && domainRow.value?.rewardInheritable) return 'inherit'
  if (choice === REWARD_NEEDS_CONFIRM) return 'confirm'
  if (!choice || choice === '0') return null
  const index = pickerRewards.value.indexOf(choice)
  return index >= 0 ? index : null
}

function chooseReward(value: number | 'inherit' | null) {
  rewardPick.value = value
  rewardPicked.value = true
}

function selectRegion(region: string) {
  domainGuide.value = false
  domainRegion.value = region
  domainPick.value = ''
}

function selectDomain(name: string) {
  domainGuide.value = false
  domainPick.value = name
  domainPicked.value = true
  if (name === pickerDomain.value) return
  // 换了秘境，原奖励不再适用：按“明确不指定奖励”处理；仅改奖励不会走这里。
  pickerDomain.value = name
  rewardPicked.value = false
  rewardResetByDomain.value = true
  rewardPick.value = null
}

function selectGuideDomain() {
  domainGuide.value = true
  domainPick.value = ''
  pickerDomain.value = GUIDE
  domainPicked.value = true
  rewardPicked.value = false
  rewardResetByDomain.value = true
  rewardPick.value = null
}

function confirmDomain() {
  const row = domainRow.value
  domainOpen.value = false
  if (!row) return
  const field = weeklyField(row.domainKey, '', 'select')
  if (domainGuide.value) {
    if (!domainPicked.value && !rewardPicked.value && !rewardResetByDomain.value) return
    writeRelated(field, GUIDE, { [row.rewardKey]: '0', [row.rewardNameKey]: '' })
    return
  }
  if (!domainPick.value) return
  if (!domainPicked.value && !rewardPicked.value && !rewardResetByDomain.value) return
  const writeReward = rewardPicked.value || rewardResetByDomain.value
  let reward = ''
  let ordinal = '0'
  const pick = rewardPick.value
  if (!pickedArtifact.value && pick === 'inherit') {
    ordinal = ''
  } else if (!pickedArtifact.value && typeof pick === 'number') {
    reward = pickerRewards.value[pick] ?? ''
    ordinal = reward ? String(pickerRewards.value.indexOf(reward) + 1) : '0'
  }
  if (domainPicked.value) {
    if (writeReward) {
      writeRelated(field, domainPick.value, {
        [row.rewardKey]: ordinal,
        [row.rewardNameKey]: reward,
      })
    } else {
      // 明确点了与当前生效值同名的秘境，也要固定下来，但不碰原有奖励状态。
      write(field, domainPick.value)
    }
  } else if (writeReward) {
    // 只改奖励：保持当天的秘境继承，不把 DomainName 从空写成显式值。
    writeRelated(weeklyField(row.rewardKey, '', 'select'), ordinal, {
      [row.rewardNameKey]: reward,
    })
  }
}

function clearDomainValue(row: WeeklyDomainTableRow) {
  writeRelated(weeklyField(row.domainKey, '', 'select'), '', {
    [row.rewardKey]: '0',
    [row.rewardNameKey]: '',
  })
}

function clearDomain() {
  domainOpen.value = false
  if (domainRow.value) clearDomainValue(domainRow.value)
}

const domainValue = (row: WeeklyDomainTableRow): Value | undefined =>
  data.value.dragon?.[row.domainKey]
/** 当天的实际生效秘境：周表日行留空时继承默认行（步骤级 DomainName）。 */
const effectiveDomainValue = (row: WeeklyDomainTableRow): string => {
  const direct = String(domainValue(row) ?? '').trim()
  if (direct) return direct
  return row.rewardInheritable
    ? String(data.value.dragon?.DomainName ?? '').trim()
    : ''
}
const domainHit = (row: WeeklyDomainTableRow) =>
  props.domains.find(item => item.name === effectiveDomainValue(row))
const isArtifactDomain = (row: WeeklyDomainTableRow): boolean =>
  domainHit(row)?.category === 'BlessDomain'

/** 当前规范奖励名称；旧版只有数字时由后端回显为名称或待确认占用值。 */
function rewardChoice(row: WeeklyDomainTableRow): string {
  const name = data.value.dragon?.[row.rewardNameKey]
  if (typeof name === 'string' && name) return name
  if (row.rewardInheritable) {
    const stored = data.value.dragon?.[row.rewardKey]
    if (stored == null || String(stored).trim() === '') return ''
  }
  return '0'
}

function rewards(row: WeeklyDomainTableRow): Option[] {
  const items = domainHit(row)?.rewards
  const defaults = row.rewardInheritable
    ? [
        { value: '', label: t('bettergiDomainRewardInherit') },
        { value: '0', label: t('bettergiDomainRewardExplicitDefault') },
      ]
    : [{ value: '0', label: t('defaultValue') }]
  return [
    ...defaults,
    ...(rewardChoice(row) === REWARD_NEEDS_CONFIRM
      ? [{ value: REWARD_NEEDS_CONFIRM, label: t('bettergiDomainRewardNeedsConfirm') }]
      : []),
    ...(items ?? []).map(label => ({
      value: label,
      label: domainRewardLabel(t, label),
    })),
  ]
}

/** 奖励下拉保存名称；BGI 序号由它在规范化目录中的位置派生。 */
function changeReward(row: WeeklyDomainTableRow, value: unknown): void {
  const ordered = domainHit(row)?.rewards ?? []
  const update = rewardSelectionUpdate(value, ordered, row.rewardInheritable === true)
  if (!update) return
  write(weeklyField(row.rewardKey, '', 'select'), update.ordinal, {
    [row.rewardNameKey]: update.name,
  })
}

/** 奖励列可编辑：已选秘境、非提升指南、非圣遗物本。 */
function rewardEnabled(row: WeeklyDomainTableRow): boolean {
  const name = effectiveDomainValue(row)
  if (!name || name === GUIDE) return false
  return !isArtifactDomain(row)
}

function write(field: DragonSettingField, value: Value, related: Settings = {}) {
  settings.update(field, value, related)
}

/** 命名策略只覆盖当前任务高级页里显式存在的字段，并打开共享默认总开关。 */
function copyNamedStrategyToAdvanced(values: Record<string, Value>) {
  const section = sections.value.find(candidate => candidate.title === AUTOFIGHT_ADVANCED_TITLE)
  if (!section) return
  for (const field of section.fields) {
    if (Object.prototype.hasOwnProperty.call(values, field.key)) {
      settings.update(field, values[field.key])
    }
  }
}

function writeRelated(field: DragonSettingField, value: Value, related: Settings) {
  write(field, value, related)
}

/** 服务端写入后刷新编辑器上下文（战斗 4 项会同步 plan 步骤）。 */
async function refresh() {
  await settings.read()
  await reloadContext()
}
</script>

<template>
  <div class="bettergi-settings-pane" :class="{ 'bettergi-settings-pane-embedded': embedded }">
    <a-spin :spinning="loading" size="small">
      <a-alert v-if="loadError" type="error" show-icon :message="loadError">
        <template #action>
          <a-button size="small" @click="refresh">
            <template #icon><ReloadOutlined /></template>
            {{ t('reload') }}
          </a-button>
        </template>
      </a-alert>

      <NoData v-else-if="!sections.length" :description="t('bettergiGroupSettingsNone')" />

      <!-- 六项标签在窄面板中默认 32px 间距会溢出并滚走首项，收紧间距保证顺序始终完整可见。 -->
      <a-tabs v-else v-model:activeKey="activeTab" class="bettergi-settings-tabs" :tab-bar-gutter="8">
        <!-- 放大与标签页共用一行，固定在标签栏最右；放大弹窗内不再显示。 -->
        <template #rightExtra>
          <a-button v-if="!embedded" size="small" :disabled="disabled || !sections.length" @click="emit('zoom')">
            <template #icon><FullscreenOutlined /></template>
            {{ t('bettergiGroupSettingsZoom') }}
          </a-button>
        </template>
        <a-tab-pane v-for="section in sections" :key="section.title" :tab="t(section.title)">
          <a-alert
            v-if="section.title === AUTOFIGHT_ADVANCED_TITLE"
            class="bettergi-autofight-notice"
            type="info"
            show-icon
            :message="t('bettergiAutoFightSharedNotice')"
          />
          <!-- 每周秘境 / 每日秘境：周表（默认 + 周一~周日），列对齐的表格 -->
          <div v-if="section.kind === 'weekly-table'" class="bettergi-weekly-wrap">
            <div class="bettergi-weekly-top">
              <a-switch
                :checked="sectionEnabled(section)"
                :disabled="disabled"
                @change="(checked: boolean) => toggleSection(section, checked)"
              />
              <span class="bettergi-weekly-label">{{ t(section.enableField?.label ?? '') }}</span>
              <a-tooltip v-if="section.enableField?.help" :title="t(section.enableField.help)">
                <QuestionCircleOutlined class="bettergi-help-icon" />
              </a-tooltip>
              <ConfirmActionButton
                size="small"
                :title="t('bettergiWeeklyClear')"
                :description="t('bettergiWeeklyClearConfirm')"
                :ok-text="t('confirm')"
                :cancel-text="t('cancel')"
                :disabled="disabled || !sectionEnabled(section)"
                :confirm="() => clearWeeklyTable(section)"
              >
                {{ t('bettergiWeeklyClear') }}
              </ConfirmActionButton>
            </div>

            <a-table
              class="bettergi-weekly-table"
              size="small"
              :columns="weeklyColumns(section)"
              :data-source="section.weeklyRows ?? []"
              :pagination="false"
              row-key="uid"
              :scroll="{ x: 760 }"
            >
              <template #bodyCell="{ column, record }">
                <span v-if="column.key === 'label'" class="bettergi-weekly-row-label">
                  {{ t(record.label) }}
                </span>
                <SettingInput
                  v-else-if="column.key === 'party'"
                  hide-label
                  :editor="editor"
                  :field="weeklyField(record.partyKey, 'bettergiColParty', 'text')"
                  :value="data.dragon?.[record.partyKey]"
                  :disabled="disabled || !sectionEnabled(section)"
                  @change="write(weeklyField(record.partyKey, '', 'text'), $event)"
                />
                <SettingsField
                  v-else-if="column.key === 'strategy'"
                  hide-label
                  :editor="editor"
                  :field="weeklyField(record.strategyKey, 'bettergiColStrategy', 'strategy')"
                  :value="data.dragon?.[record.strategyKey]"
                  :options="strategies"
                  :disabled="disabled || !sectionEnabled(section)"
                  @change="write(weeklyField(record.strategyKey, '', 'strategy'), $event)"
                  @pick="openPicker(weeklyField(record.strategyKey, '', 'strategy'))"
                />
                <SettingsPicker
                  v-else-if="column.key === 'domain'"
                  hide-label
                  :editor="editor"
                  :field="weeklyField(record.domainKey, 'bettergiColDomain', 'select')"
                  :value="domainDisplay(record)"
                  :disabled="disabled || !sectionEnabled(section)"
                  @pick="openDomainPicker(record)"
                  @clear="clearDomainValue(record)"
                />
                <SettingInput
                  v-else-if="column.key === 'reward'"
                  hide-label
                  :editor="editor"
                  :field="
                    weeklyField(record.rewardKey, 'bettergiColReward', 'select', {
                      ownDefault: true,
                    })
                  "
                  :value="rewardChoice(record)"
                  :options="rewards(record)"
                  :disabled="disabled || !sectionEnabled(section) || !rewardEnabled(record)"
                  @change="changeReward(record, $event)"
                />
                <a-switch
                  v-else-if="column.key === 'run' && record.runKey"
                  :checked="data.dragon?.[record.runKey] ?? true"
                  :disabled="disabled || !sectionEnabled(section)"
                  @change="
                    (checked: boolean) =>
                      write(weeklyField(record.runKey, '', 'bool'), checked)
                  "
                />
              </template>
            </a-table>
          </div>

          <!-- 每日地脉花 / 每周地脉花：顶部开关 + 好感队输入 + 行表 -->
          <div
            v-else-if="section.kind === 'weekly-field-table' || section.kind === 'daily-leyline'"
            class="bettergi-weekly-wrap"
          >
            <div class="bettergi-weekly-top">
              <a-switch
                :checked="sectionEnabled(section)"
                :disabled="disabled"
                @change="(checked: boolean) => toggleSection(section, checked)"
              />
              <span class="bettergi-weekly-label">{{ t(section.enableField?.label ?? '') }}</span>
              <a-tooltip v-if="section.enableField?.help" :title="t(section.enableField.help)">
                <QuestionCircleOutlined class="bettergi-help-icon" />
              </a-tooltip>
              <ConfirmActionButton
                v-if="section.kind === 'weekly-field-table'"
                size="small"
                :title="t('bettergiWeeklyClear')"
                :description="t('bettergiWeeklyClearConfirm')"
                :ok-text="t('confirm')"
                :cancel-text="t('cancel')"
                :disabled="disabled || !sectionEnabled(section)"
                :confirm="() => clearWeeklyFields(section)"
              >
                {{ t('bettergiWeeklyClear') }}
              </ConfirmActionButton>
            </div>
            <div v-if="section.fields.length" class="bettergi-weekly-fields">
              <SettingsField
                v-for="field in section.fields"
                :key="field.id || field.key"
                :editor="editor"
                :field="field"
                :value="fieldValue(field)"
                :options="options(field)"
                :disabled="disabled || !sectionEnabled(section) || locked(field)"
                @change="write(field, $event)"
              @pick="openPicker(field)"
              />
            </div>
            <a-table
              class="bettergi-weekly-table"
              size="small"
              :columns="fieldTableColumns(section)"
              :data-source="fieldTableRows(section)"
              :pagination="false"
              row-key="uid"
              :scroll="{ x: 720 }"
            >
              <template #bodyCell="{ column, record }">
                <span
                  v-if="column.key === '__label'"
                  class="bettergi-weekly-row-label"
                >{{ t(record.label) }}</span>
                <template v-else-if="record.fields[column.key]">
                  <a-switch
                    v-if="column.type === 'bool'"
                    :checked="!!fieldValue(record.fields[column.key])"
                    :disabled="disabled || !sectionEnabled(section)"
                    @change="
                      (checked: boolean) => write(record.fields[column.key], checked)
                    "
                  />
                  <SettingsField
                    v-else
                    hide-label
                    :editor="editor"
                    :field="record.fields[column.key]"
                    :value="fieldValue(record.fields[column.key])"
                    :options="options(record.fields[column.key])"
                    :disabled="disabled || !sectionEnabled(section)"
                    @change="write(record.fields[column.key], $event)"
                    @pick="openPicker(record.fields[column.key])"
                  />
                </template>
              </template>
            </a-table>
          </div>

          <!-- 尘歌壶：进壶方式仍用普通字段；购买配置是位置编码数组，由专用控件整体编解码 -->
          <div
            v-else-if="section.kind === 'serenitea-purchase'"
            class="bettergi-settings-fields"
          >
            <SettingsField
              v-for="field in section.fields"
              :key="field.id || field.key"
              :editor="editor"
              :field="field"
              :value="fieldValue(field)"
              :options="options(field)"
              :disabled="disabled || locked(field)"
              @change="write(field, $event)"
              @pick="openPicker(field)"
            />
            <SereniteaPotPurchase
              :editor="editor"
              :value="data.dragon?.SecretTreasureObjects"
              :disabled="disabled"
              @change="write(purchaseField, $event)"
            />
          </div>

          <!-- 普通分组：字段列表 -->
          <div v-else class="bettergi-settings-fields">
            <template v-if="section.title === AUTOFIGHT_ADVANCED_TITLE">
              <TaskAdvancedStrategyCopy
                v-if="advancedCopyScope"
                :editor="editor"
                :t="t"
                :scope="advancedCopyScope"
                target-enable-key="enabled"
                :disabled="disabled"
                @copy="copyNamedStrategyToAdvanced"
              />
              <template
                v-for="(block, index) in autoFightOptionBlocks(section.fields)"
                :key="block.key || `general-${index}`"
              >
                <div v-if="!block.key" class="bettergi-autofight-general">
                  <SettingsField
                    v-for="field in block.fields"
                    :key="field.id || field.key"
                    :editor="editor"
                    :field="field"
                    :value="fieldValue(field)"
                    :options="options(field)"
                    :disabled="disabled || locked(field)"
                    @change="write(field, $event)"
                    @pick="openPicker(field)"
                  />
                </div>
                <details v-else class="bettergi-autofight-option-group">
                  <summary class="bettergi-autofight-option-summary">
                    <span class="bettergi-autofight-option-heading">
                      <span class="bettergi-autofight-option-title">{{ t(block.title || '') }}</span>
                      <span
                        v-if="block.description"
                        class="bettergi-autofight-option-description"
                      >{{ t(block.description) }}</span>
                    </span>
                  </summary>
                  <div class="bettergi-autofight-option-body">
                    <SettingsField
                      v-for="field in block.fields"
                      :key="field.id || field.key"
                      :editor="editor"
                      :field="field"
                      :value="fieldValue(field)"
                      :options="options(field)"
                      :disabled="disabled || locked(field)"
                      @change="write(field, $event)"
                      @pick="openPicker(field)"
                    />
                  </div>
                </details>
              </template>
            </template>
            <template v-else>
              <SettingsField
                v-for="field in section.fields"
                :key="field.id || field.key"
                :editor="editor"
                :field="field"
                :value="fieldValue(field)"
                :options="options(field)"
                :disabled="disabled || locked(field)"
                @change="write(field, $event)"
                @pick="openPicker(field)"
              />
            </template>
          </div>
          <div
            v-if="isBossGroup && section.title === '次数与树脂' && specifyRunCount"
            class="bettergi-boss-claim"
          >
            <span class="bettergi-boss-claim-text">
              {{ t('bettergiBossClaimCurrent') }}
              <b>{{ bossClaimLoading ? '…' : bossClaimCount }}</b>
              {{ t('bettergiBossClaimTail') }}
            </span>
            <ConfirmActionButton
              size="small"
              :title="t('bettergiBossClaimReset')"
              :description="t('bettergiBossClaimResetConfirm')"
              :ok-text="t('confirm')"
              :cancel-text="t('cancel')"
              :disabled="disabled"
              :confirm="resetBossClaim"
            >
              {{ t('bettergiBossClaimReset') }}
            </ConfirmActionButton>
          </div>
        </a-tab-pane>
      </a-tabs>
    </a-spin>

    <!-- 策略 / 首领挑选项：只读字段点开后弹出（与 v5.10.0-beta.1 同口径） -->
    <a-modal
      :get-container="pluginPopupContainer"
      v-model:open="pickerOpen"
      :title="pickerIsBoss ? t('bettergiPickerBoss') : t('bettergiBattleStrategy')"
      :footer="null"
      :width="pickerIsBoss ? 720 : 560"
      :z-index="1100"
    >
      <div v-if="pickerIsBoss" class="bgi-picker-columns">
        <div class="bgi-picker-col">
          <a-button
            v-for="region in bossRegions"
            :key="region"
            type="text"
            block
            class="bgi-picker-item"
            :class="{ active: bossRegion === region }"
            @click="bossRegion = region"
          >
            {{ t(region) }}
          </a-button>
        </div>
        <div class="bgi-picker-col">
          <a-button
            v-for="item in bossesInRegion"
            :key="item.value"
            type="text"
            block
            class="bgi-picker-item"
            :class="{ active: pickerCurrent === item.value }"
            @click="confirmPicker(item.value)"
          >
            {{ item.label }}
          </a-button>
          <NoData v-if="!bossesInRegion.length" :description="t('bettergiPickerSelectRegion')" />
        </div>
      </div>
      <div v-else-if="strategies.length" class="bgi-picker-list">
        <a-button
          v-for="item in strategies"
          :key="item.value"
          type="text"
          block
          class="bgi-picker-item"
          :class="{ active: pickerCurrent === item.value }"
          @click="confirmPicker(item.value)"
        >
          {{ item.label }}
        </a-button>
      </div>
      <NoData v-else :description="t('bettergiPickerSelectStrategy')" />
    </a-modal>

    <!-- 秘境挑选项：地区 → 秘境-类型 → 奖励物品 -->
    <a-modal
      :get-container="pluginPopupContainer"
      v-model:open="domainOpen"
      :title="t('bettergiDomainPickerTitle')"
      :width="860"
      :z-index="1100"
      :ok-text="t('bettergiDomainPickerOk')"
      :cancel-text="t('cancel')"
      @ok="confirmDomain"
    >
      <div class="bgi-picker-columns">
        <div class="bgi-picker-col">
          <a-button
            type="text"
            block
            class="bgi-picker-item"
            :class="{ active: domainGuide }"
            @click="selectGuideDomain"
          >
            {{ t('bettergiDomainPickerGuide') }}
          </a-button>
          <a-button
            v-for="region in domainRegions"
            :key="region"
            type="text"
            block
            class="bgi-picker-item"
            :class="{ active: !domainGuide && domainRegion === region }"
            @click="selectRegion(region)"
          >
            {{ t(region) }}
          </a-button>
        </div>
        <div class="bgi-picker-col">
          <template v-if="!domainGuide">
            <a-button
              v-for="item in pickerDomains"
              :key="item.name"
              type="text"
              block
              class="bgi-picker-item"
              :class="{ active: domainPick === item.name }"
              @click="selectDomain(item.name)"
            >
              <span>{{ domainNameLabel(t, item.name) }}</span>
              <span v-if="categoryLabel(item.category)" class="bgi-picker-muted">
                {{ categoryLabel(item.category) }}
              </span>
            </a-button>
            <NoData v-if="!pickerDomains.length" :description="t('bettergiPickerSelectRegion')" />
          </template>
          <NoData v-else :description="t('bettergiDomainPickerGuide')" />
        </div>
        <div class="bgi-picker-col">
          <template v-if="pickedArtifact">
            <NoData :description="t('bettergiDomainPickerNone')" />
          </template>
          <template v-else-if="pickerRewards.length">
            <a-button
              v-if="domainRow?.rewardInheritable"
              type="text"
              block
              class="bgi-picker-item"
              :class="{ active: rewardPick === 'inherit' }"
              @click="chooseReward('inherit')"
            >
              {{ t('bettergiDomainRewardInherit') }}
            </a-button>
            <a-button
              v-if="pickerInitialReward === REWARD_NEEDS_CONFIRM"
              type="text"
              block
              class="bgi-picker-item"
              :class="{ active: rewardPick === 'confirm' }"
            >
              {{ t('bettergiDomainRewardNeedsConfirm') }}
            </a-button>
            <a-button
              type="text"
              block
              class="bgi-picker-item"
              :class="{ active: rewardPick == null }"
              @click="chooseReward(null)"
            >
              {{
                t(
                  domainRow?.rewardInheritable
                    ? 'bettergiDomainRewardExplicitDefault'
                    : 'defaultValue'
                )
              }}
            </a-button>
            <a-button
              v-for="(reward, index) in pickerRewards"
              :key="reward"
              type="text"
              block
              class="bgi-picker-item"
              :class="{ active: rewardPick === index }"
              @click="chooseReward(index)"
            >
              {{ domainRewardLabel(t, reward) }}
            </a-button>
          </template>
          <NoData v-else :description="t('bettergiPickerSelectDomain')" />
        </div>
      </div>
      <template #footer>
        <a-space>
          <a-button danger :disabled="!domainPick && !domainGuide" @click="clearDomain">
            {{ t('bettergiDomainPickerClear') }}
          </a-button>
          <a-button @click="domainOpen = false">{{ t('cancel') }}</a-button>
          <a-button type="primary" @click="confirmDomain">
            {{ t('bettergiDomainPickerOk') }}
          </a-button>
        </a-space>
      </template>
    </a-modal>
  </div>
</template>

<style scoped>
.bettergi-settings-pane {
  width: 100%;
}

.bettergi-settings-tabs :deep(.ant-tabs-nav) {
  margin-bottom: 10px;
}

.bettergi-settings-fields {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.bettergi-boss-claim {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  padding: 10px 12px;
  border: 1px solid rgba(128, 128, 128, 0.24);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.5;
}

.bettergi-boss-claim-text {
  color: rgba(128, 128, 128, 0.95);
}

.bettergi-weekly-wrap {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.bettergi-weekly-top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.bettergi-weekly-label {
  font-weight: 600;
}

.bettergi-weekly-fields {
  display: flex;
  flex-direction: column;
  gap: 12px;
  /* 地脉花的「好感队」是单行输入，铺满整行太散，收窄到一列宽 */
  max-width: 420px;
}

.bettergi-weekly-row-label {
  display: inline-block;
  font-weight: 600;
  color: var(--ant-color-text);
}

/* 周表：列头由 a-table 提供，单元格里不再渲染 label，压掉表单项的下边距 */
.bettergi-weekly-table :deep(.ant-form-item) {
  margin-bottom: 0;
}

.bettergi-weekly-table :deep(.ant-table-cell) {
  padding: 6px 8px;
  vertical-align: middle;
}

.bettergi-weekly-table :deep(.ant-select),
.bettergi-weekly-table :deep(.ant-input),
.bettergi-weekly-table :deep(.ant-input-number) {
  width: 100%;
}

.bettergi-weekly-clear {
  margin-left: auto;
}

.bettergi-settings-pane :deep(.bgi-picker-hit) {
  cursor: pointer;
}

.bettergi-settings-pane :deep(.bgi-picker-input) {
  cursor: pointer;
}

.bettergi-settings-pane :deep(.bgi-picker-input input),
.bettergi-settings-pane :deep(.bgi-picker-input .ant-input-suffix) {
  cursor: pointer;
}

.bettergi-settings-pane :deep(.bgi-picker-clear) {
  color: var(--ant-color-text-tertiary);
}

.bettergi-settings-pane :deep(.bgi-picker-clear:hover) {
  color: var(--ant-color-text);
}

.bettergi-settings-pane :deep(.bgi-picker-arrow) {
  color: var(--ant-color-text-quaternary);
}
.bettergi-help-icon {
  color: var(--ant-color-text-tertiary);
  cursor: help;
}
</style>
