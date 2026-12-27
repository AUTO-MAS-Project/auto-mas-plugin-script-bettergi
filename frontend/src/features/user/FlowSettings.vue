<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import type { UserActions } from './userActions'
import type { Catalogs, PathingNode } from './useCatalogs'
import type { Boss, Domain, Option } from '../../shared/api'
import type { Entry } from '../../shared/queue'
import GroupSettings from './GroupSettings.vue'
import GroupProjects from './GroupProjects.vue'
import {
  ACTIVITY_ORDER,
  COMBAT_TYPES,
  REWARD_ORDER,
  dailySequence,
  isFreeEligibleName,
  moveStamina,
  type ActivityKind,
  type CombatType,
  type FlowKey,
  type FlowsConfig,
  type FreeItem,
  type RewardKey,
  type StaminaItem,
} from '../../shared/flows'

const props = defineProps<{
  editor: UserActions
  catalogs: Catalogs
  strategies: Option[]
  domains: Domain[]
  bosses: Boss[]
}>()

const flows = ref<FlowsConfig | null>(null)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const disabled = computed(() => props.editor.disabled.value || saving.value)
/** 展开状态纯界面，不写回任务配置；默认全部收起。 */
const expanded = reactive<Record<FlowKey, boolean>>({ activity: false, daily: false, free: true })
const drag = ref<{ list: 'stamina' | 'free'; index: number } | null>(null)
const freePickerOpen = ref(false)
/** 参数编辑采用“任务按钮单击展开”：每个作用域只展开一个设置面板。 */
const selectedActivity = ref<ActivityKind | null>(null)
const resinExpanded = ref(false)
const selectedReward = ref<RewardKey | null>(null)
const selectedStaminaUid = ref<string | null>(null)
const selectedFreeUid = ref<number | null>(null)
const planRaw = ref('')
const t = (key: string, params?: Record<string, string | number>) => props.editor.t(key, params)
const accountKey = computed(
  () => `${props.editor.panel.target.scriptId ?? ''}:${props.editor.panel.target.userId ?? ''}`
)

const ACTIVITY_LABELS: Record<ActivityKind, string> = {
  leyline_overflow: 'bettergiFlowActivityLeyline',
  material_overflow: 'bettergiFlowActivityMaterial',
  stygian_outbreak: 'bettergiFlowActivityStygian',
}
const REWARD_LABELS: Record<RewardKey, string> = {
  mail: 'bettergiGroupMail',
  serenitea: 'bettergiGroupTeapot',
  daily: 'bettergiGroupDailyReward',
}
const ACTIVITY_BASE_TYPES: Record<ActivityKind, CombatType> = {
  leyline_overflow: '自动地脉花',
  material_overflow: '自动秘境',
  stygian_outbreak: '自动幽境危战',
}
const ACTIVITY_FALLBACK_INSTANCE: Record<ActivityKind, string> = {
  leyline_overflow: '自动地脉花-活动-地脉移涌',
  material_overflow: '自动秘境-活动-盛材移涌',
  stygian_outbreak: '自动幽境危战-活动-幽境危战',
}
const STAMINA_GROUP: Record<CombatType, string> = {
  自动秘境: '自动秘境',
  自动地脉花: '自动地脉花',
  自动幽境危战: '自动幽境危战',
  自动首领讨伐: '自动首领讨伐',
}
const REWARD_GROUPS: Record<RewardKey, string> = {
  mail: '',
  serenitea: '领取尘歌壶奖励',
  daily: '领取每日奖励',
}

type PlanStep = { uid: string; name: string; settings?: Record<string, unknown> }
const planSteps = computed<PlanStep[]>(() => {
  try {
    const parsed = JSON.parse(planRaw.value || '[]')
    const list = Array.isArray(parsed) ? parsed : parsed?.steps
    return Array.isArray(list) ? list.filter((item): item is PlanStep => Boolean(item?.uid && item?.name)) : []
  } catch {
    return []
  }
})
const selectedStamina = computed(
  () => flows.value?.daily.staminaOrder.find(item => item.uid === selectedStaminaUid.value) || null
)
const selectedActivityTask = computed(() =>
  selectedActivity.value && flows.value
    ? flows.value.activity.tasks[selectedActivity.value]
    : null
)
const selectedFree = computed(() =>
  flows.value?.free.items.find((item, index) => freeRowUid(item, index) === selectedFreeUid.value) || null
)
const selectedFreeRow = computed<Entry | null>(() => {
  if (!selectedFree.value || !flows.value) return null
  const index = flows.value.free.items.indexOf(selectedFree.value)
  return freeToEntry(selectedFree.value, index)
})

function stepNameFor(uid: string, fallback: string) {
  return planSteps.value.find(step => step.uid === uid)?.name || fallback
}

function activityInstance(kind: ActivityKind) {
  const task = flows.value?.activity.tasks[kind]
  if (!task) return kind
  return stepNameFor(task.stepUid, ACTIVITY_FALLBACK_INSTANCE[kind])
}

function staminaInstance(item: StaminaItem) {
  return stepNameFor(item.uid, item.type)
}

function freeRowUid(item: FreeItem, index: number) {
  return Number.isFinite(Number(item.uid)) ? Number(item.uid) : 100000 + index
}

function freeToEntry(item: FreeItem, index: number): Entry {
  return {
    uid: freeRowUid(item, index),
    kind: item.kind,
    name: item.name,
    displayName: item.displayName,
    suffix: item.suffix,
    enabled: item.enabled !== false,
    step: item.step,
    planUid: item.planUid,
  }
}

function toggleActivityPanel(kind: ActivityKind) {
  selectedActivity.value = selectedActivity.value === kind ? null : kind
}
function toggleRewardPanel(key: RewardKey) {
  selectedReward.value = selectedReward.value === key ? null : key
}
function pickStamina(item: StaminaItem) {
  selectedStaminaUid.value = selectedStaminaUid.value === item.uid ? null : item.uid
}
function pickFree(item: FreeItem, index: number) {
  const uid = freeRowUid(item, index)
  selectedFreeUid.value = selectedFreeUid.value === uid ? null : uid
}

function copy<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

async function persist(next: FlowsConfig, quiet = false) {
  saving.value = true
  if (!quiet) error.value = ''
  try {
    const response = await props.editor.post<{
      code: number
      data: { flows: FlowsConfig; plan?: string }
    }>('flows', { flows: next })
    flows.value = response.data.flows
    if (response.data.plan !== undefined) planRaw.value = response.data.plan || ''
  } catch (cause) {
    if (!quiet) {
      error.value = cause instanceof Error ? cause.message : String(cause)
      props.editor.report(cause)
    }
    throw cause
  } finally {
    saving.value = false
  }
}

async function load() {
  if (!props.editor.panel.target.scriptId || !props.editor.panel.target.userId) return
  loading.value = true
  error.value = ''
  try {
    const response = await props.editor.get<{
      code: number
      data: { flows: FlowsConfig; needsMigration?: boolean; plan?: string }
    }>('flows')
    flows.value = response.data.flows
    planRaw.value = response.data.plan || String(props.editor.values.value.one_dragon?.plan || '')
    if (response.data.needsMigration) {
      // 首次打开：把旧队列的确定性迁移结果落库；旧字段仍保留供当前运行器使用。
      await persist(copy(response.data.flows), true).catch(() => undefined)
    }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    loading.value = false
  }
}

async function update(mutator: (draft: FlowsConfig) => void) {
  if (!flows.value || saving.value) return
  const before = copy(flows.value)
  const next = copy(flows.value)
  mutator(next)
  flows.value = next
  try {
    await persist(next)
  } catch {
    // 权威回滚：保存失败不留下假的 UI 状态。
    flows.value = before
  }
}

function toggleFlow(key: FlowKey, value: boolean) {
  void update(draft => {
    draft[key].enabled = value
  })
}

function toggleActivity(kind: ActivityKind, value: boolean) {
  void update(draft => {
    draft.activity.tasks[kind].enabled = value
  })
}

function toggleStamina(item: StaminaItem, value: boolean) {
  void update(draft => {
    const target = draft.daily.staminaOrder.find(x => x.uid === item.uid)
    if (target) target.enabled = value
  })
}

function toggleReward(key: RewardKey, value: boolean) {
  void update(draft => {
    draft.daily.rewards[key] = value
  })
}

function toggleFree(item: FreeItem, value: boolean) {
  void update(draft => {
    const target = draft.free.items.find(x => x.uid === item.uid && x.name === item.name)
    if (target) target.enabled = value
  })
}

async function reorderStamina(from: number, to: number) {
  if (from === to) return
  await update(draft => {
    draft.daily.staminaOrder = moveStamina(draft.daily.staminaOrder, from, to)
  })
}

function moveFree(from: number, to: number) {
  if (from === to) return
  void update(draft => {
    if (from < 0 || to < 0 || from >= draft.free.items.length || to >= draft.free.items.length) return
    draft.free.items.splice(to, 0, ...draft.free.items.splice(from, 1))
  })
}

function onDragStart(list: 'stamina' | 'free', index: number, event: DragEvent) {
  drag.value = { list, index }
  event.dataTransfer?.setData('text/plain', `${list}:${index}`)
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}

function onDrop(list: 'stamina' | 'free', to: number, event: DragEvent) {
  event.preventDefault()
  const source = drag.value
  drag.value = null
  if (!source || source.list !== list) return
  if (list === 'stamina') void reorderStamina(source.index, to)
  else moveFree(source.index, to)
}

function freeLabel(item: FreeItem) {
  return item.displayName || item.name
}

type FreeCandidate = { kind: FreeItem['kind']; name: string; label: string }

function collectPathing(nodes: PathingNode[], out: FreeCandidate[]) {
  for (const node of nodes) {
    for (const file of node.files || []) {
      if (isFreeEligibleName(file)) out.push({ kind: 'pathing', name: file, label: file.split('/').pop() || file })
    }
    collectPathing(node.dirs || [], out)
  }
}

const freeCandidates = computed<FreeCandidate[]>(() => {
  const out: FreeCandidate[] = []
  const seen = new Set<string>()
  const push = (kind: FreeItem['kind'], option: { label?: string; value: string }) => {
    const name = String(option.value || '').trim()
    const key = `${kind}:${name}`
    if (!name || seen.has(key) || !isFreeEligibleName(name)) return
    seen.add(key)
    out.push({ kind, name, label: option.label || name })
  }
  for (const option of props.catalogs.scriptGroups.value) push('scriptgroup', option)
  for (const option of props.catalogs.jsScripts.value) push('js', option)
  for (const option of props.catalogs.keyMouseScripts.value) push('keymouse', option)
  const pathingCandidates: FreeCandidate[] = []
  collectPathing(props.catalogs.pathingDirs?.value || [], pathingCandidates)
  for (const item of pathingCandidates) {
    const key = `pathing:${item.name}`
    if (!seen.has(key) && isFreeEligibleName(item.name)) {
      seen.add(key)
      out.push(item)
    }
  }
  return out
})

function addFree(candidate: FreeCandidate) {
  freePickerOpen.value = false
  void update(draft => {
    const maxUid = draft.free.items.reduce((max, item) => Math.max(max, Number(item.uid || 0)), 0)
    draft.free.items.push({
      uid: maxUid + 1,
      kind: candidate.kind,
      name: candidate.name,
      displayName: candidate.label !== candidate.name ? candidate.label : undefined,
      enabled: true,
    })
  })
}

function removeFree(index: number) {
  void update(draft => {
    draft.free.items.splice(index, 1)
  })
}

function activitySummary() {
  if (!flows.value) return ''
  if (!flows.value.activity.enabled) return t('bettergiFlowDisabled')
  return t('bettergiFlowActivityUnavailable')
}

onMounted(() => void load())
// 来源切换/配置重载后重新读取（保存本身也会触发 revision；保存中不重复请求）。
watch(
  () => [props.editor.panel.target.scriptId, props.editor.panel.target.userId, props.editor.panel.configRevision.value],
  () => {
    if (!saving.value) void load()
  }
)
</script>

<template>
  <section class="bgi-flow-settings" :aria-busy="loading || saving">
    <div class="bgi-flow-settings-head">
      <div>
        <h4>{{ t('bettergiFlowSettingsTitle') }}</h4>
        <p>{{ t('bettergiFlowSettingsHint') }}</p>
      </div>
      <span v-if="saving" class="bgi-flow-saving">{{ t('bettergiFlowSaving') }}</span>
    </div>
    <a-alert
      type="info"
      show-icon
      :message="t('bettergiFlowSettingsNotice')"
      :description="t('bettergiFlowSettingsNoticeDesc')"
    />
    <a-alert v-if="error" type="error" show-icon :message="error" />

    <div v-if="loading && !flows" class="bgi-flow-loading">{{ t('bettergiFlowLoading') }}</div>
    <template v-else-if="flows">
      <!-- ① 活动流程 -->
      <article class="bgi-flow-card" :class="{ 'is-open': expanded.activity }">
        <div class="bgi-flow-header">
          <button
            type="button"
            class="bgi-flow-toggle"
            :aria-expanded="expanded.activity"
            :aria-controls="'bgi-flow-activity'"
            @click="expanded.activity = !expanded.activity"
          >
            <span class="bgi-flow-chevron" aria-hidden="true">{{ expanded.activity ? '▾' : '▸' }}</span>
            <span class="bgi-flow-index">1</span>
            <span class="bgi-flow-name">{{ t('bettergiFlowActivity') }}</span>
            <span class="bgi-flow-summary">{{ activitySummary() }}</span>
          </button>
          <a-switch
            :checked="flows.activity.enabled"
            :disabled="disabled"
            :aria-label="t('bettergiFlowActivityEnabled')"
            @change="(v: unknown) => toggleFlow('activity', Boolean(v))"
            @click.stop
          />
        </div>
        <div v-show="expanded.activity" id="bgi-flow-activity" class="bgi-flow-body">
          <div class="bgi-flow-native-warning">
            <strong>{{ t('bettergiFlowActivityGateTitle') }}</strong>
            <span>{{ t('bettergiFlowActivityGateDesc') }}</span>
          </div>
          <!-- 活动三任务：一行并排按钮；单击按钮下拉该任务独立参数。 -->
          <div class="bgi-task-row" role="tablist" :aria-label="t('bettergiFlowActivity')">
            <div v-for="kind in ACTIVITY_ORDER" :key="kind" class="bgi-task-tile" :class="{ 'is-active': selectedActivity === kind, 'is-on': flows.activity.tasks[kind].enabled }">
              <button
                type="button"
                class="bgi-task-button"
                role="tab"
                :aria-selected="selectedActivity === kind"
                :aria-expanded="selectedActivity === kind"
                :aria-controls="`bgi-param-activity-${kind}`"
                @click="toggleActivityPanel(kind)"
              >
                <span class="bgi-task-button-title">{{ t(ACTIVITY_LABELS[kind]) }}</span>
                <span class="bgi-task-button-meta">{{ flows.activity.tasks[kind].enabled ? t('bettergiFlowTaskOn') : t('bettergiFlowTaskOff') }} · {{ selectedActivity === kind ? '▴' : '▾' }}</span>
              </button>
              <a-switch
                size="small"
                :checked="flows.activity.tasks[kind].enabled"
                :disabled="disabled || !flows.activity.enabled"
                :aria-label="t(ACTIVITY_LABELS[kind])"
                @change="(v: unknown) => toggleActivity(kind, Boolean(v))"
                @click.stop
              />
            </div>
          </div>
          <div v-if="selectedActivity && selectedActivityTask" :id="`bgi-param-activity-${selectedActivity}`" class="bgi-task-params">
            <GroupSettings
              :key="`activity:${selectedActivity}:${selectedActivityTask.stepUid}:${accountKey}`"
              :editor="editor"
              :group="ACTIVITY_BASE_TYPES[selectedActivity]"
              :instance="activityInstance(selectedActivity)"
              :strategies="strategies"
              :domains="domains"
              :bosses="bosses"
              :disabled="disabled"
              :t="t"
            />
          </div>
        </div>
      </article>

      <!-- ② 日常流程 -->
      <article class="bgi-flow-card" :class="{ 'is-open': expanded.daily }">
        <div class="bgi-flow-header">
          <button
            type="button"
            class="bgi-flow-toggle"
            :aria-expanded="expanded.daily"
            aria-controls="bgi-flow-daily"
            @click="expanded.daily = !expanded.daily"
          >
            <span class="bgi-flow-chevron" aria-hidden="true">{{ expanded.daily ? '▾' : '▸' }}</span>
            <span class="bgi-flow-index">2</span>
            <span class="bgi-flow-name">{{ t('bettergiFlowDaily') }}</span>
            <span class="bgi-flow-summary">
              {{ flows.daily.enabled ? t('bettergiFlowDailyEnabledSummary') : t('bettergiFlowDisabled') }}
            </span>
          </button>
          <a-switch
            :checked="flows.daily.enabled"
            :disabled="disabled"
            :aria-label="t('bettergiFlowDailyEnabled')"
            @change="(v: unknown) => toggleFlow('daily', Boolean(v))"
            @click.stop
          />
        </div>
        <div v-show="expanded.daily" id="bgi-flow-daily" class="bgi-flow-body">
          <!-- 2.1 体力作战：先复用旧队列的左右分栏（左列表/右参数）。 -->
          <section class="bgi-daily-block">
            <header><span class="bgi-daily-step">2.1</span>{{ t('bettergiFlowStamina') }}</header>
            <p class="bgi-daily-help">{{ t('bettergiFlowStaminaHint') }}</p>
            <div class="bgi-legacy-split">
              <div class="bgi-legacy-list-pane">
                <div
                  class="bgi-stamina-list"
                  role="list"
                  :aria-label="t('bettergiFlowStamina')"
                >
                  <div
                    v-for="(item, index) in flows.daily.staminaOrder"
                    :key="item.uid"
                    class="bgi-stamina-row"
                    :class="{ 'is-dragging': drag?.list === 'stamina' && drag.index === index, 'is-picked': selectedStaminaUid === item.uid }"
                    role="listitem"
                    draggable="true"
                    tabindex="0"
                    :aria-label="`${item.type} ${t('bettergiFlowOpenParams')}`"
                    @click="pickStamina(item)"
                    @keydown.enter.prevent="pickStamina(item)"
                    @keydown.space.prevent="pickStamina(item)"
                    @dragstart="onDragStart('stamina', index, $event)"
                    @dragover.prevent
                    @drop="onDrop('stamina', index, $event)"
                    @dragend="drag = null"
                  >
                    <span class="bgi-drag-handle" title="拖拽排序" aria-hidden="true">⋮⋮</span>
                    <span class="bgi-stamina-index">{{ index + 1 }}</span>
                    <span class="bgi-stamina-name">{{ t(`bettergiGroup${
                      item.type === '自动秘境' ? 'Domain' :
                      item.type === '自动地脉花' ? 'LeyLine' :
                      item.type === '自动幽境危战' ? 'Stygian' : 'Boss'
                    }`) }}</span>
                    <span class="bgi-row-chevron" aria-hidden="true">{{ selectedStaminaUid === item.uid ? '▾' : '▸' }}</span>
                    <a-switch
                      size="small"
                      :checked="item.enabled"
                      :disabled="disabled || !flows.daily.enabled"
                      :aria-label="item.type"
                      @click.stop
                      @change="(v: unknown) => toggleStamina(item, Boolean(v))"
                    />
                  </div>
                  <div v-if="!flows.daily.staminaOrder.length" class="bgi-flow-empty">
                    {{ t('bettergiFlowStaminaEmpty') }}
                  </div>
                </div>
                <p class="bgi-daily-help bgi-legacy-tip">{{ t('bettergiFlowStaminaLegacyHint') }}</p>
              </div>
              <div class="bgi-legacy-detail-pane">
                <template v-if="selectedStamina">
                  <GroupSettings
                    :key="`stamina:${selectedStamina.uid}:${staminaInstance(selectedStamina)}:${accountKey}`"
                    :editor="editor"
                    :group="STAMINA_GROUP[selectedStamina.type]"
                    :instance="staminaInstance(selectedStamina)"
                    :strategies="strategies"
                    :domains="domains"
                    :bosses="bosses"
                    :disabled="disabled"
                    :t="t"
                  />
                </template>
                <div v-else class="bgi-legacy-detail-empty">{{ t('bettergiFlowPickStamina') }}</div>
              </div>
            </div>
          </section>

          <!-- 2.2 合成树脂：与活动任务一致的一行任务按钮，单击按钮下拉参数。 -->
          <section class="bgi-daily-block">
            <header><span class="bgi-daily-step">2.2</span>{{ t('bettergiGroupResin') }}</header>
            <p class="bgi-daily-help">{{ t('bettergiFlowResinTaskHint') }}</p>
            <div class="bgi-task-row" role="tablist" :aria-label="t('bettergiGroupResin')">
              <div class="bgi-task-tile" :class="{ 'is-active': resinExpanded, 'is-on': flows.daily.resin.enabled }">
                <button
                  type="button"
                  class="bgi-task-button"
                  role="tab"
                  :aria-selected="resinExpanded"
                  :aria-expanded="resinExpanded"
                  aria-controls="bgi-param-resin"
                  @click="resinExpanded = !resinExpanded"
                >
                  <span class="bgi-task-button-title">{{ t('bettergiGroupResin') }}</span>
                  <span class="bgi-task-button-meta">{{ flows.daily.resin.enabled ? t('bettergiFlowTaskOn') : t('bettergiFlowTaskOff') }} · {{ resinExpanded ? '▴' : '▾' }}</span>
                </button>
                <a-switch
                  size="small"
                  :checked="flows.daily.resin.enabled"
                  :disabled="disabled || !flows.daily.enabled"
                  :aria-label="t('bettergiGroupResin')"
                  @click.stop
                  @change="(v: unknown) => void update(draft => { draft.daily.resin.enabled = Boolean(v) })"
                />
              </div>
            </div>
            <div v-if="resinExpanded" id="bgi-param-resin" class="bgi-task-params">
              <label class="bgi-resin-pre bgi-resin-pre-box">
                <a-switch
                  :checked="flows.daily.resin.craftBeforeStamina"
                  :disabled="disabled || !flows.daily.enabled"
                  @change="(v: unknown) => void update(draft => { draft.daily.resin.craftBeforeStamina = Boolean(v) })"
                />
                <span>
                  <strong>{{ t('bettergiFlowCraftBeforeStamina') }}</strong>
                  <em>{{ t('bettergiFlowCraftBeforeStaminaHint') }}</em>
                </span>
              </label>
              <GroupSettings
                :key="`resin:${accountKey}`"
                :editor="editor"
                :group="'合成树脂'"
                :instance="'合成树脂'"
                :strategies="strategies"
                :domains="domains"
                :bosses="bosses"
                :disabled="disabled"
                :t="t"
              />
            </div>
          </section>

          <!-- 2.3 日常奖励：一行三个任务按钮，内部顺序固定；单击下拉各自参数。 -->
          <section class="bgi-daily-block">
            <header><span class="bgi-daily-step">2.3</span>{{ t('bettergiFlowDailyRewards') }}</header>
            <p class="bgi-daily-help">{{ t('bettergiFlowDailyRewardsHint') }}</p>
            <div class="bgi-task-row" role="tablist" :aria-label="t('bettergiFlowDailyRewards')">
              <div
                v-for="(key, index) in REWARD_ORDER"
                :key="key"
                class="bgi-task-tile"
                :class="{ 'is-active': selectedReward === key, 'is-on': flows.daily.rewards[key] }"
              >
                <button
                  type="button"
                  class="bgi-task-button"
                  role="tab"
                  :aria-selected="selectedReward === key"
                  :aria-expanded="selectedReward === key"
                  :aria-controls="`bgi-param-reward-${key}`"
                  @click="toggleRewardPanel(key)"
                >
                  <span class="bgi-task-button-title"><span class="bgi-reward-order">{{ index + 1 }}</span>{{ t(REWARD_LABELS[key]) }}</span>
                  <span class="bgi-task-button-meta">{{ flows.daily.rewards[key] ? t('bettergiFlowTaskOn') : t('bettergiFlowTaskOff') }} · {{ selectedReward === key ? '▴' : '▾' }}</span>
                </button>
                <a-switch
                  size="small"
                  :checked="flows.daily.rewards[key]"
                  :disabled="disabled || !flows.daily.enabled"
                  :aria-label="t(REWARD_LABELS[key])"
                  @click.stop
                  @change="(v: unknown) => toggleReward(key, Boolean(v))"
                />
              </div>
            </div>
            <div v-if="selectedReward" :id="`bgi-param-reward-${selectedReward}`" class="bgi-task-params">
              <GroupSettings
                v-if="REWARD_GROUPS[selectedReward]"
                :key="`reward:${selectedReward}:${accountKey}`"
                :editor="editor"
                :group="REWARD_GROUPS[selectedReward]"
                :instance="REWARD_GROUPS[selectedReward]"
                :strategies="strategies"
                :domains="domains"
                :bosses="bosses"
                :disabled="disabled"
                :t="t"
              />
              <p v-else class="bgi-flow-empty">{{ t('bettergiFlowMailNoParams') }}</p>
            </div>
          </section>
          <p class="bgi-daily-preview">{{ t('bettergiFlowActualOrder') }}：{{ dailySequence(flows).map(x => x.kind.startsWith('reward') ? t(REWARD_LABELS[x.kind.slice(7) as RewardKey]) : x.kind.startsWith('resin') ? t('bettergiGroupResin') : t(`bettergiGroup${
            x.label === '自动秘境' ? 'Domain' :
            x.label === '自动地脉花' ? 'LeyLine' :
            x.label === '自动幽境危战' ? 'Stygian' : 'Boss'
          }`)).join(' → ') || t('bettergiFlowDisabled') }}</p>
        </div>
      </article>

      <!-- ③ 自由流程 -->
      <article class="bgi-flow-card" :class="{ 'is-open': expanded.free }">
        <div class="bgi-flow-header">
          <button
            type="button"
            class="bgi-flow-toggle"
            :aria-expanded="expanded.free"
            aria-controls="bgi-flow-free"
            @click="expanded.free = !expanded.free"
          >
            <span class="bgi-flow-chevron" aria-hidden="true">{{ expanded.free ? '▾' : '▸' }}</span>
            <span class="bgi-flow-index">3</span>
            <span class="bgi-flow-name">{{ t('bettergiFlowFree') }}</span>
            <span class="bgi-flow-summary">
              {{ flows.free.enabled
                ? t('bettergiFlowFreeCount', { count: flows.free.items.length })
                : t('bettergiFlowDisabled') }}
            </span>
          </button>
          <a-switch
            :checked="flows.free.enabled"
            :disabled="disabled"
            :aria-label="t('bettergiFlowFreeEnabled')"
            @change="(v: unknown) => toggleFlow('free', Boolean(v))"
            @click.stop
          />
        </div>
        <div v-show="expanded.free" id="bgi-flow-free" class="bgi-flow-body">
          <p v-if="!flows.free.enabled" class="bgi-flow-empty">{{ t('bettergiFlowFreeOffHint') }}</p>
          <template v-else>
            <p class="bgi-daily-help">{{ t('bettergiFlowFreeHint') }}</p>
            <!-- 自由流程先复用旧队列的左右分栏：左侧队列 + 右侧 ProjectEditor。 -->
            <div class="bgi-legacy-split">
              <div class="bgi-legacy-list-pane">
                <div class="bgi-free-list" role="list">
                  <div
                    v-for="(item, index) in flows.free.items"
                    :key="`${item.uid ?? item.name}:${index}`"
                    class="bgi-stamina-row"
                    :class="{ 'is-dragging': drag?.list === 'free' && drag.index === index, 'is-picked': selectedFreeUid === freeRowUid(item, index) }"
                    role="listitem"
                    tabindex="0"
                    draggable="true"
                    :aria-label="`${freeLabel(item)} ${t('bettergiFlowOpenParams')}`"
                    @click="pickFree(item, index)"
                    @keydown.enter.prevent="pickFree(item, index)"
                    @keydown.space.prevent="pickFree(item, index)"
                    @dragstart="onDragStart('free', index, $event)"
                    @dragover.prevent
                    @drop="onDrop('free', index, $event)"
                    @dragend="drag = null"
                  >
                    <span class="bgi-drag-handle" aria-hidden="true">⋮⋮</span>
                    <span class="bgi-stamina-index">{{ index + 1 }}</span>
                    <span class="bgi-stamina-name">{{ freeLabel(item) }}</span>
                    <span v-if="!isFreeEligibleName(item.name)" class="bgi-free-invalid">!</span>
                    <span class="bgi-row-chevron" aria-hidden="true">{{ selectedFreeUid === freeRowUid(item, index) ? '▾' : '▸' }}</span>
                    <a-switch
                      size="small"
                      :checked="item.enabled !== false"
                      :disabled="disabled"
                      :aria-label="freeLabel(item)"
                      @click.stop
                      @change="(v: unknown) => toggleFree(item, Boolean(v))"
                    />
                    <button
                      type="button"
                      class="bgi-row-remove"
                      :disabled="disabled"
                      :aria-label="`${t('bettergiFlowFreeRemove')} ${freeLabel(item)}`"
                      :title="t('bettergiFlowFreeRemove')"
                      @click.stop="removeFree(index)"
                    >×</button>
                  </div>
                  <div v-if="!flows.free.items.length" class="bgi-flow-empty">
                    {{ t('bettergiFlowFreeEmpty') }}
                  </div>
                </div>
                <div class="bgi-free-add-row">
                  <a-button size="small" :disabled="disabled" @click="freePickerOpen = !freePickerOpen">
                    {{ freePickerOpen ? t('bettergiFlowFreeAddClose') : t('bettergiFlowFreeAdd') }}
                  </a-button>
                </div>
                <div v-if="freePickerOpen" class="bgi-free-picker">
                  <div v-if="!freeCandidates.length" class="bgi-flow-empty">{{ t('bettergiFlowFreeNoCandidates') }}</div>
                  <button
                    v-for="candidate in freeCandidates"
                    :key="`${candidate.kind}:${candidate.name}`"
                    type="button"
                    class="bgi-free-candidate"
                    :disabled="disabled"
                    @click="addFree(candidate)"
                  >
                    <span class="bgi-free-candidate-kind">{{ candidate.kind }}</span>
                    <span>{{ candidate.label }}</span>
                  </button>
                </div>
                <p class="bgi-daily-help bgi-legacy-tip">{{ t('bettergiFlowFreeLegacyEditHint') }}</p>
              </div>
              <div class="bgi-legacy-detail-pane">
                <GroupProjects
                  v-if="selectedFree && selectedFreeRow"
                  :key="`free:${selectedFreeRow.uid}:${selectedFreeRow.step || selectedFreeRow.name}:${accountKey}`"
                  :editor="editor"
                  :row="selectedFreeRow"
                  :name="selectedFree.step || selectedFree.name"
                  :catalogs="catalogs"
                  :disabled="disabled"
                  :t="t"
                />
                <div v-else class="bgi-legacy-detail-empty">
                  {{ flows.free.items.length ? t('bettergiFlowPickFree') : t('bettergiFlowFreeEmpty') }}
                </div>
              </div>
            </div>
          </template>
        </div>
      </article>
    </template>
  </section>
</template>

<style scoped>
.bgi-flow-settings { display: flex; flex-direction: column; gap: 12px; }
.bgi-flow-settings-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.bgi-flow-settings-head h4 { margin: 0 0 4px; font-size: 16px; font-weight: 650; }
.bgi-flow-settings-head p { margin: 0; opacity: .76; line-height: 1.6; }
.bgi-flow-saving { flex: none; font-size: 12px; opacity: .7; }
.bgi-flow-loading, .bgi-flow-empty { padding: 16px; text-align: center; opacity: .7; }
.bgi-flow-card { border: 1px solid var(--bgi-border, rgba(128,128,128,.24)); border-radius: 12px; overflow: hidden; background: var(--bgi-surface, transparent); }
.bgi-flow-card.is-open { border-color: rgba(64, 150, 255, .55); }
.bgi-flow-header { display: flex; align-items: center; gap: 12px; padding: 12px 14px; }
.bgi-flow-toggle { all: unset; box-sizing: border-box; flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; cursor: pointer; border-radius: 8px; padding: 4px; }
.bgi-flow-toggle:focus-visible { outline: 2px solid #4096ff; outline-offset: 2px; }
.bgi-flow-chevron { flex: none; width: 16px; text-align: center; opacity: .8; }
.bgi-flow-index { flex: none; width: 24px; height: 24px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; background: rgba(64,150,255,.16); color: #4096ff; font-weight: 700; font-size: 12px; }
.bgi-flow-name { flex: none; font-weight: 650; }
.bgi-flow-summary { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; opacity: .7; font-size: 13px; }
.bgi-flow-body { border-top: 1px solid rgba(128,128,128,.18); padding: 14px; display: flex; flex-direction: column; gap: 14px; }
.bgi-flow-native-warning { border-radius: 8px; padding: 10px 12px; background: rgba(250,173,20,.1); display: flex; flex-direction: column; gap: 4px; line-height: 1.55; font-size: 13px; }
.bgi-activity-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.bgi-activity-card { border: 1px solid rgba(128,128,128,.22); border-radius: 10px; padding: 10px 12px; }
.bgi-activity-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-weight: 600; }
.bgi-activity-card p { margin: 6px 0 0; font-size: 12px; opacity: .7; line-height: 1.5; }
.bgi-daily-block { border: 1px solid rgba(128,128,128,.18); border-radius: 10px; padding: 12px; }
.bgi-daily-block > header { display: flex; align-items: center; gap: 8px; font-weight: 650; margin-bottom: 8px; }
.bgi-daily-step { color: #4096ff; font-variant-numeric: tabular-nums; }
.bgi-daily-help { margin: 4px 0 8px; opacity: .72; font-size: 13px; line-height: 1.55; }
.bgi-stamina-list, .bgi-free-list, .bgi-reward-list { display: flex; flex-direction: column; gap: 6px; }
.bgi-stamina-row, .bgi-reward-row { display: flex; align-items: center; gap: 10px; border: 1px solid rgba(128,128,128,.2); border-radius: 8px; padding: 8px 10px; background: rgba(128,128,128,.04); }
.bgi-stamina-row { cursor: grab; }
.bgi-stamina-row.is-dragging { opacity: .45; }
.bgi-stamina-row:active { cursor: grabbing; }
.bgi-drag-handle { opacity: .5; user-select: none; letter-spacing: -2px; }
.bgi-stamina-index, .bgi-reward-index { width: 20px; height: 20px; flex: none; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; background: rgba(128,128,128,.15); }
.bgi-stamina-name, .bgi-reward-name { flex: 1; min-width: 0; }
.bgi-free-invalid { color: #ff4d4f; font-weight: 700; }
.bgi-row-remove { border: 0; background: transparent; color: inherit; cursor: pointer; padding: 2px 6px; border-radius: 6px; opacity: .66; font-size: 16px; line-height: 1; }
.bgi-row-remove:hover:not(:disabled) { opacity: 1; background: rgba(255,77,79,.12); color: #ff4d4f; }
.bgi-row-remove:disabled { cursor: not-allowed; opacity: .3; }
.bgi-free-add-row { display: flex; justify-content: flex-start; }
.bgi-free-picker { display: flex; flex-direction: column; gap: 4px; max-height: 260px; overflow: auto; padding: 8px; border: 1px solid rgba(128,128,128,.22); border-radius: 8px; }
.bgi-free-candidate { display: flex; align-items: center; gap: 8px; border: 0; background: transparent; color: inherit; text-align: left; padding: 7px 8px; border-radius: 6px; cursor: pointer; }
.bgi-free-candidate:hover:not(:disabled) { background: rgba(64,150,255,.1); }
.bgi-free-candidate:disabled { cursor: not-allowed; opacity: .5; }
.bgi-free-candidate-kind { flex: none; font-size: 11px; opacity: .62; min-width: 72px; }
.bgi-resin-row { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.bgi-resin-pre { display: flex; align-items: flex-start; gap: 8px; cursor: pointer; }
.bgi-resin-pre > span:last-child { display: flex; flex-direction: column; gap: 3px; line-height: 1.5; }
.bgi-resin-pre em { font-style: normal; font-size: 12px; opacity: .7; }
.bgi-daily-preview { margin: 0; padding: 8px 10px; border-radius: 8px; background: rgba(64,150,255,.07); font-size: 12px; line-height: 1.65; word-break: break-word; }
.bgi-task-row { display: flex; align-items: stretch; gap: 10px; flex-wrap: wrap; }
.bgi-task-tile { flex: 1 1 180px; min-width: 0; display: flex; align-items: center; gap: 8px; border: 1px solid rgba(128,128,128,.24); border-radius: 10px; padding: 8px 10px 8px 0; background: rgba(128,128,128,.035); transition: border-color .15s ease, background .15s ease, box-shadow .15s ease; }
.bgi-task-tile.is-on { background: rgba(64,150,255,.055); }
.bgi-task-tile.is-active { border-color: #4096ff; box-shadow: 0 0 0 1px rgba(64,150,255,.16); background: rgba(64,150,255,.1); }
.bgi-task-button { all: unset; box-sizing: border-box; flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 5px; padding: 5px 6px 5px 12px; border-radius: 8px; cursor: pointer; }
.bgi-task-button:focus-visible { outline: 2px solid #4096ff; outline-offset: 1px; }
.bgi-task-button-title { display: inline-flex; align-items: center; gap: 7px; max-width: 100%; font-weight: 650; line-height: 1.4; }
.bgi-task-button-meta { font-size: 12px; opacity: .68; white-space: nowrap; }
.bgi-reward-order { width: 19px; height: 19px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; background: rgba(128,128,128,.16); }
.bgi-task-params { margin-top: 10px; border: 1px solid rgba(64,150,255,.28); border-radius: 10px; padding: 12px; background: rgba(64,150,255,.035); animation: bgi-flow-drop .18s ease-out; }
@keyframes bgi-flow-drop { from { opacity: 0; transform: translateY(-5px); } to { opacity: 1; transform: translateY(0); } }
.bgi-legacy-split { display: grid; grid-template-columns: minmax(250px, 0.85fr) minmax(0, 1.5fr); gap: 14px; align-items: start; }
.bgi-legacy-list-pane { min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.bgi-legacy-detail-pane { min-width: 0; border: 1px solid rgba(128,128,128,.2); border-radius: 10px; padding: 12px; background: rgba(128,128,128,.025); min-height: 150px; }
.bgi-legacy-detail-empty { min-height: 124px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; opacity: .68; text-align: center; line-height: 1.6; }
.bgi-legacy-tip { margin: 4px 0 0; }
.bgi-stamina-row.is-picked { border-color: #4096ff; background: rgba(64,150,255,.1); }
.bgi-stamina-row:focus-visible { outline: 2px solid #4096ff; outline-offset: 1px; }
.bgi-row-chevron { flex: none; font-size: 11px; opacity: .55; }
.bgi-reward-list:empty { display: none; }
.bgi-resin-pre-box { padding: 10px 12px; border: 1px dashed rgba(128,128,128,.28); border-radius: 8px; margin: 0 0 12px; background: rgba(128,128,128,.035); }
@media (max-width: 760px) {
  .bgi-activity-grid { grid-template-columns: 1fr; }
  .bgi-flow-summary { display: none; }
  .bgi-legacy-split { grid-template-columns: 1fr; }
  .bgi-task-tile { flex-basis: 150px; }
}
</style>
