<script setup lang="ts">
import { QuestionCircleOutlined } from '@ant-design/icons-vue'
import type { Option } from '../../shared/api'
import type { UserActions } from './userActions'
import type { ImportedTeamSelection } from '../../shared/taskAdvancedStrategies'
import TaskAdvancedStrategyControl from './TaskAdvancedStrategyControl.vue'
import TeamImportButton from './TeamImportButton.vue'

/**
 * 战斗任务统一四栏：队伍名称、战斗策略、高级策略（弹窗）、从队伍配置导入。
 * 前两栏的输入控件由调用方通过插槽提供（内置纯文本 / 自定义组选队控件不同）。
 */
const props = withDefaults(
  defineProps<{
    editor: UserActions
    t: (key: string) => string
    strategies: Option[]
    assignmentKey: string
    disabled?: boolean
    teamLabel?: string
    strategyLabel?: string
    teamHelp?: string
    strategyHelp?: string
  }>(),
  {
    disabled: false,
    teamLabel: 'bettergiTeamNameColumn',
    strategyLabel: 'bettergiTeamStrategyColumn',
  }
)

const emit = defineEmits<{ 'import-team': [payload: ImportedTeamSelection] }>()
</script>

<template>
  <div class="bgi-task-team-row">
    <a-form-item class="bgi-task-team-col">
      <template #label>
        <span class="bgi-form-label">
          <span>{{ t(props.teamLabel) }}</span>
          <a-tooltip v-if="props.teamHelp" :title="t(props.teamHelp)">
            <QuestionCircleOutlined class="bgi-help-icon" />
          </a-tooltip>
        </span>
      </template>
      <slot name="team" />
    </a-form-item>
    <a-form-item class="bgi-task-team-col">
      <template #label>
        <span class="bgi-form-label">
          <span>{{ t(props.strategyLabel) }}</span>
          <a-tooltip v-if="props.strategyHelp" :title="t(props.strategyHelp)">
            <QuestionCircleOutlined class="bgi-help-icon" />
          </a-tooltip>
        </span>
      </template>
      <slot name="strategy" />
    </a-form-item>
    <a-form-item class="bgi-task-team-col">
      <template #label>
        <span class="bgi-form-label">{{ t('bettergiTeamAdvancedStrategyColumn') }}</span>
      </template>
      <TaskAdvancedStrategyControl
        :editor="editor"
        :t="t"
        :assignment-key="assignmentKey"
        :disabled="disabled"
        size="large"
      />
    </a-form-item>
    <a-form-item class="bgi-task-team-col">
      <template #label><span class="bgi-form-label">&nbsp;</span></template>
      <TeamImportButton
        :editor="editor"
        :t="t"
        :strategies="strategies"
        :assignment-key="assignmentKey"
        :disabled="disabled"
        size="large"
        @select="emit('import-team', $event)"
      />
    </a-form-item>
  </div>
</template>

<style scoped>
.bgi-task-team-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-items: start;
  gap: 12px;
  min-width: 0;
  margin-bottom: 12px;
}

.bgi-task-team-row :deep(.ant-form-item) {
  min-width: 0;
  margin-bottom: 0;
}

.bgi-task-team-row :deep(.bgi-picker-hit),
.bgi-task-team-row :deep(.bgi-picker-input) {
  min-width: 0;
}

@media (max-width: 1050px) {
  .bgi-task-team-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
