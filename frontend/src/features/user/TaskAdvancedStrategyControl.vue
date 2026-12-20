<script setup lang="ts">
import { computed, ref } from 'vue'
import { EditOutlined } from '@ant-design/icons-vue'
import type { Option } from '../../shared/api'
import type { UserActions } from './userActions'
import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  effectiveAdvancedStrategyName,
  normalizeAdvancedStrategies,
  type AdvancedStrategySavePayload,
} from '../../shared/advancedStrategies'
import {
  assignedTaskAdvancedStrategy,
  normalizeTaskAdvancedAssignments,
  withTaskAdvancedAssignment,
} from '../../shared/taskAdvancedStrategies'
import { saveTaskFields } from '../../shared/taskFields'
import TeamAdvancedStrategyModal from './TeamAdvancedStrategyModal.vue'

/**
 * 单个战斗任务队伍栏的「高级策略」按钮。
 * 打开与队伍配置相同的弹窗，保存时把选中策略写入该任务自己的映射键，
 * 同时保存策略定义以及可能因删除策略而回落的队伍引用。
 */
const props = withDefaults(
  defineProps<{
    editor: UserActions
    t: (key: string) => string
    assignmentKey: string
    disabled?: boolean
    size?: 'small' | 'middle' | 'large'
  }>(),
  { disabled: false, size: 'middle' }
)

const modalOpen = ref(false)
const saving = ref(false)
const oneDragon = computed(() => props.editor.values.value.OneDragon ?? {})

function rawTeamRows(): Record<string, unknown>[] {
  const raw = oneDragon.value.Teams
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
    return Array.isArray(parsed)
      ? parsed.filter(
          (item): item is Record<string, unknown> =>
            !!item && typeof item === 'object' && !Array.isArray(item)
        )
      : []
  } catch {
    return []
  }
}

const teamRows = computed(rawTeamRows)
const advancedStrategies = computed(() =>
  normalizeAdvancedStrategies(
    oneDragon.value.AdvancedStrategies,
    teamRows.value.map(row => row.advancedStrategy)
  )
)
const assigned = computed(() =>
  assignedTaskAdvancedStrategy(
    oneDragon.value.TaskAdvancedStrategies,
    props.assignmentKey,
    advancedStrategies.value
  )
)
const displayName = computed(
  () => assigned.value || props.t('bettergiTeamAdvancedFollow')
)
const initialSelected = computed(
  () => assigned.value || DEFAULT_ADVANCED_STRATEGY_NAME
)
function openModal() {
  if (props.disabled) return
  modalOpen.value = true
}

async function saveAdvanced(payload: AdvancedStrategySavePayload) {
  if (saving.value) return
  saving.value = true
  try {
    await props.editor.runOperation(async () => {
      const selected = effectiveAdvancedStrategyName(
        payload.selected,
        payload.strategies
      )
      const nextTeams = teamRows.value.map((row, index) => ({
        ...row,
        advancedStrategy: effectiveAdvancedStrategyName(
          payload.assignments[index],
          payload.strategies
        ),
      }))
      const nextTaskMap = withTaskAdvancedAssignment(
        normalizeTaskAdvancedAssignments(
          oneDragon.value.TaskAdvancedStrategies,
          payload.strategies
        ),
        props.assignmentKey,
        selected
      )
      await saveTaskFields(props.editor, {
        AdvancedStrategies: JSON.stringify(payload.strategies),
        Teams: JSON.stringify(nextTeams),
        DefaultAdvancedStrategy: DEFAULT_ADVANCED_STRATEGY_NAME,
        TaskAdvancedStrategies: nextTaskMap,
      })
      modalOpen.value = false
    })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <a-tooltip :title="t('bettergiAdvancedEditTip')">
    <a-button
      class="bgi-task-advanced-button"
      :class="{ 'is-following': !assigned }"
      block
      :size="props.size"
      :disabled="props.disabled"
      @click="openModal"
    >
      <template #icon><EditOutlined /></template>
      <span class="bgi-task-advanced-label">{{ displayName }}</span>
    </a-button>
  </a-tooltip>
  <TeamAdvancedStrategyModal
    v-if="modalOpen"
    v-model:open="modalOpen"
    :t="t"
    :strategies="advancedStrategies"
    :teams="teamRows"
    :target-index="-1"
    mode="task"
    :initial-selected="initialSelected"
    :saving="saving"
    @save="saveAdvanced"
  />
</template>

<style scoped>
.bgi-task-advanced-button {
  min-width: 0;
  max-width: 100%;
}

.bgi-task-advanced-label {
  display: inline-block;
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}

.bgi-task-advanced-button.is-following {
  color: var(--ant-color-text-secondary, rgba(0, 0, 0, 0.65));
}
</style>
