<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import type { UserActions } from './userActions'
import type { Catalogs, PathingNode } from './useCatalogs'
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

const props = defineProps<{ editor: UserActions; catalogs: Catalogs }>()

const flows = ref<FlowsConfig | null>(null)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const disabled = computed(() => props.editor.disabled.value || saving.value)
/** 展开状态纯界面，不写回任务配置；默认全部收起。 */
const expanded = reactive<Record<FlowKey, boolean>>({ activity: false, daily: false, free: true })
const drag = ref<{ list: 'stamina' | 'free'; index: number } | null>(null)
const freePickerOpen = ref(false)
const t = (key: string, params?: Record<string, string | number>) => props.editor.t(key, params)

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

function copy<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

async function persist(next: FlowsConfig, quiet = false) {
  saving.value = true
  if (!quiet) error.value = ''
  try {
    const response = await props.editor.post<{
      code: number
      data: { flows: FlowsConfig }
    }>('flows', { flows: next })
    flows.value = response.data.flows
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
      data: { flows: FlowsConfig; needsMigration?: boolean }
    }>('flows')
    flows.value = response.data.flows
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
          <div class="bgi-activity-grid">
            <div v-for="kind in ACTIVITY_ORDER" :key="kind" class="bgi-activity-card">
              <div class="bgi-activity-head">
                <span>{{ t(ACTIVITY_LABELS[kind]) }}</span>
                <a-switch
                  size="small"
                  :checked="flows.activity.tasks[kind].enabled"
                  :disabled="disabled || !flows.activity.enabled"
                  :aria-label="t(ACTIVITY_LABELS[kind])"
                  @change="(v: unknown) => toggleActivity(kind, Boolean(v))"
                />
              </div>
              <p>{{ t('bettergiFlowActivityTaskHint') }}</p>
            </div>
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
          <section class="bgi-daily-block">
            <header><span class="bgi-daily-step">2.1</span>{{ t('bettergiFlowStamina') }}</header>
            <p class="bgi-daily-help">{{ t('bettergiFlowStaminaHint') }}</p>
            <div
              class="bgi-stamina-list"
              role="list"
              :aria-label="t('bettergiFlowStamina')"
            >
              <div
                v-for="(item, index) in flows.daily.staminaOrder"
                :key="item.uid"
                class="bgi-stamina-row"
                :class="{ 'is-dragging': drag?.list === 'stamina' && drag.index === index }"
                role="listitem"
                draggable="true"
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
                <a-switch
                  size="small"
                  :checked="item.enabled"
                  :disabled="disabled || !flows.daily.enabled"
                  :aria-label="item.type"
                  @change="(v: unknown) => toggleStamina(item, Boolean(v))"
                />
              </div>
              <div v-if="!flows.daily.staminaOrder.length" class="bgi-flow-empty">
                {{ t('bettergiFlowStaminaEmpty') }}
              </div>
            </div>
          </section>

          <section class="bgi-daily-block">
            <header><span class="bgi-daily-step">2.2</span>{{ t('bettergiGroupResin') }}</header>
            <div class="bgi-resin-row">
              <a-switch
                size="small"
                :checked="flows.daily.resin.enabled"
                :disabled="disabled || !flows.daily.enabled"
                :aria-label="t('bettergiGroupResin')"
                @change="(v: unknown) => void update(draft => { draft.daily.resin.enabled = Boolean(v) })"
              />
              <span>{{ t('bettergiFlowResinEnabled') }}</span>
            </div>
            <label class="bgi-resin-pre">
              <a-switch
                :checked="flows.daily.resin.craftBeforeStamina"
                :disabled="disabled || !flows.daily.enabled || !flows.daily.resin.enabled"
                @change="(v: unknown) => void update(draft => { draft.daily.resin.craftBeforeStamina = Boolean(v) })"
              />
              <span>
                <strong>{{ t('bettergiFlowCraftBeforeStamina') }}</strong>
                <em>{{ t('bettergiFlowCraftBeforeStaminaHint') }}</em>
              </span>
            </label>
          </section>

          <section class="bgi-daily-block">
            <header><span class="bgi-daily-step">2.3</span>{{ t('bettergiFlowDailyRewards') }}</header>
            <p class="bgi-daily-help">{{ t('bettergiFlowDailyRewardsHint') }}</p>
            <div class="bgi-reward-list">
              <div v-for="(key, index) in REWARD_ORDER" :key="key" class="bgi-reward-row">
                <span class="bgi-reward-index">{{ index + 1 }}</span>
                <span class="bgi-reward-name">{{ t(REWARD_LABELS[key]) }}</span>
                <a-switch
                  size="small"
                  :checked="flows.daily.rewards[key]"
                  :disabled="disabled || !flows.daily.enabled"
                  :aria-label="t(REWARD_LABELS[key])"
                  @change="(v: unknown) => toggleReward(key, Boolean(v))"
                />
              </div>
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
            <div class="bgi-free-list" role="list">
              <div
                v-for="(item, index) in flows.free.items"
                :key="`${item.uid ?? item.name}:${index}`"
                class="bgi-stamina-row"
                :class="{ 'is-dragging': drag?.list === 'free' && drag.index === index }"
                role="listitem"
                draggable="true"
                @dragstart="onDragStart('free', index, $event)"
                @dragover.prevent
                @drop="onDrop('free', index, $event)"
                @dragend="drag = null"
              >
                <span class="bgi-drag-handle" aria-hidden="true">⋮⋮</span>
                <span class="bgi-stamina-index">{{ index + 1 }}</span>
                <span class="bgi-stamina-name">{{ freeLabel(item) }}</span>
                <span v-if="!isFreeEligibleName(item.name)" class="bgi-free-invalid">!</span>
                <a-switch
                  size="small"
                  :checked="item.enabled !== false"
                  :disabled="disabled"
                  :aria-label="freeLabel(item)"
                  @change="(v: unknown) => toggleFree(item, Boolean(v))"
                />
                <button
                  type="button"
                  class="bgi-row-remove"
                  :disabled="disabled"
                  :aria-label="`${t('bettergiFlowFreeRemove')} ${freeLabel(item)}`"
                  :title="t('bettergiFlowFreeRemove')"
                  @click="removeFree(index)"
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
            <p class="bgi-daily-help">{{ t('bettergiFlowFreeLegacyEditHint') }}</p>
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
@media (max-width: 760px) {
  .bgi-activity-grid { grid-template-columns: 1fr; }
  .bgi-flow-summary { display: none; }
}
</style>
