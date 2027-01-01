<script setup lang="ts">
import { computed, ref } from 'vue'
import type { UserActions } from './userActions'
import type { Catalogs } from './useCatalogs'
import type { Entry } from '../../shared/queue'
import {
  freeInstanceName,
  freeRunWeekdays,
  isFreeGroupKind,
  normalizeRunWeekdays,
  type FlowsConfig,
  type FreeFlowConfigKey,
  type FreeItem,
  type RunWeekday,
} from '../../shared/flows'
import FlowQueuePane from './FlowQueuePane.vue'
import GroupProjects from './GroupProjects.vue'

/**
 * 一段自由流程（日常前或日常后）的完整卡片。
 *
 * 两段流程渲染的是同一个组件：左侧队列 + 右侧 ProjectEditor、开关、空态与移除
 * 确认全部一致；所选项目与展开状态是组件实例私有的，互不串选、互不改写对方的
 * `items`。内部配置键由 `flowKey` 指定：freeBefore=日常前，free=日常后（旧字段）。
 */
const props = defineProps<{
  flowKey: FreeFlowConfigKey
  index: number
  flows: FlowsConfig
  editor: UserActions
  catalogs: Catalogs
  t: (key: string, params?: Record<string, string | number>) => string
  update: (mutator: (draft: FlowsConfig) => void) => Promise<void>
  disabled?: boolean
  /** 窄屏模式只改布局：右栏隐藏，所选行详情在队列内展开。 */
  narrow?: boolean
}>()

const expanded = ref(true)
const selectedFreeUid = ref<string | number | null>(null)
const flow = computed(() => props.flows[props.flowKey])
const titleKey = computed(() =>
  props.flowKey === 'freeBefore' ? 'bettergiFlowFreeBefore' : 'bettergiFlowFree'
)
const enabledKey = computed(() =>
  props.flowKey === 'freeBefore' ? 'bettergiFlowFreeBeforeEnabled' : 'bettergiFlowFreeEnabled'
)
/** 原有「自由流程」卡片保留旧 DOM id，避免破坏既有锚点/测试。 */
const sectionId = computed(() =>
  props.flowKey === 'freeBefore' ? 'bgi-flow-free-before' : 'bgi-flow-free'
)
const accountKey = computed(
  () => `${props.editor.panel.target.scriptId ?? ''}:${props.editor.panel.target.userId ?? ''}`
)
const selectedFree = computed(
  () =>
    flow.value.items.find((item, index) => freeRowUid(item, index) === selectedFreeUid.value) || null
)
const selectedFreeRow = computed<Entry | null>(() => {
  if (!selectedFree.value) return null
  const index = flow.value.items.indexOf(selectedFree.value)
  return freeToEntry(selectedFree.value, index)
})

function freeInstance(item: FreeItem | null): string {
  return item ? freeInstanceName(item, flow.value.items) : ''
}

function freeItemsForRow(row: Entry): FreeItem[] {
  const item = flow.value.items.find((entry, index) => freeRowUid(entry, index) === row.uid)
  return item ? [item] : []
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

function toggleEnabled(value: boolean) {
  void props.update(draft => {
    draft[props.flowKey].enabled = value
  })
}

/** 只有以完整自定义配置组身份加入的条目才有组级运行日。 */
function weekdaysForItem(item: FreeItem | null): RunWeekday[] | undefined {
  return item && isFreeGroupKind(item.kind) ? freeRunWeekdays(item) : undefined
}

function updateWeekdays(row: Entry, days: RunWeekday[]) {
  const targetUid = row.uid
  void props.update(draft => {
    const target = draft[props.flowKey].items.find(
      (entry, index) => freeRowUid(entry, index) === targetUid
    )
    if (!target || !isFreeGroupKind(target.kind)) return
    target.runWeekdays = normalizeRunWeekdays(days)
  })
}

function updateSelectedWeekdays(days: RunWeekday[]) {
  if (selectedFreeRow.value) updateWeekdays(selectedFreeRow.value, days)
}
</script>

<template>
  <article class="bgi-flow-card" :class="{ 'is-open': expanded }">
    <div class="bgi-flow-header">
      <button
        type="button"
        class="bgi-flow-toggle"
        :aria-expanded="expanded"
        :aria-controls="sectionId"
        @click="expanded = !expanded"
      >
        <span class="bgi-flow-chevron" aria-hidden="true">{{ expanded ? '▾' : '▸' }}</span>
        <span class="bgi-flow-index">{{ index }}</span>
        <span class="bgi-flow-name">{{ t(titleKey) }}</span>
        <span class="bgi-flow-summary">
          {{ flow.enabled
            ? t('bettergiFlowFreeCount', { count: flow.items.length })
            : t('bettergiFlowDisabled') }}
        </span>
      </button>
      <a-switch
        :checked="flow.enabled"
        :disabled="disabled"
        :aria-label="t(enabledKey)"
        @change="(v: unknown) => toggleEnabled(Boolean(v))"
      />
    </div>
    <div v-show="expanded" :id="sectionId" class="bgi-flow-body">
      <p v-if="!flow.enabled" class="bgi-flow-empty">{{ t('bettergiFlowFreeOffHint') }}</p>
      <template v-else>
        <!-- 与旧自由流程完全相同的左右分栏：左侧队列 + 右侧 ProjectEditor。 -->
        <div class="bgi-legacy-split" :class="{ 'is-narrow': narrow }">
          <div class="bgi-legacy-list-pane">
            <FlowQueuePane
              v-model="selectedFreeUid"
              mode="free"
              :flow-key="flowKey"
              :inline-mode="narrow"
              :flows="flows"
              :editor="editor"
              :catalogs="catalogs"
              :t="t"
              :update="update"
              :disabled="disabled"
            >
              <template #row-detail="{ row }: { row: Entry }">
                <div v-if="freeItemsForRow(row).length" class="bgi-inline-detail-pane">
                  <template
                    v-for="item in freeItemsForRow(row)"
                    :key="`free-inline:${row.uid}:${freeInstance(item)}:${accountKey}`"
                  >
                    <GroupProjects
                      :editor="editor"
                      :row="row"
                      :name="freeInstance(item)"
                      :catalogs="catalogs"
                      :disabled="disabled"
                      :t="t"
                      :weekdays="weekdaysForItem(item)"
                      @update:weekdays="(days: RunWeekday[]) => updateWeekdays(row, days)"
                    />
                  </template>
                </div>
              </template>
            </FlowQueuePane>
          </div>
          <div v-if="!narrow" class="bgi-legacy-detail-pane">
            <GroupProjects
              v-if="selectedFree && selectedFreeRow"
              :key="`free:${selectedFreeRow.uid}:${freeInstance(selectedFree)}:${accountKey}`"
              :editor="editor"
              :row="selectedFreeRow"
              :name="freeInstance(selectedFree)"
              :catalogs="catalogs"
              :disabled="disabled"
              :t="t"
              :weekdays="weekdaysForItem(selectedFree)"
              @update:weekdays="updateSelectedWeekdays"
            />
            <div v-else class="bgi-legacy-detail-empty">
              {{ flow.items.length ? t('bettergiFlowPickFree') : t('bettergiFlowFreeEmpty') }}
            </div>
          </div>
        </div>
      </template>
    </div>
  </article>
</template>

<style scoped>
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
.bgi-flow-empty { padding: 16px; text-align: center; opacity: .7; }
.bgi-legacy-split { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr); gap: 16px; align-items: start; }
.bgi-legacy-list-pane { min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.bgi-legacy-detail-pane, .bgi-inline-detail-pane { min-width: 0; border: 1px solid var(--ant-color-border-secondary); border-radius: 8px; padding: 14px 16px; background: var(--ant-color-bg-container); }
.bgi-legacy-detail-pane { min-height: 240px; }
.bgi-inline-detail-pane { padding: 12px 14px; }
.bgi-legacy-split.is-narrow { grid-template-columns: minmax(0, 1fr); }
.bgi-legacy-detail-empty { min-height: 124px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; opacity: .68; text-align: center; line-height: 1.6; }
@media (max-width: 1100px) {
  .bgi-legacy-split { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 760px) {
  .bgi-flow-summary { display: none; }
}
</style>
