<script setup lang="ts">
import { computed, ref } from 'vue'
import { ImportOutlined } from '@ant-design/icons-vue'
import type { Option } from '../../shared/api'
import type { UserActions } from './userActions'
import { normalizeAdvancedStrategies } from '../../shared/advancedStrategies'
import {
  normalizeTaskAdvancedAssignments,
  withTaskAdvancedAssignment,
  type ImportedTeamSelection,
} from '../../shared/taskAdvancedStrategies'
import { saveTaskFields } from '../../shared/taskFields'
import TeamImportModal from './TeamImportModal.vue'

/**
 * 「从队伍配置导入」按钮：选中队伍后先持久化当前任务的高级策略选择，
 * 再把完整选择交给父组件写回当前行的队伍名称与战斗策略。
 */
const props = withDefaults(
  defineProps<{
    editor: UserActions
    t: (key: string) => string
    assignmentKey: string
    strategies: Option[]
    disabled?: boolean
    size?: 'small' | 'middle' | 'large'
  }>(),
  { disabled: false, size: 'middle' }
)

const emit = defineEmits<{ select: [payload: ImportedTeamSelection] }>()

const open = ref(false)
const saving = ref(false)
const oneDragon = computed(() => props.editor.values.value.OneDragon ?? {})
const advancedProfiles = computed(() =>
  normalizeAdvancedStrategies(oneDragon.value.AdvancedStrategies)
)

function openModal() {
  if (props.disabled) return
  open.value = true
}

async function applyImport(payload: ImportedTeamSelection) {
  if (saving.value) return
  saving.value = true
  try {
    let saved = false
    await props.editor.runOperation(async () => {
      const normalized = normalizeTaskAdvancedAssignments(
        oneDragon.value.TaskAdvancedStrategies,
        advancedProfiles.value
      )
      const next = withTaskAdvancedAssignment(
        normalized,
        props.assignmentKey,
        payload.advancedStrategy
      )
      await saveTaskFields(props.editor, { TaskAdvancedStrategies: next })
      saved = true
    })
    // 等全局保存态释放后再通知父组件写队伍/策略，否则自定义组的自动保存
    // 会因 runOperation 的 pending>0 被临时判成 disabled 而丢掉这三栏回填；
    // 等到下一宏任务确保父级已按 pending=0 重新渲染、传下来的 disabled 恢复为 false。
    if (saved) {
      await new Promise<void>(resolve => setTimeout(resolve, 0))
      emit('select', payload)
    }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <a-button
    class="bgi-task-import-button"
    block
    :size="props.size"
    :loading="saving"
    :disabled="props.disabled"
    @click="openModal"
  >
    <template #icon><ImportOutlined /></template>
    <span class="bgi-task-import-label">{{ t('bettergiTeamImportFromConfig') }}</span>
  </a-button>
  <TeamImportModal
    v-if="open"
    v-model:open="open"
    :editor="editor"
    :t="t"
    :strategies="strategies"
    @select="applyImport"
  />
</template>

<style scoped>
.bgi-task-import-button {
  min-width: 0;
  max-width: 100%;
}

.bgi-task-import-label {
  display: inline-block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}
</style>
