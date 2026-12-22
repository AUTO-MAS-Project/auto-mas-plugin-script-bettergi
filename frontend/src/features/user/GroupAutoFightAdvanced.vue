<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Option } from '../../shared/api'
import type { Value } from '../../shared/operations'
import { useAutosaveDraft } from '../../shared/autosaveDraft'
import {
  AUTOFIGHT_GROUP_FIELDS,
  autoFightOptionBlocks,
} from '../../shared/autofightSchema'
import type { UserActions } from './userActions'
import SettingInput from './SettingInput.vue'
import SettingsPicker from './SettingsPicker.vue'
import StrategyPickerModal from './StrategyPickerModal.vue'
import TaskAdvancedStrategyCopy from './TaskAdvancedStrategyCopy.vue'

/**
 * 自定义 ScriptGroup 的「战斗策略高级」页。
 * 直接读写 owner 副本的 config.pathingConfig.autoFightEnabled/autoFightConfig。
 */
const props = defineProps<{
  editor: UserActions
  t: (key: string) => string
  name: string
  /** 队列行持有的原脚本/配置组名；多实例首次保存时用于解析来源，落盘仍按 name。 */
  sourceName?: string
  disabled?: boolean
  /** 从其他页签切回时重读，拿到行走页刚保存的 enabled/队伍状态。 */
  active?: boolean
}>()

const emit = defineEmits<{ saved: [] }>()

type Settings = Record<string, Value>
const AUTOSAVE_MS = 500
const optionBlocks = computed(() => autoFightOptionBlocks(AUTOFIGHT_GROUP_FIELDS))
const strategyAssets = ref<Option[]>([])
const strategies = computed(() => strategyAssets.value.map(item => ({
  ...item,
  // 仅翻译原生内置哨兵；任意用户策略文件名原样显示。
  label: item.value === '根据队伍自动选择' ? props.t('根据队伍自动选择') : item.label,
})))
const strategyOpen = ref(false)

const strategyLabel = computed(() => {
  const raw = String(data.value.strategyName ?? '')
  if (!raw) return strategies.value[0]?.label ?? ''
  return strategies.value.find(item => item.value === raw)?.label ?? raw
})
const strategyCurrent = computed(
  () => String(data.value.strategyName ?? '') || strategies.value[0]?.value || ''
)
async function loadStrategies() {
  try {
    const result = await props.editor.get<{ data: Option[] }>('strategies')
    strategyAssets.value = result.data ?? []
  } catch (cause) {
    props.editor.report(cause)
  }
}

onMounted(() => void loadStrategies())

function openStrategyPicker() {
  if (props.disabled) return
  strategyOpen.value = true
}

function chooseStrategy(value: string) {
  update('strategyName', value)
  strategyOpen.value = false
}

const autosave = useAutosaveDraft<Settings>({
  delay: AUTOSAVE_MS,
  disabled: () => !!props.disabled,
  active: () => props.active !== false,
  name: () => props.name,
  sourceName: () => props.sourceName ?? '',
  report: cause => props.editor.report(cause),
  load: async (name, sourceName) => {
    const result = await props.editor.get<{ data: Settings }>(
      'script-group/autofight',
      { name, sourceName }
    )
    const raw = result.data ?? {}
    const { owner, ...values } = raw
    return { values, owner: String(owner ?? ''), raw }
  },
  save: async request => {
    const result = await props.editor.post<{ data: Settings }>(
      'script-group/autofight',
      {
        name: request.name,
        sourceName: request.sourceName,
        settings: request.settings,
        owner: request.owner,
      }
    )
    const raw = result.data ?? {}
    const { owner, ...values } = raw
    return { values, owner: String(owner ?? ''), raw }
  },
  onSaved: () => emit('saved'),
})
const { data, loading, saving, loadError, loaded, flush, discard } = autosave

function update(key: string, value: Value) {
  autosave.update(key, value)
}

/** 把命名策略中适用于自定义配置组的字段写入组级 AutoFight；总开关一并开启。 */
function copyNamedStrategyToAdvanced(values: Record<string, Value>) {
  for (const [key, value] of Object.entries(values)) update(key, value)
}

const unregisterDraftGuard = props.editor.registerDraftGuard?.({
  flush,
  discard,
})

watch(
  () => props.active !== false,
  active => {
    if (active) {
      void autosave.activate()
    } else {
      void autosave.deactivate()
    }
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  unregisterDraftGuard?.()
  void flush()
})
</script>

<template>
  <div class="bettergi-autofight-group">
    <a-alert
      class="bettergi-autofight-notice"
      type="info"
      show-icon
      :message="t('bettergiAutoFightGroupNotice')"
    />
    <a-spin :spinning="loading || saving" size="small">
      <a-alert v-if="loadError" type="error" show-icon :message="loadError" />
      <div v-else-if="loaded" class="bettergi-settings-fields">
        <TaskAdvancedStrategyCopy
          :editor="editor"
          :t="t"
          scope="custom"
          target-enable-key="autoFightEnabled"
          :disabled="disabled"
          @copy="copyNamedStrategyToAdvanced"
        />
        <template
          v-for="(block, index) in optionBlocks"
          :key="block.key || `general-${index}`"
        >
          <div v-if="!block.key" class="bettergi-autofight-general">
            <template
              v-for="field in block.fields"
              :key="field.key"
            >
              <template v-if="field.key === 'strategyName'">
                <SettingsPicker
                  :editor="editor"
                  :field="field"
                  :value="strategyLabel"
                  :disabled="disabled"
                  @pick="openStrategyPicker"
                  @clear="update('strategyName', '')"
                />
              </template>
              <SettingInput
                v-else
                :editor="editor"
                :field="field"
                :value="data[field.key]"
                :options="field.options"
                :disabled="disabled"
                @change="update(field.key, $event)"
              />
            </template>
          </div>
          <details v-else class="bettergi-autofight-option-group">
            <summary class="bettergi-autofight-option-summary">
              <span class="bettergi-autofight-option-heading">
                <span class="bettergi-autofight-option-title">{{ t(block.title || '') }}</span>
                <span
                  v-if="block.description"
                  class="bettergi-autofight-option-description"
                >{{ t(block.description) }}</span>
              </span>
            </summary>
            <div class="bettergi-autofight-option-body">
              <template
                v-for="field in block.fields"
                :key="field.key"
              >
                <SettingsPicker
                  v-if="field.key === 'strategyName'"
                  :editor="editor"
                  :field="field"
                  :value="strategyLabel"
                  :disabled="disabled"
                  @pick="openStrategyPicker"
                  @clear="update('strategyName', '')"
                />
                <SettingInput
                  v-else
                  :editor="editor"
                  :field="field"
                  :value="data[field.key]"
                  :options="field.options"
                  :disabled="disabled"
                  @change="update(field.key, $event)"
                />
              </template>
            </div>
          </details>
        </template>
      </div>
    </a-spin>
    <StrategyPickerModal
      v-model:open="strategyOpen"
      :t="t"
      :title="t('选择战斗策略')"
      :options="strategies"
      :current="strategyCurrent"
      @select="chooseStrategy"
    />
  </div>
</template>
