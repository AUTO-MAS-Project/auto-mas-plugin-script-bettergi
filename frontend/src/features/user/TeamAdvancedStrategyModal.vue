<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  CopyOutlined,
  DeleteOutlined,
  DownOutlined,
  EditOutlined,
  LockOutlined,
  PlusOutlined,
} from '@ant-design/icons-vue'
import type { Value } from '../../shared/operations'
import {
  ADVANCED_SCOPE_SHORT_LABELS,
  ADVANCED_STRATEGY_TABS,
  DEFAULT_ADVANCED_STRATEGY_NAME,
  effectiveAdvancedStrategyName,
  nextAdvancedStrategyCopyName,
  normalizeAdvancedStrategies,
  validateAdvancedStrategyName,
  type AdvancedStrategy,
  type AdvancedStrategyNameError,
  type AdvancedStrategySavePayload,
  type AdvancedStrategyScope,
  type AdvancedStrategySettings,
} from '../../shared/advancedStrategies'
import { usePopupContainer } from '../../shared/popup'
import AdvancedStrategyField from './AdvancedStrategyField.vue'

/**
 * 队伍配置的高级策略弹窗：左栏管理命名策略，右栏编辑真实 AutoFight 战斗高级字段。
 * 所有改动先进入本地草稿，点击「保存」后由父组件一次落库；取消不会污染原配置。
 */
const props = defineProps<{
  open: boolean
  t: (key: string) => string
  strategies: AdvancedStrategy[]
  teams: readonly { advancedStrategy?: string }[]
  /** 队伍配置弹窗：targetIndex 指定要分配的策略；任务栏传 mode="task" + 当前任务策略。 */
  mode?: 'team' | 'task' | 'manage'
  initialSelected?: string
  /** 从表格打开时的队伍下标；默认通用队伍为 -1。 */
  targetIndex: number
  saving?: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  save: [payload: AdvancedStrategySavePayload]
}>()

const pluginPopupContainer = usePopupContainer()
const draftStrategies = ref<AdvancedStrategy[]>([])
const draftTeamAssignments = ref<string[]>([])
const selectedName = ref(DEFAULT_ADVANCED_STRATEGY_NAME)
const activeTab = ref<AdvancedStrategyScope>('general')
const nameMode = ref<'create' | 'rename' | null>(null)
const renameSource = ref('')
const nameDraft = ref('')
const nameError = ref<AdvancedStrategyNameError>('')
const nameInput = ref<{ focus?: () => void } | null>(null)
const deleteTarget = ref('')
const collapsedSections = ref<Record<string, boolean>>({})

const SCOPE_NOTES: Record<AdvancedStrategyScope, string> = {
  general:
    '这里汇集五项战斗高级设置中共用或多项共用的字段，分组标题标注适用任务；保存后只写入其适用任务。任务专属页仅保留超出这些通用项的任务专用字段。',
  domain:
    '自动秘境消费的战斗高级项已全部归并到「通用策略设置」，此页没有额外的秘境专属项。',
  leyline:
    '仅保留超出通用归并的地脉花任务专用项：战斗超时写入本次地脉花步骤。通用盾奶、技能CD与游泳等请在「通用策略设置」调整，运行时会同时写入地脉花自己的 fightConfig。',
  boss:
    '仅保留超出通用归并的首领任务专用项：角色重试、每轮回神像与战斗超时写入本次首领步骤。通用结束检测调优、索敌与盾奶请在「通用策略设置」调整。',
  stygian:
    '自动幽境危战消费的战斗高级项已全部归并到「通用策略设置」，此页没有额外的危战专属项。通用值会按其适用标注写入对应 AutoFight 字段。',
  custom:
    '仅保留超出通用归并的自定义配置组专属项：结束检测总开关、战斗后拾取与超时。通用归并项同样会合并写入该组运行时的 pathingConfig.autoFightConfig。',
}

const targetIsDefault = computed(() => props.targetIndex < 0)
const selectedStrategy = computed(() =>
  draftStrategies.value.find(item => item.name === selectedName.value)
)
const currentTab = computed(
  () => ADVANCED_STRATEGY_TABS.find(tab => tab.key === activeTab.value)!
)
const deleteUsageCount = computed(() =>
  deleteTarget.value
    ? draftTeamAssignments.value.filter(name => name === deleteTarget.value).length
    : 0
)

function resetDraft() {
  draftStrategies.value = normalizeAdvancedStrategies(props.strategies)
  draftTeamAssignments.value = props.teams.map(team =>
    effectiveAdvancedStrategyName(team.advancedStrategy, draftStrategies.value)
  )
  const target =
    props.targetIndex >= 0
      ? draftTeamAssignments.value[props.targetIndex]
      : props.initialSelected
  selectedName.value =
    target && draftStrategies.value.some(item => item.name === target)
      ? target
      : DEFAULT_ADVANCED_STRATEGY_NAME
  activeTab.value = 'general'
  nameMode.value = null
  renameSource.value = ''
  nameDraft.value = ''
  nameError.value = ''
  deleteTarget.value = ''
  collapsedSections.value = {}
}

watch(
  () => props.open,
  open => {
    if (open) resetDraft()
  },
  { immediate: true }
)

function chooseStrategy(name: string) {
  if (props.saving || selectedName.value === name) return
  selectedName.value = name
}

function rowSelectKeydown(event: KeyboardEvent, name: string) {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    chooseStrategy(name)
  }
}

function sectionCollapsed(key: string): boolean {
  return !!collapsedSections.value[key]
}

function toggleSection(key: string) {
  collapsedSections.value = {
    ...collapsedSections.value,
    [key]: !collapsedSections.value[key],
  }
}

function sectionDomId(key: string): string {
  return `bgi-adv-section-${key.replace(/[^a-zA-Z0-9_-]/g, '-')}`
}

function setSetting(scope: AdvancedStrategyScope, key: string, value: Value) {
  if (props.saving || !selectedStrategy.value) return
  selectedStrategy.value.settings[scope] = {
    ...(selectedStrategy.value.settings[scope] ?? {}),
    [key]: value,
  }
}

function clearSetting(scope: AdvancedStrategyScope, key: string) {
  if (props.saving || !selectedStrategy.value) return
  const values = selectedStrategy.value.settings[scope]
  if (!values) return
  delete values[key]
  if (!Object.keys(values).length) delete selectedStrategy.value.settings[scope]
}

function openCreateNameDialog() {
  if (props.saving) return
  nameMode.value = 'create'
  renameSource.value = ''
  nameDraft.value = ''
  nameError.value = ''
  void nextTick(() => nameInput.value?.focus?.())
}

function openRenameNameDialog(name: string) {
  if (props.saving || name === DEFAULT_ADVANCED_STRATEGY_NAME) return
  nameMode.value = 'rename'
  renameSource.value = name
  nameDraft.value = name
  nameError.value = ''
  void nextTick(() => nameInput.value?.focus?.())
}

function closeNameDialog() {
  if (props.saving) return
  nameMode.value = null
  renameSource.value = ''
  nameDraft.value = ''
  nameError.value = ''
}

function onRowDoubleClick(name: string) {
  if (name === DEFAULT_ADVANCED_STRATEGY_NAME) return
  chooseStrategy(name)
  openRenameNameDialog(name)
}

const nameDialogTitle = computed(() =>
  nameMode.value === 'create'
    ? props.t('bettergiAdvancedStrategyNew')
    : props.t('bettergiAdvancedStrategyRename')
)
const nameErrorText = computed(() => {
  const key: Record<Exclude<AdvancedStrategyNameError, ''>, string> = {
    empty: 'bettergiAdvancedNameRequired',
    too_long: 'bettergiAdvancedNameTooLong',
    reserved: 'bettergiAdvancedNameReserved',
    duplicate: 'bettergiAdvancedNameExists',
  }
  return nameError.value ? props.t(key[nameError.value]) : ''
})

function submitName() {
  if (props.saving || !nameMode.value) return
  const oldName = nameMode.value === 'rename' ? renameSource.value : undefined
  if (oldName === DEFAULT_ADVANCED_STRATEGY_NAME) return
  const nextName = nameDraft.value.trim()
  const error = validateAdvancedStrategyName(nextName, draftStrategies.value, oldName)
  if (error) {
    nameError.value = error
    return
  }
  if (nameMode.value === 'create') {
    draftStrategies.value.push({ name: nextName, settings: {} })
    selectedName.value = nextName
    activeTab.value = 'general'
  } else {
    const strategy = draftStrategies.value.find(item => item.name === oldName)
    if (!strategy) return
    if (nextName !== oldName) {
      strategy.name = nextName
      draftTeamAssignments.value = draftTeamAssignments.value.map(name =>
        name === oldName ? nextName : name
      )
      if (selectedName.value === oldName) selectedName.value = nextName
    }
  }
  nameMode.value = null
  renameSource.value = ''
  nameDraft.value = ''
  nameError.value = ''
}

function duplicateStrategy(sourceName: string) {
  if (props.saving) return
  const sourceIndex = draftStrategies.value.findIndex(item => item.name === sourceName)
  if (sourceIndex < 0) return
  const source = draftStrategies.value[sourceIndex]
  const name = nextAdvancedStrategyCopyName(source.name, draftStrategies.value)
  const copy: AdvancedStrategy = {
    name,
    settings: JSON.parse(JSON.stringify(source.settings)) as AdvancedStrategySettings,
  }
  draftStrategies.value.splice(sourceIndex + 1, 0, copy)
  selectedName.value = name
}

function askDelete(name: string) {
  if (props.saving || name === DEFAULT_ADVANCED_STRATEGY_NAME) return
  deleteTarget.value = name
}

function cancelDelete() {
  if (props.saving) return
  deleteTarget.value = ''
}

function confirmDelete() {
  if (props.saving) return
  const name = deleteTarget.value
  if (!name || name === DEFAULT_ADVANCED_STRATEGY_NAME) return
  draftStrategies.value = draftStrategies.value.filter(item => item.name !== name)
  draftTeamAssignments.value = draftTeamAssignments.value.map(assigned =>
    assigned === name ? DEFAULT_ADVANCED_STRATEGY_NAME : assigned
  )
  if (selectedName.value === name) selectedName.value = DEFAULT_ADVANCED_STRATEGY_NAME
  deleteTarget.value = ''
}

function submit() {
  if (props.saving) return
  const strategies = normalizeAdvancedStrategies(draftStrategies.value)
  const assignments = draftTeamAssignments.value.map(name =>
    effectiveAdvancedStrategyName(name, strategies)
  )
  const selected = effectiveAdvancedStrategyName(selectedName.value, strategies)
  if (props.targetIndex >= 0 && assignments[props.targetIndex] !== undefined) {
    assignments[props.targetIndex] = selected
  }
  emit('save', { strategies, assignments, selected })
}

function requestClose() {
  if (props.saving) return
  emit('update:open', false)
}
</script>

<template>
  <a-modal
    :get-container="pluginPopupContainer"
    :open="props.open"
    :title="t('bettergiAdvancedStrategyTitle')"
    :width="1160"
    :ok-text="t('save')"
    :cancel-text="t('cancel')"
    :confirm-loading="!!props.saving"
    :mask-closable="!props.saving"
    :keyboard="!props.saving"
    @ok="submit"
    @cancel="requestClose"
  >
    <div class="bgi-adv-modal">
      <aside class="bgi-adv-sidebar" :aria-label="t('bettergiAdvancedStrategyList')">
        <a-button
          type="primary"
          block
          class="bgi-adv-create"
          :disabled="!!props.saving"
          @click="openCreateNameDialog"
        >
          <template #icon><PlusOutlined /></template>
          {{ t('bettergiAdvancedStrategyNew') }}
        </a-button>

        <div class="bgi-adv-list" role="listbox" :aria-label="t('bettergiAdvancedStrategyList')">
          <div
            v-for="item in draftStrategies"
            :key="item.name"
            class="bgi-adv-item"
            :class="{ 'is-active': item.name === selectedName }"
            role="option"
            :aria-selected="item.name === selectedName"
            tabindex="0"
            :title="
              item.name === DEFAULT_ADVANCED_STRATEGY_NAME
                ? t('bettergiAdvancedDefaultLocked')
                : t('bettergiAdvancedStrategyDblclickTip')
            "
            @click="chooseStrategy(item.name)"
            @keydown="rowSelectKeydown($event, item.name)"
            @dblclick="onRowDoubleClick(item.name)"
            @contextmenu.prevent="askDelete(item.name)"
          >
            <span class="bgi-adv-item-name">{{ item.name }}</span>
            <LockOutlined
              v-if="item.name === DEFAULT_ADVANCED_STRATEGY_NAME"
              class="bgi-adv-item-lock"
              :aria-label="t('bettergiAdvancedDefaultBadge')"
            />
            <span class="bgi-adv-item-actions" @click.stop @dblclick.stop @contextmenu.stop>
              <a-tooltip :title="t('bettergiAdvancedStrategyCopy')">
                <a-button
                  type="text"
                  size="small"
                  class="bgi-adv-icon-button"
                  :aria-label="t('bettergiAdvancedStrategyCopy')"
                  :disabled="!!props.saving"
                  @click="duplicateStrategy(item.name)"
                >
                  <template #icon><CopyOutlined /></template>
                </a-button>
              </a-tooltip>
              <a-tooltip
                :title="
                  item.name === DEFAULT_ADVANCED_STRATEGY_NAME
                    ? t('bettergiAdvancedDefaultLocked')
                    : t('bettergiAdvancedStrategyRename')
                "
              >
                <a-button
                  type="text"
                  size="small"
                  class="bgi-adv-icon-button"
                  :aria-label="t('bettergiAdvancedStrategyRename')"
                  :disabled="
                    !!props.saving || item.name === DEFAULT_ADVANCED_STRATEGY_NAME
                  "
                  @click="openRenameNameDialog(item.name)"
                >
                  <template #icon><EditOutlined /></template>
                </a-button>
              </a-tooltip>
              <a-tooltip
                :title="
                  item.name === DEFAULT_ADVANCED_STRATEGY_NAME
                    ? t('bettergiAdvancedDefaultLocked')
                    : t('bettergiAdvancedStrategyDelete')
                "
              >
                <a-button
                  type="text"
                  danger
                  size="small"
                  class="bgi-adv-icon-button"
                  :aria-label="t('bettergiAdvancedStrategyDelete')"
                  :disabled="
                    !!props.saving || item.name === DEFAULT_ADVANCED_STRATEGY_NAME
                  "
                  @click="askDelete(item.name)"
                >
                  <template #icon><DeleteOutlined /></template>
                </a-button>
              </a-tooltip>
            </span>
          </div>
        </div>

        <div class="bgi-adv-sidebar-tip">
          <LockOutlined />
          <span>{{ t('bettergiAdvancedDefaultLocked') }}</span>
        </div>
      </aside>

      <section class="bgi-adv-main">
        <header class="bgi-adv-main-head">
          <div class="bgi-adv-main-title-wrap">
            <div class="bgi-adv-main-kicker">{{ t('bettergiAdvancedStrategyEditing') }}</div>
            <div class="bgi-adv-main-title">{{ selectedName }}</div>
            <div class="bgi-adv-assign-hint">
              <template v-if="props.mode === 'task'">
                {{ t('bettergiAdvancedAssignTaskHint') }}
              </template>
              <template v-else-if="targetIsDefault">
                {{ t('bettergiAdvancedAssignDefault') }}
              </template>
              <template v-else>
                {{ t('bettergiAdvancedAssignHint') }}
              </template>
            </div>
          </div>
        </header>

        <div class="bgi-adv-tabs" role="tablist" :aria-label="t('bettergiAdvancedStrategyTabs')">
          <button
            v-for="tab in ADVANCED_STRATEGY_TABS"
            :key="tab.key"
            type="button"
            role="tab"
            class="bgi-adv-tab"
            :class="{ 'is-active': activeTab === tab.key }"
            :aria-selected="activeTab === tab.key"
            @click="activeTab = tab.key"
          >
            {{ t(tab.label) }}
          </button>
        </div>

        <div class="bgi-adv-content" role="tabpanel" :aria-label="t(currentTab.label)">
          <a-alert
            class="bgi-adv-scope-note"
            type="info"
            show-icon
            :message="SCOPE_NOTES[activeTab]"
          />
          <template v-if="currentTab.sections.length">
            <section
              v-for="section in currentTab.sections"
              :key="section.key"
              class="bgi-adv-section"
              :class="{ 'is-collapsed': sectionCollapsed(section.key) }"
            >
              <button
                type="button"
                class="bgi-adv-section-toggle"
                :aria-expanded="!sectionCollapsed(section.key)"
                :aria-controls="sectionDomId(section.key)"
                @click="toggleSection(section.key)"
              >
                <span class="bgi-adv-section-title">{{ t(section.title) }}</span>
                <span class="bgi-adv-section-applies">
                  <span class="bgi-adv-applies-label">
                    {{ t('bettergiAdvancedAppliesTo') }}
                  </span>
                  <span
                    v-for="scope in section.appliesTo"
                    :key="scope"
                    class="bgi-adv-scope-tag"
                    :class="`bgi-adv-scope-tag--${scope}`"
                  >
                    {{ ADVANCED_SCOPE_SHORT_LABELS[scope] }}
                  </span>
                </span>
                <DownOutlined class="bgi-adv-section-chevron" />
              </button>
              <div
                v-show="!sectionCollapsed(section.key)"
                :id="sectionDomId(section.key)"
                class="bgi-adv-section-body"
              >
                <div class="bgi-adv-field-grid">
                  <AdvancedStrategyField
                    v-for="setting in section.fields"
                    :key="setting.scopeId"
                    :field="setting"
                    :value="selectedStrategy?.settings[activeTab]?.[setting.key]"
                    :disabled="!!props.saving"
                    :t="t"
                    @update="setSetting(activeTab, setting.key, $event)"
                    @clear="clearSetting(activeTab, setting.key)"
                  />
                </div>
              </div>
            </section>
          </template>
          <div v-else class="bgi-adv-empty-scope">
            <div class="bgi-adv-empty-scope-title">没有额外的专属设置项</div>
            <div class="bgi-adv-empty-scope-applies">
              <span class="bgi-adv-applies-label">{{ t('bettergiAdvancedAppliesTo') }}</span>
              <span
                class="bgi-adv-scope-tag"
                :class="`bgi-adv-scope-tag--${activeTab}`"
              >
                {{ ADVANCED_SCOPE_SHORT_LABELS[activeTab] }}
              </span>
            </div>
            <p>
              当前任务使用的战斗高级项已经全部归并到「通用策略设置」，可在那里统一调整其适用的共用项。
            </p>
            <a-button type="link" @click="activeTab = 'general'">
              前往通用策略设置
            </a-button>
          </div>
        </div>
      </section>
    </div>
  </a-modal>

  <a-modal
    :get-container="pluginPopupContainer"
    :open="nameMode !== null"
    :title="nameDialogTitle"
    :width="460"
    :z-index="1200"
    :ok-text="t('confirm')"
    :cancel-text="t('cancel')"
    :mask-closable="!props.saving"
    :keyboard="!props.saving"
    @ok="submitName"
    @cancel="closeNameDialog"
  >
    <div class="bgi-adv-dialog">
      <label class="bgi-adv-dialog-label" for="bgi-adv-strategy-name">
        {{ t('bettergiAdvancedNameLabel') }}
      </label>
      <a-input
        id="bgi-adv-strategy-name"
        ref="nameInput"
        :value="nameDraft"
        size="large"
        :disabled="!!props.saving"
        :placeholder="t('bettergiAdvancedNamePlaceholder')"
        @update:value="(value: string) => { nameDraft = value; nameError = '' }"
        @press-enter="submitName"
      />
      <a-alert
        v-if="nameError"
        class="bgi-adv-dialog-alert"
        type="error"
        show-icon
        :message="nameErrorText"
      />
    </div>
  </a-modal>

  <a-modal
    :get-container="pluginPopupContainer"
    :open="Boolean(deleteTarget)"
    :title="t('bettergiAdvancedDeleteTitle')"
    :width="460"
    :z-index="1200"
    :ok-text="t('bettergiTeamDelete')"
    :cancel-text="t('cancel')"
    :ok-button-props="{ danger: true }"
    :mask-closable="!props.saving"
    :keyboard="!props.saving"
    @ok="confirmDelete"
    @cancel="cancelDelete"
  >
    <div class="bgi-adv-dialog">
      <p class="bgi-adv-delete-text">
        {{ t('bettergiAdvancedDeleteConfirm').replace('{name}', deleteTarget) }}
      </p>
      <a-alert
        v-if="deleteUsageCount > 0"
        type="warning"
        show-icon
        :message="
          t('bettergiAdvancedDeleteInUse').replace('{count}', String(deleteUsageCount))
        "
      />
    </div>
  </a-modal>
</template>
