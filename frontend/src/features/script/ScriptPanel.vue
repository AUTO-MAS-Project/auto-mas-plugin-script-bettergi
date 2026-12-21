<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  FieldLabelWithHint,
  PathPickerField,
  ProgramUpdateSettings,
  ScriptHardTimeoutField,
  ScriptRunLimitField,
  SectionCard,
  SwitchTile,
} from '@auto-mas/ui'
import { GameBindingBlock } from '@auto-mas/blocks'
import { usePanel, type PluginPanelContext, type PluginPanelValue } from '@auto-mas/host'
import { assertSaved, configChanges, translate, useOperationStatus } from '../../shared/operations'

/**
 * 托管编辑页：对齐 v5.10.0-beta.1 `BetterGIScriptEdit.vue` 的分区顺序
 * 基本信息 → 程序更新 → 游戏配置（+ 游戏绑定）→ 运行配置。
 */
const props = defineProps<{ panel: PluginPanelContext }>()

const panel = usePanel(props.panel, { checkpoint: true })
const { values: config, pickPath } = panel
const { disabled, error, report, runOperation } = useOperationStatus(panel)
const t = (key: string) => translate(panel, key)

const nameDraft = ref('')
const pathDraft = ref('')

function syncFromConfig() {
  nameDraft.value = String(config.value.info?.name ?? '')
  pathDraft.value = String(config.value.info?.root_path ?? '')
}

watch([config, panel.configRevision], syncFromConfig, { immediate: true, deep: true })

const ready = computed(() => !disabled.value)
const takeover = computed(() => Boolean(config.value.updates?.takeover_enabled))
const channel = computed(() => (config.value.updates?.channel === 'beta' ? 'beta' : 'stable'))
const cdk = computed(() => String(config.value.updates?.mirror_chyan_cdk ?? ''))
const cdkDraft = ref('')

watch(
  cdk,
  next => {
    cdkDraft.value = next
  },
  { immediate: true }
)

const controller = computed(() => String(config.value.game_options?.controller ?? '电脑端-前台'))
const closeOnFinish = computed(() => config.value.game_options?.close_on_finish !== false)
const autoUpdate = computed(() => Boolean(config.value.game_options?.if_auto_update))
const switchMethod = computed(() => (config.value.run?.account_switch_method === 'BGI' ? 'BGI' : 'MAS'))
const hardTimeLimit = computed(() => Number(config.value.run?.hard_time_limit ?? 120))
const dailyLimit = computed(() => Number(config.value.run?.proxy_times_limit ?? 0))
const retryLimit = computed(() => Number(config.value.run?.run_times_limit ?? 3))
const runTimeout = computed(() => Number(config.value.run?.run_time_limit ?? 10))

const limits = ref({ hardTimeLimit: 120, dailyLimit: 0, retryLimit: 3, runTimeout: 10 })
watch(
  [hardTimeLimit, dailyLimit, retryLimit, runTimeout],
  ([hard, daily, retry, timeout]) => {
    limits.value = {
      hardTimeLimit: hard,
      dailyLimit: daily,
      retryLimit: retry,
      runTimeout: timeout,
    }
  },
  { immediate: true }
)

function commit(group: string, fields: Record<string, PluginPanelValue>) {
  const apply = async () => {
    assertSaved(await panel.saveConfig(configChanges(group, fields), panel.editPhase))
  }
  if (panel.editPhase) void apply().catch(report)
  else void runOperation(apply)
}

function commitCdk(value: string) {
  cdkDraft.value = value
  if (panel.editPhase) commit('updates', { mirror_chyan_cdk: value })
}

function saveCdk() {
  if (panel.editPhase || cdkDraft.value === cdk.value) return
  commit('updates', { mirror_chyan_cdk: cdkDraft.value })
}

function commitName() {
  const next = nameDraft.value.trim()
  nameDraft.value = next
  if (next !== String(config.value.info?.name ?? '')) commit('info', { name: next })
}

async function pickRoot() {
  const picked = await pickPath({ mode: 'folder', defaultPath: pathDraft.value || undefined })
  if (!picked.path) return
  const next = picked.path
  pathDraft.value = next
  if (panel.editPhase) return commit('info', { root_path: next })
  // 「目录里有没有 BetterGI.exe」由配置层校验（config.py 的 validate_root_path），
  // 不通过时保存会失败；此时把草稿退回已存值，避免界面显示一条未生效的路径。
  let saved = false
  await runOperation(async () => {
    assertSaved(await panel.saveConfig(configChanges('info', { root_path: next })))
    saved = true
  })
  if (!saved) pathDraft.value = String(config.value.info?.root_path ?? '')
}

const replayHint = computed(() =>
  panel.groups.value.find(group => group.name === 'run')?.hints.find(
    hint => hint.field === 'failure_replay_enabled'
  )
)
</script>

<template>
  <a-form layout="vertical" class="bgi-panel">
    <a-alert v-if="error" type="error" show-icon closable :message="error" @close="error = ''" />

    <a-alert
      v-if="!config.info?.root_path"
      type="warning"
      show-icon
      :message="t('pickScriptRootDirectory')"
    />

    <SectionCard variant="plain" :title="t('basicInfo')">
      <a-row :gutter="24">
        <a-col :span="8">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('scriptName')"
                :hint="t('bettergiInstanceNameHint')"
                variant="form"
              />
            </template>
            <a-input
              v-model:value="nameDraft"
              @update:value="panel.editPhase && commit('info', { name: $event })"
              size="large"
              :placeholder="t('enterScriptName')"
              :disabled="disabled"
              @blur="commitName"
              @press-enter="commitName"
            />
          </a-form-item>
        </a-col>
        <a-col :span="16">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('bettergiPath')"
                :hint="t('bettergiPickExeDir')"
                variant="form"
              />
            </template>
            <PathPickerField
              v-model="pathDraft"
              mode="folder"
              :placeholder="t('bettergiPickExeDirPlaceholder')"
              :pick-label="t('pickDirectory')"
              :disabled="disabled"
              @pick="pickRoot"
            />
          </a-form-item>
        </a-col>
      </a-row>
    </SectionCard>

    <ProgramUpdateSettings
      :ready="ready"
      :enabled="takeover"
      :channel="channel"
      :cdk="cdkDraft"
      :title="t('programUpdate')"
      :hint="t('updateTakeoverTip')"
      :cdk-hint="t('updateTakeoverCdkTip')"
      @enabled="(value: boolean) => commit('updates', { takeover_enabled: value })"
      @channel="(value: string) => commit('updates', { channel: value })"
      @cdk="(value: string) => commitCdk(value)"
      @save-cdk="saveCdk"
    />

    <GameBindingBlock :panel="panel" />

    <SectionCard variant="plain" :title="t('gameConfiguration')">
      <a-row :gutter="24">
        <a-col :span="12">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('controller')"
                :hint="t('bettergiControllerHint')"
                variant="form"
              />
            </template>
            <a-select
              size="large"
              class="bgi-select-full"
              :value="controller"
              :disabled="disabled"
              @change="(value: unknown) => commit('game_options', { controller: String(value ?? '') })"
            >
              <a-select-option value="电脑端-前台">
                {{ t('bettergiControllerForeground') }}
              </a-select-option>
              <a-select-option value="电脑端-云原神" disabled>
                {{ t('bettergiControllerCloud') }}
              </a-select-option>
              <a-select-option value="电脑端-桌面分身" disabled>
                {{ t('bettergiControllerDesktopClone') }}
              </a-select-option>
            </a-select>
          </a-form-item>
        </a-col>
        <a-col :span="12">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('bettergiCloseGameOnFinish')"
                :hint="t('bettergiCloseGameOnFinishHint')"
                variant="form"
              />
            </template>
            <a-select
              size="large"
              class="bgi-select-full"
              :value="closeOnFinish"
              :disabled="disabled"
              @change="(value: unknown) => commit('game_options', { close_on_finish: Boolean(value) })"
            >
              <a-select-option :value="true">{{ t('yes') }}</a-select-option>
              <a-select-option :value="false">{{ t('no') }}</a-select-option>
            </a-select>
          </a-form-item>
        </a-col>
      </a-row>

      <a-row :gutter="24">
        <a-col :span="12">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('genshinUpdateAuto')"
                :hint="t('genshinUpdateAutoHint')"
                variant="form"
              />
            </template>
            <a-select
              size="large"
              class="bgi-select-full"
              :value="autoUpdate"
              :disabled="disabled"
              @change="(value: unknown) => commit('game_options', { if_auto_update: Boolean(value) })"
            >
              <a-select-option :value="true">{{ t('yes') }}</a-select-option>
              <a-select-option :value="false">{{ t('no') }}</a-select-option>
            </a-select>
          </a-form-item>
        </a-col>
        <a-col :span="12">
          <a-form-item>
            <template #label>
              <FieldLabelWithHint
                :text="t('bettergiAccountSwitchMethod')"
                :hint="t('bettergiAccountSwitchMethodHint')"
                variant="form"
              />
            </template>
            <a-select
              size="large"
              class="bgi-select-full"
              :value="switchMethod"
              :disabled="disabled"
              @change="
                (value: unknown) => commit('run', { account_switch_method: String(value ?? '') })
              "
            >
              <a-select-option value="BGI">
                {{ t('bettergiAccountSwitchMethodBgi') }}
              </a-select-option>
              <a-select-option value="MAS">
                {{ t('bettergiAccountSwitchMethodMas') }}
              </a-select-option>
            </a-select>
            <span class="bgi-control-hint">{{ t('accountSwitch16x9Only') }}</span>
          </a-form-item>
        </a-col>
      </a-row>
    </SectionCard>

    <SectionCard variant="plain" :title="t('runConfiguration')">
      <ScriptHardTimeoutField
        v-model:value="limits.hardTimeLimit"
        full-width
        @update:value="panel.editPhase && commit('run', { hard_time_limit: $event ?? 120 })"
        @save="!panel.editPhase && commit('run', { hard_time_limit: limits.hardTimeLimit })"
      />
      <a-row :gutter="24">
        <a-col :span="8">
          <ScriptRunLimitField
            v-model="limits.dailyLimit"
            kind="daily"
            :label="t('dailyLimit')"
            :hint="t('dailyLimitHint')"
            enhanced
            @change="panel.editPhase && commit('run', { proxy_times_limit: $event })"
            @save="!panel.editPhase && commit('run', { proxy_times_limit: limits.dailyLimit })"
          />
        </a-col>
        <a-col :span="8">
          <ScriptRunLimitField
            v-model="limits.retryLimit"
            kind="retry"
            :label="t('retryLimit')"
            :hint="t('bettergiRetryLimitHint')"
            enhanced
            @change="panel.editPhase && commit('run', { run_times_limit: $event })"
            @save="!panel.editPhase && commit('run', { run_times_limit: limits.retryLimit })"
          />
        </a-col>
        <a-col :span="8">
          <ScriptRunLimitField
            v-model="limits.runTimeout"
            kind="timeout"
            :label="t('runTimeout')"
            :hint="t('bettergiRunTimeoutHint')"
            enhanced
            @change="panel.editPhase && commit('run', { run_time_limit: $event })"
            @save="!panel.editPhase && commit('run', { run_time_limit: limits.runTimeout })"
          />
        </a-col>
      </a-row>
      <SwitchTile
        v-if="replayHint"
        :checked="config.run?.failure_replay_enabled === true"
        :title="panel.t('script.config.run.failure_replay_enabled.label')"
        :description="panel.t('script.config.run.failure_replay_enabled.tip')"
        :disabled="disabled || !replayHint.editable"
        @change="commit('run', { failure_replay_enabled: $event })"
      />
    </SectionCard>
  </a-form>
</template>
