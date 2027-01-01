<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { UserActions } from './userActions'
import type { Catalogs } from './useCatalogs'
import type { DragonQueue } from './useDragonQueue'
import type { Entry, Kind } from '../../shared/queue'
import type { FlowsConfig, FreeFlowConfigKey, StaminaItem } from '../../shared/flows'
import DragonQueueView from './DragonQueue.vue'
import AddGroupModal from './AddGroupModal.vue'
import RenameGroupModal from './RenameGroupModal.vue'
import DuplicateGroupModal from './DuplicateGroupModal.vue'
import { useFlowLegacyQueue, type FlowQueueMode } from './useFlowLegacyQueue'

const props = defineProps<{
  mode: FlowQueueMode
  /** mode=free 时指定编辑 freeBefore（日常前）或 free（日常后）队列。 */
  flowKey?: FreeFlowConfigKey
  flows: FlowsConfig | null
  editor: UserActions
  catalogs: Catalogs
  t: (key: string, params?: Record<string, string | number>) => string
  update: (mutator: (draft: FlowsConfig) => void) => Promise<void>
  /** mode=stamina 的实例名；自由流程队列不使用。 */
  instanceName?: (item: StaminaItem) => string
  modelValue: string | number | null
  disabled?: boolean
  /** 窄屏模式：同一队列只展开一项，详情由父级通过 row-detail 插槽提供。 */
  inlineMode?: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string | number | null]
}>()

// FlowSettings 的 flowsRef 模板自动解包后传入；适配器内部始终读写同一响应对象。
const flowsRef = computed(() => props.flows)
const adapter = useFlowLegacyQueue({
  mode: props.mode,
  freeKey: props.flowKey ?? 'free',
  flows: flowsRef,
  editor: props.editor,
  catalogs: props.catalogs,
  t: props.t,
  update: props.update,
  instanceName: props.instanceName ?? ((item: StaminaItem) => item.type),
})
const queue = adapter as unknown as DragonQueue
const paneDisabled = computed(() => Boolean(props.disabled) || !adapter.editable.value)
/** 纯界面展开项，与 wide 模式的选中项分开，避免批量选择/程序化选中误开合。 */
const expandedUid = ref<number | null>(null)
watch(
  () => props.inlineMode,
  active => {
    // 切到窄屏时保留宽屏已选中的上下文；从窄屏切回宽屏则交还原有右栏。
    expandedUid.value = active ? (adapter.selectedUid.value ?? null) : null
  }
)
watch(adapter.selectedUid, uid => {
  if (!props.inlineMode) return
  // 新增、复制、删除等程序化改选会清掉旧展开项，但不会自动展开新项。
  if (expandedUid.value != null && expandedUid.value !== uid) expandedUid.value = null
})
function toggleInlineRow(row: Entry) {
  if (!props.inlineMode) return
  expandedUid.value = expandedUid.value === row.uid ? null : row.uid
}
const ADDABLE_KINDS: Record<FlowQueueMode, Kind[]> = {
  stamina: ['builtin'],
  free: ['scriptgroup', 'js', 'keymouse', 'pathing'],
}
const combatChoices = computed(() =>
  [
    ['自动秘境', 'bettergiGroupDomain'],
    ['自动地脉花', 'bettergiGroupLeyLine'],
    ['自动幽境危战', 'bettergiGroupStygian'],
    ['自动首领讨伐', 'bettergiGroupBoss'],
  ].map(([value, key]) => ({ value, label: props.t(key) }))
)
const flowLabel = computed(() => {
  if (props.mode === 'stamina') return props.t('bettergiFlowStamina')
  return props.t((props.flowKey ?? 'free') === 'freeBefore' ? 'bettergiFlowFreeBefore' : 'bettergiFlowFree')
})
const flowRemoveTitle = computed(() =>
  props.t('bettergiFlowRemoveTitle', { flow: flowLabel.value })
)

function onAddChoice(value: string) {
  adapter.add({ kind: 'builtin', key: value })
}

function rowKey(row: Entry): string | number {
  return props.mode === 'stamina' ? String(row.planUid ?? '') : row.uid
}

watch(
  () => props.modelValue,
  value => {
    const row = adapter.rows.value.find(entry => rowKey(entry) === value)
    if (row && adapter.selectedUid.value !== row.uid) adapter.selectedUid.value = row.uid
    if (!value) adapter.selectedUid.value = undefined
  },
  { immediate: true }
)
watch(adapter.selected, row => {
  emit('update:modelValue', row ? rowKey(row) : null)
})

const addOpen = ref(false)
const renameOpen = ref(false)
const renameTarget = ref<Entry | null>(null)
const duplicateOpen = ref(false)
const duplicateTarget = ref<Entry | null>(null)
const nameLocked = computed(() => renameTarget.value?.kind === 'builtin')

function openRename(row: Entry) {
  renameTarget.value = row
  renameOpen.value = true
}
function openDuplicate(row: Entry) {
  duplicateTarget.value = row
  duplicateOpen.value = true
}
function confirmDuplicate(suffix: string) {
  if (duplicateTarget.value) adapter.duplicate(duplicateTarget.value, suffix)
  duplicateTarget.value = null
}
function confirmRename(payload: { displayName: string; suffix: string }) {
  if (!renameTarget.value) return
  const target = adapter.rows.value.find(row => row.uid === renameTarget.value?.uid)
  if (target) adapter.rename(target, payload)
  renameTarget.value = null
}
function removeRow(row: Entry) {
  void props.editor.panel
    .confirm({
      title: flowRemoveTitle.value,
      message: props.t('bettergiFlowRemoveContent', { flow: flowLabel.value }),
      confirmText: props.t('confirm'),
      cancelText: props.t('cancel'),
      danger: true,
    })
    .then(result => {
      if (result.confirmed) adapter.remove(row)
    })
}
function removeRows(rows: Entry[]) {
  void props.editor.panel
    .confirm({
      title: props.t('bettergiFlowMultiRemoveTitle', { flow: flowLabel.value }),
      message: props.t('bettergiFlowMultiRemoveContent', { flow: flowLabel.value }),
      confirmText: props.t('bettergiMultiRemove'),
      cancelText: props.t('cancel'),
      danger: true,
    })
    .then(result => {
      if (result.confirmed) adapter.removeMany(rows)
    })
}
</script>

<template>
  <div class="bgi-flow-legacy-queue">
    <!-- 直接复用旧 DragonQueueList：工具栏、拖拽、多选、启停、重命名、另存、复制、删除全部原样。 -->
    <DragonQueueView
      :queue="queue"
      :disabled="paneDisabled"
      :t="t"
      :add-label="mode === 'stamina' ? t('bettergiFlowAddCombatTask') : t('add')"
      :create-blank-label="mode === 'free' ? t('bettergiFlowNewGroup') : undefined"
      :clear-label="t(mode === 'stamina' ? 'bettergiFlowClearCombatTasks' : 'bettergiFlowClearGroups')"
      :clear-confirm-title="t(mode === 'stamina' ? 'bettergiFlowClearCombatConfirm' : 'bettergiFlowClearGroupsConfirm')"
      :remove-label="flowRemoveTitle"
      :show-create-blank="mode === 'free'"
      :add-choices="mode === 'stamina' ? combatChoices : undefined"
      :inline-mode="inlineMode"
      :expanded-uid="expandedUid"
      @add="addOpen = true"
      @add-choice="onAddChoice"
      @duplicate="openDuplicate"
      @rename="openRename"
      @copy="(row: Entry) => adapter.duplicate(row)"
      @remove="removeRow"
      @remove-many="removeRows"
      @toggle-row="toggleInlineRow"
    >
      <template #row-detail="slotProps">
        <slot name="row-detail" v-bind="slotProps" />
      </template>
    </DragonQueueView>
    <AddGroupModal
      v-if="mode === 'free'"
      v-model:open="addOpen"
      :catalogs="catalogs"
      :queue="queue"
      :disabled="paneDisabled"
      :t="t"
      :allowed-kinds="ADDABLE_KINDS[mode]"
    />
    <RenameGroupModal
      v-model:open="renameOpen"
      :row="renameTarget"
      :name-locked="nameLocked"
      :t="t"
      @confirm="confirmRename"
    />
    <DuplicateGroupModal
      v-model:open="duplicateOpen"
      :row="duplicateTarget"
      :t="t"
      @confirm="confirmDuplicate"
    />
  </div>
</template>
