<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import draggable from 'vuedraggable'
import {
  ClearOutlined,
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  FileAddOutlined,
  HolderOutlined,
  PlusOutlined,
  SaveOutlined,
} from '@ant-design/icons-vue'
import { ConfirmActionButton, NoData } from '@auto-mas/ui'
import { kindTagClass, type Entry } from '../../shared/queue'
import type { DragonQueue } from './useDragonQueue'

const props = defineProps<{
  queue: DragonQueue
  disabled: boolean
  t: (key: string) => string
  /** 工具栏文案可由新流程覆盖；缺省保持旧队列原文案。 */
  addLabel?: string
  createBlankLabel?: string
  clearLabel?: string
  clearConfirmTitle?: string
  /** 新流程用当前流程名覆盖删除动作的提示；缺省保持旧队列的“从一条龙移除”。 */
  removeLabel?: string
  showCreateBlank?: boolean
  /** 提供时“添加”按钮改为下拉菜单，点击某项直接触发 addChoice。 */
  addChoices?: { value: string; label: string }[]
  /** 窄屏模式：列表不再限高，仅由父级受控展开一项内联详情。 */
  inlineMode?: boolean
  expandedUid?: number | null
}>()

const emit = defineEmits<{
  add: []
  duplicate: [row: Entry]
  rename: [row: Entry]
  copy: [row: Entry]
  remove: [row: Entry]
  /** 批量移除：由页面统一做二次确认后调用 `queue.removeMany`。 */
  removeMany: [rows: Entry[]]
  addChoice: [value: string]
  toggleRow: [row: Entry]
}>()

const rows = computed({
  get: () => props.queue.rows.value,
  set: (next: Entry[]) => props.queue.reorder(next),
})

const movable = computed(() => !props.disabled && props.queue.editable.value)
const creatingBlank = ref(false)
/** 拖拽期间及结束瞬间不把主区域点击当成展开/收起。 */
const dragging = ref(false)
let suppressClickAfterDrag = false
let dragClickTimer: ReturnType<typeof setTimeout> | undefined

function beginDrag() {
  if (dragClickTimer) {
    clearTimeout(dragClickTimer)
    dragClickTimer = undefined
  }
  suppressClickAfterDrag = false
  dragging.value = true
}

function endDrag() {
  dragging.value = false
  suppressClickAfterDrag = true
  dragClickTimer = setTimeout(() => {
    suppressClickAfterDrag = false
    dragClickTimer = undefined
  }, 0)
}

onBeforeUnmount(() => {
  if (dragClickTimer) clearTimeout(dragClickTimer)
})

/** 多选集合按行实例 uid 记录：同名多实例互不干扰。 */
const markedUids = ref<Set<number>>(new Set())
/** Shift 区间选择的锚点行 uid（普通/Ctrl 点击时更新）。 */
const anchorUid = ref(-1)

// 队列成员只由父级/composable 改；重建后同步清理已消失的 uid
watch(
  () => props.queue.rows.value.map(row => row.uid),
  uids => {
    const present = new Set(uids)
    const kept = [...markedUids.value].filter(uid => present.has(uid))
    if (kept.length !== markedUids.value.size) markedUids.value = new Set(kept)
  },
  { flush: 'sync' }
)

const markedRows = computed<Entry[]>(() =>
  props.queue.rows.value.filter(row => markedUids.value.has(row.uid))
)
/** 选中多于 1 行时才展示批量操作条（与 v5.10.0-beta.1 同口径）。 */
const hasMarked = computed(() => markedRows.value.length > 1)

function clearMarked() {
  markedUids.value = new Set()
  anchorUid.value = -1
}

/** 行点击：普通=选中看详情并设锚点；Ctrl=逐个切换；Shift=锚点行到当前行区间。 */
function pick(row: Entry, index: number, event: MouseEvent) {
  if (!props.queue.editable.value) return
  if (event.shiftKey) {
    const from = props.queue.rows.value.findIndex(item => item.uid === anchorUid.value)
    if (from < 0) {
      anchorUid.value = row.uid
      markedUids.value = new Set([row.uid])
      props.queue.selectedUid.value = row.uid
      return
    }
    const lo = Math.min(from, index)
    const hi = Math.max(from, index)
    markedUids.value = new Set(
      props.queue.rows.value.slice(lo, hi + 1).map(item => item.uid)
    )
    return
  }
  if (event.ctrlKey || event.metaKey) {
    anchorUid.value = row.uid
    const next = new Set(markedUids.value)
    if (next.has(row.uid)) next.delete(row.uid)
    else next.add(row.uid)
    markedUids.value = next
    return
  }
  markedUids.value = new Set()
  anchorUid.value = row.uid
  props.queue.selectedUid.value = row.uid
  // 窄屏只把普通单击作为开合；双击的第二下和拖拽收尾均不重复切换。
  if (!props.inlineMode || dragging.value || suppressClickAfterDrag || event.detail > 1) return
  emit('toggleRow', row)
}

function remove(row: Entry) {
  if (!movable.value) return
  emit('remove', row)
}

function rename(row: Entry) {
  if (!movable.value) return
  emit('rename', row)
}

async function createBlank() {
  if (!movable.value || creatingBlank.value) return
  creatingBlank.value = true
  try {
    await props.queue.createBlankCustomGroup()
  } finally {
    creatingBlank.value = false
  }
}

function removeMarked() {
  if (!movable.value || !markedRows.value.length) return
  emit('removeMany', markedRows.value)
}
function chooseAdd(info: { key: string | number }) {
  emit('addChoice', String(info.key))
}
</script>

<template>
  <div class="bettergi-groups-pane bettergi-groups-list-pane">
    <div class="bettergi-groups-toolbar">
      <a-space size="small">
        <a-dropdown v-if="addChoices?.length" :trigger="['click']" :disabled="!movable">
          <a-button type="primary" ghost size="small" :disabled="!movable">
            <template #icon><PlusOutlined /></template>
            {{ addLabel || t('bettergiAddToDragon') }}
          </a-button>
          <template #overlay>
            <a-menu @click="chooseAdd">
              <a-menu-item v-for="choice in addChoices" :key="choice.value">
                {{ choice.label }}
              </a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
        <a-button v-else type="primary" ghost size="small" :disabled="!movable" @click="emit('add')">
          <template #icon><PlusOutlined /></template>
          {{ addLabel || t('bettergiAddToDragon') }}
        </a-button>
        <a-button
          v-if="showCreateBlank !== false"
          size="small"
          :loading="creatingBlank"
          :disabled="!movable"
          @click="createBlank"
        >
          <template #icon><FileAddOutlined /></template>
          {{ createBlankLabel || t('bettergiNewCustomGroup') }}
        </a-button>
        <ConfirmActionButton
          size="small"
          danger
          tone="danger"
          :title="t('bettergiClearDragon')"
          :description="clearConfirmTitle || t('bettergiClearDragonTitle')"
          :ok-text="t('confirm')"
          :cancel-text="t('cancel')"
          :disabled="!movable || !rows.length"
          :confirm="() => queue.clear()"
        >
          <template #icon><ClearOutlined /></template>
          {{ clearLabel || t('bettergiClearDragon') }}
        </ConfirmActionButton>
      </a-space>
    </div>

    <!-- 多选批量条：选中多于 1 行时出现（与 v5.10.0-beta.1 同口径） -->
    <div v-if="hasMarked" class="bettergi-groups-multi-bar">
      <span class="bettergi-groups-multi-label">
        {{ t('bettergiMultiSelected') }}
        <a-tag size="small">{{ markedRows.length }}</a-tag>
      </span>
      <a-space size="small">
        <a-button size="small" :disabled="!movable" @click="queue.setEnabled(markedRows, true)">
          {{ t('bettergiMultiEnable') }}
        </a-button>
        <a-button size="small" :disabled="!movable" @click="queue.setEnabled(markedRows, false)">
          {{ t('bettergiMultiDisable') }}
        </a-button>
        <a-button size="small" danger :disabled="!movable" @click="removeMarked">
          <template #icon><DeleteOutlined /></template>
          {{ t('bettergiMultiRemove') }}
        </a-button>
      </a-space>
    </div>

    <NoData v-if="!rows.length" :description="t('emptyQueue')" />
    <draggable
      v-else
      v-model="rows"
      item-key="uid"
      handle=".group-row-drag-area"
      :animation="200"
      :disabled="!movable"
      ghost-class="group-row-ghost"
      chosen-class="group-row-chosen"
      drag-class="group-row-drag"
      class="bettergi-groups-list"
      :class="{ 'bettergi-groups-list--inline': inlineMode }"
      @start="beginDrag"
      @end="endDrag"
    >
      <template #item="{ element, index }: { element: Entry; index: number }">
        <div class="group-row-item">
          <div
            class="group-row"
            :class="{
              'group-row-selected': queue.selectedUid.value === element.uid,
              'group-row-multi': markedUids.has(element.uid),
              'group-row-disabled': !movable,
            }"
            :aria-expanded="inlineMode ? expandedUid === element.uid : undefined"
            @click="pick(element, index, $event)"
            @dblclick="rename(element)"
            @contextmenu.prevent="remove(element)"
          >
            <div class="group-row-drag-area">
              <HolderOutlined class="group-row-drag-handle" aria-hidden="true" />
              <span class="group-row-name">
                <a-tag size="small" class="group-row-kind-tag" :class="kindTagClass(element.kind)">
                  {{ queue.prefixLabel(element) }}
                </a-tag>
                <span class="group-row-label">{{ queue.label(element) }}</span>
              </span>
            </div>

            <span v-if="movable" class="group-row-actions" @click.stop @dblclick.stop>
              <a-tooltip :title="t('bettergiDuplicateAsNew')">
                <a-button
                  size="small"
                  type="text"
                  class="group-row-action-btn"
                  :aria-label="t('bettergiDuplicateAsNew')"
                  @click.stop="emit('duplicate', element)"
                >
                  <template #icon><SaveOutlined /></template>
                </a-button>
              </a-tooltip>
              <a-tooltip :title="t('bettergiRenameAsNew')">
                <a-button
                  size="small"
                  type="text"
                  class="group-row-action-btn"
                  :aria-label="t('bettergiRenameAsNew')"
                  @click.stop="emit('rename', element)"
                >
                  <template #icon><EditOutlined /></template>
                </a-button>
              </a-tooltip>
              <a-tooltip :title="t('bettergiCopySameAs')">
                <a-button
                  size="small"
                  type="text"
                  class="group-row-action-btn"
                  :aria-label="t('bettergiCopySameAs')"
                  @click.stop="emit('copy', element)"
                >
                  <template #icon><CopyOutlined /></template>
                </a-button>
              </a-tooltip>
              <a-tooltip :title="removeLabel || t('bettergiRemoveFromDragonTitle')">
                <a-button
                  size="small"
                  type="text"
                  danger
                  class="group-row-action-btn group-row-action-btn--danger"
                  :aria-label="removeLabel || t('bettergiRemoveFromDragonTitle')"
                  @click.stop="remove(element)"
                >
                  <template #icon><DeleteOutlined /></template>
                </a-button>
              </a-tooltip>
            </span>

            <div
              class="config-group-item-capsule group-row-capsule"
              :class="{ active: queue.enabled(element), disabled: !movable }"
              role="switch"
              :aria-checked="queue.enabled(element)"
              @click.stop="queue.toggle(element)"
              @dblclick.stop
            >
              <span class="config-group-item-dot"></span>
            </div>
            <span
              v-if="inlineMode"
              class="group-row-disclosure"
              :class="{ 'is-open': expandedUid === element.uid }"
              aria-hidden="true"
            >▾</span>
          </div>
          <Transition name="bgi-row-detail">
            <div v-if="inlineMode && expandedUid === element.uid" class="group-row-detail">
              <div class="group-row-detail-clip">
                <div class="group-row-detail-content">
                  <slot name="row-detail" :row="element" :index="index" />
                </div>
              </div>
            </div>
          </Transition>
        </div>
      </template>
    </draggable>
  </div>
</template>

<style scoped>
@import '../../styles/bettergiGroupTags.css';
@import '../../styles/bettergiQueueCapsule.css';

.bettergi-groups-pane {
  border: 1px solid var(--ant-color-border-secondary);
  border-radius: 8px;
  background: var(--ant-color-bg-container);
}

.bettergi-groups-list-pane {
  padding-bottom: 8px;
}

.bettergi-groups-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--ant-color-border-secondary);
}

.bettergi-groups-list {
  padding: 0 8px;
  max-height: 560px;
  overflow-y: auto;
}

.bettergi-groups-list--inline {
  max-height: none;
  overflow-y: visible;
}

.group-row-item {
  min-width: 0;
}

.group-row-detail {
  display: grid;
  grid-template-rows: 1fr;
}

.group-row-detail-clip {
  min-height: 0;
  overflow: hidden;
}

.group-row-detail-content {
  padding: 8px 2px 6px;
}

.group-row-disclosure {
  flex: 0 0 auto;
  width: 14px;
  text-align: center;
  font-size: 12px;
  opacity: 0.62;
  transform: rotate(-90deg);
  transition: transform 0.2s ease;
}

.group-row-disclosure.is-open {
  transform: rotate(0deg);
}

.bgi-row-detail-enter-active,
.bgi-row-detail-leave-active {
  transition:
    grid-template-rows 0.2s ease,
    opacity 0.2s ease;
}

.bgi-row-detail-enter-from,
.bgi-row-detail-leave-to {
  grid-template-rows: 0fr;
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .bgi-row-detail-enter-active,
  .bgi-row-detail-leave-active {
    transition: none;
  }

  .group-row-disclosure {
    transition: none;
  }
}

.group-row {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 8px;
  border: none;
  border-bottom: 1px solid var(--ant-color-border-secondary);
  border-radius: 6px;
  background: transparent;
  color: var(--ant-color-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    background-color 0.2s ease,
    border-color 0.2s ease;
}

.group-row:last-child {
  border-bottom: none;
}

.group-row:hover {
  background: var(--ant-color-fill-quaternary);
}

.group-row-selected {
  background: var(--ant-color-primary-bg);
}

.group-row-disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.group-row-chosen,
.group-row-drag {
  cursor: grabbing;
}

.group-row-ghost {
  opacity: 0.45;
  background: var(--ant-color-primary-bg);
}

.group-row-drag-area {
  flex: 2 1 auto;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: grab;
}

.group-row-drag-handle {
  flex: 0 0 auto;
  padding: 4px;
  border-radius: 4px;
  color: var(--ant-color-text-quaternary);
  font-size: 15px;
}

.group-row-name {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  overflow: hidden;
}

.group-row-kind-tag {
  margin-inline-end: 0;
  flex: 0 0 auto;
}

.group-row-label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-row-actions {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.group-row-action-btn {
  color: var(--ant-color-text-tertiary);
}

.group-row-action-btn:hover {
  color: var(--ant-color-primary);
}

.group-row-action-btn--danger:hover {
  color: var(--ant-color-error, #ff4d4f);
}

.group-row-capsule {
  flex: 0 0 auto;
}

.group-row-capsule.disabled {
  pointer-events: none;
}

/* 多选态：左侧主色条（与 v5.10.0-beta.1 的 outline + inset shadow 同观感） */
.group-row-multi {
  background: var(--ant-color-primary-bg);
  box-shadow: inset 2px 0 0 var(--ant-color-primary);
}

.bettergi-groups-multi-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 14px;
  border-bottom: 1px solid var(--ant-color-border-secondary);
  background: var(--ant-color-fill-quaternary);
}

.bettergi-groups-multi-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--ant-color-text-secondary);
}
</style>
