<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Value } from '../../shared/operations'
import { useAutosaveDraft } from '../../shared/autosaveDraft'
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
  /** 服务端读取时绑定的 owner；保存会带回，来源切换后旧请求不能错投。 */
  owner: string
  editable: boolean
  revision: string
  autoFightEnabled: boolean
  capabilities: Capabilities
  values: Record<string, Value>
  invalidFields: Record<string, string>
}
type Settings = Record<string, Value>

const view = ref<WalkingView | null>(null)
const autosave = useAutosaveDraft<WalkingView>({
  delay: 500,
  disabled: () => !!props.disabled,
  active: () => props.active !== false,
  name: () => props.name,
  sourceName: () => props.sourceName ?? '',
  report: cause => props.editor.report(cause),
  load: async (name, sourceName) => {
    const result = await props.editor.get<{ data: WalkingView }>(
      'script-group/walking',
      { name, sourceName }
    )
    const raw = result.data
    return { values: { ...raw.values }, owner: raw.owner, raw }
  },
  save: async request => {
    const result = await props.editor.post<{ data: WalkingView }>(
      'script-group/walking',
      {
        name: request.name,
        sourceName: request.sourceName,
        settings: request.settings,
        owner: request.owner,
        revision: view.value?.revision,
      }
    )
    const raw = result.data
    return { values: { ...raw.values }, owner: raw.owner, raw }
  },
  onLoaded: snapshot => {
    view.value = snapshot.raw
  },
  onSaved: snapshot => {
    view.value = snapshot.raw
    emit('saved', snapshot.raw)
  },
})
const { data, loading, saving, loaded, loadError, flush, discard } = autosave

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

function updateTeam(mode: string, teamName: string) {
  if (mode === 'fixed') {
    autosave.update('teamMode', 'fixed')
    autosave.update('teamName', teamName)
  } else {
    autosave.update('teamMode', mode)
  }
}

function update(key: string, value: Value) {
  if (!loaded.value) return
  autosave.update(key, value)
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
