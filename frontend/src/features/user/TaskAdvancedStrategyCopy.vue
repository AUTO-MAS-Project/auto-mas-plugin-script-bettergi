<script setup lang="ts">
import { computed, ref } from 'vue'
import { CopyOutlined } from '@ant-design/icons-vue'
import type { UserActions } from './userActions'
import type { Value } from '../../shared/operations'
import {
  DEFAULT_ADVANCED_STRATEGY_NAME,
  advancedStrategyTaskSettings,
  normalizeAdvancedStrategies,
  type AdvancedStrategy,
  type AdvancedStrategyScope,
} from '../../shared/advancedStrategies'

/**
 * 「战斗策略高级」里的命名策略复制入口。
 * 只提取所选策略对当前任务适用且显式设置的字段，连同目标配置总开关交给父组件写入。
 */
const props = withDefaults(
  defineProps<{
    editor: UserActions
    t: (key: string) => string
    scope: Exclude<AdvancedStrategyScope, 'general'>
    /** 内置任务为共享默认的 enabled；自定义配置组为组级 autoFightEnabled。 */
    targetEnableKey: string
    disabled?: boolean
  }>(),
  { disabled: false }
)

const emit = defineEmits<{ copy: [values: Record<string, Value>] }>()

const selectedName = ref('')
const feedback = ref('')
const oneDragon = computed(() => props.editor.values.value.one_dragon ?? {})

function teamReferences(raw: unknown): unknown[] {
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
    return Array.isArray(parsed)
      ? parsed
          .filter(
            (item): item is Record<string, unknown> =>
              !!item && typeof item === 'object' && !Array.isArray(item)
          )
          .map(item => item.advancedStrategy)
      : []
  } catch {
    return []
  }
}

const strategies = computed<AdvancedStrategy[]>(() =>
  normalizeAdvancedStrategies(
    oneDragon.value.advanced_strategies,
    teamReferences(oneDragon.value.teams)
  )
)
const options = computed(() =>
  strategies.value.map(item => ({
    value: item.name,
    label:
      item.name === DEFAULT_ADVANCED_STRATEGY_NAME
        ? `${item.name}（${props.t('bettergiAdvancedDefaultBadge')}）`
        : item.name,
  }))
)
const selectedStrategy = computed(() =>
  strategies.value.find(item => item.name === selectedName.value)
)
const taskSettings = computed<Record<string, Value>>(() =>
  selectedStrategy.value
    ? advancedStrategyTaskSettings(selectedStrategy.value, props.scope)
    : {}
)
const fieldCount = computed(() => Object.keys(taskSettings.value).length)
const canCopy = computed(() => !!selectedStrategy.value && fieldCount.value > 0)

function choose(value: unknown) {
  selectedName.value = String(value ?? '')
  feedback.value = ''
}

function copy() {
  if (!canCopy.value || props.disabled) return
  emit('copy', {
    ...taskSettings.value,
    [props.targetEnableKey]: true,
  })
  feedback.value = props
    .t('bettergiAdvancedCopyDone')
    .replace('{name}', selectedName.value)
    .replace('{count}', String(fieldCount.value))
}
</script>

<template>
  <div class="bgi-advanced-copy">
    <div class="bgi-advanced-copy-heading">
      <CopyOutlined class="bgi-advanced-copy-icon" />
      <span>{{ t('bettergiAdvancedCopyTitle') }}</span>
    </div>
    <div class="bgi-advanced-copy-controls">
      <a-select
        class="bgi-advanced-copy-select"
        :value="selectedName || undefined"
        :options="options"
        :disabled="disabled"
        :placeholder="t('bettergiAdvancedCopyPlaceholder')"
        :aria-label="t('bettergiAdvancedCopyPlaceholder')"
        show-search
        option-filter-prop="label"
        @change="choose"
      />
      <a-button
        type="primary"
        class="bgi-advanced-copy-action"
        :disabled="disabled || !canCopy"
        @click="copy"
      >
        {{ t('bettergiAdvancedCopyAction') }}
      </a-button>
    </div>
    <div v-if="selectedStrategy && !fieldCount" class="bgi-advanced-copy-empty">
      {{ t('bettergiAdvancedCopyEmpty') }}
    </div>
    <div v-else-if="feedback" class="bgi-advanced-copy-done" role="status">
      {{ feedback }}
    </div>
    <div v-else class="bgi-advanced-copy-hint">
      {{ t('bettergiAdvancedCopyHint') }}
    </div>
  </div>
</template>

<style scoped>
.bgi-advanced-copy {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 10px 12px;
  border: 1px solid var(--ant-color-border-secondary, #d9d9d9);
  border-radius: 8px;
  background: var(--ant-color-fill-quaternary, rgba(128, 128, 128, 0.04));
}

.bgi-advanced-copy-heading {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--ant-color-text, #000);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
}

.bgi-advanced-copy-icon {
  color: var(--ant-color-primary, #1677ff);
}

.bgi-advanced-copy-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.bgi-advanced-copy-select {
  flex: 1 1 240px;
  min-width: 180px;
  max-width: 420px;
}

.bgi-advanced-copy-action {
  flex: none;
}

.bgi-advanced-copy-hint,
.bgi-advanced-copy-empty {
  color: var(--ant-color-text-tertiary, rgba(0, 0, 0, 0.45));
  font-size: 12px;
  line-height: 1.6;
}

.bgi-advanced-copy-empty {
  color: var(--ant-color-warning-text, #d48806);
}

.bgi-advanced-copy-done {
  color: var(--ant-color-success-text, #389e0d);
  font-size: 12px;
  line-height: 1.6;
}
</style>
