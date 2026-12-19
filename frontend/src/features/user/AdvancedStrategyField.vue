<script setup lang="ts">
import { computed } from 'vue'
import { QuestionCircleOutlined } from '@ant-design/icons-vue'
import type { Option } from '../../shared/api'
import {
  ADVANCED_SCOPE_SHORT_LABELS,
  type AdvancedSettingField,
} from '../../shared/advancedStrategies'
import type { Value } from '../../shared/operations'

/**
 * 高级策略里单个可继承设置项的编辑器。
 * undefined 表示继承默认；false / 0 / '' 等显式值用「清除」返回继承。
 */
const props = defineProps<{
  field: AdvancedSettingField
  value?: Value
  options?: Option[]
  disabled?: boolean
  t: (key: string) => string
}>()

const emit = defineEmits<{ update: [value: Value]; clear: [] }>()

const choices = computed(() => props.options ?? props.field.options ?? [])
const hasValue = computed(() => props.value !== undefined && props.value !== null)
const textValue = computed(() =>
  props.value == null ? '' : String(props.value)
)
const numberValue = computed<number | null>(() => {
  if (typeof props.value === 'number' && Number.isFinite(props.value)) return props.value
  if (typeof props.value === 'string' && props.value !== '' && Number.isFinite(Number(props.value))) {
    return Number(props.value)
  }
  return null
})
const multiValue = computed<string[]>(() =>
  Array.isArray(props.value) ? props.value.map(String) : []
)
const isSelect = computed(
  () => props.field.type === 'select' || props.field.type === 'multi' || props.field.type === 'boss'
)
const selectedValue = computed(() => {
  if (props.field.type === 'multi') return multiValue.value
  return props.value == null ? '' : String(props.value)
})
const checked = computed(() =>
  props.field.invert ? props.value === false : props.value === true
)
const statusText = computed(() => {
  if (!hasValue.value) return props.t('bettergiAdvancedInherit')
  if (props.field.type === 'bool') {
    return checked.value
      ? props.t('bettergiAdvancedOn')
      : props.t('bettergiAdvancedOff')
  }
  return props.t('bettergiAdvancedSet')
})

function updateBool(value: unknown) {
  const on = Boolean(value)
  emit('update', props.field.invert ? !on : on)
}

function updateSelect(value: unknown) {
  if (value === undefined || value === null || value === '') {
    emit('clear')
    return
  }
  if (Array.isArray(value)) {
    const list = value.map(String)
    if (!list.length) emit('clear')
    else emit('update', list)
    return
  }
  emit('update', String(value))
}

function updateNumber(value: number | string | null) {
  if (value === null || value === '') {
    emit('clear')
    return
  }
  const number = Number(value)
  if (!Number.isFinite(number)) return
  if (props.field.min !== undefined && number < props.field.min) return
  if (props.field.max !== undefined && number > props.field.max) return
  emit('update', number)
}

function updateText(value: string) {
  if (value === '') emit('clear')
  else emit('update', value)
}
</script>

<template>
  <div class="bgi-adv-field" :class="{ 'is-set': hasValue }">
    <div class="bgi-adv-field-head">
      <span class="bgi-adv-field-label">
        <span>{{ t(field.label) }}</span>
        <a-tooltip v-if="field.help" :title="t(field.help)">
          <QuestionCircleOutlined class="bgi-adv-field-help" />
        </a-tooltip>
      </span>
      <span class="bgi-adv-field-state">
        <span class="bgi-adv-field-status" :class="{ active: hasValue }">{{ statusText }}</span>
        <a-button
          v-if="hasValue"
          type="link"
          size="small"
          class="bgi-adv-field-clear"
          :disabled="disabled"
          @click="emit('clear')"
        >
          {{ t('bettergiAdvancedClear') }}
        </a-button>
      </span>
    </div>
    <div v-if="field.appliesTo?.length" class="bgi-adv-field-scopes">
      <span class="bgi-adv-field-scopes-label">{{ t('bettergiAdvancedAppliesTo') }}</span>
      <span
        v-for="scope in field.appliesTo"
        :key="scope"
        class="bgi-adv-scope-chip"
        :class="`bgi-adv-scope-chip--${scope}`"
      >
        {{ ADVANCED_SCOPE_SHORT_LABELS[scope] }}
      </span>
    </div>
    <div class="bgi-adv-field-control">
      <a-switch
        v-if="field.type === 'bool'"
        :checked="checked"
        :disabled="disabled"
        @change="updateBool"
      />
      <a-select
        v-else-if="isSelect"
        :mode="field.type === 'multi' ? 'multiple' : undefined"
        :max-tag-count="field.type === 'multi' ? 'responsive' : undefined"
        :show-search="field.type === 'boss' || field.type === 'multi' || !!field.searchable"
        option-filter-prop="label"
        :value="selectedValue"
        :options="choices"
        :disabled="disabled"
        :placeholder="t('bettergiAdvancedInherit')"
        allow-clear
        @change="updateSelect"
      />
      <a-input-number
        v-else-if="field.type === 'number'"
        class="bgi-adv-number"
        :value="numberValue"
        :min="field.min"
        :max="field.max"
        :step="field.step"
        :disabled="disabled"
        :placeholder="t('bettergiAdvancedInherit')"
        @change="updateNumber"
      />
      <a-input
        v-else
        :value="textValue"
        :disabled="disabled"
        :placeholder="t('bettergiAdvancedInherit')"
        allow-clear
        @update:value="updateText"
      />
    </div>
  </div>
</template>
