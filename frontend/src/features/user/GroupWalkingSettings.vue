<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Value } from '../../shared/operations'
import {
  WALKING_AVATAR_FIELDS,
  WALKING_GENERAL_FIELDS,
  WALKING_TEAM_FIELDS,
  visibleTravelFields,
} from '../../shared/walkingSchema'
import type { UserActions } from './userActions'
import GroupTeamField from './GroupTeamField.vue'
import SettingInput from './SettingInput.vue'

/** 自定义 ScriptGroup 的原生地图追踪行走配置（owner 副本）。 */
const props = defineProps<{
  editor: UserActions
  t: (key: string) => string
  name: string
  sourceName?: string
  disabled?: boolean
  /** 页签是否可见：切回本页时重新读取，拿到 AutoFight 等其他写入方的最新状态。 */
  active?: boolean
}>()

const emit = defineEmits<{ saved: [view: WalkingView] }>()

type Capabilities = {
  hasPathing: boolean
  hasJavascript: boolean
  hasKeyMouse?: boolean
  hasShell?: boolean
}
type WalkingView = {
  source: 'owner' | 'native' | 'synthetic'
  editable: boolean
  revision: string
  autoFightEnabled: boolean
  capabilities: Capabilities
  values: Record<string, Value>
  invalidFields: Record<string, string>
}
type Settings = Record<string, Value>

const AUTOSAVE_MS = 500
const data = ref<Settings>({})
const view = ref<WalkingView | null>(null)
const loading = ref(false)
const saving = ref(false)
const loadError = ref('')
const loaded = ref(false)
let revision = 0
let savedRevision = 0
let loadVersion = 0
let timer: ReturnType<typeof setTimeout> | undefined
/** 仅暂存自上次成功保存以来真正改过的字段，避免把整表和已修复的旧值重复提交。 */
let pending: Settings = {}

const travelFields = computed(() => visibleTravelFields(data.value))
const effectiveOff = computed(() => data.value.enabled === false)
const invalidEntries = computed(() =>
  Object.entries(view.value?.invalidFields ?? {})
)
const sourceLabel = computed(() => {
  const source = view.value?.source
  if (source === 'owner') return props.t('bettergiWalkingSourceOwner')
  if (source === 'native') return props.t('bettergiWalkingSourceNative')
  return props.t('bettergiWalkingSourceSynthetic')
})
const scopeNotice = computed(() => {
  const caps = view.value?.capabilities
  if (!caps) return ''
  if (caps.hasPathing && caps.hasJavascript) {
    return props.t('bettergiWalkingScopeMixed')
  }
  if (caps.hasPathing) return props.t('bettergiWalkingScopePathing')
  if (caps.hasJavascript) return props.t('bettergiWalkingScopeJavascript')
  return props.t('bettergiWalkingScopeNone')
})
const scopeTone = computed(() =>
  view.value?.capabilities.hasPathing || view.value?.capabilities.hasJavascript
    ? 'info'
    : 'warning'
)
const autoFightSummary = computed(() =>
  view.value?.autoFightEnabled
    ? props.t('bettergiWalkingAutoFightOn')
    : props.t('bettergiWalkingAutoFightOff')
)

function clearTimer() {
  if (timer) {
    clearTimeout(timer)
    timer = undefined
  }
}

async function load() {
  clearTimer()
  const version = ++loadVersion
  loading.value = true
  loadError.value = ''
  pending = {}
  revision = 0
  savedRevision = 0
  loaded.value = false
  timer = undefined
  try {
    const result = await props.editor.get<{ data: WalkingView }>(
      'script-group/walking',
      { name: props.name, sourceName: props.sourceName ?? '' }
    )
    if (version !== loadVersion) return
    view.value = result.data
    data.value = { ...result.data.values }
    loaded.value = true
  } catch (cause) {
    if (version === loadVersion) {
      loadError.value = String(cause)
      props.editor.report(cause)
    }
  } finally {
    if (version === loadVersion) loading.value = false
  }
}

function update(key: string, value: Value) {
  if (props.disabled || !loaded.value) return
  data.value = { ...data.value, [key]: value }
  pending[key] = value
  revision++
  schedule()
}

function updateTeam(mode: string, teamName: string) {
  if (mode === 'fixed') {
    update('teamMode', 'fixed')
    update('teamName', teamName)
  } else {
    update('teamMode', mode)
  }
}

function schedule() {
  clearTimer()
  if (props.disabled) return
  const name = props.name
  timer = setTimeout(() => void saveNow(name), AUTOSAVE_MS)
}

async function saveNow(name = props.name): Promise<boolean> {
  clearTimer()
  if (props.disabled || !loaded.value || revision <= savedRevision) return true
  // 已有请求在途：交给它的 finally 继续冲刷更新的 revision，调用方不得当成已落盘。
  if (saving.value) return false
  const sending = revision
  const snapshot = { ...pending }
  saving.value = true
  let ok = false
  try {
    const result = await props.editor.post<{ data: WalkingView }>(
      'script-group/walking',
      {
        name,
        sourceName: props.sourceName ?? '',
        settings: snapshot,
        revision: view.value?.revision,
      }
    )
    savedRevision = Math.max(savedRevision, sending)
    const updated = result.data
    view.value = updated
    if (revision === sending) {
      pending = {}
      data.value = { ...updated.values }
    } else {
      // 保存期间的新编辑仍留在 pending，不能被本次响应覆盖或丢失。
      for (const key of Object.keys(snapshot)) {
        if (key in pending && Object.is(pending[key], snapshot[key])) {
          delete pending[key]
        }
      }
      data.value = { ...updated.values, ...pending }
    }
    if (name === props.name) emit('saved', updated)
    ok = true
  } catch (cause) {
    if (name === props.name) props.editor.report(cause)
  } finally {
    saving.value = false
    if (ok && revision > savedRevision && name === props.name) schedule()
  }
  return ok
}

async function activate() {
  // 上次保存失败时保留草稿并重试，不用服务端旧值抹掉未落盘编辑。
  if (loaded.value && revision > savedRevision) {
    const saved = await saveNow()
    if (!saved) return
  }
  await load()
}

watch(
  () => props.active !== false,
  active => {
    if (active) {
      void activate()
    } else {
      clearTimer()
      if (loaded.value && revision > savedRevision) void saveNow()
    }
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  clearTimer()
  if (loaded.value && revision > savedRevision) void saveNow()
})
</script>

<template>
  <div class="bettergi-walking-group">
    <a-alert
      class="bettergi-autofight-notice"
      type="info"
      show-icon
      :message="t('bettergiWalkingNotice')"
    />
    <a-spin :spinning="loading || saving" size="small">
      <a-alert v-if="loadError" type="error" show-icon :message="loadError" />
      <template v-else-if="loaded">
        <a-alert
          class="bettergi-walking-status"
          :type="scopeTone"
          show-icon
          :message="scopeNotice"
        />
        <div class="bettergi-walking-meta">
          <a-tag>{{ t('bettergiWalkingSource') }}：{{ sourceLabel }}</a-tag>
          <a-tag :color="view?.autoFightEnabled ? 'blue' : 'default'">
            {{ autoFightSummary }}
          </a-tag>
        </div>
        <a-alert
          v-if="effectiveOff"
          type="warning"
          show-icon
          :message="t('bettergiWalkingDisabledNotice')"
        />
        <a-alert
          v-if="invalidEntries.length"
          type="warning"
          show-icon
          :message="t('bettergiWalkingInvalidFields')"
          :description="
            invalidEntries.map(([key, error]) => `${key}: ${error}`).join('；')
          "
        />

        <details class="bettergi-autofight-option-group bettergi-walking-section">
          <summary class="bettergi-autofight-option-summary">
            <span class="bettergi-autofight-option-heading">
              <span class="bettergi-autofight-option-title">
                {{ t('bettergiWalkingSectionBasics') }}
              </span>
            </span>
          </summary>
          <div class="bettergi-autofight-option-body">
            <div class="bettergi-settings-fields">
              <SettingInput
                v-for="field in WALKING_GENERAL_FIELDS"
                :key="field.key"
                :editor="editor"
                :field="field"
                :value="data[field.key]"
                :options="field.options"
                :disabled="disabled"
                @change="update(field.key, $event)"
              />
            </div>
          </div>
        </details>

        <details class="bettergi-autofight-option-group bettergi-walking-section">
          <summary class="bettergi-autofight-option-summary">
            <span class="bettergi-autofight-option-heading">
              <span class="bettergi-autofight-option-title">
                {{ t('bettergiWalkingSectionTeam') }}
              </span>
            </span>
          </summary>
          <div class="bettergi-autofight-option-body">
            <div class="bettergi-settings-fields">
              <GroupTeamField
                :editor="editor"
                :t="t"
                :mode="String(data.teamMode ?? 'native')"
                :team-name="String(data.teamName ?? '')"
                :disabled="disabled"
                @update="updateTeam"
              />
              <SettingInput
                v-for="field in WALKING_TEAM_FIELDS"
                :key="field.key"
                :editor="editor"
                :field="field"
                :value="data[field.key]"
                :disabled="disabled"
                @change="update(field.key, $event)"
              />
              <SettingInput
                v-for="field in WALKING_AVATAR_FIELDS"
                :key="field.key"
                :editor="editor"
                :field="field"
                :value="data[field.key]"
                :options="field.options"
                :disabled="disabled"
                @change="update(field.key, $event)"
              />
            </div>
          </div>
        </details>

        <details class="bettergi-autofight-option-group bettergi-walking-section">
          <summary class="bettergi-autofight-option-summary">
            <span class="bettergi-autofight-option-heading">
              <span class="bettergi-autofight-option-title">
                {{ t('bettergiWalkingSectionTravel') }}
              </span>
            </span>
          </summary>
          <div class="bettergi-autofight-option-body">
            <p class="bettergi-walking-hint">{{ t('bettergiWalkingTravelHint') }}</p>
            <div class="bettergi-settings-fields">
              <SettingInput
                v-for="field in travelFields"
                :key="field.key"
                :editor="editor"
                :field="field"
                :value="data[field.key]"
                :options="field.options"
                :disabled="disabled"
                @change="update(field.key, $event)"
              />
            </div>
          </div>
        </details>

        <p class="bettergi-walking-hint">{{ t('bettergiWalkingAutoFightHint') }}</p>
      </template>
    </a-spin>
  </div>
</template>
