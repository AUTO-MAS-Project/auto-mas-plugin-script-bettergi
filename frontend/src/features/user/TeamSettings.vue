<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import draggable from 'vuedraggable'
import {
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  FolderOpenOutlined,
  FullscreenOutlined,
  HolderOutlined,
  LockOutlined,
  MoreOutlined,
  PlusOutlined,
  SettingOutlined,
} from '@ant-design/icons-vue'
import { SectionCard, SwitchTile } from '@auto-mas/ui'
import type { UserActions } from './userActions'
import type { Boss, Domain, Option } from '../../shared/api'
import { type Value } from '../../shared/operations'
import { saveTaskFields } from '../../shared/taskFields'
import {
  defaultTeamFieldPatch,
  defaultTeamName,
  defaultTeamStrategy,
  nextTeamCopyName,
} from '../../shared/teamDefaults'
import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  advancedStrategyLabel,
  effectiveAdvancedStrategyName,
  normalizeAdvancedStrategies,
  type AdvancedStrategy,
  type AdvancedStrategySavePayload,
} from '../../shared/advancedStrategies'
import { teamSceneTone, type TeamSceneTone } from '../../shared/teamScenes'
import {
  type DragonSettingField,
  LEY_LINE_COUNTRY_OPTIONS,
  LEY_LINE_TYPE_OPTIONS,
} from '../../shared/groupSettingsSchema'
import { move, parseList } from '../../shared/queue'
import type { OpenTarget } from './useCatalogs'
import SettingInput from './SettingInput.vue'
import { usePopupContainer } from '../../shared/popup'
import { domainNameLabel, domainRewardLabel } from '../../shared/domainLabels'
import SettingsPicker from './SettingsPicker.vue'
import StrategyPickerModal from './StrategyPickerModal.vue'
import TeamAdvancedStrategyModal from './TeamAdvancedStrategyModal.vue'
import { useTeamNarrowModePreference } from './useNarrowMode'

const pluginPopupContainer = usePopupContainer()
/** 队伍配置表格放大：同一份 DOM 原位固定为浮层，不复制表格状态/编辑器实例。 */
const teamZoomOpen = ref(false)
/** 队伍卡片独立偏好：不与流程列表共用开关或本地记录。 */
const teamNarrowMode = useTeamNarrowModePreference()
function setTeamNarrowMode(value: unknown) {
  teamNarrowMode.value = Boolean(value)
}
/** 卡片拖拽结束后瞬时不把收尾点击当成“打开编辑”。 */
const cardDragging = ref(false)
let suppressCardClickAfterDrag = false
let cardDragClickTimer: ReturnType<typeof setTimeout> | undefined

function beginCardDrag() {
  if (cardDragClickTimer) {
    clearTimeout(cardDragClickTimer)
    cardDragClickTimer = undefined
  }
  suppressCardClickAfterDrag = false
  cardDragging.value = true
}

onBeforeUnmount(() => {
  if (cardDragClickTimer) clearTimeout(cardDragClickTimer)
})

type Scene = 'domain' | 'leyline' | 'boss'
type Condition = Record<string, string>
type Team = {
  name: string
  strategy: string
  advancedStrategy: string
  note: string
  enabled: boolean
  scenes: Record<Scene, Condition[]>
}

/**
 * 队伍配置：位于「任务配置」下方，胶囊开关控制启停；
 * 开启后按「战斗场景」为战斗任务选队（对齐 v5.10.0-beta.1 `BettergiTeamSettings.vue`）。
 */
const props = defineProps<{
  editor: UserActions
  strategies: Option[]
  domains: Domain[]
  /** 自动首领讨伐的候选首领（后端扫描 BGI 路径资产得出，新增首领无需改前端） */
  bosses: Boss[]
  disabled: boolean
  t: (key: string, params?: Record<string, string | number>) => string
  /** 打开 BetterGI 目录（「打开策略目录」用；缺省时不渲染该按钮） */
  openTarget?: (key: OpenTarget) => void
}>()

const { runOperation } = props.editor
const config = props.editor.values
/** 模板内直接调用（词表前缀由页面翻译函数补全） */
const t = props.t
const editor = props.editor
const disabled = computed(() => props.disabled)

const oneDragon = computed(() => config.value.one_dragon ?? {})
const rows = computed(() => parseList<Team>(oneDragon.value.teams))
/** 默认项是虚拟固定行：不落入 teams 数组，因此拖拽/删除索引永远只针对自定义行。 */
const DEFAULT_ROW = -1
const generalTeamName = computed(() => defaultTeamName(oneDragon.value.party_name))
/** 与顶部通用策略同口径：原生空值回显候选首项「根据队伍自动选择」。 */
const generalStrategyValue = computed(() =>
  defaultTeamStrategy(oneDragon.value.auto_boss_strategy_name, props.strategies)
)
/**
 * 当前账号的全部高级策略。旧版自由文本引用会补成空策略；
 * 第一项始终是受保护的「默认高级策略」。
 */
const preparedAdvancedStrategies = ref<AdvancedStrategy[] | null>(null)
const advancedStrategies = computed<AdvancedStrategy[]>(() =>
  normalizeAdvancedStrategies(
    preparedAdvancedStrategies.value ?? oneDragon.value.advanced_strategies,
    rows.value.map(row => row.advancedStrategy)
  )
)
const advancedStrategyOptions = computed(() =>
  advancedStrategies.value.map(item => ({
    value: item.name,
    label: advancedStrategyLabel(item.name, t),
  }))
)
const advancedModalOpen = ref(false)
const advancedSaving = ref(false)
const advancedTargetIndex = ref(DEFAULT_ROW)
const draft = ref<Team>()
const index = ref<number>()
const modalOpen = ref(false)
const validation = ref('')
const activeScene = ref<Scene>('domain')

const scenes: { kind: Scene; label: string; add: string }[] = [
  { kind: 'domain', label: 'bettergiTeamSceneDomainTab', add: 'bettergiTeamSceneAddDomain' },
  { kind: 'leyline', label: 'bettergiTeamSceneLeylineTab', add: 'bettergiTeamSceneAddLeyline' },
  { kind: 'boss', label: 'bettergiTeamSceneBossTab', add: 'bettergiTeamSceneAddBoss' },
]

function options(values: string[]): Option[] {
  return [...new Set(values)].filter(Boolean).map(value => ({ value, label: value }))
}

function regionLabels(values: string[]): Option[] {
  return options(values).map(item => ({ ...item, label: t(item.label) }))
}

function leyLineLabel(value?: string): string {
  if (!value) return ''
  const option = LEY_LINE_TYPE_OPTIONS.find(item => item.value === value)
  return option ? t(option.label) : value
}

function localizedBoss(name?: string, region?: string): string {
  if (!name) return region ? t(region) : ''
  const match = props.bosses.find(item => item.name === name)
  const source = [name, region || match?.region].filter(Boolean).join('-')
  return t(source)
}

/** select 候选前补一个「默认」空值档（与 SettingInput 的默认项同口径）。 */
const withDefault = (choices: Option[]): Option[] => [
  { value: '', label: t('defaultValue') },
  ...choices,
]
const bossRegions = computed(() => regionLabels(props.bosses.map(item => item.region)))
const domainRegions = computed(() => regionLabels(props.domains.map(item => item.region)))

const empty = (): Team => ({
  name: '',
  strategy: '',
  advancedStrategy: DEFAULT_ADVANCED_STRATEGY_NAME,
  note: '',
  enabled: true,
  scenes: { domain: [], leyline: [], boss: [] },
})

/** 弹窗表单的绑定源：`draft` 未就绪时给一份空壳，避免模板里满地可选链。 */
const form = computed<Team>(() => draft.value ?? empty())

const teamStrategyField: DragonSettingField = {
  key: 'strategy',
  label: 'bettergiTeamStrategyColumn',
  type: 'strategy',
}

/** 队伍策略：空值为「默认」，其余按策略列表显示名称，沿用旧下拉的兜底展示。 */
function strategyLabel(value?: string): string {
  const raw = String(value ?? '')
  if (!raw) return t('defaultValue')
  return props.strategies.find(item => item.value === raw)?.label ?? raw
}

/** 表格行和编辑弹窗共用同一个策略挑选弹窗，仅写入目标不同。 */
const strategyPickerOpen = ref(false)
const strategyTarget = ref<
  { kind: 'default' } | { kind: 'draft' } | { kind: 'row'; index: number } | null
>(null)
const pickedStrategyCurrent = computed(() => {
  const target = strategyTarget.value
  if (target?.kind === 'default') return generalStrategyValue.value
  if (target?.kind === 'draft') return draft.value?.strategy ?? ''
  if (target?.kind === 'row') return rows.value[target.index]?.strategy ?? ''
  return ''
})
const pickedStrategyOptions = computed<Option[]>(() => {
  const list: Option[] = [{ value: '', label: t('defaultValue') }]
  const current = pickedStrategyCurrent.value
  if (current && !props.strategies.some(item => item.value === current)) {
    list.push({ value: current, label: current })
  }
  return [...list, ...props.strategies.filter(item => item.value)]
})

function openDraftStrategyPicker() {
  strategyTarget.value = { kind: 'draft' }
  strategyPickerOpen.value = true
}

function openDefaultStrategyPicker() {
  strategyTarget.value = { kind: 'default' }
  strategyPickerOpen.value = true
}

function openRowStrategyPicker(at: number) {
  strategyTarget.value = { kind: 'row', index: at }
  strategyPickerOpen.value = true
}

function setRowStrategy(at: number, value: string) {
  if (rows.value[at]?.strategy === value) return
  persist(
    rows.value.map((row, index) => (index === at ? { ...row, strategy: value } : row))
  )
}

function clearDraftStrategy() {
  if (draft.value) draft.value.strategy = ''
}

function selectTeamStrategy(value: string) {
  const target = strategyTarget.value
  strategyPickerOpen.value = false
  if (target?.kind === 'draft') {
    if (draft.value) draft.value.strategy = value
  } else if (target?.kind === 'row') {
    setRowStrategy(target.index, value)
  } else if (target?.kind === 'default') {
    // 默认行没有独立存储：直接写顶部通用战斗策略，两边由同一字段实时回显。
    if (String(oneDragon.value.auto_boss_strategy_name ?? '') !== value) {
      update(defaultTeamFieldPatch('strategy', value))
    }
  }
}

// ---- 表格内联编辑：单击队伍名称/备注直接出输入框；高级策略改为弹窗管理 ----
type InlineField = 'name' | 'note'
const inlineEdit = ref<{ index: number; field: InlineField; value: string } | null>(null)
const inlineInput = ref<{ focus: () => void; select?: () => void } | null>(null)
const inlineError = ref('')

function editingInline(at: number, field: InlineField): boolean {
  return inlineEdit.value?.index === at && inlineEdit.value.field === field
}

function startInlineEdit(at: number, field: InlineField, value?: string) {
  if (disabled.value || modalOpen.value) return
  inlineError.value = ''
  inlineEdit.value = { index: at, field, value: String(value ?? '') }
  void nextTick(() => {
    inlineInput.value?.focus()
    inlineInput.value?.select?.()
  })
}

function setInlineValue(value: string) {
  if (inlineEdit.value) inlineEdit.value.value = value
}

function cancelInlineEdit() {
  inlineEdit.value = null
}

function commitInlineEdit() {
  const edit = inlineEdit.value
  if (!edit) return
  inlineEdit.value = null
  if (edit.index === DEFAULT_ROW) {
    if (edit.field !== 'name') return
    const value = edit.value.trim()
    if (value === generalTeamName.value) return
    inlineError.value = ''
    // 默认行名称直绑顶部通用战斗队伍；允许为空（与顶部字段一致），不做自定义行的必填/重名校验。
    update(defaultTeamFieldPatch('name', value))
    return
  }
  const row = rows.value[edit.index]
  if (!row) return
  const value = edit.field === 'name' ? edit.value.trim() : edit.value
  if (edit.field === 'name') {
    if (!value) {
      inlineError.value = t('bettergiTeamNameRequired')
      return
    }
    if (rows.value.some((item, at) => at !== edit.index && item.name === value)) {
      inlineError.value = t('bettergiTeamNameExists')
      return
    }
  }
  if (value === String(row[edit.field] ?? '')) return
  inlineError.value = ''
  persist(
    rows.value.map((item, at) => (at === edit.index ? { ...item, [edit.field]: value } : item))
  )
}

function update(fields: Record<string, Value>) {
  void runOperation(async () => {
    await saveTaskFields(editor, fields)
  })
}

function persist(next: Team[]) {
  update({ teams: JSON.stringify(next) })
}

/** 队伍当前生效的高级策略名：默认行固定为内置默认，其余空值/失效引用回落默认。 */
function advancedName(raw: unknown): string {
  return effectiveAdvancedStrategyName(raw, advancedStrategies.value)
}

function openAdvancedStrategy(at: number) {
  if (disabled.value || modalOpen.value) return
  void runOperation(async () => {
    const result = await editor.get<{ data: { strategies: AdvancedStrategy[] } }>(
      'advanced-strategies/prepared'
    )
    preparedAdvancedStrategies.value = normalizeAdvancedStrategies(
      result.data.strategies,
      rows.value.map(row => row.advancedStrategy)
    )
    inlineEdit.value = null
    advancedTargetIndex.value = at
    advancedModalOpen.value = true
  })
}

/**
 * 高级策略弹窗的唯一落库入口：策略定义、队伍引用与默认策略规范化字段一起保存。
 * 保存失败时父组件保留弹窗和草稿，不关闭、不重置输入。
 */
async function saveAdvancedStrategies(payload: AdvancedStrategySavePayload) {
  if (advancedSaving.value) return
  advancedSaving.value = true
  try {
    await runOperation(async () => {
      const nextTeams = rows.value.map((row, at) => ({
        ...row,
        advancedStrategy: effectiveAdvancedStrategyName(
          payload.assignments[at],
          payload.strategies
        ),
      }))
      await saveTaskFields(editor, {
        advanced_strategies: JSON.stringify(payload.strategies),
        teams: JSON.stringify(nextTeams),
        default_advanced_strategy: DEFAULT_ADVANCED_STRATEGY_NAME,
      })
      preparedAdvancedStrategies.value = null
      advancedModalOpen.value = false
    })
  } finally {
    advancedSaving.value = false
  }
}

function edit(at?: number) {
  index.value = at
  validation.value = ''
  inlineError.value = ''
  inlineEdit.value = null
  activeScene.value = 'domain'
  const row =
    at === undefined
      ? empty()
      : at === DEFAULT_ROW
        ? {
            ...empty(),
            name: generalTeamName.value,
            strategy: generalStrategyValue.value,
          }
        : (JSON.parse(JSON.stringify(rows.value[at])) as Team)
  row.advancedStrategy = advancedName(row.advancedStrategy)
  row.scenes = { ...empty().scenes, ...row.scenes }
  draft.value = row
  modalOpen.value = true
}

function closeModal() {
  modalOpen.value = false
  draft.value = undefined
}

/** 卡片正文单击/键盘进入弹窗；独立开关、拖拽柄和更多菜单不属于这个入口。 */
function openTeamCard(at: number) {
  if (disabled.value || modalOpen.value || cardDragging.value || suppressCardClickAfterDrag) return
  edit(at)
}

function onCardContextMenu(at: number) {
  if (disabled.value || modalOpen.value || at === DEFAULT_ROW) return
  void requestDelete(at)
}

/** 表格删除按钮、卡片右键与卡片更多菜单统一走确认，取消不写配置。 */
async function requestDelete(at: number) {
  if (disabled.value) return
  const target = rows.value[at]
  if (!target) return
  const result = await editor.panel.confirm({
    title: t('bettergiTeamDeleteTitle'),
    message: t('bettergiTeamDeleteConfirm', { name: target.name }),
    confirmText: t('bettergiTeamDelete'),
    cancelText: t('cancel'),
    danger: true,
  })
  if (!result.confirmed || disabled.value) return
  const current = rows.value.indexOf(target)
  if (current >= 0) persist(rows.value.filter((_, idx) => idx !== current))
}

/** 通用兜底队伍复制为可编辑的自定义队伍；默认行本身始终不落入 teams。 */
function duplicateTeam(at: number) {
  if (disabled.value) return
  if (at === DEFAULT_ROW) {
    const fallback = t('bettergiTeamGeneralName')
    const name = nextTeamCopyName(
      generalTeamName.value.trim() || fallback,
      rows.value.map(row => row.name),
      fallback
    )
    const copy: Team = {
      ...empty(),
      name,
      strategy: generalStrategyValue.value,
    }
    persist([...rows.value, copy])
    return
  }
  const source = rows.value[at]
  if (!source) return
  persist([...rows.value.slice(0, at + 1), source, ...rows.value.slice(at + 1)])
}

function handleCardAction(key: string | number, at: number) {
  if (disabled.value) return
  if (key === 'duplicate') duplicateTeam(at)
  else if (key === 'delete' && at !== DEFAULT_ROW) void requestDelete(at)
}

/** 拖拽排序：只算新顺序，`@end` 时整表落库（与队列列表同口径）。 */
function onDragEnd(event: { oldIndex?: number; newIndex?: number }) {
  cardDragging.value = false
  suppressCardClickAfterDrag = true
  cardDragClickTimer = setTimeout(() => {
    suppressCardClickAfterDrag = false
    cardDragClickTimer = undefined
  }, 0)
  const { oldIndex, newIndex } = event
  if (oldIndex == null || newIndex == null || oldIndex === newIndex) return
  if (disabled.value) return
  persist(move(rows.value, oldIndex, newIndex))
}

type SceneTag = { key: string; text: string; tone: TeamSceneTone }

/** 行内场景摘要：按场景类别着色的标签。 */
function sceneTags(team: Team): SceneTag[] {
  const tags: SceneTag[] = []
  const push = (kind: Scene, condition: Condition) => {
    const text =
      kind === 'domain'
        ? [condition.region ? t(condition.region) : '', domainNameLabel(t, condition.domain || '')].filter(Boolean).join(' / ')
        : kind === 'leyline'
          ? [condition.country ? t(condition.country) : '', leyLineLabel(condition.type)].filter(Boolean).join(' / ')
          : localizedBoss(condition.boss, condition.region)
    if (!text) return
    tags.push({
      key: `${kind}:${JSON.stringify(condition)}`,
      text,
      tone: teamSceneTone(kind, condition, props.domains),
    })
  }
  for (const condition of team.scenes.domain ?? []) push('domain', condition)
  for (const condition of team.scenes.leyline ?? []) push('leyline', condition)
  for (const condition of team.scenes.boss ?? []) push('boss', condition)
  return tags
}

/** 卡片场景摘要最多两行三列六个标签；更多条件只在字段名下方显示剩余数量。 */
function cardSceneSummary(team: Team): { tags: SceneTag[]; more: number; hidden: string } {
  const tags = sceneTags(team)
  if (tags.length <= 6) return { tags, more: 0, hidden: '' }
  return {
    tags: tags.slice(0, 6),
    more: tags.length - 6,
    hidden: tags.slice(6).map(tag => tag.text).join('、'),
  }
}

function submit() {
  if (!draft.value) return
  if (index.value === DEFAULT_ROW) {
    submitGeneral()
    return
  }
  const name = draft.value.name.trim()
  if (!name) {
    validation.value = t('bettergiTeamNameRequired')
    return
  }
  const editing = index.value
  if (rows.value.some((row, at) => at !== editing && row.name === name)) {
    validation.value = t('bettergiTeamNameExists')
    return
  }
  const scenes = draft.value.scenes
  const team: Team = {
    ...draft.value,
    name,
    scenes: {
      domain: scenes.domain.filter(condition => condition.domain?.trim()),
      leyline: scenes.leyline.filter(
        condition => condition.country?.trim() && condition.type?.trim()
      ),
      boss: scenes.boss.filter(condition => condition.boss?.trim()),
    },
  }
  const next =
    editing === undefined
      ? [...rows.value, team]
      : rows.value.map((row, at) => (at === editing ? team : row))
  void runOperation(async () => {
    await saveTaskFields(editor, { teams: JSON.stringify(next) })
    // 只有落库成功才关弹窗：失败时保留草稿让用户接着改
    closeModal()
  })
}

/** 通用队伍弹窗只回写它真正拥有的顶部字段；高级策略固定默认、备注/场景不适用。 */
function submitGeneral() {
  const draftTeam = draft.value
  if (!draftTeam) return
  const patch: Record<string, string> = {}
  const name = draftTeam.name.trim()
  if (name !== generalTeamName.value) patch.party_name = name
  if (draftTeam.strategy !== generalStrategyValue.value) {
    patch.auto_boss_strategy_name = draftTeam.strategy
  }
  if (!Object.keys(patch).length) {
    closeModal()
    return
  }
  void runOperation(async () => {
    await saveTaskFields(editor, patch)
    closeModal()
  })
}

function toggle(at: number, enabled: boolean) {
  persist(rows.value.map((row, idx) => (idx === at ? { ...row, enabled } : row)))
}

function regionOptions(scene: Scene, current?: string): Option[] {
  const base = scene === 'domain' ? domainRegions.value : bossRegions.value
  const list: Option[] = [{ value: '', label: t('choose') }]
  for (const item of base) list.push({ value: item.value, label: item.label })
  if (current && !base.some(item => item.value === current)) list.push({ value: current, label: t(current) })
  return list
}

function changeRegion(condition: Condition, nextRegion: string) {
  condition.region = nextRegion
  delete condition.domain
  delete condition.reward
  delete condition.boss
}

function changeDomain(condition: Condition, domain: Value) {
  condition.domain = String(domain)
  delete condition.reward
}

const domainsInRegion = (region?: string): Option[] =>
  options(
    props.domains.filter(item => !region || item.region === region).map(item => item.name)
  ).map(item => ({ ...item, label: domainNameLabel(t, item.value) }))

const rewardsOf = (domain?: string): Option[] =>
  options(props.domains.find(item => item.name === domain)?.rewards ?? [])
    .map(item => ({ ...item, label: domainRewardLabel(t, item.value) }))

const bossesInRegion = (region?: string): Option[] =>
  props.bosses
    .filter(item => !region || item.region === region)
    .map(item => ({
      value: item.name,
      label: localizedBoss(item.name, item.region),
    }))
</script>

<template>
  <SectionCard variant="plain" :title="t('bettergiTeamConfig')">
    <div class="bgi-stack">
      <SwitchTile
        :title="t('bettergiTeamConfig')"
        :description="t(oneDragon.if_use_teams ? 'bettergiTeamGeneralHint' : 'bettergiTeamOffTip')"
        :checked="!!oneDragon.if_use_teams"
        :disabled="disabled"
        @update:checked="(checked: boolean) => update({ if_use_teams: checked })"
      />

      <div v-if="oneDragon.if_use_teams" class="bgi-stack">
        <div class="bgi-team-toolbar">
          <a-button type="primary" :disabled="disabled" @click="edit()">
            <template #icon><PlusOutlined /></template>
            {{ t('bettergiTeamAdd') }}
          </a-button>
          <a-button :disabled="disabled" @click="openAdvancedStrategy(DEFAULT_ROW)">
            <template #icon><SettingOutlined /></template>
            {{ t('bettergiTeamAdvancedManagement') }}
          </a-button>
          <a-button v-if="openTarget" :disabled="disabled" @click="openTarget('autoFight')">
            <template #icon><FolderOpenOutlined /></template>
            {{ t('bettergiTeamOpenStrategyDir') }}
          </a-button>
          <div class="bgi-team-toolbar-right">
            <div class="bgi-team-narrow-setting">
              <span class="bgi-team-narrow-label">{{ t('bettergiTeamNarrowMode') }}</span>
              <a-switch
                :checked="teamNarrowMode"
                :aria-label="t('bettergiTeamNarrowMode')"
                @change="setTeamNarrowMode"
              />
            </div>
            <a-button class="bgi-team-zoom-button" @click="teamZoomOpen = true">
              <template #icon><FullscreenOutlined /></template>
              {{ t('bettergiGroupSettingsZoom') }}
            </a-button>
          </div>
        </div>

        <!-- 放大：同一份表格 DOM 原位固定为宽屏浮层，不移动节点、不复制状态。 -->
        <div class="bgi-team-zoom-host" :class="{ 'is-zoomed': teamZoomOpen }">
          <div v-if="teamZoomOpen" class="bgi-team-zoom-head">
            <strong>{{ t('bettergiTeamConfig') }}</strong>
            <a-button size="small" @click="teamZoomOpen = false">
              <template #icon><FullscreenOutlined /></template>
              {{ t('bettergiExitZoom') }}
            </a-button>
          </div>
        <div v-if="!teamNarrowMode" class="bgi-team-table" role="table">
          <div class="bgi-team-table-header" role="row">
            <span role="columnheader" />
            <span role="columnheader">{{ t('bettergiTeamEnabledColumn') }}</span>
            <span role="columnheader">{{ t('bettergiTeamNameColumn') }}</span>
            <span role="columnheader">{{ t('bettergiTeamStrategyColumn') }}</span>
            <span role="columnheader">{{ t('bettergiTeamAdvancedStrategyColumn') }}</span>
            <span role="columnheader">{{ t('bettergiTeamNoteColumn') }}</span>
            <span role="columnheader">{{ t('bettergiTeamSceneColumn') }}</span>
            <span role="columnheader">{{ t('bettergiTeamActionsColumn') }}</span>
          </div>
          <!-- 通用队伍固定首行：不存 teams，不参与拖拽/删除；名称、策略、高级策略直绑 one_dragon。 -->
          <div class="bgi-team-row bgi-team-row--default" role="row">
            <span class="bgi-team-drag bgi-team-drag--empty" role="cell" aria-hidden="true" />
            <span class="bgi-team-enabled" role="cell">
              <a-tooltip :title="t('bettergiTeamDefaultEnabledTip')">
                <a-checkbox :checked="true" disabled />
              </a-tooltip>
            </span>
            <a-input
              v-if="editingInline(DEFAULT_ROW, 'name')"
              ref="inlineInput"
              size="small"
              class="bgi-team-inline-input"
              :value="inlineEdit?.value"
              :disabled="disabled"
              @update:value="setInlineValue"
              @blur="commitInlineEdit"
              @press-enter="commitInlineEdit"
              @keydown.esc.stop.prevent="cancelInlineEdit"
            />
            <button
              v-else
              type="button"
              class="bgi-team-title"
              role="cell"
              :disabled="disabled"
              :title="t('bettergiBattleParty')"
              @click="startInlineEdit(DEFAULT_ROW, 'name', generalTeamName)"
            >
              <span v-if="generalTeamName">{{ generalTeamName }}</span>
              <span v-else class="bgi-team-muted">—</span>
            </button>
            <div class="bgi-team-strategy" role="cell">
              <button
                type="button"
                class="bgi-team-strategy-button"
                :disabled="disabled"
                :title="strategyLabel(generalStrategyValue)"
                @click="openDefaultStrategyPicker"
              >
                <span class="bgi-team-strategy-label">
                  {{ strategyLabel(generalStrategyValue) }}
                </span>
              </button>
            </div>
            <div class="bgi-team-advanced" role="cell">
              <button
                type="button"
                class="bgi-team-advanced-button"
                :title="t('bettergiAdvancedEditTip')"
                :disabled="disabled || modalOpen"
                @click="openAdvancedStrategy(DEFAULT_ROW)"
              >
                <LockOutlined class="bgi-team-advanced-lock" />
                <span class="bgi-team-advanced-name">
                  {{ t('bettergiTeamDefaultAdvancedStrategy') }}
                </span>
              </button>
            </div>
            <div class="bgi-team-note" role="cell">
              <span class="bgi-team-muted">—</span>
            </div>
            <span class="bgi-team-scenes" role="cell">
              <a-tag
                size="small"
                class="bgi-team-scene-tag bgi-team-scene-tag--neutral bgi-team-default-scene"
                :title="t('bettergiTeamGeneralHint')"
              >
                {{ t('bettergiTeamDefaultScene') }}
              </a-tag>
            </span>
            <span class="bgi-team-actions" role="cell">
              <a-space size="small">
                <a-tooltip :title="t('bettergiTeamEdit')">
                  <a-button
                    size="small"
                    :disabled="disabled"
                    :aria-label="t('bettergiTeamEditGeneralTitle')"
                    @click="edit(DEFAULT_ROW)"
                  >
                    <template #icon><EditOutlined /></template>
                  </a-button>
                </a-tooltip>
                <a-tooltip :title="t('bettergiTeamDuplicate')">
                  <a-button
                    size="small"
                    :disabled="disabled"
                    :aria-label="t('bettergiTeamDuplicate')"
                    @click="duplicateTeam(DEFAULT_ROW)"
                  >
                    <template #icon><CopyOutlined /></template>
                  </a-button>
                </a-tooltip>
                <a-tooltip :title="t('bettergiTeamDefaultProtectedTip')">
                  <LockOutlined class="bgi-team-default-lock" />
                </a-tooltip>
              </a-space>
            </span>
          </div>
          <draggable
            :model-value="rows"
            item-key="name"
            handle=".bgi-team-drag"
            :animation="200"
            :disabled="disabled || modalOpen"
            class="bgi-team-list"
            role="rowgroup"
            @end="onDragEnd"
          >
            <template #item="{ element, index: at }: { element: Team; index: number }">
              <div
                class="bgi-team-row"
                role="row"
                :class="{
                  'bgi-team-row--selected': modalOpen && index === at,
                  'bgi-team-row--disabled': element.enabled === false,
                }"
              >
                <span class="bgi-team-drag" :title="t('bettergiTeamDragTip')" role="cell">
                  <HolderOutlined />
                </span>
                <span class="bgi-team-enabled" role="cell">
                  <a-checkbox
                    :checked="element.enabled !== false"
                    :disabled="disabled"
                    @change="
                      (event: { target: { checked: boolean } }) =>
                        toggle(at, event.target.checked)
                    "
                  />
                </span>
                <a-input
                  v-if="editingInline(at, 'name')"
                  ref="inlineInput"
                  size="small"
                  class="bgi-team-inline-input"
                  :value="inlineEdit?.value"
                  :disabled="disabled"
                  @update:value="setInlineValue"
                  @blur="commitInlineEdit"
                  @press-enter="commitInlineEdit"
                  @keydown.esc.stop.prevent="cancelInlineEdit"
                />
                <button
                  v-else
                  type="button"
                  class="bgi-team-title"
                  role="cell"
                  :disabled="disabled"
                  @click="startInlineEdit(at, 'name', element.name)"
                >
                  {{ element.name }}
                </button>
                <div class="bgi-team-strategy" role="cell">
                  <button
                    type="button"
                    class="bgi-team-strategy-button"
                    :disabled="disabled"
                    :title="strategyLabel(element.strategy)"
                    @click="openRowStrategyPicker(at)"
                  >
                    <span class="bgi-team-strategy-label">{{ strategyLabel(element.strategy) }}</span>
                  </button>
                </div>
                <div class="bgi-team-advanced" role="cell">
                  <button
                    type="button"
                    class="bgi-team-advanced-button"
                    :title="t('bettergiAdvancedEditTip')"
                    :disabled="disabled || modalOpen"
                    @click="openAdvancedStrategy(at)"
                  >
                    <span class="bgi-team-advanced-name">
                      {{ advancedStrategyLabel(advancedName(element.advancedStrategy), t) }}
                    </span>
                  </button>
                </div>
                <div class="bgi-team-note" role="cell">
                  <a-input
                    v-if="editingInline(at, 'note')"
                    ref="inlineInput"
                    size="small"
                    class="bgi-team-inline-input"
                    :value="inlineEdit?.value"
                    :disabled="disabled"
                    @update:value="setInlineValue"
                    @blur="commitInlineEdit"
                    @press-enter="commitInlineEdit"
                    @keydown.esc.stop.prevent="cancelInlineEdit"
                  />
                  <button
                    v-else
                    type="button"
                    class="bgi-team-inline-text"
                    :disabled="disabled"
                    :title="t('bettergiTeamNoteColumn')"
                    @click="startInlineEdit(at, 'note', element.note)"
                  >
                    <span v-if="element.note">{{ element.note }}</span>
                    <span v-else class="bgi-team-muted">—</span>
                  </button>
                </div>
                <span class="bgi-team-scenes" role="cell">
                  <a-tag
                    v-for="tag in sceneTags(element)"
                    :key="tag.key"
                    size="small"
                    :class="['bgi-team-scene-tag', `bgi-team-scene-tag--${tag.tone}`]"
                  >
                    {{ tag.text }}
                  </a-tag>
                  <span v-if="!sceneTags(element).length" class="bgi-team-muted">—</span>
                </span>
                <span class="bgi-team-actions" role="cell">
                  <a-space size="small">
                    <a-tooltip :title="t('bettergiTeamEdit')">
                      <a-button size="small" :disabled="disabled" @click="edit(at)">
                        <template #icon><EditOutlined /></template>
                      </a-button>
                    </a-tooltip>
                    <a-tooltip :title="t('bettergiTeamDuplicate')">
                      <a-button
                        size="small"
                        :disabled="disabled"
                        @click="duplicateTeam(at)"
                      >
                        <template #icon><CopyOutlined /></template>
                      </a-button>
                    </a-tooltip>
                    <a-tooltip :title="t('bettergiTeamDelete')">
                      <a-button
                        size="small"
                        danger
                        :disabled="disabled"
                        @click="requestDelete(at)"
                      >
                        <template #icon><DeleteOutlined /></template>
                      </a-button>
                    </a-tooltip>
                  </a-space>
                </span>
              </div>
            </template>
          </draggable>
        </div>
        <div v-else class="bgi-team-cards">
          <p class="bgi-team-card-hint">{{ t('bettergiTeamCardHint') }}</p>
          <div class="bgi-team-card-list" role="list" :aria-label="t('bettergiTeamConfig')">
            <article
              class="bgi-team-card bgi-team-card--default"
              :class="{ 'is-locked': disabled, 'is-editing': modalOpen && index === DEFAULT_ROW }"
              role="listitem"
              :tabindex="disabled ? -1 : 0"
              :aria-label="t('bettergiTeamEditGeneralTitle')"
              @click="openTeamCard(DEFAULT_ROW)"
              @keydown.enter.space.self.prevent="openTeamCard(DEFAULT_ROW)"
              @contextmenu.prevent
            >
              <header class="bgi-team-card-head">
                <span class="bgi-team-card-grip bgi-team-card-grip--fixed" aria-hidden="true">
                  <LockOutlined />
                </span>
                <span class="bgi-team-card-name">
                  {{ generalTeamName || t('bettergiTeamGeneralName') }}
                </span>
                <span class="bgi-team-card-controls">
                  <span class="bgi-team-card-control" @click.stop @contextmenu.stop.prevent>
                    <a-switch
                      size="small"
                      :checked="true"
                      disabled
                      :aria-label="t('bettergiTeamDefaultEnabledTip')"
                    />
                  </span>
                  <span class="bgi-team-card-control" @click.stop @contextmenu.stop.prevent>
                    <a-dropdown :trigger="['click']">
                      <a-button
                        type="text"
                        size="small"
                        class="bgi-team-card-more"
                        :disabled="disabled"
                        :aria-label="t('bettergiTeamMoreActions')"
                      >
                        <template #icon><MoreOutlined /></template>
                      </a-button>
                      <template #overlay>
                        <a-menu
                          @click="
                            (info: { key?: string | number }) =>
                              handleCardAction(info.key ?? '', DEFAULT_ROW)
                          "
                        >
                          <a-menu-item key="duplicate">
                            {{ t('bettergiTeamDuplicate') }}
                          </a-menu-item>
                        </a-menu>
                      </template>
                    </a-dropdown>
                  </span>
                </span>
              </header>
              <div class="bgi-team-card-body">
                <div class="bgi-team-card-field">
                  <span class="bgi-team-card-label">{{ t('bettergiTeamStrategyColumn') }}</span>
                  <span class="bgi-team-card-value">{{ strategyLabel(generalStrategyValue) }}</span>
                </div>
                <div class="bgi-team-card-field">
                  <span class="bgi-team-card-label">
                    {{ t('bettergiTeamAdvancedStrategyColumn') }}
                  </span>
                  <span class="bgi-team-card-value">
                    {{ t('bettergiTeamDefaultAdvancedStrategy') }}
                  </span>
                </div>
                <div class="bgi-team-card-field">
                  <span class="bgi-team-card-label">{{ t('bettergiTeamSceneColumn') }}</span>
                  <div class="bgi-team-card-tags">
                    <a-tag
                      size="small"
                      class="bgi-team-scene-tag bgi-team-scene-tag--neutral bgi-team-default-scene"
                      :title="t('bettergiTeamGeneralHint')"
                    >
                      {{ t('bettergiTeamDefaultScene') }}
                    </a-tag>
                  </div>
                </div>
              </div>
            </article>
            <draggable
              :model-value="rows"
              item-key="name"
              handle=".bgi-team-drag"
              :animation="200"
              :disabled="disabled || modalOpen"
              class="bgi-team-card-draggable"
              @start="beginCardDrag"
              @end="onDragEnd"
            >
              <template #item="{ element, index: at }: { element: Team; index: number }">
                <article
                  class="bgi-team-card"
                  :class="{
                    'is-inactive': element.enabled === false,
                    'is-locked': disabled,
                    'is-editing': modalOpen && index === at,
                  }"
                  role="listitem"
                  :tabindex="disabled ? -1 : 0"
                  :aria-label="`${t('bettergiTeamEdit')} ${element.name}`"
                  @click="openTeamCard(at)"
                  @keydown.enter.space.self.prevent="openTeamCard(at)"
                  @contextmenu.prevent="onCardContextMenu(at)"
                >
                  <header class="bgi-team-card-head">
                    <span
                      class="bgi-team-drag bgi-team-card-drag-area"
                      :title="t('bettergiTeamDragTip')"
                      @contextmenu.stop.prevent
                    >
                      <span class="bgi-team-card-grip" aria-hidden="true">
                        <HolderOutlined />
                      </span>
                      <span class="bgi-team-card-name">{{ element.name }}</span>
                    </span>
                    <span class="bgi-team-card-controls">
                      <span class="bgi-team-card-control" @click.stop @contextmenu.stop.prevent>
                        <a-switch
                          size="small"
                          :checked="element.enabled !== false"
                          :disabled="disabled"
                          :aria-label="t('bettergiTeamEnabledColumn')"
                          @change="(value: unknown) => toggle(at, Boolean(value))"
                        />
                      </span>
                      <span class="bgi-team-card-control" @click.stop @contextmenu.stop.prevent>
                        <a-dropdown :trigger="['click']">
                          <a-button
                            type="text"
                            size="small"
                            class="bgi-team-card-more"
                            :disabled="disabled"
                            :aria-label="t('bettergiTeamMoreActions')"
                          >
                            <template #icon><MoreOutlined /></template>
                          </a-button>
                          <template #overlay>
                            <a-menu
                              @click="
                                (info: { key?: string | number }) =>
                                  handleCardAction(info.key ?? '', at)
                              "
                            >
                              <a-menu-item key="duplicate">
                                {{ t('bettergiTeamDuplicate') }}
                              </a-menu-item>
                              <a-menu-item key="delete" danger>
                                {{ t('bettergiTeamDelete') }}
                              </a-menu-item>
                            </a-menu>
                          </template>
                        </a-dropdown>
                      </span>
                    </span>
                  </header>
                  <div class="bgi-team-card-body">
                    <div class="bgi-team-card-field">
                      <span class="bgi-team-card-label">
                        {{ t('bettergiTeamStrategyColumn') }}
                      </span>
                      <span class="bgi-team-card-value">{{ strategyLabel(element.strategy) }}</span>
                    </div>
                    <div class="bgi-team-card-field">
                      <span class="bgi-team-card-label">
                        {{ t('bettergiTeamAdvancedStrategyColumn') }}
                      </span>
                      <span class="bgi-team-card-value">
                        {{ advancedStrategyLabel(advancedName(element.advancedStrategy), t) }}
                      </span>
                    </div>
                    <div v-if="element.note" class="bgi-team-card-field">
                      <span class="bgi-team-card-label">{{ t('bettergiTeamNoteColumn') }}</span>
                      <span class="bgi-team-card-value bgi-team-card-note" :title="element.note">
                        {{ element.note }}
                      </span>
                    </div>
                    <div class="bgi-team-card-field">
                      <span class="bgi-team-card-label">
                        {{ t('bettergiTeamSceneColumn') }}
                        <small
                          v-if="cardSceneSummary(element).more"
                          class="bgi-team-card-overflow"
                          :title="cardSceneSummary(element).hidden"
                        >
                          +{{ cardSceneSummary(element).more }}
                        </small>
                      </span>
                      <div v-if="sceneTags(element).length" class="bgi-team-card-tags">
                        <a-tag
                          v-for="tag in cardSceneSummary(element).tags"
                          :key="tag.key"
                          size="small"
                          :title="tag.text"
                          :class="['bgi-team-scene-tag', `bgi-team-scene-tag--${tag.tone}`]"
                        >
                          {{ tag.text }}
                        </a-tag>
                      </div>
                      <span v-else class="bgi-team-muted">—</span>
                    </div>
                  </div>
                </article>
              </template>
            </draggable>
          </div>
        </div>
        </div>
        <a-alert v-if="inlineError" type="error" show-icon :message="inlineError" />

        <a-modal
          :get-container="pluginPopupContainer"
          v-model:open="modalOpen"
          :title="
            index === undefined
              ? t('bettergiTeamAdd')
              : index === DEFAULT_ROW
                ? t('bettergiTeamEditGeneralTitle')
                : t('bettergiTeamEditTitle')
          "
          :width="920"
          :ok-text="t('save')"
          :cancel-text="t('cancel')"
          @ok="submit"
          @cancel="closeModal"
        >
          <div v-if="draft" class="bgi-stack">
            <!-- 显式 vertical：不依赖外层 form 的 layout，否则弹窗里会出现
                 「文字在左、控件在右」的横向排布（与左右两列不一致） -->
            <a-form layout="vertical" class="bgi-team-form">
              <a-row :gutter="[16, 0]">
                <a-col :xs="24" :md="index === DEFAULT_ROW ? 8 : 6">
                  <a-form-item :label="t('bettergiTeamNameColumn')">
                    <a-input v-model:value="form.name" size="large" :disabled="disabled" />
                  </a-form-item>
                </a-col>
                <a-col :xs="24" :md="index === DEFAULT_ROW ? 8 : 6">
                  <SettingsPicker
                    :editor="editor"
                    :field="teamStrategyField"
                    :value="strategyLabel(form.strategy)"
                    :disabled="disabled"
                    @pick="openDraftStrategyPicker"
                    @clear="clearDraftStrategy"
                  />
                </a-col>
                <a-col :xs="24" :md="index === DEFAULT_ROW ? 8 : 6">
                  <a-form-item :label="t('bettergiTeamAdvancedStrategyColumn')">
                    <a-select
                      v-model:value="form.advancedStrategy"
                      size="large"
                      :options="advancedStrategyOptions"
                      :show-search="true"
                      option-filter-prop="label"
                      :disabled="disabled || index === DEFAULT_ROW"
                    />
                  </a-form-item>
                </a-col>
                <a-col v-if="index !== DEFAULT_ROW" :xs="24" :md="6">
                  <a-form-item :label="t('bettergiTeamNoteColumn')">
                    <a-input v-model:value="form.note" size="large" :disabled="disabled" />
                  </a-form-item>
                </a-col>
              </a-row>
            </a-form>

            <a-alert
              type="info"
              show-icon
              :message="
                t(index === DEFAULT_ROW ? 'bettergiTeamGeneralHint' : 'bettergiTeamSceneDialogTip')
              "
            />

            <a-tabs v-if="index !== DEFAULT_ROW" v-model:activeKey="activeScene" size="small">
              <a-tab-pane v-for="scene in scenes" :key="scene.kind" :tab="t(scene.label)">
                <div class="bgi-stack">
                  <div
                    v-for="(condition, at) in form.scenes[scene.kind]"
                    :key="at"
                    class="bgi-condition-row"
                  >
                    <template v-if="scene.kind === 'leyline'">
                      <span class="bgi-condition-label">{{ t('bettergiTeamSceneCountry') }}</span>
                      <a-select
                        class="bgi-condition-field"
                        size="large"
                        :value="condition.country ?? ''"
                        :options="withDefault(LEY_LINE_COUNTRY_OPTIONS.map(item => ({ ...item, label: t(item.label) })))"
                        :disabled="disabled"
                        @change="(value: unknown) => (condition.country = String(value ?? ''))"
                      />
                      <span class="bgi-condition-label">{{ t('bettergiTeamSceneLeylineType') }}</span>
                      <a-select
                        class="bgi-condition-field"
                        size="large"
                        :value="condition.type ?? ''"
                        :options="withDefault(LEY_LINE_TYPE_OPTIONS.map(item => ({ ...item, label: t(item.label) })))"
                        :disabled="disabled"
                        @change="(value: unknown) => (condition.type = String(value ?? ''))"
                      />
                    </template>
                    <template v-else>
                      <span class="bgi-condition-label">{{ t('bettergiTeamSceneRegion') }}</span>
                      <a-select
                        class="bgi-condition-field"
                        size="large"
                        :value="condition.region ?? ''"
                        :options="regionOptions(scene.kind, condition.region)"
                        :disabled="disabled"
                        @change="(value: unknown) => changeRegion(condition, String(value ?? ''))"
                      />
                      <template v-if="scene.kind === 'domain'">
                        <span class="bgi-condition-label">{{ t('bettergiTeamSceneDomain') }}</span>
                        <a-select
                          class="bgi-condition-field"
                          size="large"
                          show-search
                          option-filter-prop="label"
                          :value="condition.domain ?? ''"
                          :options="withDefault(domainsInRegion(condition.region))"
                          :disabled="disabled"
                          @change="changeDomain(condition, $event)"
                        />
                        <span class="bgi-condition-label">{{ t('bettergiColReward') }}</span>
                        <a-select
                          class="bgi-condition-field"
                          size="large"
                          :value="condition.reward ?? ''"
                          :options="withDefault(rewardsOf(condition.domain))"
                          :disabled="disabled"
                          @change="(value: unknown) => (condition.reward = String(value ?? ''))"
                        />
                      </template>
                      <template v-else>
                        <span class="bgi-condition-label">{{ t('bettergiTeamSceneBoss') }}</span>
                        <a-select
                          class="bgi-condition-field"
                          size="large"
                          show-search
                          option-filter-prop="label"
                          :value="condition.boss ?? ''"
                          :options="withDefault(bossesInRegion(condition.region))"
                          :disabled="disabled"
                          @change="(value: unknown) => (condition.boss = String(value ?? ''))"
                        />
                      </template>
                    </template>
                    <a-button
                      class="bgi-condition-remove"
                      danger
                      size="large"
                      :disabled="disabled"
                      @click="form.scenes[scene.kind].splice(at, 1)"
                    >
                      <template #icon><DeleteOutlined /></template>
                      {{ t('remove') }}
                    </a-button>
                  </div>

                  <div>
                    <a-button :disabled="disabled" @click="form.scenes[scene.kind].push({})">
                      <template #icon><PlusOutlined /></template>
                      {{ t(scene.add) }}
                    </a-button>
                  </div>
                </div>
              </a-tab-pane>
            </a-tabs>

            <a-alert v-if="validation" type="error" show-icon :message="validation" />
          </div>
        </a-modal>
        <StrategyPickerModal
          v-model:open="strategyPickerOpen"
          :t="t"
          :options="pickedStrategyOptions"
          :current="pickedStrategyCurrent"
          @select="selectTeamStrategy"
        />
        <TeamAdvancedStrategyModal
          v-model:open="advancedModalOpen"
          :t="t"
          :strategies="advancedStrategies"
          :teams="rows"
          :target-index="advancedTargetIndex"
          :saving="advancedSaving"
          @save="saveAdvancedStrategies"
        />
      </div>
    </div>
  </SectionCard>
</template>

<style scoped>
.bgi-team-table {
  --bgi-team-columns: 28px 44px minmax(110px, 0.95fr) minmax(170px, 1.3fr) minmax(170px, 1.35fr) minmax(90px, 0.75fr) minmax(220px, 1.65fr) 112px;
  border: 1px solid var(--ant-color-border-secondary);
  border-radius: 8px;
  overflow-x: auto;
  background: var(--ant-color-bg-container);
}

/* 未放大时宿主不占布局；放大时同一份表格原位固定为宽屏浮层，不移动 DOM。 */
.bgi-team-zoom-host:not(.is-zoomed) {
  display: contents;
}

.bgi-team-zoom-host.is-zoomed {
  position: fixed;
  inset: 3vh 3vw;
  z-index: 900;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--ant-color-border-secondary);
  border-radius: 12px;
  background: var(--ant-color-bg-container);
  box-shadow: 0 0 0 100vmax rgba(0, 0, 0, 0.38), 0 16px 48px rgba(0, 0, 0, 0.28);
}

.bgi-team-zoom-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 16px;
}

.bgi-team-zoom-host.is-zoomed .bgi-team-table {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.bgi-team-zoom-host.is-zoomed .bgi-team-cards {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding-right: 4px;
}

.bgi-team-table-header {
  display: grid;
  grid-template-columns: var(--bgi-team-columns);
  align-items: center;
  gap: 8px;
  min-width: 1100px;
  padding: 9px 12px;
  border-bottom: 1px solid var(--ant-color-border-secondary);
  background: var(--ant-color-fill-quaternary, rgba(128, 128, 128, 0.06));
  color: #000;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.5;
}

.bgi-team-list {
  display: flex;
  flex-direction: column;
  min-width: 1100px;
}

.bgi-team-row {
  display: grid;
  grid-template-columns: var(--bgi-team-columns);
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--ant-color-border-secondary);
  background: var(--ant-color-bg-container);
  color: #000;
  transition: background 0.15s ease;
}

.bgi-team-row:hover {
  background: var(--ant-color-fill-alter, rgba(128, 128, 128, 0.04));
}

.bgi-team-row:last-child {
  border-bottom: none;
}

.bgi-team-row--selected {
  background: var(--ant-color-primary-bg, rgba(22, 119, 255, 0.08));
}

.bgi-team-row--default {
  min-width: 1100px;
  background: var(--ant-color-fill-quaternary, rgba(128, 128, 128, 0.04));
}

.bgi-team-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.bgi-team-toolbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-left: auto;
}

.bgi-team-narrow-setting {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 32px;
  white-space: nowrap;
}

.bgi-team-narrow-label {
  font-size: 14px;
  font-weight: 600;
}

/* 放大固定在工具栏最右；新的队伍窄屏开关紧邻其左侧。 */
.bgi-team-zoom-button {
  margin-left: 0;
}

/* 拖拽热区：只这一小块能拖，行内按钮与勾选不误触 */
.bgi-team-drag {
  flex: 0 0 auto;
  display: inline-flex;
  padding: 2px;
  border-radius: 4px;
  color: var(--ant-color-text-quaternary);
  cursor: grab;
}

.bgi-team-drag--empty {
  visibility: hidden;
  cursor: default;
}

.bgi-team-scenes {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  min-width: 0;
  align-items: center;
}

.bgi-team-scene-tag {
  margin-inline-end: 0;
}

.bgi-team-title {
  width: 100%;
  min-width: 0;
  border: none;
  background: transparent;
  padding: 4px 0;
  color: #000;
  font: inherit;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bgi-team-enabled {
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
}

.bgi-team-strategy {
  min-width: 0;
}

.bgi-team-strategy-button {
  width: 100%;
  min-width: 0;
  border: none;
  background: transparent;
  padding: 4px 0;
  border-radius: 0;
  color: #000;
  font: inherit;
  font-weight: 500;
  line-height: 1.5;
  text-align: left;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bgi-team-strategy-button:focus-visible {
  outline: 2px solid var(--ant-color-primary, #1677ff);
  outline-offset: 1px;
}

.bgi-team-strategy-button:disabled {
  cursor: not-allowed;
}

.bgi-team-strategy-label {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bgi-team-note {
  display: flex;
  align-items: center;
  min-width: 0;
}

.bgi-team-inline-text {
  width: 100%;
  min-width: 0;
  padding: 4px 0;
  border: none;
  background: transparent;
  color: #000;
  font: inherit;
  text-align: left;
  cursor: text;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bgi-team-inline-text:disabled {
  cursor: not-allowed;
}

.bgi-team-inline-input {
  width: 100%;
}

.bgi-team-inline-input :deep(input) {
  color: #000;
}

.bgi-team-advanced {
  min-width: 0;
}

.bgi-team-advanced-button {
  display: flex;
  align-items: center;
  gap: 5px;
  width: 100%;
  min-width: 0;
  min-height: 32px;
  padding: 4px 0;
  border: none;
  border-radius: 0;
  background: transparent;
  color: #000;
  font: inherit;
  line-height: 1.5;
  text-align: left;
  cursor: pointer;
  transition: color 0.15s ease;
}

.bgi-team-advanced-button:hover:not(:disabled),
.bgi-team-advanced-button:focus-visible:not(:disabled) {
  color: var(--ant-color-primary, #1677ff);
}

.bgi-team-advanced-button:focus-visible {
  outline: 2px solid var(--ant-color-primary, #1677ff);
  outline-offset: 1px;
}

.bgi-team-advanced-button:disabled {
  cursor: not-allowed;
}

.bgi-team-advanced-lock {
  flex: none;
  color: var(--ant-color-text-tertiary);
  font-size: 12px;
}

.bgi-team-advanced-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bgi-team-actions {
  display: inline-flex;
  justify-content: flex-end;
  min-width: 0;
}

.bgi-team-default-lock {
  color: var(--ant-color-text-tertiary);
  font-size: 15px;
}

.bgi-team-default-scene {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bgi-team-muted {
  color: var(--ant-color-text-quaternary, rgba(0, 0, 0, 0.25));
}

.bgi-team-cards,
.bgi-team-card-list,
.bgi-team-card-draggable {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.bgi-team-card-hint {
  margin: 0 2px;
  color: var(--ant-color-text-tertiary);
  font-size: 12px;
  line-height: 1.6;
}

.bgi-team-card {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: 12px 14px;
  border: 1px solid var(--ant-color-border-secondary);
  border-radius: 10px;
  background: var(--ant-color-bg-container);
  color: var(--ant-color-text);
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease,
    box-shadow 0.15s ease;
}

.bgi-team-card:hover:not(.is-locked) {
  border-color: var(--ant-color-primary-border, var(--ant-color-primary, #4096ff));
  background: var(--ant-color-fill-alter, rgba(128, 128, 128, 0.04));
}

.bgi-team-card:focus-visible {
  outline: 2px solid var(--ant-color-primary, #4096ff);
  outline-offset: 1px;
}

.bgi-team-card.is-editing {
  border-color: var(--ant-color-primary, #4096ff);
  box-shadow: 0 0 0 1px var(--ant-color-primary-border, rgba(64, 150, 255, 0.2));
}

.bgi-team-card.is-inactive {
  border-style: dashed;
  background: var(--ant-color-fill-quaternary, rgba(128, 128, 128, 0.04));
}

.bgi-team-card.is-inactive .bgi-team-card-name,
.bgi-team-card.is-inactive .bgi-team-card-value {
  color: var(--ant-color-text-secondary);
}

.bgi-team-card.is-locked {
  cursor: not-allowed;
  opacity: 0.72;
}

.bgi-team-card--default {
  border-color: var(--ant-color-primary-border, rgba(64, 150, 255, 0.45));
  background: var(--ant-color-primary-bg, rgba(64, 150, 255, 0.06));
}

.bgi-team-card-head {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}

.bgi-team-card-grip {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  margin: -3px 0 -3px -6px;
  border-radius: 6px;
  color: var(--ant-color-text-tertiary);
  cursor: grab;
  touch-action: none;
}

.bgi-team-card-grip:hover {
  background: var(--ant-color-fill-secondary, rgba(128, 128, 128, 0.08));
  color: var(--ant-color-text-secondary);
}

.bgi-team-card-grip:active {
  cursor: grabbing;
}

.bgi-team-card-grip--fixed {
  color: var(--ant-color-text-secondary);
  cursor: default;
  pointer-events: none;
}

.bgi-team-card-drag-area {
  box-sizing: border-box;
  flex: 0 0 66.666%;
  max-width: 66.666%;
  min-width: 0;
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: -3px 0 -3px -6px;
  padding: 3px 4px 3px 6px;
  border-radius: 6px;
  cursor: grab;
  transition: background-color 0.15s ease;
}

.bgi-team-card-drag-area:hover {
  background: var(--ant-color-fill-secondary, rgba(128, 128, 128, 0.08));
}

.bgi-team-card-drag-area:active {
  cursor: grabbing;
}

.bgi-team-card-drag-area .bgi-team-card-grip {
  margin: 0;
  cursor: inherit;
}

.bgi-team-card-drag-area:hover .bgi-team-card-grip {
  background: transparent;
  color: var(--ant-color-text-secondary);
}

.bgi-team-card-name {
  flex: 1;
  min-width: 0;
  padding-top: 2px;
  color: var(--ant-color-text);
  font-size: 15px;
  font-weight: 650;
  line-height: 1.5;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}

.bgi-team-card-controls {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-left: auto;
}

.bgi-team-card-control {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 28px;
}

.bgi-team-card-more {
  width: 28px;
  height: 28px;
  min-width: 28px;
  padding: 0;
  color: var(--ant-color-text-tertiary);
}

.bgi-team-card-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--ant-color-border-secondary);
}

.bgi-team-card-field {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  align-items: start;
  column-gap: 10px;
  min-width: 0;
  font-size: 13px;
  line-height: 1.6;
}

.bgi-team-card-label {
  color: var(--ant-color-text-secondary);
  white-space: nowrap;
}

.bgi-team-card-overflow {
  display: block;
  margin-top: 2px;
  color: var(--ant-color-text-tertiary);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.4;
}

.bgi-team-card-value {
  min-width: 0;
  color: var(--ant-color-text);
  overflow-wrap: anywhere;
}

.bgi-team-card-note {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

/* 两行三列最多六个标签；每个标签等宽，省略内容悬停可看全文。 */
.bgi-team-card-tags {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px;
  min-width: 0;
}

.bgi-team-card-tags .bgi-team-scene-tag {
  box-sizing: border-box;
  display: block;
  width: 100%;
  max-width: 100%;
  margin-inline-end: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: center;
}

.bgi-team-card--default .bgi-team-card-tags {
  grid-template-columns: minmax(0, 1fr);
}

.bgi-team-card-tags .bgi-team-default-scene {
  text-align: left;
}

/* 匹配场景标签：按场景类型着色，带同色系边框。 */
.bgi-team-scene-tag--blue {
  border-color: #1677ff !important;
  background: #e6f4ff !important;
  color: #0958d9 !important;
}

.bgi-team-scene-tag--green {
  border-color: #52c41a !important;
  background: #f6ffed !important;
  color: #237804 !important;
}

.bgi-team-scene-tag--orange {
  border-color: #fa8c16 !important;
  background: #fff7e6 !important;
  color: #d46b08 !important;
}

.bgi-team-scene-tag--red {
  border-color: #ff4d4f !important;
  background: #fff1f0 !important;
  color: #cf1322 !important;
}

.bgi-team-scene-tag--purple {
  border-color: #722ed1 !important;
  background: #f9f0ff !important;
  color: #531dab !important;
}

.bgi-team-scene-tag--gold {
  border-color: #d4a017 !important;
  background: #fffbe6 !important;
  color: #8d6400 !important;
}

.bgi-team-scene-tag--neutral {
  border-color: #8c8c8c !important;
  background: #fafafa !important;
  color: #000 !important;
}
/* 场景条件行：标签固定、控件等宽铺开，长标签不换行（避免控件被挤到下一行） */
.bgi-condition-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--ant-color-border-secondary);
  border-radius: 8px;
  background: var(--ant-color-fill-quaternary);
}

.bgi-condition-label {
  flex: 0 0 auto;
  white-space: nowrap;
  color: var(--ant-color-text-secondary);
}

.bgi-condition-field {
  flex: 1 1 0;
  min-width: 0;
}

.bgi-condition-remove {
  flex: 0 0 auto;
}

@media (prefers-reduced-motion: reduce) {
  .bgi-team-card,
  .bgi-team-card-drag-area {
    transition: none;
  }
}
</style>
